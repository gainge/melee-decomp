#!/usr/bin/env python3
"""On-demand, independently verified InputSaver exports.

Exports are local evidence with their own identities. A failed preparation never
creates an attachment and never changes a run's canonical capture status.
"""
from __future__ import annotations

import argparse
import ast
from contextlib import contextmanager
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid

import run_view as V
import route as R
import dtm_intake as I
import extra_codes as X
import lua_annotate as A
import dtm_reference as F
import trace_core as T
from lua_inputs import parse, parse_table, with_pre

sys.path.insert(0, str(V.TT / 'scripts'))
import lua_dolphin as L

ROOT = V.TT / 'local/lua-exports'
INTEGRATION = 'btt.lua-export.v1'
# DTM conversions (lua_convert.py) share this worker so one emulator job runs at
# a time; their jobs search for the recording's gameplay start before export.
CONVERSIONS = V.TT / 'local/conversions'
CONVERT_INTEGRATION = 'btt.lua-convert.v1'
CONVERT_SECONDS = 2400
PARE_ROOT = V.TT / 'local/lua-pare'
PARE_INTEGRATION = 'btt.lua-pare.v1'
ACTIVE = {'queued', 'preparing', 'extracting', 'verifying'}
JOB_SECONDS = 1200
MAX_STORAGE = 8 * 1024**3
MAX_PENDING = 128
ID = re.compile(r'^[0-9a-f]{64}$')
# InputSaver's first record (buffer slot 169) is this scene tick's input.
FIRST_INPUT = 85

# The game seeds its RNG from OSGetTick() during boot (gmmain, 0x8015FF9C), so
# each Dolphin build and setup boots to its own RNG, and a table played on
# another emulator would not meet the one it was verified with. An origin's seed
# is the RNG its capture held on entering gm_801B6428, which sets up the Target
# Test match once on leaving the CSS (dtm_reference: before_course_setup); the
# native engine starts from it. The seed code stores it at that function's
# epilogue (lwz r0,0x1C(r1)). Nothing in the function draws, so on the
# generated capture boot the store rewrites the value already there.
SEED_NAME = 'Set RNG Seed'


def seed_code(seed):
    if type(seed) is not int or not 0 <= seed < 1 << 32:
        raise ValueError('invalid RNG seed')
    return {'name': SEED_NAME, 'lines': [
        'C21B65BC 00000004',
        f'3C60{seed >> 16:04X} 6063{seed & 0xFFFF:04X}',   # lis/ori r3, seed
        '3C80804D 80845F94',                                # r4 = HSD_RandSeedPtr
        '90640000 8001001C',                                # *r4 = r3; replaced instruction
        '60000000 00000000']}


def playback_codes(origin, extras=()):
    """What a table from `origin` plays with: the pairing codes, the origin's
    seed, then registered extras."""
    fighter, course = V.pairing_of_setup(origin.setup)
    return (I.gecko_for(fighter, course, ibg=origin.ibg, rng_codes=origin.rng_codes) + [seed_code(origin.seed)]
            + [X.registered(name) for name in X.normalize(extras)])


def code_parts(fighter, course, codes):
    """(ibg, rng_codes, seed, extras) of a playback code list, which is the pairing
    codes in one mode, an optional seed code (None without one) and registered
    extras; raises for anything else. Tables exported before the seed code have none."""
    for ibg, rng_codes in ((True, True), (False, True), (True, False), (False, False)):
        if rng_codes and fighter not in I.rng_steer.FIGHTERS:
            continue
        base = I.gecko_for(fighter, course, ibg=ibg, rng_codes=rng_codes)
        if codes[:len(base)] == base:
            break
    else:
        raise ValueError('codes do not start with the pairing codes')
    rest, seed = codes[len(base):], None
    if rest and isinstance(rest[0], dict) and rest[0].get('name') == SEED_NAME:
        lines = rest[0].get('lines')
        try:
            words = ''.join(lines[1].split())
            seed = int(words[4:8] + words[12:16], 16)
        except (TypeError, IndexError, AttributeError, ValueError):
            raise ValueError('malformed RNG seed code') from None
        if rest[0] != seed_code(seed):
            raise ValueError('malformed RNG seed code')
        rest = rest[1:]
    extras = X.extras_of(fighter, course, I.gecko_for(fighter, course) + rest)
    if (ibg or rng_codes) and extras:
        raise ValueError('extra codes apply to standard origins only')
    return ibg, rng_codes, seed, extras


def origin_startup_rng(origin):
    """The RNG the origin's capture held when its first scene tick began."""
    case = json.loads(Path(origin.case_path).read_text())
    return I.read_json(R._verified(R._artifact(case, 'boundary_observations')))['startup']['rng']


def check_startup_rng(origin, result, what):
    expected, observed = origin_startup_rng(origin), result['startup']['rng']
    if observed != expected:
        raise ValueError(f'{what} began the match with RNG {observed}, not the origin\'s {expected}; '
                         'the seed code did not take effect')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def write_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + f'.{uuid.uuid4().hex}.tmp')
    temporary.write_bytes(canonical(value) + b'\n')
    temporary.replace(path)


@contextmanager
def lock(root, name, blocking=True):
    root.mkdir(parents=True, exist_ok=True)
    with (root / name).open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        yield handle


def sources(entry=None):
    """The code a job executes: `entry` (this exporter by default) and every
    project module it imports, plus the runner script and runtime patches."""
    # Export uses the viewer's route/evidence helpers, never stage_document's
    # rendering imports. Those pull in search/model tools unrelated to Lua.
    excluded = {'native/run_view.py': {'stage_view', 'virtual_stage'}}
    directories = (V.HERE, V.TT / 'scripts')
    pending, found = [Path(entry or __file__).resolve()], {}
    while pending:
        path = pending.pop()
        name = str(path.relative_to(V.TT))
        if name in found:
            continue
        data = found[name] = path.read_bytes()
        for node in ast.walk(ast.parse(data)):
            imports = ([item.name for item in node.names] if isinstance(node, ast.Import) else
                       [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
            for module in imports:
                if module in excluded.get(name, set()):
                    continue
                for directory in directories:
                    candidate = directory / (module.replace('.', '/') + '.py')
                    if candidate.is_file():
                        pending.append(candidate)
    for name in ('scripts/lua_export_runner.lua', 'scripts/linux-host/lua-headless.patch',
                 'scripts/linux-host/input-runner-pre.patch'):
        found[name] = (V.TT / name).read_bytes()
    return dict(sorted(found.items()))


def fingerprint(entry=None):
    return {name: sha(data) for name, data in sources(entry).items()}


def job_dir(identifier, root=ROOT):
    if not ID.fullmatch(identifier):
        raise ValueError('invalid export identity')
    return Path(root) / identifier


def status(identifier, root=ROOT):
    path = job_dir(identifier, root) / 'status.json'
    if not path.is_file():
        raise FileNotFoundError('unknown Lua export')
    value = json.loads(path.read_text())
    if value['state'] == 'ready':
        try:
            coverage = json.loads(path.with_name('format.json').read_text())
            horizon = value['endpoint']['scene_ticks']
            covered = coverage.get('endpoint_scene_tick') == horizon and coverage['duration'] >= horizon - 84
        except (OSError, ValueError, KeyError, TypeError):
            covered = False
        if not covered:
            return value | {'state': 'blocked', 'outcome_verified': False,
                            'message': 'Prepare Lua export again to verify that the final frame is included'}
    return value


def update(folder, state, message, **fields):
    old = json.loads((folder / 'status.json').read_text()) if (folder / 'status.json').exists() else {}
    value = old | fields | {'id': folder.name, 'state': state, 'message': message, 'updated': time.time()}
    write_json(folder / 'status.json', value)
    return value


def endpoint(result):
    row = result['samples'][-1]
    core = T.reference_core(row)
    targets = sorted(item['target_slot'] for item in row['entities'] if 'target_slot' in item)
    if any(slot not in range(199, 209) for slot in targets) or len(targets) != core['targets'][1]:
        raise ValueError('endpoint target inventory is inconsistent')
    return {key: core[key] for key in ('outcome', 'match_frames', 'timer_seconds', 'timer_subframes')} | {
        'scene_ticks': row['tick'], 'remaining_slots': targets,
        'fighter': core['kind'], 'stage': core['stage']}


def compare(expected, observed):
    differences = {key: {'expected': value, 'observed': observed.get(key)}
                   for key, value in expected.items() if observed.get(key) != value}
    return {'matched': not differences, 'differences': differences}


def read_document(path):
    with path.open('rb') as handle:
        data = handle.read(4_000_001)
    if len(data) > 4_000_000:
        raise ValueError('run or route exceeds 4 MB')
    document = json.loads(data)
    route = document.get('route') if document.get('schema') == V.RUN_SCHEMA else document
    if not isinstance(route, dict) or set(route) != {'schema', 'origin', 'pads'}:
        raise ValueError('route must record only schema, origin and pads; undocumented overrides are not exportable')
    R.Route.from_json(route)
    if document.get('schema') == V.RUN_SCHEMA:
        V.validate_run(document)
    for key in ('overrides', 'native_overrides', 'rng_override', 'virtual_stage', 'setup_override'):
        if document.get(key):
            raise ValueError(f'unregistered capture-equivalent override: {key}')
    return data, route


def snapshot_origin(case_data):
    case, files = json.loads(case_data), {}
    with tempfile.TemporaryDirectory(prefix='btt-lua-origin-') as temporary:
        temporary = Path(temporary)
        for role, filename in (('movie', 'movie.dtm'), ('boundary_observations', 'observations.json.gz')):
            entry = R._artifact(case, role)
            content = I.locate(entry['path']).read_bytes()
            if sha(content) != entry['sha256']:
                raise ValueError(f'origin artifact changed: {role}')
            if role == 'boundary_observations' and not content.startswith(b'\x1f\x8b'):
                content = gzip.compress(content, mtime=0)
            name = 'origin/' + filename
            files[name] = content
            target = temporary / name
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(content)
            entry.update(path=str(target), sha256=sha(content))
        case_path = temporary / 'case.json'
        write_json(case_path, case)
        origin = R.Origin(case_path)
        for role, filename in (('movie', 'movie.dtm'), ('boundary_observations', 'observations.json.gz')):
            R._artifact(case, role)['path'] = 'origin/' + filename
    return origin, case, files


def reference(route, origin):
    evidence = V.evidence_for(R.Route.from_json(route).sha256())
    if not evidence.get('capture') or not evidence.get('validation'):
        return None
    record_path = V.resolve_path(evidence['capture'])
    validation_path = V.resolve_path(evidence['validation'])
    record, validation = json.loads(record_path.read_text()), json.loads(validation_path.read_text())
    if validation.get('status') not in ('matched_terminal', 'matched_interval') or record.get('route_sha256') != R.Route.from_json(route).sha256():
        return None
    if record.get('setup') != origin.setup or record.get('origin') != origin.id:
        return None
    if validation.get('capture_status') != 'observed' or validation.get('input_alignment', {}).get('status') != 'aligned':
        return None
    case_path = I.locate(validation['case_file'])
    case = json.loads(case_path.read_text())
    if tuple(case['origin']['initialization'].get(mode, False) for mode in ('ibg', 'rng_codes')) != (origin.ibg, origin.rng_codes):
        return None
    if case['origin']['setup'] != origin.setup or any(case['origin']['initialization'][key] != value
            for key, value in (('seed', origin.seed), ('clock', origin.clock))):
        return None
    entries = {a['role']: a for a in case['artifacts']}
    result_path = R._verified(entries['boundary_observations'])
    movie_path = R._verified(entries['movie'])
    result = I.read_json(result_path)
    if result.get('status') != 'observed':
        return None
    F.input_mapping(result, movie_path.read_bytes())
    rows = result['samples']
    pads = R.Route.from_json(route).pads
    if len(rows) > len(pads) or (not result.get('terminal_outcome') and len(rows) != len(pads)):
        return None
    if any(bytes.fromhex(row['raw'])[:11] != origin._sample(origin._group(pad))[:11]
           for row, pad in zip(rows, pads)):
        return None
    files = {'capture.json': record_path.read_bytes(), 'validation.json': validation_path.read_bytes(),
             'case.json': case_path.read_bytes(), 'result.json.gz': gzip.compress(canonical(result), mtime=0)}
    return {'kind': 'observed_reference', 'endpoint': endpoint(result),
            'files': {name: sha(data) for name, data in files.items()}}, files


def prepare(path, build_dir=V.DEFAULT_BUILD, root=ROOT, start=True, retry=False):
    root = Path(root).resolve()
    data, route_json = read_document(Path(path))
    route = R.Route.from_json(route_json)
    executed = sources()
    if {name: sha(content) for name, content in executed.items()} != LOADED_SOURCES:
        raise ValueError('Export code changed during preparation; prepare again to use the current version')
    identity = {'integration': INTEGRATION, 'route': route.sha256(),
                'sources': {name: sha(content) for name, content in executed.items()}}
    files = {'source.json': data, 'route.json': canonical(route_json)}
    error = None
    try:
        case_data = V.origin_case(route.origin_id).read_bytes()
        origin, case, origin_files = snapshot_origin(case_data)
        initialization = case['origin']['initialization']
        if set(initialization) - {'seed', 'seed_phase', 'recipe', 'clock', 'ibg', 'rng_codes'}:
            raise ValueError('origin has unregistered initialization overrides')
        fighter, course = V.pairing_of_setup(origin.setup)
        codes = playback_codes(origin)
        installed, manifest = L.runtime()
        identity.update(origin=sha(case_data), runtime=manifest['identity'], setup=origin.setup,
                        clock=origin.clock, codes=codes)
        files['origin-original.json'] = case_data
        # The queued job owns the movie and calibration observations it will
        # read, even if an origin is replaced during ongoing search.
        files.update(origin_files)
        files['runtime.json'] = canonical(manifest)
        identity['game'] = next(a['sha256'] for a in case['artifacts'] if a['role'] == 'game')
        try:
            found = reference(route_json, origin)
        except (OSError, ValueError, KeyError, StopIteration) as exc:
            found = None
            identity['reference_unavailable'] = str(exc)
        if found:
            expected, reference_files = found
            files.update({'reference/' + k: v for k, v in reference_files.items()})
            identity['reference'] = expected
        else:
            identity['reference'], native_files = native_snapshot(build_dir, origin.setup)
            files.update(native_files)
        files['origin.json'] = canonical(case)
        identity['pairing'] = [fighter, course]
    except (OSError, ValueError, KeyError, StopIteration) as exc:
        error = f'{type(exc).__name__}: {exc}'
        identity['unavailable'] = error
    return enqueue(root, identity, files, executed, error, start, retry,
                   route_sha256=route.sha256(), source_sha256=sha(data), source_path=str(Path(path).resolve()))


def native_snapshot(build_dir, setup):
    from runtime_backend import package_recipes

    build = Path(build_dir)
    native = (build / 'scene-start-probe').read_bytes()
    report = (build / 'build-report.json').read_bytes()
    digest = sha(native)
    recorded = [v for k, v in json.loads(report).get('iteration_executables', {}).items()
                if Path(k).name == 'scene-start-probe']
    if recorded and digest not in recorded:
        raise ValueError('native build and its build report disagree')
    _, recipes = package_recipes(V.ASSET_ROOT, setup)
    assets = {name: L.dl.sha256(V.ASSET_ROOT / name) for name in sorted({name for _, _, names in recipes for name in names})}
    return ({'kind': 'native_prediction', 'executable': digest, 'build': sha(report), 'assets': assets},
            {'native/scene-start-probe': native, 'native/build-report.json': report})


def enqueue(root, identity, files, executed, error, start=True, retry=False, **fields):
    """Snapshot a prepared job under its identity and queue it, or return the
    existing job with that identity. A retry keeps the previous attempt's
    evidence under history/."""
    root = Path(root).resolve()
    identifier = sha(canonical(identity))
    folder = job_dir(identifier, root)
    with lock(root, 'queue.lock'):
        if folder.exists():
            previous = status(identifier, root)
            if previous['state'] == 'ready':
                try:
                    download(identifier, root)
                except (OSError, ValueError):
                    previous = update(folder, 'blocked', 'Verified Lua artifact changed or is missing; retry preparation',
                                      outcome_verified=False)
            if not retry or previous['state'] not in ('blocked', 'interrupted'):
                if start and previous['state'] in ACTIVE:
                    wake(root)
                return previous
        if sum(status(p.name, root)['state'] in ACTIVE for p in jobs(root)) >= MAX_PENDING:
            raise ValueError('Lua export queue is full')
        if storage(root) > MAX_STORAGE:
            raise ValueError('Lua export storage limit reached; remove old export jobs before preparing more')
        if folder.exists():
            # Keep the previous evidence; retrying is an explicit POST/CLI action.
            history = root / 'history'
            history.mkdir(exist_ok=True)
            folder.rename(history / f'{identifier}-{time.time_ns()}')
        destination = folder
        folder = root / f'.snapshot-{uuid.uuid4().hex}'
        folder.mkdir()
        for name, content in files.items():
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        if not error:
            case = json.loads((folder / 'origin.json').read_text())
            for entry in case['artifacts']:
                if entry['path'].startswith('origin/'):
                    entry['path'] = str(destination / entry['path'])
            write_json(folder / 'origin.json', case)
        for name, content in executed.items():
            target = folder / 'executed' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        write_json(folder / 'snapshot.json', {str(p.relative_to(folder)): L.dl.sha256(p)
                   for p in folder.rglob('*') if p.is_file()})
        write_json(folder / 'identity.json', identity)
        value = update(folder, 'blocked' if error else 'queued', error or 'Waiting for the Lua export worker',
                       created=time.time(), outcome_verified=False, **fields)
        value['id'] = identifier
        write_json(folder / 'status.json', value)
        folder.rename(destination)
    if start and not error:
        wake(root)
    return value


def storage(root):
    return sum(p.stat().st_size for p in Path(root).rglob('*') if p.is_file() and not p.is_symlink())


def wake(root=ROOT):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    service = os.environ.get('BTT_LUA_EXPORT_SERVICE')
    shared = root in (ROOT.resolve(), CONVERSIONS.resolve(), PARE_ROOT.resolve())
    if shared:
        # The default worker serves every default queue (job_roots).
        root = ROOT.resolve()
        root.mkdir(parents=True, exist_ok=True)
    if service and shared:
        if service != 'btt-lua-export.service':
            raise ValueError('unexpected Lua export service name')
        try:
            subprocess.run(['systemctl', '--user', 'start', '--no-block', service], check=True,
                           stdout=subprocess.DEVNULL, timeout=10)
        except subprocess.SubprocessError as error:
            raise ValueError(f'Lua export worker service could not start: {error}') from error
        return
    # A separate session survives viewer restarts. flock, not a PID file,
    # serializes workers, including simultaneous POSTs from multiple clients.
    with (root / 'worker.log').open('ab') as log:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--root', str(root), 'worker'],
                         cwd=V.ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         start_new_session=True, close_fds=True)


def check_native_assets(assets):
    for name, digest in assets.items():
        if L.dl.sha256(V.ASSET_ROOT / name) != digest:
            raise ValueError(f'native asset changed since preparation: {name}')


def prediction(folder, origin, route):
    identity = json.loads((folder / 'identity.json').read_text())
    assets = identity['reference']['assets']
    check_native_assets(assets)
    executable = folder / 'native/scene-start-probe'
    executable.chmod(0o700)
    with R.RouteSession(executable, V.ASSET_ROOT, origin) as session, R.RouteServer(session) as server:
        packages = {name: L.dl.sha256(path) for name, path in session.packages.items()}
        state = server.step(route.pads)
        check_native_assets(assets)
    write_json(folder / 'native-packages.json', packages)
    write_json(folder / 'native-prediction.json', state)
    return {key: state[key] for key in ('outcome', 'match_frames', 'timer_seconds', 'timer_subframes')} | {
        'scene_ticks': state['tick'], 'remaining_slots': [199 + i for i in range(10) if not state['broken_targets'] >> i & 1],
        'fighter': origin.setup['fighter'], 'stage': origin.setup['stage']}


def lagging_productions(result, movie):
    """Productions whose sample is the poll group before the one the playback
    cursor reports. Where the emulated poll clock jitters, the cursor can
    already have moved past the group the game sampled; equal neighbouring
    groups hide this, a pad change on that boundary exposes it. Their
    sequence numbers, and the result with each attributed to the group it read."""
    lagging, productions = [], []
    for production in result['raw_productions']:
        start = production['movie']['payload_byte'] // 8 - 4
        origin = bytes.fromhex(production['origin'])
        raw = bytes.fromhex(production['raw'])

        def reads(first):
            return first >= 0 and all(
                F.sdk_sample(movie[256 + 8 * (first + p):264 + 8 * (first + p)], origin[12 * p:12 * p + 12])
                == raw[12 * p:12 * p + 11] for p in range(4))
        if not reads(start) and reads(start - 4):
            lagging.append(production['sequence'])
            production = dict(production, movie=dict(production['movie'],
                                                     payload_byte=production['movie']['payload_byte'] - 32))
        productions.append(production)
    return lagging, dict(result, raw_productions=productions)


def offsets(result, movie):
    """The movie record each scene tick consumed. Scheduling only: whether the
    game consumed the route's own pads is aligned()'s check."""
    _, result = lagging_productions(result, movie)
    mapping = F.input_mapping(result, movie)
    if any(len(row['sources']) != 1 for row in mapping):
        raise ValueError('Lua runtime merged controller polls; source scheduling is ambiguous')
    return [row['sources'][0]['movie_indices'][0] for row in mapping]


def aligned(result, pads, origin):
    for row, pad in zip(result['samples'], pads):
        if bytes.fromhex(row['raw'])[:11] != origin._sample(origin._group(pad))[:11]:
            return row['tick']
    return None


def movie_for(origin, pads, prefix, schedule, calibrated_origin):
    if origin.pad_origin[2:8] != calibrated_origin[2:8]:
        raise ValueError('Lua runtime controller calibration differs from the route origin')
    payload = bytearray(prefix)
    for i, pad in enumerate(pads):
        count = schedule[i + 1] - schedule[i]
        if count <= 0 or count % 4:
            raise ValueError('invalid measured source poll schedule')
        payload += (pad.record + origin.neutral().record * 3) * (count // 4)
    return L.movie_header(origin.movie, len(payload) // 8) + payload


def retain_trial(directory, result):
    if result:
        (directory / 'observations.json.gz').write_bytes(gzip.compress(canonical(result), mtime=0))
    # Traces, settings, extracted tables, movies and logs are evidence. Copies
    # of runtime assets, shader caches and executable hard links are scratch.
    for name in ('User', 'dolphin-emu-nogui'):
        path = directory / name
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    for path in (directory / 'Sys').iterdir() if (directory / 'Sys').exists() else ():
        if path.name != 'Scripts':
            shutil.rmtree(path) if path.is_dir() else path.unlink()


def saver_sample(row):
    """InputSaver's record layout from the consumed SDK pad and HSD master sticks."""
    raw, master = bytes.fromhex(row['raw']), bytes.fromhex(row['master'])
    buttons = int.from_bytes(raw[:2], 'big')
    flags = R.CONNECTED | sum(flag for flag, sdk in F.BUTTONS.items() if buttons & sdk)
    # The pinned Gecko hook rotates SDK L/R into the opposite DTM bit slots.
    # Match its buffer convention so the upstream saver handles the tail exactly
    # like the samples recorded by the hook.
    left, right = R.BUTTONS['L'], R.BUTTONS['R']
    flags = (flags & ~(left | right)) | ((flags & left) << 1) | ((flags & right) >> 1)
    return flags.to_bytes(2, 'little') + raw[6:8] + bytes((axis + 128) % 256 for axis in master[24:28])


def extraction_request(result, pre_from=None):
    """The saver's extraction request: the endpoint, a final tick the hook may
    have missed, and the observed samples of ticks `pre_from`..84 for `pre`."""
    rows = result['samples']
    last = rows[-1]
    count = last['gameplay']['input_saver_count']
    missing = len(rows) > 1 and count == rows[-2]['gameplay']['input_saver_count']
    if missing:
        previous = rows[-2]
        if previous['gameplay']['input_saver_last'] != saver_sample(previous).hex():
            raise ValueError('final input cannot be reconstructed consistently with the InputSaver hook')
    sample = saver_sample(last)
    pre = ''
    if pre_from is not None:
        if [row['tick'] for row in rows[pre_from - 1:FIRST_INPUT - 1]] != list(range(pre_from, FIRST_INPUT)):
            raise ValueError('source playback did not observe every pre-run tick')
        samples = []
        for row in rows[pre_from - 1:FIRST_INPUT - 1]:
            # The hook records the countdown too; the saver just never reads it.
            if row['gameplay']['input_saver_last'] != saver_sample(row).hex():
                raise ValueError(f"pre-run input at tick {row['tick']} cannot be reconstructed consistently "
                                 'with the InputSaver hook')
            data = saver_sample(row)
            samples.append('{%d,%d}' % (int.from_bytes(data[:4], 'big'), int.from_bytes(data[4:], 'big')))
        pre = ',pre={%s}' % ','.join(samples)
    return ("return {scene_frame=%d,count=%d,append_final=%s,high=%d,low=%d%s}" %
            (last['tick'], count, str(missing).lower(),
             int.from_bytes(sample[:4], 'big'), int.from_bytes(sample[4:], 'big'), pre))


def pre_run_ticks(pads, neutral):
    """Ticks before the table's first input whose pads are not neutral."""
    return [tick for tick, pad in enumerate(pads[:FIRST_INPUT - 1], 1) if pad != neutral]


def pre_ticks(frames):
    ticks = tick_ranges(range(FIRST_INPUT - frames, FIRST_INPUT))
    return ('tick ' if frames == 1 else 'ticks ') + ticks


def tick_ranges(ticks):
    spans = []
    for tick in ticks:
        if spans and spans[-1][1] == tick - 1:
            spans[-1][1] = tick
        else:
            spans.append([tick, tick])
    return ', '.join(str(a) if a == b else f'{a}-{b}' for a, b in spans)


def following(source, replay):
    """How a replay follows the source playback tick by tick: whether the targets stand as the source's
    on every tick, and on how many ticks the fighter stands where the source's did."""
    rows = list(zip(source['samples'], replay['samples']))
    whole = len(source['samples']) == len(replay['samples'])
    return {'ticks': len(source['samples']),
            'targets': whole and all(a['gameplay']['targets'] == b['gameplay']['targets'] for a, b in rows),
            'positions': sum(a['gameplay']['fighter']['position'] == b['gameplay']['fighter']['position'] for a, b in rows)}


def input_coverage(commands, extraction, horizon):
    duration = sum(command[1] for command in commands)
    expected = extraction['recorded_frames'] + int(extraction['appended_final'])
    if duration != expected or duration < horizon - 84:
        raise ValueError(f'Lua input table ends before the requested endpoint: {duration} inputs for scene tick {horizon}')
    return {'duration': duration, 'recorded_frames': extraction['recorded_frames'],
            'appended_final': extraction['appended_final'], 'endpoint_scene_tick': horizon}


def trial(folder, name, movie, codes, config, identity, setup, ticks, extract=False, pre_from=None):
    directory, result = folder / name, {}
    files = {'export-config.lua': "return {mode='%s',sheik=%s}" % (config, str(identity['pairing'][0] == 'sheik').lower())}
    if config in ('replay', 'playback'):
        files['Sys/Scripts/inputfiles/export.lua'] = (folder / 'inputs.lua').read_bytes()
    script = (folder / 'executed/scripts/lua_export_runner.lua').read_text()
    try:
        with L.Trial(directory, movie, codes, script, config in ('boot', 'replay', 'playback'), files, identity['runtime']) as runtime:
            L.Runner(runtime, {'input_saver': extract, 'ibg': L.dl.IBG in codes}).run(result, ticks, setup, 30)
            if config == 'boot':
                body = runtime.observer.payload()
                (directory / 'recorded.dtm').write_bytes(L.movie_header(movie, len(body) // 8) + body)
            if config in ('replay', 'playback') and any(row['movie_consumption']['play_mode'] == 2 for row in result['samples']):
                raise ValueError('movie playback remained active during Lua gameplay')
            if extract:
                (directory / 'extract.request').write_text(extraction_request(result, pre_from))
                for address in (L.cg.PRODUCE[0], L.cg.TICK_END[0]):
                    runtime.rsp.breakpoint(address, on=False)
                runtime.rsp.send('c')
                deadline = time.monotonic() + 10
                while not (directory / 'extracted.json').exists():
                    if (directory / 'lua-error.txt').exists():
                        raise ValueError((directory / 'lua-error.txt').read_text()[:2000])
                    if time.monotonic() > deadline:
                        raise ValueError('InputSaver failed to extract before the deadline; see trial logs')
                    time.sleep(.05)
                extracted = json.loads((directory / 'extracted.json').read_text())
                if extracted['scene_frame'] != len(result['samples']):
                    raise ValueError('InputSaver crossed the requested endpoint')
            if (directory / 'lua-error.txt').exists():
                raise ValueError((directory / 'lua-error.txt').read_text()[:2000])
    finally:
        if directory.exists():
            retain_trial(directory, result)
    return result


def metadata(identity, expected, annotated=False, pre_frames=0):
    fighter, course = identity['pairing']
    setup = {key: identity[key] for key in ('pairing', 'clock', 'runtime', 'setup', 'codes', 'game')}
    setup['endpoint'] = expected
    lines = [
        'Target Test — Lua outcome verified (not full-trace verification)',
        'BTT playback: ' + canonical(setup).decode(),
        f'Route SHA-256: {identity["route"]}', f'Pairing: {fighter} on {course}',
        f'Expected endpoint: {json.dumps(expected, sort_keys=True)}',
        f'Reference: {identity["reference"]["kind"]}',
        *(['Expected endpoint is the claimed time, reached in Dolphin by the source playback and an',
           'independent replay. Codes after the pairing and seed codes are not native or capture evidence.']
          if identity['reference']['kind'] == 'claimed_dolphin' else []),
        *([A.LEGEND] if annotated else []),
        f'Tested runtime identity: {identity["runtime"]}',
        'TASLabz/dolphin-lua-core d5b0f9ee0ef03881a04480d60a7337267785c9d4',
        'tauKhan1/ssbm-lua-core-and-replay-system 6b227704a20922fdab54b0c4f5560e46a5b234e0,',
        'input_runner.lua with the pre-run patch (scripts/linux-host/input-runner-pre.patch).',
        *([f'This table has a pre field: the inputs of {pre_ticks(pre_frames)}, before its first input.',
           'Only the patched input_runner.lua plays it (the run viewer offers it beside this file); the',
           'unpatched upstream runner ignores pre, and this run does not reproduce without it.']
          if pre_frames else []),
        f'Initialization: Melee NTSC 1.02; clock {identity["clock"]}; costume {identity["setup"]["costume"]}; port 1.',
        'Use the pinned runtime/modules and the documented cold boot. No private savestate is required.',
        'Place this file at Sys/Scripts/inputfiles/export.lua. Load input_runner and Melee_core.',
        'On start: input_runner.interpretInputFile("export"); Melee_core.timerRestart().',
        'On each callback: Melee_core.timerUpdate(); during the BTT scene, countdown included, call',
        'input_runner.executeInputs(Melee_core.timerCurrentFrame() + 1).',
        'An input set during one scene frame is consumed on the next tick, so each table frame is one tick\'s',
        'input, from tick 85; do not trim the table. timerNextInput() is a tick off on some pairings.',
        'Index 1 is tick 85; indices 0 and below read pre backwards from run start (index 0 is tick 84).',
        'Movie playback must be inactive during gameplay. Four standard GC ports; neutral host controls.',
        'InputSaver is required for extraction only. Disable it for replay.',
        'Sheik: hold A through stage load.' if fighter == 'sheik' else 'Select the recorded fighter and course using the codes below.',
        'Setup and reproducible boot: research/target-test/lua-exports.md in the melee-decomp project.',
        *([f'{SEED_NAME} gives the match the RNG this run was verified with, whatever Dolphin build or',
           'menu path led there; without it, runs that use randomness can play out differently.']
          if any(code['name'] == SEED_NAME for code in identity['codes']) else []),
        'Required Gecko codes (enable only these during playback):',
    ]
    for code in identity['codes']:
        lines += ['$' + code['name'], *code['lines']]
    return '\n'.join('-- ' + line for line in lines) + '\n\n'


def load_checked(folder, loaded=None, entry=None):
    """A job's identity once its snapshot, executing code, runtime and game
    image are what it was prepared with; and the installed runtime."""
    identity = json.loads((folder / 'identity.json').read_text())
    if sha(canonical(identity)) != folder.name:
        raise ValueError('export identity changed')
    for name, digest in json.loads((folder / 'snapshot.json').read_text()).items():
        if L.dl.sha256(folder / name) != digest:
            raise ValueError(f'export snapshot changed: {name}')
    loaded = LOADED_SOURCES if loaded is None else loaded
    if identity['sources'] != loaded or loaded != fingerprint(entry):
        raise ValueError('Export code changed after this job was prepared; prepare again to use the current version')
    installed, _ = L.runtime(identity['runtime'])
    if L.dl.sha256(L.dl.iso()) != identity['game']:
        raise ValueError('game image differs from the origin')
    return identity, installed


def calibrate(folder, origin, codes, identity, installed):
    """The Lua runtime's boot prefix and poll schedule for this origin, and the
    InputSaver code that extraction adds."""
    boot = L.movie_header(origin.movie, 4) + origin.neutral().record * 4
    calibration = trial(folder, 'calibration', boot, codes, 'boot', identity, origin.setup, 4)
    check_startup_rng(origin, calibration, 'The Lua boot')
    recorded = (folder / 'calibration/recorded.dtm').read_bytes()
    initial = offsets(calibration, recorded)
    # The usual gap between ticks: one tick of the few may take a poll more or fewer than its
    # neighbours, and the source pass reschedules round that; it cannot work from another stride.
    gaps = [b - a for a, b in zip(initial, initial[1:])]
    first, stride = initial[0], max(set(gaps), key=gaps.count)
    if stride != 16:
        raise ValueError(f'unqualified Lua poll stride {stride}')
    ini = (installed / 'upstream/Sys/GameSettings/GALE01.ini').read_text()
    saver = ini.split('$InputSaver\n')[1].split('$')[0].strip().splitlines()
    return {'boot': boot, 'calibration': calibration, 'first': first, 'stride': stride,
            'prefix': recorded[256:256 + first * 8], 'saver': saver}


def source_pass(folder, origin, pads, horizon, codes, identity, cal, label='source', schedule=None,
                message='Playing the source and extracting inputs'):
    """Play `pads` with InputSaver, rescheduling until the consumed inputs are
    the pads; the source result, its trial name and the schedule it used."""
    padded = tuple(pads[:horizon]) + (origin.neutral(),) * 100
    held = pre_run_ticks(pads[:horizon], origin.neutral())
    first, stride = cal['first'], cal['stride']
    schedule = list(schedule or [first + i * stride for i in range(len(padded) + 1)])
    while len(schedule) <= len(padded):
        schedule.append(schedule[-1] + stride)
    for attempt in range(4):
        update(folder, 'extracting', f'{message} (attempt {attempt + 1}/4)')
        movie = movie_for(origin, padded, cal['prefix'], schedule, bytes.fromhex(cal['calibration']['startup']['origin']))
        name = f'{label}-{attempt + 1}'
        source = trial(folder, name, movie, codes + [('InputSaver', cal['saver'])], 'extract', identity,
                       origin.setup, horizon, extract=True, pre_from=held[0] if held and horizon >= FIRST_INPUT else None)
        observed = offsets(source, movie)
        shifted = aligned(source, pads, origin)
        write_json(folder / f'{name}/alignment.json', {'first_shifted_tick': shifted, 'offsets': observed})
        if shifted is None:
            return source, name, schedule
        schedule = observed
        while len(schedule) <= len(padded):
            schedule.append(schedule[-1] + stride)
    raise ValueError(f'source playback is shifted at tick {shifted} after four scheduling attempts')


def saver_pre(folder, name):
    """The `pre` commands the saver made of the source pass's pre-run ticks.
    Leading idle frames are dropped: the saver reads them as neutral, which is
    what a table plays before its pre-run inputs."""
    path = folder / name / 'Sys/Scripts/inputfiles/pre.lua'
    if not path.is_file():
        return []
    pre = parse(path.read_text())
    while pre and pre[0][0] == 'idle':
        pre.pop(0)
    return pre


def replay_failure(comparison, follows, held, pre_frames):
    """Why a replay is not the route, or None. Inputs before run start lead the
    message: they are the first suspect whenever a route has them."""
    if comparison['matched'] and follows['targets'] and follows['positions'] == follows['ticks']:
        return None
    # The endpoint alone passes a short route replayed a tick off: a table is the route when the replay
    # goes where the source playback went.
    problem = ('changed the outcome, timer or targets: ' + json.dumps(comparison['differences'])
               if not comparison['matched'] else
               f"reaches the endpoint by another way: the fighter stands where the source's did on "
               f"{follows['positions']} of {follows['ticks']} ticks")
    if not held:
        return f'Lua replay {problem}'
    carried = (f"the table's pre field plays {pre_ticks(pre_frames)}" if pre_frames else
               'InputSaver reads them all as neutral, so the table has no pre field')
    return f'The route has inputs before tick {FIRST_INPUT} (ticks {tick_ranges(held)}); {carried}. Lua replay {problem}'


def finish(folder, identity, origin, pads, expected, source, name, cal, codes):
    """Extract the verified table from a matching source pass, replay it in a
    fresh process without InputSaver, and publish it when the replay agrees."""
    horizon = expected['scene_ticks']
    body = (folder / name / 'Sys/Scripts/inputfiles/inputs.lua').read_text()
    extraction = json.loads((folder / name / 'extracted.json').read_text())
    if extraction['count'] <= 169:
        raise ValueError('Upstream InputSaver starts at buffer slot 169; this horizon ends before any exportable inputs')
    commands = parse(body)
    coverage = input_coverage(commands, extraction, horizon)
    pre = saver_pre(folder, name)
    pre_frames = sum(command[1] for command in pre)
    if pre and not L.runtime(identity['runtime'])[1].get('runner_patch_sha256'):
        raise ValueError('the Lua runtime cannot play pre-run inputs; install it again with build_lua_dolphin.py')
    body = with_pre(body, pre)
    write_json(folder / 'format.json', coverage | {'commands': len(commands),
                                      'saver_start_index': 169, 'replay_callback': 'timerCurrentFrame() + 1',
                                      'pre': {'commands': len(pre), 'frames': pre_frames,
                                              'first_tick': FIRST_INPUT - pre_frames} if pre else None})
    (folder / 'inputs.lua').write_text(body)
    update(folder, 'verifying', 'Replaying the extracted table in a fresh process without InputSaver')
    replay = trial(folder, 'replay', cal['boot'], codes, 'playback', identity, origin.setup, horizon)
    if source['startup']['rng'] != replay['startup']['rng']:
        raise ValueError('independent replay boot RNG differs from source playback')
    comparison, follows = compare(expected, endpoint(replay)), following(source, replay)
    changed = [a['tick'] for a, b in zip(source['samples'], replay['samples']) if a['raw'][:22] != b['raw'][:22]]
    held = pre_run_ticks(pads[:horizon], origin.neutral())
    write_json(folder / 'normalization.json', {'changed_consumed_input_ticks': changed,
               'startup_non_neutral_ticks': held,
               'source_analog_trigger_ticks': [i + 1 for i, pad in enumerate(pads[:horizon])
                                               if any(R.RECORD.unpack(pad.record)[1:3])]})
    write_json(folder / 'verification.json', {'expected': expected, 'source': endpoint(source),
               'replay': endpoint(replay), 'comparison': comparison, 'following': follows,
               'input_saver_during_replay': False})
    failure = replay_failure(comparison, follows, held, pre_frames)
    if failure:
        raise ValueError(failure)
    # Annotate from the replay just verified: the table's frame 1 is the tick
    # the saver's first record feeds, `duration` frames before the endpoint.
    first_tick = horizon - coverage['duration'] + 1
    publish_table(folder, identity, expected, body, commands, replay, first_tick, pre_frames=pre_frames)


def publish_table(folder, identity, expected, body, commands, replay, first_tick,
                  message='Lua outcome verified', pre_frames=0, **fields):
    L.runtime(identity['runtime'])
    starts = A.action_starts(commands, replay['samples'], first_tick, identity['pairing'][0])
    body = A.annotate(body, starts)
    write_json(folder / 'annotations.json', {'first_tick': first_tick, 'starts': starts})
    output = (metadata(identity, expected, annotated=True, pre_frames=pre_frames) + body).encode()
    parse_table(output.decode())
    (folder / 'export.lua').write_bytes(output)
    update(folder, 'ready', message, outcome_verified=True, lua_sha256=sha(output), endpoint=expected,
           pre_frames=pre_frames, **fields)


def execute(folder):
    identity, installed = load_checked(folder)
    origin = R.Origin(folder / 'origin.json')
    route = R.Route.from_json(json.loads((folder / 'route.json').read_text()))
    if route.sha256() != identity['route']:
        raise ValueError('route snapshot changed')
    update(folder, 'preparing', 'Resolving the expected endpoint and calibrating Lua Dolphin')
    expected = identity['reference'].get('endpoint') or prediction(folder, origin, route)
    write_json(folder / 'expected.json', {'kind': identity['reference']['kind'], 'endpoint': expected})
    codes = [(c['name'], c['lines']) for c in identity['codes']]
    cal = calibrate(folder, origin, codes, identity, installed)
    horizon = expected['scene_ticks']
    update(folder, 'extracting', 'Playing the original route and measuring consumed inputs')
    source, name, _ = source_pass(folder, origin, route.pads[:horizon], horizon, codes, identity, cal)
    comparison = compare(expected, endpoint(source))
    write_json(folder / 'source-comparison.json', comparison)
    if not comparison['matched']:
        raise ValueError('source playback disagrees with the expected endpoint: ' + json.dumps(comparison['differences']))
    finish(folder, identity, origin, route.pads, expected, source, name, cal, codes)


def execute_job(folder):
    def timed_out(*_):
        raise TimeoutError(f'Lua export exceeded {JOB_SECONDS} seconds')
    previous = signal.signal(signal.SIGALRM, timed_out)
    signal.alarm(JOB_SECONDS)
    try:
        execute(folder)
    except Exception as exc:
        update(folder, 'blocked', f'{type(exc).__name__}: {exc}', outcome_verified=False)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def job_entry(folder):
    """The script and time limit for the integration that prepared the job."""
    try:
        integration = json.loads((folder / 'identity.json').read_text()).get('integration')
    except (OSError, ValueError):
        integration = None
    if integration == CONVERT_INTEGRATION:
        return Path(__file__).resolve().with_name('lua_convert.py'), CONVERT_SECONDS
    if integration == PARE_INTEGRATION:
        return Path(__file__).resolve().with_name('lua_pare.py'), JOB_SECONDS
    return Path(__file__).resolve(), JOB_SECONDS


def launch_job(folder):
    # A watch worker serializes jobs, but each job imports current sources.
    # Python modules already loaded by an idle service cannot certify new code.
    script, seconds = job_entry(folder)
    with (folder / 'worker.log').open('ab') as log:
        subprocess.run([sys.executable, '-B', str(script), '--root', str(folder.parent),
                        'execute', folder.name], stdout=log, stderr=log, check=True, timeout=seconds + 30)


def job_roots(root):
    """A single worker serializes all default Lua jobs that use the emulator."""
    root = Path(root)
    return [root, CONVERSIONS, PARE_ROOT] if root.resolve() == ROOT.resolve() else [root]


def jobs(root):
    return [p for p in root.iterdir() if p.is_dir() and ID.fullmatch(p.name)] if root.is_dir() else []


def worker(root=ROOT, watch=False):
    roots = job_roots(root)
    try:
        with lock(roots[0], 'worker.lock', blocking=False) as worker_lock:
            if os.getpriority(os.PRIO_PROCESS, 0) < 15:
                os.setpriority(os.PRIO_PROCESS, 0, 15)
            resource.setrlimit(resource.RLIMIT_FSIZE, (128 * 1024**2, 128 * 1024**2))
            # A dead worker releases flock; work in progress then becomes an
            # explicit retry, preserving all diagnostic evidence.
            for queue in roots:
                with lock(queue, 'queue.lock'):
                    for folder in jobs(queue):
                        if status(folder.name, queue)['state'] in ACTIVE - {'queued'}:
                            update(folder, 'interrupted', 'Worker interrupted; prepare again to retry')
            while True:
                folder = None
                for queue in roots:
                    with lock(queue, 'queue.lock'):
                        queued = [(status(p.name, queue)['created'], p) for p in jobs(queue)
                                  if status(p.name, queue)['state'] == 'queued']
                    if queued and (folder is None or min(queued)[0] < oldest):
                        oldest, folder = min(queued)
                if folder is None:
                    if not watch:
                        fcntl.flock(worker_lock, fcntl.LOCK_UN)
                        return
                    time.sleep(1)
                    continue
                with lock(folder.parent, 'queue.lock'):
                    if status(folder.name, folder.parent)['state'] != 'queued':
                        continue
                    update(folder, 'preparing', 'Starting isolated Lua export')
                try:
                    if storage(folder.parent) > MAX_STORAGE:
                        raise ValueError('Lua export storage limit reached')
                    launch_job(folder)
                except Exception as exc:
                    update(folder, 'blocked', f'{type(exc).__name__}: {exc}', outcome_verified=False)
    except BlockingIOError:
        return


def download(identifier, root=ROOT):
    value = status(identifier, root)
    if value['state'] != 'ready' or not value.get('outcome_verified'):
        raise ValueError('Lua download unavailable: ' + value['message'])
    data = (job_dir(identifier, root) / 'export.lua').read_bytes()
    if sha(data) != value['lua_sha256']:
        raise ValueError('verified Lua artifact changed; prepare again')
    if sum(command[1] for command in parse(data.decode())) < value['endpoint']['scene_ticks'] - 84:
        raise ValueError('Lua input table omits the final frame; prepare again')
    return data


def runner(identifier, root=ROOT):
    """The patched input_runner.lua a ready table was verified with; it plays
    the table's pre field, which the upstream module ignores."""
    download(identifier, root)
    identity = json.loads((job_dir(identifier, root) / 'identity.json').read_text())
    installed, manifest = L.runtime(identity['runtime'])
    if not manifest.get('runner_patch_sha256'):
        raise ValueError('this table was verified with the unpatched upstream input_runner.lua')
    return (installed / 'upstream/lua/input_runner.lua').read_bytes()


def latest(path, root=ROOT):
    _, route = read_document(Path(path))
    digest = R.Route.from_json(route).sha256()
    candidates = [status(p.name, root) for p in Path(root).glob('*') if p.is_dir() and ID.fullmatch(p.name)]
    candidates = [s for s in candidates if s['route_sha256'] == digest]
    return max(candidates, key=lambda s: s['created']) if candidates else {'state': 'unprepared', 'message': 'Prepare a verified Lua download'}


def playback(path, output):
    """Reproduce a downloaded table with only its public setup comments."""
    import boot_movie
    body = Path(path).read_text()
    commands = parse(body)
    lines = [line.removeprefix('-- BTT playback: ') for line in body.splitlines() if line.startswith('-- BTT playback: ')]
    if len(lines) != 1:
        raise ValueError('missing or ambiguous BTT playback setup comment')
    config = json.loads(lines[0])
    fighter, course = config['pairing']
    try:
        code_parts(fighter, course, config['codes'])
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError('playback setup does not match the registered pairing codes') from error
    if config['setup'] != I.setup_for(fighter, course):
        raise ValueError('playback setup does not match the registered pairing codes')
    if not 1 <= config['endpoint']['scene_ticks'] <= R.MAX_TICKS:
        raise ValueError('invalid playback horizon')
    if sum(command[1] for command in commands) < config['endpoint']['scene_ticks'] - 84:
        raise ValueError('Lua input table omits the final frame; prepare again')
    if L.dl.sha256(L.dl.iso()) != config['game']:
        raise ValueError('game image differs from the export setup')
    L.runtime(config['runtime'])
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / 'executed/scripts').mkdir(parents=True)
    shutil.copy2(V.TT / 'scripts/lua_export_runner.lua', output / 'executed/scripts')
    (output / 'inputs.lua').write_text(body)
    neutral = bytes.fromhex('0040000080808080')
    original = boot_movie.movie([], boot_movie.md5_of(L.dl.iso()), config['clock'])
    movie = L.movie_header(original, 4) + neutral * 4
    result = trial(output, 'playback', movie, [(c['name'], c['lines']) for c in config['codes']],
                   'playback', config, config['setup'], config['endpoint']['scene_ticks'])
    comparison = compare(config['endpoint'], endpoint(result))
    write_json(output / 'verification.json', comparison)
    return comparison


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('prepare', 'batch'):
        command = sub.add_parser(name)
        command.add_argument('paths', nargs='+' if name == 'batch' else 1, type=Path)
        command.add_argument('--build-dir', type=Path, default=V.DEFAULT_BUILD)
        command.add_argument('--retry', action='store_true')
        command.add_argument('--wait', action='store_true')
    command = sub.add_parser('status')
    command.add_argument('id')
    command = sub.add_parser('download')
    command.add_argument('id')
    command.add_argument('--out', type=Path, required=True)
    command = sub.add_parser('replay')
    command.add_argument('file', type=Path)
    command.add_argument('--out', type=Path, required=True, help='new directory for independent playback evidence')
    command = sub.add_parser('worker')
    command.add_argument('--watch', action='store_true')
    command = sub.add_parser('execute', help=argparse.SUPPRESS)
    command.add_argument('id')
    sub.add_parser('request', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.command == 'request':
        request = json.load(sys.stdin)
        operation = request['operation']
        if operation in ('download', 'runner'):
            sys.stdout.buffer.write((download if operation == 'download' else runner)(request['id'], args.root))
            return 0
        if operation == 'prepare':
            value = prepare(Path(request['path']), Path(request['build']), args.root, retry=request.get('retry', False))
        elif operation == 'status':
            value = status(request['id'], args.root)
        elif operation == 'latest':
            value = latest(Path(request['path']), args.root)
        else:
            raise ValueError('unknown export operation')
        print(json.dumps(value), flush=True)
    elif args.command == 'execute':
        execute_job(job_dir(args.id, args.root))
    elif args.command in ('prepare', 'batch'):
        paths = [p for item in args.paths for p in (sorted(item.rglob('*.json')) if item.is_dir() else [item])]
        results = [prepare(p, args.build_dir, args.root, retry=args.retry) for p in paths if p.name != 'records.json']
        for value in results:
            print(json.dumps(value), flush=True)
        if args.wait:
            while any(status(v['id'], args.root)['state'] in ACTIVE for v in results):
                time.sleep(1)
            for value in results:
                print(json.dumps(status(value['id'], args.root)), flush=True)
            return int(any(status(v['id'], args.root)['state'] != 'ready' for v in results))
    elif args.command == 'status':
        print(json.dumps(status(args.id, args.root), indent=2))
    elif args.command == 'download':
        data = download(args.id, args.root)
        with args.out.open('xb') as output:
            output.write(data)
        print(args.out)
    elif args.command == 'replay':
        result = playback(args.file, args.out)
        print(json.dumps(result, indent=2))
        return int(not result['matched'])
    else:
        worker(args.root, args.watch)
    return 0


LOADED_SOURCES = fingerprint()


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)
