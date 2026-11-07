#!/usr/bin/env python3
"""Validate a native route against Dolphin: the agent loop from a route to a
compared capture, with no human step.

  submit  predict the route natively, write it as a DTM, store and prepare it,
          and queue its capture (dtm-gameplay-v5, which the queue runs unattended)
  finish  wait for the capture, import it as a case and compare the native run

On a Linux host (a runtime under local/dolphin) the capture runs synchronously
on that runtime (scripts/capture_gameplay.py) from a generated boot, with no
queue, stored run or clock profile; `finish` then imports and compares.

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
from definitions import COURSES, FIGHTERS, course_on, setup_for
from dtm_intake import ROOT, canonical, prepare, prepare_generated, read_json, require
from dtm_reference import IncompleteReference, import_reference
import dtm_native

sys.path.insert(0, str(ROOT / 'research/target-test/scripts'))
import recording  # noqa: E402
import boot_movie  # noqa: E402
import capture_gameplay  # noqa: E402
import dolphin_linux  # noqa: E402

LOCAL = ROOT / 'research/target-test/local'
ROUTES = LOCAL / 'routes'
QUEUE = ROOT / 'research/target-test/scripts/dolphin_queue.py'
PROBE = 'dtm-gameplay-v5'
# Forces the stage for mismatch pairings; normal pairings keep v5's boot timing.
MISMATCH_PROBE = 'dtm-gameplay-v6'
ASSETS = LOCAL / 'extracted/files'


# Each pairing's canonical clock until a route needs another (native-plan.md#scope).
CANONICAL_CLOCK = 0x386D4380


def linux_host():
    return any(dolphin_linux.RUNTIMES.glob('*.json'))


def character_of(setup):
    """The registered fighter a setup belongs to, on its own course or forced onto another."""
    for name in FIGHTERS:
        own = setup_for(name)
        if all(own[key] == setup[key] for key in ('selection', 'fighter', 'costume', 'port')):
            return name
    raise ValueError(f'unregistered setup {setup}')


def trial(name):
    return f'{name}-reference-01'


def queue(*arguments):
    return subprocess.run([sys.executable, '-B', str(QUEUE), *arguments], cwd=ROOT,
                          capture_output=True, text=True)


def course_of(setup):
    """A setup's course name when it is a mismatch pairing, else None."""
    for name in FIGHTERS:
        own = setup_for(name)
        if all(own[key] == setup[key] for key in ('selection', 'fighter', 'costume', 'port')):
            return None if own['stage'] == setup['stage'] else course_on(setup['stage']).name
    raise ValueError(f'unregistered setup {setup}')


def capture(name, movie_bytes, endpoint, course, requester, record, character=None):
    """Store a movie as a run, prepare its request and queue the capture. A
    mismatch pairing's request (v3) names its forced stage and needs the v6 runner.
    On a Linux host the request is v4 and the capture runs here and now."""
    folder = ROUTES / name
    movie = folder / f'{name}.dtm'
    movie.write_bytes(movie_bytes)
    if linux_host():
        request_dir = LOCAL / 'phase3' / name
        request = prepare_generated(movie, character, name, request_dir, course=course, **endpoint)
        result = capture_gameplay.capture(request_dir / 'capture-request.json', trial(name))
        record.update(name=name, platform='linux', endpoint=request['endpoint'], request_id=request['id'],
                      trial=trial(name), probe=capture_gameplay.RUNNER_VERSION, setup=request['expected_setup'],
                      movie=canonical(movie), request=canonical(request_dir / 'capture-request.json'),
                      result=canonical(result))
        (folder / 'capture.json').write_text(json.dumps(record, indent=2) + '\n')
        return record
    stored = recording.store(movie, name)
    request_dir = LOCAL / 'phase3' / name
    request = prepare(stored['provenance'], request_dir, course=course, **endpoint)
    probe = MISMATCH_PROBE if course else PROBE
    job = queue('submit', '--probe', probe, '--trial', trial(name),
                '--parameters', json.dumps({'CaseName': name}), '--requester', requester)
    require(job.returncode == 0, f'queue submit failed: {job.stderr.strip()}')
    record.update(name=name, endpoint=request['endpoint'], request_id=request['id'], trial=trial(name),
                  probe=probe, setup=request['expected_setup'], movie=stored['movie'],
                  provenance=stored['provenance'], request=canonical(request_dir / 'capture-request.json'))
    (folder / 'capture.json').write_text(json.dumps(record, indent=2) + '\n')
    return record


def submit(case, route_path, name, build_dir, requester, tail_ticks=300):
    recording.slug(name)
    folder = ROUTES / name
    require(not folder.exists(), f'route {name} already exists; choose a fresh name')
    origin = R.Origin(case)
    route = R.load_route(route_path, origin)
    with R.RouteSession(Path(build_dir) / 'scene-start-probe', ASSETS, origin) as session:
        prediction = session.run(route, full=False)
    if prediction.stop_reason == 'completed':
        cs = prediction.centiseconds
        endpoint = {'expected_time': f'{cs // 100}.{cs % 100:02d}'}
    elif prediction.stop_reason == 'failed':
        endpoint = {'expect_failure': True}
    else:
        endpoint = {'bounded_ticks': prediction.ticks}
    folder.mkdir(parents=True)
    (folder / 'route.json').write_text(json.dumps(route.to_json()) + '\n')
    return capture(name, origin.movie_for(route, tail_ticks), endpoint, course_of(origin.setup), requester,
                   {'schema': 'btt.route-capture.v1', 'origin': origin.id, 'origin_case': canonical(case),
                    'route_sha256': route.sha256(), 'prediction': R.summary(prediction)},
                   character_of(origin.setup))


def calibrate(character, course, name, requester, ticks=240):
    """A pairing's neutral start: the character's own qualified recording
    through its last menu release, then neutral input, with the stage forced for
    a mismatch pairing. Its case is a start state that carries no route, so a
    search from it derives its route from scratch (route.calibrated_cases), and
    its native comparison is the pairing's first parity check."""
    recording.slug(name)
    require(course in COURSES, f'unregistered course {course}')
    mismatch = setup_for(character, course) != setup_for(character)
    folder = ROUTES / name
    require(not folder.exists(), f'route {name} already exists; choose a fresh name')
    if linux_host():
        # The generated boot needs no origin: neutral input after it covers
        # the course load and `ticks` ticks.
        game_md5 = boot_movie.md5_of(dolphin_linux.iso())
        movie = boot_movie.movie(boot_movie.boot(held_a=character == 'sheik', tail=3000 + 2 * ticks),
                                 game_md5, CANONICAL_CLOCK)
        folder.mkdir(parents=True)
        return capture(name, movie, {'bounded_ticks': ticks}, course if mismatch else None, requester,
                       {'schema': 'btt.route-capture.v1', 'calibration': True, 'origin': None,
                        'clock': CANONICAL_CLOCK, 'prediction': None}, character)
    own = R.origin_for(setup_for(character))
    # Through the poll group after the last menu release, which storage and
    # preparation require to match the boot.
    prefix = recording.boot_prefix_records(recording.boot_for(own.movie).read_bytes()) + recording.PORTS
    folder.mkdir(parents=True)
    return capture(name, own.calibration_movie(prefix, ticks), {'bounded_ticks': ticks},
                   course if mismatch else None, requester,
                   {'schema': 'btt.route-capture.v1', 'calibration': True, 'origin': own.id,
                    'origin_case': canonical(own.case_path), 'prediction': None})


def input_alignment(record, case_file):
    """Whether the capture consumed the route's own pads. Poll-clock jitter can
    move a tick onto its neighbour's group; the case still records what Dolphin
    did, but then it is not the route the prediction ran."""
    route_path = ROUTES / record['name'] / 'route.json'
    if not route_path.is_file():
        return {'status': 'no_route'}
    origin = R.Origin(ROOT / record['origin_case'])
    route = R.load_route(route_path, origin)
    case = json.loads(case_file.read_text())
    movie = (ROOT / record['movie']).read_bytes() if 'movie' in record else None
    consumed = [row['sources'][0]['movie_indices'][0] for row in case['input']['consumption']]
    if movie is None:
        return {'status': 'no_movie'}
    for tick, (index, pad) in enumerate(zip(consumed, route.pads), 1):
        if movie[R.HEADER + 8 * index:R.HEADER + 8 * index + 8] != pad.record:
            return {'status': 'shifted', 'first_tick': tick, 'ticks': len(route.pads)}
    return {'status': 'aligned', 'ticks': min(len(consumed), len(route.pads))}


def finish(name, build_dir, timeout=None):
    folder = ROUTES / name
    record = json.loads((folder / 'capture.json').read_text())
    require(not (folder / 'validation.json').exists(), f'route {name} is already validated')
    if record.get('platform') == 'linux':
        observed = read_json(ROOT / record['result'])
        result = {'schema': 'btt.route-validation.v1', 'name': name, 'prediction': record['prediction'],
                  'capture_status': observed['status'], 'capture_error': observed.get('error')}
        returncode = 0 if observed['status'] == 'observed' else 1
    else:
        wait = queue('wait', record['trial'], *(['--timeout', str(timeout)] if timeout else []))
        job = json.loads(wait.stdout) if wait.stdout.strip() else {}
        result = {'schema': 'btt.route-validation.v1', 'name': name, 'prediction': record['prediction'],
                  'queue_exit': wait.returncode, 'job': job}
        returncode = wait.returncode
    if returncode == 0:
        capture = ROOT / record['result'] if 'result' in record else LOCAL / 'captures' / record['trial'] / 'result.json'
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
            result['input_alignment'] = input_alignment(record, case_dir / 'case.json')
            if compared['status'] in ('matched_interval', 'matched_terminal'):
                # A matched run needs only its comparison; the stream is for diagnosis.
                (output / 'native.jsonl').unlink()
            result.update(status=compared['status'], matched_prefix=compared['matched_prefix'],
                          first_failure=compared['first_failure'],
                          case_file=canonical(case_dir / 'case.json'),
                          comparison=str(output / 'comparison.json'))
    else:
        result['status'] = {1: 'capture_failed', 2: 'capture_held', 3: 'timeout', 4: 'cancelled'}.get(
            returncode, 'queue_error')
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
    new.add_argument('--requester', default='agent', help='agent name recorded on the queue job')
    new.add_argument('--tail-ticks', type=int, default=300)
    calibration = commands.add_parser('calibrate')
    calibration.add_argument('--character', required=True)
    calibration.add_argument('--course', required=True, help="a registered course, e.g. 'pichu-targets'")
    calibration.add_argument('--name', required=True)
    calibration.add_argument('--requester', default='agent')
    calibration.add_argument('--ticks', type=int, default=240)
    done = commands.add_parser('finish')
    done.add_argument('--name', required=True)
    done.add_argument('--build-dir', type=Path, required=True)
    done.add_argument('--timeout', type=int)
    args = parser.parse_args()
    try:
        if args.command == 'submit':
            value = submit(args.case, args.route, args.name, args.build_dir, args.requester, args.tail_ticks)
        elif args.command == 'calibrate':
            value = calibrate(args.character, args.course, args.name, args.requester, args.ticks)
        else:
            value = finish(args.name, args.build_dir, args.timeout)
    except (ValueError, R.RouteExecutionError) as error:
        parser.exit(1, str(error) + '\n')
    print(json.dumps(value, indent=2))


if __name__ == '__main__':
    main()
