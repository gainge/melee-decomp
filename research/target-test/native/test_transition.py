#!/usr/bin/env python3
"""Verify original Wait transition and bounded typed command replay."""
import argparse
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
    if metadata['character_part_descriptor'] != {
        'slot': metadata['fighter_data']['character_root'] + 8,
        'source_offset': 0, 'raw_value': 0, 'relocated': True,
        'part_index_x10': 17,
        'needed_by': 'ftAnim_8006FB88 / ftData.x8.x10',
    }:
        parser.exit(1, 'unexpected character part descriptor provenance\n')
    with tempfile.TemporaryDirectory() as directory:
        package = Path(directory) / 'pichu-wait-action.bin'
        package.write_bytes(payload)
        results = {}
        for frame in (0, 19, 20, 21, 40, 159, 160):
            command = [str(args.executable.resolve()), str(package), '1',
                       '--transition-probe']
            if frame:
                command.append(f'--command-frames={frame}')
            result = subprocess.run(command, capture_output=True,
                                    text=True, timeout=20)
            if result.returncode != 0:
                parser.exit(1, f'Wait transition frame {frame} failed: '
                           f'exit {result.returncode}, stderr {result.stderr!r}\n')
            results[frame] = json.loads(result.stdout)
    expected = {0: (20, 0, False), 19: (1, 0, False),
                20: (1, 2, False), 21: (2, 4, False),
                40: (1, 10, False), 159: (0, 32, True),
                160: (0, 32, True)}
    for frame, summary in results.items():
        actual = (summary['command_timer'], summary['texture_output_commands'],
                  summary['command_cursor_null'])
        if (actual != expected[frame] or
                summary['scope'] != 'native_wait_transition_probe' or
                not summary['transition_completed'] or
                not summary['callbacks_installed'] or
                summary['motion_id'] != 14 or summary['anim_id'] != 2 or
                summary['wait_callbacks'] != 1 or
                summary['command_frames'] != frame or
                summary['blend_frames'] != 6 or
                summary['joints'] != 46 or
                summary['live_objects_after_teardown'] != 0):
            parser.exit(1, f'Wait transition frame {frame} state mismatch: '
                        f'{summary!r}\n')
    report = {'scope': 'original grounded Wait transition and typed Wait1 command replay',
              'successful': True,
              'transition': {'completed': results[0]['transition_completed'],
                             'callbacks_installed': results[0]['callbacks_installed'],
                             'first_command_timer': results[0]['command_timer'],
                             'wait_animation_callbacks_run': results[0]['wait_callbacks']},
              'command_replay': {str(k): {
                  'command_timer': v['command_timer'],
                  'texture_output_commands': v['texture_output_commands'],
                  'command_cursor_null': v['command_cursor_null']}
                  for k, v in results.items() if k},
              'digest': results[0]['digest'],
              'package_sha256': metadata['package_sha256'],
              'secondary_joints_verified': metadata['joint_count'],
              'character_part_descriptor': metadata['character_part_descriptor'],
              'common_part_map': metadata['common_part_map'],
              'action_scripts': metadata['action_scripts'],
              'action_subroutines': metadata['action_subroutines']}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
