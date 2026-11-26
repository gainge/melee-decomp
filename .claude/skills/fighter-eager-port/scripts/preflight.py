#!/usr/bin/env python3
"""Static preflight for eagerly porting one fighter into the Target Test native harness.

Reads only the original sources, the extracted game files and the registered
native definitions; it writes nothing unless --output is given. It answers, before
the first build, the questions that otherwise surface one divergence at a time:
identity and course values for definitions.py, the fighter's own and family units,
which of them registered fighters already compile, kind branches in compiled
shared code that this fighter activates for the first time, ftData asset slots that
differ from the registered fighters, the effect bank, and host-layout hazards in the
fighter's motion variables.

Run from the repository root of the Linux checkout with the repository venv:
    .venv/bin/python -B .claude/skills/fighter-eager-port/scripts/preflight.py --fighter dr-mario
"""
import argparse
import json
import re
import sys
from pathlib import Path


def repo_root():
    for path in (Path.cwd(), *Path.cwd().parents):
        if (path / 'research/target-test/native/definitions.py').exists():
            return path
    sys.exit('run from inside the melee-decomp checkout')


ROOT = repo_root()
NATIVE = ROOT / 'research/target-test/native'
sys.path[:0] = [str(NATIVE), str(ROOT / 'research/target-test/scripts')]
from definitions import COURSES, FIGHTERS, FIGHTER_RUNTIME, LOADED_FIGHTERS, SUB_FIGHTERS  # noqa: E402
import attribute_layout  # noqa: E402
import build_host_headers  # noqa: E402
import whole_units  # noqa: E402

SRC = ROOT / 'src'
KINDS = SRC / 'melee/ft/kinds'
PROFILES = ROOT / 'research/target-test/experiments/random-css-boot-profiles-qualified-v1.json'
ASSETS = ROOT / 'research/target-test/local/extracted/files'
LOCAL = ROOT / 'research/target-test/local'
# ftData root slots that may be null. Any other null slot is a layout the
# converters have not necessarily seen. The converters accept a null Wait choice
# table (9), a null SquatWait choice table (10, present for Ness, Kirby and
# Jigglypuff) and, for a fighter registered with no article slots, a null
# article table (18).
EXPECTED_NULL_SLOTS = set()
OPTIONAL_NULL_SLOTS = {9, 10, 18}
# Kinds that run beside or instead of this one (fighters.md): Popo's partner
# Nana and Zelda's transformation into Sheik. Their kind branches matter too.
PARTNER_KINDS = {'Ft_Kind_Popo': ('Ft_Kind_Nana',), 'Ft_Kind_Zelda': ('Ft_Kind_Seak',)}
ROOT_SLOT_MEANING = {0: 'common attributes', 2: 'character parts descriptor (x8)',
                     3: 'motion table (xC)', 4: 'blend table (x10)',
                     9: 'Wait choice table (x24, ftCo_8008A7A8)', 10: 'SquatWait choice table (x28, ftCo_SquatWait_Anim)',
                     17: 'hurtbox descriptor', 18: 'article table (x48)',
                     21: 'effect bone table (x54)'}


def strip_comments(text):
    return re.sub(r'//[^\n]*|/\*.*?\*/', '', text, flags=re.S)


def enum_names(text, name):
    body = strip_comments(text[text.index(f'typedef enum {name} {{'):])
    body = body[body.index('{') + 1:body.index('}')]
    return [e.strip().split('=')[0].strip() for e in body.split(',') if e.strip()]


def top_level_entries(body):
    entries, depth, current = [], 0, ''
    for ch in body:
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
        if ch == ',' and depth == 0:
            entries.append(current.strip())
            current = ''
        else:
            current += ch
    if current.strip():
        entries.append(current.strip())
    return entries


def kind_tables(ftdata, kind):
    """Every per-kind ftdata.c table's entry for this kind."""
    rows = {}
    for match in re.finditer(r'\b(\w+)\s*\[Ft_Kind_Max\]\s*=\s*\{', ftdata):
        start = match.end()
        end = ftdata.index('};', start)
        entries = top_level_entries(strip_comments(ftdata[start:end]))
        if len(entries) == 33:
            rows[match.group(1)] = entries[kind]
        else:
            # Short tables end at the last kind with an entry
            # (ftData_UnkCallbackPairs0 stops at Kirby's texture callbacks).
            rows[match.group(1)] = entries[kind] if kind < len(entries) else 'NULL'
    return rows


def definition_index():
    """Function name -> defining .c file under src/melee (top-level definitions)."""
    index = {}
    pattern = re.compile(r'^(?!static\b)[A-Za-z_][\w \t\*]*?\b(\w+)\s*\([^;{]*\)\s*\{', re.M)
    static = re.compile(r'^static\b[\w \t\*]*?\b(\w+)\s*\([^;{]*\)\s*\{', re.M)
    for path in (SRC / 'melee').rglob('*.c'):
        text = path.read_text(errors='replace')
        for regex in (pattern, static):
            for match in regex.finditer(text):
                index.setdefault(match.group(1), str(path.relative_to(ROOT)))
    return index


def function_body(text, name):
    match = re.search(rf'^[A-Za-z_][\w \t\*]*\b{name}\s*\([^;{{]*\)\s*\{{', text, re.M)
    if not match:
        return ''
    depth, i = 0, match.end() - 1
    for j in range(i, len(text)):
        depth += text[j] == '{'
        depth -= text[j] == '}'
        if depth == 0:
            return text[i:j + 1]
    return ''


def registered_sources():
    """Source -> registered fighters that already compile or extract from it."""
    owners = {}
    for name, runtime in FIGHTER_RUNTIME.items():
        paths = list(runtime.units)
        paths += [path for path, _ in runtime.extractions]
        paths += [path for path, _ in runtime.init_helpers]
        paths += [a.item_source for a in runtime.articles if a.item_source]
        paths.append(LOADED_FIGHTERS[name].source)
        for path in paths:
            owners.setdefault(path, set()).add(name)
    return {path: sorted(names) for path, names in owners.items()}


def effect_bank(ftdata, efasync, kind):
    body = ftdata[ftdata.index('ftData_UnkBytePerCharacter[Ft_Kind_Max] = {'):]
    body = body[body.index('{') + 1:body.index('};')]
    bank = int([v.strip() for v in body.split(',') if v.strip()][kind])
    if bank < 0:
        return dict(bank=None)
    strings = dict(re.findall(r'static char (\w+)\[\] = "([^"]+)";', efasync))
    rows = re.findall(r'\{\s*(\w+),\s*(\w+),\s*NULL\s*\}',
                      efasync[efasync.index('efAsync_DatEntries[51] = {'):])
    archive, table = rows[bank]
    users = [LOADED_FIGHTERS[name].name for name, runtime in FIGHTER_RUNTIME.items()
             if runtime.effect_bank == bank]
    return dict(bank=bank, archive=strings.get(archive), table=strings.get(table),
                registered_users=users)


def damaging_surfaces(source, archive):
    """Whether the course's on_touch_line callback returns yakumono_param hit
    records (Fox, Falco): touching those lines damages the fighter
    (ftCo_800C0B20), so the course reaches the knockback path."""
    if not source or 'lbColl_80008D30_arg1*' not in (ROOT / source).read_text():
        return False
    from inspect_fighter_data import Archive
    path = ASSETS / archive
    if not path.is_file():
        return None
    data = Archive(path.read_bytes())
    try:
        param = data.public('yakumono_param')
    except (KeyError, ValueError):
        return False
    return param in data.relocations


def yakumono_records(archive):
    """The course's yakumono_param hit-record count: relocated words from the
    table start, which course.c loads up to YAKU_HIT_COUNT."""
    from inspect_fighter_data import Archive
    path = ASSETS / archive
    if not path.is_file():
        return None
    data = Archive(path.read_bytes())
    try:
        param = data.public('yakumono_param')
    except (KeyError, ValueError):
        return None
    count = 0
    while param + 4 * count in data.relocations:
        count += 1
    limit = int(re.search(r'YAKU_HIT_COUNT = (\d+)',
                          (ROOT / 'research/target-test/native/course.c').read_text())[1])
    return dict(count=count, limit=limit, exceeds=count > limit)


def course_items(archive):
    """Semantic slots 0xFC..0x103 the course declares (manifests/course-assets.json):
    Ground_801C42AC spawns a stage-fixed flipper at each (definitions.COURSE_ITEMS)."""
    manifest = ROOT / 'research/target-test/manifests/course-assets.json'
    for entry in json.loads(manifest.read_text())['courses']:
        if entry.get('archive') == archive:
            return entry.get('inspection', {}).get('flipper_slots_present', [])
    return None


def shared_collision_bindings(archive):
    """Collision joints that several map objects bind: Ground_InitMapColl runs per
    object in creation order, so the last binding wins (hazards.md section 13)."""
    from inspect_fighter_data import Archive
    path = ASSETS / archive
    if not path.is_file():
        return None
    data = Archive(path.read_bytes())
    head = data.public('map_head')
    objects, count = data.read(head + 8, 'Ii')
    owners = {}
    for index in range(count):
        row = objects + 52 * index
        bindings, = data.read(row + 36, 'i')
        if bindings and row + 32 in data.relocations:
            table = data.pointer(row + 32)
            for j in range(bindings):
                joint, _, _ = data.read(table + 6 * j, '3h')
                owners.setdefault(joint, []).append(index)
    return {joint: objs for joint, objs in sorted(owners.items()) if len(objs) > 1}


def stage_object_sites(source):
    """Course calls that create stage-object items (definitions.STAGE_ITEMS):
    it_802E6AEC directly or through grMaterial_801C8CFC/801C8D44 (the Ice
    Climbers' breakable blocks). They are created before the targets."""
    if not source:
        return []
    text = (ROOT / source).read_text()
    return sorted(set(re.findall(r'\b(it_802E6AEC|grMaterial_801C8CFC|grMaterial_801C8D44)\s*\(', text)))


def animation_sets(archive):
    """Per map object, the joint and material animation set counts (x4, x8:
    NULL-terminated lists) where either exceeds one; x28 holds one loop flag
    per set (hazards.md section 5)."""
    from inspect_fighter_data import Archive
    path = ASSETS / archive
    if not path.is_file():
        return None
    data = Archive(path.read_bytes())
    head = data.public('map_head')
    objects, count = data.read(head + 8, 'Ii')
    sets = {}
    for index in range(count):
        row = objects + 52 * index
        counts = []
        for field in (4, 8):
            n = 0
            if row + field in data.relocations:
                table = data.pointer(row + field)
                while table + 4 * n in data.relocations:
                    n += 1
            counts.append(n)
        if max(counts) > 1:
            sets[index] = dict(joint=counts[0], material=counts[1])
    return sets


def model_joint_counts(archive):
    """Joint count of each map object's model tree, with the native bound
    (course.c COURSE_TREE_LIMIT) when one exceeds it."""
    from inspect_fighter_data import Archive
    path = ASSETS / archive
    if not path.is_file():
        return None
    data = Archive(path.read_bytes())
    head = data.public('map_head')
    objects, count = data.read(head + 8, 'Ii')
    limit = int(re.search(r'COURSE_TREE_LIMIT=(\d+)',
                          (ROOT / 'research/target-test/native/course.c').read_text())[1])
    counts = []
    for index in range(count):
        row, n, stack = objects + 52 * index, 0, []
        if row in data.relocations:
            stack.append(data.pointer(row))
        while stack:
            joint = stack.pop()
            n += 1
            stack += [data.pointer(joint + f) for f in (8, 12) if joint + f in data.relocations]
        counts.append(n)
    return dict(counts=counts, limit=limit, exceeds=max(counts, default=0) > limit)


def course(profile):
    rows = re.findall(r'\| (CKind_\w+) \| `0x([0-9A-Fa-f]+)` / `0x([0-9A-Fa-f]+)` \| `(\w+\.dat)` \| ([^|]+)\|',
                      (ROOT / 'research/target-test/courses.md').read_text())
    for ckind, external, internal, archive, note in rows:
        if int(external, 16) == profile['external_stage'] and int(internal, 16) == profile['stage']:
            # StageData names do not always follow the archive code
            # (grTCLink_StageData loads GrTCl.dat); match the archive path.
            source = stage_data = None
            for path in sorted((SRC / 'melee/gr').glob('grt*.c')):
                match = re.search(r'StageData (\w+) = \{[^;]*?"/' + re.escape(archive) + '"',
                                  path.read_text(), re.S)
                if match:
                    source, stage_data = str(path.relative_to(ROOT)), match.group(1)
                    break
            registered = [name for name, c in COURSES.items() if c.archive == archive]
            return dict(ckind=ckind, stage=profile['stage'], external_kind=profile['external_stage'],
                        archive=archive, source=source, stage_data=stage_data,
                        courses_md_note=note.strip(), registered_as=registered,
                        damaging_surfaces=damaging_surfaces(source, archive),
                        yakumono_records=yakumono_records(archive),
                        flipper_slots=course_items(archive),
                        shared_collision_bindings=shared_collision_bindings(archive),
                        stage_object_sites=stage_object_sites(source),
                        animation_sets=animation_sets(archive),
                        model_joints=model_joint_counts(archive))
    return dict(error='no courses.md row for the profile stage ids')


def reserved_parts(kind):
    """Part indices PlCo reserves for the kind's accessory joints (hazards.md section 5)."""
    from prepare_assets import Archive
    from prepare_skeleton import reserved_parts as parts
    path = ASSETS / 'PlCo.dat'
    if not path.is_file():
        return None
    common = Archive(path.read_bytes())
    table = common.pointer(common.public('ftLoadCommonData') + 16)
    count, = common.read(common.pointer(table + kind * 4) + 8, 'I')
    return parts(common, kind, count)


def asset_report(datfile, dataname):
    try:
        from inspect_fighter_data import Archive
    except ImportError as error:
        return dict(error=str(error))
    path = ASSETS / datfile
    if not path.exists():
        return dict(error=f'{path} absent')
    archive = Archive(path.read_bytes())
    root = archive.public(dataname)
    nulls = [i for i in range(24) if root + 4 * i not in archive.relocations]
    report = dict(archive=datfile, null_root_slots=nulls,
                  unexpected_null_slots={i: ROOT_SLOT_MEANING.get(i, 'unknown')
                                         for i in nulls if i not in EXPECTED_NULL_SLOTS | OPTIONAL_NULL_SLOTS},
                  unexpected_present_slots=[i for i in EXPECTED_NULL_SLOTS if i not in nulls])
    if 9 not in nulls:
        table = archive.pointer(root + 0x24)
        choices = []
        for i in range(8):
            anim, weight = archive.read(table + 8 * i, 'ii')
            choices.append([anim, weight])
            if anim == -1:
                break
        report['wait_choices'] = choices
    # prepare_wait.convert_wait walks each idle Wait script by the original
    # command lengths; a script it cannot walk (an unterminated script, a
    # pointer outside a subroutine call) is a converter limit.
    from prepare_wait import wait_script_commands
    motions = archive.pointer(root + 12)
    unwalkable = {}
    for anim in sorted({c[0] for c in report.get('wait_choices', [])[:-1]} | {2}):
        if motions + anim * 24 + 12 not in archive.relocations:
            continue
        try:
            wait_script_commands(archive, archive.pointer(motions + anim * 24 + 12))
        except ValueError as error:
            unwalkable[anim] = str(error)
    report['wait_unwalkable_scripts'] = unwalkable
    # Each idle motion row's flag word: the kind in the low bits plus the
    # bone-dynamics bits b3/b4 (ftCo_8009E7B4) that prepare_wait.py and
    # skeleton.c carry; any other bit is a converter limit.
    report['wait_motion_flags'] = {
        anim: archive.read(motions + anim * 24 + 16, 'I')[0]
        for anim in sorted({c[0] for c in report.get('wait_choices', [])[:-1]} | {2})}
    parts = archive.pointer(root + 8)
    model_num, vis = archive.read(parts, 'II')
    groups = []
    for slot in range(4):
        lookup, = archive.read(vis + 4 * slot, 'I')
        groups.append(None if not lookup else
                      [archive.read(lookup + 8 * m, 'I')[0] for m in range(model_num)])
    report['visibility'] = dict(model_groups=model_num, variants_per_lookup=groups)
    # Costume texture animations (ftAnim_80070200 binds x8 x8 TObjs; Captain
    # Falcon has none) and the default costume's material animation tree
    # (absent when the source costume row names none).
    texture_count, = archive.read(parts + 8, 'I')
    report['costume_texture_anims'] = texture_count
    costume = ASSETS / datfile.replace('.dat', 'Nr.dat')
    if costume.exists():
        report['costume_matanim'] = any(
            s['name'].endswith('_matanim_joint')
            for s in Archive(costume.read_bytes()).info['public_symbols'])
    # Native decoder limits as of the Pikachu port; each exceeded limit is a
    # generalization to make in the converter and decoder before the first run.
    limits = []
    choices = report.get('wait_choices', [])
    if len(choices) > 16 or any(c[0] != i + 2 for i, c in enumerate(choices[:-1])):
        limits.append('Wait choice table has more than 15 idle motions or non-consecutive ids '
                      '(skeleton.c WAIT_CHOICE_ROWS_MAX, prepare_wait.py ids 2..N)')
    if not 1 <= model_num <= 11:
        limits.append(f'{model_num} visibility models (original bound 11, ftParts_8007487C; '
                      'scene_plco.c NATIVE_VIS_MODEL_MAX)')
    if any(count > 8 for lookup in groups if lookup for count in lookup):
        limits.append('a visibility lookup has more than 8 variants '
                      '(scene_plco.c NATIVE_VIS_VARIANT_MAX)')
    if texture_count > 5:
        limits.append(f'{texture_count} costume texture animations (CostumeTObjList holds 5; '
                      'scene_plco.c fighter_texture_indices)')
    if unwalkable:
        limits.append(f'Wait main scripts prepare_wait.wait_script_commands cannot walk: {unwalkable}')
    odd_flags = {anim: hex(flags) for anim, flags in report['wait_motion_flags'].items()
                 if anim != 2 and flags & ~0x1800003F}
    if odd_flags:
        limits.append(f'idle motion flag bits beyond the kind and b3/b4: {odd_flags} '
                      '(prepare_wait.py, skeleton.c Wait motion attributes)')
    if archive.size > 0x80000:
        limits.append(f'{datfile} data is {archive.size} bytes (package.h NATIVE_FIGHTER_ARCHIVE_MAX 0x80000)')
    if 10 not in nulls:
        squat = archive.pointer(root + 0x28)
        rows = []
        for index in range(16):
            anim_id, weight = archive.read(squat + 8 * index, 'ii')
            rows.append((anim_id, weight))
            if anim_id == -1:
                break
        report['squat_wait_choices'] = rows
        if rows[-1][0] != -1 or sum(w for _, w in rows[:-1]) != 100:
            limits.append('SquatWait choice table is unterminated within 16 rows or its weights '
                          'do not sum to 100 (scene_plco.c fighter_squat_choices)')
    from prepare_wait import unrelocated_article_models
    if 18 not in nulls:
        # The table holds no count, and slots can be null: it runs up to the
        # next word some pointer or a public symbol targets, which in every
        # fighter archive is the ftData root that follows it (as
        # prepare_wait.part_anim_counts bounds its lists).
        targets = {archive.read(slot, 'I')[0] for slot in archive.relocations}
        targets |= {symbol['data_offset'] for symbol in archive.info['public_symbols']}
        table, slots = archive.pointer(root + 0x48), 1
        while slots < 16 and table + 4 * slots not in targets:
            slots += 1
        mask = unrelocated_article_models(archive, root, slots)
        report['unrelocated_article_models'] = [i for i in range(slots) if mask >> i & 1]
    dynamics = archive.pointer(root + 0x2C)
    chains, = archive.read(dynamics, 'I')
    report['dynamics_chains'] = chains
    report['dynamics_per_motion'] = dynamics + 16 in archive.relocations
    if report['dynamics_per_motion'] and chains == 0:
        limits.append('per-motion bone dynamics table without chains '
                      '(scene_plco.c decode_fighter_dynamic_motions rejects it)')
    shield = archive.pointer(root + 0x20) if root + 0x20 in archive.relocations else None
    stack, references = ([archive.pointer(shield)] if shield is not None and shield in archive.relocations else []), False
    while stack:
        joint = stack.pop()
        references |= any(joint + k in archive.relocations for k in (0, 0x10, 0x38, 0x3C))
        stack += [archive.pointer(joint + k) for k in (8, 12) if joint + k in archive.relocations]
    if references:
        limits.append('shield pose joints carry class/display/envelope/robj references '
                      '(scene_plco.c decode_shield_joint accepts none)')
    report['exceeds_native_limits'] = limits
    code = datfile[len('Pl'):-len('.dat')]
    report['companions'] = {name: (ASSETS / name).exists()
                            for name in (f'Pl{code}Nr.dat', f'Pl{code}AJ.dat')}
    return report


def kind_branches(kind_name, own_dirs):
    """Compiled original units (outside the fighter's own directories) that branch on this kind."""
    compiled = set(whole_units.UNITS)
    hits = {}
    for path in (SRC / 'melee').rglob('*.c'):
        rel = str(path.relative_to(ROOT))
        if any(rel.startswith(d) for d in own_dirs):
            continue
        lines = [i + 1 for i, line in enumerate(path.read_text(errors='replace').splitlines())
                 if re.search(rf'\b{kind_name}\b', line)]
        if lines:
            hits[rel] = dict(lines=lines[:12], compiled_whole=rel in compiled)
    return dict(sorted(hits.items(), key=lambda item: not item[1]['compiled_whole']))


def stack_slot_hacks(unit, text):
    """Pointer arithmetic around a local: a matching hack that aims a store at a
    neighbouring GameCube stack slot (mpLib_80056C54's `sqrt_tmp - 4`). On the
    host the write lands outside the local."""
    arrays = set(re.findall(r'\b\w+\s+(\w+)\s*\[\s*\d+\s*\]\s*(?:=[^;]*)?;', text))
    findings = [dict(unit=unit, kind='store before a local array',
                     detail=f'{match.group(0)}: aims at the original stack layout; point it into the array')
                for match in re.finditer(r'\b(\w+)\s*-\s*\d+\s*\)', text) if match.group(1) in arrays]
    # `*(&y + 6)` reaches past a scalar local (itlinkhookshot.c's sqrtf helper).
    findings += [dict(unit=unit, kind='store past a local',
                      detail=f'{match.group(0)}: aims at the original stack layout; use the local itself')
                 for match in re.finditer(r'\*\s*\(\s*&\s*\w+\s*[+-]\s*\d+\s*\)', text)]
    # `(f32*) &table + i` reads a neighbouring definition at its GameCube offset
    # from a table of another type (the stuck arrow's wobble reads it_803F6A84
    # 23 floats past the state table it_803F6A28, which holds pointers).
    findings += [dict(unit=unit, kind='scalar view over a table at an offset',
                      detail=f'{match.group(0)}: reads past {match.group(1)} at a GameCube offset; '
                             'index the neighbouring definition directly')
                 for match in re.finditer(r'\(\s*(?:f32|float|s32|u32|int)\s*\*\s*\)\s*&\s*(\w+)\s*\+', text)]
    return findings


def shared_stack_slot_hacks(item_units=()):
    """stack_slot_hacks over the shared whole units and the fighter's item
    units, as compiled."""
    findings = []
    for unit in sorted(set(whole_units.UNITS) | set(item_units)):
        text = (ROOT / unit).read_text(errors='replace')
        for original, replacement, _, *count in whole_units.PATCHES.get(unit, ()):
            text = text.replace(original, replacement)
        findings += stack_slot_hacks(unit, text)
    return findings


def _item_var_fields(struct):
    """Top-level (name, offset, size) of an item-variable struct, as
    (host, GameCube) lists, laid out through the host header overrides."""
    out = []
    for target in (None, 'powerpc-unknown-eabi'):
        ci, record = attribute_layout._parse(struct, ('melee/it/types.h',), '', target)
        out.append([(f.spelling, f.get_field_offsetof() // 8, f.type.get_canonical().get_size())
                    for f in record.get_fields()])
    return out


def item_var_aliasing(item_units):
    """Article units whose item-variable variants alias differently on the host.

    `Item::xDD4_itemVar` overlays per-item structs. A unit uses the variants it
    names and those written by shared compiled item functions it calls
    (it_8027CE64 stores gamewatch.attr for every Game & Watch article). A field
    pair that overlaps on one target but not the other changes what a write
    clobbers."""
    types_h = (SRC / 'melee/it/types.h').read_text()
    union = types_h[:types_h.index('} xDD4_itemVar;')]
    union = union[union.rindex('union Item_ItemVars {'):]
    variants = {name.strip(): m.group(1) for m in re.finditer(r'^\s*(\w+)\s+([\w\s,]+);', union, re.M)
                for name in m.group(2).split(',')}
    writers = {}
    for unit in whole_units.UNITS:
        if not unit.startswith('src/melee/it/'):
            continue
        text = (ROOT / unit).read_text(errors='replace')
        for m in re.finditer(r'^\w[\w\s\*]*?\b(\w+)\s*\([^;{]*\)\s*\{', text, re.M):
            body = function_body(text, m.group(1)) or ''
            used = set(re.findall(r'xDD4_itemVar\.(\w+)', body))
            if used:
                writers[m.group(1)] = used
    findings, layouts = [], {}
    for unit in item_units:
        text = (ROOT / unit).read_text(errors='replace')
        used = set(re.findall(r'xDD4_itemVar\.(\w+)', text))
        for function, names in writers.items():
            if re.search(rf'\b{function}\s*\(', text):
                used |= names
        used = sorted(v for v in used if v in variants)
        for i, a in enumerate(used):
            for b in used[i + 1:]:
                if variants[a] == variants[b]:
                    continue
                for v in (a, b):
                    if variants[v] not in layouts:
                        layouts[variants[v]] = _item_var_fields(variants[v])
                (ha, ga), (hb, gb) = layouts[variants[a]], layouts[variants[b]]
                for (fa, ho_a, hs_a), (_, go_a, gs_a) in zip(ha, ga):
                    for (fb, ho_b, hs_b), (_, go_b, gs_b) in zip(hb, gb):
                        host = ho_a < ho_b + hs_b and ho_b < ho_a + hs_a
                        guest = go_a < go_b + gs_b and go_b < go_a + gs_a
                        if host != guest:
                            findings.append(dict(
                                unit=unit, kind='pointer in an item-variable union',
                                detail=f'{a}.{fa} and {b}.{fb} {"overlap" if host else "do not overlap"} '
                                       f'on the host but {"do" if guest else "do not"} on the GameCube; '
                                       'give the wider field its GameCube width (build_host_headers.HEADERS)'))
    return findings


def _host_source(path):
    """A source or header as the build compiles it (host patches applied)."""
    text = (ROOT / path).read_text(errors='replace')
    if path in build_host_headers.HEADERS:
        text = build_host_headers.apply(path, text)
    text = whole_units.apply_patches(path, text) if path in whole_units.PATCHES else text
    return _COMMENT.sub(' ', text)


def _split_args(text):
    args, depth, current = [], 0, ''
    for ch in text:
        depth += ch in '(['
        depth -= ch in ')]'
        if ch == ',' and depth == 0:
            args.append(current.strip())
            current = ''
        else:
            current += ch
    return args + [current.strip()] if current.strip() or args else args


def _call_args(text, start):
    depth, j = 1, start
    while depth and j < len(text):
        depth += text[j] == '('
        depth -= text[j] == ')'
        j += 1
    return _split_args(text[start:j - 1])


# A declaration or definition: a return type, then the name at statement start.
_PROTOTYPE = re.compile(r'^[ \t]*(?:static\s+|inline\s+|extern\s+)*\w[\w \t]*?[\s\*]+(\w+)\s*\(([^;{}()]*)\)\s*[;{]', re.M)
_COMMENT = re.compile(r'/\*.*?\*/|//[^\n]*', re.S)
_BOOL_PARAM = re.compile(r'\s*(?:const\s+)?bool\s+(\w+)\s*$|\s*(?:const\s+)?bool\s*$')


def bool_value_params(units):
    """Values a host _Bool would narrow: MWCC bool is a 4-byte int.

    A `bool` parameter that receives a script command field or an arithmetic or
    indexed value, or that its function uses as a number, carries more than 0
    and 1 on the GameCube (Roy's Blazer passes a 16-frame colour lifetime through
    ftCo_800BFFD0's bool). Scans the fighter's units and the shared compiled
    sources, after the host patches, so fixed parameters drop out."""
    import build_skeleton
    shared = set(whole_units.UNITS) | {s for s in build_skeleton.ENGINE + build_skeleton.EXTRA + build_skeleton.LOCAL
                                       if s.startswith('src/') and s.endswith('.c')}
    bools = {}
    for header in (SRC / 'melee').rglob('*.h'):
        for m in _PROTOTYPE.finditer(_host_source(str(header.relative_to(ROOT)))):
            bools.setdefault(m.group(1), [bool(_BOOL_PARAM.fullmatch(p)) for p in _split_args(m.group(2))])
    findings = []
    for unit in sorted(set(units) | shared):
        text = _host_source(unit)
        local = dict(bools)
        for m in _PROTOTYPE.finditer(text):
            local[m.group(1)] = [bool(_BOOL_PARAM.fullmatch(p)) for p in _split_args(m.group(2))]
        for m in re.finditer(r'^\w[\w \t\*]*?\b(\w+)\s*\(([^;{}()]*)\)\s*\{', text, re.M):
            body = function_body(text, m.group(1))
            for param in _split_args(m.group(2)):
                b = _BOOL_PARAM.fullmatch(param)
                if b and b.group(1) and re.search(
                        rf'\[\s*{b.group(1)}\s*\]|\b{b.group(1)}\s*[<>]=?\s*-|\b{b.group(1)}\s*[-+*/%](?![-+=])'
                        rf'|[-+*/%]\s*{b.group(1)}\b(?!\s*=)', body):
                    findings.append(dict(unit=unit, kind='bool parameter carrying a number',
                                         detail=f'{m.group(1)} uses {b.group(1)} as a number; give it its '
                                                'GameCube int type (whole_units.PATCHES and the prototype)'))
        for c in re.finditer(r'\b(\w+)\s*\(', text):
            flags = local.get(c.group(1))
            if not flags or re.search(r'(?:bool|void|int|s32|\*)\s*$', text[max(0, c.start() - 30):c.start()]):
                continue
            args = _call_args(text, c.end())
            if len(args) != len(flags):
                continue
            for flag, arg in zip(flags, args):
                if flag and (re.search(r'x8\.u->|cmd->', arg) or re.search(r'[^-]\s[-+*%]\s|\[', arg)):
                    findings.append(dict(unit=unit, kind='bool parameter carrying a number',
                                         detail=f'{c.group(1)}(... {arg} ...) passes a non-boolean value into a '
                                                'bool parameter; give it its GameCube int type'))
    return findings


def mv_hazards(units):
    """Motion-variable patterns that change meaning on the 64-bit little-endian host.

    Units and headers are read as the build compiles them, after
    whole_units.PATCHES and build_host_headers.HEADERS, so fixed hazards drop out.
    """
    findings = []
    headers = sorted({str(p.relative_to(ROOT)) for u in units for p in (ROOT / u).parent.glob('types.h')})
    host = {h: build_host_headers.apply(h, (ROOT / h).read_text()) if h in build_host_headers.HEADERS
            else (ROOT / h).read_text() for h in headers}
    bool_fields = {(m.group(2), f) for text in host.values()
                   for m in re.finditer(r'\{([^{}]*)\}\s*(\w+)\s*;', text)
                   for f in re.findall(r'\bbool\s+(\w+)\s*;', m.group(1))}
    for unit in units:
        text = (ROOT / unit).read_text(errors='replace')
        for original, replacement, _, *count in whole_units.PATCHES.get(unit, ()):
            text = text.replace(original, replacement)
        variants = {}
        for owner, variant in re.findall(r'\bmv\.(\w+)\.(\w+)\.', text):
            variants.setdefault(owner, set()).add(variant)
        for owner, names in variants.items():
            if len(names) > 1:
                findings.append(dict(unit=unit, kind='several motion-variable structs in one unit',
                                     detail=f'mv.{owner}: {sorted(names)}; check that every alias '
                                            'keeps its GameCube offset and width on the host'))
        findings += stack_slot_hacks(unit, text)
        # A pad-and-field struct cast over a data table reads a neighbouring
        # definition at its GameCube offset (Kirby's Stone vector,
        # ftKb_Init_803CB490_layout); host data is not laid out that way.
        for layout, table in sorted(set(re.findall(r'\(\s*struct\s+(\w+)\s*\*\s*\)\s*(\w+)\s*;', text))):
            body = re.search(rf'struct\s+{layout}\s*\{{([^{{}}]*)\}}', text)
            if body and re.search(r'\bpad\w*\s*\[', body.group(1)):
                findings.append(dict(unit=unit, kind='padded layout cast over a data table',
                                     detail=f'(struct {layout}*) {table} reads past {table} at a GameCube '
                                            'offset; read the neighbouring definition directly'))
        # The attribute block read through a Fighter* (Link's spin-attack landing
        # lag is `fp->facing_dir1`, attribute +0x30): the host Fighter layout
        # moves every field.
        for match in re.finditer(r'\bFighter\s*\*\s*\w+\s*=\s*[^;]*\b(?:dat_attrs|ext_attr)\s*;', text):
            findings.append(dict(unit=unit, kind='attribute block read as a Fighter',
                                 detail=f'{match.group(0).strip()}: each field read is an attribute at its '
                                        'GameCube Fighter offset; read it through the attribute struct'))
        for match in re.finditer(r'\bmv\.\w+\.(\w+)\.(\w+)\s*=\s*(-?\d+)\s*;', text):
            if int(match.group(3)) not in (0, 1) and (match.group(1), match.group(2)) in bool_fields:
                findings.append(dict(unit=unit, kind='integer stored in a bool motion variable',
                                     detail=f'{match.group(0).strip()} (MWCC bool is an int; a host _Bool stores 1)'))
    reversed_structs = {s for e in build_host_headers.HEADERS.values() for s, _ in e.get('reverse_bitfields', ())}
    for header, text in host.items():
        for union in re.finditer(r'union\s+(\w+)\s*\{', text):
            body = text[union.end() - 1:build_host_headers._block(text, union.end() - 1)]
            # UNK_T is a pointer typedef: Yoshi's guard vars hid one.
            pointer = re.search(r'(?:\b\w+\s*\*|\bUNK_T)\s*\w+\s*;', body)
            if pointer:
                findings.append(dict(unit=header, kind='pointer inside a motion-variable union',
                                     detail=f'union {union.group(1)}: {pointer.group(0)} is 8 bytes on the host; '
                                            'fields after it no longer alias the GameCube offsets'))
            structs = set(re.findall(r'struct (\w+)\s*\{[^{}]*:\s*\d+\s*;', body))
            if structs - reversed_structs and re.search(r'\b(s32|u32|int)\s+\w+;', body):
                findings.append(dict(unit=header, kind='integer/bit-field union',
                                     detail=f'union {union.group(1)} pairs an integer with bit-fields '
                                            f'{sorted(structs - reversed_structs)}; check where the integer comes from'))
    # Every struct the units read the attribute block through must keep the
    # archive's word offsets on the host (Yoshi's ftYs_DatAttrs had UNK_T fields).
    views = {}
    for unit in units:
        text = (ROOT / unit).read_text(errors='replace')
        for view in re.findall(r'\b(\w+)\s*\*\s*\w+\s*=\s*(?:\(\s*\w+\s*\*\s*\)\s*)?'
                               r'[\w>.\-\[\]]*(?:dat_attrs|ext_attr)\b', text):
            views.setdefault(view, unit)
    for view, unit in sorted(views.items()):
        if view in ('void', 'u8', 's32', 'u32', 'f32', 'float'):
            continue
        try:
            attribute_layout.layout(view, ('melee/ft/types.h', attribute_layout.declaring_header(view)))
        except attribute_layout.NotWordTyped as error:
            findings.append(dict(unit=unit, kind='attribute view',
                                 detail=f'{view}: {error}; the host moves every later field'))
        except ValueError:
            pass
    findings = [dict(f) for f in {tuple(sorted(f.items())): f for f in findings}.values()]
    for finding in findings:
        patches = (whole_units.PATCHES.get(finding['unit'], [])
                   + build_host_headers.HEADERS.get(finding['unit'], {}).get('patches', []))
        if patches:
            finding['existing_host_patches'] = list(dict.fromkeys(patch[2] for patch in patches))
    return findings


def mapping_rows():
    """player.c ftMapping_list rows by character kind: (kind, second kind,
    has_transformation) as enum names."""
    text = (SRC / 'melee/pl/player.c').read_text()
    body = text[text.index('ftMapping ftMapping_list[ChKind_Max] = {'):]
    return re.findall(r'\{\s*(\w+),\s*(\w+)(?:,\s*(\w+))?\s*\}', body[:body.index('};')])


def fighter_kind_names():
    kinds = (SRC / 'melee/ft/forward.h').read_text()
    kinds = kinds[kinds.index('typedef enum FighterKind {'):]
    return re.findall(r'^\s*/\*[^*]*\*/\s*(Ft_Kind_\w+),', kinds[:kinds.index('}')], flags=re.M)


def form_profile(profiles, form):
    """A held-A form's profile (definitions.HELD_A_FORMS): its base selection's
    clock and course, with the character and fighter kind of the base row's
    second kind, which fn_8016D8AC (gmvs.c) swaps in."""
    from definitions import HELD_A_FORMS
    base = next(b for b, f in HELD_A_FORMS.items() if f == form)
    profile = dict(profiles[base], name=form, form_of=base)
    rows = mapping_rows()
    second = rows[profile['ckind']][1]
    profile['ftkind'] = fighter_kind_names().index(second)
    profile['ckind'] = next(i for i, row in enumerate(rows) if row[0] == second)
    return profile


def sub_fighter(ckind):
    """The second kind Player_80031AD0 creates for this selection (player.c
    ftMapping_list), with whether a definitions.SUB_FIGHTERS row loads it."""
    _, extra, transformation = mapping_rows()[ckind]
    if extra == '0xFF':
        return None
    kind = fighter_kind_names().index(extra)
    return dict(kind_name=extra, kind=kind, has_transformation=transformation == 'true',
                registered=[name for name, d in LOADED_FIGHTERS.items() if d.kind == kind])


def known_blockers(kind, kind_name, tables, defs, own_dir, sub=None):
    """Blockers the project already tracks (native-plan.md roadmap, fighter-extension.md)."""
    blockers = []
    try:
        attribute_layout.special_float_words(kind)
    except Exception as error:  # attribute_layout raises its own NotWordTyped/ValueError
        blockers.append(f'special attributes are not word-typed ({type(error).__name__}: {error}); '
                        'the struct needs a word-typed definition before registration')
    if sub and not sub['registered']:
        role = 'asleep' if sub['has_transformation'] else 'as an active partner'
        blockers.append(f'{sub["kind_name"]} is created {role} beside this fighter (Player_80031AD0) and '
                        'its spawn draws shared RNG: register it in definitions.SUB_FIGHTERS and name it as '
                        "this fighter's FighterRuntime.sub_fighter (references/hazards.md: sub-fighters)")
    for partner in PARTNER_KINDS.get(kind_name, ()):
        if not sub or partner != sub['kind_name']:
            blockers.append(f'{partner} runs with or replaces this fighter (fighters.md: forms and partners)')
    return blockers


def article_item_calls(onload_body, defs):
    """Item units of the articles OnLoad registers by kind name, and the
    functions they call in other kind-specific item units (Ness's Yo-Yo runs
    its string on the ItemLink chains in Link's itlinkhookshot.c). Article
    kinds that come from special attributes (Fox's) are not named here."""
    from test_article_survey import item_sources
    from build_projectile import _item_kinds
    kinds = _item_kinds(ROOT)
    sources = item_sources()
    units = sorted({str(sources[kinds[name]].relative_to(ROOT))
                    for name in set(re.findall(r'\b(It_Kind_\w+)', onload_body))
                    if name in kinds and kinds[name] in sources})
    calls = {}
    for unit in units:
        text = strip_comments((ROOT / unit).read_text(errors='replace'))
        for name in set(re.findall(r'\b(it\w+)\s*\(', text)):
            where = defs.get(name)
            if where and '/it/kinds/' in where and where not in units:
                calls.setdefault(where, set()).add(name)
    whole = set(whole_units.UNITS)
    extracted = {(path, name) for runtime in FIGHTER_RUNTIME.values()
                 for path, names in runtime.extractions + runtime.init_helpers for name in names}
    return units, {unit: dict(functions=sorted(names), compiled_whole=unit in whole,
                              missing=sorted(n for n in names if unit not in whole and (unit, n) not in extracted))
                   for unit, names in sorted(calls.items())}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--fighter', required=True,
                        help='random-CSS profile key (e.g. pikachu, dr-mario) or held-A form (sheik)')
    parser.add_argument('--course', choices=COURSES, help='explicit target course for a mismatch')
    parser.add_argument('--output', type=Path, help='also write the full report as JSON')
    args = parser.parse_args()

    profiles = json.loads(PROFILES.read_text())['profiles']
    from definitions import HELD_A_FORMS
    if args.fighter in HELD_A_FORMS.values():
        profile = form_profile(profiles, args.fighter)
    elif args.fighter in profiles:
        profile = profiles[args.fighter]
    elif args.fighter in FIGHTERS and args.course:
        selection = FIGHTERS[args.fighter].selection
        profile = dict(ckind=selection, ftkind=fighter_kind_names().index(mapping_rows()[selection][0]),
                       status='forced pairing')
    else:
        sys.exit(f'unknown profile {args.fighter}; choose from '
                 f'{sorted(profiles) + sorted(HELD_A_FORMS.values())}')
    if args.course:
        chosen = COURSES[args.course]
        profile = dict(profile, stage=chosen.stage, external_stage=chosen.external_kind)
    forward = (SRC / 'melee/ft/forward.h').read_text()
    kind = profile['ftkind']
    kind_name = enum_names(forward, 'FighterKind')[kind]
    ftdata = (SRC / 'melee/ft/ftdata.c').read_text()
    tables = kind_tables(ftdata, kind)
    defs = definition_index()

    motion_table = tables.get('ftData_CharacterStateTables')
    datname = re.search(r'\{\s*(\w+),\s*(\w+)\s*\}', tables.get('ftData_803C1F40', '')) if tables.get('ftData_803C1F40') else None
    strings = {}
    for path in KINDS.rglob('*.c'):
        strings.update(re.findall(r'char (\w+)\[\] = "([^"]+)";', path.read_text(errors='replace')))
    datfile = strings.get(datname.group(1)) if datname else None
    dataname = strings.get(datname.group(2)) if datname else None
    code = datfile[len('Pl'):-len('.dat')] if datfile else None

    # Kind hooks: every per-kind callback this fighter installs.
    hooks = {}
    for table, entry in tables.items():
        name = entry.lstrip('&')
        if re.fullmatch(r'ft\w+', name) and table not in ('ftData_803C1F40',):
            hooks[table] = dict(function=name, source=defs.get(name))
    source = defs.get(motion_table) or next(
        (str(p.relative_to(ROOT)) for p in KINDS.rglob('*.c')
         if motion_table and re.search(rf'MotionState {motion_table}\[', p.read_text(errors='replace'))), None)

    if motion_table == 'NULL':
        motion_table = None
        source = defs[tables['ftData_OnLoad']]

    # Units: the fighter's own directory, plus every unit its motion table and
    # hooks dispatch into (family code such as ftPikachu for Pichu).
    own_dir = str(Path(source).parent) + '/' if source else None
    table_text = (ROOT / source).read_text() if source else ''
    table_body = table_text[table_text.find(f'MotionState {motion_table}['):] if motion_table else ''
    table_body = table_body[:table_body.find('\n};')]
    callbacks = sorted(set(re.findall(r'\b(ft[A-Z][a-z]\w*_\w+)\b', table_body)) - {motion_table})
    # Common engine units (ftCommon, ft/*.c) are shared by every fighter and
    # ported through the common tables; only kind units are fighter work.
    def kind_unit(path):
        return path and '/kinds/' in path and '/ftCommon/' not in path
    callback_units = {defs[c] for c in callbacks if kind_unit(defs.get(c))}
    hook_units = {h['source'] for h in hooks.values() if kind_unit(h['source'])}
    own_units = sorted(str(p.relative_to(ROOT)) for p in (ROOT / own_dir).glob('*.c')) if own_dir else []
    family_units = sorted((callback_units | hook_units) - set(own_units))
    cross_calls = {}
    for unit in own_units:
        # Comments name look-alike functions (ftpurin.c's @todo cites
        # ftKb_SpecialN_800EFB4C); only code references are calls.
        text = strip_comments((ROOT / unit).read_text(errors='replace'))
        for name in set(re.findall(r'\b(ft[A-Z][a-z]\w*_\w+)\b', text)):
            where = defs.get(name)
            if where and '/ftCommon/' not in where and not where.startswith(own_dir) and '/kinds/' in where:
                cross_calls.setdefault(where, set()).add(name)
    # Reverse family: other fighters' units that use this fighter's functions
    # (Dr. Mario reads ftMr_Init_OnLoadForDrMario from Mario's unit).
    own_functions = {name for name, where in defs.items() if own_dir and where.startswith(own_dir)}
    used_by = {}
    for path in KINDS.rglob('*.c'):
        rel = str(path.relative_to(ROOT))
        if own_dir and rel.startswith(own_dir) or '/ftCommon/' in rel:
            continue
        names = own_functions & set(re.findall(r'\b(ft[A-Z][a-z]\w*_\w+)\b',
                                               strip_comments(path.read_text(errors='replace'))))
        if names:
            used_by[rel] = sorted(names)
    onload = hooks.get('ftData_OnLoad', {})
    onload_body = function_body((ROOT / onload['source']).read_text(errors='replace'),
                                onload['function']) if onload.get('source') else ''
    article_units, article_calls = article_item_calls(onload_body, defs)
    # Item units that branch on this fighter's item kinds, including the ones
    # OnLoad registers under kinds read from its special attributes.
    item_family = kind_name[len('Ft_Kind_'):]
    item_units = sorted(set(article_units) | {
        str(p.relative_to(ROOT)) for p in (SRC / 'melee/it/kinds').glob('*.c')
        if re.search(rf'\bIt_Kind_{item_family}_\w+', p.read_text(errors='replace'))})
    # OnLoad attaching an accessory joint from its article table (Link's
    # equipment, ftParts_800753D4) makes that slot a bare HSD_Joint.
    joint_slots = {int(m) for m in re.findall(r'ftParts_800753D4\([^;]*\[(\d+)\]\s*\)', onload_body)}
    # Fighter code can also read slots directly (Sheik's chain poses her arm
    # from two bare joint trees); OnLoad registers only the articles.
    from test_article_survey import article_slot_reads
    slot_reads = article_slot_reads(own_units)
    joint_slots = sorted(joint_slots | {slot for slot, reads in slot_reads.items() if any(j for _, j in reads)})
    owners = registered_sources()
    # Target Test can rewrite the CSS selection before setup (gm_801B6428 makes
    # the Ice Climbers solo Popo); a registered definition records the result.
    selection = FIGHTERS[args.fighter].selection if args.fighter in FIGHTERS else profile['ckind']
    units = sorted(set(own_units) | set(family_units))
    unit_report = [dict(unit=u, role='own' if u in own_units else 'family/dispatched',
                        registered_by=owners.get(u, [])) for u in units]
    own_dirs = sorted({str(Path(u).parent) + '/' for u in units})

    report = dict(
        fighter=args.fighter, registered=args.fighter in FIGHTERS,
        profile=dict(status=profile['status'], ckind=profile['ckind'], ftkind=kind,
                     kind_name=kind_name),
        definition=dict(selection=profile['ckind'], kind=kind, code=code, datfile=datfile,
                        dataname=dataname, source=source, motion_table=motion_table,
                        symbol=dataname[len('ftData'):] if dataname else None),
        course=course(profile),
        effect=effect_bank(ftdata, (SRC / 'melee/ef/efasync.c').read_text(), kind),
        units=unit_report,
        cross_kind_calls={k: sorted(v) for k, v in cross_calls.items()},
        used_by_other_fighters=used_by,
        article_item_units=article_units,
        article_cross_unit_calls=article_calls,
        sub_fighter=sub_fighter(selection),
        known_blockers=known_blockers(kind, kind_name, tables, defs, own_dir, sub_fighter(selection)),
        reserved_parts=reserved_parts(kind),
        joint_slots=joint_slots,
        article_slot_reads={slot: sorted({f for f, _ in reads}) for slot, reads in slot_reads.items()},
        kind_hooks=hooks,
        null_kind_tables=sorted(t for t, e in tables.items() if e == 'NULL'),
        assets=asset_report(datfile, dataname) if datfile else dict(error='no dat filename'),
        kind_branches_outside_own_units={k: kind_branches(k, own_dirs)
                                         for k in (kind_name, *PARTNER_KINDS.get(kind_name, ()))},
        host_layout_hazards=mv_hazards(units) + shared_stack_slot_hacks(item_units)
                            + item_var_aliasing(item_units) + bool_value_params(units + item_units),
        cases=sorted(p.name.removesuffix('-case') for p in (LOCAL / 'phase5').glob(f'{args.fighter}-*-case')),
    )
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + '\n')

    d, c, e, a = report['definition'], report['course'], report['effect'], report['assets']
    print(f"== {args.fighter}: {kind_name} (kind {kind}, CSS {d['selection']}), profile {profile['status']}, "
          f"{'registered' if report['registered'] else 'not registered'}")
    print(f"definition: code {d['code']} symbol {d['symbol']} source {d['source']} table {d['motion_table']}")
    print(f"course: {c.get('archive')} stage {c.get('stage')}/{c.get('external_kind')} "
          f"{c.get('stage_data')} in {c.get('source')} ({c.get('courses_md_note')})"
          + (' DAMAGING SURFACES: hazard hits reach damage and knockback (hazards.md §5)'
             if c.get('damaging_surfaces') else ''))
    if (c.get('yakumono_records') or {}).get('exceeds'):
        print(f"  exceeds native limit: {c['yakumono_records']['count']} yakumono_param hit records > "
              f"course.c YAKU_HIT_COUNT {c['yakumono_records']['limit']}")
    if c.get('flipper_slots'):
        print(f"  course flippers at semantic slots {c['flipper_slots']} (definitions.COURSE_ITEMS, hazards.md §13)")
    if c.get('shared_collision_bindings'):
        print(f"  collision joints bound by several map objects {c['shared_collision_bindings']} (last binding wins)")
    if c.get('stage_object_sites'):
        print(f"  course creates stage-object items via {c['stage_object_sites']} before the targets "
              "(definitions.STAGE_ITEMS, hazards.md §13)")
    if c.get('animation_sets'):
        print(f"  map objects with several animation sets {c['animation_sets']} (hazards.md §5)")
    if (c.get('model_joints') or {}).get('exceeds'):
        print(f"  exceeds native limit: map object joints {c['model_joints']['counts']} > "
              f"course.c COURSE_TREE_LIMIT {c['model_joints']['limit']}")
    if e.get('bank') is None:
        print('effect: no fighter effect bank (ftData_UnkBytePerCharacter is -1)')
    else:
        print(f"effect: bank {e['bank']} {e['archive']} {e['table']}"
              + (f" shared with {e['registered_users']}" if e['registered_users'] else ''))
    print('units:')
    for u in unit_report:
        print(f"  {u['role']:18} {u['unit']}" + (f"  [compiled for {', '.join(u['registered_by'])}]" if u['registered_by'] else ''))
    if report['cross_kind_calls']:
        print('calls into other fighters\' units:')
        for unit, names in report['cross_kind_calls'].items():
            print(f"  {unit}: {', '.join(names[:6])}{' ...' if len(names) > 6 else ''}")
    for unit, row in article_calls.items():
        names = row['functions']
        if row['compiled_whole']:
            status = 'compiled whole'
        elif not row['missing']:
            status = 'extracted by a registered fighter'
        else:
            status = f"{len(row['missing'])} not compiled: compile or extract, hazards.md §9"
        print(f"article item units call into {unit} ({status}): "
              f"{', '.join(names[:6])}{' ...' if len(names) > 6 else ''}")
    if used_by:
        print('used by other fighters\' units:')
        for unit, names in used_by.items():
            print(f"  {unit}: {', '.join(names[:6])}{' ...' if len(names) > 6 else ''}")
    sub = report['sub_fighter']
    if sub:
        print(f"sub-fighter: {sub['kind_name']} (kind {sub['kind']}) created "
              f"{'asleep' if sub['has_transformation'] else 'as a partner'} beside this fighter, "
              f"{'registered as ' + ', '.join(sub['registered']) if sub['registered'] else 'not registered'}")
    for blocker in report['known_blockers']:
        print(f"known blocker: {blocker}")
    if report.get('reserved_parts'):
        print(f"reserved accessory parts {report['reserved_parts']}: no costume joint (supported; native part "
              "loops skip them, hazards.md §5)")
    if report['joint_slots']:
        registered = FIGHTER_RUNTIME[args.fighter].joint_slots if args.fighter in FIGHTER_RUNTIME else ()
        print(f"article slots {report['joint_slots']} hold a bare joint OnLoad attaches or fighter code reads: list them in "
              f"FighterRuntime.joint_slots ({'registered' if set(report['joint_slots']) <= set(registered) else 'not registered'}, hazards.md §5)")
    slots = FIGHTER_RUNTIME[args.fighter].article_slots if args.fighter in FIGHTER_RUNTIME else None
    for slot, functions in sorted(report['article_slot_reads'].items()):
        print(f"article slot {slot} read by {', '.join(functions)}"
              + ('' if slots is None or slot < slots else
                 f": outside the registered {slots} article slots; read the use and register the slot or "
                 "confirm the path is unreachable"))
    callbacks = tables.get('ftData_UnkCallbackPairs0', 'NULL')
    if re.search(r'\bft\w+', callbacks):
        # skeleton.c's texture wrappers run the pair; the build generates the
        # table from ftdata.c, so the callbacks must be extracted.
        print(f"texture callbacks {callbacks}: extract them from the fighter's main unit")
    print('kind hooks: ' + ', '.join(f"{t.replace('ftData_', '')}={h['function']}" for t, h in hooks.items()))
    if 'error' in a:
        print(f"assets: {a['error']}")
    else:
        print(f"assets: null root slots {a['null_root_slots']}; unexpected {a['unexpected_null_slots'] or 'none'}; "
              f"wait choices {a.get('wait_choices', 'null table')}; squat choices {a.get('squat_wait_choices', 'null table')}; visibility {a['visibility']}; "
              f"costume texture anims {a['costume_texture_anims']}, matanim {a.get('costume_matanim', 'unknown')}")
        for limit in a['exceeds_native_limits']:
            print(f"  exceeds native limit: {limit}")
        if a.get('unrelocated_article_models'):
            print(f"  article slots {a['unrelocated_article_models']} hold an unrelocated -1 model joint word "
                  "(packaged as BTTAUM1; the spawn stops, hazards.md §5)")
    for name, branches in report['kind_branches_outside_own_units'].items():
        compiled = [k for k, v in branches.items() if v['compiled_whole']]
        print(f"{name} branches outside its units: {len(branches)} files, compiled whole: {compiled or 'none'}")
    for finding in report['host_layout_hazards']:
        print(f"hazard [{finding['kind']}] {finding['unit']}: {finding['detail']}")
        for reason in finding.get('existing_host_patches', []):
            print(f"    existing patch: {reason}")
    print(f"captured cases: {', '.join(report['cases']) or 'none'}")


if __name__ == '__main__':
    main()
