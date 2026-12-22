#!/usr/bin/env python3
"""DTM conversions: a user's recording of a Target Test run becomes a verified
Lua InputSaver table.

A conversion is a Lua export whose route comes from a user's movie
(dtm_convert.py) and whose expected endpoint is the completion time the user
claims. The pairing's canonical boot replays the recorded inputs with the
pairing codes, the origin's seed code (lua-exports.md#rng-seed) and any
registered extras (extra_codes.py). Dolphin tries
candidate gameplay starts until one completes at exactly the claimed time,
then an independent replay must reach it too. The native engine models none of
the extras, so this is never native or capture evidence: its reference kind is
'claimed_dolphin' (lua-exports.md#conversions).

Jobs live under local/conversions/ and run on the Lua export worker
(lua_export.worker), one emulator job at a time.
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path
import re
import signal
import sys
import time

import lua_export as E
from lua_export import L, R, V, I, X, sha, canonical, write_json, update
import dtm_convert as C
from definitions import COURSES, FIGHTERS
from dtm_intake import read_json, locate, require
from trace_core import reference_core

ROOT = E.CONVERSIONS
MAX_CANDIDATES = 8
# Candidate passes run a little past the claimed completion so a start a few
# ticks off still completes, and its time says which way to move.
OVERRUN = 30
REQUEST_KEYS = {'dtm', 'fighter', 'course', 'time', 'extras', 'overrides'}
OVERRIDE_KEYS = {'port', 'rate', 'start', 'start_window', 'origin'}
DEFAULT_EXTRAS = ('ucf',)
LABEL = re.compile(r'^[\w .,()+\-]{1,80}$')


def uploads(root=ROOT):
    return Path(root) / 'uploads'


def upload(data, root=ROOT):
    """Store a movie by content once it parses; its sha256 and analysis."""
    parsed = C.parse(data)
    folder = uploads(root)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'{parsed["sha256"]}.dtm'
    if not path.exists():
        staged = folder / f'.{parsed["sha256"]}.{time.time_ns()}'
        staged.write_bytes(data)
        staged.rename(path)
    analysis = C.analyze_safely(parsed)
    return {'sha256': parsed['sha256'], 'bytes': len(data), 'analysis': analysis}


def movie_bytes(digest, root=ROOT):
    require(re.fullmatch(r'[0-9a-f]{64}', digest or ''), 'invalid movie id')
    path = uploads(root) / f'{digest}.dtm'
    if not path.is_file():
        raise FileNotFoundError('unknown movie; upload it again')
    data = path.read_bytes()
    require(sha(data) == digest, 'stored movie changed')
    return data


def origin_paths(setup):
    """The pairing's start states in route.origin_for order."""
    return R.origin_cases(setup) + R.calibrated_cases(setup)


def options():
    """What the form offers: pairings with a start state, and registered extras."""
    pairings, seen = [], set()
    for path in R.origin_cases() + R.calibrated_cases():
        try:
            case = json.loads(Path(path).read_text())
            pairing = V.pairing_of_setup(case['origin']['setup'])
        except (OSError, ValueError, KeyError):
            continue
        if pairing not in seen:
            seen.add(pairing)
            pairings.append({'fighter': pairing[0], 'course': pairing[1], 'origin': case['id']})
    pairings.sort(key=lambda p: (p['fighter'], p['course']))
    return {'pairings': pairings, 'extras': [{'id': key, 'name': X.registered(key)['name'],
                                              'default': key in DEFAULT_EXTRAS} for key in X.REGISTRY],
            'max_upload_bytes': C.MAX_BYTES}


def normalize(request):
    """The canonical conversion request; ids and values only, never paths."""
    require(isinstance(request, dict) and set(request) <= REQUEST_KEYS and
            {'dtm', 'fighter', 'course', 'time'} <= set(request), 'invalid conversion request')
    require(isinstance(request['time'], str) and len(request['time']) <= 12, 'invalid time')
    fighter, course = request['fighter'], request['course']
    require(fighter in FIGHTERS and course in COURSES, 'unknown fighter or course')
    extras = X.normalize(request.get('extras') or [])
    overrides = request.get('overrides') or {}
    require(isinstance(overrides, dict) and set(overrides) <= OVERRIDE_KEYS, 'invalid overrides')
    clean = {}
    for key in ('port', 'rate', 'start'):
        if overrides.get(key) is not None:
            require(type(overrides[key]) is int and 0 <= overrides[key] < 10**6, f'invalid {key} override')
            clean[key] = overrides[key]
    if overrides.get('start_window') is not None:
        window = overrides['start_window']
        require(isinstance(window, list) and len(window) == 2 and all(type(v) is int for v in window),
                'invalid start window override')
        clean['start_window'] = window
    if overrides.get('origin'):
        require(isinstance(overrides['origin'], str) and len(overrides['origin']) <= 200, 'invalid origin override')
        clean['origin'] = overrides['origin']
    return {'dtm': request['dtm'], 'fighter': fighter, 'course': course,
            'time': f'{I.centiseconds(request["time"]) / 100:.2f}', 'extras': extras, 'overrides': clean}


def origin_timing(case_path):
    """The first tick the fighter reads input and the first tick the match
    timer shows a frame, from the origin case's own capture."""
    case = json.loads(Path(case_path).read_text())
    entry = next(a for a in case['artifacts'] if a['role'] == 'boundary_observations')
    rows = [(row['tick'], reference_core(row)) for row in read_json(locate(entry['path']))['samples']]
    enabled = next(t for t, core in rows if not core['input_disabled'])
    timed = next(t for t, core in rows if core['match_frames'] == 1)
    return enabled, timed


def plan(request, data, origin, case_path):
    """What a conversion will try: detected layout, claimed endpoint and the
    gameplay starts to try in order."""
    overrides = request['overrides']
    parsed = C.parse(data)
    analysis = C.analyze(parsed, overrides.get('port'), overrides.get('rate'))
    enabled, timed = origin_timing(case_path)
    claimed = C.claim(request['time'], timed, R.MAX_TICKS)
    expected = {k: v for k, v in claimed.items() if k != 'centiseconds'} | {
        'fighter': origin.setup['fighter'], 'stage': origin.setup['stage']}
    starts = C.candidates(analysis, enabled, overrides)
    warnings = list(analysis['warnings'])
    best = starts[0]
    if C.uses_cstick(analysis, best, expected['scene_ticks'], enabled) and 'cstick' not in request['extras']:
        warnings.append('the C-stick moves during gameplay but C-Stick in 1P is not enabled')
    return parsed, analysis, {'enabled_tick': enabled, 'first_timed_tick': timed, 'expected': expected,
                              'starts': starts, 'warnings': warnings}


def prepare(request, root=ROOT, start=True, retry=False, label=None):
    request = normalize(request)
    root = Path(root).resolve()
    executed = E.sources(__file__)
    if {name: sha(content) for name, content in executed.items()} != LOADED_SOURCES:
        raise ValueError('Conversion code changed during preparation; submit again to use the current version')
    data = movie_bytes(request['dtm'], root)
    fighter, course = request['fighter'], request['course']
    setup = I.setup_for(fighter, course)
    identity = {'integration': E.CONVERT_INTEGRATION, 'dtm': request['dtm'], 'request': request,
                'sources': {name: sha(content) for name, content in executed.items()},
                'pairing': [fighter, course], 'setup': setup}
    files = {'upload.dtm': data, 'request.json': canonical(request)}
    error = None
    try:
        found = origin_paths(setup)
        if request['overrides'].get('origin'):
            found = [V.origin_case(request['overrides']['origin'])]
        require(found, f'no start state is qualified for {fighter} on {course}; calibrate the pairing first')
        case_data = Path(found[0]).read_bytes()
        origin, case, origin_files = E.snapshot_origin(case_data)
        require(origin.setup == setup, 'origin override belongs to another pairing')
        require(not origin.ibg and not origin.rng_codes, 'DTM conversions require a standard origin')
        initialization = case['origin']['initialization']
        require(not set(initialization) - {'seed', 'seed_phase', 'recipe', 'clock'},
                'origin has unregistered initialization overrides')
        _, analysis, search = plan(request, data, origin, found[0])
        installed, manifest = L.runtime()
        identity.update(origin=sha(case_data), runtime=manifest['identity'], clock=origin.clock,
                        codes=E.playback_codes(origin, request['extras']),
                        game=next(a['sha256'] for a in case['artifacts'] if a['role'] == 'game'),
                        reference={'kind': 'claimed_dolphin', 'endpoint': search['expected']})
        files.update(origin_files)
        files['origin-original.json'] = case_data
        files['origin.json'] = canonical(case)
        files['runtime.json'] = canonical(manifest)
        files['analysis.json'] = canonical(analysis)
        files['plan.json'] = canonical(search)
    except (OSError, ValueError, KeyError, StopIteration) as exc:
        error = f'{type(exc).__name__}: {exc}'
        identity['unavailable'] = error
    fields = {'request': request, 'dtm_sha256': request['dtm']}
    if label and LABEL.fullmatch(label):
        fields['label'] = label
    if not error:
        fields['warnings'] = search['warnings']
    return E.enqueue(root, identity, files, executed, error, start, retry, **fields)


def execute(folder):
    identity, installed = E.load_checked(folder, LOADED_SOURCES, __file__)
    origin = R.Origin(folder / 'origin.json')
    data = (folder / 'upload.dtm').read_bytes()
    require(sha(data) == identity['dtm'], 'movie snapshot changed')
    parsed, analysis, search = plan(identity['request'], data, origin, folder / 'origin.json')
    expected = identity['reference']['endpoint']
    require(search['expected'] == expected, 'conversion plan changed since preparation')
    write_json(folder / 'expected.json', {'kind': 'claimed_dolphin', 'endpoint': expected})
    codes = [(c['name'], c['lines']) for c in identity['codes']]
    update(folder, 'preparing', 'Calibrating Lua Dolphin')
    cal = E.calibrate(folder, origin, codes, identity, installed)
    horizon = expected['scene_ticks']
    budget = min(horizon + OVERRUN, R.MAX_TICKS)
    pending, tried, schedule, match = list(search['starts']), [], None, None
    while pending and len(tried) < MAX_CANDIDATES:
        start = pending.pop(0)
        if any(row['start'] == start for row in tried):
            continue
        available = (analysis['groups'] - start) // analysis['rate']
        try:
            require(available >= horizon, 'the movie ends before the claimed completion')
            pads, transforms = C.route_pads(parsed, analysis, origin, start, min(budget, available),
                                            search['enabled_tick'])
        except ValueError as exc:
            tried.append({'start': start, 'skipped': str(exc)})
            continue
        source, name, schedule = E.source_pass(
            folder, origin, pads, len(pads), codes, identity, cal, label=f'start-{start}', schedule=schedule,
            message=f'Trying gameplay start {start} ({len(tried) + 1}/{MAX_CANDIDATES})')
        observed = E.endpoint(source)
        tried.append({'start': start, 'trial': name, 'endpoint': observed})
        write_json(folder / 'candidates.json', tried)
        if E.compare(expected, observed)['matched']:
            match = (start, pads[:horizon], transforms, source, name)
            break
        if observed['outcome'] == 6 and not observed['remaining_slots']:
            # Finishing d frames late means the inputs run d ticks early.
            step = start + (observed['match_frames'] - expected['match_frames']) * analysis['rate']
            pending = [step] + [s for s in pending if s != step]
    write_json(folder / 'candidates.json', tried)
    if match is None:
        raise ValueError('no gameplay start reached the claimed time; tried ' + '; '.join(
            f"{row['start']}: {row.get('skipped') or describe(row['endpoint'])}" for row in tried))
    start, pads, transforms, source, name = match
    route = R.Route(origin.id, tuple(pads))
    write_json(folder / 'route.json', route.to_json())
    write_json(folder / 'transforms.json', transforms)
    write_json(folder / 'native-advisory.json', advisory(origin, route, identity))
    E.finish(folder, identity | {'route': route.sha256()}, origin, route.pads, expected, source, name, cal, codes)
    update(folder, 'ready', 'Lua outcome verified against the claimed time', start=start,
           route_sha256=route.sha256(), transforms=transforms, port=analysis['port'], rate=analysis['rate'])


def describe(endpoint):
    if endpoint['outcome'] == 6 and not endpoint['remaining_slots']:
        cs = endpoint['timer_seconds'] * 100 + C.displayed_centiseconds(endpoint['timer_subframes'])
        return f'completed at {cs // 100}.{cs % 100:02d}'
    return f"{10 - len(endpoint['remaining_slots'])} targets by tick {endpoint['scene_ticks']}"


def advisory(origin, route, identity):
    """The native engine's run of a code-free route, for comparison only; it
    never blocks a conversion, and extras put the route outside its model."""
    if E.code_parts(*identity['pairing'], identity['codes'])[3]:
        return {'status': 'not_modelled', 'reason': 'extra codes are not modelled natively'}
    try:
        with R.RouteSession(V.DEFAULT_BUILD / 'scene-start-probe', V.ASSET_ROOT, origin) as session:
            result = session.run(route, full=False)
        return {'status': 'ran', 'summary': R.summary(result)}
    except Exception as exc:     # advisory only: record why it could not run
        return {'status': 'unavailable', 'reason': f'{type(exc).__name__}: {exc}'}


def execute_job(folder):
    def timed_out(*_):
        raise TimeoutError(f'conversion exceeded {E.CONVERT_SECONDS} seconds')
    previous = signal.signal(signal.SIGALRM, timed_out)
    signal.alarm(E.CONVERT_SECONDS)
    try:
        execute(folder)
    except Exception as exc:
        update(folder, 'blocked', f'{type(exc).__name__}: {exc}', outcome_verified=False)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def listing(root=ROOT, limit=100):
    rows = [E.status(p.name, root) for p in E.jobs(Path(root))]
    rows.sort(key=lambda row: row.get('created', 0), reverse=True)
    return {'conversions': rows[:limit]}


def details(identifier, root=ROOT):
    """A job's status with the diagnostics the page shows."""
    folder = E.job_dir(identifier, root)
    value = E.status(identifier, root)
    for name in ('analysis.json', 'plan.json', 'candidates.json', 'verification.json', 'native-advisory.json'):
        path = folder / name
        if path.is_file():
            value[name.removesuffix('.json').replace('-', '_')] = json.loads(path.read_text())
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    sub = parser.add_subparsers(dest='command', required=True)
    command = sub.add_parser('analyze', help='detect a movie\'s layout without storing it')
    command.add_argument('movie', type=Path)
    command = sub.add_parser('prepare', help='store a movie and queue its conversion')
    command.add_argument('movie', type=Path)
    command.add_argument('--fighter', required=True)
    command.add_argument('--course', required=True)
    command.add_argument('--time', required=True, help='claimed completion time, e.g. 9.63')
    command.add_argument('--extra', action='append', choices=sorted(X.REGISTRY), default=None,
                         help='registered extra code (repeatable); default: ' + ', '.join(DEFAULT_EXTRAS))
    command.add_argument('--no-extras', action='store_true')
    for name in ('port', 'rate', 'start', 'origin'):
        command.add_argument('--' + name, type=str if name == 'origin' else int)
    command.add_argument('--start-window', type=int, nargs=2)
    command.add_argument('--retry', action='store_true')
    command.add_argument('--wait', action='store_true')
    for name in ('status', 'download'):
        command = sub.add_parser(name)
        command.add_argument('id')
        if name == 'download':
            command.add_argument('--out', type=Path, required=True)
    sub.add_parser('list')
    command = sub.add_parser('execute', help=argparse.SUPPRESS)
    command.add_argument('id')
    sub.add_parser('request', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.command == 'request':
        request = json.load(sys.stdin)
        operation = request['operation']
        if operation in ('download', 'runner'):
            sys.stdout.buffer.write((E.download if operation == 'download' else E.runner)(request['id'], args.root))
            return 0
        if operation == 'upload':
            value = upload(base64.b64decode(request['data'], validate=True), args.root)
        elif operation == 'options':
            value = options()
        elif operation == 'prepare':
            value = prepare(request['request'], args.root, retry=request.get('retry', False),
                            label=request.get('label'))
        elif operation == 'status':
            value = details(request['id'], args.root)
        elif operation == 'list':
            value = listing(args.root)
        else:
            raise ValueError('unknown conversion operation')
        print(json.dumps(value), flush=True)
    elif args.command == 'execute':
        execute_job(E.job_dir(args.id, args.root))
    elif args.command == 'analyze':
        value = C.analyze_safely(C.parse(args.movie.read_bytes()))
        value['cstick_groups'] = len(value['cstick_groups'])
        print(json.dumps(value, indent=2))
    elif args.command == 'prepare':
        stored = upload(args.movie.read_bytes(), args.root)
        extras = [] if args.no_extras else (args.extra if args.extra is not None else list(DEFAULT_EXTRAS))
        overrides = {k: getattr(args, k) for k in ('port', 'rate', 'start', 'origin') if getattr(args, k) is not None}
        if args.start_window:
            overrides['start_window'] = list(args.start_window)
        value = prepare({'dtm': stored['sha256'], 'fighter': args.fighter, 'course': args.course,
                         'time': args.time, 'extras': extras, 'overrides': overrides},
                        args.root, retry=args.retry, label=args.movie.name[:80])
        print(json.dumps(value), flush=True)
        if args.wait:
            while E.status(value['id'], args.root)['state'] in E.ACTIVE:
                time.sleep(2)
            final = details(value['id'], args.root)
            print(json.dumps({k: final.get(k) for k in ('id', 'state', 'message', 'endpoint', 'start',
                                                        'candidates', 'warnings')}, indent=2))
            return int(final['state'] != 'ready')
    elif args.command == 'status':
        print(json.dumps(details(args.id, args.root), indent=2))
    elif args.command == 'list':
        print(json.dumps(listing(args.root), indent=2))
    elif args.command == 'download':
        data = E.download(args.id, args.root)
        with args.out.open('xb') as output:
            output.write(data)
        print(args.out)
    return 0


LOADED_SOURCES = E.fingerprint(__file__)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)
