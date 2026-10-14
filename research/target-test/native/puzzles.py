#!/usr/bin/env python3
"""Navigation puzzles: the search's movement measured on its own.

A puzzle is a start state and one target to break: an origin case, a prefix of
inputs on it, the goal slot, and a reference tick count where one is known. The
search runs from the prefix (search.py `Search` with `prefix` and `goal`) until
the goal breaks, and the score is the ticks from the prefix to that break, with
the wall-clock and branches it took. Whole-route runs take an hour and fail in
one place; a suite of puzzles says where movement fails and whether a change
helps, in minutes.

Two kinds of puzzle come from `build`:
  recorded  the origin's recording cut at each target break: from the state after
            break i, break the target the human broke next, with the human's own
            tick count as the reference. The recording supplies only the start
            state and the bar; the search never sees its inputs.
  scratch   from a calibration origin's start state, break each target. No
            reference: these ask whether a target can be reached at all.

`run` writes results.jsonl under local/search/puzzles/<name>/ (one row per
puzzle), the solving route, the archive dump and its heatmap; `compare` prints
runs side by side. Routes are native predictions until their capture matches.
"""
import argparse
from fnmatch import fnmatch
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from hashlib import sha256

import route as R
import shortcuts as S
from dtm_intake import ROOT, require
from heatmap import render
from search import Search, opening_of

HERE = Path(__file__).resolve().parent
SUITES = HERE / 'puzzles'
RUNS = ROOT / 'research/target-test/local/search/puzzles'
SCHEMA = 'btt.puzzles.v1'
SLOTS = 10


def find_origin(origin_id):
    for path in R.origin_cases() + R.calibrated_cases():
        if path.is_file() and json.loads(path.read_text())['id'] == origin_id:
            return R.Origin(path)
    raise SystemExit(f'no qualified or calibrated case has id {origin_id!r}')


def breaks(session, route):
    """(tick, slot) of each target break along a route, in break order."""
    found = []
    with R.RouteServer(session) as server:
        with server.keep() as walker:
            order = ()
            for tick in range(len(route.pads)):
                state = walker.step(route.pads[tick:tick + 1])
                now = opening_of(state)
                found += [(state['tick'], slot) for slot in now[len(order):]]
                order = now
                if state['terminal']:
                    break
    return found


def recorded_puzzles(session, origin):
    """From each break of the origin's recording, the human's next target."""
    route = origin.recorded
    cuts = [(0, None)] + breaks(session, route)
    puzzles = []
    for index, ((tick, _), (next_tick, slot)) in enumerate(zip(cuts, cuts[1:])):
        puzzles.append({'name': f'{origin.id}-after{index:02d}-t{slot}', 'kind': 'recorded',
                        'origin': origin.id,
                        'prefix': [pad.hex() for pad in route.pads[:tick]], 'goal': slot,
                        'reference_ticks': next_tick - tick})
    return puzzles


def scratch_puzzles(origin):
    return [{'name': f'{origin.id}-t{slot}', 'kind': 'scratch', 'origin': origin.id,
             'prefix': [], 'goal': slot, 'reference_ticks': None} for slot in range(SLOTS)]


def load_suite(path):
    value = json.loads(Path(path).read_text())
    require(value.get('schema') == SCHEMA, 'unknown puzzle suite schema')
    return value['puzzles']


def run_puzzle(session, puzzle, args, folder):
    """One puzzle under its budget; returns the result row."""
    origin = session.origin
    prefix = tuple(R.Pad.from_hex(text) for text in puzzle['prefix'])
    started = perf_counter()
    first = None
    first_route = route = None
    shortcut_options = S.options(args)
    with Search(session, args.workers, args.seed, cell_size=args.cell_size, temperature=args.temperature,
                branches=args.branches, snapshot_cap=args.snapshot_cap, prefix=prefix, goal=puzzle['goal'],
                key_velocity=args.key_velocity, learn=args.learn_guide,
                movement_options=args.movement_options, movement_limit=args.movement_limit,
                checkpoints=args.checkpoints, approach_pool=args.approach_pool,
                approach_cap=args.approach_cap, wall_aware_guide=args.wall_aware_guide,
                composable_movement=args.composable_movement, launch_pool=args.launch_pool,
                launch_cap=args.launch_cap, persistent_movement=args.persistent_movement,
                ground_options=args.ground_options, launch_refinements=args.launch_refinements,
                diverse_refinements=args.diverse_refinements) as search:
        while perf_counter() - started < 60 * args.minutes:
            if args.max_program_ticks is not None and search.stats['program_ticks'] >= args.max_program_ticks:
                break
            search.round()
            if search.solved is not None and first is None:
                first = {'ticks': search.solved[0] - search.root.tick, 'seconds': round(perf_counter() - started, 1),
                         'branches': search.stats['branches'], 'rounds': search.stats['rounds']}
                if shortcut_options['passes']:
                    first_route = search.route(search.solved[1])
                if not args.improve:
                    break
        report = search.report()
        native_stops = search.save_stops(folder, f'{puzzle["name"]}-')
        if search.solved is not None:
            route = search.route(search.solved[1])
        search.dump(folder / f'{puzzle["name"]}.archive.json')
    discovery_seconds = perf_counter() - started
    refinement = None
    if route is not None:
        output = folder / f'{puzzle["name"]}.json'
        if shortcut_options['passes']:
            # Keep first discovery even when --improve later finds a better raw
            # route. All shortcut native snapshots are opened after Search exits.
            first_output = folder / f'{puzzle["name"]}.first.json'
            S.write_json(first_output, first_route.to_json())
            route, refinement = S.refine_route(
                session, route, output=output, goal=puzzle['goal'], start_tick=len(prefix),
                workers=args.workers, discovery_seconds=discovery_seconds,
                discovery_work={k: report[k] for k in ('branches', 'rounds', 'program_ticks')},
                discovery_native_stops=report['native_stops'], **shortcut_options)
        else:
            # The cold run is the prediction a capture is compared with.
            cold = session.run(route, full=False)
            require(cold.ticks >= report['solved_tick'], f'solving route stopped early: {R.summary(cold)}')
            S.write_json(output, route.to_json())
            with R.RouteServer(session) as replay:
                if prefix:
                    replay.step(route.pads[:len(prefix)])
                trace = [replay.state]
                for pad in route.pads[len(prefix):]:
                    trace.append(replay.step((pad,)))
                require(trace[-1]['broken_targets'] >> puzzle['goal'] & 1, 'cold replay did not break the goal')
            S.write_json(folder / f'{puzzle["name"]}.trace.json', trace)
    (folder / f'{puzzle["name"]}.html').write_text(
        render(json.loads((folder / f'{puzzle["name"]}.archive.json').read_text())))
    result = {'puzzle': puzzle['name'], 'kind': puzzle['kind'], 'origin': origin.id, 'goal': puzzle['goal'],
            'initial_state': {key: search.root.state[key] for key in
                              ('position', 'velocity', 'motion_id', 'jumps_used', 'ground_or_air')},
            'prefix_ticks': len(prefix), 'reference_ticks': puzzle['reference_ticks'],
            'solved': first is not None, 'first': first, 'ticks': report['solved_ticks'],
            'seconds': round(perf_counter() - started, 1), 'rounds': report['rounds'],
            'branches': report['branches'], 'cells': report['cells'], 'levels': report['levels'],
            'native_stops': report['native_stops'], 'corrections': report['corrections'],
            'native_stop_examples': native_stops,
            'movement_branches': report['movement_branches'],
            'program_ticks': report['program_ticks'],
            'checkpoints': report['checkpoints'], 'checkpoint_offers': report['checkpoint_offers'],
            **{k: report[k] for k in ('approach_cells', 'approach_offers', 'approach_picks', 'approach_peak')},
            **{k: report[k] for k in ('launch_cells', 'launch_picks', 'launch_offers', 'launch_peak',
                                    'launch_surfaces', 'maneuver_elites', 'ground_branches', 'ground_proposals',
                                    'ground_executed', 'persistent_expansions', 'persistent_reuses', 'refinement')},
            'motion_entries': report['motion_entries'],
            'executed_moves': report['executed_moves'],
            'program_stops': report['program_stops'], 'program_steps': report['program_steps']}
    if shortcut_options['passes']:
        result.update(ticks=refinement['refined_ticks'] if refinement else report['solved_ticks'],
                      discovery_ticks=report['solved_ticks'],
                      refined_ticks=refinement['refined_ticks'] if refinement else None,
                      discovery_seconds=discovery_seconds,
                      refinement_seconds=refinement['refinement_seconds'] if refinement else 0.0,
                      refinement_native_stops=refinement['refinement_native_stops'] if refinement else 0,
                      shortcut_refinement=refinement,
                      first_route=str(folder / f'{puzzle["name"]}.first.json') if first_route else None,
                      pipeline_cost=refinement['pipeline_cost'] if refinement else {
                          'seconds': discovery_seconds,
                          'work': {'discovery': {k: report[k] for k in ('branches', 'rounds', 'program_ticks')},
                                   'refinement': {}}, 'native_stops': report['native_stops']})
    return result


def table(rows, columns):
    widths = [max(len(name), *(len(str(row.get(name, ''))) for row in rows)) for name in columns]
    print('  '.join(name.ljust(w) for name, w in zip(columns, widths)))
    for row in rows:
        print('  '.join(str(row.get(name, '')).ljust(w) for name, w in zip(columns, widths)))


def summary_rows(results):
    rows = []
    for row in results:
        first = row.get('first') or {}
        reference = row['reference_ticks']
        rows.append({'puzzle': row['puzzle'], 'ref': reference if reference is not None else '-',
                     'first': first.get('ticks', '-'), 'best': row['ticks'] if row['ticks'] is not None else '-',
                     'ratio': f"{first['ticks'] / reference:.2f}" if first and reference else '-',
                     'seconds': first.get('seconds', '-'), 'branches': row['branches'], 'cells': row['cells']})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)

    build = sub.add_parser('build', help='write a suite from an origin recording and scratch origins')
    build.add_argument('--origin', help='qualified case id whose recording is cut at each break')
    build.add_argument('--scratch-origin', action='append', default=[], help='case id for scratch puzzles')
    build.add_argument('--build-dir', type=Path, required=True)
    build.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    build.add_argument('--output', type=Path, required=True)

    run = sub.add_parser('run', help='run every puzzle of a suite under a budget')
    run.add_argument('--suite', type=Path, required=True)
    run.add_argument('--name', required=True, help='run name under local/search/puzzles/')
    run.add_argument('--build-dir', type=Path, required=True)
    run.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    run.add_argument('--select', default='*', help='puzzle name glob')
    run.add_argument('--minutes', type=float, default=5)
    run.add_argument('--max-program-ticks', type=int,
                     help='stop at the next round boundary after this simulated-tick budget')
    run.add_argument('--improve', action='store_true', help='keep searching for an earlier break after the first')
    run.add_argument('--workers', type=int, default=os.cpu_count() or 1)
    run.add_argument('--seed', type=int, default=1)
    run.add_argument('--branches', type=int, default=64)
    run.add_argument('--cell-size', type=float, default=10.0)
    run.add_argument('--temperature', type=float, default=30.0)
    run.add_argument('--snapshot-cap', type=int, default=6000)
    run.add_argument('--key-velocity', action='store_true')
    run.add_argument('--learn-guide', action='store_true')
    run.add_argument('--wall-aware-guide', action='store_true')
    run.add_argument('--movement-options', action='store_true')
    run.add_argument('--composable-movement', action='store_true',
                     help='experimental editable movement phases; implies --movement-options')
    run.add_argument('--movement-limit', type=int, default=120)
    run.add_argument('--launch-pool', action='store_true')
    run.add_argument('--launch-cap', type=int, default=256)
    run.add_argument('--launch-refinements', type=int, default=0,
                        help='extra expansions per promising exact launch (0 disables; implies persistent movement)')
    run.add_argument('--diverse-refinements', action='store_true',
                     help='balance refinement leases across surfaces; implies 3 launch refinements if zero')
    run.add_argument('--persistent-movement', action='store_true')
    run.add_argument('--ground-options', action='store_true')
    run.add_argument('--checkpoints', action='store_true')
    run.add_argument('--approach-pool', action='store_true')
    run.add_argument('--approach-cap', type=int, default=256)
    S.add_arguments(run)

    compare = sub.add_parser('compare', help='print runs side by side')
    compare.add_argument('names', nargs='+')
    args = parser.parse_args()
    if args.command == 'run' and args.max_program_ticks is not None:
        require(args.max_program_ticks > 0, 'program tick budget must be positive')

    if args.command == 'build':
        puzzles = []
        if args.origin:
            origin = find_origin(args.origin)
            with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
                puzzles += recorded_puzzles(session, origin)
        for origin_id in args.scratch_origin:
            puzzles += scratch_puzzles(find_origin(origin_id))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps({'schema': SCHEMA, 'puzzles': puzzles}, indent=1) + '\n')
        table([{'puzzle': p['name'], 'goal': p['goal'], 'prefix': len(p['prefix']), 'ref': p['reference_ticks']}
               for p in puzzles], ['puzzle', 'goal', 'prefix', 'ref'])
    elif args.command == 'run':
        folder = RUNS / args.name
        require(not folder.exists(), 'preserve existing puzzle run')
        folder.mkdir(parents=True)
        puzzles = [p for p in load_suite(args.suite) if fnmatch(p['name'], args.select)]
        require(puzzles, 'no puzzle matches')
        settings = {k: v for k, v in vars(args).items() if k not in ('command', 'suite', 'name', 'build_dir', 'asset_root')}
        executable = args.build_dir / 'scene-start-probe'
        identity = {'executable': str(executable), 'executable_sha256': sha256(executable.read_bytes()).hexdigest(),
                    'sources': {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest()
                                for p in [HERE / n for n in ('search.py', 'route.py', 'techniques.py', 'geometry.py',
                                                             'puzzles.py', 'route_server.c', 'navigation.py')]}}
        if args.shortcut_passes:
            identity['sources'][str((HERE / 'shortcuts.py').relative_to(ROOT))] = sha256(
                (HERE / 'shortcuts.py').read_bytes()).hexdigest()
        (folder / 'settings.json').write_text(json.dumps({**settings, 'suite': str(args.suite),
            'suite_sha256': sha256(args.suite.read_bytes()).hexdigest(), **identity}, indent=1, default=str) + '\n')
        results = []
        with (folder / 'results.jsonl').open('w') as log:
            for origin_id in dict.fromkeys(p['origin'] for p in puzzles):
                origin = find_origin(origin_id)
                with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
                    for puzzle in [p for p in puzzles if p['origin'] == origin_id]:
                        row = run_puzzle(session, puzzle, args, folder)
                        results.append(row)
                        log.write(json.dumps(row) + '\n')
                        log.flush()
                        print(json.dumps({k: v for k, v in row.items()
                                          if k not in ('motion_entries', 'program_steps')}), flush=True)
        table(summary_rows(results), ['puzzle', 'ref', 'first', 'best', 'ratio', 'seconds', 'branches', 'cells'])
    else:
        runs = {}
        for name in args.names:
            for line in (RUNS / name / 'results.jsonl').read_text().splitlines():
                row = json.loads(line)
                runs.setdefault(row['puzzle'], {})[name] = row
        rows = []
        for puzzle, by_run in runs.items():
            any_row = next(iter(by_run.values()))
            row = {'puzzle': puzzle, 'ref': any_row['reference_ticks'] if any_row['reference_ticks'] is not None else '-'}
            for name in args.names:
                result = by_run.get(name)
                first = (result or {}).get('first')
                row[name] = f"{first['ticks']} @{first['seconds']}s" if first else ('-' if result else 'n/a')
            rows.append(row)
        table(rows, ['puzzle', 'ref', *args.names])
        print()
        for name in args.names:
            solved = sum(1 for by_run in runs.values() if (by_run.get(name) or {}).get('solved'))
            print(f'{name}: {solved}/{len(runs)} solved')


if __name__ == '__main__':
    main()
