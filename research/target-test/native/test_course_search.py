#!/usr/bin/env python3
"""Finite completion/failure branch A/B/A and evaluation-order independence."""
from dataclasses import asdict
import argparse
import hashlib
import json
from pathlib import Path

from course_replay import CourseCosts, CourseExecutionError, CourseSession, ControllerRecord, ROOT
from course_search import Branch, candidate_summary, evaluate, search, search_summary
from test_course_replay import digest, rejection, summary
import course_fixtures as fixture


def branches(data):
    return (Branch('completion', tuple(r for r in data['completion_records'] if r.tick > 84)),
            Branch('natural_failure', tuple(r for r in data['failure_records'] if r.tick > 84)))


def verify(executable, asset_root, rounds):
    data, cases, executions = fixture.references(), {}, []
    family = branches(data)
    with CourseSession(executable, asset_root, fixture.SEED) as session:
        prefix = session.run(84, data['prefix'])
        token = session.checkpoint(prefix)
        all_a, all_b = [], []
        for iteration in range(rounds):
            a1 = evaluate(session, token, 447, family[0])
            b = evaluate(session, token, 447, family[1])
            a2 = evaluate(session, token, 447, family[0])
            assert a1.status == a2.status == 'completed' and a1.score == (0, 0, 322)
            assert b.status == 'failed' and b.score is not None and b.replay.actual_ticks == 177
            assert a1.replay.stdout == a2.replay.stdout
            assert a1.replay.frames[:84] == b.replay.frames[:84] == prefix.frames
            all_a.extend((a1.replay, a2.replay)); all_b.append(b.replay)
            executions.append({'iteration': iteration+1,
                               'A1': summary(a1.replay), 'B': summary(b.replay), 'A2': summary(a2.replay)})
        forward, reverse = search(session, token, 447, family), search(session, token, 447, family[::-1])
        assert forward.best.name == reverse.best.name == 'completion'
        projection = lambda result: {c.name: (c.status, c.score, c.replay.stdout) for c in result.candidates}
        assert projection(forward) == projection(reverse)
        assert len({r.stdout for r in all_a}) == len({r.stdout for r in all_b}) == 1
        rejection(cases, 'duplicate_names', lambda: search(session, token, 447, (family[0], family[0])), 'uniquely named')
        rejection(cases, 'empty_family', lambda: search(session, token, 447, ()), 'uniquely named')
        rejection(cases, 'prefix_rewrite', lambda: evaluate(session, token, 447, Branch('rewrite', (ControllerRecord(84, 0),))), 'cannot rewrite')
        rejection(cases, 'unsupported_transport_is_not_score', lambda: evaluate(session, token, 447, Branch('badbutton', (ControllerRecord(85, 1),))), 'A/B/X/Y/R')
        # A native error must stay an error, never a score. No branch through
        # the course controller still reaches an unported path, so a session
        # whose native run reports one exercises the rule.
        class UnsupportedNative:
            def restore(self, token, horizon, suffix):
                raise CourseExecutionError(2, b'', b'native: unsupported scene service: probe\n',
                                           CourseCosts(0., 0., 0., 0., 0., 0.))
        invalid = evaluate(UnsupportedNative(), token, 447, Branch('unsupported_native', (
            ControllerRecord(85, 0x20), ControllerRecord(100, 0))))
        assert invalid.status == 'invalid_native_path' and invalid.score is None
        assert invalid.failure.returncode == 2 and b'native: unsupported scene service: ' in invalid.failure.stderr
        report = {'passed': True, 'provenance': json.loads(session.provenance_json),
                  'workload': {'fork_tick': 84, 'requested_horizon': 447, 'rounds': rounds,
                               'family': ['completion', 'natural_failure']},
                  'preparation_seconds': session.preparation_seconds, 'prefix': summary(prefix),
                  'executions': executions, 'forward': search_summary(forward), 'reverse': search_summary(reverse),
                  'order_independent': True, 'unsupported_native_path': candidate_summary(invalid),
                  'rejections': cases, 'decoder_sha256': fixture.decoder_provenance(),
                  'reference_manifest': data['manifest'],
                  'limits': ['This finite two-candidate search uses existing retained completion/failure fixtures; arbitrary timelines gain no oracle qualification.',
                             'Supported failure is a scored legitimate outcome; unsupported native errors are unscored.',
                             'Completion outranks live bounded horizons, which outrank failure; then targets and original timer frames; deterministic name tie-break.',
                             'Cold request walls include runtime hashes, native initialization/replay/output and parsing, not engine-only stepping.']}
    return report, all_a[0].stdout, all_b[0].stdout, invalid.failure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--compare-executable', type=Path)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--rounds', type=int, default=3)
    args = parser.parse_args()
    if args.report.exists() or not 1 <= args.rounds <= 10:
        parser.error('requires fresh report and rounds1..10')
    primary, a, b, invalid = verify(args.executable, args.asset_root, args.rounds)
    report = {'passed': True, 'primary': primary, 'test_sha256': digest(Path(__file__))}
    raw = args.report.with_suffix('').with_name(args.report.stem+'-stdout')
    raw.mkdir(parents=True, exist_ok=False)
    artifacts = {}
    for name, content in (('primary-completion', a), ('primary-failure', b)):
        path = raw / (name+'.jsonl'); path.write_bytes(content)
        artifacts[name] = {'path': str(path), 'sha256': digest(path)}
    for suffix, content in (('jsonl', invalid.stdout), ('stderr', invalid.stderr)):
        path = raw / ('primary-unsupported.'+suffix); path.write_bytes(content)
        artifacts['primary-unsupported-'+suffix] = {'path': str(path), 'sha256': digest(path)}
    if args.compare_executable:
        comparison, aa, bb, invalid_comparison = verify(args.compare_executable, args.asset_root, args.rounds)
        assert a == aa and b == bb
        report['comparison'], report['optimized_sanitized_stdout_equal'] = comparison, True
        for name, content in (('comparison-completion', aa), ('comparison-failure', bb)):
            path = raw / (name+'.jsonl'); path.write_bytes(content)
            artifacts[name] = {'path': str(path), 'sha256': digest(path)}
        assert invalid.stdout == invalid_comparison.stdout and invalid.stderr == invalid_comparison.stderr
        for suffix, content in (('jsonl', invalid_comparison.stdout), ('stderr', invalid_comparison.stderr)):
            path = raw / ('comparison-unsupported.'+suffix); path.write_bytes(content)
            artifacts['comparison-unsupported-'+suffix] = {'path': str(path), 'sha256': digest(path)}
    report['raw_artifacts'] = artifacts
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open('x') as handle:
        json.dump(report, handle, indent=2); handle.write('\n')
    print(json.dumps({'passed': True, 'report': str(args.report), 'best': primary['forward']['best_name']}))


if __name__ == '__main__':
    main()
