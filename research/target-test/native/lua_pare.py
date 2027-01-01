"""Pare a user-supplied InputSaver table and verify it against its Dolphin playback."""
from __future__ import annotations

import argparse
from itertools import groupby
import json
from pathlib import Path
import signal
import sys

import lua_export as E
from lua_export import I, L, R, V
from lua_inputs import MAX_BYTES, parse_table, render
import pare as P
import sim as S

ROOT = E.PARE_ROOT
FIRST_INPUT = 85
COMPLETED = 6
MAX_FRAMES = R.MAX_TICKS - FIRST_INPUT + 1


def options():
    pairings = set()
    for path in V._case_paths():
        try:
            origin = json.loads(path.read_text())['origin']
            if origin['initialization'].get('cstick'):
                continue        # (its rewriting knows no C-stick)
            fighter, course = V.pairing_of_setup(origin['setup'])
            pairings.add((fighter, course, *(origin['initialization'].get(mode, False) for mode in ('ibg', 'rng_codes'))))
        except (OSError, ValueError, KeyError):
            continue
    return {'pairings': [{'fighter': fighter, 'course': course, 'ibg': ibg, 'rng_codes': rng_codes}
                          for fighter, course, ibg, rng_codes in sorted(pairings)], 'max_upload_bytes': MAX_BYTES}


def read_table(text):
    """The table's commands, its pre-run commands and its playback header."""
    V.require(type(text) is str and len(text.encode()) <= MAX_BYTES, 'Lua file exceeds 2 MB')
    commands, pre = parse_table(text, limit=MAX_FRAMES)
    V.require(not any(kind == 'all' and 'S' in values[0] for kind, _, *values in commands + pre),
              'Start is outside the gameplay input domain')
    headers = [line.removeprefix('-- BTT playback: ') for line in text.splitlines()
               if line.startswith('-- BTT playback: ')]
    V.require(len(headers) <= 1, 'the Lua table has multiple BTT playback headers')
    header = json.loads(headers[0]) if headers else {}
    V.require(isinstance(header, dict), 'invalid BTT playback header')
    return commands, pre, header


def prepare(text, fighter, course, ibg=False, build_dir=V.DEFAULT_BUILD, root=ROOT, start=True, retry=False, rng_codes=False):
    _, _, header = read_table(text)
    V.require(type(ibg) is bool and type(rng_codes) is bool, 'invalid origin mode')
    setup = I.setup_for(fighter, course)
    pairing, header_seed = [fighter, course], None
    if header:
        V.require(header.get('pairing') == pairing and header.get('setup') == setup,
                  'the playback header belongs to another fighter or course')
        try:
            header_ibg, header_rng_codes, header_seed, extras = E.code_parts(fighter, course, header.get('codes'))
        except (ValueError, TypeError, AttributeError):
            extras = None
        V.require(extras == [], 'the playback header uses extra or unregistered codes; '
                  'Pare Lua supports the pairing codes, IBG, steered RNG and the seed code')
        if (header_ibg, header_rng_codes) != (ibg, rng_codes):
            raise ValueError('select the mode (Standard, IBG, steered RNG) named in the playback header')

    executed = E.sources(__file__)
    sources = {name: E.sha(data) for name, data in executed.items()}
    V.require(sources == LOADED_SOURCES, 'Lua paring code changed during preparation; submit again')
    original = text.encode()
    request = {'fighter': fighter, 'course': course, 'ibg': ibg, **({'rng_codes': True} if rng_codes else {})}
    identity = {'integration': E.PARE_INTEGRATION, 'upload': E.sha(original), 'sources': sources,
                'pairing': pairing, 'setup': setup}
    files = {'upload.lua': original}
    error = None
    try:
        found = R.origin_cases(setup, ibg=ibg, rng_codes=rng_codes) or R.calibrated_cases(setup, ibg=ibg, rng_codes=rng_codes)
        if header_seed is not None and found and R.Origin(found[0]).seed != header_seed:
            # A table of a chosen seed starts from that seed's own case, where there is one.
            found = R.calibrated_cases(setup, ibg=ibg, rng_codes=rng_codes, rng_seed=header_seed) or found
        if header and rng_codes:
            # The start the table was made from may have fewer rules than one captured now (rng_steer.Rule).
            had = I.rng_steer.rules_in(header['codes'])
            found = [path for path in R.origin_cases(setup, ibg=None) + R.calibrated_cases(setup, ibg=None)
                     if (lambda o: (o.ibg, o.rng_codes, o.rules, o.seed) == (ibg, True, had, header_seed or o.seed))(R.Origin(path))] or found
        V.require(found, f'no qualified start for {fighter} on {course} in this mode')
        case_data = found[0].read_bytes()
        origin, case, origin_files = E.snapshot_origin(case_data)
        V.require(origin.setup == setup and (origin.ibg, origin.rng_codes) == (ibg, rng_codes), 'the origin does not match the requested pairing and mode')
        V.require(not set(case['origin']['initialization']) - {'seed', 'seed_phase', 'recipe', 'clock', 'ibg', 'rng_codes', 'seed_set'},
                  'the origin has unregistered initialization overrides')
        game = next(a['sha256'] for a in case['artifacts'] if a['role'] == 'game')
        if header:
            V.require(header.get('clock') == origin.clock and header.get('game') == game,
                      'the playback header does not match the canonical clock or game for this origin')
            V.require(header_seed in (None, origin.seed),
                      "the playback header's RNG seed is not this origin's")
            V.require(isinstance(header.get('endpoint'), dict), 'invalid endpoint in the playback header')
        _, manifest = L.runtime()
        native, native_files = E.native_snapshot(build_dir, setup)
        identity.update(origin=E.sha(case_data), clock=origin.clock, runtime=manifest['identity'], game=game,
                        codes=E.playback_codes(origin),
                        native=native, reference={'kind': 'uploaded_lua'})
        files.update(origin_files)
        files.update(native_files)
        files.update({'origin.json': E.canonical(case), 'origin-original.json': case_data,
                      'runtime.json': E.canonical(manifest)})
    except (OSError, ValueError, KeyError, StopIteration) as exc:
        error = str(exc)
        identity['unavailable'] = error
    return E.enqueue(root, identity, files, executed, error, start, retry, request=request)


def route_from_playback(origin, source):
    pads = []
    for row in source['samples']:
        raw = bytes.fromhex(row['raw'])
        flags = int.from_bytes(raw[:2], 'big')
        V.require(raw[10] == 0 and not flags & ~sum(R.SDK_BUTTONS), f"unsupported controller input at tick {row['tick']}")
        sticks = tuple(value - 256 if value > 127 else value for value in raw[2:6])
        buttons = tuple(name for bit, name in R.SDK_BUTTONS.items() if flags & bit)
        pads.append(origin.pad(buttons, sticks[:2], sticks[2:], tuple(raw[6:8])))
    V.require(E.aligned(source, pads, origin) is None, 'native pads do not reproduce the uploaded inputs')
    return R.Route(origin.id, tuple(pads))


def commands_for(origin, pads):
    rows = origin.rows(pads)

    def input_at(offset):
        flags = int.from_bytes(rows[offset:offset + 2], 'big')
        buttons = ''.join(name for bit, name in R.SDK_BUTTONS.items() if flags & bit)
        axes = tuple(value ^ 128 for value in rows[offset + 2:offset + 6])
        return buttons, axes

    commands = []
    for (buttons, axes), group in groupby(map(input_at, range(0, len(rows), 12 * R.PORTS))):
        frames = sum(1 for _ in group)
        x, y, cx, cy = axes
        if buttons:
            commands.append(['all', frames, buttons, *axes])
        elif axes == (128, 128, 128, 128):
            commands.append(['idle', frames])
        elif y == cx == cy == 128:
            commands.append(['left' if x < 128 else 'right', frames, x])
        elif x == cx == cy == 128:
            commands.append(['down' if y < 128 else 'up', frames, y])
        else:
            commands.append(['sticks', frames, *axes])
    return commands


def pare_route(folder, origin, route, expected, assets):
    path = folder / 'native/scene-start-probe'
    path.chmod(0o700)
    E.check_native_assets(assets)
    with R.RouteSession(path, V.ASSET_ROOT, origin) as session:
        E.check_native_assets(assets)
        baseline = session.run(route, full=False)
        native = {key: getattr(baseline, key) for key in ('outcome', 'match_frames', 'timer_seconds', 'timer_subframes')}
        native.update(scene_ticks=baseline.ticks, remaining_slots=[] if baseline.remaining_targets == 0 else None)
        comparison = E.compare({key: expected[key] for key in native}, native)
        E.write_json(folder / 'native-comparison.json', comparison)
        V.require(baseline.stop_reason == 'completed' and comparison['matched'],
                  'the native build does not reproduce the uploaded finish: ' + json.dumps(comparison['differences']))
        prefix, tail = route.pads[:FIRST_INPUT - 1], route.pads[FIRST_INPUT - 1:]
        with S.World(session, prefix=prefix, ticks=1, calibrate=False, geometry=False) as world:
            pared, _ = P.pare(world, tail, origin.neutral())
    return R.Route(origin.id, prefix + pared)


def gameplay(row):
    # Raw controller history is expected to change when an input is removed.
    core = E.T.reference_core(row)
    del core['input80']
    game = row['gameplay']
    return (row['tick'], core, game['stock'], game['state'],
            tuple(entity['target_slot'] for entity in row['entities'] if 'target_slot' in entity))


def execute(folder):
    identity, _ = E.load_checked(folder, LOADED_SOURCES, __file__)
    origin = R.Origin(folder / 'origin.json')
    uploaded, pre, header = read_table((folder / 'upload.lua').read_bytes().decode())
    V.require(not pre or L.runtime(identity['runtime'])[1].get('runner_patch_sha256'),
              'the Lua runtime cannot play pre-run inputs; install it again with build_lua_dolphin.py')
    duration = sum(row[1] for row in uploaded)
    horizon = FIRST_INPUT - 1 + duration
    boot = L.movie_header(origin.movie, 4) + origin.neutral().record * 4
    codes = [(code['name'], code['lines']) for code in identity['codes']]
    # The emulator only loads data re-serialized from the validated grammar.
    (folder / 'inputs.lua').write_text(render(uploaded, pre))
    E.update(folder, 'extracting', 'Replaying the uploaded Lua in Dolphin')
    source = E.trial(folder, 'source', boot, codes, 'playback', identity, origin.setup, horizon)
    E.check_startup_rng(origin, source, 'The uploaded Lua playback')
    expected = E.endpoint(source)
    E.write_json(folder / 'expected.json', {'kind': identity['reference']['kind'], 'endpoint': expected})
    V.require(expected['outcome'] == COMPLETED and not expected['remaining_slots'] and
              FIRST_INPUT <= expected['scene_ticks'] <= horizon,
              'the uploaded Lua did not break all 10 targets within its input table under the selected boot')
    V.require(not header or E.compare(header['endpoint'], expected)['matched'],
              'uploaded Lua playback differs from the endpoint stated in its header')
    original = route_from_playback(origin, source)
    E.update(folder, 'preparing', 'Paring inputs against the native gameplay trace')
    pared = pare_route(folder, origin, original, expected, identity['native']['assets'])
    commands = commands_for(origin, pared.pads[FIRST_INPUT - 1:])
    # Paring keeps every tick before run start, so the uploaded pre-run inputs stand as they were given.
    body = render(commands, pre)
    (folder / 'inputs.lua').write_text(body)
    output_frames = len(pared.pads) - FIRST_INPUT + 1
    pre_frames = sum(row[1] for row in pre)
    E.write_json(folder / 'format.json', {'duration': output_frames, 'commands': len(commands),
                                         'endpoint_scene_tick': expected['scene_ticks'],
                                         'replay_callback': 'timerCurrentFrame() + 1',
                                         'pre': {'commands': len(pre), 'frames': pre_frames,
                                                 'first_tick': FIRST_INPUT - pre_frames} if pre else None})

    E.update(folder, 'verifying', 'Verifying the pared Lua in a fresh Dolphin replay')
    horizon = expected['scene_ticks']
    replay = E.trial(folder, 'replay', boot, codes, 'playback', identity, origin.setup, horizon)
    observed = E.endpoint(replay)
    comparison = E.compare(expected, observed)
    # The cold boot may still consume menu inputs before the Lua table starts.
    table_samples = {'samples': replay['samples'][FIRST_INPUT - 1:]}
    aligned = E.aligned(table_samples, pared.pads[FIRST_INPUT - 1:], origin)
    first_difference = next((a['tick'] for a, b in zip(source['samples'], replay['samples'])
                             if gameplay(a) != gameplay(b)), None)
    same_boot = source['startup']['rng'] == replay['startup']['rng']
    E.write_json(folder / 'verification.json', {'source': expected, 'replay': observed, 'comparison': comparison,
                 'first_gameplay_difference': first_difference, 'first_input_difference': aligned, 'same_boot': same_boot})
    V.require(same_boot, 'the pared replay loaded with a different RNG')
    V.require(comparison['matched'], 'the pared replay changed the completion or timer')
    V.require(aligned is None, f'the pared replay consumed a different input at tick {aligned}')
    V.require(first_difference is None, f'the pared replay changed gameplay at tick {first_difference}')
    original_inputs, pared_inputs = (route.pads[FIRST_INPUT - 1:] for route in (original, pared))
    neutral = origin.neutral()
    stats = {'changed_frames': sum(a != b for a, b in zip(original_inputs, pared_inputs)),
             'active_frames': [sum(pad != neutral for pad in inputs) for inputs in (original_inputs, pared_inputs)],
             'trailing_frames': duration - output_frames, 'commands_before': len(uploaded), 'commands_after': len(commands)}
    E.publish_table(folder, identity | {'route': pared.sha256()}, expected, body, commands, replay, FIRST_INPUT,
                    message='Pared Lua verified against the original playback', pre_frames=pre_frames, stats=stats)


def execute_job(folder):
    def timed_out(*_):
        raise TimeoutError(f'Lua paring exceeded {E.JOB_SECONDS} seconds')

    previous = signal.signal(signal.SIGALRM, timed_out)
    signal.alarm(E.JOB_SECONDS)
    try:
        execute(folder)
    except Exception as exc:
        E.update(folder, 'blocked', f'{type(exc).__name__}: {exc}', outcome_verified=False)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('request')
    commands.add_parser('execute').add_argument('id')
    args = parser.parse_args()
    if args.command == 'execute':
        execute_job(E.job_dir(args.id, args.root))
        return
    request = json.load(sys.stdin)
    operation = request['operation']
    if operation in ('download', 'runner'):
        sys.stdout.buffer.write((E.download if operation == 'download' else E.runner)(request['id'], args.root))
        return
    if operation == 'prepare':
        value = prepare(request['text'], request['fighter'], request['course'], request['ibg'],
                        request['build'], args.root, retry=request['retry'], rng_codes=request.get('rng_codes', False))
    elif operation == 'status':
        value = E.status(request['id'], args.root)
    elif operation == 'options':
        value = options()
    else:
        raise ValueError('unknown Lua paring operation')
    print(json.dumps(value))


LOADED_SOURCES = E.fingerprint(__file__)

if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError) as error:
        raise SystemExit(str(error))
