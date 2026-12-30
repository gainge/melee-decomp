#!/usr/bin/env python3
"""Where a route spends its ticks, leg by leg, with no record to hold it against.

A route's total says nothing of where it is slow. Between one target's break
and the next a fighter is moving toward something, committed to a move, or
standing: a leg whose ticks are mostly spent held in one place is a leg the
search priced wrongly, whatever the route's total. (Pichu on Samus's course,
a second ahead of the record at its fourth target, stood through fifty ticks
of a Thunder there; nothing but the replay of that leg showed it.)

For each leg, from the break before to the break that ends it:

  ticks   the leg's length
  still   ticks the fighter moved less than STILL units
  held    of those, ticks it could not act (inside a move, standing)
  way     the distance it travelled over the straight line between the leg's
          ends: doubling back and detours
  flying  ticks one of its projectiles was out

The legs are listed in the route's order and the worst by `held` are named.
A reading, not a verdict: a standing cast that breaks three targets is held
and is the best move on the course.
"""
import argparse
import json
import math
from pathlib import Path

import frame_beam as F
import route as R
import sim as S

LOCAL = Path(__file__).resolve().parents[1] / 'local'
STILL = 0.3     # units a tick under which a fighter is standing


def audit(world, pads):
    """[{target, tick, ticks, still, held, way, flying, from, to}] for each break of a route, in its order."""
    legs, row = [], None

    def fresh(state):
        return {'ticks': 0, 'still': 0, 'held': 0, 'path': 0.0, 'flying': 0, 'from': tuple(state['position'])}

    with world.root.keep() as walker:
        before = walker.state
        for tick, pad in enumerate(pads, 1):
            state = walker.step((pad,))
            if state['input_disabled']:
                before = state
                continue
            row = row or fresh(before)
            moved = math.dist(state['position'], before['position'])
            row['ticks'] += 1
            row['path'] += moved
            row['flying'] += bool(state['flying'])
            if moved < STILL:
                row['still'] += 1
                row['held'] += not F.free(state)
            new = state['broken_targets'] & ~before['broken_targets']
            if new:
                straight = math.dist(row['from'], state['position'])
                for slot in (slot for slot in range(32) if new >> slot & 1):
                    legs.append({'target': slot, 'tick': tick, 'ticks': row['ticks'], 'still': row['still'], 'held': row['held'],
                                 'way': round(row['path'] / straight, 2) if straight > 1.0 else None, 'flying': row['flying'],
                                 'from': [round(value) for value in row['from']], 'to': [round(value) for value in state['position']]})
                    # (Targets that break on one tick are one leg, and the others of them none.)
                    row = dict(row, ticks=0, still=0, held=0, flying=0)
                row = fresh(state)
            before = state
            if state['terminal']:
                break
    return legs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True)
    parser.add_argument('--route', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=LOCAL / 'extracted/files')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    origin = R.open_start(args.case)
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session:
        with S.World(session, calibrate=False) as world:
            legs = audit(world, R.load_route(args.route, origin).pads)
    if args.json:
        print(json.dumps(legs))
        return
    print('target  tick  ticks  still  held  flying   way  from -> to')
    for leg in legs:
        way = f"{leg['way']:5.2f}" if leg['way'] is not None else '    -'
        print(f"{leg['target']:>6} {leg['tick']:>5} {leg['ticks']:>6} {leg['still']:>6} {leg['held']:>5} {leg['flying']:>7} {way}  {leg['from']} -> {leg['to']}")
    worst = sorted(legs, key=lambda leg: -leg['held'])[:3]
    print('most ticks held in place: ' + ', '.join(f"target {leg['target']} ({leg['held']} of {leg['ticks']})" for leg in worst if leg['held']))


if __name__ == '__main__':
    main()
