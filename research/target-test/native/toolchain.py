"""The host's compiler and linker, behind one interface.

The native build needs a few things C does not spell portably: dropping unreached
sections, interposing on a call (GNU ld's --wrap), naming the symbols a link lacks, and
the flags one compiler takes and another warns about. Each differs between the GNU tools
on Linux and Apple's on macOS, and this module is the only place that knows how.

Linux builds with GCC, the compiler its captured evidence was matched with; macOS builds
with Apple's clang, which every Mac with the command line tools has. `--cc` or BTT_CC
names another.
"""
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

MACHO = sys.platform == 'darwin'
DEFAULT_CC = os.environ.get('BTT_CC') or ('clang' if MACHO else 'gcc')

# The distribution's compiler hardens every function by default. A simulator that reads only its own
# converted assets has no use for the checks, and pays for them on every call.
_UNHARDENED = ['-U_FORTIFY_SOURCE', '-D_FORTIFY_SOURCE=0', '-fno-stack-protector']
_UNHARDENED_GNU = ['-fno-stack-clash-protection', '-fcf-protection=none']
_IGNORED = Path(__file__).resolve().parent / 'coverage/clang-sanitizer-ignore.txt'


def is_clang(cc):
    return _version(cc).find('clang') >= 0


_versions, _binaries = {}, {}


def binary(cc):
    """The file whose content is the compiler: on macOS /usr/bin/clang is a launcher that stays the same
    from one compiler to the next."""
    if not MACHO or not str(cc).startswith('/usr/bin/'):
        return cc
    if cc not in _binaries:
        _binaries[cc] = subprocess.run(['xcrun', '--find', Path(cc).name], capture_output=True, text=True, check=True).stdout.strip()
    return _binaries[cc]


def _version(cc):
    if cc not in _versions:
        _versions[cc] = subprocess.run([cc, '--version'], capture_output=True, text=True).stdout
    return _versions[cc]


def optimized(cc):
    return ['-O3', *_UNHARDENED, *([] if is_clang(cc) else _UNHARDENED_GNU)]


def dialect(cc):
    """What a compiler needs to take the decomp's C as the other does."""
    # The callback tables mix bool and int parameters: GCC 14 and clang make that an error.
    # `char` is signed on the GameCube's compiler and on both supported hosts; said here so
    # that a host where it is not (Linux on ARM) cannot differ.
    return ['-fsigned-char', '-Wno-error=incompatible-pointer-types',
            *(['-Wno-error=incompatible-function-pointer-types', '-Wno-macro-redefined'] if is_clang(cc) else []),
            # Apple's <string.h> makes memset and its kin checked macros unless told otherwise, which changes the
            # text of the functions that use them, and the sanitizers check those calls themselves.
            *(['-U_FORTIFY_SOURCE', '-D_FORTIFY_SOURCE=0'] if MACHO else [])]


def sanitizers(cc=DEFAULT_CC):
    """ASan and UBSan. On Linux the executable is also made position-dependent, which keeps its addresses
    readable in a report; macOS has no such executables."""
    return ['-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-fno-omit-frame-pointer',
            *([f'-fsanitize-ignorelist={_IGNORED}'] if is_clang(cc) else []), *([] if MACHO else ['-fno-pie', '-no-pie'])]


def drop_unreached():
    """Link flags that leave out what nothing reaches (compiles use -ffunction-sections)."""
    return ['-Wl,-dead_strip'] if MACHO else ['-Wl,--gc-sections']


def require_symbols(*names):
    """Link flags that keep `names` as roots, reached or not."""
    return [f'-Wl,-u,_{name}' if MACHO else f'-Wl,--undefined={name}' for name in names]


def optional_symbols(names):
    """Link flags for symbols declared weak that an executable may not define: null there. ELF links them
    so without being told."""
    return [f'-Wl,-U,_{name}' for name in names] if MACHO else []


def undefined(stderr):
    """The symbols a failed link says it lacks."""
    if MACHO:
        return sorted(set(re.findall(r'^\s+"_([^"]+)", referenced from:', stderr, flags=re.M)))
    return sorted(set(re.findall(r"undefined reference to [`‘]([^'’]+)['’]", stderr)))


def traps(service, functions, data=None):
    """C source for symbols a build leaves unported: a call to one of `functions` stops the run and says
    which, and `data` ({name: bytes}) is zeroed storage. Compile with TRAP_FLAGS."""
    lines = ['void native_fail(const char* message);']
    for name in functions:
        lines.append(f'void {name}(void) {{ native_fail("unsupported {service} service: {name}"); }}')
    for name, size in (data or {}).items():
        lines.append(f'_Alignas(8) char {name}[{size}];')
    return '\n'.join(lines) + '\n'


# The traps share names with nothing the compiler should recognise, and no caller's prototype is in sight.
TRAP_FLAGS = ['-std=gnu11', '-O2', '-w', '-fno-builtin']


@dataclass
class Interposed:
    """Objects and flags for a link in which calls to `names` from other objects reach __wrap_NAME, and
    __real_NAME is the original: what GNU ld's --wrap does. A call from the object that defines NAME
    still reaches the original."""
    objects: list
    flags: list
    results: list = field(default_factory=list)


def interpose(run, objects, names, out):
    if not MACHO:
        return Interposed(list(objects), [f'-Wl,--wrap={name}' for name in names])
    # Apple's linker has no --wrap. Relinking each object that defines a name, with the name made local
    # and __real_NAME an alias of it, leaves the name itself free to be an alias of the wrapper.
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    listing = subprocess.run(['nm', '-gU', '-A', *map(str, objects)], capture_output=True, text=True, check=True).stdout
    wanted, defined = {'_' + name: name for name in names}, {}
    for line in listing.splitlines():
        path, rest = line.split(': ', 1)
        symbol = rest.split()[-1]
        if symbol in wanted:
            defined.setdefault(path, []).append(wanted[symbol])
    missing = set(names) - {name for found in defined.values() for name in found}
    if missing:
        raise ValueError('no object defines an interposed function: ' + ', '.join(sorted(missing)))
    result, results = [], []
    for obj in objects:
        found = defined.get(str(obj))
        if not found:
            result.append(obj)
            continue
        target = out / Path(obj).name
        command = [shutil.which('ld'), '-r', str(obj), '-o', str(target)]
        for name in found:
            command += ['-alias', f'_{name}', f'___real_{name}', '-unexported_symbol', f'_{name}']
        results.append(run(command))
        if results[-1]['returncode']:
            raise RuntimeError(f'interposing on {", ".join(found)} failed: ' + results[-1]['stderr'])
        result.append(target)
    return Interposed(result, [f'-Wl,-alias,___wrap_{name},_{name}' for name in names], results)
