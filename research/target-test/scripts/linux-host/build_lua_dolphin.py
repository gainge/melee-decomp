#!/usr/bin/env python3
"""Install the isolated, pinned TASLabz runtime for InputSaver exports.

Run with the repository .venv. External checkouts and build dependencies stay
under build/lua-dolphin; installed identities live under local/lua-dolphin.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
REVISION = 'd5b0f9ee0ef03881a04480d60a7337267785c9d4'
SCRIPTS = '6b227704a20922fdab54b0c4f5560e46a5b234e0'
WORK = ROOT / 'build/lua-dolphin'
DEST = ROOT / 'research/target-test/local/lua-dolphin'


def call(*args, **kwargs):
    return subprocess.run([str(x) for x in args], check=True, **kwargs)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def checkout(folder, url, revision):
    if not (folder / '.git').exists():
        call('git', 'clone', '--quiet', url, folder)
    head = subprocess.check_output(['git', '-C', str(folder), 'rev-parse', 'HEAD'], text=True).strip()
    if head != revision:
        if subprocess.check_output(['git', '-C', str(folder), 'status', '--porcelain']):
            raise RuntimeError(f'{folder}: refusing to replace a modified checkout')
        call('git', '-C', folder, 'fetch', '--quiet', 'origin', revision)
        call('git', '-C', folder, 'checkout', '--quiet', '--detach', revision)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--local-egl', action='store_true',
                        help='extract distro EGL headers locally instead of installing system packages')
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error('--jobs must be positive')
    WORK.mkdir(parents=True, exist_ok=True)
    src, replay = WORK / 'src', WORK / 'replay'
    checkout(src, 'https://github.com/TASLabz/dolphin-lua-core.git', REVISION)
    checkout(replay, 'https://github.com/tauKhan1/ssbm-lua-core-and-replay-system.git', SCRIPTS)
    if subprocess.check_output(['git', '-C', str(replay), 'status', '--porcelain']):
        raise RuntimeError('replay scripts checkout differs from its pinned revision')
    patch = HERE / 'lua-headless.patch'
    actual = subprocess.check_output(['git', '-C', str(src), 'diff', 'HEAD'])
    if actual != patch.read_bytes():
        if actual:
            raise RuntimeError('Lua Dolphin checkout has changes other than the recorded patch')
        call('git', '-C', src, 'apply', patch)
    cxx, linker = '-DBTT_HEADLESS', ''
    if args.local_egl:
        deps = WORK / 'deps'
        deps.mkdir(exist_ok=True)
        call('apt-get', 'download', 'libegl-dev', 'libgl-dev', 'libglx-dev', cwd=deps)
        for package in deps.glob('*.deb'):
            call('dpkg-deb', '-x', package, deps / 'sysroot')
        lib = deps / 'sysroot/usr/lib/x86_64-linux-gnu/libEGL.so'
        lib.unlink(missing_ok=True)
        lib.symlink_to('/usr/lib/x86_64-linux-gnu/libEGL.so.1')
        cxx += f' -I{deps}/sysroot/usr/include'
        linker = f'-L{lib.parent}'
    flags = dict(CMAKE_BUILD_TYPE='Release', CMAKE_POLICY_VERSION_MINIMUM='3.5',
                 CMAKE_MAKE_PROGRAM=str(ROOT / '.venv/bin/ninja'), CMAKE_CXX_FLAGS=cxx,
                 CMAKE_EXE_LINKER_FLAGS=linker, DISABLE_WX='ON', ENABLE_HEADLESS='ON',
                 TRY_X11='OFF', ENABLE_SDL='OFF', ENABLE_EVDEV='OFF', USE_UPNP='OFF',
                 ENCODE_FRAMEDUMPS='OFF', ENABLE_ANALYTICS='OFF', LINUX_LOCAL_DEV='ON',
                 GDBSTUB='ON', ENABLE_PCH='OFF')
    with (WORK / 'configure.log').open('w') as log:
        call('cmake', '-S', src, '-B', WORK / 'out', '-G', 'Ninja',
             *(f'-D{k}={v}' for k, v in flags.items()), stdout=log, stderr=subprocess.STDOUT)
    with (WORK / 'build.log').open('w') as log:
        call('nice', '-n', '15', ROOT / '.venv/bin/ninja', '-C', WORK / 'out',
             '-j', args.jobs, 'dolphin-emu-nogui', stdout=log, stderr=subprocess.STDOUT)
    DEST.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as temporary:
        stage = Path(temporary)
        shutil.copy2(WORK / 'out/Binaries/dolphin-emu-nogui', stage)
        shutil.copytree(src / 'Data/Sys', stage / 'Sys', ignore=shutil.ignore_patterns('Scripts'))
        shutil.copytree(replay / 'lua', stage / 'upstream/lua')
        shutil.copytree(replay / 'Sys', stage / 'upstream/Sys')
        files = {str(p.relative_to(stage)): digest(p) for p in sorted(stage.rglob('*')) if p.is_file()}
        manifest = dict(schema='btt.lua-runtime.v1', repository='TASLabz/dolphin-lua-core',
                        revision=REVISION, scripts_revision=SCRIPTS, files=files,
                        patch_sha256=digest(patch), build_flags=flags)
        identity = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
        manifest['identity'] = identity
        target = DEST / identity
        if not target.exists():
            shutil.copytree(stage, target)
            (target / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        pointer = DEST / 'current.json'
        pending = pointer.with_suffix('.pending')
        pending.write_text(json.dumps({'identity': identity}) + '\n')
        pending.replace(pointer)
        print(target)


if __name__ == '__main__':
    main()
