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

class NotWordTyped(ValueError):
    """A struct whose host layout differs from its archive words (pointers, doubles)."""


FLAGS = ['-std=gnu11', '-DMELEE_NATIVE', '-Isrc', '-Ilibs/dolphin/include',
         '-Ilibs/doldecomp/include']


def _walk(ci, record_type, base, out):
    for field in record_type.get_fields():
        offset = base + field.get_field_offsetof() // 8
        _type(ci, field.type.get_canonical(), offset, out, field.spelling)


def _type(ci, type_, offset, out, name):
    kind = type_.kind
    if kind == ci.TypeKind.RECORD:
        _walk(ci, type_, offset, out)
    elif kind == ci.TypeKind.CONSTANTARRAY:
        element = type_.get_array_element_type().get_canonical()
        for i in range(type_.get_array_size()):
            _type(ci, element, offset + i * element.get_size(), out, name)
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
    import fma_contraction
    ci = fma_contraction.clang()
    source = ''.join(f'#include <{header}>\n' for header in headers) + declaration + '\n'
    source += f'{struct} native_attribute_layout_probe;\n'
    result = subprocess.run(['gcc', *FLAGS, '-x', 'c', '-', '-E'], cwd=ROOT, input=source.encode(),
                            capture_output=True)
    if result.returncode:
        raise RuntimeError(f'preprocessing {struct} failed: {result.stderr.decode()[-1500:]}')
    tu = ci.Index.create().parse('layout.i', args=['-x', 'cpp-output', '-std=gnu11', '-Wno-everything'],
                                 unsaved_files=[('layout.i', result.stdout.decode('utf-8', 'replace'))])
    probe = next((c for c in tu.cursor.get_children()
                  if c.spelling == 'native_attribute_layout_probe'), None)
    if probe is None:
        raise ValueError(f'attribute struct {struct} did not resolve')
    out = set()
    _type(ci, probe.type.get_canonical(), 0, out, struct)
    return tuple(sorted(out)), probe.type.get_canonical().get_size()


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
