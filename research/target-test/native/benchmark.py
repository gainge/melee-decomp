#!/usr/bin/env python3
"""Benchmark suites: arms of search.py run per item and seed into the ledger.

A suite (`btt.bench-suite.v1`) names items (an origin case, optionally a
virtual stage or a goal slot, optionally flags every arm shares on that item),
seeds and a budget. `run` executes every (seed, item, arm) as its own
search.py process, interleaving arms per seed and item
so that paired runs sit close together in time, and appends one ledger row
per finished run (ledger.py). Runs resume: a run whose report is already in
the ledger is skipped, a finished run not yet in it is imported, and an
interrupted run's directory is moved aside before rerunning, since search.py
never overwrites output.

A suite's objective is `first` (the default: discovery ends at the first
completion and the cost is branch ticks to it) or `time` (discovery runs to
the budget keeping the fastest completion, then `shortcut_passes` of
refinement; the ledger row's `centiseconds` is the measure, compared with
`ledger.py compare --measure centiseconds`). The two never pair.
Suites:
- V (`stage_suite.py emit`): held-out generated stages the oracle completed,
  the discriminator for learned mechanisms; virtual stages are training and
  evaluation data only, never evidence.
- W (`puzzles/bench-W-v1.json`): whole-course real pairings, at phase gates.
- WT (`puzzles/bench-WT-v1.json`): the same pairings searched for time, the
  measure against the route references (references.py).
- P: the frozen puzzle suite through puzzles.py, imported with
  `ledger.py import-puzzles`.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

import ledger as L
from dtm_intake import ROOT, locate, require
from puzzles import find_origin

SCHEMA = 'btt.bench-suite.v1'
RUNS = ROOT / 'research/target-test/local/search/bench'
SEARCH = Path(__file__).resolve().parent / 'search.py'


OBJECTIVES = ('first', 'time')


def load_suite(path):
    suite = json.loads(Path(path).read_text())
    require(suite.get('schema') == SCHEMA, f'{path} is not a benchmark suite')
    require(suite.get('objective', 'first') in OBJECTIVES, f"{path}: unknown objective {suite.get('objective')!r}")
    names = [item['name'] for item in suite['items']]
    require(len(set(names)) == len(names), 'suite item names must be unique')
    return suite


def parse_arm(spec):
    """`name` or `name=flags`: the arm's name and its search.py flags."""
    name, _, flags = spec.partition('=')
    require(name and '/' not in name, f'bad arm {spec!r}')
    return name, shlex.split(flags)


def checkpoint_of(flags):
    """SHA-256 of the learned checkpoints an arm loads, so the ledger pins them:
    one checkpoint's hash, or the hash of their hashes in flag order."""
    found = [L.file_sha256(flags[flags.index(option) + 1])
             for option in ('--policy', '--critic', '--meso-policy') if option in flags]
    if len(found) <= 1:
        return found[0] if found else None
    return hashlib.sha256(''.join(found).encode()).hexdigest()


def command(suite, item, arm_flags, seed, build_dir, output, workers):
    case = find_origin(item['origin']).case_path
    out = [sys.executable, '-B', str(SEARCH), '--case', str(case), '--build-dir', str(build_dir),
           '--output', str(output), '--seed', str(seed), '--workers', str(workers),
           '--minutes', str(suite['minutes']), '--max-program-ticks', str(suite['max_program_ticks'])]
    if suite.get('objective', 'first') == 'first':
        out.append('--first-solution')
    else:
        out += ['--shortcut-passes', str(suite.get('shortcut_passes', 0))]
    if item.get('stage'):
        # Suites written on another host record its absolute paths.
        out += ['--virtual-stage', str(locate(item['stage']))]
    if item.get('goal') is not None:
        out += ['--goal', str(item['goal'])]
    return out + list(item.get('flags', ())) + list(arm_flags)


def run(suite_path, build_dir, arms, runs=RUNS, items='*', seeds=None, workers=None, dry=False, ledger=L.LEDGER):
    suite = load_suite(suite_path)
    seeds = seeds or suite['seeds']
    workers = workers or suite.get('workers') or os.cpu_count()
    chosen = [item for item in suite['items'] if fnmatch.fnmatch(item['name'], items)]
    require(chosen, f'no suite item matches {items!r}')
    held = L.recorded_runs(ledger)
    split = L.split_sha256()
    folder = Path(runs) / suite['name']
    for seed in seeds:
        for item in chosen:
            for arm, flags in arms:
                output = folder / arm / f"{item['name']}-s{seed}"
                if str(output) in held:
                    continue
                report = output / 'report.json'
                if not report.exists():
                    argv = command(suite, item, flags, seed, build_dir, output, workers)
                    print(json.dumps({'run': str(output), 'command': shlex.join(argv)}), flush=True)
                    if dry:
                        continue
                    if output.exists():
                        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
                        output.rename(output.with_name(f'{output.name}.interrupted-{stamp}'))
                    output.parent.mkdir(parents=True, exist_ok=True)
                    with (output.parent / f'{output.name}.log').open('w') as log:
                        code = subprocess.run(argv, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT).returncode
                    if code != 0 or not report.exists():
                        print(json.dumps({'run': str(output), 'failed': code}), flush=True)
                        continue
                row = L.row_from_report(json.loads(report.read_text()), suite=suite['name'], arm=arm,
                                        item=item['name'], flags=list(item.get('flags', ())) + list(flags),
                                        run=output, split=split, checkpoint=checkpoint_of(flags),
                                        objective=suite.get('objective', 'first'))
                L.append(row, ledger)
                print(json.dumps({k: row[k] for k in ('suite', 'arm', 'item', 'seed', 'completed', 'cost',
                                                      'centiseconds', 'targets', 'seconds', 'native_stops')}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    r = sub.add_parser('run', help='run arms over a suite into the ledger')
    r.add_argument('--suite', type=Path, required=True)
    r.add_argument('--build-dir', type=Path, required=True, help='directory holding scene-start-probe')
    r.add_argument('--arm', action='append', required=True, help='name or name=flags (search.py flags for this arm)')
    r.add_argument('--runs', type=Path, default=RUNS)
    r.add_argument('--items', default='*', help='item name glob')
    r.add_argument('--seeds', help='comma-separated seeds instead of the suite\'s')
    r.add_argument('--workers', type=int)
    r.add_argument('--ledger', type=Path, default=L.LEDGER)
    r.add_argument('--dry-run', action='store_true', help='print the commands only')
    args = parser.parse_args()
    seeds = [int(s) for s in args.seeds.split(',')] if args.seeds else None
    arms = [parse_arm(spec) for spec in args.arm]
    require(len({name for name, _ in arms}) == len(arms), 'arm names must be unique')
    run(args.suite, args.build_dir.resolve(), arms, args.runs, args.items, seeds, args.workers, args.dry_run,
        args.ledger)


if __name__ == '__main__':
    main()
