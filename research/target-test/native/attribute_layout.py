"""Float-word offsets of typed attribute structs, from their C definitions.

Attribute blocks are converted from the archive one big-endian 32-bit word at a
time, so every field must be a whole 32-bit word (or packed sub-word integers
within one). The float words are the ones whose bits must be finite; the rest
are integers, flags or kinds.
"""
from functools import lru_cache
import re
import subprocess

from build import HERE, ROOT
import toolchain

class NotWordTyped(ValueError):
    """A struct whose host layout differs from its archive words (pointers, doubles)."""


FLAGS = ['-std=gnu11', '-DMELEE_NATIVE', '-Isrc', '-Ilibs/dolphin/include',
         '-Ilibs/doldecomp/include']


@lru_cache(maxsize=None)
def _host_include():
    """The host header overrides (build_host_headers.py), which precede -Isrc
    in the build, so a struct is laid out as the host compiles it."""
    import atexit
    import shutil
    import tempfile
    import build_host_headers
    out = tempfile.mkdtemp(prefix='btt-attribute-layout-')
    atexit.register(shutil.rmtree, out, True)
    build_host_headers.write_host_headers(ROOT, out)
    return f'{out}/host-include'


def _walk(ci, record_type, base, out, sub):
    for field in record_type.get_fields():
        offset = base + field.get_field_offsetof() // 8
        if field.is_bitfield():
            # Bit-fields stay inside their word; the host headers reverse them
            # (build_host_headers.py), so the word conversion keeps them.
            continue
        _type(ci, field.type.get_canonical(), offset, out, field.spelling, sub)


def _type(ci, type_, offset, out, name, sub):
    kind = type_.kind
    if kind == ci.TypeKind.RECORD:
        _walk(ci, type_, offset, out, sub)
    elif kind == ci.TypeKind.CONSTANTARRAY:
        element = type_.get_array_element_type().get_canonical()
        if element.get_size() == 1 and offset % 4 == 0 and type_.get_size() % 4 == 0:
            # A whole-word byte array is the decomp's placeholder for fields it
            # has not typed (`u8 pad_xEC[0x114 - 0xEC]`), and another view can
            # read them as floats (ftYs_DatAttrs); they convert as words.
            return
        for i in range(type_.get_array_size()):
            _type(ci, element, offset + i * element.get_size(), out, name, sub)
    elif type_.get_size() in (1, 2):
        sub.add((offset, type_.get_size()))
    elif kind == ci.TypeKind.FLOAT:
        if offset % 4:
            raise ValueError(f'misaligned float attribute field {name} at {offset:#x}')
        out.add(offset)
    elif kind in (ci.TypeKind.DOUBLE, ci.TypeKind.LONGDOUBLE, ci.TypeKind.POINTER):
        raise NotWordTyped(f'attribute field {name} is not a 32-bit archive word')


@lru_cache(maxsize=None)
def float_words(struct, headers, declaration=''):
    """Sorted byte offsets of every float in `struct`, declared by `headers`
    or by `declaration`, source text placed after them."""
    floats, _, size = layout(struct, headers, declaration)
    return floats, size


@lru_cache(maxsize=None)
def layout(struct, headers, declaration=''):
    """(float offsets, sub-word scalar fields as (offset, size), struct size).

    A one- or two-byte scalar outside a bit-field keeps its archive byte order
    inside the word, which a whole-word conversion would reverse."""
    import fma_contraction
    ci = fma_contraction.clang()
    source = ''.join(f'#include <{header}>\n' for header in headers) + declaration + '\n'
    source += f'{struct} native_attribute_layout_probe;\n'
    result = subprocess.run([toolchain.DEFAULT_CC, '-I' + _host_include(), *FLAGS, '-x', 'c', '-', '-E'], cwd=ROOT, input=source.encode(),
                            capture_output=True)
    if result.returncode:
        raise RuntimeError(f'preprocessing {struct} failed: {result.stderr.decode()[-1500:]}')
    tu = ci.Index.create().parse('layout.i', args=['-x', 'cpp-output', '-std=gnu11', '-Wno-everything'],
                                 unsaved_files=[('layout.i', result.stdout.decode('utf-8', 'replace'))])
    probe = next((c for c in tu.cursor.get_children()
                  if c.spelling == 'native_attribute_layout_probe'), None)
    if probe is None:
        raise ValueError(f'attribute struct {struct} did not resolve')
    out, sub = set(), set()
    _type(ci, probe.type.get_canonical(), 0, out, struct, sub)
    return tuple(sorted(out)), tuple(sorted(sub)), probe.type.get_canonical().get_size()


# Archive pointers a relocated attribute block may hold, by pointee type, and
# what the host record gets: a converted joint or animation tree; null for
# display-only data the native drops with every DObj (a material or shape
# animation only reaches HSD_JObjAddAnimAll, which finds no DObj to bind it
# to); or, for a list of animation trees, a host list holding the converted
# first tree. Item units read such a list only through its first entry (the
# Grapple Beam's `*attrs->x74`); its length is not in the archive. An untyped
# pointer is null as well: Game & Watch's articles pass their first attribute
# pointer only to it_8027CE64, which stores it in gamewatch.attr, and nothing
# reads that field.
POINTER_FIELDS = {'HSD_Joint': 'joint', 'HSD_AnimJoint': 'anim', 'HSD_MatAnimJoint': 'display',
                  'HSD_MatAnimJoint *': 'display', 'HSD_ShapeAnimJoint': 'display',
                  'HSD_ShapeAnimJoint *': 'display', 'HSD_AnimJoint *': 'anim-list',
                  'void': 'unread'}
MOVE_CODES = {'word': 0, 'joint': 1, 'display': 2, 'unread': 2, 'anim-list': 3, 'anim': 4}


def _parse(struct, headers, declaration, target=None):
    import fma_contraction
    ci = fma_contraction.clang()
    source = ''.join(f'#include <{header}>\n' for header in headers) + declaration + '\n'
    source += f'{struct} native_attribute_layout_probe;\n'
    result = subprocess.run([toolchain.DEFAULT_CC, '-I' + _host_include(), *FLAGS, '-x', 'c', '-', '-E'], cwd=ROOT,
                            input=source.encode(), capture_output=True)
    if result.returncode:
        raise RuntimeError(f'preprocessing {struct} failed: {result.stderr.decode()[-1500:]}')
    args = ['-x', 'cpp-output', '-std=gnu11', '-Wno-everything'] + (['-target', target] if target else [])
    tu = ci.Index.create().parse('layout.i', args=args,
                                 unsaved_files=[('layout.i', result.stdout.decode('utf-8', 'replace'))])
    probe = next((c for c in tu.cursor.get_children()
                  if c.spelling == 'native_attribute_layout_probe'), None)
    if probe is None:
        raise ValueError(f'attribute struct {struct} did not resolve')
    return ci, probe.type.get_canonical()


@lru_cache(maxsize=None)
def relocated_layout(struct, headers, declaration=''):
    """(moves, guest float offsets, guest size, host size) for an attribute
    struct that holds archive pointers, so its host layout differs from the
    archive words. Each move is (host offset, guest offset, code): a word
    copied as is, or a pointer converted by its pointee (POINTER_FIELDS). The
    guest layout is the struct laid out for the GameCube's 32-bit target."""
    ci, host = _parse(struct, headers, declaration)
    _, guest = _parse(struct, headers, declaration, 'powerpc-unknown-eabi')
    moves, floats = [], []

    def walk(h, g, host_offset, guest_offset, name):
        kind = h.kind
        if kind == ci.TypeKind.RECORD:
            for hf, gf in zip(h.get_fields(), g.get_fields(), strict=True):
                if hf.is_bitfield():
                    raise NotWordTyped(f'bit-field {hf.spelling} in a relocated attribute struct')
                walk(hf.type.get_canonical(), gf.type.get_canonical(),
                     host_offset + hf.get_field_offsetof() // 8,
                     guest_offset + gf.get_field_offsetof() // 8, hf.spelling)
        elif kind == ci.TypeKind.CONSTANTARRAY:
            he, ge = (x.get_array_element_type().get_canonical() for x in (h, g))
            if he.get_size() == 1 and h.get_size() % 4 == 0 and guest_offset % 4 == 0 and host_offset % 4 == 0:
                # An untyped placeholder, as in layout(): it converts as words.
                for i in range(0, h.get_size(), 4):
                    moves.append((host_offset + i, guest_offset + i, MOVE_CODES['word']))
                return
            for i in range(h.get_array_size()):
                walk(he, ge, host_offset + i * he.get_size(), guest_offset + i * ge.get_size(), name)
        elif kind == ci.TypeKind.POINTER:
            pointee = re.sub(r'^(struct|const)\s+', '', h.get_pointee().get_canonical().spelling)
            if pointee not in POINTER_FIELDS:
                raise NotWordTyped(f'attribute field {name} points to unsupported {pointee}')
            moves.append((host_offset, guest_offset, MOVE_CODES[POINTER_FIELDS[pointee]]))
        elif h.get_size() == 4 and guest_offset % 4 == 0:
            if kind == ci.TypeKind.FLOAT:
                floats.append(guest_offset)
            moves.append((host_offset, guest_offset, MOVE_CODES['word']))
        else:
            raise NotWordTyped(f'attribute field {name} is not a 32-bit archive word')

    walk(host, guest, 0, 0, struct)
    return tuple(moves), tuple(floats), guest.get_size(), host.get_size()


@lru_cache(maxsize=None)
def _kind_sources():
    """Every fighter-kind source, read once: the survey resolves all 33 kinds."""
    return tuple((path, path.read_text()) for path in sorted((ROOT / 'src/melee/ft/kinds').rglob('*.c')))


@lru_cache(maxsize=None)
def _ft_headers():
    return tuple((path, path.read_text()) for path in sorted((ROOT / 'src/melee/ft').rglob('*.h')))


@lru_cache(maxsize=None)
def special_struct(kind):
    """The special-attribute type and its fighter directory for a fighter kind.

    ftdata.c's ftKindCalcIndiviParamTable names the kind's callback; it copies
    with COPY_ATTRS(gobj, T) or delegates to another fighter's callback.
    """
    from build_setup import _original_row
    from sdk_math import definition
    ftdata = (ROOT / 'src/melee/ft/ftdata.c').read_text()
    name = _original_row(ftdata, 'HSD_GObjEvent ftKindCalcIndiviParamTable[Ft_Kind_Max] = {', kind)
    for _ in range(4):
        body = directory = None
        for path, text in _kind_sources():
            if re.search(rf'^void {name}\(', text, re.M):
                body, _ = definition(text, name)
                directory = path.parent.name
                break
        if body is None:
            raise ValueError(f'special-attribute callback {name} not found')
        copy = re.search(r'COPY_ATTRS\(\w+,\s*(\w+)\)', body)
        if copy:
            return copy.group(1), directory
        calls = [c for c in re.findall(r'(ft\w\w_Init_LoadSpecialAttrs)\(', body) if c != name]
        if len(calls) != 1:
            raise ValueError(f'unrecognized special-attribute callback {name}')
        name = calls[0]
    raise ValueError('special-attribute delegation too deep')


def declaring_header(struct):
    """The src/melee/ft header that completes `struct` (its closing typedef name)."""
    if struct in ('s32', 'u32'):
        return 'Runtime/platform.h'
    pattern = re.compile(rf'}}\s*{re.escape(struct)}\s*;|^struct\s+{re.escape(struct)}\s*{{', re.M)
    for path, text in _ft_headers():
        if pattern.search(text):
            return str(path.relative_to(ROOT / 'src'))
    raise ValueError(f'no header defines {struct}')


def special_float_words(kind):
    struct, _ = special_struct(kind)
    if struct in ('s32', 'u32'):
        return (struct, (), 4)
    return (struct,) + float_words(struct, ('melee/ft/types.h', declaring_header(struct)))


def subword_codes(fields):
    """native_restore_subwords entries: offset << 1, plus 1 for a 16-bit field."""
    return tuple(offset << 1 | (size == 2) for offset, size in fields)


def special_subwords(kind):
    struct, _ = special_struct(kind)
    if struct in ('s32', 'u32'):
        return ()
    return subword_codes(layout(struct, ('melee/ft/types.h', declaring_header(struct)))[1])


COMMON = {
    # The common-attribute struct's last word is copied unswapped (scene_plco.c).
    'common': ('ftCo_DatAttrs', ('melee/ft/types.h',)),
    'pickup': ('itPickup', ('melee/ft/types.h',)),
    'vec2': ('Vec2', ('dolphin/mtx.h',)),
}


if __name__ == '__main__':
    for name, (struct, headers) in COMMON.items():
        print(name, struct, float_words(struct, headers))
    for kind in range(33):
        print(kind, special_float_words(kind))
