#!/usr/bin/env python3
"""Techniques adapt to each fighter from its own state: for every fighter with a
qualified case, short and full hops leave the ground exactly `jumpsquat` ticks
after the press and the full hop rises higher, the wavedash lands on its dodge
tick, and where the recorded route stands on a platform the shield drop falls
through it on its second tick while a stick one step past the window spot dodges.
Where it is airborne against a wall, a fighter that can wall jump does, and one
that cannot is not offered it."""
import argparse
import json
from pathlib import Path

import route as R
from techniques import Techniques

SETTLE = 110          # neutral ticks until every fighter stands after its entry
WALL_JUMP = 203       # ftCo_MS_PassiveWallJump
AIRBORNE = range(25, 35)   # ftCo_MS_JumpF through FallAerialB
WALL_TRIES = 12


def trace(server, pads):
    with server.keep() as kept:
        return [kept.step([pad]) for pad in pads]


def check(session, origin):
    tech = Techniques(origin)
    neutral = origin.neutral()
    row = {}
    with R.RouteServer(session) as server:
        stand = server.step((neutral,) * SETTLE)
        assert stand['ground_or_air'] == 0, (origin.id, 'not standing after entry')
        squat = round(stand['jumpsquat'])
        made = dict(tech.for_state(stand))
        apex = {}
        for kind in ('short-hop-neutral', 'full-hop-neutral'):
            states = trace(server, made[kind] + (neutral,) * 40)
            first = next(i for i, s in enumerate(states) if s['ground_or_air'] == 1)
            assert first == squat, (origin.id, kind, first, squat)
            apex[kind] = max(s['position'][1] for s in states)
        assert apex['full-hop-neutral'] > apex['short-hop-neutral'], (origin.id, apex)
        wavedash = trace(server, made['wavedash-right-down20'] + (neutral,) * 4)
        assert all(s['ground_or_air'] == 0 for s in wavedash[squat:]), (origin.id, 'wavedash left the ground')
        row.update(jumpsquat=squat, hops=apex)
    # Shield drop needs a platform and a wall jump a wall: the first such state
    # along the fighter's recorded route, once its entry no longer ignores input.
    pads = origin.recorded.pads
    walls_tried = 0
    with R.RouteServer(session) as walker:
        for tick in range(len(pads) - 1):
            state = walker.step(pads[tick:tick + 1])
            if state['terminal'] or ('shield_drop_tick' in row and 'wall_tick' in row):
                break
            if state['tick'] <= SETTLE:
                continue
            if ('shield_drop_tick' not in row and state['on_platform'] and
                    state['motion_id'] == stand['motion_id']):
                drop = dict(tech.for_state(state))['shield-drop']
                dropped = trace(walker, drop + (neutral,) * 4)
                assert dropped[0]['ground_or_air'] == 0 and dropped[1]['ground_or_air'] == 1, \
                    (origin.id, 'shield drop did not fall through')
                past = trace(walker, (drop[0], origin.pad(('L',), (0, -56), triggers=(140, 0))) + (neutral,) * 4)
                assert past[1]['ground_or_air'] == 0, (origin.id, 'a stick past the drop window fell through')
                row['shield_drop_tick'] = state['tick']
            # A jump or fall against a wall. The game opens the wall jump only
            # briefly after contact, so not every such state allows one; the
            # first few contacts must include one that does.
            if ('wall_tick' not in row and state['wall'] and state['ground_or_air'] == 1 and
                    state['motion_id'] in AIRBORNE and walls_tried < WALL_TRIES):
                jumps = {name: pads for name, pads in tech.for_state(state) if name.startswith('wall-jump')}
                if not state['can_wall_jump']:
                    assert not jumps, (origin.id, 'wall jump offered to a fighter that cannot')
                    row['wall_tick'] = None
                    continue
                walls_tried += 1
                for pads_ in jumps.values():
                    if WALL_JUMP in [s['motion_id'] for s in trace(walker, pads_ + (neutral,) * 4)]:
                        row['wall_tick'] = state['tick']
                        break
        assert walls_tried == 0 or row.get('wall_tick') is not None, \
            (origin.id, f'no wall jump from {walls_tried} wall contacts')
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    # One origin per fighter, its full clear where one is qualified: a clear
    # crosses the course's platforms and walls, a moveset tour stays at the spawn.
    origins = {}
    for path in R.origin_cases():
        origin = R.Origin(path)
        key = json.dumps(origin.setup, sort_keys=True)
        completing = json.loads(path.read_text())['endpoint']['outcome'] == 6
        if key not in origins or (completing and not origins[key][1]):
            origins[key] = (origin, completing)
    origins = {key: origin for key, (origin, _) in origins.items()}
    if not origins:
        print('skip: no qualified cases')
        return
    chosen = list(origins.values())
    rows = dict(zip((o.id for o in chosen),
                    R.map_origins(check, args.executable, args.asset_root, [o.case_path for o in chosen])))
    # The check runs only where a route stands on a platform; moveset tours stay
    # near the spawn, so require that it ran at all and report how widely.
    dropped = sum('shield_drop_tick' in row for row in rows.values())
    assert dropped >= 1, 'shield drop checked on no fighter'
    walled = sum(bool(row.get('wall_tick')) for row in rows.values())
    assert walled >= 1, 'no wall jump checked'
    report = {'passed': True, 'fighters': rows}
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'passed': True, 'fighters': len(rows), 'shield_drop_checked': dropped,
                      'wall_jump_checked': walled,
                      'wall_jump_refused': sum(row.get('wall_tick', 0) is None for row in rows.values())}))


if __name__ == '__main__':
    main()
