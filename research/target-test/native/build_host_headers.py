"""Host overrides of original headers, generated into <out>/host-include.

The host include directory precedes -Isrc and compiled sources reach these
headers through angle includes, so one override applies to the whole build.
An override changes only what the 64-bit little-endian host cannot express the
GameCube way; every edit is asserted against the original text, so a source
change fails the build instead of silently dropping the fix.

Each entry maps an original header to:
  patches: (original, replacement, reason[, count]) text edits, as in
           whole_units.PATCHES; each original must occur exactly once, or
           exactly `count` times.
  reverse_bitfields: (struct name, reason) pairs. MWCC packs bytes big-endian
           and bit-fields MSB first; GCC on the host does the opposite. A struct
           that overlays an integer (union with an int member, or an int
           reinterpreted through a pointer cast) is redeclared with its bytes,
           and each byte's bit-fields, in reverse, so a host integer decodes as
           on the GameCube.
"""
import re
from pathlib import Path

_BITFIELD_INT = ('motion-table constants are big-endian packed integers read through '
                 'this bit-field view')

HEADERS = {
    'src/melee/ty/types.h': dict(patches=[
        (f'STATIC_ASSERT(offsetof(struct ToyED8Data, {field}) == 0x{offset});',
         '/* Excluded Toy display graph: GameCube pointer offset assertion. */',
         'the Toy display graph holds pointers; its GameCube offsets do not hold on the host')
        for field, offset in (('gobj', '4'), ('gobj2', 'C'), ('jobjs', '18'),
                              ('x30', '30'), ('archive', '50'), ('x54', '54'))]),
    'src/melee/ft/kinds/ftPikachu/types.h': dict(patches=[
        ('Item_GObj* x0;\n        bool x4;', 'Item_GObj* x0;\n        s32 x4;',
         'MWCC bool is a 4-byte int; the Thunder state stores 3 (it_2725_Logic39_Destroyed), '
         'which a host _Bool would store as 1'),
    ]),
    'src/melee/ft/kinds/ftSamus/types.h': dict(patches=[
        ('/* +D0 */ UNK_T xD0;', '/* +D0 */ s32 xD0;',
         'ftSs_DatAttrs xD0 is an archive word the grapple reads as an integer duration '
         '(itsamusgrapple.c); a host pointer would widen the struct past the archive block'),
    ]),
    'src/melee/ft/kinds/ftLink/types.h': dict(patches=[
        (f'/* +{offset} */ UNK_T x{offset};', f'/* +{offset} */ s32 x{offset};',
         f'ftLk_DatAttrs x{offset} is an archive word no Link code reads; a host pointer '
         'would move every later attribute (xBC item kind, xC4 shield, xD8)')
        for offset in ('94', '9C', 'A0')]),
    'src/melee/ft/kinds/ftYoshi/types.h': dict(patches=[
        ('''struct S_UNK_YOSHI2 {
    s32 x0;
    s32 x4;''', '''struct S_UNK_YOSHI2 {
    s32 x0;
    u8* x4;''',
         'S_UNK_YOSHI2 views a visibility lookup\'s two TempS groups ({int, u8*}); a host '
         'pointer in the first group moves the second (x8_end_index, xC_start_index)'),
        ('''    /*  +1C */ UNK_T x1C;
    /*  +20 */ UNK_T x20;''', '''    /*  +1C */ float x1C;
    /*  +20 */ float x20;''',
         'ftYs_DatAttrs views the archive attribute words ftYoshiAttributes types as floats '
         '(ftYs_SpecialN_GetDatAttr1C/20); host pointers move every later field'),
        ('        /* fp+235C */ UNK_T x1C;', '        /* fp+235C */ s32 x1C;',
         'Yoshi\'s shield states run the common guard code, which reads the same words as '
         'mv.co.guard (int x1C); a host pointer moves the x20/x24 resets off the timers '
         'ftCo_Guard.c and ftCo_Catch.c read'),
    ]),
    'src/melee/ft/kinds/ftPurin/types.h': dict(patches=[
        ('''    UNK_T xE8;
    UNK_T xEC;''', '''    float xE8;
    float xEC;''',
         'ftPurinAttributes xE8/xEC are archive floats (0.25, 0.2) no Jigglypuff code reads; '
         'host pointers would move xF0/xF4, which Pound reads'),
    ]),
    'src/melee/ft/kinds/ftKoopa/types.h': dict(patches=[
        ('''        UNK_T x0;
        bool x4;
        UNK_T x8;
        bool xC;''', '''        s32 x0;
        s32 x4;
        s32 x8;
        s32 xC;''',
         'Koopa Klaw aliases unk1 with specials word for word (unk1.xC is specials.xC, unk1.x8 '
         'is specials.facing_dir); the fields hold flags, and a host pointer or _Bool moves them'),
        ('''        /* fp+2340 */ bool b_held;
        /* fp+2344 */ bool x4;
        /* fp+2348 */ int facing_dir;
        /* fp+2348 */ bool xC;''', '''        /* fp+2340 */ s32 b_held;
        /* fp+2344 */ s32 x4;
        /* fp+2348 */ int facing_dir;
        /* fp+2348 */ s32 xC;''',
         'MWCC bool is a 4-byte int; a host _Bool moves facing_dir and xC off the offsets '
         'unk1 aliases'),
    ]),
    'src/melee/ft/kinds/ftCommon/types.h': dict(patches=[
        ('''        /* fp+2340 */ bool x0;
        /* fp+2344 */ UNK_T x4;
        /* fp+2348 */ float x8;
        /* fp+234C */ float xC;''', '''        /* fp+2340 */ s32 x0;
        /* fp+2344 */ s32 x4;
        /* fp+2348 */ float x8;
        /* fp+234C */ float xC;''',
         'Whirling Fortress (ftkoopaspecialhi.c) resets capturekoopa.xC as the walk '
         'middle_anim_frame it then advances; MWCC bool and a GameCube pointer are 4 bytes, '
         'so a host _Bool and pointer move xC off +0xC'),
        ('''        /* fp+2340 */ bool x0;
        /* fp+2344 */ bool x4;
    } escape;''', '''        /* fp+2340 */ s32 x0;
        /* fp+2344 */ s32 x4;
    } escape;''',
         "Samus's roll (ftCo_80099564) keeps its intangibility flag in escape.x4 at +4 while "
         'the roll writes a float at +0; MWCC bool is 4 bytes, so a host _Bool puts x4 inside it'),
    ]),
    'src/melee/it/itgroundcoll.h': dict(patches=[
        ('bool it_', 's32 it_',
         'MWCC bool is an int; these return the terrain collision mask (floor 1, ceiling 2, '
         'walls 4/8), which callers test bit by bit and a host _Bool would collapse to 1', 19),
    ]),
    'src/melee/it/itCommonItems.h': dict(patches=[
        ('''    /*  +0 */ UNK_T x0;
    /*  +4 */ UNK_T x4;
    /*  +8 */ UNK_T x8;
    /*  +C */ float xC;''', '''    /*  +0 */ s32 x0;
    /*  +4 */ s32 x4;
    /*  +8 */ s32 x8;
    /*  +C */ float xC;''',
         'ItCo.dat holds unrelocated integers here (1200, 1140, 120); the generic article '
         'converter decodes archive words, and a host pointer moves every later field'),
        ('''typedef struct itGamewatch_ItemVars {
    /* ip+DD4 */ void* attr;''', '''typedef struct itGamewatch_ItemVars {
    /* ip+DD4 */ u32 attr;''',
         "it_8027CE64 stores a Game & Watch article's attribute pointer here after the chef "
         'set its sausage index (gamewatchchef.x4, +4); a GameCube pointer covers only +0, '
         'a host pointer would overwrite the index. Nothing reads the field'),
    ]),
    'src/melee/it/itCharItems.h': dict(patches=[
        ('    /* +10 */ itGamewatchchefAttrEntry entries[1];',
         '    /* +10 */ itGamewatchchefAttrEntry entries[5];',
         'the chef indexes one entry per sausage kind, 0..4 (ftGw_SpecialN_CreateSausage); '
         'the generic article converter sizes the attribute block from this struct'),
    ]),
    'src/melee/ft/ftcommon.h': dict(patches=[
        ('/* 07F5CC */ void ftCommon_8007F5CC(Item_GObj*, bool);',
         '/* 07F5CC */ void ftCommon_8007F5CC(Item_GObj*, s32);',
         'MWCC bool is an int; the item-visibility script command value (ftcommon.c patch)'),
    ]),
    'src/melee/gr/granime.h': dict(patches=[
        ('/* 1C8138 */ void grAnime_801C8138(HSD_GObj*, enum_t, bool);',
         '/* 1C8138 */ void grAnime_801C8138(HSD_GObj*, enum_t, s32);',
         'MWCC bool is an int; the third argument is an animation index (granime.c patch)'),
        ('/* 1C83D0 */ bool grAnime_801C83D0(HSD_GObj*, bool, enum_t);',
         '/* 1C83D0 */ bool grAnime_801C83D0(HSD_GObj*, s32, enum_t);',
         'MWCC bool is an int; the second argument is a joint index (granime.c patch)'),
    ]),
    'src/melee/ft/ftcolanim.h': dict(patches=[
        ('/* 0BFFD0 */ bool ftCo_800BFFD0(Fighter*, FtColAnim, bool);',
         '/* 0BFFD0 */ bool ftCo_800BFFD0(Fighter*, FtColAnim, int);',
         "MWCC bool is a 4-byte int; the third argument is the overlay's frame lifetime "
         "(lb_800144C8's x4_pri), which the colour-animation script command passes as a "
         'count (Roy\'s Blazer: 16) that a host _Bool would narrow to 1'),
    ]),
    'src/melee/ft/types.h': dict(reverse_bitfields=(
        ('Struct2070_x0', 'ft_800895E0 reinterprets the motion state x4_flags as the attack flags; '
                          + _BITFIELD_INT),
        ('MotionState_x8_x0', 'MotionState x8 holds FtMoveId << 24; ' + _BITFIELD_INT),
    )),
}

_SIZES = {'s8': 1, 'u8': 1, 'char': 1, 'bool8': 1, 's16': 2, 'u16': 2,
          's32': 4, 'u32': 4, 'int': 4, 'float': 4, 'f32': 4}


def _block(text, start):
    """Index just past the brace matching the one at text[start]."""
    depth = 0
    for i in range(start, len(text)):
        depth += text[i] == '{'
        depth -= text[i] == '}'
        if depth == 0:
            return i + 1
    raise ValueError('unbalanced braces')


def _members(body):
    """Top-level member declarations of a struct body, comments removed."""
    body = re.sub(r'//[^\n]*|/\*.*?\*/', '', body, flags=re.S)
    members, depth, current = [], 0, ''
    for ch in body:
        depth += ch == '{'
        depth -= ch == '}'
        if ch == ';' and depth == 0:
            if current.strip():
                members.append(' '.join(current.split()))
            current = ''
        else:
            current += ch
    if current.strip():
        raise ValueError(f'unterminated member: {current.strip()}')
    return members


def _reversed_struct(body):
    """Reverse a struct body's byte units and each unit's bit-fields.

    Returns (member declarations, size in bytes). Consecutive bit-fields must
    fill whole bytes; nested structs must be whole bytes and are reversed too.
    """
    units, pending, bits = [], [], 0
    for member in _members(body):
        nested = re.fullmatch(r'struct (\w+) \{(.*)\} (\w+)', member)
        field = re.fullmatch(r'(\w+) (\w+) : (\d+)', member)
        plain = re.fullmatch(r'(\w+) (\w+)', member)
        if field:
            pending.append(member)
            bits += int(field.group(3))
            if bits % 8 == 0:
                units.append((list(reversed(pending)), bits // 8))
                pending, bits = [], 0
            continue
        if pending:
            raise ValueError(f'bit-fields before {member!r} do not fill whole bytes')
        if nested:
            inner, size = _reversed_struct(nested.group(2))
            units.append(([f'struct {nested.group(1)} {{ ' + ' '.join(m + ';' for m in inner)
                           + f' }} {nested.group(3)}'], size))
        elif plain and plain.group(1) in _SIZES:
            units.append(([member], _SIZES[plain.group(1)]))
        else:
            raise ValueError(f'unsupported member for bit-field reversal: {member!r}')
    if pending:
        raise ValueError('trailing bit-fields do not fill whole bytes')
    return [m for unit, _ in reversed(units) for m in unit], sum(size for _, size in units)


def reverse_bitfields(text, struct):
    """Redeclare `struct NAME { ... }` in text with reversed byte and bit order.

    The replacement keeps the original line count so #line diagnostics after
    it stay correct.
    """
    match = re.search(rf'\bstruct {struct} \{{', text)
    if not match or len(re.findall(rf'\bstruct {struct} \{{', text)) != 1:
        raise ValueError(f'expected one definition of struct {struct}')
    end = _block(text, match.end() - 1)
    members, size = _reversed_struct(text[match.end():end - 1])
    if size not in (1, 2, 4, 8):
        raise ValueError(f'struct {struct} is {size} bytes; no integer overlays it')
    original = text[match.start():end]
    head = f'struct {struct} {{ /* host: GameCube byte and bit order reversed */'
    body = [f'    {m};' for m in members]
    spare = original.count('\n') - 1 - len(body)
    if spare < 0:
        body, spare = ['    ' + ' '.join(m + ';' for m in members)], original.count('\n') - 2
    return text[:match.start()] + '\n'.join([head, *body, *[''] * spare, '}']) + text[end:]


def apply(header, text):
    entry = HEADERS[header]
    for patch in entry.get('patches', ()):
        original, replacement, _, *count = patch
        expected = count[0] if count else 1
        if text.count(original) != expected:
            raise ValueError(f'{header}: host patch target changed: {original!r}')
        text = text.replace(original, replacement)
    for struct, _ in entry.get('reverse_bitfields', ()):
        text = reverse_bitfields(text, struct)
    return text


def write_host_headers(root, out):
    """Write every override under out/host-include; returns the original headers."""
    for header in HEADERS:
        source = Path(root) / header
        relative = Path(header).relative_to('src')
        text = apply(header, source.read_text())
        # Quote includes resolve against the original directory.
        text = re.sub(r'#include "([^"]+)"',
                      lambda m: f'#include <{(relative.parent / m[1]).as_posix()}>', text)
        target = Path(out) / 'host-include' / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f'#line 1 "{header}"\n' + text)
    return list(HEADERS)
