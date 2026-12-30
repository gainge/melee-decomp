#!/usr/bin/env python3
"""Run viewer: discovered routes catalogued, replayed natively and played back
in a browser (see ../run-viewer.md).

A run is a `btt.route.v1` route (origin + one pad per scene tick) inside a
`btt.run.v1` envelope that names it, states its pairing, what its author
measured and what evidence backs it. Registered runs live under
research/target-test/runs/<fighter>/<course>/<name>.json; unregistered run
directories (a search's or an experiment's `best.json`) are scanned read-only
and shown as predictions.

    run_view.py serve [--host 0.0.0.0] [--port 8766] [--build-dir build/run-viewer/native-gate] [--scan DIR]...
    run_view.py register local/routes/gx-steered-826-01 [--name N] [--tags a,b] [--notes TEXT]
    run_view.py register path/to/best.json --name N --report path/to/report.json
    run_view.py index [--scan DIR]...
    run_view.py replay RUN_OR_ROUTE --out view.json[.gz]

Replaying a route on the native build yields the playback document
(`btt.run-view.v1`): the fighter's state, every live item and every collision
line per tick, straight from the engine, so moving platforms and targets are
where the game puts them. Replay output is native-only and the page labels it
so; the evidence status comes from the capture pipeline's own records.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
from functools import lru_cache
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import threading
import tempfile
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import replay_runs                                  # noqa: E402
import route as R                                   # noqa: E402
from definitions import COURSES, FIGHTERS, course_on, resolve_setup   # noqa: E402

TT = HERE.parent                                     # research/target-test
ROOT = TT.parents[1]
ASSET_ROOT = TT / 'local/extracted/files'
ASSETS = HERE / 'run_view'
RUNS = TT / 'runs'
RECORDS = RUNS / 'records.json'
DEFAULT_BUILD = ROOT / 'build/run-viewer/native-gate'
RUN_SCHEMA = 'btt.run.v1'
VIEW_SCHEMA = 'btt.run-view.v1'
ROUTE_SCHEMA = 'btt.route.v1'
MATO_KIND = 209
ROUTE_FILES = ('best.json', 'route.json')
SCAN_LIMIT = 2 * 1024**2
# Runtime evidence contains copies of routes, not new search results.
SCAN_EXCLUDE = {'captures', 'conversions', 'dolphin', 'extracted', 'lua-pare', 'qualified-recipes', 'routes',
                'phase3', 'phase5', '__pycache__', '.git'}
UPLOAD_LIMIT = 2 * 1024**2
NAME = re.compile(r'^[a-z0-9][a-z0-9._-]{0,79}$')


def require(condition, message):
    if not condition:
        raise ValueError(message)


# ---------------------------------------------------------------------------
# Origins and pairings

_origins = {'paths': None, 'by_id': {}}
_origins_lock = threading.Lock()


def _case_paths():
    return [p for p in R.origin_cases(ibg=None) + R.calibrated_cases(ibg=None) if p.is_file()]


def origin_case(origin_id):
    """The case file whose id is `origin_id`, among the ratchet floors and the
    calibrated cases this host holds. The map is rebuilt when an id is new, so
    a case registered while the server runs is found."""
    with _origins_lock:
        if origin_id in _origins['by_id']:
            return _origins['by_id'][origin_id]
        paths = _case_paths()
        if paths != _origins['paths']:
            _origins['paths'] = paths
            for path in paths:
                try:
                    _origins['by_id'][json.loads(path.read_text())['id']] = path
                except (OSError, ValueError, KeyError):
                    continue
        require(origin_id in _origins['by_id'], f'no qualified or calibrated case has id {origin_id!r}')
        return _origins['by_id'][origin_id]


def start_ref(origin_id):
    """What a tool's --case takes for an origin id: a captured one's case file, or a fixed start's id."""
    return origin_id if R.fixed_start.is_spec(origin_id) else origin_case(origin_id)


def setup_of_origin(origin_id):
    return R.start_facts(start_ref(origin_id))['setup']


def pairing_of_setup(setup):
    """(fighter name, course name) of a setup, as definitions.py knows them."""
    fighter, course = resolve_setup(setup)
    return fighter.name, course.name


@lru_cache(maxsize=None)
def origin_cstick(origin_id):
    """Whether an origin lets the C-stick through."""
    return R.start_facts(start_ref(origin_id))['cstick']


@lru_cache(maxsize=None)
def origin_rules(origin_id):
    """(fighter, course, ibg, rng_codes): the pairing, and whether it boots with IBG and with steered RNG."""
    facts = R.start_facts(start_ref(origin_id))
    return (*pairing_of_setup(facts['setup']), facts['ibg'], facts['rng_codes'])


@lru_cache(maxsize=None)
def origin_seed(origin_id):
    """The RNG seed an origin's match is started from by code, None where it is the boot's own."""
    return R.start_facts(start_ref(origin_id))['seed']


_origin_objects = {}


def load_origin(origin_id):
    with _origins_lock:
        origin = _origin_objects.get(origin_id)
    if origin is None:
        origin = R.open_start(start_ref(origin_id))
        with _origins_lock:
            _origin_objects[origin_id] = origin
    return origin


# ---------------------------------------------------------------------------
# Claims and evidence

def centiseconds(seconds, subframes):
    """The score's units from the match timer (route.RouteResult.centiseconds)."""
    return seconds * 100 + 99 * subframes // 59


def claim_from_state(state):
    """A claim from any of the state shapes the project writes: route.summary
    (`timer`, `centiseconds`), a route-server state (`timer_seconds`), or a
    capture prediction."""
    if not isinstance(state, dict) or 'match_frames' not in state:
        return None
    if 'timer_seconds' in state:
        seconds, subframes = state['timer_seconds'], state['timer_subframes']
    elif isinstance(state.get('timer'), list):
        seconds, subframes = state['timer']
    else:
        seconds = subframes = None
    outcome = state.get('outcome')
    claim = {'match_frames': state['match_frames'], 'outcome': outcome,
             'scene_ticks': state.get('ticks', state.get('tick')),
             'remaining_targets': state.get('remaining_targets'),
             'stop_reason': state.get('stop_reason', 'completed' if outcome == 6 else None)}
    cs = state.get('centiseconds')
    if cs is None and seconds is not None:
        cs = centiseconds(seconds, subframes)
    # A time is a score only for a completed run: a horizon or a failure has
    # frames but no time (route.summary's rule).
    completed = outcome == 6 or (outcome is None and claim['stop_reason'] == 'completed')
    claim['centiseconds'] = cs if completed else None
    return claim


def claim_from_report(report):
    """The claim a run directory's report makes, whichever experiment wrote it."""
    if not isinstance(report, dict):
        return None
    for path in (('final',), ('best', 'state'), ('prediction',), ('best',), ('result',), ('state',)):
        value = report
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        claim = claim_from_state(value)
        if claim:
            return claim
    return None


_evidence = {'stamp': None, 'by_sha': {}}


def capture_evidence(record):
    capture = json.loads(record.read_text())
    validation_path = record.with_name('validation.json')
    validation = json.loads(validation_path.read_text()) if validation_path.is_file() else {}
    return capture.get('route_sha256'), {
        'status': validation.get('status', 'captured'), 'name': capture.get('name', record.parent.name),
        'validation': display_path(validation_path) if validation else None, 'capture': display_path(record),
        'matched_prefix': validation.get('matched_prefix'), 'calibration': bool(capture.get('calibration'))}


def evidence_index():
    """Latest capture or comparison per route hash. Validation arrives after capture."""
    records = sorted(R.ROUTES.glob('*/capture.json'))
    stamp = tuple((p, p.stat().st_mtime_ns,
                   p.with_name('validation.json').stat().st_mtime_ns if p.with_name('validation.json').exists() else 0)
                  for p in records)
    with _origins_lock:
        if stamp == _evidence['stamp']:
            return _evidence['by_sha']
    by_sha = {}
    for record, _, _ in sorted(stamp, key=lambda entry: max(entry[1:])):
        try:
            sha, evidence = capture_evidence(record)
        except (OSError, ValueError):
            continue
        if sha:
            by_sha[sha] = evidence
    with _origins_lock:
        _evidence['stamp'], _evidence['by_sha'] = stamp, by_sha
    return by_sha


def evidence_for(route_sha):
    return evidence_index().get(route_sha) or {'status': 'prediction', 'validation': None}


# ---------------------------------------------------------------------------
# Runs: the envelope

def route_sha256(route_json):
    return hashlib.sha256(json.dumps(route_json, sort_keys=True).encode()).hexdigest()


def read_route(path):
    value = json.loads(Path(path).read_text())
    require(value.get('schema') == ROUTE_SCHEMA, f'{display_path(path)} is not a {ROUTE_SCHEMA} route')
    R.Route.from_json(value)          # pads validate
    return {'schema': ROUTE_SCHEMA, 'origin': value['origin'], 'pads': list(value['pads'])}


def make_run(name, route_json, claimed=None, evidence=None, source=None, tags=(), notes='', created=None,
             pairing=None):
    """A `btt.run.v1` document. `pairing` (fighter, course) is derived from the
    origin's case when not given."""
    require(NAME.match(name or ''), f'run name {name!r}: lowercase letters, digits, . _ - (80 at most)')
    route = {'schema': ROUTE_SCHEMA, 'origin': route_json['origin'], 'pads': list(route_json['pads'])}
    R.Route.from_json(route)
    fighter, course, ibg, rng_codes = origin_rules(route['origin'])
    require(pairing is None or tuple(pairing) == (fighter, course), 'pairing differs from route origin')
    require(fighter in FIGHTERS and course in COURSES, f'unknown pairing {fighter}/{course}')
    sha, seed = route_sha256(route), origin_seed(route['origin'])
    return {'schema': RUN_SCHEMA, 'name': name, 'fighter': fighter, 'course': course,
            **({'ibg': True} if ibg else {}), **({'cstick': True} if origin_cstick(route['origin']) else {}), **({'rng_codes': True} if rng_codes else {}),
            **({'rng_seed': seed} if seed is not None else {}), 'route': route, 'route_sha256': sha, 'claimed': claimed,
            'evidence': evidence if evidence is not None else evidence_for(sha),
            'source': source or {}, 'tags': sorted(set(tags)), 'notes': notes,
            'created': created or dt.date.today().isoformat()}


def validate_run(run):
    require(isinstance(run, dict) and run.get('schema') == RUN_SCHEMA, 'not a btt.run.v1 document')
    for key in ('name', 'fighter', 'course', 'route', 'route_sha256', 'evidence', 'created'):
        require(key in run, f'run lacks {key!r}')
    require(NAME.match(run['name']), f'bad run name {run["name"]!r}')
    require(run['fighter'] in FIGHTERS and run['course'] in COURSES, 'unknown pairing')
    require(all(type(run.get(mode, False)) is bool for mode in ('ibg', 'cstick', 'rng_codes')), 'invalid run IBG, C-stick or steered-RNG mode')
    require('rng_seed' not in run or type(run['rng_seed']) is int and 0 <= run['rng_seed'] < 1 << 32, 'invalid run RNG seed')
    route = run['route']
    require(route.get('schema') == ROUTE_SCHEMA, 'run route schema')
    R.Route.from_json(route)
    require(route_sha256({'schema': ROUTE_SCHEMA, 'origin': route['origin'], 'pads': list(route['pads'])}) ==
            run['route_sha256'], 'route_sha256 does not match the route')
    require(isinstance(run['evidence'], dict) and 'status' in run['evidence'], 'evidence lacks a status')
    return run


def run_path(run, runs_root=RUNS):
    return Path(runs_root) / run['fighter'] / run['course'] / f'{run["name"]}.json'


def write_run(run, runs_root=RUNS, force=False):
    validate_run(run)
    path = run_path(run, runs_root)
    require(force or not path.exists(), f'{display_path(path)} exists (--force replaces it)')
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.register-', dir=path.parent) as temporary:
        pending = Path(temporary) / 'run'
        pending.write_text(json.dumps(run, indent=1) + '\n')
        if force:
            os.replace(pending, path)
        else:
            try:
                os.link(pending, path)
            except FileExistsError:
                raise ValueError(f'{display_path(path)} already exists') from None
    return path


def register(route_source, name=None, report=None, tags=(), notes='', source=None, runs_root=RUNS, force=False,
             build_dir=None, asset_root=ASSET_ROOT, allow_mismatch=False, pairing=None):
    """Register a route as a run. `route_source` is a route file, a run
    directory (its best.json or route.json) or a registered local/routes
    directory (route.json with its capture.json claim and validation). With a
    build, the route is replayed and the claim must agree."""
    route_source = Path(route_source)
    folder = route_source if route_source.is_dir() else route_source.parent
    route_file = route_source if route_source.is_file() else next(
        (folder / f for f in ROUTE_FILES if (folder / f).is_file()), None)
    require(route_file is not None, f'{display_path(folder)} holds no {" or ".join(ROUTE_FILES)}')
    route_json = read_route(route_file)
    name = name or folder.name
    claimed = None
    if report is not None:
        claimed = claim_from_report(json.loads(Path(report).read_text()))
        require(claimed, f'{display_path(report)} makes no claim this tool reads')
    else:
        for candidate in ('capture.json', 'report.json'):
            if (folder / candidate).is_file():
                claimed = claim_from_report(json.loads((folder / candidate).read_text()))
                if claimed:
                    break
    source = dict(source or {})
    source.setdefault('route_path', display_path(route_file))
    sha = route_sha256(route_json)
    if folder.parent == R.ROUTES and (folder / 'capture.json').is_file():
        captured_sha, evidence = capture_evidence(folder / 'capture.json')
        require(captured_sha == sha, 'capture belongs to another route')
    else:
        evidence = evidence_for(sha)
    if build_dir is not None:
        replayed = replay_summary(route_json, Path(build_dir), asset_root)
        if claimed is None:
            claimed = replayed
        else:
            same = all(claimed.get(k) == replayed.get(k) for k in ('match_frames', 'outcome') if claimed.get(k) is not None)
            require(same or allow_mismatch, f'claim {claimed} disagrees with the replay {replayed} '
                                            '(--allow-mismatch keeps the claim)')
    require(claimed is not None, 'no claim: pass --report, register a captured route, or give --build-dir to replay')
    run = make_run(name, route_json, claimed, evidence, source, tags, notes, pairing=pairing)
    return write_run(run, runs_root, force)


# ---------------------------------------------------------------------------
# Index

def read_json(path):
    path = Path(path)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt') as stream:
        return json.load(stream)


def records(path=RECORDS):
    """Human records per pairing (`fighter/course` -> {centiseconds, source,
    ibg?}), for the page's comparison column; user-supplied, never evidence.
    IBG times count alike with standard ones, so every run of a pairing is
    compared with its one record, and `ibg` only annotates a record set with
    the glitch. A file's `ibg_records` map fills pairings `records` lacks."""
    if not Path(path).is_file():
        return {}
    value = json.loads(Path(path).read_text())
    return {**value.get('ibg_records', {}), **value.get('records', {})}


def registered_runs(runs_root=RUNS, evidence=None):
    current_evidence = evidence_index() if evidence is None else evidence
    rows = []
    for path in sorted(Path(runs_root).glob('*/*/*.json')):
        try:
            run = validate_run(json.loads(path.read_text()))
        except (OSError, ValueError) as error:
            rows.append({'id': display_path(path), 'name': path.stem, 'error': str(error)[:300], 'registered': True})
            continue
        rows.append({'id': display_path(path), 'name': run['name'], 'fighter': run['fighter'], 'course': run['course'],
                     'ibg': run.get('ibg', False), 'cstick': run.get('cstick', False), 'rng_codes': run.get('rng_codes', False), 'rng_seed': run.get('rng_seed'), 'origin': run['route']['origin'], 'ticks': len(run['route']['pads']),
                     'route_sha256': run['route_sha256'], 'claimed': run['claimed'],
                     'evidence': (current_evidence.get(run['route_sha256'], run['evidence'])
                                  if run['evidence']['status'] in ('prediction', 'captured') else run['evidence']),
                     'source': run.get('source', {}), 'tags': run.get('tags', []), 'notes': run.get('notes', ''),
                     'created': run['created'], 'registered': True, 'route_path': display_path(path)})
    return rows


def scan_root_rows(root, label=None, evidence=None):
    """Read route documents recursively, including named refinement outputs."""
    root = Path(root)
    label = label or root.name
    rows = []
    if not root.is_dir():
        return rows
    candidates = []
    for directory, children, filenames in os.walk(root):
        if Path(directory) == TT / 'local/search-dashboard':
            children[:] = [name for name in children if name == 'jobs']
        children[:] = sorted(name for name in children if (Path(directory) != TT / 'local' or name not in SCAN_EXCLUDE)
                             and not name.startswith(('.', 'lua-'))
                             and not (Path(directory) / name).is_symlink())
        candidates.extend(Path(directory) / name for name in filenames if name.endswith('.json'))
    for route_file in sorted(candidates):
        folder = route_file.parent
        try:
            if route_file.is_symlink() or route_file.stat().st_size > SCAN_LIMIT:
                continue
            value = json.loads(route_file.read_text())
            if not isinstance(value, dict) or value.get('schema') not in (ROUTE_SCHEMA, RUN_SCHEMA):
                continue
        except (OSError, ValueError):
            # Search may be writing this file; the next refresh tries again.
            continue
        relative = route_file.relative_to(root)
        name = (str(relative.parent) if relative.parent != Path('.') else root.name) if route_file.name in ROUTE_FILES else str(relative.with_suffix(''))
        row = {'id': f'scan:{label}/{route_file.relative_to(root)}', 'name': name, 'registered': False, 'scan': label,
               'route_path': display_path(route_file), 'tags': [], 'notes': '', 'source': {'kind': 'scan', 'root': label}}
        try:
            route_json = validate_run(value)['route'] if value['schema'] == RUN_SCHEMA else value
            R.Route.from_json(route_json)
            row['origin'] = route_json['origin']
            row['ticks'] = len(route_json['pads'])
            row['route_sha256'] = route_sha256(route_json)
            row['fighter'], row['course'], row['ibg'], row['rng_codes'] = origin_rules(route_json['origin'])
            row['rng_seed'], row['cstick'] = origin_seed(route_json['origin']), origin_cstick(route_json['origin'])
            row['evidence'] = (evidence_for(row['route_sha256']) if evidence is None else
                               evidence.get(row['route_sha256'], {'status': 'prediction', 'validation': None}))
            report = route_file.with_suffix('.report.json')
            if not report.is_file() and route_file.name in ROUTE_FILES:
                report = folder / 'report.json'
            row['claimed'] = value.get('claimed')
            try:
                if report.is_file():
                    row['claimed'] = claim_from_report(json.loads(report.read_text()))
            except (OSError, ValueError, KeyError, TypeError):
                pass
            row['created'] = dt.datetime.fromtimestamp(route_file.stat().st_mtime).isoformat(timespec='seconds')
        except (OSError, ValueError, KeyError, TypeError) as error:
            row['error'] = str(error)[:300]
        rows.append(row)
    return rows


class Index:
    """The catalogue the page browses: registered runs, scanned run
    directories and the replay cache's numbers for each."""

    def __init__(self, runs_root=RUNS, scan_roots=(), cache=None):
        self.runs_root = Path(runs_root)
        self.scan_roots = [(Path(p), label) for p, label in scan_roots]
        self.cache = cache

    def rows(self):
        evidence = evidence_index()
        rows = registered_runs(self.runs_root, evidence)
        seen = {r.get('route_sha256') for r in rows if r.get('route_sha256')}
        paths = {r.get('route_path') for r in rows}
        for root, label in self.scan_roots:
            for row in scan_root_rows(root, label, evidence):
                if row['route_path'] in paths:
                    continue
                paths.add(row['route_path'])
                sha = row.get('route_sha256')
                row['duplicate'] = bool(sha and sha in seen)
                if sha:
                    seen.add(sha)
                rows.append(row)
        if self.cache is not None:
            for row in rows:
                summary = self.cache.summary(row.get('route_sha256'))
                row['replay'] = summary
        return rows

    def document(self):
        return {'schema': 'btt.run-index.v1', 'runs': self.rows(), 'records': records(),
                'fighters': sorted(FIGHTERS), 'courses': sorted(COURSES),
                'scan_roots': [{'label': label, 'path': str(root)} for root, label in self.scan_roots],
                'replay': self.cache is not None and self.cache.available()}


# ---------------------------------------------------------------------------
# Replay: the playback document

def decode_pad(record, pad_origin):
    """A pad record as the controller reported it: button names, stick and
    c-stick relative to the port's calibrated origin, triggers above theirs."""
    flags, left, right, sx, sy, cx, cy = R.RECORD.unpack(record)
    origin = pad_origin[:12]
    axes = []
    for i, byte in enumerate((sx, sy, cx, cy)):
        offset = int.from_bytes(origin[2 + i:3 + i], 'big', signed=True)
        axes.append(byte - 128 - offset)
    triggers = [byte - origin[6 + i] if byte else 0 for i, byte in enumerate((left, right))]
    buttons = [name for name, bit in R.BUTTONS.items() if flags & bit]
    return {'buttons': buttons, 'stick': axes[:2], 'cstick': axes[2:], 'triggers': triggers}


STATE_COLUMNS = ('tick', 'motion_id', 'anim_frame', 'facing', 'ground_or_air', 'percent', 'jumps_used',
                 'broken_targets', 'remaining_targets', 'match_frames', 'timer_seconds', 'timer_subframes', 'stock',
                 'allow_interrupt', 'input_disabled', 'on_platform', 'wall', 'wall_jumps_used', 'jumpsquat', 'outcome',
                 'terminal', 'items', 'own_items')


def compress_lines(frames):
    """Per-tick line sets as the first tick's lines plus the changes after it:
    [tick, index, x0, y0, x1, y1, enabled] whenever a line differs from the
    tick before. Static courses compress to their first frame alone."""
    initial = [list(line) for line in frames[0]]
    changes = []
    previous = frames[0]
    for tick, lines in enumerate(frames[1:], 1):
        for index, (line, before) in enumerate(zip(lines, previous)):
            if line != before:
                changes.append([tick, index, line[0], line[1], line[2], line[3], line[6]])
        previous = lines
    return {'initial': initial, 'changes': changes}


def expand_lines(compressed, tick):
    """The line set on a tick, from compress_lines' output (the page's own
    reconstruction, held here for the tests)."""
    lines = [list(line) for line in compressed['initial']]
    for change_tick, index, x0, y0, x1, y1, enabled in compressed['changes']:
        if change_tick > tick:
            break
        lines[index][0:4] = [x0, y0, x1, y1]
        lines[index][6] = enabled
    return [tuple(line) for line in lines]


def replay(route_json, executable, asset_root=ASSET_ROOT, ticks=None):
    """Run the route on the native build, one tick at a time, reading the
    fighter's state, the live items and the collision lines after each."""
    route = R.Route.from_json(route_json)
    try:
        origin = load_origin(route.origin_id)
    except ValueError:
        # Captured on another host. The run is the same from a fixed start (replay_runs.py).
        origin = replay_runs.stand_in(route)
        if origin is None:
            raise
    pads = route.pads if ticks is None else route.pads[:ticks]
    with R.RouteSession(Path(executable), asset_root, origin) as session, R.RouteServer(session) as server:
        silhouette = session.supports_fighter()
        states = [server.state]
        items = [server.items()]
        frames = [server.geometry()]
        figures = [server.fighter()] if silhouette else None
        for pad in pads:
            state = server.step((pad,))
            states.append(state)
            items.append(server.items())
            frames.append(server.geometry())
            if silhouette:
                figures.append(server.fighter())
            if state['terminal']:
                break
    columns = {key: [s.get(key) for s in states] for key in STATE_COLUMNS}
    columns['x'] = [s['position'][0] for s in states]
    columns['y'] = [s['position'][1] for s in states]
    columns['vx'] = [s['velocity'][0] for s in states]
    columns['vy'] = [s['velocity'][1] for s in states]
    columns['terminal'] = [bool(v) for v in columns['terminal']]
    breaks = []
    for tick in range(1, len(states)):
        gained = states[tick]['broken_targets'] & ~states[tick - 1]['broken_targets']
        for slot in range(10):
            if gained >> slot & 1:
                breaks.append([tick, slot])
    last = states[-1]
    stop = 'completed' if last['terminal'] and last['outcome'] == 6 else 'failed' if last['terminal'] else 'horizon'
    inputs = [decode_pad(pad.record, origin.pad_origin) for pad in pads[:len(states) - 1]]
    return {
        'origin': origin.id, 'setup': origin.setup, 'ibg': origin.ibg, 'cstick': origin.cstick, 'rng_codes': origin.rng_codes,
        'rng_seed': origin.seed if origin.seed_set else None, 'ticks': len(states) - 1, 'executed_pads': len(states) - 1,
        'route_ticks': len(route.pads),
        'fighter': columns,
        'items': [[[it[0], it[1], it[2], it[3], it[6], it[7], it[8], it[9], it[10]] for it in row] for row in items],
        'lines': compress_lines(frames),
        # Per tick: the ECB relative to the position, hurt capsules as
        # [ax, ay, bx, by, radius, state] and hit capsules as
        # [ax, ay, bx, by, radius, state] (this tick's segment; disabled
        # ones left out), as the engine holds them after the tick.
        'silhouette': [{'ecb': f['ecb'], 'hurt': f['hurt'], 'hit': [h for h in f['hit'] if h[5]], 'anim_id': f['anim_id']}
                       for f in figures] if silhouette else None,
        'inputs': inputs, 'breaks': breaks,
        'result': {'stop_reason': stop, 'outcome': last['outcome'], 'remaining_targets': last['remaining_targets'],
                   'match_frames': last['match_frames'], 'scene_ticks': last['tick'],
                   'timer': [last['timer_seconds'], last['timer_subframes']],
                   'centiseconds': centiseconds(last['timer_seconds'], last['timer_subframes'])
                   if stop == 'completed' else None},
    }


def replay_summary(route_json, build_dir, asset_root=ASSET_ROOT):
    result = replay(route_json, Path(build_dir) / 'scene-start-probe', asset_root)['result']
    return claim_from_state(dict(result, ticks=result['scene_ticks']))


# -- motion names ---------------------------------------------------------

ENUM_ENTRY = re.compile(r'^\s*(ft\w+_MS_\w+)\s*(?:=\s*([^,]+?))?\s*,?\s*$')


def _parse_enum(text, enum_name, start_value, counts):
    """Sequential enumerators of `enum_name` from `start_value` (or the
    explicit integer/known value an entry assigns), until its Count entry."""
    match = re.search(rf'typedef enum {enum_name}\s*\{{(.*?)\}}', text, re.S)
    if not match:
        return {}
    names, value = {}, start_value
    for line in match.group(1).splitlines():
        entry = ENUM_ENTRY.match(line.split('//')[0])
        if not entry:
            continue
        name, assigned = entry.groups()
        if assigned is not None:
            assigned = assigned.strip()
            if assigned in counts:
                value = counts[assigned]
            elif re.fullmatch(r'-?\d+', assigned):
                value = int(assigned)
            else:
                continue          # a derived constant (SelfCount), not a state
        if name.endswith('Count'):
            counts[name] = value
            continue
        names[value] = re.sub(r'^ft\w+?_MS_', '', name)
        value += 1
    return names


_motion_cache = {}
TABLE_COMMENT = re.compile(r'//\s*ft\w+?_MS_(\w+)\s*=\s*(\d+)')


def motion_names(fighter):
    """Motion ids to names: the common enum, the fighter's own enum where the
    decomp has one, and the `// ftXx_MS_Name = N` annotations of its motion
    state table (Ganondorf's table is annotated with Captain Falcon's names
    and has no enum). Empty without the decomp sources."""
    if fighter in _motion_cache:
        return _motion_cache[fighter]
    names, counts = {}, {}
    common = ROOT / 'src/melee/ft/kinds/ftCommon/forward.h'
    if common.is_file():
        names.update(_parse_enum(common.read_text(), 'ftCommon_MotionState', -1, counts))
    definition = FIGHTERS.get(fighter)
    if definition is not None and 'ftCo_MS_Count' in counts:
        header = ROOT / Path(definition.source).parent / 'forward.h'
        if header.is_file():
            text = header.read_text()
            enum = re.search(r'typedef enum (\w+_MotionState)\s*\{', text)
            if enum:
                names.update(_parse_enum(text, enum.group(1), counts['ftCo_MS_Count'], counts))
        source = ROOT / definition.source
        if source.is_file():
            for name, value in TABLE_COMMENT.findall(source.read_text()):
                names.setdefault(int(value), name)
    _motion_cache[fighter] = {str(k): v for k, v in names.items() if k >= 0}
    return _motion_cache[fighter]


# -- stage document -------------------------------------------------------

def stage_document(course, asset_root=ASSET_ROOT):
    """The course's stage-view document without the reachability fill: the
    player draws hazards, the camera and blast frame and the spawn from it;
    lines and targets come from the engine."""
    import stage_view as SV
    import virtual_stage as V
    name = course
    warnings = []
    try:
        geometry = SV._cached(('course', name, str(asset_root)), lambda: SV._from_course(asset_root, name))
    except ValueError as error:
        geometry = SV._cached(('course-static', name, str(asset_root)), lambda: SV._from_course(asset_root, name, True))
        warnings.append(f'animation not representable in the stage model ({error}); the engine supplies the lines')
    frame_points = V.course_frame(asset_root, name)
    document = SV.view(geometry, {'kind': 'course', 'course': name}, SV.split_label('course', course=name),
                       frame_points, warnings, extra={'target_hurt': SV.target_hurt(asset_root, name)})
    document.pop('reachability', None)
    return document


# -- the cache ------------------------------------------------------------

class ReplayCache:
    """Playback documents by route SHA-256 and build, gzip JSON under
    build/run-viewer/cache/. A document is replayed once per build; the
    summary of a cached document serves the index without opening it."""

    def __init__(self, build_dir, asset_root=ASSET_ROOT, folder=None):
        self.build_dir = Path(build_dir) if build_dir else None
        self.executable = self.build_dir / 'scene-start-probe' if self.build_dir else None
        self.asset_root = Path(asset_root)
        self.folder = Path(folder) if folder else (self.build_dir.parent / 'cache' if self.build_dir else None)
        self.exe_sha = (hashlib.sha256(self.executable.read_bytes()).hexdigest()
                        if self.executable and self.executable.is_file() else None)
        self._locks, self._guard = {}, threading.Lock()
        self._summaries = {}
        self.pending = set()

    def available(self):
        return self.exe_sha is not None

    def _path(self, route_sha):
        return self.folder / f'{route_sha}-{self.exe_sha[:12]}.json.gz'

    def _lock(self, key):
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())

    def summary(self, route_sha):
        """The cached document's result, or None while none exists."""
        if not route_sha or not self.available():
            return None
        with self._guard:
            if route_sha in self._summaries:
                return self._summaries[route_sha]
        path = self._path(route_sha)
        if not path.is_file():
            return None
        try:
            summary = read_json(path)['replay']['result']
        except (OSError, ValueError, KeyError):
            return None
        with self._guard:
            self._summaries[route_sha] = summary
        return summary

    def document(self, route_json, ticks=None):
        require(self.available(), 'no native build: start the server with --build-dir')
        route_sha = route_sha256(route_json)
        path = self._path(route_sha)
        with self._lock(route_sha):
            if path.is_file() and ticks is None:
                try:
                    return read_json(path)
                except (OSError, ValueError):
                    path.unlink()
            replayed = replay(route_json, self.executable, self.asset_root, ticks)
            fighter, course = pairing_of_setup(replayed['setup'])
            document = {'schema': VIEW_SCHEMA, 'route_sha256': route_sha, 'fighter': fighter, 'course': course,
                        'build': {'executable_sha256': self.exe_sha, 'build_dir': str(self.build_dir)},
                        'replay': replayed, 'motion_names': motion_names(fighter),
                        'stage': stage_document(course, self.asset_root),
                        'native_only': True}
            if ticks is None:
                self.folder.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix('.tmp')
                with gzip.open(tmp, 'wt') as stream:
                    json.dump(document, stream, separators=(',', ':'))
                os.replace(tmp, path)
                with self._guard:
                    self._summaries[route_sha] = replayed['result']
            return document

    def fill(self, rows, workers=4):
        """Replay every row without a cached document, in the background, so
        the index gains replay numbers without the page opening each run."""
        todo = [row for row in rows if row.get('route_path') and row.get('route_sha256') and not row.get('error')
                and self.summary(row['route_sha256']) is None]
        with self._guard:
            todo = [row for row in todo if row['route_sha256'] not in self.pending]
            self.pending.update(row['route_sha256'] for row in todo)
        if not todo:
            return 0

        def work(batch):
            for row in batch:
                try:
                    source = resolve_path(row['route_path'], roots=[self.folder] + allowed_roots())
                    route_json = route_of(source)
                    self.document(route_json)
                except Exception as error:      # one bad route must not stop the fill
                    with self._guard:
                        self._summaries[row['route_sha256']] = {'error': str(error)[:300]}
                finally:
                    with self._guard:
                        self.pending.discard(row['route_sha256'])

        for k in range(min(workers, len(todo))):
            threading.Thread(target=work, args=(todo[k::workers],), daemon=True).start()
        return len(todo)


def route_of(path):
    """The route inside a run file, or a route file itself."""
    value = json.loads(Path(path).read_text())
    if value.get('schema') == RUN_SCHEMA:
        return validate_run(value)['route']
    require(value.get('schema') == ROUTE_SCHEMA, f'{display_path(path)} is neither a run nor a route')
    return read_route(path)


# ---------------------------------------------------------------------------
# Paths

_extra_roots = []


def allowed_roots():
    return [TT.resolve(), (TT / 'local').resolve()] + [Path(p).resolve() for p in _extra_roots]


def resolve_path(text, cwd=False, roots=None):
    """A path relative to research/target-test (the page's convention; with
    `cwd`, the working directory first) or absolute, refused outside the
    allowed roots (research/target-test, local/ and the scan roots)."""
    path = Path(text)
    if not path.is_absolute():
        path = Path.cwd() / path if cwd and (Path.cwd() / path).exists() else TT / path
    resolved = path.resolve()
    roots = roots if roots is not None else allowed_roots()
    if not any(resolved == root or resolved.is_relative_to(root) for root in roots):
        raise PermissionError(f'{text} is outside the viewer\'s roots')
    return resolved


def display_path(path):
    resolved = Path(path).resolve()
    local = (TT / 'local').resolve()
    if resolved.is_relative_to(local):
        return str(Path('local') / resolved.relative_to(local))
    if resolved.is_relative_to(TT.resolve()):
        return str(resolved.relative_to(TT.resolve()))
    return str(resolved)


# ---------------------------------------------------------------------------
# Server

def job_request(script, operation, root=None, **arguments):
    """Each request imports current job code without reloading viewer threads."""
    command = [sys.executable, '-B', str(HERE / script)]
    if root is not None:
        command += ['--root', str(root)]
    result = subprocess.run(command + ['request'], input=json.dumps({'operation': operation, **arguments}).encode(),
                            capture_output=True, timeout=120, cwd=ROOT)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors='replace').strip()[-2000:] or f'{script} request failed')
    return result.stdout if operation in ('download', 'runner') else json.loads(result.stdout)


def export_request(operation, root=None, **arguments):
    return job_request('lua_export.py', operation, root, **arguments)


def convert_request(operation, root=None, **arguments):
    return job_request('lua_convert.py', operation, root, **arguments)


class TooLarge(ValueError):
    pass

class Handler(BaseHTTPRequestHandler):
    server_version = 'run-view/1'
    index: Index = None
    cache: ReplayCache = None
    STATIC = {'/': ('index.html', 'text/html'), '/index.html': ('index.html', 'text/html'),
              '/runview.js': ('runview.js', 'text/javascript'), '/runview.css': ('runview.css', 'text/css'),
              '/lua-preview.js': ('lua-preview.js', 'text/javascript'),
              '/convert': ('convert.html', 'text/html'), '/convert.js': ('convert.js', 'text/javascript'),
              '/convert.css': ('convert.css', 'text/css'),
              '/pare': ('pare.html', 'text/html'), '/pare.js': ('pare.js', 'text/javascript'),
              '/search': ('search.html', 'text/html'), '/search.js': ('search.js', 'text/javascript'),
              '/search.css': ('search.css', 'text/css')}

    def log_message(self, format, *args):
        if getattr(self.server, 'verbose', False):
            super().log_message(format, *args)

    def _send(self, status, body, content_type, filename=None):
        data = body if isinstance(body, bytes) else body.encode()
        gzipped = not filename and 'gzip' in self.headers.get('Accept-Encoding', '') and len(data) > 20000
        if gzipped:
            data = gzip.compress(data, 5)
        self.send_response(status)
        self.send_header('Content-Type', f'{content_type}; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if filename:
            self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
        if gzipped:
            self.send_header('Content-Encoding', 'gzip')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, value, status=200):
        self._send(status, json.dumps(value, separators=(',', ':')), 'application/json')

    def do_GET(self):
        url = urlparse(self.path)
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        if url.path in self.STATIC:
            name, content_type = self.STATIC[url.path]
            return self._send(200, (ASSETS / name).read_bytes(), content_type)
        if url.path.startswith('/api/search/'):
            return self.search_request(url.path, query)
        if url.path.startswith('/api/lua-export'):
            try:
                root = getattr(self.server, 'export_root', None)
                if url.path == '/api/lua-export/download':
                    data = export_request('download', root, id=query['id'])
                    return self._send(200, data, 'application/octet-stream', f'route-{query["id"][:12]}.lua')
                if url.path == '/api/lua-export/input-runner':
                    data = export_request('runner', root, id=query['id'])
                    return self._send(200, data, 'application/octet-stream', 'input_runner.lua')
                if url.path != '/api/lua-export':
                    return self._json({'error': 'unknown Lua export endpoint'}, 404)
                value = (export_request('status', root, id=query['id']) if 'id' in query else
                         export_request('latest', root, path=str(resolve_path(query['path']))))
                return self._json(value)
            except PermissionError as error:
                return self._json({'error': str(error)}, 403)
            except FileNotFoundError as error:
                return self._json({'error': str(error)}, 404)
            except (ValueError, KeyError, OSError, subprocess.TimeoutExpired) as error:
                return self._json({'error': str(error)}, 400)
        if url.path.startswith('/api/conversions'):
            return self.get_conversions(url.path, query)
        if url.path in ('/api/lua-pare', '/api/lua-pare/options', '/api/lua-pare/download', '/api/lua-pare/input-runner'):
            return self.lua_pare_request(url.path, query)
        routes = {'/api/runs': self.api_runs, '/api/run': self.api_run, '/api/health': self.api_health}
        handler = routes.get(url.path)
        if handler is None:
            return self._json({'error': f'no such path {url.path}'}, 404)
        try:
            self._json(handler(query))
        except PermissionError as error:
            self._json({'error': str(error)}, 403)
        except Exception as error:     # reported to the page, which shows it
            self._json({'error': f'{type(error).__name__}: {error}'}, 400)

    def _body(self, content_type, limit):
        """A same-origin request's body of `content_type`, at most `limit` bytes."""
        origin = self.headers.get('Origin')
        if (origin and urlparse(origin).netloc != self.headers.get('Host')) or self.headers.get('Sec-Fetch-Site') == 'cross-site':
            raise PermissionError('this request must come from the viewer page (same origin)')
        require(self.headers.get('Content-Type', '').split(';')[0] == content_type, f'expected {content_type}')
        length = int(self.headers.get('Content-Length', '0'))
        if length > limit:
            raise TooLarge(f'request body exceeds {limit} bytes')
        require(length > 0, 'empty request body')
        return self.rfile.read(length)

    def do_POST(self):
        url = urlparse(self.path)
        path = url.path
        if path.startswith('/api/search/'):
            return self.search_request(path)
        if path in ('/api/dtm', '/api/conversions'):
            return self.post_conversions(path)
        if path == '/api/lua-pare':
            query = {key: values[-1] for key, values in parse_qs(url.query).items()}
            return self.lua_pare_request(path, query, upload=True)
        if path != '/api/lua-export':
            return self._json({'error': 'unknown POST endpoint'}, 404)
        try:
            document = json.loads(self._body('application/json', 4096))
            require(isinstance(document, dict) and set(document) <= {'path', 'retry'}, 'invalid preparation request')
            require(type(document.get('retry', False)) is bool, 'retry must be boolean')
            require(isinstance(document.get('path'), str), 'path must be a string')
            path = resolve_path(document['path'])
            root = getattr(self.server, 'export_root', None)
            build = self.cache.build_dir if self.cache and self.cache.build_dir else DEFAULT_BUILD
            self._json(export_request('prepare', root, path=str(path), build=str(build),
                                      retry=document.get('retry', False)), 202)
        except PermissionError as error:
            self._json({'error': str(error)}, 403)
        except TooLarge as error:
            self._json({'error': str(error)}, 413)
        except (ValueError, KeyError, OSError, subprocess.TimeoutExpired) as error:
            self._json({'error': str(error)}, 400)

    def _conversion_errors(self, action):
        try:
            return action()
        except PermissionError as error:
            return self._json({'error': str(error)}, 403)
        except TooLarge as error:
            # The unread body would otherwise be parsed as the next request.
            self.close_connection = True
            return self._json({'error': str(error)}, 413)
        except FileNotFoundError as error:
            return self._json({'error': str(error)}, 404)
        except (ValueError, KeyError, OSError, subprocess.TimeoutExpired) as error:
            return self._json({'error': str(error)}, 400)

    def get_conversions(self, path, query):
        root = getattr(self.server, 'convert_root', None)

        def action():
            if path == '/api/conversions/options':
                return self._json(convert_request('options', root))
            if path == '/api/conversions/download':
                value = convert_request('status', root, id=query['id'])
                request = value.get('request') or {}
                name = re.sub(r'[^a-z0-9.-]+', '-', '-'.join(
                    str(request.get(k, '')) for k in ('fighter', 'course', 'time')).lower()).strip('-') or 'conversion'
                data = convert_request('download', root, id=query['id'])
                return self._send(200, data, 'application/octet-stream', f'{name}.lua')
            if path == '/api/conversions/input-runner':
                data = convert_request('runner', root, id=query['id'])
                return self._send(200, data, 'application/octet-stream', 'input_runner.lua')
            if path != '/api/conversions':
                return self._json({'error': 'unknown conversion endpoint'}, 404)
            return self._json(convert_request('status', root, id=query['id']) if 'id' in query
                              else convert_request('list', root))
        return self._conversion_errors(action)

    def post_conversions(self, path):
        root = getattr(self.server, 'convert_root', None)

        def action():
            if path == '/api/dtm':
                data = self._body('application/octet-stream', UPLOAD_LIMIT)
                return self._json(convert_request('upload', root, data=base64.b64encode(data).decode()), 201)
            document = json.loads(self._body('application/json', 8192))
            require(isinstance(document, dict) and set(document) <= {'request', 'retry', 'label'},
                    'invalid conversion request')
            require(type(document.get('retry', False)) is bool, 'retry must be boolean')
            label = document.get('label')
            require(label is None or isinstance(label, str), 'label must be a string')
            return self._json(convert_request('prepare', root, request=document.get('request'),
                                              retry=document.get('retry', False), label=label), 202)
        return self._conversion_errors(action)

    def lua_pare_request(self, path, query, upload=False):
        root = getattr(self.server, 'lua_pare_root', None)

        def action():
            if upload:
                text = self._body('application/octet-stream', UPLOAD_LIMIT).decode('utf-8-sig')
                mode, rng_codes, retry = query.get('ibg', '0'), query.get('rng_codes', '0'), query.get('retry', '0')
                require({mode, rng_codes, retry} <= {'0', '1'}, 'invalid mode or retry')
                build = self.cache.build_dir if self.cache and self.cache.build_dir else DEFAULT_BUILD
                return self._json(job_request('lua_pare.py', 'prepare', root, text=text,
                                              fighter=query['fighter'], course=query['course'], ibg=mode == '1',
                                              rng_codes=rng_codes == '1',
                                              build=str(build), retry=retry == '1'), 202)
            if path == '/api/lua-pare/options':
                return self._json(job_request('lua_pare.py', 'options', root))
            identifier = query['id']
            if path == '/api/lua-pare/download':
                data = job_request('lua_pare.py', 'download', root, id=identifier)
                return self._send(200, data, 'application/octet-stream', f'pared-{identifier[:12]}.lua')
            if path == '/api/lua-pare/input-runner':
                data = job_request('lua_pare.py', 'runner', root, id=identifier)
                return self._send(200, data, 'application/octet-stream', 'input_runner.lua')
            return self._json(job_request('lua_pare.py', 'status', root, id=identifier))
        return self._conversion_errors(action)

    def search_request(self, path, query=None):
        import searchctl
        op = path.removeprefix('/api/search/')
        reads = {'options', 'origins', 'routes', 'list', 'history', 'detail'}
        writes = {'preview', 'submit', 'cancel', 'stop', 'move', 'resume', 'rerun', 'finish-orders',
                  'select', 'verify', 'registration', 'register'}
        if op not in (writes if query is None else reads):
            return self._json({'error': 'unknown search endpoint'}, 404)
        try:
            payload = json.loads(self._body('application/json', 32768)) if query is None else query
            require(isinstance(payload, dict), 'expected a search request object')
            root = getattr(self.server, 'search_root', searchctl.ROOT)
            self._json(searchctl.request(root, op, payload, runs_root=self.index.runs_root))
        except PermissionError as error:
            self._json({'error': str(error)}, 403)
        except TooLarge as error:
            self.close_connection = True
            self._json({'error': str(error)}, 413)
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
            self._json({'error': str(error)}, 400)

    def api_health(self, query):
        return {'ok': True, 'replay': self.cache is not None and self.cache.available()}

    def api_runs(self, query):
        document = self.index.document()
        if self.cache is not None and self.cache.available() and query.get('fill', '1') != '0':
            document['filling'] = self.cache.fill([row for row in document['runs'] if row['registered']])
            document['pending'] = len(self.cache.pending)
        return document

    def api_run(self, query):
        path = resolve_path(query['path'])
        if query.get('search') == '1':
            import searchctl
            root = getattr(self.server, 'search_root', searchctl.ROOT)
            require(path.parent == root/'snapshots', 'search playback requires a saved snapshot')
            cache = self.server.search_cache(searchctl.result_build(root,query.get('job')))
            return cache.document(route_of(path))
        require(self.cache is not None and self.cache.available(), 'no native build: start the server with --build-dir')
        ticks = int(query['ticks']) if query.get('ticks') else None
        return self.cache.document(route_of(path), ticks)


class Server(ThreadingHTTPServer):
    @lru_cache(maxsize=2)
    def _search_cache(self, build, stamp):
        return ReplayCache(build, folder=ROOT / 'build/run-viewer/search-cache')

    def search_cache(self, build):
        return self._search_cache(build, (build / 'scene-start-probe').stat().st_mtime_ns)

    def handle_error(self, request, client_address):
        # A browser that navigates away mid-reply is not a server fault.
        error = sys.exc_info()[1]
        if isinstance(error, (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)


def make_server(host, port, index, cache, verbose=False):
    handler = type('BoundHandler', (Handler,), {'index': index, 'cache': cache})
    server = Server((host, port), handler)
    server.verbose = verbose
    server.daemon_threads = True
    return server


# ---------------------------------------------------------------------------

def _scan_args(values):
    out = [(TT / 'local', 'local')]
    for value in values or ():
        label, _, path = value.rpartition('=') if '=' in value else ('', '', value)
        path = Path(path).expanduser()
        out.append((path, label or path.name))
        _extra_roots.append(path)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--asset-root', type=Path, default=ASSET_ROOT)
    parser.add_argument('--runs-root', type=Path, default=RUNS)
    commands = parser.add_subparsers(dest='command', required=True)
    serve = commands.add_parser('serve', help='run the viewer')
    serve.add_argument('--host', default='0.0.0.0')
    serve.add_argument('--port', type=int, default=8766)
    serve.add_argument('--build-dir', type=Path, default=DEFAULT_BUILD if DEFAULT_BUILD.is_dir() else None,
                       help='native build whose scene-start-probe replays routes')
    serve.add_argument('--scan', action='append', default=[], metavar='[LABEL=]DIR',
                       help='an additional directory to scan recursively for unregistered routes')
    serve.add_argument('--verbose', action='store_true')
    reg = commands.add_parser('register', help='write a run file for a route')
    reg.add_argument('source', help='route file, run directory or local/routes directory')
    reg.add_argument('--name')
    reg.add_argument('--report', type=Path, help='report whose claim the run records')
    reg.add_argument('--tags', default='')
    reg.add_argument('--notes', default='')
    reg.add_argument('--source-kind', default='experiment')
    reg.add_argument('--source-path', help='the experiment or search that produced the route')
    reg.add_argument('--source-commit')
    reg.add_argument('--build-dir', type=Path, default=DEFAULT_BUILD if DEFAULT_BUILD.is_dir() else None)
    reg.add_argument('--no-replay', action='store_true', help='record the claim without checking it natively')
    reg.add_argument('--allow-mismatch', action='store_true')
    reg.add_argument('--force', action='store_true')
    index = commands.add_parser('index', help='print the catalogue')
    index.add_argument('--scan', action='append', default=[], metavar='[LABEL=]DIR')
    rep = commands.add_parser('replay', help='write the playback document of a run or route')
    rep.add_argument('source')
    rep.add_argument('--out', type=Path, required=True)
    rep.add_argument('--build-dir', type=Path, default=DEFAULT_BUILD)
    rep.add_argument('--ticks', type=int)
    args = parser.parse_args()
    if args.command == 'serve':
        scans = _scan_args(args.scan)
        cache = ReplayCache(args.build_dir, args.asset_root) if args.build_dir else None
        server = make_server(args.host, args.port, Index(args.runs_root, scans, cache), cache, args.verbose)
        print(f'run viewer on http://{args.host}:{server.server_address[1]}/ '
              f'(replay {"on" if cache and cache.available() else "off"}; Ctrl-C stops)', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    if args.command == 'register':
        source = {'kind': args.source_kind}
        if args.source_path:
            source['path'] = args.source_path
        if args.source_commit:
            source['commit'] = args.source_commit
        path = register(resolve_path(args.source, cwd=True, roots=[Path('/')]), args.name, args.report,
                        [t for t in args.tags.split(',') if t], args.notes, source, args.runs_root, args.force,
                        None if args.no_replay else args.build_dir, args.asset_root, args.allow_mismatch)
        run = json.loads(path.read_text())
        print(json.dumps({'run': display_path(path), 'fighter': run['fighter'], 'course': run['course'],
                          'claimed': run['claimed'], 'evidence': run['evidence']['status']}))
        return 0
    if args.command == 'index':
        scans = _scan_args(args.scan)
        for row in Index(args.runs_root, scans).rows():
            claim = row.get('claimed') or {}
            print(f"{row.get('fighter', '?'):14} {row.get('course', '?'):20} {str(claim.get('centiseconds')):>6} "
                  f"{str(claim.get('match_frames')):>5}  {(row.get('evidence') or {}).get('status', '?'):18} "
                  f"{'reg ' if row['registered'] else 'scan'} {row['name']}{'  ERROR ' + row['error'] if row.get('error') else ''}")
        return 0
    cache = ReplayCache(args.build_dir, args.asset_root, folder=Path(args.out).parent / '.run-view-cache')
    document = cache.document(route_of(resolve_path(args.source, cwd=True, roots=[Path('/')])), args.ticks)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(document, separators=(',', ':'))
    if args.out.suffix == '.gz':
        args.out.write_bytes(gzip.compress(text.encode()))
    else:
        args.out.write_text(text)
    print(json.dumps({'out': str(args.out), 'result': document['replay']['result']}))
    return 0


if __name__ == '__main__':
    sys.modules.setdefault('run_view', sys.modules[__name__])
    raise SystemExit(main())
