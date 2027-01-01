#!/usr/bin/env python3
"""Run viewer contract: the btt.run.v1 envelope, claims, scanned run
directories, pad decoding, line-change compression (Python and the page's
JavaScript under node), motion names, the server, and on the build a short
replay of an origin's own recording. The replay part skips without a build
or qualified cases, so the rest holds on any host."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading
from unittest import mock
import urllib.error
import urllib.request

import route as R
import run_view as RV
from dtm_intake import ROOT, require

HERE = Path(__file__).resolve().parent
NEUTRAL = R.RECORD.pack(R.CONNECTED, 0, 0, 128, 128, 128, 128).hex()
ZERO_ORIGIN = bytes(12 * R.PORTS)


def _route(ticks=3, pads=None):
    return {'schema': 'btt.route.v1', 'origin': 'test-origin', 'pads': pads or [NEUTRAL] * ticks}


def known_origin(seed=None):
    """The test origin's pairing and, for one of a chosen RNG seed, that seed."""
    return mock.patch.multiple(RV, origin_rules=lambda origin: ('fox', 'fox-targets', False, False), origin_cstick=lambda origin: False, origin_seed=lambda origin: seed)


def envelope(folder):
    runs = folder / 'runs'
    with known_origin():
        run = RV.make_run('smoke-01', _route(), {'match_frames': 10, 'centiseconds': 17, 'outcome': 6},
                          {'status': 'prediction', 'validation': None}, {'kind': 'test'}, ('b', 'a'), 'note')
        require(run['fighter'] == 'fox' and run['tags'] == ['a', 'b'], 'envelope fields')
        require(run['route_sha256'] == RV.route_sha256(_route()), 'route hash')
        path = RV.write_run(run, runs)
        require(path == runs / 'fox/fox-targets/smoke-01.json', f'run path {path}')
        try:
            RV.write_run(run, runs)
            raise AssertionError('a second write must need --force')
        except ValueError:
            pass
        RV.write_run(run, runs, force=True)
        for bad in ('Bad Name', '', '../x'):
            try:
                RV.make_run(bad, _route(), pairing=('fox', 'fox-targets'))
                raise AssertionError(f'name {bad!r} accepted')
            except ValueError:
                pass
        tampered = dict(run, route_sha256='0' * 64)
        try:
            RV.validate_run(tampered)
            raise AssertionError('tampered hash accepted')
        except ValueError:
            pass
        (runs / 'fox/fox-targets/broken.json').write_text('{"schema": "btt.run.v1"}')
        with mock.patch.object(RV, 'evidence_for', lambda sha: {'status': 'prediction', 'validation': None}):
            rows = RV.registered_runs(runs)
        require([r['name'] for r in rows] == ['broken', 'smoke-01'], f'registered rows {[r["name"] for r in rows]}')
        require(rows[0].get('error') and rows[1]['claimed']['centiseconds'] == 17 and rows[1]['registered'], 'row contents')
        require(RV.route_of(path) == run['route'], 'route_of reads the run')
    require('rng_seed' not in run and rows[1]['rng_seed'] is None, "a boot's own seed is not named")
    with known_origin(0x24FB246):
        seeded = RV.make_run('seeded-01', _route())
    require(RV.validate_run(seeded)['rng_seed'] == 0x24FB246, 'a chosen seed is named')
    for bad in ('0x24FB246', -1, 1 << 32, True):
        try:
            RV.validate_run(dict(seeded, rng_seed=bad))
            raise AssertionError(f'seed {bad!r} accepted')
        except ValueError:
            pass
    return {'runs': len(rows)}


def claims():
    summary = {'ticks': 951, 'stop_reason': 'completed', 'outcome': 6, 'remaining_targets': 0, 'match_frames': 826,
               'timer': [13, 46], 'centiseconds': 1377, 'seconds': 0.1}
    claim = RV.claim_from_state(summary)
    require(claim['centiseconds'] == 1377 and claim['scene_ticks'] == 951 and claim['stop_reason'] == 'completed', 'summary claim')
    server_state = {'tick': 951, 'outcome': 6, 'match_frames': 826, 'timer_seconds': 13, 'timer_subframes': 46, 'remaining_targets': 0}
    require(RV.claim_from_state(server_state)['centiseconds'] == 1377, 'server-state claim computes the timer')
    require(RV.centiseconds(13, 46) == 1377 and RV.centiseconds(14, 28) == 1446, 'centiseconds formula')
    horizon = {'ticks': 123, 'stop_reason': 'horizon', 'outcome': 0, 'remaining_targets': 7, 'match_frames': 123, 'timer': [2, 3],
               'centiseconds': 205}
    require(RV.claim_from_state(horizon)['centiseconds'] is None and RV.claim_from_state(horizon)['match_frames'] == 123,
            'a horizon has frames but no time')
    require(RV.claim_from_state({'match_frames': 5, 'timer': [0, 5]})['centiseconds'] is None, 'unknown outcome: no stop reason, no time')
    require(RV.claim_from_state({'match_frames': 5, 'timer': [0, 5], 'stop_reason': 'completed'})['centiseconds'] == 8,
            'completed without an outcome field keeps its time')
    for report in ({'final': summary}, {'best': {'state': summary}}, {'prediction': summary}, {'parameters': {}, 'best': summary}):
        require(RV.claim_from_report(report)['match_frames'] == 826, f'report shape {list(report)}')
    require(RV.claim_from_report({'nothing': 1}) is None and RV.claim_from_report(None) is None, 'no claim')
    return True


def scan(folder):
    root = folder / 'scan'
    for name, report in (('a-run', {'final': {'ticks': 40, 'stop_reason': 'completed', 'outcome': 6, 'match_frames': 30,
                                               'timer': [0, 30], 'remaining_targets': 0}}),
                         ('b-run', None), ('no-route', None)):
        (root / name).mkdir(parents=True)
        if name != 'no-route':
            (root / name / 'best.json').write_text(json.dumps(_route()))
        if report:
            (root / name / 'report.json').write_text(json.dumps(report))
    (root / 'b-run' / 'best.json').write_text(json.dumps(_route(pads=[NEUTRAL] * 5)))
    (root / 'stray.json').write_text('{}')
    with known_origin(), \
            mock.patch.object(RV, 'evidence_for', lambda sha: {'status': 'prediction', 'validation': None}):
        rows = RV.scan_root_rows(root, 'unit')
        require([r['name'] for r in rows] == ['a-run', 'b-run'], f'scan rows {[r["name"] for r in rows]}')
        require(rows[0]['claimed']['centiseconds'] == 50 and rows[1]['claimed'] is None and rows[1]['ticks'] == 5, 'scan claims')
        require(all(r['id'].startswith('scan:unit/') and not r['registered'] for r in rows), 'scan ids')
        runs = folder / 'runs2'
        RV.write_run(RV.make_run('reg-01', _route(pads=[NEUTRAL] * 5), None, pairing=('fox', 'fox-targets')), runs)
        index = RV.Index(runs, [(root, 'unit')]).rows()
    dupes = {r['name']: r.get('duplicate') for r in index}
    require(dupes == {'reg-01': None, 'a-run': False, 'b-run': True}, f'duplicates {dupes}')
    with mock.patch.object(RV, 'origin_rules', side_effect=ValueError('no case')), \
            mock.patch.object(RV, 'evidence_for', lambda sha: {'status': 'prediction'}):
        unresolved = RV.scan_root_rows(root, 'unit')
    require(all(r.get('error') for r in unresolved), 'an unknown origin is an error row, not a crash')
    nested = root / 'refine' / 'routes'
    nested.mkdir(parents=True)
    new = nested / 'candidate.json'
    new.write_text(json.dumps(_route(ticks=7)))
    (nested / 'candidate.report.json').write_text('{')
    (nested / 'unrelated.json').write_text('{"schema":"other"}')
    (root / 'outside').symlink_to(folder, target_is_directory=True)
    with known_origin(), \
            mock.patch.object(RV, 'evidence_for', lambda sha: {'status': 'prediction'}):
        index = RV.Index(runs, [(root, 'unit'), (nested, 'overlap')])
        discovered = [r for r in index.rows() if r.get('ticks') == 7]
        require(len(discovered) == 1 and discovered[0]['evidence']['status'] == 'prediction',
                'nested named routes appear without verification, even while their report is being written')
        require(discovered[0]['claimed'] is None and not discovered[0].get('error'), 'partial report does not block route')
        new.write_text(json.dumps(_route(ticks=8)))
        require(any(r.get('ticks') == 8 for r in index.rows()), 'refresh reads a changed route')
        new.unlink()
        require(not any(r.get('ticks') == 8 for r in index.rows()), 'refresh drops a removed route')
        require(RV._scan_args([])[0][0] == RV.TT / 'local', 'search outputs are scanned by default')
    return {'rows': len(rows)}


def lines():
    static = [(0.0, 0.0, 10.0, 0.0, 1, 0, 1), (10.0, 0.0, 10.0, 5.0, 4, 0, 1)]
    frames = []
    for tick in range(6):
        moving = (20.0 + tick, 1.0, 30.0 + tick, 1.0, 1, 1, 1 if tick < 4 else 0)
        frames.append(static + [moving])
    compressed = RV.compress_lines(frames)
    require(len(compressed['changes']) == 5 and all(c[1] == 2 for c in compressed['changes']), f'changes {compressed["changes"]}')
    for tick, frame in enumerate(frames):
        require(RV.expand_lines(compressed, tick) == frame, f'expand tick {tick}')
    require(RV.expand_lines(compressed, 99) == frames[-1], 'past the last change holds')
    require(RV.compress_lines([static, static, static])['changes'] == [], 'static stage compresses to its first frame')
    return {'changes': len(compressed['changes']), 'javascript': javascript(compressed, frames)}


def stages(asset_root):
    """Every course's stage document loads: the page draws hazards, the blast
    frame and the spawn from it whatever course a run plays on."""
    from definitions import COURSES
    if not all((asset_root / c.archive).is_file() for c in COURSES.values()):
        return 'skipped: course archives missing'
    out = {}
    for name in COURSES:
        document = RV.stage_document(name, asset_root)
        require(document['lines'] and document['spawn'] and set(document['frame']) == {'148', '149', '150', '151', '152'},
                f'{name}: stage document')
        out[name] = 'static' if document['warnings'] else 'animated'
    return out


def javascript(compressed, frames):
    node = shutil.which('node')
    if node is None:
        return 'skipped: node not installed'
    script = ("const Core = require(process.argv[1]); const c = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
              "const out = {lines: [0, 1, 2, 3, 4, 5, 99].map((t) => Core.linesAt(c, t)), clock: Core.clock(13, 46),"
              " cs: Core.centiseconds(14, 28), next: Core.nextBreak([[5, 1], [9, 2]], 5, 1), prev: Core.nextBreak([[5, 1], [9, 2]], 9, -1),"
              " none: Core.nextBreak([[5, 1]], 5, 1), nth: [0, 1, 2, 3, 4].map((n) => Core.breakTick([[5, 1], [9, 0], [9, 7]], n)),"
              " best: [...Core.bestPerPairing([{id: 'a', fighter: 'fox', course: 'fox-targets', claimed: {centiseconds: 900, match_frames: 1}},"
              "  {id: 'b', fighter: 'fox', course: 'fox-targets', replay: {centiseconds: 800, match_frames: 1}, claimed: {centiseconds: 700}},"
              "  {id: 'ibg', ibg: true, fighter: 'fox', course: 'fox-targets', replay: {centiseconds: 600, match_frames: 1}},"
              "  {id: 'c', fighter: 'fox', course: 'fox-targets', claimed: {centiseconds: null}}])],"
              " kinds: ['matched_terminal', 'captured', 'prediction', 'diverged', null].map(Core.evidenceKind),"
              " label: Core.motionLabel({'24': 'KneeBend'}, 24)};"
              "process.stdout.write(JSON.stringify(out));")
    result = subprocess.run([node, '-e', script, str(HERE / 'run_view/runview.js')], input=json.dumps(compressed),
                            capture_output=True, text=True, timeout=60)
    require(result.returncode == 0, f'node failed: {result.stderr[:400]}')
    out = json.loads(result.stdout)
    for tick, got in zip([0, 1, 2, 3, 4, 5, 99], out['lines']):
        require([tuple(l) for l in got] == list(frames[min(tick, 5)]), f'JS lines differ on tick {tick}')
    require(out['clock'] == '13.77' and out['cs'] == 1446, f'JS clock {out["clock"]} {out["cs"]}')
    require(out['next'] == 9 and out['prev'] == 5 and out['none'] is None, f'JS breaks {out}')
    require(out['nth'] == [None, 5, 9, 9, None], f'JS nth break per target {out["nth"]}')
    require(out['best'] == ['ibg'], f'JS one best per pairing whatever the mode: {out["best"]}')
    require(out['kinds'] == ['ok', 'info', 'dim', 'bad', 'dim'] and out['label'] == 'KneeBend (24)', f'JS kinds {out}')
    return True


def records(folder):
    """One record per pairing; a file in the shape with `ibg_records` still
    loads, its entries filling pairings `records` lacks."""
    legacy = folder / 'records-legacy.json'
    legacy.write_text(json.dumps({'schema': 'btt.run-records.v1',
                                  'records': {'fox/fox-targets': {'centiseconds': 1}},
                                  'ibg_records': {'fox/fox-targets': {'centiseconds': 2}, 'mario/marth-targets': {'centiseconds': 760}}}))
    require(RV.records(legacy) == {'fox/fox-targets': {'centiseconds': 1}, 'mario/marth-targets': {'centiseconds': 760}},
            f'legacy records merged: {RV.records(legacy)}')
    require(RV.records(folder / 'missing.json') == {}, 'no records file')
    current = json.loads(RV.RECORDS.read_text())
    require('ibg_records' not in current and all(type(r.get('ibg', False)) is bool and r['centiseconds'] > 0
                                                 for r in current['records'].values()), 'records.json holds one record map')
    return len(current['records'])


def pads():
    neutral = RV.decode_pad(bytes.fromhex(NEUTRAL), ZERO_ORIGIN)
    require(neutral == {'buttons': [], 'stick': [0, 0], 'cstick': [0, 0], 'triggers': [0, 0]}, f'neutral pad {neutral}')
    pressed = R.RECORD.pack(R.CONNECTED | R.BUTTONS['A'] | R.BUTTONS['L'], 100, 0, 128 + 70, 128 - 20, 128, 128 + 5)
    decoded = RV.decode_pad(pressed, ZERO_ORIGIN)
    require(decoded == {'buttons': ['A', 'L'], 'stick': [70, -20], 'cstick': [0, 5], 'triggers': [100, 0]}, f'pressed pad {decoded}')
    # A calibrated origin shifts the neutral byte; the decoded value is still zero.
    origin = bytearray(ZERO_ORIGIN)
    origin[2] = (-3) & 0xFF
    origin[6] = 20
    shifted = RV.decode_pad(R.RECORD.pack(R.CONNECTED, 25, 0, 125, 128, 128, 128), bytes(origin))
    require(shifted['stick'] == [0, 0] and shifted['triggers'] == [5, 0], f'calibrated pad {shifted}')
    return True


def motion_names():
    common = ROOT / 'src/melee/ft/kinds/ftCommon/forward.h'
    if not common.is_file():
        return 'skipped: decomp headers missing'
    RV._motion_cache.clear()
    counts = {}
    RV._parse_enum(common.read_text(), 'ftCommon_MotionState', -1, counts)
    count = counts['ftCo_MS_Count']
    names = RV.motion_names('ganondorf')
    require(names['14'] == 'Wait' and names['24'] == 'KneeBend' and names['0'] == 'DeadDown', f'common names {names.get("14")} {names.get("24")}')
    require('-1' not in names, 'None is not a state')
    # Ganondorf has no enum of its own; its table's annotations carry Captain Falcon's names.
    require(names[str(count)] == 'SwordSwing4' and 'SpecialN' in names.values(), f'ganondorf table names at {count}: {names.get(str(count))}')
    fox = RV.motion_names('fox')
    require(fox[str(count)] == 'SpecialNStart' and fox['24'] == 'KneeBend', f'fox names at {count}: {fox.get(str(count))}')
    require(not any(v.endswith('Count') for v in fox.values()), 'Count entries are not states')
    return {'common': count, 'fox': len(fox) - count}


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


class StubCache:
    """A replay cache that never replays: the server's guards run first."""
    pending = set()

    def available(self):
        return True

    def summary(self, sha):
        return None

    def fill(self, rows):
        return 0

    def document(self, route_json, ticks=None):
        return {'schema': RV.VIEW_SCHEMA, 'stub': True, 'ticks': ticks, 'origin': route_json['origin']}


def server(folder):
    runs = folder / 'runs3'
    with known_origin():
        run = RV.make_run('served-01', _route(), {'match_frames': 1, 'centiseconds': 2, 'outcome': 6}, pairing=('fox', 'fox-targets'))
    path = RV.write_run(run, runs)
    # The temporary runs root stands in for a scan root: a path the server may read.
    with mock.patch.object(RV, 'evidence_for', lambda sha: {'status': 'prediction', 'validation': None}), \
            mock.patch.object(RV, 'records', lambda path=None: {'fox/fox-targets': {'centiseconds': 1, 'ibg': True}}), \
            mock.patch.object(RV, '_extra_roots', [runs]):
        httpd = RV.make_server('127.0.0.1', 0, RV.Index(runs, [], StubCache()), StubCache())
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{httpd.server_address[1]}'
        try:
            status, body = get(base + '/')
            require(status == 200 and b'runview.js' in body, 'page served')
            status, body = get(base + '/api/runs')
            index = json.loads(body)
            require(status == 200 and [r['name'] for r in index['runs']] == ['served-01'] and index['records'], 'index served')
            require(index['records'] == {'fox/fox-targets': {'centiseconds': 1, 'ibg': True}} and 'ibg_records' not in index,
                    'one record map served for every run')
            require(index['replay'] is True and 'fox' in index['fighters'], 'index catalog')
            status, body = get(base + '/api/run?path=' + str(path))
            require(status == 200 and json.loads(body)['stub'] is True, f'run served {status} {body[:200]}')
            status, body = get(base + '/api/run?path=/etc/hostname')
            require(status == 403, f'outside path status {status}')
            status, body = get(base + '/api/run?path=' + str(folder / 'elsewhere.json'))
            require(status == 403, f'sibling of the root status {status}')
            status, body = get(base + '/api/run?path=runs/missing.json')
            require(status == 400, f'missing run status {status}')
            status, body = get(base + '/api/nothing')
            require(status == 404, 'unknown path')
        finally:
            httpd.shutdown()
    try:
        RV.resolve_path('/etc/hostname')
        raise AssertionError('path guard')
    except PermissionError:
        pass
    return True


def post(url, body, content_type, headers=None):
    request = urllib.request.Request(url, data=body, method='POST',
                                     headers={'Content-Type': content_type, **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def conversions(folder):
    """The conversion page and its endpoints: same-origin, size and type
    guards, uploads stored by content, ids rather than paths, and the page's
    pure helpers under node."""
    import test_dtm_convert as T
    require('conversions' in RV.SCAN_EXCLUDE, 'conversion jobs stay out of the browse scan')
    root = folder / 'conversions'
    httpd = RV.make_server('127.0.0.1', 0, RV.Index(folder / 'none', [], StubCache()), StubCache())
    httpd.convert_root = root
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'
    movie = T.standard()
    try:
        status, body = get(base + '/convert')
        require(status == 200 and b'convert.js' in body, 'conversion page served')
        status, body = get(base + '/')
        require(b'href="/convert"' in body, 'viewer links to the conversion page')
        # The server refuses on the declared length without reading the body.
        import http.client
        connection = http.client.HTTPConnection('127.0.0.1', httpd.server_address[1], timeout=30)
        connection.putrequest('POST', '/api/dtm')
        connection.putheader('Content-Type', 'application/octet-stream')
        connection.putheader('Content-Length', str(RV.UPLOAD_LIMIT + 1))
        connection.endheaders()
        status = connection.getresponse().status
        connection.close()
        require(status == 413, f'oversized upload status {status}')
        status, _ = post(base + '/api/dtm', movie, 'application/octet-stream', {'Origin': 'http://elsewhere.example'})
        require(status == 403, f'cross-site upload status {status}')
        status, _ = post(base + '/api/dtm', movie, 'application/json')
        require(status == 400, f'wrong upload type status {status}')
        status, body = post(base + '/api/dtm', b'not a movie', 'application/octet-stream')
        require(status == 400 and b'Dolphin movie' in body, f'invalid movie status {status}')
        status, body = post(base + '/api/dtm', movie, 'application/octet-stream', {'Origin': base})
        stored = json.loads(body)
        require(status == 201 and stored['analysis']['port'] == 2, f'upload analysed {status} {body[:200]}')
        require((root / 'uploads' / f"{stored['sha256']}.dtm").read_bytes() == movie, 'upload stored by content')
        status, body = get(base + '/api/conversions')
        require(status == 200 and json.loads(body) == {'conversions': []}, 'empty conversion list')
        status, body = get(base + '/api/conversions/options')
        options = json.loads(body)
        require(status == 200 and [x['id'] for x in options['extras']] == ['cstick', 'ucf'], 'registered extras offered')
        for request in ({'dtm': '../../etc/passwd', 'fighter': 'fox', 'course': 'fox-targets', 'time': '9.63'},
                        {'dtm': stored['sha256'], 'fighter': 'fox', 'course': 'fox-targets', 'time': '9.63',
                         'extras': ['unregistered']},
                        {'dtm': stored['sha256'], 'fighter': 'fox', 'course': '/etc', 'time': '9.63'}):
            status, body = post(base + '/api/conversions', json.dumps({'request': request}).encode(), 'application/json')
            require(status == 400, f'rejected conversion request {request}: {status} {body[:200]}')
        status, _ = get(base + '/api/conversions?id=' + 'z' * 64)
        require(status == 400, f'invalid conversion id status {status}')
        status, _ = get(base + '/api/conversions/elsewhere')
        require(status == 404, 'unknown conversion endpoint')
    finally:
        httpd.shutdown()
        httpd.server_close()
    script = (
        "const C = require(process.argv[1]);"
        "const ok = C.parseTime('9.63'), bad = C.parseTime('9.64');"
        "const extras = [{id: 'cstick', default: false}, {id: 'ucf', default: true}];"
        "const auto = C.defaultExtras(extras, {cstick_groups: [5]}, {ucf: false});"
        "const chosen = C.defaultExtras(extras, {cstick_groups: [5]}, {}, {cstick: false});"
        "const done = C.describe({outcome: 6, remaining_slots: [], timer_seconds: 9, timer_subframes: 38, scene_ticks: 703});"
        "console.log(JSON.stringify([ok.ok, ok.cs, bad.ok, auto, chosen, done]));")
    try:
        result = subprocess.run(['node', '-e', script, str(HERE / 'run_view/convert.js')],
                                capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        return {'javascript': 'skipped: no node'}
    require(result.returncode == 0, result.stderr)
    values = json.loads(result.stdout)
    require(values == [True, 963, False, {'cstick': True, 'ucf': False}, {'cstick': False, 'ucf': True},
                       'completed at 9.63'], f'page helpers {values}')
    return {'javascript': True}


def replay(executable, asset_root, folder):
    if executable is None or not executable.is_file() or not (executable.parent / 'build-report.json').is_file():
        return 'skipped: no build'
    cases = R.origin_cases()
    if not cases or not (asset_root / 'GrTFx.dat').is_file() and not asset_root.is_dir():
        return 'skipped: no qualified cases'
    origin = R.Origin(cases[0])
    ticks = 90
    route_json = origin.recorded.to_json()
    with mock.patch.object(RV, 'load_origin', lambda origin_id: origin):
        document = RV.replay(route_json, executable, asset_root, ticks)
    fighter = document['fighter']
    n = document['ticks']
    require(0 < n <= ticks, f'ticks {n}')
    require(all(len(v) == n + 1 for v in fighter.values()), 'every column spans tick 0 to the last tick')
    require(len(document['items']) == n + 1 and len(document['inputs']) == n, 'items per tick, one input per executed pad')
    require(sum(it[0] == RV.MATO_KIND for it in document['items'][0]) == 10, 'ten targets at the start')
    require(document['lines']['initial'] and all(len(l) == 7 for l in document['lines']['initial']), 'lines')
    for tick, slot in document['breaks']:
        require(fighter['broken_targets'][tick] >> slot & 1 and not fighter['broken_targets'][tick - 1] >> slot & 1, 'break ticks')
    require(fighter['match_frames'][-1] >= 0 and document['result']['stop_reason'] in ('horizon', 'completed', 'failed'), 'result')
    silhouette = document['silhouette']
    if silhouette is not None:
        require(len(silhouette) == n + 1, 'a silhouette per tick')
        for tick in (0, n // 2, n):
            figure = silhouette[tick]
            require(len(figure['ecb']) == 8 and figure['ecb'][1] > figure['ecb'][3], 'ECB top above bottom')
            require(figure['hurt'] and all(len(h) == 6 and h[4] > 0 for h in figure['hurt']), 'hurt capsules with radii')
            # Hurt capsules sit on the fighter: within a body length of its position.
            x, y = fighter['x'][tick], fighter['y'][tick]
            require(all(abs(h[0] - x) < 40 and abs(h[1] - y) < 60 for h in figure['hurt']), f'hurt capsules near the fighter at tick {tick}')
        moved = any(silhouette[k]['hurt'][0][:2] != silhouette[k + 1]['hurt'][0][:2] for k in range(n))
        require(moved or n < 2, 'hurt capsules follow the animation')
    silhouette_note = 'present' if silhouette is not None else 'build predates the fighter reply'
    cache = RV.ReplayCache(executable.parent, asset_root, folder=folder / 'cache')
    with mock.patch.object(RV, 'load_origin', lambda origin_id: origin), \
            mock.patch.object(RV, 'pairing_of_setup', lambda setup: ('fox', 'fox-targets')), \
            mock.patch.object(RV, 'stage_document', lambda course, asset_root=None: {'stub': course}):
        partial = cache.document(route_json, ticks=10)
        require(partial['replay']['ticks'] <= 10 and not list((folder / 'cache').glob('*.gz')), 'a partial replay is not cached')
        whole = cache.document(dict(route_json, pads=route_json['pads'][:30]))
        require(cache.summary(whole['route_sha256']) == whole['replay']['result'], 'summary of the cached document')
        again = cache.document(dict(route_json, pads=route_json['pads'][:30]))
        require(again['replay']['result'] == whole['replay']['result'] and again['schema'] == RV.VIEW_SCHEMA, 'cached document reloads')
        require(isinstance(whole['motion_names'], dict), 'motion names ride along')
    return {'origin': origin.id, 'ticks': n, 'breaks': len(document['breaks']), 'silhouette': silhouette_note}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--executable', type=Path, help='a native-gate scene-start-probe; the replay part runs with one')
    parser.add_argument('--report', type=Path)
    args, _ = parser.parse_known_args()
    report = {'claims': claims(), 'lines': lines(), 'pads': pads(), 'motion_names': motion_names(),
              'stages': stages(args.asset_root)}
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        report['envelope'] = envelope(folder)
        report['scan'] = scan(folder)
        report['server'] = server(folder)
        report['records'] = records(folder)
        report['conversions'] = conversions(folder)
        report['replay'] = replay(args.executable, args.asset_root, folder)
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
