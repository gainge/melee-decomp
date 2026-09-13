#!/usr/bin/env python3
"""Rebuild/check the source-only course inventory. Does not extract game assets."""
import argparse
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[3]
OUTPUT = ROOT / 'research/target-test/manifests/courses.json'

def read(path):
    return (ROOT / path).read_text()

def evidence(path, needle):
    text = read(path)
    offset = text.index(needle)
    return {'path': path, 'line': text[:offset].count('\n') + 1, 'symbol_or_text': needle}

def inventory():
    gm = read('src/melee/gm/gm_1601.c')
    block = gm.split('} lbl_803D5168[] = {', 1)[1].split('};', 1)[0]
    pairs = [(int(a, 16), int(b, 16)) for a, b in re.findall(r'\{ (0x\w+), (0x\w+) \}', block)]
    pairs = pairs[:26]  # Trailing duplicate/sentinel data is not another playable course.
    assert len(pairs) == 26 and {p[1] for p in pairs} == set(range(26))
    stage_text = read('src/melee/gr/stage.c').split('struct StageIdMapEntry stage_id_map[] = {', 1)[1].split('};', 1)[0]
    stage_map = re.findall(r'\{ (Gr_Kind_\w+),', stage_text)
    kinds = {name: int(num, 16) for num, name in re.findall(r'/\* 0x([0-9A-F]+) \*/ (Gr_Kind_\w+)', read('src/melee/gr/forward.h'))}
    ckinds = {int(num, 16): name for num, name in re.findall(r'/\* ([0-9A-F]{2}) \*/ (CKind_\w+),', read('src/melee/ft/forward.h'))}
    css = read('src/melee/mn/mncharsel.c').split('static CSSIcon icons[25 + 1] = {', 1)[1].split('};', 1)[0]
    selectable = set(re.findall(r'ICONHUD_\w+, (CKind_\w+),', css))
    assert len(selectable) == 25 and 'CKind_Seak' not in selectable
    modules = {}
    for path in sorted((ROOT / 'src/melee/gr').glob('grt*.c')):
        text = path.read_text()
        match = re.search(r'StageData (\w+) = \{\s*(Gr_Kind_T\w+),\s*(\w+),\s*"(/GrT\w+\.dat)",\s*(\w+),', text)
        if match and match[2] != 'Gr_Kind_Test':
            modules[match[2]] = (path.relative_to(ROOT).as_posix(), text, match)
    assert len(modules) == 26
    rows = []
    for stkind, ckind in pairs:
        grkind = stage_map[stkind]
        path, text, match = modules[grkind]
        flags = ['joint_animation_and_collision_refresh', 'asset_defined_targets', 'asset_defined_flipper_spawn_slots']
        tier = 'shared_stage_pattern_asset_complexity_unknown'
        if 'Ground_GetYakumonoParam' in text:
            flags.append('custom_collision_dynamics_parameters')
            tier = 'custom_collision_dynamics'
        if 'mpJointListAdd' in text:
            flags.append('position_gated_collision_joint_activation')
            tier = 'custom_dynamic_collision'
        if 'grTIceClimber_80221288' in text:
            flags.append('material_objects_and_break_callback')
            tier = 'custom_material_objects'
        if 'ftCo_800C07F8' in text:
            flags.append('fighter_position_callback_spawns_effect_and_sound')
            tier = 'fighter_callback_presentation_coupling'
        rows.append({
            'selected_character': ckinds[ckind], 'selected_character_id': ckind,
            'runtime_character': 'ChKind_Popo' if ckind == 14 else ckinds[ckind],
            'runtime_character_id': 32 if ckind == 14 else ckind,
            'normal_css_selectable': ckinds[ckind] in selectable,
            'reachability': 'normal_css' if ckinds[ckind] in selectable else 'forced_or_nonstandard_character_selection',
            'initial_runtime_note': 'Default character; holding A during initialization swaps Zelda/Sheik without changing selected course.' if ckind in (18, 19) else None,
            'stage_id': stkind, 'ground_kind': grkind, 'ground_kind_id': kinds[grkind],
            'source': path, 'archive': match[4].lstrip('/'), 'stage_data': match[1],
            'callbacks_table': match[3], 'initialize_callback': match[5],
            'source_complexity_class': tier, 'dependency_flags': flags,
            'target_count': None, 'target_motion': 'requires_asset_and_runtime_validation',
            'geometry': 'requires_asset_extraction', 'spawn_coordinates': None,
            'flipper_presence': 'requires_asset_joint_inventory',
            'evidence': [evidence('src/melee/gm/gm_1601.c', f'{{ 0x{stkind:02X}, 0x{ckind:02X} }}'),
                         evidence('src/melee/gr/stage.c', '{ ' + grkind + ', 0, 0 }'),
                         evidence(path, 'StageData ' + match[1]),
                         evidence('src/melee/ft/forward.h', ckinds[ckind] + ',')],
        })
    return {
        'schema_version': 1,
        'source_revision': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'evidence_status': 'source_inventory_only_no_asset_or_runtime_measurements',
        'course_count': 26,
        'normal_css_course_count': len(selectable),
        'reachability_evidence': [evidence('src/melee/mn/mncharsel.c', 'static CSSIcon icons[25 + 1]'),
                                  evidence('src/melee/gm/gm_1B03.c', '*c_kind = css_data->vs.start.players[slot].ckind;'),
                                  evidence('src/melee/gm/gmmultiman.c', 'temp_r3->rules.stkind = gm_801647F8'),
                                  evidence('src/melee/gm/gmvs.c', 'Player_SetPlayerCharacter(arg0, CKind_Seak);')],
        'common_evidence': [evidence('src/melee/gr/inlines.h', 'static inline void Ground_InitTargetStage'),
                            evidence('src/melee/gr/ground.c', 's32 Ground_801C4210'),
                            evidence('src/melee/gr/ground.c', 'void Ground_801C42AC'),
                            evidence('src/melee/gm/gmmultiman.c', 'if (temp_r31->unk_584 == 0xE)')],
        'courses': rows,
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Compare manifest against current sources without writing')
    args = parser.parse_args()
    data = inventory()
    rendered = json.dumps(data, indent=2) + '\n'
    if args.check:
        if OUTPUT.read_text() != rendered:
            raise SystemExit('Course manifest differs; regenerate and review changes.')
        print('PASS: 26 character mappings, stage mappings, modules, and manifest evidence agree.')
    else:
        OUTPUT.write_text(rendered)
        print(f'Wrote {OUTPUT.relative_to(ROOT)}')

if __name__ == '__main__':
    main()
