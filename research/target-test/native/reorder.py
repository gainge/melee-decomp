#!/usr/bin/env python3
"""Target-order swaps over a completed route, as segment puzzles.

A completed route breaks its targets in some order. This driver cuts the route
at each break, and from that state runs a search that must break a later
target of the route next (the next target's successors within `--lookahead`),
seeded with the original route so that once the new target is broken the
original remainder can splice back in (search.py splices). A candidate whose
completion beats the route replaces it; passes repeat until none does. The
search sees nothing but its ordinary inputs: a prefix, a required opening and
a seed route, so no order is authored and every candidate is an ordinary
search output, cold-run by the search itself. Routes stay predictions until
captured.

Each candidate is one search.py run with the caller's budget (`--minutes`
and `--max-program-ticks`), in `<output>/pass-<n>/<break>-<target>/`; the
report lists every candidate with its outcome and the route after each pass.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import route as R
from dtm_intake import ROOT, require
from search import add_ablation_arguments

SEARCH = Path(__file__).resolve().parent / 'search.py'


def breaks(session, route):
    """(tick, slot) of each break along the route to within a 32-tick chunk,
    and the final state, by stepping the route on a server and watching the
    broken mask."""
    out, mask = [], 0
    with R.RouteServer(session) as server:
        pads = tuple(route.pads)
        state = None
        for start in range(0, len(pads), 32):
            state = server.step(pads[start:start + 32])
            if state['broken_targets'] != mask:
                new = state['broken_targets'] & ~mask
                out.extend((state['tick'], slot) for slot in range(10) if new >> slot & 1)
                mask = state['broken_targets']
            if state['terminal']:
                break
    return out, state


def exact_breaks(session, route):
    """As `breaks`, one tick at a time around each break so ticks are exact."""
    coarse, final = breaks(session, route)
    exact, mask = [], 0
    with R.RouteServer(session) as server:
        pads = tuple(route.pads)
        tick = 0
        for approx, _ in coarse:
            start = max(tick, approx - 32)
            if start > tick:
                server.step(pads[tick:start])
                tick = start
            while tick < approx:
                state = server.step((pads[tick],))
                tick += 1
                if state['broken_targets'] != mask:
                    new = state['broken_targets'] & ~mask
                    for slot in range(10):
                        if new >> slot & 1:
                            exact.append((tick, slot))
                    mask = state['broken_targets']
    return exact, final


def run_candidate(args, route_path, prefix_ticks, slot, folder):
    folder.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, '-B', str(SEARCH), '--case', str(args.case), '--build-dir', str(args.build_dir),
               '--asset-root', str(args.asset_root), '--output', str(folder / 'search'),
               '--workers', str(args.workers), '--seed', str(args.seed), '--minutes', str(args.minutes),
               '--max-program-ticks', str(args.max_program_ticks), '--branches', str(args.branches),
               '--prefix-route', str(route_path), '--prefix-ticks', str(prefix_ticks), '--order', str(slot),
               '--seed-route', str(route_path), '--no-trim']
    for flag, enabled in (('--no-learn-guide', args.learn_guide), ('--no-movement-options', args.movement_options),
                          ('--no-launch-pool', args.launch_pool), ('--no-approach-pool', args.approach_pool)):
        if not enabled:
            command.append(flag)
    for flag, enabled in (('--projectiles', args.projectiles), ('--families', args.families),
                          ('--reach-pricing', args.reach_pricing)):
        if enabled:
            command.append(flag)
    with (folder / 'search.log').open('w') as log:
        code = subprocess.call(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    report_path = folder / 'search' / 'report.json'
    best_path = folder / 'search' / 'best.json'
    report = json.loads(report_path.read_text()) if report_path.is_file() else None
    return code, report, best_path if best_path.is_file() else None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True, help='origin case')
    parser.add_argument('--route', type=Path, required=True, help='a completed route (search.py best.json)')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=os.cpu_count() or 1)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--minutes', type=float, default=3, help='wall-time cap per candidate')
    parser.add_argument('--max-program-ticks', type=int, default=3_000_000, help='branch-tick cap per candidate')
    parser.add_argument('--branches', type=int, default=64)
    parser.add_argument('--lookahead', type=int, default=2, help='how many later targets may be pulled forward at each break')
    parser.add_argument('--passes', type=int, default=3)
    add_ablation_arguments(parser)
    args = parser.parse_args()
    require(not args.output.exists(), 'preserve existing reorder output')
    args.output.mkdir(parents=True)
    origin = R.open_start(args.case)
    route = R.load_route(args.route, origin)
    report = {'schema': 'btt.reorder.v1', 'origin': origin.id, 'route': str(args.route), 'passes': []}
    current_path = args.output / 'route-00.json'
    current_path.write_text(json.dumps(route.to_json()) + '\n')
    started = time.perf_counter()
    with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
        for number in range(1, args.passes + 1):
            order, final = exact_breaks(session, route)
            require(final['terminal'] and final['outcome'] == 6, 'the route must complete')
            frames = final['match_frames']
            slots = [slot for _, slot in order]
            candidates, best = [], None
            for i, (tick, _) in enumerate(order):
                for j in range(i + 2, min(len(slots), i + 2 + args.lookahead)):
                    target = slots[j]
                    folder = args.output / f'pass-{number:02d}' / f'{i:02d}-t{target}'
                    code, result, best_path = run_candidate(args, current_path, tick, target, folder)
                    entry = {'break': i, 'prefix_ticks': tick, 'target': target, 'exit': code,
                             'frames': result.get('best_frames') if result else None,
                             'seconds': result.get('seconds') if result else None,
                             'branches': result.get('branches') if result else None}
                    candidates.append(entry)
                    print(json.dumps(entry), flush=True)
                    if entry['frames'] is not None and entry['frames'] < frames and \
                            (best is None or entry['frames'] < best[0]):
                        best = (entry['frames'], best_path, entry)
            row = {'pass': number, 'frames_before': frames, 'order': slots, 'candidates': candidates,
                   'improved': best is not None, 'frames_after': best[0] if best else frames,
                   'seconds': round(time.perf_counter() - started, 1)}
            report['passes'].append(row)
            (args.output / 'report.json').write_text(json.dumps(report, indent=1) + '\n')
            if best is None:
                break
            route = R.Route.from_json(json.loads(best[1].read_text()))
            current_path = args.output / f'route-{number:02d}.json'
            current_path.write_text(json.dumps(route.to_json()) + '\n')
            print(json.dumps({'pass': number, 'frames': best[0], 'from': best[2]}), flush=True)
    report['final'] = {'route': str(current_path), 'frames': report['passes'][-1]['frames_after']}
    (args.output / 'report.json').write_text(json.dumps(report, indent=1) + '\n')
    print(json.dumps(report['final']))


if __name__ == '__main__':
    main()
