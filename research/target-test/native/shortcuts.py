#!/usr/bin/env python3
"""Experimental grounded-window replacement, verified by native suffix replay.

Surface/position similarity proposes work; it never establishes equivalence.
Every replacement starts from the unchanged input prefix, keeps the original
suffix, and must reach the original target order sooner. A cold replay verifies
each accepted route. Results remain native predictions until captured.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
import json
import math
from pathlib import Path
import random
from time import perf_counter

import route as R
from dtm_intake import ROOT, require

# Common ground locomotion only. Landing and jumpsquat are deliberately absent,
# even when their broad allow_interrupt flag is set.
GROUND = frozenset(range(14, 24)) | frozenset(range(39, 42))
COMPLETED = 6
MAX_STOP_REPRODUCERS = 16


def order_of(state):
    return tuple(int(c, 16) - 1 for c in state['break_order'].lstrip('0'))


def grounded(state):
    return (not state['terminal'] and not state['input_disabled'] and
            not state['ground_or_air'] and state['motion_id'] in GROUND)


def reached(state, goal):
    if goal is None:
        return state['terminal'] and state['outcome'] == COMPLETED
    return bool(state['broken_targets'] & (1 << goal)) and not (
        state['terminal'] and state['outcome'] != COMPLETED)


def score(state, goal):
    return state['match_frames'] if goal is None else state['tick']


def first_success(states, goal, expected_order):
    """Check the FIRST goal observation, not a later final-state timer/order."""
    for state in states:
        if reached(state, goal):
            return state if order_of(state) == expected_order else None
    return None


def trace(session, pads, goal):
    """A cold tick-by-tick replay, ending at the first goal or terminal tick."""
    try:
        with R.RouteServer(session) as server:
            rows = [server.state]
            for pad in pads:
                if reached(rows[-1], goal) or rows[-1]['terminal']:
                    break
                rows.append(server.step((pad,)))
    except R.RouteExecutionError as error:
        error.reproducer = R.Route(session.origin.id, tuple(pads)).to_json()
        raise
    return rows


@dataclass(frozen=True)
class Window:
    start: int
    end: int
    airborne: int
    priority: float


def windows(rows, cap=8, min_span=24, max_span=240, start_tick=0):
    """Prefer long unproductive excursions; keep diverse boundary pairs.

    Landmarks are the ends of locomotion intervals plus regular samples. Floor
    equality is not required: a continuous floor can contain several segments.
    Position is only a work-allocation heuristic, including on moving courses.
    """
    marks = [i for i, s in enumerate(rows) if i >= start_tick and grounded(s) and (
        i % 8 == 0 or i == start_tick or i == len(rows) - 1 or
        not grounded(rows[i - 1]) or not grounded(rows[i + 1]))]
    air = [0]
    for s in rows:
        air.append(air[-1] + bool(s['ground_or_air']))
    offered = []
    for a in marks:
        for b in marks:
            if not min_span <= b - a <= max_span:
                continue
            left, right = rows[a], rows[b]
            if (left['broken_targets'], order_of(left)) != (right['broken_targets'], order_of(right)):
                continue
            distance = math.dist(left['position'], right['position'])
            airborne = air[b + 1] - air[a + 1]
            priority = b - a - 2 * distance + min(airborne, b - a) * .1
            offered.append(Window(a, b, airborne, priority))
    chosen = []
    for window in sorted(offered, key=lambda w: (-w.priority, w.start, w.end)):
        if any(abs(window.start - w.start) < 16 and abs(window.end - w.end) < 16 for w in chosen):
            continue
        chosen.append(window)
        if len(chosen) == cap:
            break
    return chosen


def proposals(origin, left, right, span, count, rng, max_length=96):
    """Bounded neutral/drift/dash/brake/reversal pads, with seeded variation.

    Release prefixes allow a fresh stick edge; partial sticks and braking allow
    a different velocity at the rejoin. Timings are search variables, not fighter
    constants. The native engine decides which movement actually executes.
    """
    limit = min(span - 1, max_length)
    side = 1 if right['position'][0] >= left['position'][0] else -1
    neutral = origin.neutral()
    out, seen = [()], {()}
    # Evenly cover simple holds before drawing compound programs.
    holds = [0, side * 80, side * 40, side * 60, side * 20, -side * 80]
    lengths = sorted({1, limit, *(max(1, round(limit * i / 8)) for i in range(1, 8))})
    simple = [(x, n) for n in lengths for x in holds]
    rng.shuffle(simple)
    for x, n in simple[:max(0, count // 3)]:
        pads = (origin.pad(stick=(x, 0)),) * n
        if pads not in seen:
            out.append(pads)
            seen.add(pads)
    attempts = 0
    while len(out) < count and attempts < count * 20:
        attempts += 1
        length = rng.randint(1, limit)
        release = min(rng.choice((0, 0, 1, 2, 4)), length - 1)
        travel = length - release
        first = rng.choice((side * 80, side * 80, side * 60, side * 40, side * 20, -side * 80))
        split = rng.randint(1, travel)
        after = rng.choice((0, -first, side * 20, side * 40, side * 60))
        pads = ((neutral,) * release + (origin.pad(stick=(first, 0)),) * split +
                (origin.pad(stick=(after, 0)),) * (travel - split))
        if pads not in seen:
            out.append(pads)
            seen.add(pads)
    return out[:count]


def steps(pads):
    result = []
    for pad in pads:
        if result and result[-1].pad == pad:
            last = result.pop()
            result.append(R.Step(pad, last.max + 1, last.max + 1))
        else:
            result.append(R.Step(pad, 1, 1))
    return result


def program(pads):
    return R.Program(tuple(steps(pads)), len(pads), checkpoints=True)


def near(state, target):
    return (math.dist(state['position'], target['position']) +
            5 * math.dist(state['velocity'], target['velocity']) +
            2 * (state['facing'] != target['facing']))


class Evaluator:
    """Independent exact snapshots; stable result ordering across workers."""
    def __init__(self, session, prefix, workers, stops):
        self.session, self.prefix, self.stops = session, prefix, stops
        self.stack = ExitStack()
        self.servers = []
        try:
            root = self.stack.enter_context(R.RouteServer(session))
            if prefix:
                root.step(prefix)
            self.servers = [self.stack.enter_context(root.keep()) for _ in range(workers)]
            self.pool = self.stack.enter_context(ThreadPoolExecutor(workers))
        except BaseException as error:
            self.stack.close()
            if isinstance(error, R.RouteExecutionError):
                error.reproducer = R.Route(session.origin.id, tuple(prefix)).to_json()
            raise
        self.calls = 0
        self.work = {phase: {'branches': 0, 'requested_ticks': 0, 'observed_ticks': 0,
                             'stopped_branches': 0} for phase in ('replacement', 'suffix')}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stack.close()

    def record(self, error, pads, phase):
        route = R.Route(self.session.origin.id, self.prefix + tuple(pads))
        diagnostic = error.stderr.decode(errors='replace')
        for stop in self.stops:
            if (stop['phase'], stop['returncode'], stop['stderr']) == (phase, error.returncode, diagnostic):
                stop['occurrences'] += 1
                return
        if len(self.stops) >= MAX_STOP_REPRODUCERS:
            # Stop rather than silently lose a distinct unsupported path. API
            # callers can save the attached exact input route before reraising.
            error.reproducer = route.to_json()
            error.args = (f'{error}; shortcut native-stop reproducer cap reached; '
                          'exact route attached as .reproducer',)
            raise error
        self.stops.append({'phase': phase, 'returncode': error.returncode,
                           'stderr': diagnostic, 'occurrences': 1,
                           'stdout': error.stdout.decode(errors='replace'),
                           'route_sha256': route.sha256(), 'route': route.to_json()})

    @staticmethod
    def long_program(server, pads):
        """More than 256 input runs: checkpointed chunks from a private fork."""
        chunks, all_steps = [], steps(pads)
        with server.keep() as walker:
            for offset in range(0, len(all_steps), R.PROGRAM_STEPS):
                group = all_steps[offset:offset + R.PROGRAM_STEPS]
                result = walker.programs([R.Program(tuple(group), sum(s.max for s in group), checkpoints=True)])[0]
                if isinstance(result, R.RouteExecutionError):
                    return result
                chunks.append(result)
                if result.state['terminal']:
                    break
                if offset + R.PROGRAM_STEPS < len(all_steps):
                    walker.step(result.pads)
        return R.ProgramResult(chunks[-1].state, tuple(p for c in chunks for p in c.pads), (),
                               chunks[-1].stop, {}, tuple(s for c in chunks for s in c.arrivals()
                                                         if s['tick'] < chunks[-1].state['tick']))

    def evaluate(self, pads_list, phase):
        shares = [list(range(w, len(pads_list), len(self.servers))) for w in range(len(self.servers))]
        def work(job):
            server, indices = job
            replies = []
            for i in indices:
                pads = pads_list[i]
                if not pads:
                    replies.append((i, R.ProgramResult(server.state, (), (), 'complete', {})))
                elif len(steps(pads)) <= R.PROGRAM_STEPS:
                    replies.append((i, server.programs([program(pads)])[0]))
                else:
                    replies.append((i, self.long_program(server, pads)))
            return replies
        ordered = [None] * len(pads_list)
        for replies in self.pool.map(work, zip(self.servers, shares)):
            for i, reply in replies:
                ordered[i] = reply
        for i, reply in enumerate(ordered):
            accounting = self.work[phase]
            accounting['branches'] += bool(pads_list[i])
            accounting['requested_ticks'] += len(pads_list[i])
            if isinstance(reply, R.RouteExecutionError):
                self.record(reply, pads_list[i], phase)
                accounting['stopped_branches'] += 1
            else:
                accounting['observed_ticks'] += len(reply.pads)
        self.calls += sum(bool(p) for p in pads_list)
        return ordered


def public_state(state):
    """Hashes include heap addresses and cannot be compared across cold boots."""
    return {k: v for k, v in state.items() if k != 'hash'}


def optimize(session, route, *, goal=None, workers=2, max_windows=8, candidates=128,
             passes=1, seed=0, max_span=240, max_length=96, start_tick=0, progress=None):
    require(route.origin_id == session.origin.id, 'route belongs to another origin')
    require(goal is None or type(goal) is int and 0 <= goal < 10, 'goal must be a target slot 0..9')
    require(min(workers, max_windows, candidates, passes, max_length) >= 1 and max_span >= 24,
            'budgets must be positive and max_span at least 24')
    require(type(start_tick) is int and 0 <= start_tick <= len(route.pads), 'invalid protected prefix length')
    started = perf_counter()
    rows = trace(session, route.pads, goal)
    require(reached(rows[-1], goal), 'input route does not reach the requested goal/completion')
    require(rows[-1]['tick'] >= start_tick, 'goal precedes protected prefix; refusing to trim the prefix')
    pads = route.pads[:rows[-1]['tick']]
    expected_order = order_of(rows[-1])
    initial = public_state(rows[-1])
    edits, stops, attempted = [], [], []
    calls = 0
    work = {phase: {'branches': 0, 'requested_ticks': 0, 'observed_ticks': 0,
                    'stopped_branches': 0} for phase in ('replacement', 'suffix')}
    work['replay'] = {'branches': 1, 'requested_ticks': len(route.pads),
                      'observed_ticks': rows[-1]['tick'], 'stopped_branches': 0}
    rng = random.Random(seed)
    for pass_number in range(passes):
        changed = False
        # Accept at most one edit per pass, then rediscover windows from a cold
        # trace. No edge is reused as an abstract/transitive state equivalence.
        for window in windows(rows, max_windows, max_span=max_span, start_tick=start_tick):
            a, b = window.start, window.end
            left, right = rows[a], rows[b]
            offered = proposals(session.origin, left, right, b - a, candidates, rng, max_length)
            with Evaluator(session, pads[:a], workers, stops) as evaluator:
                work['replay']['branches'] += 1
                work['replay']['requested_ticks'] += a
                work['replay']['observed_ticks'] += a
                results = evaluator.evaluate(offered, 'replacement')
                joins = {}
                for outcome in results:
                    if isinstance(outcome, R.RouteExecutionError):
                        continue
                    arrivals = [s for s in outcome.arrivals() if grounded(s) and
                                (s['broken_targets'], order_of(s)) ==
                                (right['broken_targets'], order_of(right))]
                    for state in sorted(arrivals, key=lambda s: (near(s, right), s['tick']))[:4]:
                        replacement = outcome.pads[:state['tick'] - a]
                        joins.setdefault(replacement, near(state, right))
                ranked = sorted(joins, key=lambda p: (joins[p], len(p), tuple(x.hex() for x in p)))[:candidates]
                suffixes = [replacement + pads[b:] for replacement in ranked]
                outcomes = evaluator.evaluate(suffixes, 'suffix')
                winners = []
                rejection = None
                rejected = 0
                for index, outcome in enumerate(outcomes):
                    if isinstance(outcome, R.RouteExecutionError):
                        continue
                    hit = first_success(outcome.arrivals(), goal, expected_order)
                    if hit is not None and score(hit, goal) < score(rows[-1], goal):
                        winners.append((score(hit, goal), index, hit))
                    elif hit is None:
                        rejected += 1
                        if rejection is None:
                            rejection = {'endpoint_cost': joins[ranked[index]],
                                         'replacement_ticks': len(ranked[index]),
                                         'state': public_state(outcome.state),
                                         'route': R.Route(route.origin_id, pads[:a] + suffixes[index]).to_json()}
                attempted.append({'pass': pass_number, 'start': a, 'end': b,
                                  'airborne': window.airborne, 'proposals': len(offered),
                                  'suffixes': len(suffixes), 'improvements': len(winners),
                                  'rejected_suffixes': rejected, 'rejection_example': rejection})
                for _, index, hit in sorted(winners, key=lambda w: w[:2]):
                    candidate_pads = pads[:a] + suffixes[index][:hit['tick'] - a]
                    candidate = R.Route(route.origin_id, candidate_pads)
                    require(candidate_pads[:start_tick] == route.pads[:start_tick], 'shortcut edited protected prefix')
                    try:
                        work['replay']['branches'] += 1
                        work['replay']['requested_ticks'] += len(candidate_pads)
                        cold = session.run(candidate, full=True)
                        work['replay']['observed_ticks'] += cold.ticks
                        work['replay']['branches'] += 1
                        work['replay']['requested_ticks'] += len(candidate_pads)
                        checked = trace(session, candidate_pads, goal)
                        work['replay']['observed_ticks'] += checked[-1]['tick']
                    except R.RouteExecutionError as error:
                        work['replay']['stopped_branches'] += 1
                        evaluator.record(error, candidate_pads[a:], 'cold')
                        continue
                    # A disagreement is a correctness failure, never an edit.
                    require(cold.ticks == hit['tick'] and public_state(checked[-1]) == public_state(hit),
                            'cold replay disagrees with shortcut branch')
                    require(first_success(checked, goal, expected_order) is not None,
                            'cold shortcut lost its goal/order')
                    edits.append({'pass': pass_number, 'start': a, 'end': b,
                                  'replacement_ticks': len(ranked[index]),
                                  'endpoint_cost': joins[ranked[index]],
                                  'before_tick': rows[-1]['tick'], 'after_tick': hit['tick'],
                                  'before_score': score(rows[-1], goal), 'after_score': score(hit, goal),
                                  'route_sha256': candidate.sha256(), 'cold_verified': True})
                    pads, rows, changed = candidate_pads, checked, True
                    if progress:
                        progress(edits[-1])
                    break
                calls += evaluator.calls
                for phase, counters in evaluator.work.items():
                    for name, value in counters.items():
                        work[phase][name] += value
                attempted[-1]['work'] = evaluator.work
            if progress:
                progress({'window': {k: v for k, v in attempted[-1].items() if k != 'rejection_example'},
                          'native_stops': sum(s['occurrences'] for s in stops)})
            if changed:
                break
        if not changed:
            break
    final = R.Route(route.origin_id, pads)
    return final, {'schema': 'btt.route-shortcuts.v1', 'origin': route.origin_id,
                   'case': str(session.origin.case_path), 'executable_sha256': session.executable_sha256,
                   'goal': goal, 'order': list(expected_order), 'seed': seed, 'workers': workers,
                   'max_windows': max_windows, 'candidates': candidates, 'passes': pass_number + 1,
                   'max_span': max_span, 'max_length': max_length,
                   'start_tick': start_tick,
                   'input_sha256': route.sha256(), 'route_sha256': final.sha256(),
                   'initial': initial, 'final': public_state(rows[-1]), 'edits': edits,
                   'windows': attempted, 'native_calls': calls, 'work': work, 'native_stops': stops,
                   'native_stop_count': sum(s['occurrences'] for s in stops),
                   'seconds': round(perf_counter() - started, 3)}


def add_arguments(parser):
    """Shared opt-in postprocessing controls for search and puzzle CLIs."""
    def nonnegative(value):
        number = int(value)
        if number < 0:
            raise argparse.ArgumentTypeError('must be nonnegative')
        return number

    def positive(value):
        number = int(value)
        if number < 1:
            raise argparse.ArgumentTypeError('must be positive')
        return number

    parser.add_argument('--shortcut-passes', type=nonnegative, default=0,
                        help='post-discovery grounded-window passes (0 disables; extra budget)')
    parser.add_argument('--shortcut-windows', type=positive, default=8)
    parser.add_argument('--shortcut-candidates', type=positive, default=128)
    parser.add_argument('--shortcut-max-span', type=positive, default=240)
    parser.add_argument('--shortcut-max-length', type=positive, default=96)
    parser.add_argument('--shortcut-seed', type=int, default=0,
                        help='independent shortcut RNG seed; never changes discovery RNG')


def options(args):
    """Keyword arguments for refine_route; usable with pre-shortcut Namespaces."""
    return {name: getattr(args, 'shortcut_' + flag, default) for name, flag, default in (
        ('passes', 'passes', 0), ('max_windows', 'windows', 8),
        ('candidates', 'candidates', 128), ('max_span', 'max_span', 240),
        ('max_length', 'max_length', 96), ('seed', 'seed', 0))}


def write_json(path, value):
    """Never replace a previous run or a raw discovery artifact."""
    with Path(path).open('x') as handle:
        handle.write(json.dumps(value) + '\n')


def refine_route(session, route, *, output=None, goal=None, start_tick=0, passes=0,
                 workers=2, max_windows=8, candidates=128, seed=0, max_span=240,
                 max_length=96, discovery_seconds=0.0, discovery_work=None,
                 discovery_native_stops=0, progress=None):
    """Refine after discovery snapshots close, including completions (goal=None).

    Zero passes is an exact no-op with no native calls or files. Positive passes
    preserve raw inputs, verify final inputs, and separate cost from discovery.
    Tick counts are relative to start_tick; completion scores use match_frames.
    With output supplied, write .discovery.json, .trace.json, .shortcuts.json and
    the final route at output. Without output, the caller owns artifact writing.
    Fatal native errors are reraised with .shortcut_report and exact reproducer;
    output mode also saves that report, leaving the raw discovery intact.
    """
    require(type(passes) is int and passes >= 0, 'shortcut passes must be nonnegative')
    if passes == 0:
        return route, None
    require(min(workers, max_windows, candidates, max_length) >= 1 and max_span >= 24,
            'budgets must be positive and max_span at least 24')
    require(type(start_tick) is int and 0 <= start_tick <= len(route.pads), 'invalid protected prefix length')
    paths = None
    if output is not None:
        output = Path(output)
        paths = {'route': output, 'discovery_route': output.with_suffix('.discovery.json'),
                 'trace': output.with_suffix('.trace.json'), 'report': output.with_suffix('.shortcuts.json')}
        require(len(set(paths.values())) == len(paths), 'shortcut output paths collide')
        require(not any(p.exists() for p in paths.values()), 'preserve existing shortcut outputs')
        output.parent.mkdir(parents=True, exist_ok=True)
        write_json(paths['discovery_route'], route.to_json())
    started = perf_counter()
    report = {'schema': 'btt.route-refinement.v1', 'status': 'running', 'start_tick': start_tick,
              'input_sha256': route.sha256(), 'requested_passes': passes,
              'discovery_seconds': discovery_seconds, 'discovery_work': dict(discovery_work or {}),
              'discovery_native_stops': discovery_native_stops,
              'artifacts': {k: str(p) for k, p in paths.items()} if paths else {}}

    def finish_cost():
        report['refinement_seconds'] = round(perf_counter() - started, 6)
        report['refinement_work'] = report.get('work', {})
        report['refinement_native_stops'] = report.get('native_stop_count', 0)
        report['pipeline_cost'] = {
            'seconds': discovery_seconds + report['refinement_seconds'],
            'work': {'discovery': report['discovery_work'], 'refinement': report['refinement_work']},
            'native_stops': discovery_native_stops + report['refinement_native_stops']}

    try:
        result, optimized = optimize(session, route, goal=goal, start_tick=start_tick, passes=passes,
                                     workers=workers, max_windows=max_windows, candidates=candidates,
                                     seed=seed, max_span=max_span, max_length=max_length, progress=progress)
        report.update({k: v for k, v in optimized.items() if k != 'schema'})
        rows = trace(session, result.pads, goal)
        require(public_state(rows[-1]) == report['final'], 'final route trace disagrees with refinement')
        require(result.pads[:start_tick] == route.pads[:start_tick], 'refinement changed protected prefix')
        replay = report['work']['replay']
        replay['branches'] += 1
        replay['requested_ticks'] += len(result.pads)
        replay['observed_ticks'] += rows[-1]['tick']
        report.update(status='ok', discovery_ticks=report['initial']['tick'] - start_tick,
                      refined_ticks=report['final']['tick'] - start_tick,
                      discovery_score=score(report['initial'], goal), refined_score=score(report['final'], goal))
        if paths:
            write_json(paths['route'], result.to_json())
            write_json(paths['trace'], rows[start_tick:])
    except R.RouteExecutionError as error:
        reproducer = getattr(error, 'reproducer', route.to_json())
        report.update(status='native_error', work_incomplete=True)
        report.setdefault('native_stops', []).append({
            'phase': 'pipeline', 'returncode': error.returncode,
            'stderr': error.stderr.decode(errors='replace'), 'stdout': error.stdout.decode(errors='replace'),
            'occurrences': 1, 'route': reproducer,
            'route_sha256': R.Route.from_json(reproducer).sha256()})
        report['native_stop_count'] = sum(s['occurrences'] for s in report['native_stops'])
        finish_cost()
        error.shortcut_report = report
        error.reproducer = reproducer
        if paths:
            write_json(paths['report'], report)
        raise
    finish_cost()
    if paths:
        write_json(paths['report'], report)
    return result, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', type=R.start_argument, required=True)
    parser.add_argument('--route', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--goal', type=int)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--max-windows', type=int, default=8)
    parser.add_argument('--candidates', type=int, default=128)
    parser.add_argument('--passes', type=int, default=1)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--max-span', type=int, default=240)
    parser.add_argument('--max-length', type=int, default=96)
    parser.add_argument('--start-tick', type=int, default=0, help='protect inputs before this scene tick')
    args = parser.parse_args()
    report_path = args.output.with_suffix('.report.json')
    require(not args.output.exists() and not report_path.exists(), 'preserve existing output/report')
    origin = R.open_start(args.case)
    route = R.load_route(args.route, origin)
    with R.RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
        result, report = optimize(session, route, goal=args.goal, workers=args.workers,
                                  max_windows=args.max_windows, candidates=args.candidates,
                                  passes=args.passes, seed=args.seed, max_span=args.max_span,
                                  max_length=args.max_length, start_tick=args.start_tick,
                                  progress=lambda event: print(json.dumps(event), flush=True))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Stop records include the full raw-input route and exact diagnostics, so
    # unsupported paths can be reproduced without reconstructing a proposal.
    with report_path.open('x') as handle:
        handle.write(json.dumps(report, indent=2) + '\n')
    with args.output.open('x') as handle:
        handle.write(json.dumps(result.to_json()) + '\n')
    print(json.dumps({'initial_tick': report['initial']['tick'], 'final_tick': report['final']['tick'],
                      'edits': len(report['edits']), 'native_stops': len(report['native_stops']),
                      'seconds': report['seconds']}))


if __name__ == '__main__':
    main()
