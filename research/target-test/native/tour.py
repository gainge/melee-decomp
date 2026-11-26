#!/usr/bin/env python3
"""Build a fighter's moveset tour: one route that performs the moveset smoke's
branches back to back from the fighter's calibrated start, verified natively as
it is built.

Each branch is tried on a fork of the tour so far. It is kept only if the
fighter survives it and then settles (grounded and actionable), walking back
toward the spawn when the branch carried it away, so the next branch starts
from a comparable state; otherwise the fork is dropped and the tour moves on.
The tour may end with a run off the stage, so the failure outcome is part of
it. The route is a native prediction: route_capture.py submit captures it and
finish compares the capture natively.

  tour.py --fighter fox --build-dir build/<n>/native-gate --output local/routes/fox-tour-01.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import route as R
from definitions import COURSES, FIGHTERS, setup_for
from dtm_intake import ROOT, require
from sim import actionable

sys.path.insert(0, str(ROOT / '.claude/skills/fighter-eager-port/scripts'))
import smoke  # noqa: E402  (the branch library tours share with the smoke)

ASSETS = ROOT / 'research/target-test/local/extracted/files'
LIMIT = 9000            # tour ticks, under the 10,000-tick native ceiling with room for the tail
SETTLE_MIN = 30         # neutral ticks after a branch before it can count as settled
SETTLED = 10            # consecutive grounded, actionable ticks
SETTLE_MAX = 240
HOME = 8.0              # how far from the spawn x a settled fighter may start the next branch
WALK = 48               # walk stick (0.6 of the SDK's 80)
DRIFT_TICKS = 30        # neutral ticks that tell a moving floor from a still one
# Branches that leave the stage on purpose end the tour instead of joining it.
ENDINGS = ('run_off_left', 'run_off_right')
SKIP = {'idle', 'ledge_attempt', *ENDINGS}


def branch_pads(origin, records):
    """A branch's records as pads, from its first record's tick. A later record
    on the same tick replaces an earlier one, as in the smoke."""
    records = sorted({r.tick: r for r in records}.values(), key=lambda r: r.tick)
    first = records[0].tick
    shifted = [smoke.R(r.tick - first + 1, r.buttons, r.port, r.axes) for r in records]
    return list(R.route_from_records(origin, shifted, max(r.tick for r in shifted) + 1).pads)


def branches(fighter):
    """The smoke's common branches in its order, then the fighter's own, minus
    those that need a seed the capture cannot reproduce."""
    out = [(name, records) for name, records in smoke.BRANCHES.items() if name not in SKIP]
    for name, value in smoke.FIGHTER_BRANCHES.get(fighter, {}).items():
        if not isinstance(value, tuple):
            out.append((name, value))
    return out


def settle(snapshot, origin, home_x):
    """Neutral (and, if needed, a walk home) until the fighter has stood
    actionable for SETTLED ticks; the pads, or None if it died or never settled.
    home_x None stands still wherever the fighter is (a moving floor carries it)."""
    pads, still = [], 0
    neutral = origin.neutral()
    for tick in range(SETTLE_MAX):
        state = snapshot.state
        if state['terminal']:
            return None
        grounded = not state['ground_or_air']
        offset = 0.0 if home_x is None else state['position'][0] - home_x
        if tick >= SETTLE_MIN and grounded and actionable(state) and abs(offset) > HOME:
            pad, still = origin.pad((), (-WALK if offset > 0 else WALK, 0)), 0
        else:
            pad = neutral
            still = still + 1 if tick >= SETTLE_MIN and grounded and actionable(state) else 0
            if still >= SETTLED:
                return pads
        snapshot.step((pad,))
        pads.append(pad)
    return None


def walk(snapshot, pads):
    """Step pads one tick at a time; False if the fighter's run ended."""
    for pad in pads:
        if snapshot.step((pad,))['terminal']:
            return False
    return True


def build(fighter, build_dir, course=None):
    origin = R.origin_for(setup_for(fighter, course))
    session = R.RouteSession(Path(build_dir) / 'scene-start-probe', ASSETS, origin)
    server = R.RouteServer(session)
    tour, kept, dropped = [], [], []
    current = server.keep(())
    try:
        entry = settle(current, origin, None)
        require(entry is not None, f'{fighter} never stands after its entry')
        tour += entry
        # A spawn on a moving floor drifts while standing; walking home would
        # fight the floor, so such a tour settles in place.
        drift = current.keep()
        x0 = drift.state['position'][0]
        drift.step((origin.neutral(),) * DRIFT_TICKS)
        moving_floor = abs(drift.state['position'][0] - x0) > 1.0
        drift.close()
        home_x = None if moving_floor else x0
        for name, records in branches(fighter):
            pads = branch_pads(origin, records)
            fork = current.keep()
            try:
                reason = None
                if not walk(fork, pads):
                    reason = 'run ended'
                else:
                    rest = settle(fork, origin, home_x)
                    if rest is None:
                        reason = 'never settled'
                    elif len(tour) + len(pads) + len(rest) > LIMIT:
                        reason = 'tour full'
            except R.RouteExecutionError as error:
                reason = 'native stop: ' + error.stderr.decode(errors='replace').strip().splitlines()[-1][:120]
            if reason:
                fork.close()
                dropped.append({'branch': name, 'reason': reason})
                continue
            current.close()
            current = fork
            kept.append({'branch': name, 'tick': len(tour) + 1})
            tour += pads + rest
        ending = None
        for name in ENDINGS:
            pads = branch_pads(origin, smoke.BRANCHES[name]) + [origin.neutral()] * 300
            fork = current.keep()
            try:
                died = not walk(fork, pads[:LIMIT + 300 - len(tour)])
            except R.RouteExecutionError:
                died = False
            finally:
                fork.close()
            if died:
                ending = name
                tour += pads
                break
    finally:
        current.close()
        server.close()
    route = R.Route(origin.id, tuple(tour))
    return route, {'schema': 'btt.tour.v1', 'fighter': fighter, 'origin': origin.id, 'ticks': len(tour),
                   'moving_floor': moving_floor,
                   'kept': kept, 'dropped': dropped, 'ending': ending}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--course', choices=COURSES)
    parser.add_argument('--fighter', required=True, choices=sorted(FIGHTERS))
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='route JSON; the tour summary goes beside it')
    args = parser.parse_args()
    require(not args.output.exists(), 'preserve existing output; choose a fresh path')
    route, summary = build(args.fighter, args.build_dir, args.course)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(route.to_json()) + '\n')
    args.output.with_suffix('.tour.json').write_text(json.dumps(summary, indent=1) + '\n')
    print(json.dumps({k: summary[k] for k in ('fighter', 'ticks', 'ending')} |
                     {'kept': len(summary['kept']), 'dropped': summary['dropped']}, indent=1))


if __name__ == '__main__':
    main()
