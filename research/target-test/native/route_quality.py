#!/usr/bin/env python3
"""Run a frozen whole-course quality panel and cold-check every saved winner.

Completion coverage and paired route times stay separate: conditioning only on
successful runs can reward an optimizer for losing its difficult pairings.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import route as R
from dtm_intake import ROOT


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def checkpoints(rows, budgets):
    # Search logs every improvement; use only observations within each cap.
    return [{"budget": budget, "best_frames": min(
        (r['best_frames'] for r in rows if r.get('program_ticks', budget + 1) <= budget
         and r.get('best_frames') is not None), default=None)} for budget in budgets]


def cold_replay(path, case_path, args, expected):
    evidence = dict(route_file_sha256=digest(path), agrees=False)
    try:
        origin = R.Origin(case_path)
        route = R.load_route(path, origin)
        evidence['route_sha256'] = route.sha256()
        with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
            result = session.run(route, full=False)
        evidence.update(R.summary(result))
        evidence['agrees'] = result.stop_reason == 'completed' and result.match_frames == expected
    except Exception as error:
        # A replay failure belongs in the attempted slot's evidence and denominator.
        evidence['error'] = dict(type=type(error).__name__, message=str(error))
    return evidence


def run_one(case, seed, args, suite):
    folder = args.output / f"{case['id']}-s{seed}"
    if folder.exists():
        raise ValueError(f'preserve existing run: {folder}')
    case_path = args.data_root / case['case']
    if digest(case_path) != case['case_sha256']:
        raise ValueError(f"origin changed: {case['id']}")
    settings = suite['discovery']
    command = [sys.executable, '-B', str(args.search), '--case', str(case_path),
               '--build-dir', str(args.build_dir), '--asset-root', str(args.asset_root),
               '--output', str(folder), '--seed', str(seed), '--no-trim']
    for key, flag in [('program_ticks', '--max-program-ticks'), ('minutes', '--minutes'),
                      ('workers', '--workers'), ('branches', '--branches'),
                      ('snapshot_cap', '--snapshot-cap')]:
        command += [flag, str(settings[key])]
    command += args.extra
    started = perf_counter()
    with (args.output / f"{case['id']}-s{seed}.log").open('w') as log:
        child = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
    row = dict(schema='btt.route-quality-metrics.v2',
               case=case['id'], seed=seed, command=command, returncode=child.returncode,
               suite_sha256=digest(args.suite), case_sha256=case['case_sha256'],
               executable_sha256=digest(args.build_dir / 'scene-start-probe'),
               search_sha256=digest(args.search), strata=case['strata'])
    report_path = folder / 'report.json'
    if child.returncode == 0 and report_path.is_file():
        report = json.loads(report_path.read_text())
        for key in ['best_frames', 'best_tick', 'best_centiseconds', 'program_ticks',
                    'branches', 'first', 'levels', 'native_stop_count', 'seconds', 'pipeline_seconds']:
            row[key] = report.get(key)
        log_rows = [json.loads(s) for s in (folder / 'log.jsonl').read_text().splitlines()]
        row['checkpoints'] = checkpoints(log_rows + [report], settings['checkpoints'])
        row['budget_overshoot'] = max(0, report['program_ticks'] - settings['program_ticks'])
        for name in ['first', 'best']:
            path = folder / f'{name}.json'
            if not path.is_file():
                continue
            expected = report['best_frames'] if name == 'best' else report['first']['frames']
            row[f'{name}_replay'] = cold_replay(path, case_path, args, expected)
    row['total_seconds'] = round(perf_counter() - started, 3)
    (args.output / f"{case['id']}-s{seed}.metrics.json").write_text(json.dumps(row, indent=2) + '\n')
    print(json.dumps({k: row.get(k) for k in ['case', 'seed', 'returncode', 'best_frames', 'program_ticks', 'total_seconds']}), flush=True)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', type=Path, default=Path(__file__).parent / 'puzzles/route-quality-v1.json')
    parser.add_argument('--data-root', type=Path, default=ROOT)
    parser.add_argument('--search', type=Path, default=Path(__file__).parent / 'search.py')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--select', default='', help='comma-separated case IDs, otherwise all')
    parser.add_argument('--seeds', default='', help='subset of frozen seeds')
    parser.add_argument('--parallel', type=int, default=2)
    parser.add_argument('extra', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.extra[:1] == ['--']:
        args.extra = args.extra[1:]
    for key in ['suite', 'data_root', 'search', 'build_dir', 'asset_root', 'output']:
        setattr(args, key, getattr(args, key).resolve())
    suite = json.loads(args.suite.read_text())
    cases = [c for c in suite['cases'] if not args.select or c['id'] in args.select.split(',')]
    seeds = [s for s in suite['seeds'] if not args.seeds or str(s) in args.seeds.split(',')]
    if not cases or not seeds:
        parser.error('empty selection')
    args.output.mkdir(parents=True, exist_ok=True)
    jobs = [(case, seed) for seed in seeds for case in cases]
    with ThreadPoolExecutor(args.parallel) as pool:
        rows = list(pool.map(lambda job: run_one(*job, args, suite), jobs))
    (args.output / 'metrics.json').write_text(json.dumps(rows, indent=2) + '\n')


if __name__ == '__main__':
    main()
