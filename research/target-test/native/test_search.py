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
from search import Search, Archive, Approaches, Launches, fit, key_of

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
    old.chosen = 5
    assert pool.offer((), dict(old.state, tick=199, hash='earlier'))
    replacement = next(c for c in pool.cells() if c.state['hash'] == 'earlier')
    assert replacement.chosen == 5
    assert pool.select(1, random.Random(7), 200, exclude=('earlier',)) == [], 'bound/exclusion ignored'
    for bad in (dict(base, ground_or_air=1), dict(base, motion_id=24), dict(base, input_disabled=True),
                dict(base, motion_id=43, allow_interrupt=0), dict(base, break_order='2')):
        assert not pool.offer((), bad), 'unusable launch admitted'
    assert pool.surface(dict(base, position=(20, 150))) == ('region', 0, 5), 'stale floor forced on moving state'


def run(session, origin, **ablation):
    """A short search with the defaults, or with the named mechanisms switched off."""
    with Search(session, workers=3, seed=7, branches=16, approach_cap=64, launch_cap=64, **ablation) as search:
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
        if search.approaches:
            assert search.approaches.peak <= 64 and search.approaches.picks > 0
            for cell in search.approaches.cells():
                assert search.archive.allowed(cell.state)
                assert search.snapshot(cell).state['hash'] == cell.state['hash'], 'approach replay'
        if search.launches:
            assert search.launches.peak <= 64 and search.launches.picks > 0
            for cell in search.launches.cells():
                assert search.archive.allowed(cell.state)
                assert search.snapshot(cell).state['hash'] == cell.state['hash'], 'launch replay'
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


def job(session, origin, ablation):
    return constrained(session, origin) if ablation is None else run(session, origin, **ablation)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    check_approaches()
    check_launches()
    # Condition maxima must not erase actions that can execute after an early match.
    steps = (R.Step(None, 0, 60, 'wall'), R.Step(None, 1, 1))
    program = fit(steps, 48)
    assert program.steps == steps and program.limit == 48 and program.abort_on_timeout
    origin = R.completing_origin('fox')
    if origin is None:
        print('skip: no qualified Fox case')
        return
    plain = dict(learn=False, movement_options=False, launch_pool=False, approach_pool=False)
    # Independent searches, each in its own process and session: the defaults
    # twice and the bare search twice (reproducibility across processes), each
    # mechanism switched off alone, and the constrained opening.
    jobs = {'first': {}, 'again': {}, 'bare': plain, 'repeated': plain,
            **{name: {name: False} for name in plain}, 'constrained': None}
    results = dict(zip(jobs, R.map_origins(job, args.executable, args.asset_root, [origin.case_path] * len(jobs),
                                           [(ablation,) for ablation in jobs.values()], workers=len(jobs))))
    first, bare = results['first'], results['bare']
    assert first == results['again'], 'search is not reproducible for its seed and worker count'
    assert first[0]['movement_branches'] > 0 and first[0]['approach_picks'] > 0 and first[0]['launch_picks'] > 0
    assert first[0]['corrections'] > 0, 'the learned guide made no correction'
    assert bare == results['repeated'] and bare != first, 'bare search reproducibility'
    assert bare[0]['movement_branches'] == bare[0]['approach_picks'] == bare[0]['launch_picks'] == 0
    ablations = {name: results[name] for name in plain}
    for name, value in ablations.items():
        assert value != first, f'{name} ablation changed nothing'
    opening_masks = results['constrained']
    report, frames, tick, pads, _ = first
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        result = session.run(R.Route(origin.id, pads), full=False)
    assert result.stop_reason == 'completed' and result.match_frames == frames and result.ticks == tick, \
        (R.summary(result), frames, tick)
    summary = {'passed': True, 'rounds': ROUNDS, 'opening_masks': opening_masks, 'cells': report['cells'], 'branches': report['branches'],
               'best_frames': frames, 'native_stops': report['native_stops'],
               'movement_branches': report['movement_branches'], 'corrections': report['corrections'],
               'approach_picks': report['approach_picks'], 'approach_peak': report['approach_peak'],
               'launch_picks': report['launch_picks'], 'launch_surfaces': report['launch_surfaces'],
               'bare_cells': bare[0]['cells'],
               'ablation_cells': {name: value[0]['cells'] for name, value in ablations.items()}}
    if args.report:
        args.report.write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
