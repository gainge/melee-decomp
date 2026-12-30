#!/usr/bin/env python3
"""Observed-work control using the existing deterministic trim neighborhood.

This follow-up contextualizes the shortcut experiments against ordinary input
deletion and shifting. It does not change trim.py or the frozen discovery panel.
"""
import argparse
import json
from pathlib import Path
from time import perf_counter

import route as R
import trim as T


class Meter:
    def __init__(self, limit, reserve):
        self.limit, self.reserve = limit, reserve
        self.rows = {}

    @property
    def charged(self):
        return sum(r['charged_ticks'] for r in self.rows.values())

    def fits(self, upper_bound, reserve=True):
        return self.charged + upper_bound + (self.reserve if reserve else 0) <= self.limit

    def add(self, phase, requested, observed):
        row = self.rows.setdefault(phase, dict(requested_ticks=0, observed_ticks=0,
                                               charged_ticks=0, unknown_calls=0))
        row['requested_ticks'] += requested
        row['observed_ticks'] += observed or 0
        row['charged_ticks'] += requested if observed is None else observed
        row['unknown_calls'] += observed is None


def optimize(session, route, limit=2_000_000, workers=4, seconds=300):
    started = perf_counter()
    meter = Meter(limit, len(route.pads))
    if not meter.fits(len(route.pads)):
        raise ValueError('budget cannot cover initial and final replay')
    initial = session.run(route, full=False)
    meter.add('initial_cold', len(route.pads), initial.ticks)
    if initial.stop_reason != 'completed':
        raise ValueError('trim control needs a completed route')
    pads, frames = route.pads[:initial.ticks], initial.match_frames
    edits, native_stops, batches, passes = [], [], 0, 0
    scans, stop_reason = [], None
    exhausted = False
    with T.Trimmer(session, workers) as trimmer:
        while not exhausted:
            passes += 1
            trimmer.rewind(())
            tick, changed = 0, False
            scan = dict(pass_number=passes, initial_scene_ticks=len(pads), edits_before=len(edits))
            while tick < len(pads) - 1:
                family = T.candidates(pads, tick, session.origin.neutral(), 8)
                request = sum(len(rest) for _, rest in family)
                if not meter.fits(request + workers):
                    stop_reason = 'budget'
                    exhausted = True
                    break
                if perf_counter() - started >= seconds:
                    stop_reason = 'time'
                    exhausted = True
                    break
                shares = [list(range(w, len(family), workers)) for w in range(workers)]
                jobs = [(server, indices) for server, indices in zip(trimmer.servers, shares) if indices]
                replies = trimmer.pool.map(lambda job: job[0].branches([family[i][1] for i in job[1]]), jobs)
                results = [None] * len(family)
                for (_, indices), states in zip(jobs, replies):
                    for index, state in zip(indices, states):
                        requested = len(family[index][1])
                        if isinstance(state, R.RouteExecutionError):
                            meter.add('branches', requested, None)
                            native_stops.append(dict(tick=tick, edit=family[index][0],
                                                     stderr=state.stderr.decode(errors='replace'),
                                                     route=R.Route(route.origin_id, pads[:tick] + family[index][1]).to_json()))
                        else:
                            meter.add('branches', requested, state['tick'] - tick)
                            results[index] = state
                batches += 1
                scored = [(T.completion(state), index) for index, state in enumerate(results)
                          if state is not None and T.completion(state) is not None]
                best = min(scored, default=None)
                if best and best[0] < frames:
                    index = best[1]
                    state, (name, rest) = results[index], family[index]
                    pads = pads[:tick] + rest[:state['tick'] - tick]
                    frames, changed = state['match_frames'], True
                    edits.append(dict(tick=tick, edit=name, frames=frames))
                    continue
                replies = trimmer.pool.map(lambda server: server.step(pads[tick:tick + 1]), trimmer.servers)
                for state in replies:
                    meter.add('advance', 1, state['tick'] - tick)
                tick += 1
            scan.update(last_tick=tick, final_scene_ticks=len(pads), edits_after=len(edits),
                        completed=not exhausted)
            scans.append(scan)
            if not changed:
                if not exhausted:
                    stop_reason = 'no_improving_edit'
                break
    final = R.Route(route.origin_id, pads)
    if not meter.fits(len(pads), reserve=False):
        raise AssertionError('final replay reserve lost')
    cold = session.run(final, full=True)
    meter.add('final_cold', len(pads), cold.ticks)
    if cold.stop_reason != 'completed' or cold.match_frames != frames:
        raise AssertionError('trim control cold replay disagrees')
    report = dict(schema='btt.quality-trim-control.v2', initial_frames=initial.match_frames,
                  final_frames=frames, saved_frames=initial.match_frames - frames,
                  budget=limit, charged_ticks=meter.charged, work=meter.rows, edits=edits,
                  batches=batches, passes=passes, native_stops=native_stops,
                  completed_passes=sum(scan['completed'] for scan in scans),
                  scans=scans, stop_reason=stop_reason,
                  cold_verified=True, input_sha256=route.sha256(), route_sha256=final.sha256(),
                  executable_sha256=session.executable_sha256, seconds=perf_counter() - started,
                  interpretation='Deterministic observed-work follow-up, not a frozen primary arm. Native prediction until Dolphin parity.')
    return final, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', type=R.start_argument, required=True)
    parser.add_argument('--route', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ticks', type=int, default=2_000_000)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('preserve existing output')
    args.output.mkdir(parents=True)
    started = perf_counter()
    origin = R.open_start(args.case)
    with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
        final, report = optimize(session, R.load_route(args.route, origin), args.ticks)
    report['total_seconds'] = perf_counter() - started
    (args.output / 'best.json').write_text(json.dumps(final.to_json()) + '\n')
    (args.output / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
