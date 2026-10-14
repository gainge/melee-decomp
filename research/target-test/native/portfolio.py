#!/usr/bin/env python3
"""Route-order portfolio: successive halving over required openings.

Each arm is an archive search (search.py) that must break a given opening first,
so different target orders are explored instead of the one the seed route
settles into. Every round runs each surviving arm for its time, `--parallel` arms
at a time sharing `--cores` workers, resuming from the arm's own best route and its
frontier (its earliest state at each count of broken targets), so an arm that has
not completed keeps its progress. Arms rank
by completion frames; one without a completion ranks after every completion, by
the most targets broken and then how early. The better half survive and the time
doubles, until one arm is left.

Every arm also gets the portfolio's seed routes. A seed whose break order breaks
the arm's opening is not the arm's route, but splices may still finish from it
once the arm has broken a set of targets the seed also breaks (search.py).

`--openings` names the arms (`4;0;2,1`); by default each target first is an arm.
Found routes are native predictions until their capture matches
(route_capture.py submit).
"""
import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
import time

import route as R
from dtm_intake import ROOT, require

SEARCH = Path(__file__).resolve().parent / 'search.py'


def rank(report):
    """Sort key: completion frames, else the deepest level and how early."""
    if report is None:
        return (math.inf, 0, math.inf)
    if report.get('best_frames') is not None:
        return (report['best_frames'], 0, 0)
    levels = {int(k): v for k, v in report.get('levels', {}).items()}
    deepest = max(levels, default=0)
    return (math.inf, -deepest, levels.get(deepest, math.inf))


def run_round(arms, minutes, args, folder, seeds):
    """Run each arm once; returns {opening: report or None}. Fewer arms than
    `--parallel` share the cores among themselves."""
    pending, running, results = list(arms), [], {}
    running_at_once = min(args.parallel, len(arms))
    workers = max(1, args.cores // running_at_once)
    snapshots = max(100, args.snapshot_budget // running_at_once)
    while pending or running:
        while pending and len(running) < args.parallel:
            opening = pending.pop(0)
            name = 'open-' + '-'.join(map(str, opening))
            output = folder / name
            keep = args.output / 'arms' / name
            own = [keep / 'best.json'] + sorted(keep.glob('frontier-*.json'), reverse=True)
            command = [sys.executable, '-B', str(SEARCH), '--case', str(args.case),
                       '--build-dir', str(args.build_dir), '--output', str(output),
                       '--minutes', str(minutes), '--workers', str(workers),
                       '--seed', str(args.seed), '--temperature', str(args.temperature),
                       '--snapshot-cap', str(snapshots), '--order', ','.join(map(str, opening))]
            if args.shortcut_passes:
                command += ['--shortcut-passes', str(args.shortcut_passes),
                            '--shortcut-windows', str(args.shortcut_windows),
                            '--shortcut-candidates', str(args.shortcut_candidates),
                            '--shortcut-max-span', str(args.shortcut_max_span),
                            '--shortcut-max-length', str(args.shortcut_max_length),
                            '--shortcut-seed', str(args.shortcut_seed)]
            if args.movement_options:
                command += ['--movement-options', '--movement-limit', str(args.movement_limit)]
            if args.composable_movement:
                command += ['--composable-movement']
                if not args.movement_options:
                    command += ['--movement-limit', str(args.movement_limit)]
            if args.launch_pool or args.persistent_movement or args.launch_refinements or args.diverse_refinements:
                command += ['--launch-pool', '--launch-cap', str(args.launch_cap)]
            if args.diverse_refinements:
                command += ['--diverse-refinements']
            if args.launch_refinements:
                command += ['--launch-refinements', str(args.launch_refinements)]
            if args.persistent_movement:
                command += ['--persistent-movement']
            if args.ground_options:
                command += ['--ground-options']
            if (args.ground_options or args.persistent_movement or args.launch_refinements or args.diverse_refinements) and not (args.movement_options or args.composable_movement):
                command += ['--movement-limit', str(args.movement_limit)]
            if args.checkpoints:
                command += ['--checkpoints']
            if args.wall_aware_guide:
                command += ['--wall-aware-guide']
            if args.approach_pool:
                command += ['--approach-pool', '--approach-cap', str(args.approach_cap)]
            for seed in [p for p in own if p.is_file()] + seeds:
                command += ['--seed-route', str(seed)]
            log = (folder / f'{name}.log').open('w')
            running.append((opening, name, output, subprocess.Popen(command, cwd=ROOT, stdout=log,
                                                                    stderr=subprocess.STDOUT), log))
        time.sleep(2)
        for item in list(running):
            opening, name, output, child, log = item
            if child.poll() is None:
                continue
            running.remove(item)
            log.close()
            report = output / 'report.json'
            results[opening] = json.loads(report.read_text()) if child.returncode == 0 and report.is_file() else None
            # An arm resumes from its best route and its frontier.
            keep = args.output / 'arms' / name
            keep.mkdir(parents=True, exist_ok=True)
            best = output / ('best-refined.json' if (output / 'best-refined.json').is_file() else 'best.json')
            if best.is_file():
                (keep / 'best.json').write_text(best.read_text())
            for route in list(output.glob('frontier-*.json')):
                if route.is_file():
                    (keep / route.name).write_text(route.read_text())
    return results


def main():
    import shortcuts as S
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    S.add_arguments(parser)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--seed-route', type=Path, action='append', default=[])
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--openings', default='', help="arms as ';'-separated openings, e.g. '4;0;2,1'")
    parser.add_argument('--minutes', type=float, default=4, help='first round time per arm; doubles each round')
    parser.add_argument('--parallel', type=int, default=3, help='arms running at once')
    parser.add_argument('--cores', type=int, default=15,
                        help='workers in all, split evenly over the arms running at once')
    parser.add_argument('--snapshot-budget', type=int, default=8000,
                        help='kept snapshots in all, split evenly over the arms running at once')
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--temperature', type=float, default=60.0)
    parser.add_argument('--movement-options', action='store_true')
    parser.add_argument('--composable-movement', action='store_true')
    parser.add_argument('--launch-pool', action='store_true')
    parser.add_argument('--launch-cap', type=int, default=256)
    parser.add_argument('--diverse-refinements', action='store_true')
    parser.add_argument('--launch-refinements', type=int, default=0,
                        help='extra expansions per promising exact launch (0 disables; implies persistent movement)')
    parser.add_argument('--persistent-movement', action='store_true')
    parser.add_argument('--ground-options', action='store_true')
    parser.add_argument('--movement-limit', type=int, default=120)
    parser.add_argument('--checkpoints', action='store_true')
    parser.add_argument('--approach-pool', action='store_true')
    parser.add_argument('--wall-aware-guide', action='store_true')
    parser.add_argument('--approach-cap', type=int, default=256)
    args = parser.parse_args()
    require(not args.output.exists(), 'preserve existing portfolio output')
    args.output.mkdir(parents=True)
    args.case, args.build_dir = args.case.resolve(), args.build_dir.resolve()
    seeds = [p.resolve() for p in args.seed_route]
    arms = ([tuple(int(t) for t in part.split(',')) for part in args.openings.split(';')] if args.openings
            else [(target,) for target in range(10)])
    history, minutes, number = [], args.minutes, 0
    while True:
        number += 1
        folder = args.output / f'round-{number:02d}'
        folder.mkdir()
        results = run_round(arms, minutes, args, folder, seeds)
        ordered = sorted(arms, key=lambda opening: (rank(results[opening]), opening))
        row = {'round': number, 'minutes': minutes,
               'arms': [{'opening': list(o), 'rank': [None if math.isinf(v) else v for v in rank(results[o])]}
                        for o in ordered]}
        history.append(row)
        print(json.dumps(row), flush=True)
        (args.output / 'portfolio.json').write_text(json.dumps({'rounds': history}, indent=2) + '\n')
        if len(arms) == 1:
            break
        arms = ordered[:max(1, len(ordered) // 2)]
        minutes *= 2
    winner = arms[0]
    best = args.output / 'arms' / ('open-' + '-'.join(map(str, winner))) / 'best.json'
    print(json.dumps({'winner': list(winner), 'rank': history[-1]['arms'][0]['rank'],
                      'route': str(best) if best.is_file() else None}))


if __name__ == '__main__':
    main()
