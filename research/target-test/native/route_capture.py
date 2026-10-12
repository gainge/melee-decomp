#!/usr/bin/env python3
"""Validate a native route against Dolphin: the agent loop from a route to a
compared capture, with no human step.

  submit  predict the route natively, write it as a DTM, store and prepare it,
          and queue its capture (dtm-gameplay-v5, which the queue runs unattended)
  finish  wait for the capture, import it as a case and compare the native run

The native prediction chooses the requested endpoint: a completion requests its
completion time, a failure the failure outcome, and a route still live at its
last tick a bounded reference through that tick. The capture runner stops at
the first original outcome either way. Everything lands under local/: the route, its movie and
prediction in local/routes/<name>/, the stored run in local/recordings/runs/,
the request in local/phase3/<name>/ and the case in local/phase5/<name>-case/.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import route as R
from dtm_intake import ROOT, canonical, prepare, require
from dtm_reference import IncompleteReference, import_reference
import dtm_native

sys.path.insert(0, str(ROOT / 'research/target-test/scripts'))
import recording  # noqa: E402

LOCAL = ROOT / 'research/target-test/local'
ROUTES = LOCAL / 'routes'
QUEUE = ROOT / 'research/target-test/scripts/dolphin_queue.py'
PROBE = 'dtm-gameplay-v5'
ASSETS = LOCAL / 'extracted/files'


def trial(name):
    return f'{name}-reference-01'


def queue(*arguments):
    return subprocess.run([sys.executable, '-B', str(QUEUE), *arguments], cwd=ROOT,
                          capture_output=True, text=True)


def submit(case, route_path, name, build_dir, requester, tail_ticks=300):
    recording.slug(name)
    folder = ROUTES / name
    require(not folder.exists(), f'route {name} already exists; choose a fresh name')
    origin = R.Origin(case)
    route = R.load_route(route_path, origin)
    with R.RouteSession(Path(build_dir) / 'scene-start-probe', ASSETS, origin) as session:
        prediction = session.run(route, full=False)
    folder.mkdir(parents=True)
    (folder / 'route.json').write_text(json.dumps(route.to_json()) + '\n')
    movie = folder / f'{name}.dtm'
    movie.write_bytes(origin.movie_for(route, tail_ticks))
    stored = recording.store(movie, name)
    request_dir = LOCAL / 'phase3' / name
    if prediction.stop_reason == 'completed':
        cs = prediction.centiseconds
        request = prepare(stored['provenance'], request_dir, expected_time=f'{cs // 100}.{cs % 100:02d}')
    elif prediction.stop_reason == 'failed':
        request = prepare(stored['provenance'], request_dir, expect_failure=True)
    else:
        request = prepare(stored['provenance'], request_dir, bounded_ticks=prediction.ticks)
    job = queue('submit', '--probe', PROBE, '--trial', trial(name),
                '--parameters', json.dumps({'CaseName': name}), '--requester', requester)
    require(job.returncode == 0, f'queue submit failed: {job.stderr.strip()}')
    record = {'schema': 'btt.route-capture.v1', 'name': name, 'origin': origin.id,
              'origin_case': canonical(case), 'route_sha256': route.sha256(),
              'prediction': R.summary(prediction), 'endpoint': request['endpoint'],
              'request_id': request['id'], 'trial': trial(name),
              'movie': stored['movie'], 'provenance': stored['provenance'],
              'request': canonical(request_dir / 'capture-request.json')}
    (folder / 'capture.json').write_text(json.dumps(record, indent=2) + '\n')
    return record


def finish(name, build_dir, timeout=None):
    folder = ROUTES / name
    record = json.loads((folder / 'capture.json').read_text())
    require(not (folder / 'validation.json').exists(), f'route {name} is already validated')
    wait = queue('wait', record['trial'], *(['--timeout', str(timeout)] if timeout else []))
    job = json.loads(wait.stdout) if wait.stdout.strip() else {}
    result = {'schema': 'btt.route-validation.v1', 'name': name, 'prediction': record['prediction'],
              'queue_exit': wait.returncode, 'job': job}
    if wait.returncode == 0:
        capture = LOCAL / 'captures' / record['trial'] / 'result.json'
        case_dir = LOCAL / 'phase5' / f'{name}-case'
        try:
            # An earlier finish may have imported it; every run re-verifies a
            # case against its capture and request.
            if not case_dir.exists():
                import_reference(ROOT / record['request'], capture, case_dir)
        except (IncompleteReference, ValueError) as error:
            result.update(status='reference_rejected', error=str(error))
        else:
            runs = Path(build_dir).parent / 'route-validations'
            output = next(runs / f'{name}-{n:02d}' for n in range(1, 100) if not (runs / f'{name}-{n:02d}').exists())
            report = dtm_native.execute_file(case_dir / 'case.json', Path(build_dir) / 'scene-start-probe',
                                             ASSETS, output)
            compared = report['result']
            result.update(status=compared['status'], matched_prefix=compared['matched_prefix'],
                          first_failure=compared['first_failure'],
                          case_file=canonical(case_dir / 'case.json'),
                          comparison=str(output / 'comparison.json'))
    else:
        result['status'] = {1: 'capture_failed', 2: 'capture_held', 3: 'timeout', 4: 'cancelled'}.get(
            wait.returncode, 'queue_error')
    if result['status'] not in ('timeout', 'capture_held'):
        (folder / 'validation.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    new = commands.add_parser('submit')
    new.add_argument('--case', type=Path, required=True, help='origin case (same pairing and boot)')
    new.add_argument('--route', type=Path, required=True)
    new.add_argument('--name', required=True, help='fresh run name: lowercase, digits, hyphens')
    new.add_argument('--build-dir', type=Path, required=True)
    new.add_argument('--requester', required=True, help='agent name recorded on the queue job')
    new.add_argument('--tail-ticks', type=int, default=300)
    done = commands.add_parser('finish')
    done.add_argument('--name', required=True)
    done.add_argument('--build-dir', type=Path, required=True)
    done.add_argument('--timeout', type=int)
    args = parser.parse_args()
    try:
        if args.command == 'submit':
            value = submit(args.case, args.route, args.name, args.build_dir, args.requester, args.tail_ticks)
        else:
            value = finish(args.name, args.build_dir, args.timeout)
    except (ValueError, R.RouteExecutionError) as error:
        parser.exit(1, str(error) + '\n')
    print(json.dumps(value, indent=2))


if __name__ == '__main__':
    main()
