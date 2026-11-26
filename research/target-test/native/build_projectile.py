"""Original source closure for the registered fighters' supported articles."""
from pathlib import Path
import re
from sdk_math import definition
import whole_units
from definitions import COMMON_ITEMS, FIGHTER_RUNTIME, STAGE_ITEMS


def _articles():
    return tuple(dict.fromkeys(article for runtime in FIGHTER_RUNTIME.values()
                               for article in runtime.articles if article.item_source))


def _character_items():
    """Kinds in the character item tables (it_803F3100): fighter articles and
    stage-object items."""
    return [*_articles(), *STAGE_ITEMS]


def _compiled_items():
    """Fighter articles, stage-object and course items, whose item units compile whole."""
    return [*_character_items(), *COMMON_ITEMS]


def _item_kinds(root):
    """ItemKind enumerator values, in declaration order from it/forward.h."""
    text = (root / 'src/melee/it/forward.h').read_text()
    body = re.sub(r'//[^\n]*|/\*.*?\*/', '', text[text.index('typedef enum ItemKind {'):], flags=re.S)
    body = body[body.index('{') + 1:body.index('}')]
    names = [entry.strip() for entry in body.split(',') if entry.strip()]
    # Trailing range markers alias earlier enumerators.
    names = names[:next((i for i, name in enumerate(names) if '=' in name), len(names))]
    if any(not re.fullmatch(r'It_\w+', name) for name in names):
        raise ValueError('ItemKind enumeration layout changed')
    return {name: value for value, name in enumerate(names)}


def _special_types(text):
    """The struct type each x4_specialAttributes read uses, or None where the
    statement shape is not recognized: a typed declaration, an assignment to a
    variable declared earlier, a pointer cast, or the return value of an
    accessor (itdosei.c's inline), typed by its declared return type."""
    types = []
    for match in re.finditer(r'x4_specialAttributes', text):
        start = max(text.rfind(c, 0, match.start()) for c in ';{}') + 1
        statement = re.sub(r'\\\n|\s+', ' ', text[start:match.start()])
        if _pointer_view(text, match, statement):
            types.append('void**')
            continue
        found = (re.search(r'\(\s*(\w+)\s*\*\s*\)\s*[\w>().\-]*->$', statement.rstrip()) or
                 re.search(r'(\w+)\s*\*\s*\w+\s*=\s*[\w>().\-]*->$', statement.rstrip()))
        if not found and re.fullmatch(r'\s*return\s+[\w>().\-]*->', statement):
            found = re.search(r'(\w+)\s*\*\s*\w+\s*\([^;{}]*\)\s*\{[^{}]*$', text[:match.start()])
        if not found:
            assigned = re.search(r'(\w+)\s*=\s*[\w>().\-]*->$', statement.rstrip())
            declarations = re.findall(rf'(\w+)\s*\*\s*{assigned[1]}\s*[;,=)]',
                                      text[:match.start()]) if assigned else []
            types.append(declarations[-1] if declarations else None)
        else:
            types.append(found[1])
    return [None if t in ('void', 's32', 'u8') else 'f32' if t == 'float' else t for t in types]


def _pointer_view(text, match, statement):
    """The variable a `void**` view of the special attributes is held in, or
    None: a declaration (`void** attr = ip->...->x4_specialAttributes`) or an
    assignment to a variable declared `void**` earlier (itgamewatchrescue.c)."""
    statement = statement.rstrip()
    declared = re.search(r'\bvoid\s*\*\s*\*\s*(\w+)\s*=\s*[\w>().\-]*->$', statement)
    if declared:
        return declared[1]
    assigned = re.search(r'(\w+)\s*=\s*[\w>().\-]*->$', statement)
    if assigned and re.findall(rf'\b(\w+)\s*\*\s*\*\s*{assigned[1]}\s*[;,=)]', text[:match.start()])[-1:] == ['void']:
        return assigned[1]
    return None


def _inline_reads(name, position, root):
    """Constant subscripts an item inline (it/inlines.h, it/kinds/inlines.h)
    reads from its pointer-array parameter `position`, or None where it uses
    the parameter otherwise."""
    for header in ('src/melee/it/inlines.h', 'src/melee/it/kinds/inlines.h'):
        text = (root / header).read_text()
        found = re.search(rf'\b{name}\s*\(([^)]*)\)\s*\{{', text)
        if not found:
            continue
        params = [p.strip() for p in found[1].split(',')]
        param = re.search(r'(\w+)$', params[position])[1]
        body = text[found.end():text.index('\n}', found.end())]
        uses = re.findall(rf'\b{param}\b(\s*\[\s*(\d+)\s*\])?', body)
        if not uses or any(not index for _, index in uses):
            return None
        return [int(index) for _, index in uses]
    return None


def _pointer_words(text, root):
    """Pointer count of special attributes read as a `void**` array: one more
    than the largest constant index read (`*v`, `v[N]`, or an item inline's
    reads of a parameter it is passed as), or None where a use is not one of
    those."""
    indices = []
    for match in re.finditer(r'x4_specialAttributes', text):
        start = max(text.rfind(c, 0, match.start()) for c in ';{}') + 1
        statement = re.sub(r'\\\n|\s+', ' ', text[start:match.start()])
        view = _pointer_view(text, match, statement)
        after = text[match.end():]
        body = after[:after.find('\n}')]
        for use in re.finditer(rf'(\*\s*)?\b{view}\b(\s*\[\s*(\d+)\s*\])?', body):
            if use[1] or use[3]:
                indices.append(int(use[3]) if use[3] else 0)
                continue
            call = re.search(r'\b(\w+)\s*\(([^()]*)$', body[:use.start()])
            reads = call and _inline_reads(call[1], call[2].count(','), root)
            if not reads:
                return None
            indices += reads
    return max(indices) + 1 if indices else None


def _float_words(text):
    """Word count of special attributes read as a bare f32 array: one more
    than the largest constant index any read uses, or None where a read is
    not a constant index (the attributes then have no derivable extent)."""
    indices = []
    for match in re.finditer(r'x4_specialAttributes', text):
        start = max(text.rfind(c, 0, match.start()) for c in ';{}') + 1
        statement = re.sub(r'\\\n|\s+', ' ', text[start:match.start()]).rstrip()
        after = text[match.end():]
        declared = re.search(r'f32\s*\*\s*(\w+)\s*=\s*[\w>().\-]*->$', statement)
        if declared:
            body = after[:after.find('\n}')]
            uses = re.findall(rf'(\*\s*)?\b{declared[1]}\b(\s*\[\s*(\d+)\s*\])?', body)
            if not uses or any(not deref and not index for deref, _, index in uses):
                return None
            indices += [int(index) if index else 0 for _, _, index in uses]
        elif re.search(r'\*\s*\(\s*f32\s*\*\s*\)\s*[\w>().\-]*->$', statement):
            indices.append(0)
        else:
            subscript = re.match(r'\s*\)\s*\[\s*(\d+)\s*\]', after)
            if not subscript or not re.search(r'\(\s*\(\s*f32\s*\*\s*\)\s*[\w>().\-]*->$', statement):
                return None
            indices.append(int(subscript[1]))
    return max(indices) + 1 if indices else None


def generic_layout(text, root):
    """An item unit's generic article layout: (state count, special-attribute
    size, float word offsets, sub-word field codes). The state count is the largest anim_id its
    ItemStateTable names, plus one; special attributes are the one struct type
    the unit reads them through, or a bare f32 array (none: size 0, kept raw)."""
    import attribute_layout
    tables = re.findall(r'ItemStateTable \w+\[\w*\] = \{(.*?)\}\s*;', text, re.S)
    # A one-row table may elide the row braces (itnesspkfirepillar.c).
    ids = [int(x) for table in tables
           for x in (re.findall(r'\{\s*(-?\d+)\s*,', table) if '{' in table
                     else re.findall(r'^\s*(-?\d+)\s*,', table))]
    reads = _special_types(text)
    if len(tables) != 1 or not ids:
        raise ValueError('item unit has no single ItemStateTable')
    if None in reads or len(set(reads)) > 1:
        raise ValueError('item unit reads special attributes through other than one struct type')
    if not reads:
        return max(ids) + 1, 0, (), (), ((), 0)
    if reads[0] == 'void**':
        words = _pointer_words(text, root)
        if words is None:
            raise ValueError('item unit reads its special attribute pointers at a non-constant index')
        moves, floats, size, host_size = attribute_layout.relocated_layout(
            'native_article_pointer_view', ('melee/it/types.h',),
            f'typedef struct {{ void* x[{words}]; }} native_article_pointer_view;')
        return max(ids) + 1, size, floats, (), (moves, host_size)
    if reads[0] == 'f32':
        words = _float_words(text)
        if words is None:
            raise ValueError('item unit reads f32 special attributes at a non-constant index')
        return max(ids) + 1, 4 * words, tuple(range(0, 4 * words, 4)), (), ((), 4 * words)
    struct = reads[0]
    headers = [str(p.relative_to(root / 'src')) for p in sorted((root / 'src/melee/it').rglob('*.h'))
               if re.search(rf'}}\s*{struct}\s*;', p.read_text())]
    # Some units declare their attribute struct locally (itkoopaflame.c).
    local = re.findall(rf'^typedef struct \w*\s*\{{[^{{}}]*\}}\s*{struct}\s*;', text, re.M)
    if len(headers) + len(local) != 1:
        raise ValueError(f'no single item header or unit declaration defines {struct}')
    args = (struct, ('melee/it/types.h', headers[0])) if headers else (struct, ('melee/it/types.h',), local[0])
    try:
        floats, subwords, size = attribute_layout.layout(*args)
    except attribute_layout.NotWordTyped:
        # Archive pointers move the host fields (the Yo-Yo's string and yo-yo
        # joints): convert field by field.
        moves, floats, size, host_size = attribute_layout.relocated_layout(*args)
        return max(ids) + 1, size, floats, (), (moves, host_size)
    return max(ids) + 1, size, floats, attribute_layout.subword_codes(subwords), ((), size)


def _generic_row(article, text, root):
    try:
        states, size, floats, subwords, (moves, host_size) = generic_layout(text, root)
    except ValueError as error:
        raise ValueError(f'{article.item_source} does not fit the generic article converter: {error}')
    name = f'native_generic_{article.item_kind}'
    table = (f'static const uint16_t {name}_floats[] = {{ {", ".join(map(str, floats)) or "0"} }};\n'
             f'static const uint16_t {name}_subwords[] = {{ {", ".join(map(str, subwords)) or "0"} }};\n'
             f'static const NativeAttributeMove {name}_moves[] = '
             f'{{ {", ".join("{%d, %d, %d}" % move for move in moves) or "{0}"} }};\n')
    return (table + f'static const NativeGenericLayout {name}_layout = '
            f'{{ {states}, {size}, {name}_floats, {len(floats)}, {name}_subwords, {len(subwords)}, '
            f'{name}_moves, {len(moves)}, {host_size} }};\n'
            f'Article* {name}(const uint8_t* body, uint32_t size, uint32_t offset)\n'
            f'{{ return native_generic_article(body, size, offset, &{name}_layout); }}\n')


def _logic_row(text, label):
    """An item logic table row, found by its `// label` comment or, for a row
    the decomp has not labelled, by its state table (the row's first entry)."""
    found = re.search(rf'^\s*// {re.escape(label)}\n', text, re.M)
    if not found:
        found = re.search(rf'^ *\{{\n\s*{re.escape(label)},\n', text, re.M)
        if not found:
            raise ValueError(f'item logic row {label} not found')
    start = text.rfind('    {', 0, found.end())
    end = text.index('    },', found.end()) + len('    },')
    return text[start:end].strip().rstrip(',')


def generate_projectile(root, out, append):
    sources = []
    ledger = ['research/target-test/native/build_projectile.py',
              'research/target-test/native/projectile_native.c',
              'research/target-test/native/projectile_native.h',
              *(f'research/target-test/native/{module}' for runtime in FIGHTER_RUNTIME.values()
                for module in runtime.modules),
              'src/melee/it/it_3F14.c']
    # The decompiled SDK cleanup body combines separately declared guest BSS
    # symbols into one artificial aggregate. Original DOL hsd_8039D0A0 reads
    # heads at 804D08E8+20 (804D0908) and frees via +678 (804D0F60). Transport
    # those identities directly on the host; keep its original removal loop.
    particle = out / 'startup_particle.c'
    particle_text = particle.read_text()
    cleanup, _ = definition(particle_text, 'hsd_8039D0A0')
    aggregate = re.search(r'    ParticleData\* data = \(ParticleData\*\) hsd_804D08E8;\n',
                          cleanup)
    if not aggregate or cleanup.count('data->particle') != 1 or \
            cleanup.count('data->jobj') != 3 or cleanup.count('data->alloc_data') != 1:
        raise ValueError('original particle cleanup BSS transport changed')
    transported = cleanup.replace(aggregate.group(), '\n' * aggregate.group().count('\n'))
    transported = transported.replace('data->particle', 'hsd_804D0908') \
                             .replace('data->jobj', 'hsd_804D08E8') \
                             .replace('data->alloc_data', 'hsd_804D0F60.alloc_data')
    particle.write_text(particle_text.replace(cleanup, transported))
    ledger.append('src/sysdolphin/baselib/particle.c')
    generic = out / 'article_generic_rows.c'
    generic.write_text(f'#include "{Path(__file__).resolve().with_name("projectile_native.h")}"\n')
    compiled = set()
    for article in _compiled_items():
        source = article.item_source
        name = Path(source).stem
        text = (root / source).read_text()
        if article.converter == 'generic':
            with generic.open('a') as file:
                file.write(_generic_row(article, text, root))
        # Family members (Pikachu/Pichu) register distinct item kinds run by
        # one item unit.
        if source in compiled:
            continue
        compiled.add(source)
        text = whole_units.apply_patches(source, text)
        text = re.sub(r'#include "([^"]+)"',
                      r'#include <melee/it/kinds/\1>', text)
        # Retain the original MSL single precision trig implementation already
        # used for proved fighter/matrix consumers, rather than host libm trig.
        text = '#include <dolphin/types.h>\n' + \
               'f32 native_msl_sinf(f32),native_msl_cosf(f32);\n' + \
               '#define sinf native_msl_sinf\n#define cosf native_msl_cosf\n' + text
        generated = out / f'projectile_{name}.c'
        generated.write_text(f'#line 1 "{source}"\n' + text)
        sources.append(str(generated))
        ledger.append(source)
    sources += [str(generic), 'research/target-test/native/article_generic.c']
    ledger.append('research/target-test/native/article_generic.c')

    helper = out / 'projectile_helpers.c'
    helper.write_text('#include <melee/it/kinds/types.h>\n'
                      '#include <melee/it/it_3F2F.h>\n'
                      '#include <melee/it/itdraw.h>\n'
                      + ''.join(f'#include <melee/it/kinds/{stem}.h>\n' for stem in
                              dict.fromkeys(Path(a.item_source).stem for a in _compiled_items()))
                      + 'extern int ft_8045996C[Ft_Kind_Max];\n'
                      'static int db_ShowItemCollisionBubbles;\n')
    source = 'src/melee/it/it_3F2F.c'
    text = (root / source).read_text()
    gfx = text[text.index('struct sdata_ItemGXLink it_803F2F28[118] = {'):
               text.index('struct ItemLogicTable it_803F3100[')]
    callbacks = re.findall(r'\bit_\w+\b', gfx)[1:]
    kinds = _item_kinds(root)
    if len(callbacks) != 118:
        raise ValueError('item GX table identity changed')
    gx_rows, logic_rows = [], []
    for article in _character_items():
        index = f'{article.item_kind}-It_Kind_Kuriboh'
        gx_rows.append(f' [{index}]={{{callbacks[kinds[article.item_kind] - kinds["It_Kind_Kuriboh"]]}}},\n')
        logic_rows.append(f' [{index}]=' + _logic_row(text, article.item_label) + ',\n')
    with helper.open('a') as file:
        file.write('struct sdata_ItemGXLink it_803F2F28[118] = {\n' + ''.join(gx_rows) + '};\n'
                   'struct ItemLogicTable it_803F3100[118] = {\n' + ''.join(logic_rows) + '};\n')
    ledger.append(source)
    # Common-item tables hold only the course items; item.c reaches them only
    # for those kinds (build_skeleton's general-item boundary).
    source = 'src/melee/it/it_3F14.c'
    text = (root / source).read_text()
    gfx = text[text.index('    it_803F1418[It_Kind_Item_End - It_Kind_Common_Start] = {'):
               text.index('struct ItemLogicTable it_803F14C4[')]
    callbacks = re.findall(r'\bit_\w+\b', gfx)[1:]
    # Common kinds start at 0 and end where the monsters start (It_Kind_Item_End).
    if len(callbacks) != kinds['It_Kind_Kuriboh']:
        raise ValueError('common item GX table identity changed')
    gx_rows, logic_rows = [], []
    for item in COMMON_ITEMS:
        index = f'{item.item_kind}-It_Kind_Common_Start'
        gx_rows.append(f' [{index}]={{{callbacks[kinds[item.item_kind]]}}},\n')
        logic_rows.append(f' [{index}]=' + _logic_row(text, item.item_label) + ',\n')
    with helper.open('a') as file:
        file.write('struct sdata_ItemGXLink it_803F1418[It_Kind_Item_End - It_Kind_Common_Start] = {\n'
                   + ''.join(gx_rows) + '};\n'
                   'struct ItemLogicTable it_803F14C4[ARRAY_SIZE(it_803F1418)] = {\n'
                   + ''.join(logic_rows) + '};\n')
    append(helper, 'src/melee/it/it_26B1.c',
           ('it_8026B3A8', 'it_8026B894', 'it_8026BB68', 'it_8026B6C8', 'itGetKind'))
    append(helper, 'src/melee/lb/lb_00B0.c', ('lb_8000B9D8', 'lb_8000BA0C'))
    append(helper, 'src/melee/ft/ftlib.c',
           ('vector_add', 'ftLib_GetECBCenter', 'ftLib_GetTeam', 'ftLib_IncFighterRefCount',
            'ftLib_DecFighterRefCount', 'ftLib_GetPlayerIndex', 'ftLib_IsSubFighter'))
    append(helper, 'src/melee/it/it_279C.c',
           ('it_8027B070', 'it_8027B408', 'it_8027B508'))
    append(helper, 'src/melee/ft/ftdata.c', ('ftData_80085560',))
    append(helper, 'src/melee/db/dbitem.c', ('db_80225DD8',))
    # Game & Watch's articles take his colour (it_8027CE64): a material
    # diffuse walk with no gameplay readers; the rest of the unit is GX.
    append(helper, 'src/melee/it/itmaterial.c', ('it_80278574',))
    # Game & Watch's Judge 7 asks for a food item (ftgamewatchspecials.c).
    # Target Test disables items, so it_8026D324 refuses before any spawn;
    # the food item itself stays out of scope.
    append(helper, 'src/melee/it/kinds/itfoods.c', ('it_8028FAF4',))
    append(helper, 'src/melee/db/dbanim.c', ('fn_8022697C',))
    append(helper, 'src/melee/ft/ft_0881.c',
           ('ft_80089118', 'getStaleMul', 'ft_80089228'))
    # Collision sound selection remains original; the final audio device call
    # already ends at the shared headless output boundary in this unit.
    append(out / 'startup_status.c', 'src/melee/lb/lbaudio_ax.c',
           ('lbAudioAx_80024184',))

    collision = out / 'projectile_collision.c'
    collision.write_text('/* Original hit/hurt capsule and victim tracking bodies. */\n')
    append(collision, 'src/melee/lb/lbcollision.c',
           ('lbColl_80005EBC', 'lbColl_80006E58', 'lbColl_8000805C',
            'lbColl_80008688', 'lbColl_8000ACFC'))
    append(collision, 'src/melee/lb/lbcollision.c', ('lbColl_80005BB0',))

    # pl_800384DC records bonus attack/hit statistics and then sets a copied
    # fighter event flag. Keep the original unconditional flag write; omit
    # its statistics block, which has no gameplay/timing/RNG readers.
    source = 'src/melee/pl/pltrick.c'
    body, line = definition((root / source).read_text(), 'pl_800384DC')
    begin = body.index('    if (ev.x0.x2073 != 0 && ev.x0.x2073 < 0x64) {')
    end = body.index('    fp->x2074.x10.x0.x2084_b7 = 1;')
    body = body[:begin] + '    /* Output-only bonus table updates omitted. */\n' + body[end:]
    with helper.open('a') as file:
        file.write('#include <melee/pl/pltrick.h>\n#include <melee/pl/types.h>\n'
                   '#include <melee/ft/inlines.h>\n'
                   f'#line {line} "{source}"\n' + body + '\n')
    ledger.extend(('src/melee/it/it_26B1.c', 'src/melee/it/itgroundcoll.c',
                   'src/melee/mp/mplib.c', 'src/melee/mp/mpcoll.c',
                   'src/melee/lb/lb_00B0.c', 'src/melee/ft/ftlib.c',
                   'src/melee/ft/ftdata.c', 'src/melee/it/it_279C.c', 'src/melee/db/dbitem.c',
                   'src/melee/it/itmaterial.c', 'src/melee/it/kinds/itfoods.c',
                   'src/melee/db/dbanim.c',
                   'src/melee/ft/ft_0881.c', 'src/melee/lb/lbcollision.c',
                   'src/melee/lb/lbaudio_ax.c',
                   'src/melee/pl/pltrick.c', 'src/melee/pl/plbonuslib.c'))
    sources.extend((str(helper), str(collision), 'research/target-test/native/projectile_native.c',
                    *(f'research/target-test/native/{module}' for runtime in FIGHTER_RUNTIME.values()
                      for module in runtime.modules)))
    return sources, ledger
