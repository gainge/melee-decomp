#!/usr/bin/env python3
"""A search change judged on stretches of captured routes in minutes, not on a course run of hours.

Each stretch is a pass along a route (frame_beam --route) from a tick of it until a stage of
its order: where the pass first has that stage, where it can first act there, how long it took
and the most memory its process tree held. A pass keeps the route's own states, so it is never
later than the route; what it finds sooner on the stretch is what the search could have. One
search is one sample (two of one stretch have differed by sixteen ticks), so each stretch is run
from several seeds, and two settings are compared over the same stretches and seeds.

    stretch_bench.py --case CASE --route ROUTE --from-tick 200 --until 6 --seeds 0,1,2 \\
        --build-dir BUILD --vocabulary VOCABULARY --arena 8 --output DIR -- [frame_beam settings]

Each run's row goes to DIR/bench.jsonl as it ends.
"""
import argparse
import json
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import route as R

HERE = Path(__file__).resolve().parent


def tree_rss(root):
    """Kilobytes resident in a process and its descendants (Pss where the kernel gives it: forked
    scorers share most of their pages with their director)."""
    children, total = {}, 0
    for entry in Path('/proc').iterdir():
        if entry.name.isdigit():
            try:
                parent = int((entry / 'stat').read_text().rsplit(')', 1)[1].split()[1])
            except (OSError, IndexError, ValueError):
                continue
            children.setdefault(parent, []).append(int(entry.name))
    stack = [root]
    while stack:
        pid = stack.pop()
        stack.extend(children.get(pid, ()))
        try:
            for line in Path(f'/proc/{pid}/smaps_rollup').read_text().splitlines():
                if line.startswith('Pss:'):
                    total += int(line.split()[1])
        except OSError:
            pass
    return total


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True)
    parser.add_argument('--route', type=Path, required=True)
    parser.add_argument('--from-tick', type=int, required=True)
    parser.add_argument('--until', type=int, required=True, help='the stage of the route\'s order the stretch ends at')
    parser.add_argument('--seeds', default='0,1,2')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--vocabulary', type=Path, required=True, help='read only (--frozen)')
    parser.add_argument('--arena', type=int, default=8)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--label', default='', help='a name for these settings in the rows')
    parser.add_argument('settings', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    # (Ended by a signal, the search it is running ends with it: a search left behind holds the host's memory.)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    args.output.mkdir(parents=True, exist_ok=True)
    settings = [value for value in args.settings if value != '--']
    for seed in [int(value) for value in args.seeds.split(',')]:
        name = args.output / f'{args.label or "run"}-{args.from_tick}-{args.until}-s{seed}'
        command = [sys.executable, '-B', str(HERE / 'frame_beam.py'), '--case', str(args.case), '--build-dir', str(args.build_dir),
                   '--route', str(args.route), '--from-tick', str(args.from_tick), '--until', str(args.until), '--seed', str(seed),
                   '--arena', str(args.arena), '--vocabulary', str(args.vocabulary), '--frozen', '--output', f'{name}.json', *settings]
        began, peak = time.time(), [0]
        process = subprocess.Popen(command, stdout=open(f'{name}.out', 'w'), stderr=subprocess.STDOUT)

        def watch():
            while process.poll() is None:
                peak[0] = max(peak[0], tree_rss(process.pid))
                time.sleep(2)
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            process.wait()
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait()
        watcher.join()
        rows = [json.loads(line) for line in Path(f'{name}.log.jsonl').read_text().splitlines()] if Path(f'{name}.log.jsonl').exists() else []
        stage = next((row['tick'] for row in rows if row['event'] == 'stage' and row['stage'] >= args.until), None)
        acts = next((row for row in rows if row['event'] == 'acts' and row['stage'] >= args.until), None)
        row = {'label': args.label, 'route': str(args.route), 'from': args.from_tick, 'until': args.until, 'seed': seed,
               'stage': stage, 'acts': acts and acts['tick'], 'route_acts': acts and acts.get('route'),
               'seconds': round(time.time() - began), 'peak_gb': round(peak[0] / (1 << 20), 2), 'exit': process.returncode,
               'settings': settings}
        with open(args.output / 'bench.jsonl', 'a') as out:
            out.write(json.dumps(row) + '\n')
        print(json.dumps(row), flush=True)


if __name__ == '__main__':
    main()
