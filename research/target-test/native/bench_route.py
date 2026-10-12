#!/usr/bin/env python3
"""Route-search throughput: fork-snapshot branches against cold replay.

For one origin, snapshot at a fork tick of its recorded route and branch the
recorded continuation at several lengths, with 1, 2, 4 and all-physical-core
workers (one quiet route server each) and with all logical threads. Reports per
batch median and p95, branches/s and ticks/s, cold-run startup and per-tick cost,
and server resident memory. Correctness is the gate's business (test_route_server);
this only times. Results depend on the host: record it with the numbers.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

import route as R


def physical_cores():
    try:
        out = subprocess.run(['lscpu', '-p=core,socket'], capture_output=True, text=True).stdout
        return len({line for line in out.splitlines() if not line.startswith('#')}) or os.cpu_count()
    except OSError:
        return os.cpu_count()


def rss_kb(pid):
    for line in Path(f'/proc/{pid}/status').read_text().splitlines():
        if line.startswith('VmRSS:'):
            return int(line.split()[1])
    return None


def timed(function, rounds):
    times = []
    for _ in range(rounds):
        started = perf_counter()
        function()
        times.append(perf_counter() - started)
    return times


def summary(times, branches, ticks):
    times = sorted(times)
    median = statistics.median(times)
    return {'batch_median_ms': round(median * 1000, 3),
            'batch_p95_ms': round(times[min(len(times) - 1, int(0.95 * len(times)))] * 1000, 3),
            'branches_per_second': round(branches / median), 'ticks_per_second': round(branches * ticks / median)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=R.ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--fighter', default='fox', help='origin id prefix (first matching qualified case)')
    parser.add_argument('--fork-tick', type=int, default=120)
    parser.add_argument('--lengths', default='1,8,60,600')
    parser.add_argument('--batch', type=int, default=64, help='branches per worker per batch')
    parser.add_argument('--batches', type=int, default=30)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    origin = next(R.Origin(path) for path in R.origin_cases() if path.is_file()
                  and json.loads(path.read_text())['id'].startswith(args.fighter + '-'))
    pads = origin.recorded.pads
    lengths = [int(x) for x in args.lengths.split(',')]
    cores, threads = physical_cores(), os.cpu_count()
    workers = sorted({1, 2, 4, cores, threads})
    executable = args.build_dir / 'scene-start-probe'
    report = {'schema': 'btt.route-bench.v1', 'origin': origin.id, 'fork_tick': args.fork_tick,
              'host': {'machine': platform.machine(), 'processor': platform.processor(),
                       'kernel': platform.release(), 'physical_cores': cores, 'logical_threads': threads},
              'build': json.loads((args.build_dir / 'build-report.json').read_text()).get('tree'),
              'batch': args.batch, 'batches': args.batches}
    with R.RouteSession(executable, args.asset_root, origin) as session:
        one = R.Route(origin.id, pads[:1])
        full = R.Route(origin.id, pads)
        startup = timed(lambda: session.run(one, full=False), 10)
        whole = timed(lambda: session.run(full, full=False), 10)
        report['cold'] = {'startup_ms': round(min(startup) * 1000, 3),
                          'route_ticks': len(pads), 'route_ms': round(min(whole) * 1000, 3),
                          'note': 'observed output, summary parse; a cold run restores by replaying its whole prefix'}
        servers = [R.RouteServer(session) for _ in range(max(workers))]
        try:
            for server in servers:
                server.step(pads[:args.fork_tick])
            report['server_rss_kb'] = rss_kb(servers[0]._child.pid)
            rows = []
            for length in lengths:
                length = min(length, len(pads) - args.fork_tick)
                family = [pads[args.fork_tick:args.fork_tick + length]] * args.batch
                for count in workers:
                    def batch():
                        with ThreadPoolExecutor(count) as pool:
                            list(pool.map(lambda server: server.branches(family), servers[:count]))
                    batch()  # warm-up
                    rows.append({'branch_ticks': length, 'workers': count,
                                 **summary(timed(batch, args.batches), count * args.batch, length)})
                    print(json.dumps(rows[-1]), flush=True)
            report['branches'] = rows
        finally:
            for server in servers:
                server.close()
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
