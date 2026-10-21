#!/usr/bin/env python3
"""Virtual-stage datasets: the search run on generated stages, logged.

A geometry-general movement model needs the search's own behaviour on
geometry it has never seen, with every proposal it tried and where each one
arrived. This driver generates stages (virtual_stage.py, seeded, a share of
them with the easy parameters), runs the archive search on each as the host
pairing's fighter, with the branch log on and bounded by a branch-tick cap
and a wall backstop, and keeps what a training pipeline reads: the stage
spec, the search report, the archive dump, the grounded start states, the
archive tree (Search.dump_tree) and the branch log, under
`<output>/<origin>/<stage seed>/`, with a manifest at the top. A run ends
at its first completion unless `--improve`. Each run's deepest archived
route is replayed cold on a fresh server and must reach the same state, so
the dataset's routes are known to reproduce. Everything here
is training data: nothing on a virtual stage is captured or registered.

Runs are skipped where a report already exists, so an interrupted dataset
resumes, and the manifest is rebuilt from every report on disk.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import random
from time import perf_counter

import route as R
import virtual_stage as V
from dtm_intake import ROOT
from puzzles import find_origin
from search import Search

SCHEMA = 'btt.virtual-dataset.v1'
# The fields a cold replay must reproduce. The state hash is not among them:
# it covers heap addresses (route_server.c), which differ between processes.
REPLAY_FIELDS = ('tick', 'broken_targets', 'position', 'velocity', 'motion_id', 'jumps_used',
                 'ground_or_air', 'facing', 'terminal')


def params_for(index, easy_every, static=False):
    """Every `easy_every`th stage uses the easy parameters, so the dataset has
    trivially solvable stages beside the full distribution; `static` leaves
    out moving geometry, moving targets, hazards and flippers."""
    return ('easy', V.EASY) if easy_every and index % easy_every == 0 else \
        ('static', V.STATIC) if static else ('default', V.Params())


def deepest(search):
    """The archive cell with the most targets broken, earliest first."""
    return max((c for c in search.archive.cells.values() if c.pads),
               key=lambda c: (bin(c.state['broken_targets']).count('1'), -c.tick), default=None)


def run_stage(executable, asset_root, origin, geometry, folder, args, seed):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'stage.json').write_text(json.dumps(geometry.to_json(), indent=1) + '\n')
    started = perf_counter()
    log = folder / 'branches.jsonl.gz'
    if log.exists():
        log.unlink()
    with V.open_session(executable, asset_root, origin, geometry) as session, \
            Search(session, args.workers, seed, branches=args.branches, snapshot_cap=args.snapshot_cap,
                   branch_log=str(log)) as search:
        while perf_counter() - started < 60 * args.minutes:
            if search.stats['program_ticks'] >= args.max_program_ticks:
                break
            search.round()
            if search.best is not None and not args.improve:
                break
        report = dict(search.report(), seconds=round(perf_counter() - started, 1), seed=seed)
        search.dump(folder / 'archive.json')
        search.dump_starts(folder / 'starts.json.gz')
        search.dump_tree(folder / 'tree.json.gz')
        cell = deepest(search)
        report['deepest'] = None
        if cell is not None:
            route = search.route(cell.pads)
            (folder / 'deepest.json').write_text(json.dumps(route.to_json()) + '\n')
            report['deepest'] = {'tick': cell.tick, 'mask': cell.state['broken_targets'],
                                 'targets': bin(cell.state['broken_targets']).count('1'),
                                 'state': {k: cell.state[k] for k in REPLAY_FIELDS}}
        if search.best is not None:
            (folder / 'best.json').write_text(json.dumps(search.route(search.best[2]).to_json()) + '\n')
        # Cold replay on a fresh server: the archived route reaches the same state.
        if cell is not None:
            with R.RouteServer(session) as server:
                state = server.step(cell.pads)
            report['deepest']['replay'] = {k: state[k] for k in REPLAY_FIELDS}
            report['deepest']['replay_matches'] = all(state[k] == cell.state[k] for k in REPLAY_FIELDS)
    report['stage'] = geometry.describe()
    report['branch_log_bytes'] = log.stat().st_size if log.exists() else 0
    (folder / 'report.json').write_text(json.dumps(report, indent=1) + '\n')
    return report


def manifest(output, origins, params, executable):
    runs = []
    for report_path in sorted(output.glob('*/*/report.json')):
        report = json.loads(report_path.read_text())
        stage = json.loads((report_path.parent / 'stage.json').read_text())
        runs.append({'origin': report_path.parent.parent.name, 'stage_seed': int(report_path.parent.name),
                     'params': report.get('params'), 'path': str(report_path.parent.relative_to(output)),
                     'completed': report['best_tick'] is not None, 'best_tick': report['best_tick'],
                     'targets': (report['deepest'] or {}).get('targets', 0),
                     'replay_matches': (report['deepest'] or {}).get('replay_matches'),
                     'levels': report['levels'], 'rows': report['branch_rows'], 'branches': report['branches'],
                     'ticks': report['program_ticks'], 'rounds': report['rounds'], 'seconds': report['seconds'],
                     'failures': report['failures'], 'native_stops': report['native_stops'],
                     'lines': len(stage['lines']), 'vertices': len(stage['vertices']),
                     'branch_log_bytes': report['branch_log_bytes']})
    generator_failures = []
    failures = output / 'generator-failures.jsonl'
    if failures.exists():
        # A resumed dataset records a failing seed again; one entry per seed.
        generator_failures = list({(r['origin'], r['stage_seed']): r for r in
                                   (json.loads(l) for l in failures.read_text().splitlines() if l.strip())}.values())
    value = {'schema': SCHEMA, 'origins': origins, 'stage_seeds': sorted({r['stage_seed'] for r in runs}),
             'params': params, 'executable': str(executable),
             'executable_sha256': hashlib.sha256(Path(executable).read_bytes()).hexdigest(),
             'runs': runs, 'generator_failures': generator_failures,
             'totals': {'runs': len(runs), 'completed': sum(r['completed'] for r in runs),
                        'rows': sum(r['rows'] for r in runs), 'ticks': sum(r['ticks'] for r in runs),
                        'branch_log_bytes': sum(r['branch_log_bytes'] for r in runs)}}
    (output / 'manifest.json').write_text(json.dumps(value, indent=1) + '\n')
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--origin', action='append', required=True, help='origin case id (its pairing hosts the stages)')
    parser.add_argument('--stages', type=int, default=20, help='stages per origin')
    parser.add_argument('--seed-base', type=int, default=1000, help='stage seeds are seed-base + index')
    parser.add_argument('--easy-every', type=int, default=4, help='every nth stage uses the easy parameters (0: none)')
    parser.add_argument('--static', action='store_true', help='static geometry only: no moving platforms, moving targets, hazards or flippers')
    parser.add_argument('--max-program-ticks', type=int, default=2_000_000)
    parser.add_argument('--minutes', type=float, default=3.0)
    parser.add_argument('--workers', type=int, default=os.cpu_count() or 1)
    parser.add_argument('--branches', type=int, default=64)
    parser.add_argument('--snapshot-cap', type=int, default=6000)
    parser.add_argument('--improve', action='store_true', help='keep searching after the first completion')
    args = parser.parse_args()
    executable, asset_root = args.executable.resolve(), args.asset_root.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    params = {'default': (V.STATIC if args.static else V.Params()).__dict__, 'easy': V.EASY.__dict__,
              'static': args.static, 'easy_every': args.easy_every,
              'max_program_ticks': args.max_program_ticks, 'minutes': args.minutes, 'workers': args.workers,
              'branches': args.branches, 'improve': args.improve}
    for origin_id in args.origin:
        origin = find_origin(origin_id)
        for index in range(args.stages):
            seed = args.seed_base + index
            folder = args.output / origin_id / str(seed)
            if (folder / 'report.json').exists():
                print(json.dumps({'skip': str(folder)}), flush=True)
                continue
            kind, stage_params = params_for(index, args.easy_every, args.static)
            try:
                geometry = V.generate(random.Random(seed), stage_params, name=f'{kind}-{seed}')
            except ValueError as error:
                with (args.output / 'generator-failures.jsonl').open('a') as out:
                    out.write(json.dumps({'origin': origin_id, 'stage_seed': seed, 'params': kind, 'error': str(error)}) + '\n')
                print(json.dumps({'generator_failure': seed, 'error': str(error)}), flush=True)
                continue
            report = run_stage(executable, asset_root, origin, geometry, folder, args, seed)
            report['params'] = kind
            (folder / 'report.json').write_text(json.dumps(report, indent=1) + '\n')
            print(json.dumps({'origin': origin_id, 'stage_seed': seed, 'params': kind,
                              'levels': report['levels'], 'best_tick': report['best_tick'],
                              'rows': report['branch_rows'], 'ticks': report['program_ticks'],
                              'seconds': report['seconds'], 'failures': report['failures'],
                              'replay': (report['deepest'] or {}).get('replay_matches')}), flush=True)
    value = manifest(args.output, args.origin, params, executable)
    print(json.dumps(value['totals']))


if __name__ == '__main__':
    main()
