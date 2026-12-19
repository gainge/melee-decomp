#!/usr/bin/env python3
"""Stage viewer: virtual stages, real courses and stage elements drawn in a
browser, with search and route overlays.

The geometry the viewer draws is the Python model's (virtual_stage.Geometry),
evaluated here and shipped as a view document (`btt.stage-view.v1`): lines in
their collision joint's frame, and per animation frame each collision joint's
offset and visibility and each target's position, exactly as
`Geometry.expected_lines` and `Geometry.target_positions` compute them. The
browser only adds offsets, so it never reimplements key-stream decoding,
sampling or the loop rule, and cannot drift from the model the generator and
the engine trailer share.

    stage_view.py serve [--port 8765] [--build-dir build/learn-01/native-gate]
    stage_view.py export out.html course:fox-targets [generated:sloped:1234]
        [--overlay local/search/.../archive.json] [--run DIR]
    stage_view.py json out.json jitter:pichu-targets:910003
    stage_view.py export suite.html suite:local/search/stages/pieces-smoke-01
        [--build-dir build/learn-01/native-gate] [--no-overlays]

`serve` is the working mode: a localhost server (stdlib only) whose pages pick
courses, generator seeds, jitters, stage files and run directories under
research/target-test, and drive stage-element knobs through
`stage_elements.preview` when that module exists. `export` writes one
self-contained HTML page with the view documents inlined, for sharing. Stage
specs: `course:NAME`, `generated:PRESET:SEED`, `jitter:COURSE:SEED`,
`file:PATH`, `element:NAME` and `suite:PATH`, a stage-suite folder
(`<seed>/stage.json`, `<seed>/labels.json`, `<seed>/oracle-*/`) shown as a
review gallery whose export carries every stage with its oracle overlays.
Routes (`best.json` and the like) carry pads only; with `--build-dir` they are
replayed on the native build to draw their trajectory (native-only, never
evidence). When `reachability.py` exists, every loaded stage carries its
optimistic flood fill (`reachability.analyse`).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib
import json
import math
from pathlib import Path
import random
import re
import struct
import sys
import threading
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import virtual_stage as V                      # noqa: E402
from definitions import COURSES                # noqa: E402

TT = HERE.parent                                # research/target-test
ROOT = TT.parents[1]
ASSET_ROOT = TT / 'local/extracted/files'
SPLIT = HERE / 'puzzles/learn-split-v1.json'
ASSETS = HERE / 'stage_view'
SCHEMA = 'btt.stage-view.v1'
KIND_NAMES = {V.FLOOR: 'floor', V.CEILING: 'ceiling', V.RIGHT_WALL: 'right wall', V.LEFT_WALL: 'left wall'}
OVERLAY_FILES = ('archive.json', 'tree.json.gz', 'starts.json.gz')
ROUTE_SCHEMA = 'btt.route.v1'
SUITE_SCHEMA = 'btt.stage-suite-view.v1'
MATO_KIND = 209                                 # It_Kind_Mato


# ---------------------------------------------------------------------------
# Target hit area
#
# A target is the Mato item. Its one hurt capsule comes from the course
# archive's own Mato article (Ground's itemdata, it_8026B40C): bone 0, so the
# item's root joint, with equal end offsets (0, 0, 0), which makes it a sphere
# on the item's position, and the article's radius. The item's position is
# its stage joint's world translation only (itMato_UnkMotion0_Phys), so the
# stage joint's scale never reaches it; the radius is measured through the
# item's root joint matrix (lbColl_80006E58), whose scale is the article's
# attribute scale (Item_8026849C). Fighter hitboxes (it_802703E8) and item
# and projectile hitboxes (it_802706D0) test the same sphere; a hit lands
# when the hitbox's swept segment comes within hitbox radius + this radius of
# the centre, in three dimensions.

# Every course archive carries this f32 (0x40D33333) with attribute scale 1;
# a virtual stage borrows its host course's article, so it is the radius on
# every stage the viewer draws.
MATO_HURT_RADIUS = struct.unpack('>f', bytes.fromhex('40d33333'))[0]


def mato_hurt(archive):
    """The Mato article's hurt spheres in an archive: radius in world units
    (descriptor radius times attribute scale) and centre offset."""
    entries = archive.public('itemdata')
    index = 0
    while entries + 4 * index in archive.relocations:
        entry = archive.pointer(entries + 4 * index)
        index += 1
        kind, = archive.read(entry, 'i')
        if kind != MATO_KIND:
            continue
        article = archive.pointer(entry + 4)
        scale, = archive.read(archive.pointer(article) + 0x60, 'f')
        bones = archive.pointer(article + 8)
        count, = archive.read(bones, 'i')
        descs = archive.pointer(bones + 4)
        out = []
        for j in range(count):
            bone, ax, ay, az, bx, by, bz, radius = archive.read(descs + 32 * j, 'i3f3ff')
            if bone != 0 or (ax, ay, az) != (bx, by, bz):
                raise ValueError(f'Mato hurtbox {j} is not a sphere on the item root (bone {bone})')
            out.append({'radius': radius * scale, 'offset': [ax * scale, ay * scale], 'descriptor_radius': radius,
                        'item_scale': scale})
        return out
    raise ValueError('archive has no Mato article')


def target_hurt(asset_root=None, course=None):
    """The view document's `target_hurt`: the course's own article when one
    is named, otherwise the radius every course archive carries."""
    if course is None:
        return {'shape': 'sphere', 'radius': MATO_HURT_RADIUS, 'offset': [0.0, 0.0],
                'source': 'Mato article (the host course\'s; identical in all 25 course archives)'}
    def read():
        from prepare_assets import Archive
        return mato_hurt(Archive((Path(asset_root) / COURSES[course].archive).read_bytes()))
    spheres = _cached(('mato', course, str(asset_root)), read)
    if len(spheres) != 1:
        raise ValueError(f'{course}: {len(spheres)} Mato hurtboxes; the viewer draws one')
    return {'shape': 'sphere', 'radius': spheres[0]['radius'], 'offset': spheres[0]['offset'],
            'source': f'{COURSES[course].archive} Mato article'}


def presets():
    """The generator presets by the names stage suites record."""
    import stage_suite as SS
    return SS.PARAMS


# ---------------------------------------------------------------------------
# Split labels

def _split():
    return json.loads(SPLIT.read_text())


def _within(seed, bounds):
    return seed is not None and bounds[0] <= seed <= bounds[1]


def split_label(kind, course=None, seed=None):
    """Where a stage sits in the declared train/evaluation split, for the
    page's badge. Viewing a held-out stage is allowed; the badge keeps it
    visible that it is one."""
    split = _split()
    if kind == 'course':
        if course in split['held_out_courses']:
            return {'kind': 'held-out', 'text': 'held-out course'}
        if course in split['jitter_sources']:
            return {'kind': 'seen', 'text': 'seen course (jitter source)'}
        return {'kind': 'seen', 'text': 'seen course'}
    if kind == 'generated':
        if _within(seed, split['held_out_generator_seeds']):
            return {'kind': 'held-out', 'text': 'held-out generator seed'}
        if _within(seed, split['training_generator_seeds']):
            return {'kind': 'training', 'text': 'training generator seed'}
        return {'kind': 'unknown', 'text': 'seed outside the declared split'}
    if kind == 'jitter':
        if course in split['held_out_courses']:
            return {'kind': 'held-out', 'text': 'jitter of a held-out course'}
        if _within(seed, split['held_out_jitter_seeds']):
            return {'kind': 'held-out', 'text': 'held-out jitter seed'}
        if _within(seed, split['training_generator_seeds']):
            return {'kind': 'training', 'text': 'training jitter seed'}
        return {'kind': 'unknown', 'text': 'jitter seed outside the declared split'}
    if kind == 'element':
        return {'kind': 'element', 'text': 'stage element preview'}
    return {'kind': 'unknown', 'text': 'split unknown'}


def _label_for_name(name, labels=None):
    """A stage file's split label from its labels.json or its name
    (stage_suite names stages `PRESET-SEED` and `jitter-COURSE-SEED`)."""
    if name in COURSES:
        return split_label('course', course=name)
    match = re.fullmatch(r'jitter-(.+)-(\d+)', name or '')
    if match:
        return split_label('jitter', course=match[1], seed=int(match[2]))
    seed = labels.get('seed') if labels else None
    if seed is None:
        match = re.fullmatch(r'.*-(\d+)', name or '')
        seed = int(match[1]) if match else None
    return split_label('generated', seed=seed) if seed is not None else split_label('file')


# ---------------------------------------------------------------------------
# The view document

def _solids(geometry):
    """Closed clockwise loops of linked lines per collision joint (the solids)
    with the counterclockwise loops inside them (holes); counterclockwise loops
    inside no solid are outlines only."""
    by_start = {}
    for index, line in enumerate(geometry.lines):
        if not line.platform:
            by_start.setdefault((line.joint, line.v0), index)
    seen, loops = set(), []
    for start, line in enumerate(geometry.lines):
        if line.platform or start in seen:
            continue
        chain, cursor = [], start
        while cursor is not None and cursor not in seen:
            seen.add(cursor)
            chain.append(cursor)
            current = geometry.lines[cursor]
            cursor = by_start.get((current.joint, current.v1))
        if cursor == start and len(chain) >= 3:
            loops.append((line.joint, [geometry.lines[i].v0 for i in chain]))

    def area(points):
        return sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1])) / 2

    def inside(point, polygon):
        x, y = point
        hit = False
        for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                hit = not hit
        return hit

    solids, holes = [], []
    for joint, vertices in loops:
        points = [geometry.vertices[v] for v in vertices]
        (solids if area(points) < 0 else holes).append({'joint': joint, 'vertices': vertices, 'holes': []})
    outlines = []
    for hole in holes:
        probe = geometry.vertices[hole['vertices'][0]]
        owner = next((s for s in solids if s['joint'] == hole['joint'] and
                      inside(probe, [geometry.vertices[v] for v in s['vertices']])), None)
        if owner is None:
            outlines.append(hole['vertices'])
        else:
            owner['holes'].append(hole['vertices'])
    return solids, outlines


def _series(values):
    """A per-frame series, collapsed to one value when it never changes."""
    return values[0] if all(v == values[0] for v in values) else values


def view(geometry, source, split, frame_points=None, warnings=(), extra=None):
    """The view document of a Geometry. `frame_points` are the camera and
    blast-zone points (slots 148 to 152) when the geometry does not override
    them (a real course keeps its own)."""
    warnings = list(warnings)
    animated = any(joint.tracks for joint in geometry.joints)
    end = geometry.end_frame
    frames = int(math.ceil(end)) if animated and end > 0 else 1
    if animated and not float(end).is_integer():
        warnings.append(f'end frame {end} is not whole: integer ticks sample the loop at fractional frames, '
                        'the page shows the frame below')
    approximate = []

    def world(index, frame):
        try:
            return geometry.world(index, frame)
        except ValueError:
            approximate.append(index)
            return geometry.world(index, frame, strict=False)

    joints = []
    for collision in range(geometry.joint_count()):
        model = geometry.bindings.get(collision)
        if model is None:
            joints.append({'binding': None, 'offset': [0.0, 0.0], 'hidden': False})
            continue
        offsets = [list(world(model, f)[:2]) for f in range(frames)]
        hidden = [geometry.hidden(model, f) for f in range(frames)]
        joints.append({'binding': model, 'offset': _series(offsets), 'hidden': _series(hidden)})

    def points(slots):
        out = []
        for slot in slots:
            if slot in geometry.pairs:
                out.append({'slot': slot, 'joint': geometry.pairs[slot],
                            'position': _series([list(world(geometry.pairs[slot], f)[:2]) for f in range(frames)])})
        return out

    if approximate:
        warnings.append(f'joints {sorted(set(approximate))} sit under a rotating or scaling ancestor: '
                        'their positions ignore it (the engine supplies them)')
    semantic = {**(frame_points or {}), **geometry.semantic}
    solids, outlines = _solids(geometry)
    describe = geometry.describe()
    document = {
        'schema': SCHEMA, 'name': geometry.name, 'source': source, 'split': split, 'warnings': warnings,
        'end_frame': end, 'frames': frames,
        'vertices': [list(v) for v in geometry.vertices],
        # Package order: a line's index is its id in the engine (and in the
        # server's geometry reports).
        'lines': [[l.v0, l.v1, l.kind, l.lo_flags, l.joint, l.hazard] for _, l in geometry.ordered()],
        'joints': joints, 'solids': solids, 'outlines': outlines,
        'hazards': [list(h) for h in geometry.hazards],
        'targets': points(V.TARGET_SLOTS), 'flippers': points(V.FLIPPER_SLOTS),
        'spawn': list(geometry.spawn[:2]),
        'frame': {str(slot): list(semantic[slot][:2]) for slot in V.EXTRA_SLOTS if slot in semantic},
        'describe': {k: describe[k] for k in ('vertices', 'lines', 'collision_joints', 'joints', 'tracks',
                                              'bindings', 'hazards', 'hazard_lines', 'flippers')},
        'kinds': {str(k): v for k, v in KIND_NAMES.items()},
        'flags': {'platform': V.PLATFORM, 'ledge': V.LEDGE},
        'target_hurt': target_hurt(),
        'pieces': json.loads(json.dumps(getattr(geometry, 'pieces', None) or [])),
    }
    if extra:
        document.update(extra)
    return document


def world_lines(document, frame):
    """The document's lines on a frame as expected_lines reports them; the
    browser's reconstruction, kept here so the tests can hold it to the model."""
    index = 0 if document['frames'] <= 1 else min(int(_loop(frame, document['end_frame'])), document['frames'] - 1)
    out = []
    for v0, v1, kind, lo_flags, joint, _ in document['lines']:
        state = document['joints'][joint]
        offset = state['offset'] if isinstance(state['offset'][0], (int, float)) else state['offset'][index]
        hidden = state['hidden'] if isinstance(state['hidden'], bool) else state['hidden'][index]
        (x0, y0), (x1, y1) = document['vertices'][v0], document['vertices'][v1]
        out.append((x0 + offset[0], y0 + offset[1], x1 + offset[0], y1 + offset[1], kind,
                    int(bool(lo_flags & V.PLATFORM)), 0 if hidden else 1))
    return out


def _loop(frame, end):
    return math.fmod(frame, end) if end > 0 and frame >= end else frame


# ---------------------------------------------------------------------------
# Sources

_cache = {}
_cache_lock = threading.Lock()
# Every from_course call holds this: it patches the module's validation, and
# the static fallback its read_tracks, for the duration of the call.
_course_lock = threading.Lock()
_validate = V.Geometry.validate


def _validate_course(geometry):
    """Geometry.validate without its refusal of a collision joint bound to the
    model root. That refusal guards virtual packages (course.c cannot bind the
    root), but a real course may bind its root: Luigi's course binds collision
    joint 0 to its map object's root, and the engine loads it as packaged.
    The model's world() handles index 0 like any other joint."""
    bindings = geometry.bindings
    geometry.bindings = {c: m for c, m in bindings.items() if m != 0}
    try:
        _validate(geometry)
    finally:
        geometry.bindings = bindings


def _from_course(asset_root, name, static=False):
    with _course_lock, mock.patch.object(V.Geometry, 'validate', _validate_course):
        if not static:
            return V.from_course(asset_root, name)
        # read_tracks is the only part of from_course that refuses these
        # courses; without it the map, tree and pairs load as packaged.
        with mock.patch.object(V, 'read_tracks', lambda archive, row: (None, None)):
            return V.from_course(asset_root, name)


def _cached(key, build):
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    value = build()
    with _cache_lock:
        _cache[key] = value
    return value


def load_course(name, asset_root=ASSET_ROOT):
    """A real course through from_course; a course whose animation the model
    cannot express is drawn in its descriptor pose, with a warning."""
    if name not in COURSES:
        raise ValueError(f'unknown course {name!r}')
    warnings = []
    try:
        geometry = _cached(('course', name, str(asset_root)), lambda: _from_course(asset_root, name))
    except ValueError as error:
        geometry = _cached(('course-static', name, str(asset_root)), lambda: _from_course(asset_root, name, True))
        warnings.append(f'animation not representable in the model ({error}): drawn in the descriptor pose, '
                        'so moving parts and targets may sit elsewhere in the game')
    frame_points = V.course_frame(asset_root, name)
    return with_reachability(view(geometry, {'kind': 'course', 'course': name}, split_label('course', course=name),
                                  frame_points, warnings, extra={'target_hurt': target_hurt(asset_root, name)}), geometry,
                             frame_points)


def load_generated(preset, seed):
    import stage_suite as SS
    params = presets()
    if preset not in params:
        raise ValueError(f'unknown preset {preset!r}; one of {sorted(params)}')
    geometry = SS.make_stage(SimpleNamespace(course=None, params=preset), seed, params[preset])
    return with_reachability(view(geometry, {'kind': 'generated', 'preset': preset, 'seed': seed},
                                  split_label('generated', seed=seed)), geometry)


def load_jitter(course, seed, asset_root=ASSET_ROOT):
    import stage_suite as SS
    source = _cached(('course', course, str(asset_root)), lambda: _from_course(asset_root, course))
    frame = V.course_frame(asset_root, course)
    geometry = SS.make_stage(SimpleNamespace(course=course, source=source, frame=frame), seed, None)
    return with_reachability(view(geometry, {'kind': 'jitter', 'course': course, 'seed': seed},
                                  split_label('jitter', course=course, seed=seed),
                                  extra={'target_hurt': target_hurt(asset_root, course)}), geometry)


def read_geometry(data):
    """A stage JSON, including the pre-joint-tree form (a `targets` list and
    no joints) the first virtual datasets wrote."""
    if 'joints' in data:
        return V.Geometry.from_json(data)
    defaults = [None, None, None, 0, 0, -1, None]
    lines = [V.Line.from_json(list(row) + defaults[len(row):]) for row in data['lines']]
    return V.Geometry(data['vertices'], lines, data['spawn'],
                      data['targets'], {int(k): v for k, v in data.get('semantic', {}).items()},
                      data.get('name', 'virtual'), data.get('empty_lines_ok', False),
                      flippers=data.get('flippers', []))


def load_file(path):
    path = Path(path)
    raw = path.read_bytes()
    geometry = read_geometry(json.loads(raw))
    labels_path = path.with_name('labels.json')
    labels = json.loads(labels_path.read_text()) if labels_path.is_file() else None
    extra = {'labels': labels} if labels else None
    return with_reachability(view(geometry, {'kind': 'file', 'path': display_path(path),
                                             'sha256': hashlib.sha256(raw).hexdigest()},
                                  _label_for_name(geometry.name, labels), extra=extra), geometry)


# -- stage elements (stage_elements.py, when it exists) ----------------------

_elements = {'module': None, 'mtime': None}


def elements_module():
    """stage_elements, reloaded when its file changes so a running server
    follows edits; None (with the reason) while it does not exist."""
    path = HERE / 'stage_elements.py'
    if not path.is_file():
        return None, 'stage_elements.py does not exist yet'
    mtime = path.stat().st_mtime
    try:
        if _elements['module'] is None:
            _elements['module'] = importlib.import_module('stage_elements')
        elif _elements['mtime'] != mtime:
            _elements['module'] = importlib.reload(_elements['module'])
    except Exception as error:      # a half-written module must not take the server down
        _elements['module'] = None
        return None, f'stage_elements failed to import: {type(error).__name__}: {error}'
    _elements['mtime'] = mtime
    return _elements['module'], None


def _integral(knob):
    return all(isinstance(getattr(knob, f), int) and not isinstance(getattr(knob, f), bool)
               for f in ('low', 'high', 'default'))


def element_catalog():
    module, reason = elements_module()
    if module is None:
        return {'available': False, 'reason': reason}
    out = []
    for name, spec in module.ELEMENTS.items():
        out.append({'name': name, 'doc': getattr(spec, 'doc', ''),
                    'knobs': {k: {'low': knob.low, 'high': knob.high, 'default': knob.default,
                                  'unit': getattr(knob, 'unit', ''), 'doc': getattr(knob, 'doc', ''),
                                  'integer': _integral(knob)}
                              for k, knob in spec.knobs.items()}})
    return {'available': True, 'elements': out}


def load_element(name, knobs=None, mirror=False, angle=0.0, scale=(1.0, 1.0)):
    module, reason = elements_module()
    if module is None:
        raise ValueError(reason)
    if name not in module.ELEMENTS:
        raise ValueError(f'unknown element {name!r}')
    spec = module.ELEMENTS[name]
    values = {k: knob.default for k, knob in spec.knobs.items()}
    for k, value in (knobs or {}).items():
        if k not in spec.knobs:
            raise ValueError(f'{name} has no knob {k!r}')
        values[k] = int(round(value)) if _integral(spec.knobs[k]) else float(value)
    transform = module.Transform(mirror=bool(mirror), angle=float(angle), scale=(float(scale[0]), float(scale[1])))
    geometry = module.preview(name, values, transform)
    source = {'kind': 'element', 'element': name, 'knobs': values,
              'transform': {'mirror': bool(mirror), 'angle': float(angle), 'scale': [float(s) for s in scale]}}
    # Parked targets fill the slots the element leaves empty; the page dims
    # them and leaves them out of its fit.
    extra = {'parked': [int(i) for i in getattr(geometry, 'parked', None) or []]}
    warnings = []
    if hasattr(module, 'outline'):
        try:
            extra['outline'] = module.outline(name, values, transform)
        except Exception as error:     # the preview still shows without it
            warnings.append(f'outline failed: {type(error).__name__}: {error}')
    return with_reachability(view(geometry, source, split_label('element'), warnings=warnings, extra=extra), geometry)


# -- reachability (reachability.py, when it exists) --------------------------

_reach = {'module': None, 'mtime': None}


def reachability_module():
    """reachability, reloaded when its file changes; None (with the reason)
    while it does not exist or fails to import."""
    path = HERE / 'reachability.py'
    if not path.is_file():
        return None, 'reachability.py does not exist yet'
    mtime = path.stat().st_mtime
    try:
        if _reach['module'] is None:
            _reach['module'] = importlib.import_module('reachability')
        elif _reach['mtime'] != mtime:
            _reach['module'] = importlib.reload(_reach['module'])
    except Exception as error:      # a half-written module must not take the server down
        _reach['module'] = None
        return None, f'reachability failed to import: {type(error).__name__}: {error}'
    _reach['mtime'] = mtime
    return _reach['module'], None


def reachability(geometry, compute=True, frame=None):
    """The flood fill's answer for a geometry in the page's form, cached by
    the stage's content and the module's version; `available` false with the
    reason when there is none. Without `compute`, only a cached answer (else
    None): a fill takes about a second, so a gallery asks for each later. A
    real course needs its blast zone as `frame` (generated stages and jitters
    carry their own)."""
    module, reason = reachability_module()
    if module is None:
        return {'available': False, 'reason': reason}
    key = ('reach', _reach['mtime'], hashlib.sha256(json.dumps(geometry.to_json(), sort_keys=True).encode()).hexdigest(),
           json.dumps(frame, sort_keys=True))
    if not compute:
        with _cache_lock:
            return _cache.get(key)

    def build():
        try:
            result = module.analyse(geometry, frame=frame) if frame is not None else module.analyse(geometry)
            out = {'available': True, 'cell': float(result['cell']), 'origin': [float(v) for v in result['origin'][:2]],
                   'reachable': [[int(i), int(j)] for i, j in result['reachable']],
                   'targets': [{'index': int(t['index']), 'reachable': bool(t['reachable']), 'how': t.get('how')}
                               for t in result['targets']]}
        except Exception as error:     # the stage still shows without it
            return {'available': False, 'reason': f'analyse failed: {type(error).__name__}: {error}'[:400]}
        out['reachable_targets'] = sum(t['reachable'] for t in out['targets'])
        return out
    return _cached(key, build)


def with_reachability(document, geometry, frame=None):
    document['reachability'] = reachability(geometry, frame=frame)
    return document


def load_spec(spec, asset_root=ASSET_ROOT):
    """A stage by its command-line spec (see the module docstring)."""
    kind, _, rest = spec.partition(':')
    if kind == 'course':
        return load_course(rest, asset_root)
    if kind == 'generated':
        preset, _, seed = rest.rpartition(':')
        return load_generated(preset or 'default', int(seed))
    if kind == 'jitter':
        course, _, seed = rest.rpartition(':')
        return load_jitter(course, int(seed), asset_root)
    if kind == 'file':
        return load_file(resolve_path(rest, cwd=True))
    if kind == 'element':
        return load_element(rest)
    if kind == 'suite':
        raise ValueError('a suite is a gallery, not one stage: load it with load_suite')
    raise ValueError(f'unknown stage spec {spec!r}')


# ---------------------------------------------------------------------------
# Overlays

def _read_json(path):
    path = Path(path)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt') as stream:
        return json.load(stream)


def _columns(rows, fields):
    return {f: [row.get(f) for row in rows] for f in fields}


def overlay_archive(path):
    """A search archive dump: every archived cell, the approach and launch
    cells and the engine's own collision lines at the root tick (drawn over
    the model's lines, they show any disagreement)."""
    data = _read_json(path)
    return {'kind': 'archive', 'path': display_path(path), 'origin': data.get('origin'),
            'root_tick': data.get('root_tick', 0), 'best_tick': data.get('best_tick'),
            'cells': _columns(data.get('cells', []), ('x', 'y', 'tick', 'mask', 'chosen', 'air')),
            'approaches': _columns(data.get('approaches', []), ('x', 'y', 'tick')),
            'launches': _columns(data.get('launches', []), ('x', 'y', 'tick')),
            'engine_lines': data.get('lines', [])}


def overlay_tree(path):
    data = _read_json(path)
    cells = data.get('cells', [])
    return {'kind': 'tree', 'path': display_path(path), 'origin': data.get('origin'),
            'cells': _columns(cells, ('id', 'parent', 'x', 'y', 'tick', 'mask', 'air'))}


def overlay_starts(path):
    data = _read_json(path)
    return {'kind': 'starts', 'path': display_path(path), 'origin': data.get('origin'),
            'cells': _columns(data.get('cells', []), ('x', 'y', 'tick', 'mask'))}


TRACE_FIELDS = ('tick', 'motion_id', 'ground_or_air', 'broken_targets', 'percent', 'jumps_used', 'facing',
                'outcome', 'terminal')


def _trace_columns(states):
    out = {f: [s.get(f) for s in states] for f in TRACE_FIELDS}
    out['x'] = [s['position'][0] for s in states]
    out['y'] = [s['position'][1] for s in states]
    out['vx'] = [s.get('velocity', (0, 0))[0] for s in states]
    out['vy'] = [s.get('velocity', (0, 0))[1] for s in states]
    return out


def overlay_trace(path):
    states = _read_json(path)
    return {'kind': 'trace', 'path': display_path(path), 'states': _trace_columns(states)}


def _origin_cases():
    import route as R
    return R.origin_cases(ibg=None) + R.calibrated_cases(ibg=None)


def origin_course(origin_id):
    """The course an origin plays on, from its case file."""
    from definitions import course_on
    for path in _origin_cases():
        if path.is_file():
            case = json.loads(path.read_text())
            if case['id'] == origin_id:
                course = course_on(case['origin']['setup']['stage'])
                return next((name for name, c in COURSES.items() if c is course), None)
    return None


def run_stage_file(folder):
    """A run directory's virtual stage: beside its outputs, or one level up
    (stage suites keep stage.json beside each oracle directory)."""
    for candidate in (folder / 'stage.json', folder.parent / 'stage.json'):
        if candidate.is_file():
            return candidate
    return None


def overlay_route(path, build_dir, asset_root=ASSET_ROOT):
    """A route's trajectory, replayed tick by tick on the native build (on
    its virtual stage when the run had one)."""
    import puzzles as P
    import route as R
    path = Path(path)
    route = R.Route.from_json(_read_json(path))
    origin = P.find_origin(route.origin_id)
    stage_file = run_stage_file(path.parent)
    virtual = read_geometry(_read_json(stage_file)) if stage_file else None
    with R.RouteSession(Path(build_dir) / 'scene-start-probe', asset_root, origin, virtual_stage=virtual) as session, \
            R.RouteServer(session) as server:
        states = [server.state]
        for pad in route.pads:
            states.append(server.step((pad,)))
    return {'kind': 'trace', 'path': display_path(path), 'origin': route.origin_id, 'replayed': True,
            'states': _trace_columns(states)}


def overlay_for(path, build_dir=None, asset_root=ASSET_ROOT):
    """An overlay by file name: archive dumps, trees, start sets, traces and
    (with a build) routes."""
    path = Path(path)
    name = path.name
    if name == 'archive.json' or name.endswith('.archive.json'):
        return overlay_archive(path)
    if name == 'tree.json.gz':
        return overlay_tree(path)
    if name == 'starts.json.gz':
        return overlay_starts(path)
    if name.endswith('.trace.json'):
        return overlay_trace(path)
    if is_route(path):
        if build_dir is None:
            raise ValueError('a route carries pads only; replaying it needs --build-dir')
        return _cached(('route', str(path), path.stat().st_mtime, str(build_dir)),
                       lambda: overlay_route(path, build_dir, asset_root))
    raise ValueError(f'{name} is not an overlay this viewer reads')


def is_route(path):
    path = Path(path)
    if path.suffix != '.json' or path.stat().st_size > 2_000_000:
        return False
    with open(path, 'rb') as stream:
        head = stream.read(64)
    return ROUTE_SCHEMA.encode() in head


def run_overlays(folder):
    """The overlay files of a run directory, cheapest first."""
    folder = Path(folder)
    found = [folder / name for name in OVERLAY_FILES if (folder / name).is_file()]
    found += sorted(folder.glob('*.trace.json'))
    found += sorted(folder.glob('*.archive.json'))
    return found


def best_route(folder):
    """A run's best route: best.json, else (an unsolved oracle run) its
    highest frontier-NN.json, the earliest state that broke the most targets."""
    best = Path(folder) / 'best.json'
    if best.is_file():
        return best
    frontiers = sorted(Path(folder).glob('frontier-[0-9][0-9].json'))
    return frontiers[-1] if frontiers else None


def load_run(folder, build_dir=None, asset_root=ASSET_ROOT):
    """A run directory as a stage and its overlays: its stage.json, or the
    course of the origin its outputs name."""
    folder = Path(folder)
    stage_file = run_stage_file(folder)
    overlays = []
    for path in run_overlays(folder):
        try:
            overlays.append(overlay_for(path))
        except (ValueError, KeyError, OSError) as error:
            overlays.append({'kind': 'error', 'path': display_path(path), 'error': str(error)})
    if stage_file:
        document = load_file(stage_file)
    else:
        origin = next((o.get('origin') for o in overlays if o.get('origin')), None)
        course = origin_course(origin) if origin else None
        if course is None:
            raise ValueError(f'{display_path(folder)} has no stage.json and names no known origin')
        document = load_course(course, asset_root)
    best = best_route(folder)
    document['routes'] = [display_path(p) for p in sorted(folder.glob('*.json')) if p.name != 'stage.json' and
                          is_route(p)]
    document['overlays'] = overlays
    if build_dir is not None and best is not None:
        try:
            document['overlays'].append(overlay_for(best, build_dir, asset_root))
        except Exception as error:   # a replay failure must still show the run
            document['overlays'].append({'kind': 'error', 'path': display_path(best), 'error': str(error)[:400]})
    return document


# ---------------------------------------------------------------------------
# Suites: a stage_suite folder as a review gallery

def _seed_key(path):
    return (0, int(path.name), '') if path.name.isdigit() else (1, 0, path.name)


def suite_folders(folder):
    """The suite's stage folders (those holding a stage.json), by seed."""
    return sorted((p for p in Path(folder).iterdir() if p.is_dir() and (p / 'stage.json').is_file()), key=_seed_key)


def oracle_summary(labels):
    """The first oracle run of a labels.json: targets broken by its best
    route, and the targets no archived route ever broke (the ones missing from
    `earliest_breaks`)."""
    runs = (labels or {}).get('oracle') or []
    if not runs:
        return None
    run = runs[0]
    breaks = run.get('earliest_breaks') or {}
    return {'seed': run.get('seed'), 'completed': run.get('completed'), 'targets': run.get('targets'),
            'first_tick': run.get('first_tick'), 'seconds': run.get('seconds'),
            'never_broken': [i for i in range(len(V.TARGET_SLOTS)) if str(i) not in breaks]}


def piece_summary(piece):
    transform = piece.get('transform') or {}
    return {'element': piece.get('element'), 'angle': transform.get('angle', 0.0), 'mirror': bool(transform.get('mirror')),
            'targets': piece.get('targets') or [], 'spawn': bool(piece.get('spawn'))}


def reach_summary(reach):
    """A gallery row's fill verdict: targets the fill reaches, of ten."""
    if not reach or not reach.get('available'):
        return {'pending': reach is None, 'reason': (reach or {}).get('reason')}
    return {'targets': reach['reachable_targets'], 'of': len(reach['targets']),
            'unreachable': [t['index'] for t in reach['targets'] if not t['reachable']]}


def suite_row(folder, reach=True):
    """One gallery row: labels, oracle outcome, pieces, the fill's verdict
    (only when cached, without `reach`) and a frame-0 thumbnail of the stage."""
    stage = folder / 'stage.json'
    data = json.loads(stage.read_text())
    geometry = read_geometry(data)
    labels_path = folder / 'labels.json'
    labels = json.loads(labels_path.read_text()) if labels_path.is_file() else None
    runs = sorted(p for p in folder.iterdir() if p.is_dir() and p.name.startswith('oracle-'))
    oracle = oracle_summary(labels)
    return {
        'seed': int(folder.name) if folder.name.isdigit() else folder.name, 'name': geometry.name,
        'stage': display_path(stage), 'run': display_path(runs[0]) if runs else None,
        'status': 'labelled' if labels else ('running' if runs else 'pending'),
        'solvable': labels.get('solvable') if labels else None, 'difficulty': labels.get('difficulty') if labels else None,
        'params': (labels or {}).get('params'), 'oracle': oracle,
        'pieces': [piece_summary(p) for p in data.get('pieces') or []],
        'split': _label_for_name(geometry.name, labels),
        'reach': reach_summary(reachability(geometry, compute=reach)),
        'thumb': {'lines': [[round(c, 2) for c in line[:4]] + [line[4], line[5]]
                            for line in geometry.expected_lines(0) if line[6]],
                  'targets': [[round(c, 2) for c in p[:2]] for p in geometry.target_positions(0)],
                  'spawn': [round(c, 2) for c in geometry.spawn[:2]]},
    }


def load_suite(folder, reach=True):
    """The gallery of a stage-suite folder (rows only; each stage loads
    when opened)."""
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError(f'{display_path(folder)} is not a folder (yet)')
    suite_file = folder / 'suite.json'
    rows = []
    for stage in suite_folders(folder):
        try:
            rows.append(suite_row(stage, reach))
        except (ValueError, KeyError, OSError, json.JSONDecodeError) as error:
            rows.append({'seed': stage.name, 'name': stage.name, 'status': 'error', 'error': str(error)[:400],
                         'stage': display_path(stage / 'stage.json'), 'run': None, 'pieces': []})
    if not rows:
        raise ValueError(f'{display_path(folder)} holds no <seed>/stage.json')
    return {'schema': SUITE_SCHEMA, 'path': display_path(folder),
            'suite': json.loads(suite_file.read_text()) if suite_file.is_file() else None, 'rows': rows}


def suite_document(row, build_dir=None, asset_root=ASSET_ROOT, overlays=True):
    """A gallery row's stage as the page opens it: its oracle run with the
    run's overlays (and, with a build, the best route replayed), else the
    stage file alone."""
    if row.get('run') and overlays:
        return load_run(resolve_path(row['run']), build_dir, asset_root)
    return load_file(resolve_path(row['stage']))


# ---------------------------------------------------------------------------
# Paths: the server reads only under research/target-test (and local/,
# a symlink to the Windows checkout).

def allowed_roots():
    return [TT.resolve(), (TT / 'local').resolve()]


def resolve_path(text, cwd=False):
    """A path relative to research/target-test (the page's convention; with
    `cwd`, the command line's working directory first) or absolute, refused
    outside the allowed roots."""
    path = Path(text)
    if not path.is_absolute():
        path = Path.cwd() / path if cwd and (Path.cwd() / path).exists() else TT / path
    resolved = path.resolve()
    if not any(resolved == root or resolved.is_relative_to(root) for root in allowed_roots()):
        raise PermissionError(f'{text} is outside research/target-test')
    return resolved


def display_path(path):
    resolved = Path(path).resolve()
    local = (TT / 'local').resolve()
    if resolved.is_relative_to(local):
        return str(Path('local') / resolved.relative_to(local))
    if resolved.is_relative_to(TT.resolve()):
        return str(resolved.relative_to(TT.resolve()))
    return str(resolved)


def classify_entry(path):
    name = path.name
    if path.is_dir():
        return 'dir'
    if name == 'stage.json':
        return 'stage'
    if name == 'labels.json':
        return 'labels'
    if name in OVERLAY_FILES or name.endswith(('.trace.json', '.archive.json')):
        return 'overlay'
    if name.endswith('.json'):
        try:
            return 'route' if is_route(path) else 'json'
        except OSError:
            return 'json'
    return None


def listing(text):
    folder = resolve_path(text or 'local/search')
    if not folder.is_dir():
        raise ValueError(f'{text} is not a directory')
    entries = []
    for child in sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name)):
        kind = classify_entry(child)
        if kind:
            entries.append({'name': child.name, 'kind': kind})
    shown = display_path(folder)
    parent = None if folder in allowed_roots() else display_path(folder.parent)
    is_run = any(e['kind'] in ('stage', 'overlay') for e in entries)
    is_suite = (folder / 'suite.json').is_file() or any((folder / e['name'] / 'stage.json').is_file()
                                                       for e in entries if e['kind'] == 'dir')
    return {'path': shown, 'parent': parent, 'entries': entries, 'run': is_run, 'suite': is_suite}


# ---------------------------------------------------------------------------
# Catalog

def catalog(build_dir=None):
    split = _split()
    courses = []
    for name in sorted(COURSES):
        courses.append({'name': name, 'split': split_label('course', course=name)})
    return {'courses': courses, 'presets': sorted(presets()), 'jitter_sources': split['jitter_sources'],
            'seed_ranges': {k: split[k] for k in ('training_generator_seeds', 'held_out_generator_seeds',
                                                  'held_out_jitter_seeds')},
            'replay': build_dir is not None, 'elements': element_catalog()['available'],
            'reachability': reachability_module()[0] is not None}


# ---------------------------------------------------------------------------
# Pages

def page(documents=None):
    """The viewer page; with `documents` (a list of view documents, or a
    suite gallery as {'suite', 'documents'} whose rows name their document by
    index), a self-contained export carrying them (no server needed)."""
    text = (ASSETS / 'index.html').read_text()
    if documents is None:
        return text
    css = (ASSETS / 'viewer.css').read_text()
    js = (ASSETS / 'viewer.js').read_text()
    data = json.dumps(documents, separators=(',', ':')).replace('</', '<\\/')
    js = js.replace('</script', '<\\/script')
    text = text.replace('<link rel="stylesheet" href="viewer.css">', f'<style>\n{css}\n</style>')
    text = text.replace('<script src="viewer.js"></script>',
                        f'<script type="application/json" id="embedded">{data}</script>\n<script>\n{js}\n</script>')
    return text


class Handler(BaseHTTPRequestHandler):
    server_version = 'stage-view/1'
    build_dir = None
    asset_root = ASSET_ROOT
    STATIC = {'/': ('index.html', 'text/html'), '/index.html': ('index.html', 'text/html'),
              '/viewer.js': ('viewer.js', 'text/javascript'), '/viewer.css': ('viewer.css', 'text/css')}

    def log_message(self, format, *args):
        if getattr(self.server, 'verbose', False):
            super().log_message(format, *args)

    def _send(self, status, body, content_type):
        data = body if isinstance(body, bytes) else body.encode()
        if 'gzip' in self.headers.get('Accept-Encoding', '') and len(data) > 20000:
            data = gzip.compress(data, 5)
            gzipped = True
        else:
            gzipped = False
        self.send_response(status)
        self.send_header('Content-Type', f'{content_type}; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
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
        routes = {'/api/catalog': self.api_catalog, '/api/stage': self.api_stage, '/api/ls': self.api_ls,
                  '/api/overlay': self.api_overlay, '/api/run': self.api_run, '/api/elements': self.api_elements,
                  '/api/suite': self.api_suite, '/api/suite-reach': self.api_suite_reach}
        handler = routes.get(url.path)
        if handler is None:
            return self._json({'error': f'no such path {url.path}'}, 404)
        try:
            self._json(handler(query))
        except PermissionError as error:
            self._json({'error': str(error)}, 403)
        except Exception as error:     # reported to the page, which shows it
            self._json({'error': f'{type(error).__name__}: {error}'}, 400)

    def api_catalog(self, query):
        return catalog(self.build_dir)

    def api_elements(self, query):
        return element_catalog()

    def api_ls(self, query):
        return listing(query.get('path', 'local/search'))

    def api_stage(self, query):
        source = query.get('source')
        if source == 'course':
            return load_course(query['name'], self.asset_root)
        if source == 'generated':
            return load_generated(query.get('preset', 'default'), int(query['seed']))
        if source == 'jitter':
            return load_jitter(query['course'], int(query['seed']), self.asset_root)
        if source == 'file':
            return load_file(resolve_path(query['path']))
        if source == 'element':
            knobs = json.loads(query.get('knobs', '{}'))
            scale = (float(query.get('sx', 1.0)), float(query.get('sy', 1.0)))
            return load_element(query['name'], knobs, query.get('mirror') in ('1', 'true'),
                                float(query.get('angle', 0.0)), scale)
        raise ValueError(f'unknown source {source!r}')

    def api_overlay(self, query):
        return overlay_for(resolve_path(query['path']), self.build_dir, self.asset_root)

    def api_suite(self, query):
        return load_suite(resolve_path(query['path']), reach=False)

    def api_suite_reach(self, query):
        """One gallery row's fill verdict, computed (and cached for the
        stage's own load)."""
        path = resolve_path(query['stage'])
        if path.name != 'stage.json':
            raise ValueError('name a stage.json')
        return reach_summary(reachability(read_geometry(json.loads(path.read_text()))))

    def api_run(self, query):
        return load_run(resolve_path(query['path']), self.build_dir if query.get('replay') == '1' else None,
                        self.asset_root)


def make_server(host, port, build_dir=None, asset_root=ASSET_ROOT, verbose=False):
    handler = type('BoundHandler', (Handler,), {'build_dir': build_dir, 'asset_root': asset_root})
    server = ThreadingHTTPServer((host, port), handler)
    server.verbose = verbose
    server.daemon_threads = True
    return server


# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--asset-root', type=Path, default=ASSET_ROOT)
    commands = parser.add_subparsers(dest='command', required=True)
    serve = commands.add_parser('serve', help='run the viewer on a localhost port')
    serve.add_argument('--port', type=int, default=8765)
    serve.add_argument('--host', default='127.0.0.1',
                       help='bind address; 127.0.0.1 is reachable from the Windows browser through WSL localhost forwarding')
    serve.add_argument('--build-dir', type=Path, help='native build whose scene-start-probe replays routes')
    serve.add_argument('--verbose', action='store_true')
    for name in ('export', 'json'):
        sub = commands.add_parser(name, help='write a self-contained HTML page' if name == 'export'
                                  else 'write the view documents as JSON')
        sub.add_argument('output', type=Path)
        sub.add_argument('stages', nargs='*', help='course:NAME, generated:PRESET:SEED, jitter:COURSE:SEED, '
                         'file:PATH or element:NAME (two stages open side by side)')
        sub.add_argument('--run', type=Path, action='append', default=[],
                         help='a run directory: its stage (or its origin\'s course) and its overlays')
        sub.add_argument('--overlay', type=Path, action='append', default=[],
                         help='an overlay file for the first stage')
        sub.add_argument('--build-dir', type=Path, help='replay routes on this native build')
        sub.add_argument('--no-overlays', action='store_true',
                         help='suite stages without their oracle overlays (a much smaller page)')
    args = parser.parse_args()
    if args.command == 'serve':
        server = make_server(args.host, args.port, args.build_dir, args.asset_root, args.verbose)
        print(f'stage viewer on http://localhost:{server.server_address[1]}/ (Ctrl-C stops)', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    suites = [s for s in args.stages if s.startswith('suite:')]
    if len(suites) > 1:
        parser.error('one suite per page')
    documents = [load_run(resolve_path(str(r), cwd=True), args.build_dir, args.asset_root) for r in args.run]
    documents += [load_spec(s, args.asset_root) for s in args.stages if not s.startswith('suite:')]
    suite = None
    if suites:
        suite = load_suite(resolve_path(suites[0].partition(':')[2], cwd=True))
        for row in suite['rows']:
            if row['status'] == 'error':
                continue
            row['document'] = len(documents)
            documents.append(suite_document(row, args.build_dir, args.asset_root, overlays=not args.no_overlays))
    if not documents:
        parser.error('name at least one stage or --run')
    for path in args.overlay:
        documents[0].setdefault('overlays', []).append(overlay_for(resolve_path(str(path), cwd=True), args.build_dir,
                                                                   args.asset_root))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = {'suite': suite, 'documents': documents} if suite else documents
    if args.command == 'export':
        args.output.write_text(page(payload))
    else:
        args.output.write_text(json.dumps(payload) + '\n')
    print(f'wrote {args.output} ({args.output.stat().st_size} bytes, {len(documents)} stage(s))')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
