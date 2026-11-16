#!/usr/bin/env python3
"""rl_tour_dig on the engine, along Fox's recorded clear: a route's windows run
from the origin and from each break through the next targets of its order, and
targets broken on one tick share a window; a dig seeded with its route holds the
route's states in every stage of its window, each with pads that replay to it
from the entry; and two workers trading cells over a few windows write a route
that completes its course no later than the one they were given. Skips without
numpy, torch or the qualified Fox case."""
import argparse
import json
from pathlib import Path
import tempfile

import route as R
from test_learn import origin_fox


def check_windows(D):
    breaks = [(0, 0b0000), (100, 0b0010), (150, 0b1011)]
    assert D.windows(breaks, [1, 0, 3, 2], 2) == [(150, (2,)), (100, (0, 3)), (0, (1, 0)), (100, (3, 0)), (0, (0, 1))]
    assert D.windows(breaks, [1, 0, 3, 2], 9)[2:] == [(0, (1, 0, 3, 2)), (100, (3, 0, 2)), (0, (0, 1, 3, 2))]


def check_leads(U, D):
    pads = tuple(R.Pad.from_hex(f'00400000{value:02x}808080') for value in range(0x30, 0x30 + 60))
    lead, flat = U.NO_LEAD, ()
    for i in range(0, 60, 2):
        lead, flat = U.Lead(lead, pads[i:i + 2]), flat + pads[i:i + 2]
        assert lead.whole() == flat and len(lead) == len(flat) and lead.depth <= U.Lead.DEEP, 'a long chain is folded'
    assert not U.NO_LEAD and U.NO_LEAD.whole() == ()
    # Two cells sent apart arrive as two chains; a process holds their common way once.
    import pickle
    one, other = U.Lead(U.Lead(None, pads[:5]), pads[5:9]), U.Lead(U.Lead(None, pads[:5]), pads[9:12])
    leads = D.Leads()
    first, second = (leads.adopt(pickle.loads(pickle.dumps(lead)), {}) for lead in (one, other))
    assert first.whole() == one.whole() and second.whole() == other.whole() and first.before is second.before
    assert leads.adopt(pickle.loads(pickle.dumps(one)), {}) is first


def check_seed(C, U, D, config, whole):
    env = U.TourEnv(config, ([], {}, []), 0, seed=5)
    try:
        breaks, order = D.breaks_of(env.world, whole)
        first, goals = D.windows(breaks, order, 2)[3]
        assert goals == tuple(order[-4:-2])
        prefix = ''.join(pad.hex() for pad in whole[:first])
        env.assign([('window', first, prefix, {goals[0]: 1.0})], {}, [('window', prefix, goals)])
        dig = env.digs['window', goals]
        D.seed(env, dig, whole[first:])
        assert {key[0] for key in dig.cells} == {0, 1}, 'the route passes through both stages of its window'
        done = next(tick for tick, mask in breaks if all(mask >> goal & 1 for goal in goals))
        for key, cell in list(dig.cells.items())[::7]:
            assert cell[0] < done - first and cell[1].whole() == whole[first:first + cell[0]]
            with dig.parked.keep(cell[1].whole()) if cell[1] else dig.parked.keep() as cold:
                assert dig.cell(cold.state) == key and cold.state['tick'] - dig.tick == cell[0]
        return len(dig.cells)
    finally:
        env.close()


def check_splice(D, session, whole, breaks):
    """A stretch that is the route's own, through one of its breaks, joins the rest with no bridge and is the route again."""
    text, done = ''.join(pad.hex() for pad in whole), breaks[4][0]
    ticks, joined = D.splice(session, 2, text[:done * 16], text, done)
    assert ticks == len(whole) and joined == text


def check_sweep(C, T, U, D, origin, args, whole, folder):
    import torch
    model = T.networks((32, 32), 0.0, width=len(U.OBSERVATION_NAMES), courses=1)
    torch.save({'model': model.state_dict(), 'hidden': [32, 32], 'courses': ['fox']}, folder / 'policy.pt')
    (folder / 'route.json').write_text(json.dumps(R.Route(origin.id, whole).to_json()))
    ticks = D.main(['--case', str(origin.case_path), '--policy', str(folder / 'policy.pt'), '--course', 'fox',
                    '--route', str(folder / 'route.json'), '--output', str(folder / 'out.json'),
                    '--build-dir', str(args.executable.resolve().parent), '--asset-root', str(args.asset_root),
                    '--workers', '2', '--envs', '4', '--goals', '2', '--minutes', '0.1', '--hours', '0.008', '--sync', '2'])
    out = R.load_route(folder / 'out.json', origin)
    assert len(out.pads) == ticks <= len(whole)
    rows = [json.loads(line) for line in (folder / 'out.log.jsonl').read_text().splitlines()]
    windows = [row for row in rows if row['event'] == 'window']
    assert windows and all(row['cells'] for row in windows), 'workers traded cells in every window'
    for before, after in zip(windows, windows[1:]):
        if after['window']['onward']:
            # A window done sooner with the route no better is carried on from where it ended, to the end.
            assert before['dig'] <= before['route'] - 3 and after['window']['first'] == before['window']['first'] + before['dig']
            assert set(after['window']['goals']).isdisjoint(before['window']['goals'])
    return {'ticks': ticks, 'windows': len(windows), 'cells': [row['cells'] for row in windows]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path, help="where the gate keeps this run's result")
    args = parser.parse_args()
    try:
        import numpy  # noqa: F401
        import torch  # noqa: F401
    except ImportError:
        print('skip: numpy or torch missing')
        return 0
    import rl_course as C
    import rl_course_train as T
    import rl_tour as U
    import rl_tour_dig as D
    check_windows(D)
    check_leads(U, D)
    origin = origin_fox()
    if origin is None:
        print('skip: qualified Fox case missing')
        return 0
    executable, asset_root = str(args.executable.resolve()), str(args.asset_root.resolve())
    with R.RouteSession(executable, asset_root, origin) as session:
        result = session.run(origin.recorded, full=False)
        assert result.stop_reason == 'completed'
        whole = origin.recorded.pads[:result.ticks]
        assert T.verified(session, ''.join(pad.hex() for pad in whole)) is not None
        with U.S.World(session, calibrate=False, geometry=False) as world:
            check_splice(D, session, whole, D.breaks_of(world, whole)[0])
    config = U.Config(case=str(origin.case_path), executable=executable, asset_root=asset_root, geometry=True, dig_share=1.0)
    report = {'seeded': check_seed(C, U, D, config, whole)}
    with tempfile.TemporaryDirectory() as folder:
        report['sweep'] = check_sweep(C, T, U, D, origin, args, whole, Path(folder))
    print(json.dumps({**report, 'passed': True}))
    if args.report:
        args.report.write_text(json.dumps({**report, 'passed': True}) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
