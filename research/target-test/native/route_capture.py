#!/usr/bin/env python3
"""Validate a native route against Dolphin: the agent loop from a route to a
compared capture, with no human step.

  submit     predict the route natively, write it as a DTM after the generated
             boot, prepare its request and capture it on this host's runtime
             (scripts/capture_gameplay.py)
  calibrate  capture a pairing's neutral start (no route), its first parity check
  finish     import the capture as a case and compare the native run

The native prediction chooses the requested endpoint: a completion requests its
completion time, a failure the failure outcome, and a route still live at its
last tick a bounded reference through that tick. The capture runner stops at
the first original outcome either way. Everything lands under local/: the route,
its movie and prediction in local/routes/<name>/, the request in
local/phase3/<name>/, the capture in local/captures/<name>-reference-01/ and the
case in local/phase5/<name>-case/.
"""
import argparse
import json
from pathlib import Path
import sys

import rng_steer
import route as R
from definitions import COURSES, FIGHTERS, forced_course, resolve_setup
from dtm_intake import MODES, ROOT, canonical, prepare_generated, read_json, require, slug
from dtm_reference import IncompleteReference, import_reference, inspect_capture
import dtm_native
import tidy

sys.path.insert(0, str(ROOT / 'research/target-test/scripts'))
import boot_movie  # noqa: E402
import capture_gameplay  # noqa: E402
import dolphin_linux  # noqa: E402

LOCAL = ROOT / 'research/target-test/local'
ROUTES = LOCAL / 'routes'
ASSETS = LOCAL / 'extracted/files'


# Each pairing's canonical clock until a route needs another (native-plan.md#scope).
CANONICAL_CLOCK = 0x386D4380


def character_of(setup):
    """The registered fighter a setup belongs to, on its own course or forced onto another."""
    return resolve_setup(setup)[0].name


def trial(name):
    return f'{name}-reference-01'


def course_of(setup):
    """A setup's course name when it is a mismatch pairing, else None."""
    fighter, course = resolve_setup(setup)
    return course.name if forced_course(fighter.name, course.name) else None


def capture(name, movie_bytes, endpoint, course, record, character, ibg=False, rng_codes=False, rng_seed=None, rules=None, cstick=False):
    """Prepare a request for a movie (on `course` for a mismatch pairing) and
    capture it here and now."""
    folder = ROUTES / name
    movie = folder / f'{name}.dtm'
    movie.write_bytes(movie_bytes)
    request_dir = LOCAL / 'phase3' / name
    request = prepare_generated(movie, character, name, request_dir, course=course, ibg=ibg, rng_codes=rng_codes, rng_seed=rng_seed, rules=rules, cstick=cstick, **endpoint)
    result = capture_gameplay.capture(request_dir / 'capture-request.json', trial(name))
    record.update({mode: True for mode, on in (('ibg', ibg), ('cstick', cstick), ('rng_codes', rng_codes)) if on})
    if rng_seed is not None:
        record['rng_seed'] = rng_seed
    if ibg or cstick or rng_codes:
        if record.get('calibration'):
            repeat = capture_gameplay.capture(request_dir / 'capture-request.json', f'{name}-reference-02')
            record['repeat_result'] = canonical(repeat)
    record.update(name=name, endpoint=request['endpoint'], request_id=request['id'],
                  trial=trial(name), probe=capture_gameplay.RUNNER_VERSION, setup=request['expected_setup'],
                  movie=canonical(movie), request=canonical(request_dir / 'capture-request.json'),
                  result=canonical(result))
    tidy.publish(folder / 'capture.json', json.dumps(record, indent=2) + '\n')
    return record


def submit(case, route_path, name, build_dir, tail_ticks=300):
    slug(name)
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
    return capture(name, origin.movie_for(route, tail_ticks), endpoint, course_of(origin.setup),
                   {'schema': 'btt.route-capture.v1', 'origin': origin.id, 'origin_case': canonical(case),
                    'route_sha256': route.sha256(), 'prediction': R.summary(prediction)},
                   character_of(origin.setup), ibg=origin.ibg, rng_codes=origin.rng_codes,
                   rng_seed=origin.seed if origin.seed_set else None, rules=origin.rules, cstick=origin.cstick)


def calibrate(character, course, name, ticks=240, ibg=False, rng_codes=None, rng_seed=None, cstick=False):
    """A pairing's neutral start: the generated boot, then neutral input that
    covers the course load and `ticks` ticks, with the stage forced for a
    mismatch pairing. Its case is a start state that carries no route, so a
    search from it derives its route from scratch (route.calibrated_cases), and
    its native comparison is the pairing's first parity check. A fighter with a
    steered RNG code boots with it unless `rng_codes` is False (rng_steer.default).
    With `rng_seed` the match starts from that RNG seed, set by code, in place of the
    boot's: for a route whose rolls need it. No search is offered such a case
    (route.calibrated_cases)."""
    slug(name)
    rng_codes = rng_steer.default(character) if rng_codes is None else rng_codes
    require(character in FIGHTERS, f'unregistered fighter {character}')
    require(course in COURSES, f'unregistered course {course}')
    mismatch = forced_course(character, course) is not None
    folder = ROUTES / name
    require(not folder.exists(), f'route {name} already exists; choose a fresh name')
    game_md5 = boot_movie.md5_of(dolphin_linux.iso())
    movie = boot_movie.movie(boot_movie.boot(held_a=character == 'sheik', tail=3000 + 2 * ticks),
                             game_md5, CANONICAL_CLOCK)
    folder.mkdir(parents=True)
    return capture(name, movie, {'bounded_ticks': ticks}, course if mismatch else None,
                   {'schema': 'btt.route-capture.v1', 'calibration': True, 'origin': None,
                    'clock': CANONICAL_CLOCK, 'prediction': None}, character, ibg=ibg, rng_codes=rng_codes, rng_seed=rng_seed, cstick=cstick)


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
    movie = (ROOT / record['movie']).read_bytes()
    consumed = [row['sources'][0]['movie_indices'][0] for row in case['input']['consumption']]
    for tick, (index, pad) in enumerate(zip(consumed, route.pads), 1):
        if movie[R.HEADER + 8 * index:R.HEADER + 8 * index + 8] != pad.record:
            return {'status': 'shifted', 'first_tick': tick, 'ticks': len(route.pads)}
    return {'status': 'aligned', 'ticks': min(len(consumed), len(route.pads))}


def finish(name, build_dir):
    folder = ROUTES / name
    record = json.loads((folder / 'capture.json').read_text())
    require(not (folder / 'validation.json').exists(), f'route {name} is already validated')
    observed = read_json(ROOT / record['result'])
    result = {'schema': 'btt.route-validation.v1', 'name': name, 'prediction': record['prediction'],
              'capture_status': observed['status'], 'capture_error': observed.get('error')}
    if observed['status'] != 'observed':
        result['status'] = 'capture_failed'
        tidy.publish(folder / 'validation.json', json.dumps(result, indent=2) + '\n')
        return result
    case_dir = LOCAL / 'phase5' / f'{name}-case'
    try:
        # An earlier finish may have imported it; every run re-verifies a
        # case against its capture and request.
        request = read_json(ROOT / record['request'])
        modes = tuple(request.get(mode, False) for mode in MODES)
        require(modes == tuple(record.get(mode, False) for mode in MODES) and request.get('rng_seed') == record.get('rng_seed'),
                'capture record and request disagree on IBG, the C-stick, steered RNG or the seed')
        if any(modes) and record.get('calibration'):
            repeat = ROOT / record.get('repeat_result', '')
            require(repeat.is_file() and not repeat.samefile(ROOT / record['result']),
                    'a calibration with a mode code needs a second cold boot')
            _, repeated, *_ = inspect_capture(ROOT / record['request'], repeat)
            require(repeated['before_course_setup']['rng'] == observed['before_course_setup']['rng'],
                    'the calibration cold boots produced different seeds')
        if record.get('origin_case'):
            source = R.Origin(ROOT / record['origin_case'])
            # (A chosen seed is written after that boundary, by the request's code.)
            seed = request['rng_seed'] if source.seed_set else int(observed['before_course_setup']['rng'], 16)
            require((source.ibg, source.cstick, source.rng_codes) == modes and source.rules == rng_steer.rules_in(request['gecko']) and source.seed_set == ('rng_seed' in request) and source.seed == seed,
                    'captured mode or boot seed differs from route origin')
            require(all(observed['startup'][key] == value for key, value in source.startup.items())
                    and bytes.fromhex(observed['startup']['origin']) == source.pad_origin,
                    'captured controller startup differs from route origin')
        if not case_dir.exists():
            import_reference(ROOT / record['request'], ROOT / record['result'], case_dir)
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
    tidy.publish(folder / 'validation.json', json.dumps(result, indent=2) + '\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    new = commands.add_parser('submit')
    new.add_argument('--case', type=Path, required=True, help='origin case (same pairing and boot)')
    new.add_argument('--route', type=Path, required=True)
    new.add_argument('--name', required=True, help='fresh run name: lowercase, digits, hyphens')
    new.add_argument('--build-dir', type=Path, required=True)
    new.add_argument('--tail-ticks', type=int, default=300)
    calibration = commands.add_parser('calibrate')
    calibration.add_argument('--character', required=True)
    calibration.add_argument('--course', required=True, help="a registered course, e.g. 'pichu-targets'")
    calibration.add_argument('--name', required=True)
    calibration.add_argument('--ibg', action='store_true', help='boot with Invincibility Bypass Glitch enabled')
    calibration.add_argument('--cstick', action='store_true', help='boot with the C-stick let through, which single-player modes otherwise zero')
    calibration.add_argument('--no-rng-codes', dest='rng_codes', action='store_const', const=False,
                             help="boot without the character's steered RNG code, which one that has it gets (rng_steer.py)")
    calibration.add_argument('--seed', dest='rng_seed', type=lambda text: int(text, 0),
                             help='start the match from this RNG seed, set by code (0x... or decimal), for a route whose rolls need it')
    calibration.add_argument('--ticks', type=int, default=240)
    done = commands.add_parser('finish')
    done.add_argument('--name', required=True)
    done.add_argument('--build-dir', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == 'submit':
            value = submit(args.case, args.route, args.name, args.build_dir, args.tail_ticks)
        elif args.command == 'calibrate':
            value = calibrate(args.character, args.course, args.name, args.ticks, ibg=args.ibg, rng_codes=args.rng_codes, rng_seed=args.rng_seed, cstick=args.cstick)
        else:
            value = finish(args.name, args.build_dir)
    except (ValueError, R.RouteExecutionError) as error:
        parser.exit(1, str(error) + '\n')
    print(json.dumps(value, indent=2))


if __name__ == '__main__':
    main()
