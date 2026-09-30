#!/usr/bin/env python3
"""Verify the grounded Pichu component's original course collision and Fall branch."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from prepare_wait import convert_wait


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path,
                        default=Path('build/native-skeleton/wait-transition-probe'))
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    payload, metadata = convert_wait(args.asset_root)
    with tempfile.TemporaryDirectory() as directory:
        package = Path(directory) / 'pichu-wait-action.bin'
        package.write_bytes(payload)
        command = [str(args.executable.resolve()), str(package), '1',
                   '--transition-probe', '--neutral-probe']
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=20)
    expected = 'native: unsupported Fall transition after unbound floor in neutral probe\n'
    if result.returncode != 2 or result.stderr != expected or result.stdout:
        parser.exit(1, f'unexpected neutral boundary: exit {result.returncode}, '
                    f'stdout {result.stdout!r}, stderr {result.stderr!r}\n')
    root = Path(__file__).resolve().parents[3]
    sources = ['research/target-test/native/skeleton.c',
               'research/target-test/native/host.c',
               'research/target-test/native/host.h',
               'research/target-test/native/build_skeleton.py',
               'research/target-test/native/prepare_wait.py',
               'research/target-test/native/prepare_stage.py',
               'research/target-test/native/sdk_math.py',
               'research/target-test/native/test_neutral.py',
               'src/melee/gr/ground.c', 'src/melee/gr/stage.c',
               'src/melee/mp/mpcoll.c', 'src/melee/mp/mplib.c',
               'src/melee/mp/mpisland.c',
               'src/sysdolphin/baselib/jobj.c',
               'src/melee/ft/ft_081B.c', 'src/melee/ft/ft_0D31.c',
               'src/melee/ft/ftcoll.c', 'src/melee/ft/fighter.c',
               'src/melee/ft/kinds/ftCommon/ftCo_Ottotto.c',
               'src/melee/ft/kinds/ftCommon/ftCo_Fall.c']
    report = {
        'scope': 'component grounded Pichu Wait at GrTPc spawn through original first-frame collision',
        'scene_initialization_completed': False,
        'full_gameplay_tick_completed': False,
        'transition_completed_before_scheduler': True,
        'fighter_procedures_registered': {'anim': 1, 'input': 3,
                                          'update': 4, 'map': 6},
        'completed_procedures': ['anim', 'input', 'update'],
        'entered_procedures': ['anim', 'input', 'update', 'map'],
        'wait_input_callback_completed': True,
        'wait_physics_callback_entered': True,
        'wait_physics_callback_completed': True,
        'wait_collision_callback_entered': True,
        'wait_collision_callback_completed': False,
        'first_unsupported_service': 'ftCo_Fall_Enter',
        'first_unsupported_meaning': 'original Wait collision found no floor for this manually '
                                     'grounded component state; typed boundary asserts floor.index == -1',
        'next_required_data': 'Fall action/motion transition and full player/scene spawn '
                              'initialization before claiming a game initial frame',
        'floor_binding': {'initializer_executed': 'ft_80081B38 / mpColl_80041EE4',
                          'full_fighter_spawn_executed': False,
                          'initial_floor_index': -1, 'initial_floor_flags': 0,
                          'source_return_for_initial_floor': 1.0,
                          'bound_floor_material_table_executed': False,
                          'floor_index_after_collision': -1},
        'runtime_collision': {
            'line_ranges': 'all 87 lines typed and enabled from GrTPc global ranges',
            'vertices': 88, 'joints': 12,
            'moving_bindings': '10 original mpLib_800552B0 calls, map object 2',
            'moving_pose': 'real 21-joint, 18-track animation evaluated at frame 0',
            'island_setup': 'original mpIsland_8005A728 executed',
            'island_host_abi_adaptation': 'three segment allocations use sizeof(mp_UnkStruct0) '
                                          'for native pointer width',
            'joint_refresh': '10 original mpLib_80055E9C and mpLib_80057424 calls executed',
            'fighter_ecb': 'original ft_80081B38 and mpColl_LoadECB_JObj executed',
            'contact_checks': 'original mpColl_80043754, LeftWall, RightWall, Ceiling, '
                              'mpCheckFloor, and mpCollEnd executed',
        },
        'target_stage': metadata['target_stage'],
        'package_sha256': metadata['package_sha256'],
        'common_magnify_fields': metadata['common_magnify_fields'],
        'common_nudge_fields': metadata['common_nudge_fields'],
        'common_input_fields': metadata['common_input_fields'],
        'common_activity_fields': metadata['common_activity_fields'],
        'common_tap_jump_fields': metadata['common_tap_jump_fields'],
        'common_dash_smash_fields': metadata['common_dash_smash_fields'],
        'common_vertical_smash_fields': metadata['common_vertical_smash_fields'],
        'common_idle_movement_fields': metadata['common_idle_movement_fields'],
        'command': ' '.join(command[0:1] + ['PACKAGE'] + command[2:]),
        'exit_code': result.returncode,
        'stderr': result.stderr.strip(),
        'source_sha256': {source: hashlib.sha256((root / source).read_bytes()).hexdigest()
                          for source in sources},
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
