#!/usr/bin/env python3
"""Archive search: a short search from Fox's recorded route is reproducible for
its seed, every archived route replays to its archived state (hash included),
and its best route's cold run completes in the frames the search reported. Under
a required opening the recorded route (which breaks another target first) is not
the best, and every archived state respects the opening."""
import argparse
import json
from pathlib import Path
import random
from dataclasses import replace

import route as R
from search import Search, Archive, Approaches, Launches, Refinements, fit, key_of

ROUNDS = 6


def check_approaches():
    """Crowded near-target air states must not erase all launch resources;
    capacity, ordering and snapshot ownership hold under replacement/eviction.
    Synthetic observations test retention only, never gameplay reachability.
    """
    archive = Archive(10, 30, [{0: (0, 100)}] * 1000, 2, order=(0,))
    pool = Approaches(archive, 4)
    base = dict(terminal=False, input_disabled=False, broken_targets=0, break_order='0',
                motion_id=29, allow_interrupt=0, ground_or_air=1, jumps_used=2, wall_jumps_used=0,
                wall=0, own_items=0, facing=1, velocity=(0, -1), position=(0, 90), tick=200, hash='air')
    ground = dict(base, ground_or_air=0, jumps_used=0, position=(0, 0), hash='ground')
    assert pool.offer((), ground)
    for x in range(0, 120, 10):
        pool.offer((), dict(base, position=(x, 90), hash=f'air-{x}'))
        assert len(pool.cells()) <= 4
    assert any(c.state['hash'] == 'ground' for c in pool.cells()), 'launch setup crowded out'
    for jumps in (3, 4):
        assert pool.offer((), dict(base, jumps_used=jumps, hash=f'jumps-{jumps}'))
    assert {c.state['jumps_used'] for c in pool.cells()} == {0, 2, 3, 4}
    for invalid in (dict(base, terminal=True), dict(base, input_disabled=True),
                    dict(base, break_order='2'), dict(base, motion_id=35)):
        assert not pool.offer((), invalid), 'invalid approach admitted'

    class Snapshot:
        closed = False
        def close(self):
            self.closed = True

    old = next(c for c in pool.cells() if c.state['hash'] == 'ground')
    old.snapshot = held = Snapshot()
    old.chosen = 7
    assert pool.offer((), dict(ground, tick=199, hash='earlier'))
    assert held.closed and old.snapshot is None, 'replaced snapshot leaked'
    replacement = next(c for c in pool.cells() if c.state['hash'] == 'earlier')
    assert replacement.chosen == 7, 'replacement reset its expansion history'
    assert pool.select(8, random.Random(7), 200) == [replacement], 'selection crossed route bound'
    chosen = pool.select(8, random.Random(7), 1000)
    assert len(chosen) == len({c.state['hash'] for c in chosen}) == 4
    # Force a context eviction, including a live snapshot on every candidate.
    held = []
    for cell in pool.cells():
        cell.snapshot = Snapshot()
        held.append(cell.snapshot)
    assert pool.offer((), dict(base, jumps_used=5, position=(0, 99), hash='new-resource'))
    assert sum(s.closed for s in held) == 1 and pool.peak == 4
    for cell in pool.cells():
        pool.close_cell(cell)


def check_launches():
    archive = Archive(10, 30, [{0: (100, 100)}] * 1000, 2, order=(0,))
    pool = Launches(archive, [(0, y, 100, y, 1, 0, 1) for y in (0, 20, 40)], 8)
    base = dict(terminal=False, input_disabled=False, broken_targets=0, break_order='0',
                motion_id=14, allow_interrupt=0, ground_or_air=0, jumps_used=0, wall_jumps_used=0,
                wall=0, own_items=0, facing=1, velocity=(0, 0), position=(10, 0), tick=200, hash='ground')
    for y in (0, 20, 40):
        assert pool.offer((), dict(base, position=(10, y), hash=f'floor-{y}'))
    for x in range(20, 100, 10):
        pool.offer((), dict(base, position=(x, 0), hash=f'x-{x}'))
    assert len(pool.cells()) <= 8 and len(pool.buckets) == 3, 'surface coverage lost'
    for _ in range(3):
        picked = pool.select(1, random.Random(7), 1000)
        assert len(picked) == 1
        picked[0].chosen += 1
    assert set(pool.selections.values()) == {1}, 'near-target surface monopolized picks'
    old = next(c for c in pool.cells() if c.state['position'][1] == 20)
    old.maneuvers.append(('old-state-only', old.state))
    old.chosen = 5
    assert pool.offer((), dict(old.state, tick=199, hash='earlier'))
    replacement = next(c for c in pool.cells() if c.state['hash'] == 'earlier')
    assert replacement.chosen == 5 and not replacement.maneuvers and not old.maneuvers
    assert pool.select(1, random.Random(7), 200, exclude=('earlier',)) == [], 'bound/exclusion ignored'
    for bad in (dict(base, ground_or_air=1), dict(base, motion_id=24), dict(base, input_disabled=True),
                dict(base, motion_id=43, allow_interrupt=0), dict(base, break_order='2')):
        assert not pool.offer((), bad), 'unusable launch admitted'
    assert pool.surface(dict(base, position=(20, 150))) == ('region', 0, 5), 'stale floor forced on moving state'


def check_refinements():
    archive = Archive(10, 30, [{0: (100, 100)}] * 1000, 2, order=(0,))
    pool = Launches(archive, [(0, 0, 100, 0, 1, 0, 1)], 8)
    state = dict(terminal=False, input_disabled=False, broken_targets=0, break_order='0',
                 motion_id=14, allow_interrupt=0, ground_or_air=0, jumps_used=0, wall_jumps_used=0,
                 wall=0, own_items=0, facing=1, velocity=(0, 0), position=(10, 0), tick=200, hash='lease')
    assert pool.offer((), state)
    original = pool.cells()[0]
    original.maneuver_goal = 0
    original.maneuvers = [('candidate', dict(state, position=(80, 90), tick=220))]
    leases = Refinements(archive, visits=3, capacity=1)
    leases.offer([original])
    assert leases.admitted == leases.peak == 1
    lease = leases.cells()[0]
    assert lease is not original and lease.maneuvers is not original.maneuvers
    assert pool.offer((), dict(state, tick=199, hash='earlier'))
    assert not original.maneuvers and lease.maneuvers, 'pool eviction erased lease'
    rng = random.Random(7)
    for remaining in (2, 1, 0):
        assert leases.select(10, rng, 1000) == [lease]
        assert lease.refinement_left == remaining
    leases.retire(1000)
    assert not leases.cells() and leases.completed == 1 and leases.picks == 3
    leases.offer([lease])
    leases.offer([original])
    assert leases.admitted == 1, 'spent state admitted again'
    original.maneuvers = [('candidate', dict(state, position=(80, 90), tick=220))]
    leases.offer([original])
    assert not leases.cells(), 'hash budget reset after retirement'
    bounded = Refinements(archive, 3)
    bounded.offer([original])
    assert not bounded.select(1, rng, 200) and bounded.expired == 1
    original.maneuvers = [('idle', state)]
    no_gain = Refinements(archive, 3)
    no_gain.offer([original])
    assert not no_gain.cells(), 'unproductive launch leased'

    # A mass of good states on one surface must leave capacity for another;
    # adjacent native states in one position bin do not consume separate leases.
    diverse = Refinements(archive, 3, diverse=True)
    original.maneuvers = [('candidate', dict(state, position=(80, 90), tick=220))]
    candidates = [replace(original, state=dict(state, position=(x, 0), hash=f'{surface}-{x}'),
                          launch_context=(0, 0, ('floor', surface)))
                  for surface in (0, 1) for x in (0, 1, 10, 20, 30, 40, 50)]
    diverse.offer(candidates)
    assert len(diverse.cells()) == 8 and diverse.surface_peak == 4
    assert diverse.quota_deferrals > 0
    assert len({(c.launch_context, int(c.state['position'][0] // 10)) for c in diverse.cells()}) == 8
    # After retirement, lifetime admission favors a new surface even when the
    # already-used surface supplies a better local improvement.
    fair = Refinements(archive, 1, capacity=1, diverse=True)
    fair.offer(candidates[:1])
    fair.select(1, rng, 1000)
    fair.retire(1000)
    fair.offer([candidates[2], candidates[7]])
    assert fair.cells()[0].launch_context[-1] == ('floor', 1)


def run(session, origin, movement_options=False, checkpoints=False, approach_pool=False, wall_aware_guide=False,
        composable_movement=False, launches=False, launch_refinements=0, diverse_refinements=False):
    with Search(session, workers=3, seed=7, branches=16, movement_options=movement_options,
                checkpoints=checkpoints, approach_pool=approach_pool, approach_cap=64,
                wall_aware_guide=wall_aware_guide, composable_movement=composable_movement,
                launch_pool=launches, launch_cap=64, persistent_movement=launches, ground_options=launches,
                launch_refinements=launch_refinements, diverse_refinements=diverse_refinements) as search:
        search.seed_route(origin.recorded)
        # Identical locations with different remaining jumps must not merge,
        # including resources only multi-jump fighters can possess.
        resource_states = [dict(search.root.state, input_disabled=False, jumps_used=j) for j in range(1, 6)]
        assert len({key_of(s, 10) for s in resource_states}) == len(resource_states), 'jump resources collapsed'
        for _ in range(ROUNDS):
            search.round()
        cells = sorted(search.retained_cells(), key=lambda c: (c.tick, repr(c.key)))
        sample = random.Random(1).sample(cells, min(12, len(cells)))
        for cell in sample:
            with search.root.keep(cell.pads) as replayed:
                assert replayed.state['hash'] == cell.state['hash'], (cell.key, cell.tick, 'archived route replay')
        if approach_pool:
            assert search.approaches.peak <= 64 and search.approaches.picks > 0
            for cell in search.approaches.cells():
                assert search.archive.allowed(cell.state)
                assert search.snapshot(cell).state['hash'] == cell.state['hash'], 'approach replay'
        if launches:
            assert search.launches.peak <= 64 and search.launches.picks > 0
            for cell in search.launches.cells():
                assert len(cell.maneuvers) <= 8 and search.archive.allowed(cell.state)
                assert search.snapshot(cell).state['hash'] == cell.state['hash'], 'launch replay'
        if launch_refinements or diverse_refinements:
            assert search.refinements.peak <= 16 and search.refinements.picks > 0
            assert search.refinements.picks <= 3 * search.refinements.admitted
            for cell in search.refinements.cells():
                assert search.snapshot(cell).state == cell.state, 'leased state replay'
            if diverse_refinements:
                assert search.refinements.surface_peak <= 4
        frames, tick, pads, _ = search.best
        # A completion earlier in a round shortens the best route before its path
        # is reseeded; a bin at or past the new end has nothing to splice.
        splicing = next(c for c in cells if search.splices(c))
        saved = search.best
        search.best = (frames, splicing.tick, pads[:splicing.tick], saved[3])
        assert search.splices(splicing) == [], 'splice past the best route'
        search.best = (frames, splicing.tick + 1, pads[:splicing.tick + 1], saved[3])
        assert all(len(s) == 1 for s in search.splices(splicing)), 'splice past a shortened best route'
        search.best = saved
        return (search.report(), frames, tick, pads,
                [(c.key, c.tick, c.pads) for c in cells])


def constrained(session, origin):
    with Search(session, workers=3, seed=7, branches=16, order=(4, 0)) as search:
        search.seed_route(origin.recorded)
        assert search.best is None and search.path, 'a seed breaking the opening became the best'
        for _ in range(ROUNDS):
            search.round()
        masks = {cell.key[0] for cell in search.archive.cells.values()}
        assert all(search.archive.allowed(cell.state) for cell in search.archive.cells.values()), \
            'archived state breaks the opening'
        # Break orders as the server reports them: one hex digit of slot+1 per break.
        allowed = lambda order: search.archive.allowed({'break_order': order})
        assert allowed('0') and allowed('5') and allowed('51') and allowed('513')
        # The recorded route's opening (2, 1, 5) and then 4: target 4 is among
        # the broken but did not break first.
        assert not allowed('3') and not allowed('3265') and not allowed('53')
        assert search.archive.settled({'break_order': '513'}) and not search.archive.settled({'break_order': '5'})
        return len(masks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    check_approaches()
    check_launches()
    check_refinements()
    # Condition maxima must not erase actions that can execute after an early match.
    steps = (R.Step(None, 0, 60, 'wall'), R.Step(None, 1, 1))
    program = fit(steps, 48)
    assert program.steps == steps and program.limit == 48 and program.abort_on_timeout
    origin = next((R.Origin(p) for p in R.origin_cases() if p.is_file() and
                   json.loads(p.read_text())['id'] == 'fox-fox11-18'), None)
    if origin is None:
        print('skip: no qualified Fox case')
        return
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        first, again = run(session, origin), run(session, origin)
        assert first == again, 'search is not reproducible for its seed and worker count'
        movement, repeated = run(session, origin, True), run(session, origin, True)
        assert movement == repeated and movement[0]['movement_branches'] > 0, 'movement search reproducibility'
        checkpoints, repeated = run(session, origin, True, True), run(session, origin, True, True)
        assert checkpoints == repeated and checkpoints[0]['checkpoint_offers'] > 0, 'checkpoint search reproducibility'
        approaches, repeated = run(session, origin, True, False, True), run(session, origin, True, False, True)
        assert approaches == repeated and approaches[0]['approach_picks'] > 0, 'approach search reproducibility'
        walls = run(session, origin, True, False, True, True)
        repeated = run(session, origin, True, False, True, True)
        assert walls == repeated and walls[0]['approach_picks'] > 0, 'wall-aware search reproducibility'
        composed = run(session, origin, approach_pool=True, wall_aware_guide=True, composable_movement=True)
        repeated = run(session, origin, approach_pool=True, wall_aware_guide=True, composable_movement=True)
        assert composed == repeated and composed[0]['movement_branches'] > 0, 'composable search reproducibility'
        launch = run(session, origin, approach_pool=True, wall_aware_guide=True, composable_movement=True, launches=True)
        repeated = run(session, origin, approach_pool=True, wall_aware_guide=True, composable_movement=True, launches=True)
        assert launch == repeated and launch[0]['persistent_expansions'] > 0, 'launch search reproducibility'
        refined = run(session, origin, approach_pool=True, wall_aware_guide=True,
                      launches=True, launch_refinements=3)
        repeated = run(session, origin, approach_pool=True, wall_aware_guide=True,
                       launches=True, launch_refinements=3)
        assert refined == repeated, 'leased refinement reproducibility'
        diverse = run(session, origin, approach_pool=True, wall_aware_guide=True,
                      launches=True, diverse_refinements=True)
        repeated = run(session, origin, approach_pool=True, wall_aware_guide=True,
                       launches=True, diverse_refinements=True)
        assert diverse == repeated, 'diverse refinement reproducibility'
        opening_masks = constrained(session, origin)
        report, frames, tick, pads, _ = first
        result = session.run(R.Route(origin.id, pads), full=False)
        assert result.stop_reason == 'completed' and result.match_frames == frames and result.ticks == tick, \
            (R.summary(result), frames, tick)
    summary = {'passed': True, 'rounds': ROUNDS, 'opening_masks': opening_masks, 'cells': report['cells'], 'branches': report['branches'],
               'best_frames': frames, 'native_stops': report['native_stops'],
               'movement_branches': movement[0]['movement_branches'],
               'checkpoints': checkpoints[0]['checkpoints'],
               'checkpoint_offers': checkpoints[0]['checkpoint_offers'],
               'approach_picks': approaches[0]['approach_picks'], 'approach_peak': approaches[0]['approach_peak'],
               'wall_aware_approach_picks': walls[0]['approach_picks'], 'wall_aware_cells': walls[0]['cells'],
               'composable_movement_branches': composed[0]['movement_branches'],
               'launch_picks': launch[0]['launch_picks'], 'persistent_expansions': launch[0]['persistent_expansions'],
               'ground_branches': launch[0]['ground_branches'], 'refinement': refined[0]['refinement'],
               'diverse_refinement': diverse[0]['refinement']}
    if args.report:
        args.report.write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
