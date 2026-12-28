#!/usr/bin/env python3
"""Two builds held to each other over every fighter on every course.

An engine change that should alter nothing (a compiler flag, work left out, a faster routine) is
easily right on every registered run and wrong elsewhere: those runs are few fighters doing what a
search wanted. This walks each pairing of the cast with the 25 normal courses with seeded inputs
from the moveset smoke's branches, and compares the builds on the same inputs:

- on the route arena, every branch tried on the way: how it ended and its state record;
- on the route arena, the walk itself: the state record on every tick;
- as an observed cold run, the walk's whole output (every item, hitbox, target and draw), byte for
  byte, or the native stop both come to.

The state record's hash is left out, since it covers memory laid out by the build. Inputs are chosen
by the baseline's states: of a few random branches, one that keeps the fighter alive and often the
one that brings it nearest a target, a flipper or a piece of the course picked at random, so walks
travel. A fighter starts from its own capture's controller and seed on any course, so a walk is a
native what-if and no evidence of the game's behaviour. Agreement says the candidate is the baseline,
not that either is right; the ratchet floors say that.

    pairing_sweep.py build/<before>/native-gate build/<after>/native-gate --output sweep.json
"""
import argparse
import collections
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import os
from pathlib import Path
import random
import re
import sys
import time

import arena as A
from definitions import COURSES, FIGHTERS, setup_for
from dtm_intake import ROOT
import route as R
import tour
from tour import smoke

ASSETS = ROOT / 'research/target-test/local/extracted/files'
EXECUTABLE = 'scene-start-probe'
START = 119                 # neutral ticks before the first branch (smoke.START)
TRIES = 6                   # branches tried for each one taken
CHUNK = 16                  # ticks compared from one kept state
NEAR = 10.0                 # units from a goal at which another is picked
TOWARD = 0.6                # how often the branch that ends nearest the goal is taken
X, Y, Z, B, SHIELD = smoke.X, smoke.Y, smoke.Z, smoke.B, smoke.SHIELD
ITEM = re.compile(rb'"creation_serial":\d+,"kind":(\d+)')
RECORD_FIELDS_LEFT_OUT = ('hash',)
FLIPPER = re.compile(rb'"kind":20,"motion":(-?\d+)')
SPINNING = b'6'                 # itflipper.c: 5 at rest, 6 struck and spinning
# Items that hang from the fighter by code of their own (It_Kind_*), and how each fighter puts one out.
HANGING = {62: "Link's Hookshot", 63: "Young Link's Hookshot", 96: 'Grapple Beam', 97: "Sheik's chain", 102: 'Yo-Yo',
           113: "Ice Climbers' string"}
TETHERS = {'link': 'Z', 'young-link': 'Z', 'samus': 'Z', 'sheik': 'side', 'ness': 'smash', 'ice-climbers': 'up'}
ax, press, record = smoke.ax, smoke.press, smoke.R


def travel():
    """Branches that carry a fighter somewhere."""
    F, out = smoke.START, {}
    for ticks in (15, 35, 60):
        out[f'run_{ticks}'] = [record(F, 0, 0, ax(1.)), record(F + ticks, 0)]
    out['hop_drift'] = [record(F, Y, 0, ax(1.)), record(F + 12, 0, 0, ax(1.)), record(F + 45, 0)]
    out['short_hop'] = [record(F, Y, 0, ax(1.)), record(F + 2, 0, 0, ax(1.)), record(F + 30, 0)]
    out['double_jump_drift'] = [record(F, Y, 0, ax(1.)), record(F + 3, 0, 0, ax(1.)), record(F + 25, X, 0, ax(1.)),
                                record(F + 28, 0, 0, ax(1.)), record(F + 70, 0)]
    out['recover'] = [record(F, X, 0, ax(1.)), record(F + 3, 0, 0, ax(1.)), record(F + 25, B, 0, ax(0.6, 0.8)),
                      record(F + 28, 0, 0, ax(1.)), record(F + 80, 0)]
    out['wavedash'] = [record(F, Y), record(F + 2, 0), record(F + 5, SHIELD, 0, ax(0.9, -0.4)), record(F + 8, 0),
                       record(F + 20, 0)]
    out['drop_through'] = [record(F, 0, 0, ax(0, -1.)), record(F + 4, 0), record(F + 30, 0)]
    out['shield_drop'] = [record(F, SHIELD), record(F + 6, SHIELD, 0, ax(0, -0.675)), record(F + 9, 0), record(F + 25, 0)]
    out['wall_jump'] = [record(F, Y, 0, ax(1.)), record(F + 4, 0, 0, ax(1.)), record(F + 22, 0, 0, ax(-1.)),
                        record(F + 26, 0), record(F + 45, 0)]
    out['dive'] = [record(F, 0, 0, ax(1.)), record(F + 20, 0, 0, ax(0, -1.)), record(F + 24, 0), record(F + 50, 0)]
    return out


def tethers(fighter, rng):
    """Branches that put a hanging item out: Z, Sheik's chain held and swung, Yo-Yos, the partner's string."""
    F, out, kind = smoke.START, {}, TETHERS.get(fighter)
    if kind == 'Z':
        out['tether'] = press(F, Z) + [record(F + 70, 0)]
        out['tether_run'] = [record(F, 0, 0, ax(1.))] + press(F + 15, Z, ax(1.)) + [record(F + 80, 0)]
        for wait in (6, 14, 24):
            out[f'tether_air_{wait}'] = [record(F, Y, 0, ax(1.)), record(F + 3, 0, 0, ax(1.)), record(F + wait, Z, 0, ax(1.)),
                                         record(F + wait + 3, 0, 0, ax(1.)), record(F + wait + 70, 0)]
        out['tether_fall'] = press(F, Z, ax(0.7, 0.7)) + [record(F + 60, 0)]
    elif kind == 'side':
        for name, first in (('chain', []), ('chain_air', [record(F, Y), record(F + 3, 0)])):
            at = F + (8 if first else 0)
            swings = [record(at + 2 + 9 * k, B, 0, ax(*rng.choice(((1., 0), (-1., 0), (0, 1.), (0, -1.), (.7, .7), (-.7, .7), (0, 0)))))
                      for k in range(1, 12)]
            out[name] = first + [record(at, B, 0, ax(1.)), record(at + 2, B, 0, ax(1.)), *swings, record(at + 112, 0),
                                 record(at + 150, 0)]
    elif kind == 'smash':
        for name, y in (('yoyo_up', 1.), ('yoyo_down', -1.)):
            held = rng.choice((2, 30, 70))
            out[name] = [record(F, smoke.A, 0, ax(0, y)), record(F + 2, smoke.A), record(F + held + 2, 0), record(F + held + 70, 0)]
    elif kind == 'up':
        out['string'] = press(F, B, ax(0, 1.)) + [record(F + 90, 0)]
        out['string_air'] = smoke.jump_then(F, press(F + 10, B, ax(0, 1.)) + [record(F + 100, 0)])
    return out


def mirrored(records):
    return [record(r.tick, r.buttons, r.port, (-r.axes[0], *r.axes[1:])) for r in records]


def library(origin, fighter, rng):
    """[(name, pads, weight)]: the smoke's branches and the travel, each both ways round."""
    moves = {name: (records, 1.0) for name, records in tour.branches(fighter)}
    moves.update({name: (records, 3.0) for name, records in travel().items()})
    moves.update({name: (records, 12.0) for name, records in tethers(fighter, rng).items()})
    out = []
    for name, (records, weight) in moves.items():
        out.append((name, tour.branch_pads(origin, records), weight))
        out.append((name + '<', tour.branch_pads(origin, mirrored(records)), weight))
    return out


def compared(state):
    return state and {k: v for k, v in state.items() if k not in RECORD_FIELDS_LEFT_OUT}


def differs(one, other):
    """What two (status, state) replies disagree on, or None."""
    if one[0] != other[0]:
        return {'status': [one[0], other[0]]}
    a, b = compared(one[1]), compared(other[1])
    return {k: [a[k], b[k]] for k in a if a[k] != b[k]} or None if a and b else None


def observed(session, route):
    """A cold run's output and how it ended, a native stop included."""
    try:
        result = session.run(route, full=False)
        return result.stdout, 'ran'
    except R.RouteExecutionError as error:
        return error.stdout, (error.stderr or b'').decode(errors='replace').strip()[-300:]


def walk(arenas, moves, goals, rng, ticks, tally):
    """Pads of one walk, chosen on the first arena and tried on both."""
    pads, differences = [arenas[0].origin.neutral()] * START, []
    parks = [arena.keep(pads) for arena in arenas]
    goal, names, weights = rng.choice(goals), [m[0] for m in moves], [m[2] for m in moves]
    while len(pads) < ticks and not parks[0].state['terminal']:
        tried = rng.choices(range(len(moves)), weights, k=TRIES)
        replies = [arena.run([(b'B', park.slot, [tuple(moves[i][1]) for i in tried])])[0] for arena, park in zip(arenas, parks)]
        for i, one, other in zip(tried, *replies):
            tally['branches'] += 1
            tally['branch_ticks'] += len(moves[i][1])
            tally['branches_stopped'] += one[0] == 1
            found = differs(one, other)
            if found:
                differences.append({'tick': len(pads), 'branch': names[i], 'fields': found})
        if differences:
            break
        open_ = [k for k, (status, state) in enumerate(replies[0]) if status == 0 and not state['terminal']]
        if open_ and rng.random() < TOWARD:
            at = lambda k: replies[0][k][1]['position']
            taken = min(open_, key=lambda k: (at(k)[0] - goal[0]) ** 2 + (at(k)[1] - goal[1]) ** 2)
        else:
            taken = rng.choice(open_ or range(TRIES))
        pads += moves[tried[taken]][1]
        if replies[0][taken][0]:
            break                                   # a native stop: the walk ends in it, for the cold runs to compare
        kept = [arena.keep(moves[tried[taken]][1], park.slot) for arena, park in zip(arenas, parks)]
        for park in parks:
            park.close()
        parks = kept
        x, y = parks[0].state['position']
        if (x - goal[0]) ** 2 + (y - goal[1]) ** 2 < NEAR ** 2 or rng.random() < 0.15:
            goal = rng.choice(goals)
    for park in parks:
        park.close()
    return pads, differences


def every_tick(arenas, pads, tally):
    """The walk again, its state on every tick compared; the first difference, and what the ticks held."""
    slots, parks, states = [A.ORIGIN] * 2, [], []
    for start in range(0, len(pads), CHUNK):
        part = pads[start:start + CHUNK]
        items = [tuple(part[:k]) for k in range(1, len(part) + 1)]
        replies = [arena.run([(b'B', slot, items)])[0] for arena, slot in zip(arenas, slots)]
        for k, (one, other) in enumerate(zip(*replies)):
            found = differs(one, other)
            if found:
                return {'tick': start + k + 1, 'fields': found}, states
            if one[0] == 2 or (one[0] == 0 and states and states[-1]['terminal']):
                return None, states                 # the run had ended before this tick
            tally['ticks_compared'] += 1
            if one[0]:
                return None, states
            states.append(one[1])
        kept = [arena.keep(part, slot) for arena, slot in zip(arenas, slots)] if not states[-1]['terminal'] else []
        for park in parks:
            park.close()
        if not kept:
            break
        parks, slots = kept, [park.slot for park in kept]
    for park in parks:
        park.close()
    return None, states


def first_line(one, other):
    for number, (a, b) in enumerate(zip(one.splitlines(), other.splitlines())):
        if a != b:
            at = next((i for i, (p, q) in enumerate(zip(a, b)) if p != q), min(len(a), len(b)))
            return {'line': number, 'baseline': a[max(0, at - 120):at + 60].decode(errors='replace'),
                    'candidate': b[max(0, at - 120):at + 60].decode(errors='replace')}
    return {'line': None, 'lengths': [len(one), len(other)]}


def own_case(fighter):
    """The first floor case of the fighter this host holds, on whichever course: its controller and seed."""
    for case in json.loads(R.FLOORS.read_text())['cases']:
        if (case['setup']['fighter'], case.get('ibg', False), case.get('rng_codes', False)) == (FIGHTERS[fighter].kind, False, False):
            if (ROOT / case['case_file']).is_file():
                return ROOT / case['case_file']
    return None


def pairing(builds, fighter, course, seeds, ticks):
    """One fighter on one course: a row of the report."""
    row = {'fighter': fighter, 'course': course, 'differences': [], 'walks': []}
    case = own_case(fighter)
    if case is None:
        return dict(row, skipped='no qualified case on this host')
    origin, tally = R.Origin(case), collections.Counter()
    sessions = [R.RouteSession(build / EXECUTABLE, ASSETS, origin, setup=setup_for(fighter, course)) for build in builds]
    try:
        with R.RouteServer(sessions[0]) as server:
            server.step([origin.neutral()] * START)
            goals = [(item[2], item[3]) for item in server.items()]
            lines = server.geometry()
            goals += [((l[0] + l[2]) / 2, (l[1] + l[3]) / 2) for l in random.Random(0).sample(lines, min(len(goals), len(lines)))]
        for session in sessions:
            session.environment['BTT_ARENA_STOPS'] = '1'
        arenas = []
        try:
            for session in sessions:
                arenas.append(A.Arena(session, workers=1, slots=16))
            for seed in range(seeds):
                rng = random.Random(f'{fighter} {course} {seed}')
                pads, found = walk(arenas, library(origin, fighter, rng), goals, rng, ticks, tally)
                first, states = every_tick(arenas, pads, tally)
                outputs = [observed(session, R.Route(origin.id, pads)) for session in sessions]
                found += [first] if first else []
                if outputs[0] != outputs[1]:
                    found.append({'observed': first_line(outputs[0][0], outputs[1][0]),
                                  'ended': [outputs[0][1], outputs[1][1]]})
                items, struck = present(outputs[0][0])
                tally['observed_ticks'] += items.pop(None)
                hurt = sum(b['percent'] > a['percent'] for a, b in zip(states, states[1:]))
                walked = {'seed': seed, 'ticks': len(states), 'ended': outputs[0][1],
                          'terminal': bool(states and states[-1]['terminal']),
                          'targets_broken': 10 - states[-1]['remaining_targets'] if states else 0,
                          'times_hurt': hurt, 'percent': states[-1]['percent'] if states else 0,
                          'motions': sorted({s['motion_id'] for s in states}),
                          'flippers_struck': struck,
                          'item_ticks': {str(k): n for k, n in sorted(items.items())}}
                row['walks'].append(walked)
                for difference in found:
                    row['differences'].append(dict(difference, seed=seed, pads=[p.hex() for p in pads]))
        finally:
            said = []
            for arena in arenas:
                arena._stderr.seek(0)
                said.append(collections.Counter(arena._stderr.read().decode(errors='replace').splitlines()))
                arena.close()
        if len(said) == 2 and named(said[0]) != named(said[1]):
            row['differences'].append({'stops': [dict(s) for s in said]})
        row['stops'] = dict(named(said[0])) if said else {}
    finally:
        for session in sessions:
            session.close()
    return dict(row, **tally)


def named(stops):
    """Stop messages without the addresses a crash names, which are the build's."""
    out = collections.Counter()
    for text, n in stops.items():
        out[re.sub(r'\b[0-9a-f]{16}\b', 'ADDRESS', text)] += n
    return out


def present(output):
    """({item kind: ticks one was out; None: ticks}, how often a flipper was struck) in an observed run."""
    ticks, before, struck = collections.Counter({None: 0}), [], 0
    for line in output.splitlines():
        if line.startswith(b'{"course_tick"'):
            ticks[None] += 1
            ticks.update({int(kind) for kind in ITEM.findall(line)})
            now = FLIPPER.findall(line)
            struck += sum(a != b == SPINNING for a, b in zip(before, now))
            before = now
    return ticks, struck


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--fighters', default=','.join(FIGHTERS))
    parser.add_argument('--courses', default=','.join(COURSES))
    parser.add_argument('--seeds', type=int, default=3, help='walks a pairing')
    parser.add_argument('--ticks', type=int, default=900, help="a walk's length, if the fighter lives")
    parser.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    builds = [path.resolve() for path in (args.baseline, args.candidate)]
    for build in builds:
        if not (build / EXECUTABLE).is_file():
            parser.error(f'no {EXECUTABLE} in {build}')
    pairs = [(f, c) for f in args.fighters.split(',') for c in args.courses.split(',')]
    started, rows = time.time(), []
    with ProcessPoolExecutor(args.jobs) as pool:
        jobs = {pool.submit(pairing, builds, f, c, args.seeds, args.ticks): (f, c) for f, c in pairs}
        for job in as_completed(jobs):
            try:
                rows.append(job.result())
            except Exception as error:              # a pairing the sweep could not run is a finding, not an end to the rest
                f, c = jobs[job]
                rows.append({'fighter': f, 'course': c, 'walks': [], 'differences': [], 'failed': repr(error)[-600:]})
            for difference in rows[-1]['differences'][:1]:
                print(json.dumps({'DIFFERENT': [rows[-1]['fighter'], rows[-1]['course']],
                                  **{k: v for k, v in difference.items() if k != 'pads'}})[:900], flush=True)
    walks = [w for row in rows for w in row['walks']]
    total = lambda key: sum(row.get(key, 0) for row in rows)
    items, stops = collections.Counter(), collections.Counter()
    for w in walks:
        items.update(w['item_ticks'].keys())
    for row in rows:
        stops.update(row.get('stops', {}))
    summary = {
        'pairings': len(rows), 'pairings_failed': [[r['fighter'], r['course'], r['failed']] for r in rows if 'failed' in r],
        'pairings_skipped': [[r['fighter'], r['course']] for r in rows if 'skipped' in r],
        'pairings_different': sorted({(r['fighter'], r['course']) for r in rows if r['differences']}),
        'walks': len(walks), 'ticks_compared': total('ticks_compared'), 'observed_ticks': total('observed_ticks'),
        'branches': total('branches'), 'branch_ticks': total('branch_ticks'), 'branches_stopped_alike': total('branches_stopped'),
        'walks_ending_in_a_native_stop': sum(w['ended'] != 'ran' for w in walks),
        'walks_ending_in_failure_or_completion': sum(w['terminal'] for w in walks),
        'walks_breaking_a_target': sum(w['targets_broken'] > 0 for w in walks), 'targets_broken': sum(w['targets_broken'] for w in walks),
        'walks_hurt': sum(w['times_hurt'] > 0 for w in walks), 'times_hurt': sum(w['times_hurt'] for w in walks),
        'walks_striking_a_flipper': sum(w['flippers_struck'] > 0 for w in walks), 'flippers_struck': sum(w['flippers_struck'] for w in walks),
        'hanging_items': {name: {'walks': sum(str(kind) in w['item_ticks'] for w in walks),
                                 'ticks_out': sum(w['item_ticks'].get(str(kind), 0) for w in walks)} for kind, name in HANGING.items()},
        'stops': dict(stops.most_common()), 'walks_by_item_kind': dict(sorted(items.items(), key=lambda kv: int(kv[0]))),
        'seconds': round(time.time() - started, 1)}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps({'schema': 'btt.pairing-sweep.v1', 'builds': [str(b) for b in builds],
                                           'summary': summary, 'pairings': rows}, indent=1) + '\n')
    print(json.dumps(summary, indent=1))
    if summary['pairings_different'] or summary['pairings_failed']:
        sys.exit(1)


if __name__ == '__main__':
    main()
