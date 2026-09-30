"""Finite named input branches from an authenticated cold course checkpoint.

The caller supplies the candidate family. Valid controller bytes can still hit
an unsupported native path: those errors remain explicit and receive no score.
Only actual original outcomes mark completion/failure; a live horizon is bounded.
This module does not confer a guest oracle on native-only branches.
"""
from dataclasses import asdict, dataclass
import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

from course_replay import (ControllerRecord, CourseExecutionError, CourseResult,
                           CourseSession, CourseToken)


@dataclass(frozen=True)
class Branch:
    name: str
    suffix_records: tuple[ControllerRecord, ...]

    def __post_init__(self):
        if type(self.name) is not str or not self.name.strip():
            raise ValueError('course branch requires a nonempty name')
        object.__setattr__(self, 'suffix_records', tuple(self.suffix_records))


@dataclass(frozen=True)
class Candidate:
    name: str
    status: str
    wall_seconds: float
    score: tuple[int, int, int] | None
    replay: CourseResult | None = None
    failure: CourseExecutionError | None = None


def evaluate(session: CourseSession, token: CourseToken, horizon: int, branch: Branch) -> Candidate:
    if type(branch) is not Branch:
        raise ValueError('course search requires Branch values')
    started = perf_counter()
    try:
        replay = session.restore(token, horizon, branch.suffix_records)
    except CourseExecutionError as error:
        return Candidate(branch.name, 'invalid_native_path', perf_counter() - started, None, failure=error)
    # Completion outranks live horizons, which outrank one-stock failure. Within
    # each outcome class, fewer targets and then fewer original timer frames win.
    rank = {'completed': 0, 'horizon': 1, 'failed': 2}[replay.stop_reason]
    score = (rank, replay.remaining_targets, replay.match_frames)
    return Candidate(branch.name, replay.stop_reason, perf_counter() - started, score, replay)


@dataclass(frozen=True)
class SearchResult:
    candidates: tuple[Candidate, ...]
    best: Candidate | None
    wall_seconds: float


def search(session: CourseSession, token: CourseToken, horizon: int, branches) -> SearchResult:
    branches = tuple(branches)
    if (not 1 <= len(branches) <= 256 or any(type(b) is not Branch for b in branches) or
            len({b.name for b in branches}) != len(branches)):
        raise ValueError('course search requires 1..256 uniquely named branches')
    started = perf_counter()
    candidates = tuple(evaluate(session, token, horizon, branch) for branch in branches)
    valid = [candidate for candidate in candidates if candidate.score is not None]
    # Name tie-break is explicit and independent of evaluation order.
    best = min(valid, key=lambda candidate: (candidate.score, candidate.name)) if valid else None
    return SearchResult(candidates, best, perf_counter() - started)


def candidate_summary(candidate):
    value = {'name': candidate.name, 'status': candidate.status, 'score': candidate.score,
             'wall_seconds': candidate.wall_seconds}
    replay = candidate.replay
    if replay is not None:
        value.update({'requested_horizon': replay.requested_horizon, 'actual_ticks': replay.actual_ticks,
                      'outcome': replay.outcome, 'remaining_targets': replay.remaining_targets,
                      'match_frames': replay.match_frames, 'timer_seconds': replay.timer_seconds,
                      'timer_subframes': replay.timer_subframes, 'child_pid': replay.child_pid,
                      'state_sha256': replay.state_sha256, 'costs': asdict(replay.costs)})
    else:
        failure = candidate.failure
        value['native_error'] = {'returncode': failure.returncode,
                                 'stderr': failure.stderr.decode(errors='replace'),
                                 'stdout_sha256': hashlib.sha256(failure.stdout).hexdigest(),
                                 'costs': asdict(failure.costs)}
    return value


def search_summary(result):
    return {'schema': 'native-course-finite-search-v1',
            'order': [candidate.name for candidate in result.candidates],
            'candidates': [candidate_summary(candidate) for candidate in result.candidates],
            'best_name': result.best.name if result.best else None,
            'best_score': result.best.score if result.best else None,
            'wall_seconds': result.wall_seconds,
            'objective': 'completed before bounded before failed; then fewer remaining targets, then original match frames; ties by name'}


def main():
    """Run a reviewable finite JSON family; no test-only fixture imports."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--family', type=Path, required=True,
                        help='JSON seed/fork_tick/horizon/prefix/branches, with record tick/buttons/axes')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        parser.error('refusing to overwrite existing report')
    family_bytes = args.family.read_bytes()
    family = json.loads(family_bytes)
    record = lambda row: ControllerRecord(row['tick'], row['buttons'], row.get('port', 0),
                                         tuple(row.get('axes', [0.]*6)))
    prefix_records = tuple(record(row) for row in family['prefix'])
    branches = tuple(Branch(row['name'], tuple(record(r) for r in row['records']))
                     for row in family['branches'])
    with CourseSession(args.executable, args.asset_root, family['seed']) as session:
        prefix = session.run(family['fork_tick'], prefix_records)
        token = session.checkpoint(prefix)
        result = search(session, token, family['horizon'], branches)
        report = {'schema': 'native-course-search-command-v1',
                  'provenance': json.loads(session.provenance_json),
                  'family': family, 'family_sha256': hashlib.sha256(family_bytes).hexdigest(),
                  'preparation_seconds': session.preparation_seconds,
                  'prefix_state_sha256': token.prefix_state_sha256,
                  'prefix_transport_sha256': token.prefix_sha256,
                  'prefix': {'requested_horizon': prefix.requested_horizon, 'actual_ticks': prefix.actual_ticks,
                             'outcome': prefix.outcome, 'remaining_targets': prefix.remaining_targets,
                             'match_frames': prefix.match_frames, 'timer_seconds': prefix.timer_seconds,
                             'timer_subframes': prefix.timer_subframes, 'child_pid': prefix.child_pid,
                             'costs': asdict(prefix.costs)},
                  'search': search_summary(result),
                  'qualification': 'This command checks native support and scores actual outcomes; it does not compare retained oracles.'}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    raw = args.report.with_suffix('').with_name(args.report.stem+'-stdout')
    raw.mkdir(exist_ok=False)
    prefix_path = raw / 'prefix.jsonl'
    prefix_path.write_bytes(prefix.stdout)
    report['prefix']['stdout'] = {'path': str(prefix_path),
                                 'sha256': hashlib.sha256(prefix.stdout).hexdigest()}
    for index, candidate in enumerate(result.candidates):
        content = candidate.replay.stdout if candidate.replay is not None else candidate.failure.stdout
        path = raw / f'candidate-{index+1}.jsonl'
        path.write_bytes(content)
        report['search']['candidates'][index]['stdout'] = {'path': str(path),
                                                         'sha256': hashlib.sha256(content).hexdigest()}
        if candidate.failure is not None:
            (raw / f'candidate-{index+1}.stderr').write_bytes(candidate.failure.stderr)
    with args.report.open('x') as handle:
        json.dump(report, handle, indent=2); handle.write('\n')
    print(json.dumps({'best': report['search']['best_name'],
                      'statuses': [c.status for c in result.candidates], 'report': str(args.report)}))


if __name__ == '__main__':
    main()
