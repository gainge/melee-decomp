#!/usr/bin/env python3
"""Route trimming: a local search that makes a completing route complete sooner.

The walk visits a route's ticks in order and tries edits that keep everything
before the tick:
  drop k    remove the next k inputs, so everything after happens k ticks earlier
  advance   this tick takes the next tick's input (an input change one tick earlier)
  hold      this tick keeps the previous tick's input (an input change one tick later)
  technique with --techniques, a technique that can start from the tick's state
            (techniques.py: hops, wavedashes, air dodges and wavelands, fast fall,
            double jump) replaces the next inputs, and the rest of the route
            follows it shifted by -2..+2 ticks
Each candidate runs as a fork-snapshot branch from the tick, padded with neutral
input to the route's length. The one completing in the fewest original timer
frames (earliest candidate on ties) replaces the route if it beats it, truncated
at its completion, and the same tick is tried again; otherwise the walk moves on.
Passes repeat until one accepts nothing.

A candidate that completes in the route's own time also replaces it when its
targets fall sooner on the whole (the sum of their ticks). Time is often held
by a chain: an aerial cannot start until the one before it ends, so starting
the first a tick earlier gains nothing by itself and is what lets the second
gain. Judged on the finish alone, no single edit of such a chain is ever kept.

Every worker holds its own route server in lockstep at the walk's tick, and every
candidate at a tick is evaluated before choosing, so the result does not depend on
the worker count. A native stop scores nothing and is counted, since it marks a
path search wants that the port does not support yet. The trimmed route is a
native prediction until its capture matches (route_capture.py submit).
"""
import argparse
import tidy
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from time import perf_counter

import route as R
from dtm_intake import ROOT, require
from techniques import Techniques

COMPLETED = 6


def completion(state):
    """Original timer frames at completion, or None."""
    return state['match_frames'] if state['terminal'] and state['outcome'] == COMPLETED else None


def centiseconds(state):
    return state['timer_seconds'] * 100 + 99 * state['timer_subframes'] // 59


SHIFTS = (-2, -1, 0, 1, 2)


def falls(server, rest):
    """The ticks from the server's own, in turn, at which a branch's targets fall."""
    out = []
    with server.keep() as fork:
        mask = fork.state['broken_targets']
        for tick, pad in enumerate(rest, 1):
            state = fork.step((pad,))
            out += [tick] * bin(state['broken_targets'] & ~mask).count('1')
            mask = state['broken_targets']
            if state['terminal']:
                break
    return out


def candidates(pads, tick, neutral, max_drop, state=None, techniques=None):
    """(name, pads from tick) for each edit at tick, each at least as long as the route."""
    length, rest = len(pads), pads[tick:]
    out = [(f'drop{k}', rest[k:] + (neutral,) * k) for k in range(1, max_drop + 1) if tick + k < length]
    if tick + 1 < length and pads[tick + 1] != pads[tick]:
        out.append(('advance', (pads[tick + 1],) + rest[1:]))
    if tick and pads[tick - 1] != pads[tick]:
        out.append(('hold', (pads[tick - 1],) + rest[1:]))
    if techniques is not None:
        for name, inserted in techniques.for_state(state):
            for shift in SHIFTS:
                after = pads[tick + len(inserted) + shift:] if len(inserted) + shift >= 0 else ()
                edit = inserted + after
                out.append((f'{name}{shift:+d}', edit + (neutral,) * max(0, length - tick - len(edit))))
    return out


class Trimmer:
    def __init__(self, session, workers, techniques=None):
        require(workers >= 1, 'trimming needs at least one worker')
        self.session, self.techniques = session, techniques
        self.servers = [R.RouteServer(session) for _ in range(workers)]
        self.pool = ThreadPoolExecutor(workers)
        self.branches = self.native_stops = 0

    def close(self):
        self.pool.shutdown()
        for server in self.servers:
            server.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def evaluate(self, families):
        """Each branch's final state, or None after a native stop, in order."""
        shares = [list(range(w, len(families), len(self.servers))) for w in range(len(self.servers))]
        work = [(server, share) for server, share in zip(self.servers, shares) if share]
        results = [None] * len(families)
        replies = self.pool.map(lambda job: job[0].branches([families[i] for i in job[1]]), work)
        for (_, share), values in zip(work, replies):
            for index, value in zip(share, values):
                if isinstance(value, R.RouteExecutionError):
                    self.native_stops += 1
                else:
                    results[index] = value
        self.branches += len(families)
        return results

    def fallen(self, rests):
        """falls() of each branch from the walk's tick, in order."""
        shares = [list(range(w, len(rests), len(self.servers))) for w in range(len(self.servers))]
        work = [(server, share) for server, share in zip(self.servers, shares) if share]
        results = [None] * len(rests)
        for (_, share), values in zip(work, self.pool.map(lambda job: [falls(job[0], rests[i]) for i in job[1]], work)):
            for index, value in zip(share, values):
                results[index] = value
        return results

    def rewind(self, pads):
        """Restart every server at the origin and step it to tick `len(pads)`."""
        for index, server in enumerate(self.servers):
            server.close()
            self.servers[index] = R.RouteServer(self.session)
        if pads:
            list(self.pool.map(lambda server: server.step(pads), self.servers))

    def walk(self, pads, frames, max_drop, start, edits, progress):
        """One pass from `start`; returns the (possibly) shorter pads and their frames."""
        neutral = self.session.origin.neutral()
        self.rewind(())
        breaks = falls(self.servers[0], pads)
        self.rewind(pads[:start])
        tick = start
        while tick < len(pads) - 1:
            family = candidates(pads, tick, neutral, max_drop, self.servers[0].state, self.techniques)
            states = self.evaluate([rest for _, rest in family])
            scored = [(completion(state), index) for index, state in enumerate(states)
                      if state is not None and completion(state) is not None]
            best = min(scored, default=None)
            sooner = None
            if best and best[0] == frames:
                # Done in the route's time: kept if its targets fall sooner on the whole.
                level = [index for done, index in scored if done == frames]
                fell = self.fallen([family[index][1] for index in level])
                total, index = min((sum(ticks), index) for ticks, index in zip(fell, level))
                if total < sum(at - tick for at in breaks if at > tick):
                    best, sooner = (frames, index), [tick + at for at in fell[level.index(index)]]
            if best and (best[0] < frames or sooner):
                name, rest = family[best[1]]
                state = states[best[1]]
                pads = pads[:tick] + rest[:state['tick'] - tick]
                breaks = [at for at in breaks if at <= tick] + (sooner or [tick + at for at in falls(self.servers[0], pads[tick:])])
                edits.append({'tick': tick, 'edit': name, 'frames': state['match_frames'],
                              'centiseconds': centiseconds(state), 'ticks': len(pads), 'falls': sum(breaks)})
                if progress:
                    progress(edits[-1])
                frames = best[0]
                continue
            list(self.pool.map(lambda server: server.step(pads[tick:tick + 1]), self.servers))
            tick += 1
        return pads, frames


def trim(session, route, workers, max_drop=8, start=0, passes=10, progress=None, techniques=False):
    origin = session.origin
    require(route.origin_id == origin.id, 'route belongs to another origin')
    first = session.run(route, full=False)
    require(first.stop_reason == 'completed', f'trimming needs a completing route, not {first.stop_reason}')
    pads, frames, edits = route.pads[:first.ticks], first.match_frames, []
    started = perf_counter()
    with Trimmer(session, workers, Techniques(origin) if techniques else None) as trimmer:
        for number in range(passes):
            accepted = len(edits)
            pads, frames = trimmer.walk(pads, frames, max_drop, start, edits, progress)
            if len(edits) == accepted:
                break
        stats = {'branches': trimmer.branches, 'native_stops': trimmer.native_stops, 'passes': number + 1}
    trimmed = R.Route(origin.id, pads)
    # The cold run is the prediction a capture is compared with.
    final = session.run(trimmed, full=True)
    require(final.stop_reason == 'completed' and final.match_frames == frames and final.ticks == len(pads),
            f'cold run of the trimmed route disagrees with its branch: {R.summary(final)}')
    return trimmed, {'schema': 'btt.route-trim.v1', 'origin': origin.id, 'input_sha256': route.sha256(),
                     'route_sha256': trimmed.sha256(), 'workers': workers, 'max_drop': max_drop,
                     'start': start, 'techniques': techniques, 'initial': R.summary(first), 'final': R.summary(final),
                     'edits': edits, **stats, 'seconds': round(perf_counter() - started, 1)}


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True, help='origin case')
    parser.add_argument('--route', type=Path, help="route to trim (default: the case's recorded route)")
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--output', type=Path, required=True, help='trimmed route; a .report.json lands beside it')
    parser.add_argument('--workers', type=int, default=os.cpu_count() or 1)
    parser.add_argument('--max-drop', type=int, default=8)
    parser.add_argument('--start', type=int, default=0, help='first tick the walk may edit')
    parser.add_argument('--passes', type=int, default=10)
    parser.add_argument('--techniques', action='store_true', help='also try inserting movement techniques')
    return parser


def main(argv=None):
    args = argument_parser().parse_args(argv)
    require(not args.output.exists(), 'preserve existing route')
    origin = R.open_start(args.case)
    route = R.load_route(args.route, origin) if args.route else origin.recorded
    with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
        trimmed, report = trim(session, route, args.workers, args.max_drop, args.start, args.passes,
                               progress=lambda edit: print(json.dumps(edit), flush=True), techniques=args.techniques)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tidy.publish(args.output, json.dumps(trimmed.to_json()) + '\n')
    args.output.with_suffix('.report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ('initial', 'final', 'branches', 'native_stops', 'passes', 'seconds')}))


if __name__ == '__main__':
    main()
