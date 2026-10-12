#!/usr/bin/env python3
"""Prepare cold-boot recordings, or export/execute retained validation cases."""
import argparse
import hashlib
import json
from pathlib import Path

from course_replay import CourseSession, ControllerRecord, CourseExecutionError, CourseProtocolError
from retained_cases import CASE_IDS, LIMITS, compare_case, load_case
from validation_contracts import validate
from runtime_backend import UnsupportedNativeSetup


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def execute(case, executable, asset_root, requested_horizon=None):
    doc = case['document']
    horizon = requested_horizon or doc['endpoint']['tick']
    records = tuple(ControllerRecord(t, b, p, tuple(axes)) for t, p, b, *axes in case['records'])
    executable = executable.resolve()
    with CourseSession(executable, asset_root, seed=doc['origin']['initialization']['seed']) as session:
        try:
            run = session.run(horizon, records)
        except (CourseExecutionError, CourseProtocolError) as error:
            detail = str(error)
            result = {'schema': 'btt.result.v1', 'case_id': doc['id'],
                      'status': 'protocol_failure' if isinstance(error, CourseProtocolError) else
                      'unsupported_native_path' if error.returncode == 2 and
                      'unsupported' in detail else 'execution_failure',
                      'matched_prefix': 0, 'first_failure': {'tick': None, 'phase': 'completed_scene_tick',
                      'field': 'execution', 'expected': None, 'actual': None, 'detail': detail},
                      'provenance': [{'role': 'native_executable', 'path': str(executable),
                                      'sha256': digest(executable)}], 'limits': LIMITS}
            return {'result': validate(result), 'comparisons': {}, 'native_stdout': getattr(error, 'stdout', b'').decode(),
                    'runtime_succeeded': False}
        provenance = [{'role': 'native_executable', 'path': str(executable), 'sha256': digest(executable)},
                      {'role': 'build_report', 'path': str(session.build_report),
                       'sha256': digest(session.build_report)}]
        report = compare_case(case, run.stdout.decode(), horizon, provenance)
        report['runtime_succeeded'] = True
        report['native_stdout'] = run.stdout.decode()
        report['runtime_provenance'] = json.loads(run.provenance_json)
        import retained_cases
        import validation_compare
        import validation_contracts
        report['adapter_sha256'] = {Path(m.__file__).name: digest(Path(m.__file__))
                                    for m in (retained_cases, validation_compare, validation_contracts)}
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'import-reference', 'export', 'run', 'inspect', 'diagnose', 'import-diagnostics'))
    parser.add_argument('--report', type=Path)
    parser.add_argument('--window')
    parser.add_argument('--families', default='callbacks,collision,joints,rng')
    parser.add_argument('--profile', choices=('fighter', 'effects'), default='fighter',
                        help='fighter: scheduler/collision/RNG hooks; effects adds effect-pass context and RNG callers. '
                             'Probe follows the case request: v1 -> dtm-diagnostics-v1/v2, v2 -> dtm-diagnostics-v3; '
                             'the skeleton family (v2 cases) -> dtm-diagnostics-v4; the generators family '
                             '(v2 cases, effects profile) -> dtm-diagnostics-v5')
    parser.add_argument('--build-dir', type=Path)
    parser.add_argument('--sanitize', action='store_true')
    parser.add_argument('--cache-root', type=Path)
    parser.add_argument('--case', choices=CASE_IDS)
    parser.add_argument('--case-file', type=Path)
    parser.add_argument('--request', type=Path)
    parser.add_argument('--capture', type=Path)
    parser.add_argument('--provenance', type=Path)
    endpoint = parser.add_mutually_exclusive_group()
    endpoint.add_argument('--expected-time')
    endpoint.add_argument('--bounded-ticks', type=int)
    endpoint.add_argument('--expect-failure', action='store_true',
                          help='terminal reference ending in the failure outcome (the stock lost)')
    parser.add_argument('--max-records', type=int, default=100000)
    parser.add_argument('--max-ticks', type=int, default=10000)
    parser.add_argument('--output', type=Path, help='fresh output directory')
    parser.add_argument('--executable', type=Path)
    parser.add_argument('--asset-root', type=Path)
    args = parser.parse_args()
    if args.command == 'inspect':
        if args.report is None: parser.error('inspect requires --report')
        report=json.loads(args.report.read_text())
        summary={k:report['result'][k] for k in ('case_id','status','matched_prefix','first_failure')}
        summary.update({k:report.get(k) for k in ('input_context','context_boundary','reproduce','timings')})
        summary['last_completed_state']=report.get('context',[None])[0] if report.get('context') else None
        print(json.dumps(summary,indent=2))
        return 0
    if args.output is None: parser.error('--output is required')
    if args.output.exists():
        parser.error('preserve existing output; choose a fresh directory')
    if args.command in ('diagnose','import-diagnostics'):
        from divergence_diagnostics import cli
        return cli(args)
    if args.command == 'import-reference':
        if args.request is None or args.capture is None:
            parser.error('import-reference requires --request and --capture')
        from dtm_reference import import_reference, IncompleteReference
        try:
            doc = import_reference(args.request, args.capture, args.output, args.bounded_ticks)
        except (ValueError, OSError, KeyError) as error:
            report = {'schema': 'btt.reference-import.v1',
                      'status': 'incomplete_reference' if isinstance(error, (IncompleteReference, KeyError)) else 'invalid_case',
                      'detail': str(error)}
            args.output.mkdir(parents=True)
            (args.output / 'rejection.json').write_text(json.dumps(report, indent=2) + '\n')
            print(json.dumps(report))
            return 1
        print(json.dumps({'id': doc['id'], 'endpoint': doc['endpoint'], 'status': 'reference_qualified'}))
        return 0
    if args.command == 'prepare':
        if args.provenance is None or args.case is not None:
            parser.error('prepare requires --provenance and does not accept --case')
        from dtm_intake import prepare
        try:
            request = prepare(args.provenance, args.output, args.expected_time,
                              args.bounded_ticks, args.max_records, args.max_ticks, args.expect_failure)
        except (ValueError, OSError, KeyError) as error:
            parser.error(str(error))
        print(json.dumps({'id': request['id'], 'status': request['status'],
                          'request': str(args.output / 'capture-request.json')}))
        return 0
    if args.case_file is not None:
        if args.command != 'run' or args.case is not None or (args.executable is None and args.build_dir is None) or args.asset_root is None:
            parser.error('--case-file requires run, --executable, --asset-root, and no retained --case')
        if args.sanitize and args.build_dir is None:
            parser.error('--sanitize requires --build-dir; explicit executables retain their recorded variant')
        if args.executable is not None and args.build_dir is not None:
            parser.error('choose --build-dir or --executable')
        import subprocess, sys, time
        build_seconds=0.0
        if args.build_dir is not None:
            start=time.monotonic()
            command=[sys.executable,'-B',str(Path(__file__).with_name('build_skeleton.py')),'--out',str(args.build_dir)]
            if args.sanitize: command.append('--sanitize')
            built=subprocess.run(command,capture_output=True,text=True)
            build_seconds=time.monotonic()-start
            if built.returncode:
                args.output.mkdir(parents=True)
                (args.output/'build.log').write_text(built.stdout+built.stderr)
                result=validate(dict(schema='btt.result.v1',case_id=str(args.case_file),status='execution_failure',
                                     matched_prefix=0,first_failure=dict(tick=None,phase='build',field='execution',
                                     expected=None,actual=None,detail='Native build failed; see build.log'),
                                     provenance=[],limits=['No native comparison executed.']))
                (args.output/'comparison.json').write_text(json.dumps(dict(schema='btt.iteration-report.v1',result=result,
                                                                       timings={'build_seconds':build_seconds}),indent=2)+'\n')
                print(built.stdout+built.stderr)
                return 1
            args.executable=args.build_dir/'scene-start-probe'
        from dtm_native import execute_file
        from dtm_reference import IncompleteReference
        try:
            report = execute_file(args.case_file, args.executable, args.asset_root, args.output, args.cache_root)
            report['timings']['build_seconds']=build_seconds
            (args.output/'comparison.json').write_text(json.dumps(report,indent=2)+'\n')
        except (ValueError, OSError, KeyError) as error:
            result = validate({'schema': 'btt.result.v1', 'case_id': str(args.case_file),
                               'status': 'unsupported_native_path' if isinstance(error, UnsupportedNativeSetup) else
                               'incomplete_reference' if isinstance(error, IncompleteReference) else 'invalid_case',
                               'matched_prefix': 0, 'first_failure': {'tick': None, 'phase': 'preflight',
                               'field': 'case', 'expected': None, 'actual': None, 'detail': str(error)},
                               'provenance': [], 'limits': ['No native match established by failed preflight.']})
            args.output.mkdir(parents=True, exist_ok=True)
            reproduce = ['.venv/bin/python', '-B',
                         'research/target-test/native/validate_case.py', 'run',
                         '--case-file', str(args.case_file.resolve()),
                         '--executable', str(args.executable.resolve()),
                         '--asset-root', str(args.asset_root.resolve()),
                         '--output', str(args.output.resolve()) + '-retry']
            for role, path in [('case', args.case_file), ('native_executable', args.executable),
                               ('build_report', args.executable.parent/'build-report.json')]:
                if path.is_file():
                    result['provenance'].append(dict(role=role, path=str(path.resolve()),
                                                     sha256=digest(path)))
            report = dict(schema='btt.iteration-report.v1', result=result,
                          reproduce=reproduce, timings={'build_seconds': build_seconds})
            (args.output / 'comparison.json').write_text(json.dumps(report, indent=2) + '\n')
            print(json.dumps(result))
            return 1
        print(json.dumps(report['result']))
        return 0 if report['result']['status'].startswith('matched_') else 1
    if args.case is None:
        parser.error('export/run requires --case')
    if args.command == 'run' and (args.executable is None or args.asset_root is None):
        parser.error('run requires --executable and --asset-root')
    case = load_case(args.case)
    args.output.mkdir(parents=True)
    for name, document in [('case', case['document']), ('reference-core', case['reference'])]:
        (args.output / (name + '.json')).write_text(json.dumps(document, indent=2) + '\n')
    if args.command == 'export':
        print(f'Exported {args.case}; no native execution or new qualification')
        return 0
    report = execute(case, args.executable, args.asset_root)
    (args.output / 'native.jsonl').write_text(report.pop('native_stdout'))
    report['case'] = case['document']
    (args.output / 'comparison.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report['result']))
    return 0 if report['result']['status'] == 'matched_terminal' else 1


if __name__ == '__main__':
    raise SystemExit(main())
