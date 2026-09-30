#!/usr/bin/env python3
"""B90 versus no B from retained target prefix89, scored at tick150.

Each restore is cold input replay. The retained B90 route has an independent
target oracle; no B receives native support/determinism qualification only.
The fixed stick, Y release and late Y/A timeline stays unchanged. This is a
bounded exhaustive search for hits by150, not course completion or throughput.
"""
from dataclasses import asdict, dataclass
import argparse
import hashlib
import json
from pathlib import Path
import struct
from time import perf_counter

from replay import (ControllerRecord, ReplayExecutionError, ReplayResult,
                    ReplaySession, ReplayToken, _transport)

SEED, FORK_TICK, END_TICK = 749031168, 89, 150
CANDIDATES = ('B90', 'noB')
SCHEMA = 'native-target-search-b90-noB-v1'


def _f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def branch_records(choice: str) -> tuple[ControllerRecord, ...]:
    """Vary B alone; emit canonical changes of the original normalized pad."""
    if type(choice) is not str or choice not in CANDIDATES:
        raise ValueError('target search supports B90 or noB only')
    # B is absent here; Y's original release remains90 for every branch.
    non_b = {1: (0, 0., 0.), 85: (0, _f32(-79/80), 0.),
             87: (2048, _f32(-79/80), 0.), 90: (0, _f32(23/80), 0.),
             91: (0, 1., 0.), 105: (0, 0., 0.), 126: (0, 0., -1.),
             127: (0, 0., 0.), 141: (0, 1., 0.), 147: (2048, -1., 0.),
             148: (256, _f32(23/80), 0.), 149: (0, -1., 0.)}
    previous, records = None, []
    for tick in range(1, END_TICK + 1):
        if tick in non_b:
            buttons, x, y = non_b[tick]
        pad = (buttons | (512 if choice == 'B90' and tick == 90 else 0), (x, y, 0., 0., 0., 0.))
        if pad != previous:
            records.append(ControllerRecord(tick, pad[0], axes=pad[1]))
        previous = pad
    return tuple(records)


def prefix_records() -> tuple[ControllerRecord, ...]:
    return tuple(record for record in branch_records('B90') if record.tick <= FORK_TICK)


def suffix_records(choice: str) -> tuple[ControllerRecord, ...]:
    return tuple(record for record in branch_records(choice) if record.tick > FORK_TICK)


@dataclass(frozen=True)
class Candidate:
    choice: str
    status: str
    wall_seconds: float
    remaining_targets: int | None = None
    replay: ReplayResult | None = None
    failure: ReplayExecutionError | None = None


def evaluate(session: ReplaySession, token: ReplayToken, choice: str) -> Candidate:
    """Provenance/transport failures propagate; native child errors are invalid."""
    if session.mode != 'target' or session.seed != SEED:
        raise ValueError('target search requires target mode and retained seed')
    if token.tick != FORK_TICK or token.prefix_transport != _transport(prefix_records(), FORK_TICK, 'target'):
        raise ValueError('target search requires the exact retained prefix89')
    suffix = suffix_records(choice)
    started = perf_counter()
    try:
        replay = session.restore(token, END_TICK, suffix)
    except ReplayExecutionError as error:
        return Candidate(choice, 'invalid_native_path', perf_counter() - started, failure=error)
    course = replay.frame(END_TICK)[4]
    remaining = course['remaining_target_count']
    if (type(remaining) is not int or not 0 <= remaining <= 10 or
            course['target_count'] != 10 or len(course['targets']) != remaining):
        raise RuntimeError('target search returned inconsistent declared/live/remaining target counts')
    return Candidate(choice, 'completed', perf_counter() - started, remaining, replay)


@dataclass(frozen=True)
class SearchResult:
    candidates: tuple[Candidate, ...]
    best: Candidate | None
    wall_seconds: float


def search(session: ReplaySession, token: ReplayToken, order=CANDIDATES) -> SearchResult:
    order = tuple(order)
    if len(order) != 2 or set(order) != set(CANDIDATES) or any(type(choice) is not str for choice in order):
        raise ValueError('target search order must contain B90 and noB exactly once')
    started = perf_counter()
    candidates = tuple(evaluate(session, token, choice) for choice in order)
    valid = [candidate for candidate in candidates if candidate.status == 'completed']
    best = min(valid, key=lambda candidate: (candidate.remaining_targets, CANDIDATES.index(candidate.choice))) if valid else None
    return SearchResult(candidates, best, perf_counter() - started)


def candidate_summary(candidate: Candidate):
    result = candidate.replay
    summary = {'choice': candidate.choice, 'B_press_tick': 90 if candidate.choice == 'B90' else None,
               'status': candidate.status,
               'remaining_targets': candidate.remaining_targets,
               'wall_seconds': candidate.wall_seconds}
    if result is not None:
        summary.update({'child_pid': result.child_pid,
                        'stdout_sha256': hashlib.sha256(result.stdout).hexdigest(),
                        'state_sha256': result.state_sha256,
                        'controller_sha256': hashlib.sha256(result.controller_transport).hexdigest(),
                        'costs': asdict(result.costs), 'final_frame': result.frame(END_TICK)})
    else:
        failure = candidate.failure
        summary['native_error'] = {'exit_code': failure.returncode,
                                   'stderr': failure.stderr.decode(errors='replace'),
                                   'stdout_sha256': hashlib.sha256(failure.stdout).hexdigest(),
                                   'costs': asdict(failure.costs)}
    return summary


def search_summary(result: SearchResult):
    return {'schema': SCHEMA, 'order': [candidate.choice for candidate in result.candidates],
            'candidates': [candidate_summary(candidate) for candidate in result.candidates],
            'best_choice': result.best.choice if result.best else None,
            'best_remaining_targets': result.best.remaining_targets if result.best else None,
            'wall_seconds': result.wall_seconds,
            'objective': 'minimize remaining targets at150; ties choose retained B90'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        parser.error('refusing to overwrite an existing target search report')
    with ReplaySession(args.executable, args.asset_root, SEED, mode='target') as session:
        prefix = session.run(FORK_TICK, prefix_records())
        token = session.checkpoint(prefix)
        result = search(session, token)
        report = {'checkpoint': 'B90 versus noB cold replay target search', 'schema': SCHEMA,
                  'provenance': json.loads(session.provenance_json),
                  'source_sha256': {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                                    for path in (Path(__file__), Path(__file__).with_name('replay.py'))},
                  'seed': SEED, 'fork_tick': FORK_TICK, 'end_tick': END_TICK,
                  'prefix_sha256': token.prefix_sha256,
                  'prefix_state_sha256': token.prefix_state_sha256,
                  'preparation_seconds': session.preparation_seconds,
                  'prefix_costs': asdict(prefix.costs), 'search': search_summary(result),
                  'limits': ['B90 oracle qualification requires the independent test_target_search verifier; this command does not compare references.',
                             'noB receives native supported-path and determinism checks only.',
                             'Restore means fresh-process replay, not engine state serialization.',
                             'Scores cover targets by150 only; no completion or whole-course search claim.',
                             'Wall costs include artifact hashes, cold startup/replay/output and parsing; no engine-only stepping estimate.']}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open('x') as handle:
        json.dump(report, handle, indent=2)
        handle.write('\n')
    print(json.dumps({'best_choice': report['search']['best_choice'],
                      'best_remaining_targets': report['search']['best_remaining_targets'],
                      'statuses': [candidate.status for candidate in result.candidates],
                      'report': str(args.report)}))


if __name__ == '__main__':
    main()
