#!/usr/bin/env python3
"""Native-only moveset smoke for a registered fighter, before any reference.

Runs a fixed family of input branches (every special on the ground and in the
air, jab, tilts, smashes with charge, aerials, dash attack, grab, shield,
dodges, movement and falls) from a cold course start, and reports how each
ends: the 447-tick horizon, an original completion or failure, or a native
error (an explicit trap, a native_fail guard or a crash). This is coverage of
native support only; it compares nothing against Dolphin.

Usage:
  smoke.py --fighter dr-mario --build-dir build/<fighter>-NN/native-gate [--only a,b] [--output report.json]

Use a sanitized build directory (build_skeleton.py --sanitize) to turn crashes
into source-level reports.
"""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'research/target-test/native'))
from course_replay import CourseExecutionError, CourseSession, ControllerRecord as R  # noqa: E402
from definitions import FIGHTERS, setup_for  # noqa: E402

A, B, X, Y, SHIELD = 0x100, 0x200, 0x400, 0x800, 0x20
# Inputs before about tick 100 fall in the course's start-up phase.
START = 120


def ax(x=0., y=0.):
    # The course controller accepts the main stick only; C-stick and analog
    # triggers stay neutral (smashes are stick + A, shield is digital R).
    return (x, y, 0., 0., 0., 0.)


def press(t, buttons, axes=None, hold=2):
    return [R(t, buttons, 0, axes or ax()), R(t + hold, 0, 0, ax())]


def jump_then(t, records):
    return press(t, Y) + records


F = START
BRANCHES = {
    'idle': [R(1, 0)],
    'neutral_b_ground': press(F, B),
    'neutral_b_air': jump_then(F, press(F + 8, B)),
    'neutral_b_repeat': [r for k in range(6) for r in press(F + 25 * k, B)],
    'side_b_ground': press(F, B, ax(1.)),
    'side_b_air': jump_then(F, press(F + 8, B, ax(1.))),
    'side_b_turn': press(F, B, ax(-1.)),
    'up_b_ground': press(F, B, ax(0, 1.)),
    'up_b_air': jump_then(F, press(F + 8, B, ax(0, 1.))),
    'up_b_land': press(F, B, ax(0, 1.)) + [R(F + 5, 0, 0, ax(0.6)), R(F + 80, 0)],
    'double_jump_up_b': jump_then(F, press(F + 10, X) + press(F + 20, B, ax(0, 1.))),
    'down_b_ground_mash': press(F, B, ax(0, -1.)) + [r for k in range(8) for r in press(F + 6 + 4 * k, B)],
    'down_b_air_mash': jump_then(F, press(F + 8, B, ax(0, -1.)) + [r for k in range(10) for r in press(F + 12 + 4 * k, B)]),
    'jab_combo': [r for k in range(4) for r in press(F + 8 * k, A)],
    'ftilt': press(F, A, ax(0.5)), 'utilt': press(F, A, ax(0, 0.5)), 'dtilt': press(F, A, ax(0, -0.5)),
    'fsmash': [R(F, A, 0, ax(1.)), R(F + 2, 0)],
    'usmash': [R(F, A, 0, ax(0, 1.)), R(F + 2, 0)],
    'dsmash': [R(F, A, 0, ax(0, -1.)), R(F + 2, 0)],
    'fsmash_charge': [R(F, A, 0, ax(1.)), R(F + 2, A), R(F + 50, 0)],
    'usmash_charge': [R(F, A, 0, ax(0, 1.)), R(F + 2, A), R(F + 50, 0)],
    'dsmash_charge': [R(F, A, 0, ax(0, -1.)), R(F + 2, A), R(F + 50, 0)],
    'dash_attack': [R(F, 0, 0, ax(1.)), R(F + 10, A, 0, ax(1.)), R(F + 12, 0)],
    'nair': jump_then(F, press(F + 8, A)), 'fair': jump_then(F, press(F + 8, A, ax(1.))),
    'bair': jump_then(F, press(F + 8, A, ax(-1.))), 'uair': jump_then(F, press(F + 8, A, ax(0, 1.))),
    'dair': jump_then(F, press(F + 8, A, ax(0, -1.))),
    'double_jump_nair': jump_then(F, press(F + 10, X) + press(F + 14, A)),
    'fastfall': jump_then(F, [R(F + 30, 0, 0, ax(0, -1.)), R(F + 33, 0)]),
    'grab': [R(F, SHIELD | A), R(F + 3, 0)],
    'shield': [R(F, SHIELD), R(F + 40, 0)],
    'shield_jump': [R(F, SHIELD), R(F + 10, SHIELD | X), R(F + 13, 0)],
    'roll': [R(F, SHIELD), R(F + 5, SHIELD, 0, ax(1.)), R(F + 8, 0)],
    'spotdodge': [R(F, SHIELD), R(F + 5, SHIELD, 0, ax(0, -1.)), R(F + 8, 0)],
    'airdodge': jump_then(F, press(F + 8, SHIELD, ax(1.))),
    'crouch': [R(F, 0, 0, ax(0, -1.)), R(F + 60, 0)],
    'walk': [R(F, 0, 0, ax(0.4)), R(F + 60, 0)],
    'turnaround': [R(F, 0, 0, ax(-0.4)), R(F + 4, 0)],
    'run_off_left': [R(F, 0, 0, ax(-1.))],
    'run_off_right': [R(F, 0, 0, ax(1.))],
    'ledge_attempt': [R(F, 0, 0, ax(-1.)), R(F + 70, 0, 0, ax(1.)), R(F + 150, 0)],
}


def run(fighter, build_dir, asset_root, only):
    results = {}
    with CourseSession(build_dir / 'scene-start-probe', asset_root, setup=setup_for(fighter)) as session:
        token = session.checkpoint(session.run(1, (R(1, 0),)))
        for name, records in BRANCHES.items():
            if only and name not in only:
                continue
            records = tuple(sorted({r.tick: r for r in records if r.tick > 1}.values(), key=lambda r: r.tick))
            try:
                replay = session.restore(token, 447, records)
                results[name] = dict(status=replay.stop_reason, ticks=replay.actual_ticks,
                                     targets=replay.remaining_targets,
                                     actions=sorted({int(a) for a in re.findall(rb'"action":(\d+)', replay.stdout)}))
            except CourseExecutionError as error:
                results[name] = dict(status='native_error', returncode=error.returncode,
                                     stderr=error.stderr.decode(errors='replace').strip().splitlines()[-20:])
            print(name, json.dumps(results[name])[:300], flush=True)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--fighter', required=True, choices=sorted(FIGHTERS))
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--only', help='comma-separated branch names')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    only = set(args.only.split(',')) if args.only else None
    if only and only - set(BRANCHES):
        parser.error(f'unknown branches: {sorted(only - set(BRANCHES))}')
    results = run(args.fighter, args.build_dir, args.asset_root, only)
    errors = sorted(name for name, result in results.items() if result['status'] == 'native_error')
    summary = dict(fighter=args.fighter, branches=len(results), native_errors=errors)
    if args.output:
        args.output.write_text(json.dumps(dict(summary, results=results), indent=2) + '\n')
    print(json.dumps(summary))
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
