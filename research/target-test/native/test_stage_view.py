#!/usr/bin/env python3
"""Stage viewer (stage_view.py): what the page draws is the model.

The view document's lines, rebuilt from collision-joint offsets as the page
rebuilds them, equal Geometry.expected_lines on every frame of the loop and
past it, and its targets equal target_positions, for generated stages of
every preset (moving, appearing, sloped) and, with course archives, for real
courses with moving targets and bound platforms; the page's own JavaScript
(viewer.js Core, under node when it is installed) rebuilds the same lines.
Courses whose animation the model cannot express load static with a warning;
split labels follow learn-split-v1.json; legacy stage files load; overlays
read archive, tree, start and trace files; stage elements load through the
stage_elements contract (a stub, and the real module when it exists, whose
outline edges must be lines of its preview under every transform); the
server answers its pages and API and refuses paths outside
research/target-test; an export is one self-contained page. The target hit
area every document serves is the Mato article's hurt sphere: read from each
course archive, equal on all of them, and equal to the radius and contact
geometry the Dolphin reference evidence recorded. A stage-suite folder loads
as a gallery (oracle outcome, never-broken targets, pieces, thumbnails, the
best route or the highest frontier route) and exports as one page; stage
pieces ride in every document; the reachability fill reaches the page in its
contract form, with a course's blast zone, cached, and lazily for a gallery
(the fill itself is stubbed elsewhere, so the test stays quick). No engine or
build is needed."""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import math
import random
import shutil
import struct
import subprocess
import tempfile
import threading
from types import SimpleNamespace
from unittest import mock
import urllib.error
import urllib.request

import stage_suite as SS
import stage_view as SV
import virtual_stage as V
from dtm_intake import ROOT, require
from definitions import COURSES

HERE = Path(__file__).resolve().parent
# HurtCapsule.scale of every Mato in the Dolphin reference evidence.
MATO_RADIUS_BITS = '40d33333'
MATO_RADIUS = struct.unpack('>f', bytes.fromhex(MATO_RADIUS_BITS))[0]


def same_lines(document, geometry, frame):
    got = SV.world_lines(document, frame)
    want = geometry.expected_lines(frame)
    require(got == [tuple(row) for row in want], f'{geometry.name}: lines differ on frame {frame}')


def same_targets(document, geometry, frame):
    index = 0 if document['frames'] <= 1 else min(int(SV._loop(frame, document['end_frame'])), document['frames'] - 1)
    got = [tuple(t['position'] if isinstance(t['position'][0], float) else t['position'][index]) for t in document['targets']]
    want = [tuple(p[:2]) for p in geometry.target_positions(frame)]
    require(got == want, f'{geometry.name}: targets differ on frame {frame}')


def frames_to_check(document, stride=1):
    end = document['frames']
    return list(range(0, end, stride)) + [end, end + 17, 3 * end + 5] if end > 1 else [0, 50]


def generated():
    checked = {}
    for preset, params in SS.PARAMS.items():
        moving = 0
        for seed in range(1000, 1006):
            geometry = SS.make_stage(SimpleNamespace(course=None, params=preset), seed, params)
            document = SV.view(geometry, {'kind': 'generated'}, SV.split_label('generated', seed=seed))
            json.loads(json.dumps(document))
            for frame in frames_to_check(document):
                same_lines(document, geometry, frame)
                same_targets(document, geometry, frame)
            moving += document['frames'] > 1
            require(document['target_hurt']['radius'] == MATO_RADIUS, f'{preset}-{seed}: target hit area radius')
            solid_lines = sum(len(s['vertices']) + sum(len(h) for h in s['holes']) for s in document['solids'])
            closed = sum(not line.platform for line in geometry.lines)
            require(solid_lines == closed, f'{preset}-{seed}: {closed - solid_lines} solid lines outside a closed loop')
        checked[preset] = {'stages': 6, 'moving': moving}
    require(checked['easy-moving']['moving'] == 6, 'easy-moving stages should all animate')
    return checked


def courses(asset_root):
    out = {}
    for name in ('fox-targets', 'pichu-targets', 'young-link-targets', 'zelda-targets', 'peach-targets'):
        geometry = V.from_course(asset_root, name)
        document = SV.load_course(name, asset_root)
        require(not document['warnings'], f'{name}: {document["warnings"]}')
        for frame in frames_to_check(document, stride=7):
            same_lines(document, geometry, frame)
            same_targets(document, geometry, frame)
        require(set(document['frame']) == {'148', '149', '150', '151', '152'}, f'{name}: camera and blast points missing')
        require(document['target_hurt'] == {**document['target_hurt'], 'shape': 'sphere', 'radius': MATO_RADIUS,
                                            'offset': [0.0, 0.0]}, f'{name}: target hit area')
        out[name] = {'frames': document['frames'], 'lines': len(document['lines']), 'solids': len(document['solids'])}
    static = SV.load_course('mario-targets', asset_root)
    require(static['frames'] == 1 and static['warnings'], 'a course the model cannot animate loads static, with a warning')
    out['mario-targets'] = {'static': True}
    # Luigi's course binds collision joint 0 to its map object's root, which a
    # virtual package cannot; the real course still loads.
    luigi = SV.load_course('luigi-targets', asset_root)
    require(luigi['joints'][0]['binding'] == 0 and luigi['lines'], 'a course binding its model root loads')
    out['luigi-targets'] = {'static': luigi['frames'] == 1, 'lines': len(luigi['lines'])}
    jitter = SV.load_jitter('pichu-targets', 910003, asset_root)
    require(jitter['split']['kind'] == 'held-out' and jitter['frames'] > 1, 'held-out jitter seed labelled, still animated')
    require(jitter['target_hurt']['radius'] == MATO_RADIUS, 'jitter target hit area')
    return out


def _hex3(text):
    return struct.unpack('>3f', bytes.fromhex(text))


def _walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def target_hit_area(asset_root):
    """The served hit area against its derivation: the Dolphin reference
    records hurt radius 0x40D33333 on a root-bound sphere at the target's
    position and a fighter contact point that far from it (lbColl_80006E58
    puts the contact on the scaled hurt surface, so its distance is the radius
    after the item's scale); every course archive's Mato article carries that
    sphere with item scale 1; the server serves it for courses and generated
    stages alike."""
    require(SV.MATO_HURT_RADIUS == MATO_RADIUS, 'stage_view radius constant')
    radii, contacts = set(), []
    for name in ('wait-integrated-route214-checkpoint.json', 'wait-integrated-fighter-hit-checkpoint.json'):
        for node in _walk(json.loads((HERE / name).read_text())):
            if 'hurt0.scale' in node:
                radii.add(node['hurt0.scale'])
                require(node['hurt0.a_offset'] == node['hurt0.b_offset'] == '0' * 24 and node['hurt0.root_alias'],
                        f'{name}: Mato hurtbox is a root sphere')
            event, callback = node.get('event'), node.get('target_callback')
            if isinstance(event, dict) and 'hurt_coll_position' in event and isinstance(callback, dict):
                contacts.append(math.dist(_hex3(event['hurt_coll_position']), _hex3(callback['position'])))
    require(radii == {MATO_RADIUS_BITS}, f'reference Mato hurt radii {sorted(radii)}')
    require(contacts and all(abs(d - MATO_RADIUS) < 1e-5 for d in contacts), f'reference contact distances {contacts}')
    out = {'reference_radius_bits': MATO_RADIUS_BITS, 'reference_contacts': [round(d, 6) for d in contacts]}
    if not (asset_root / COURSES['fox-targets'].archive).is_file():
        out['archives'] = 'skipped: course archives missing'
        return out
    from prepare_assets import Archive
    for name, course in COURSES.items():
        spheres = SV.mato_hurt(Archive((asset_root / course.archive).read_bytes()))
        require(len(spheres) == 1 and spheres[0]['radius'] == MATO_RADIUS and spheres[0]['item_scale'] == 1.0 and
                spheres[0]['offset'] == [0.0, 0.0], f'{name}: Mato article hurt sphere {spheres}')
    httpd = SV.make_server('127.0.0.1', 0, asset_root=asset_root)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}/api/stage?'
    try:
        for query in ('source=course&name=fox-targets', 'source=generated&preset=default&seed=1000'):
            status, body = get(base + query)
            require(status == 200 and json.loads(body)['target_hurt']['radius'] == MATO_RADIUS, f'served radius: {query}')
    finally:
        httpd.shutdown()
    out['archives'] = len(COURSES)
    return out


def labels():
    require(SV.split_label('course', course='yoshi-targets')['kind'] == 'held-out', 'yoshi is held out')
    require(SV.split_label('course', course='fox-targets')['kind'] == 'seen', 'fox is seen')
    require(SV.split_label('generated', seed=900123)['kind'] == 'held-out', 'held-out generator seed')
    require(SV.split_label('generated', seed=1234)['kind'] == 'training', 'training generator seed')
    require(SV.split_label('jitter', course='fox-targets', seed=910500)['kind'] == 'held-out', 'held-out jitter seed')
    require(SV._label_for_name('jitter-fox-targets-5000')['kind'] == 'training', 'jitter name parsed')
    require(SV._label_for_name('default-900001')['kind'] == 'held-out', 'generated name parsed')
    return True


def files_and_overlays(folder):
    stage = folder / 'run' / 'stage.json'
    stage.parent.mkdir()
    geometry = V.generate(random.Random(7), V.EASY_MOVING, name='easy-moving-1007')
    stage.write_text(json.dumps(geometry.to_json()))
    document = SV.load_file(stage)
    require(document['split']['kind'] == 'training' and document['frames'] > 1, 'stage file labelled by name, animated')
    legacy = folder / 'legacy.json'
    legacy.write_text(json.dumps({'name': 'easy-1000', 'vertices': [[-50, 0], [50, 0], [50, -10], [-50, -10]],
                                  'lines': [[0, 1, 1, 0], [1, 2, 4, 0], [2, 3, 2, 0], [3, 0, 8, 0]],
                                  'spawn': [0, 10], 'targets': [[x * 9 - 40, 30] for x in range(10)]}))
    old = SV.load_file(legacy)
    require(len(old['solids']) == 1 and len(old['targets']) == 10, 'pre-joint stage files load')
    cells = [{'x': 1.0, 'y': 2.0, 'tick': 5, 'mask': 3, 'chosen': 2, 'air': 1}]
    (stage.parent / 'archive.json').write_text(json.dumps({'origin': 'o', 'root_tick': 0, 'cells': cells,
                                                           'lines': [[0, 0, 1, 0, 1, 0, 1]]}))
    with gzip.open(stage.parent / 'tree.json.gz', 'wt') as stream:
        json.dump({'cells': [dict(cells[0], id=0, parent=None)]}, stream)
    with gzip.open(stage.parent / 'starts.json.gz', 'wt') as stream:
        json.dump({'cells': cells}, stream)
    state = {'tick': 0, 'position': [1.0, 2.0], 'velocity': [0.5, 0.0], 'motion_id': 1, 'ground_or_air': 0,
             'broken_targets': 0}
    (stage.parent / 'r.trace.json').write_text(json.dumps([state, dict(state, tick=1)]))
    (stage.parent / 'best.json').write_text(json.dumps({'schema': 'btt.route.v1', 'origin': 'o', 'pads': ['00']}))
    run = SV.load_run(stage.parent)
    kinds = sorted(o['kind'] for o in run['overlays'])
    require(kinds == ['archive', 'starts', 'trace', 'tree'], f'run overlays: {kinds}')
    require(run['routes'] and run['routes'][0].endswith('best.json'), 'routes listed')
    archive = next(o for o in run['overlays'] if o['kind'] == 'archive')
    require(archive['cells']['mask'] == [3] and archive['engine_lines'], 'archive columns')
    try:
        SV.overlay_for(stage.parent / 'best.json')
        raise AssertionError('a route without a build should be refused')
    except ValueError:
        pass
    return {'overlays': kinds}


class Knob(SimpleNamespace):
    pass


def stub_elements():
    """The stage_elements contract with a stub module: a box whose width is a
    knob, mirrored and scaled by the transform."""
    calls = []

    def preview(name, knobs, transform):
        calls.append((name, knobs, transform))
        w = knobs['w'] * transform.scale[0]
        stage = V.generate(random.Random(1), V.EASY, name=f'element-{name}')
        geometry = V.Geometry([(-w, 0), (w, 0), (w, -10), (-w, -10)], [V.Line(0, 1, 1), V.Line(1, 2, 4), V.Line(2, 3, 2),
                              V.Line(3, 0, 8)], (0, 10), stage.targets, semantic=V.FRAME, name=f'element-{name}')
        geometry.parked = [3, 4]
        return geometry

    def outline(name, knobs, transform):
        w = knobs['w'] * transform.scale[0]
        return {'edges': [{'local': [[-w, 0], [w, 0]], 'world': [[-w, 0], [w, 0]], 'kind_local': 2, 'kind': 1,
                           'ledge': False, 'hazard': False}], 'notes': ['stub']}

    module = SimpleNamespace(
        ELEMENTS={'box': SimpleNamespace(doc='a box', knobs={'w': Knob(low=10, high=60, default=20, unit='u', doc='half width')})},
        Transform=lambda mirror=False, angle=0.0, scale=(1.0, 1.0): SimpleNamespace(mirror=mirror, angle=angle, scale=scale),
        preview=preview, outline=outline)
    with mock.patch.object(SV, 'elements_module', lambda: (module, None)):
        catalog = SV.element_catalog()
        require(catalog['available'] and catalog['elements'][0]['knobs']['w']['integer'], 'stub catalog')
        document = SV.load_element('box', {'w': 30.4}, mirror=True, angle=15, scale=(2, 1))
        require(calls[-1][1] == {'w': 30} and calls[-1][2].mirror and calls[-1][2].scale == (2.0, 1.0), 'knobs and transform passed')
        require(document['vertices'][1][0] == 60.0 and document['split']['kind'] == 'element', 'element document')
        require(document['parked'] == [3, 4] and document['outline']['edges'][0]['kind'] == 1, 'parked and outline carried')
    bare = SimpleNamespace(ELEMENTS=module.ELEMENTS, Transform=module.Transform, preview=preview)
    with mock.patch.object(SV, 'elements_module', lambda: (bare, None)):
        document = SV.load_element('box')
        require('outline' not in document and document['parked'] == [3, 4], 'outline is optional')
    require('parked' not in SV.load_generated('easy', 1000), 'parked belongs to element stages only')
    with mock.patch.object(SV, 'elements_module', lambda: (None, 'stage_elements.py does not exist yet')):
        require(SV.element_catalog() == {'available': False, 'reason': 'stage_elements.py does not exist yet'}, 'absent module')
    out = {'stub': True}
    module, reason = SV.elements_module()
    if module is not None:
        catalog = SV.element_catalog()
        for spec in catalog['elements']:
            document = SV.load_element(spec['name'])
            require(document['lines'] and len(document['targets']) == 10, f'{spec["name"]}: preview renders')
            require(all(0 <= i < 10 for i in document['parked']), f'{spec["name"]}: parked indices')
        out['real'] = len(catalog['elements'])
    else:
        out['real'] = reason
    return out


TRANSFORMS = ({}, {'mirror': True}, {'angle': 30.0}, {'mirror': True, 'angle': 30.0}, {'angle': 90.0},
              {'scale': (1.5, 0.8)})


def outline_agreement():
    """Every stage_elements.outline edge is a line of the preview under the
    same knobs and transform, so the page's kind-change marks sit on the
    lines they describe; a quarter turn changes some kinds."""
    module, reason = SV.elements_module()
    if module is None or not hasattr(module, 'outline'):
        return f'skipped: {reason or "no outline"}'
    changed, misses = 0, []
    for name in module.ELEMENTS:
        for kwargs in TRANSFORMS:
            document = SV.load_element(name, **kwargs)
            lines = {frozenset(((x0, y0), (x1, y1))) for x0, y0, x1, y1, *_ in SV.world_lines(document, 0)}
            edges = document['outline']['edges']
            missing = sum(frozenset(tuple(p) for p in e['world']) not in lines for e in edges)
            if missing:
                misses.append(f'{name} {kwargs}: {missing} of {len(edges)} edges')
            changed += sum(e['kind'] != e['kind_local'] for e in edges)
    require(not misses, 'outline edges that are no preview line: ' + '; '.join(misses))
    require(changed, 'a quarter turn changes some edge kinds')
    return {'kind_changes': changed}


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def server():
    httpd = SV.make_server('127.0.0.1', 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'
    try:
        status, body = get(base + '/')
        require(status == 200 and b'viewer.js' in body, 'index page')
        require(get(base + '/viewer.js')[0] == 200 and get(base + '/viewer.css')[0] == 200, 'assets')
        status, body = get(base + '/api/catalog')
        catalog = json.loads(body)
        require(status == 200 and len(catalog['courses']) == len(COURSES), 'catalog')
        status, body = get(base + '/api/stage?source=generated&preset=easy-moving&seed=1001')
        require(status == 200 and json.loads(body)['schema'] == SV.SCHEMA, 'stage over the API')
        require(get(base + '/api/ls?path=../../..')[0] == 403, 'paths outside research/target-test are refused')
        require(get(base + '/api/stage?source=file&path=/etc/passwd')[0] == 403, 'absolute paths outside are refused')
        require(get(base + '/api/stage?source=nope')[0] == 400, 'bad request reported')
        require(get(base + '/nope')[0] == 404, 'unknown path')
        status, body = get(base + '/api/ls?path=native/puzzles')
        require(status == 200 and any(e['name'] == 'learn-split-v1.json' for e in json.loads(body)['entries']), 'listing')
    finally:
        httpd.shutdown()
    return True


def export():
    documents = [SV.load_generated('easy-moving', 1002), SV.load_generated('sloped', 1003)]
    text = SV.page(documents)
    require('src="viewer.js"' not in text and 'href="viewer.css"' not in text, 'assets inlined')
    require('src="http' not in text and "src='http" not in text, 'no external scripts')
    start = text.index('id="embedded">') + len('id="embedded">')
    data = json.loads(text[start:text.index('</script>', start)].replace('<\\/', '</'))
    require(data == json.loads(json.dumps(documents)), 'embedded documents round trip')
    return len(text)


class StubReach:
    """reachability.analyse's contract: every cell row 0 reached, odd
    targets unreachable; records the frames it was given."""
    def __init__(self):
        self.frames = []

    def analyse(self, geometry, frame=None):
        self.frames.append(frame)
        return {'cell': 4.0, 'origin': [-100.0, -50.0], 'reachable': [[i, 0] for i in range(5)],
                'targets': [{'index': k, 'reachable': k % 2 == 0, 'how': 'attack' if k % 2 == 0 else None}
                            for k in range(10)]}


def reach_contract(asset_root):
    stub = StubReach()
    stub_module = lambda: (stub, None)
    with mock.patch.object(SV, 'reachability_module', stub_module), mock.patch.dict(SV._cache, {}, clear=True):
        document = SV.load_generated('pieces-static', 4242)
        reach = document['reachability']
        require(reach['available'] and reach['reachable_targets'] == 5 and reach['cell'] == 4.0 and
                reach['reachable'][0] == [0, 0], f'fill in the document: {reach}')
        geometry = SS.make_stage(SimpleNamespace(course=None, params='pieces-static'), 4242, SS.PARAMS['pieces-static'])
        require(SV.reachability(geometry, compute=False) == reach and len(stub.frames) == 1, 'the fill is cached')
        other = SS.make_stage(SimpleNamespace(course=None, params='pieces-static'), 4243, SS.PARAMS['pieces-static'])
        require(SV.reachability(other, compute=False) is None, 'without compute an uncached fill is None')
        require(SV.reach_summary(None)['pending'] and SV.reach_summary(reach)['unreachable'] == [1, 3, 5, 7, 9],
                'gallery fill summary')
        if (asset_root / COURSES['fox-targets'].archive).is_file():
            SV.load_course('fox-targets', asset_root)
            require(stub.frames[-1] == V.course_frame(asset_root, 'fox-targets'), 'a course passes its blast zone')
    broken = SimpleNamespace(analyse=lambda geometry: 1 / 0)
    with mock.patch.object(SV, 'reachability_module', lambda: (broken, None)), mock.patch.dict(SV._cache, {}, clear=True):
        require(not SV.load_generated('easy', 1000)['reachability']['available'], 'a failing fill leaves the stage')
    out = {'stub': True}
    module, reason = SV.reachability_module()
    if module is None:
        out['real'] = reason
        return out
    reach = SV.reachability(SS.make_stage(SimpleNamespace(course=None, params='pieces-static'), 1000,
                                          SS.PARAMS['pieces-static']))
    require(reach['available'] and len(reach['targets']) == 10 and all(len(c) == 2 for c in reach['reachable']),
            f'real fill contract: {reach.get("reason")}')
    out['real'] = reach['reachable_targets']
    return out


def suite_gallery(folder):
    """A suite folder with a labelled stage carrying pieces and a stage
    still running: rows, never-broken targets, thumbnails, the route
    fallback and a suite export."""
    suite = folder / 'suite'
    geometry = SS.make_stage(SimpleNamespace(course=None, params='pieces-static'), 4242, SS.PARAMS['pieces-static'])
    require(geometry.pieces, 'pieces-static seed 4242 should place a piece')
    for seed in (5001, 5000):
        (suite / str(seed) / 'oracle-s1').mkdir(parents=True)
        (suite / str(seed) / 'stage.json').write_text(json.dumps(dict(geometry.to_json(), name=f'pieces-static-{seed}')))
    (suite / 'suite.json').write_text(json.dumps({'params': 'pieces-static', 'minutes': 5.0}))
    breaks = {str(i): 100 + i for i in range(10) if i not in (3, 7)}
    (suite / '5000' / 'labels.json').write_text(json.dumps({
        'seed': 5000, 'params': 'pieces-static', 'solvable': 'unknown', 'difficulty': None,
        'oracle': [{'seed': 1, 'completed': False, 'targets': 8, 'earliest_breaks': breaks}]}))
    route = {'schema': 'btt.route.v1', 'origin': 'o', 'pads': ['00']}
    for level in (2, 8):
        (suite / '5000' / 'oracle-s1' / f'frontier-{level:02d}.json').write_text(json.dumps(route))
    with mock.patch.object(SV, 'reachability_module', lambda: (None, 'stubbed')):
        data = SV.load_suite(suite)
        rows = data['rows']
        require([r['seed'] for r in rows] == [5000, 5001], 'rows by seed')
        labelled, running = rows
        require(labelled['oracle']['never_broken'] == [3, 7] and labelled['oracle']['targets'] == 8, 'never broken')
        require(labelled['pieces'] == [SV.piece_summary(p) for p in geometry.pieces] and labelled['pieces'][0]['element'],
                'pieces summarised')
        require(running['status'] == 'running' and running['oracle'] is None, 'unlabelled stage is running')
        require(len(labelled['thumb']['lines']) == sum(l[6] for l in geometry.expected_lines(0)) and
                len(labelled['thumb']['targets']) == 10, 'thumbnail')
        require(SV.best_route(suite / '5000' / 'oracle-s1').name == 'frontier-08.json', 'highest frontier stands in')
        require(SV.best_route(suite / '5001' / 'oracle-s1') is None, 'no route')
        document = SV.load_run(suite / '5000' / 'oracle-s1')
        require(document['pieces'] == json.loads(json.dumps(geometry.pieces)) and document['labels']['oracle'],
                'a suite stage carries its pieces and labels')
        require(all(len(p['bounds']) == 4 for p in document['pieces']), 'piece bounds are x0, y0, x1, y1')
        labelled['document'] = 0
        text = SV.page({'suite': data, 'documents': [document]})
        start = text.index('id="embedded">') + len('id="embedded">')
        embedded = json.loads(text[start:text.index('</script>', start)].replace('<\\/', '</'))
        require(embedded['suite']['rows'][0]['document'] == 0 and embedded['documents'][0]['name'] == document['name'],
                'suite export round trip')
    try:
        SV.load_suite(folder / 'suite' / '5001')
        raise AssertionError('a folder without stages is no suite')
    except ValueError:
        pass
    return {'rows': len(rows), 'pieces': [p['element'] for p in labelled['pieces']]}


def javascript():
    """The page's own reconstruction, run under node, against the model."""
    node = shutil.which('node')
    if node is None:
        return 'skipped: node not installed'
    geometry = V.generate(random.Random(1003), V.EASY_MOVING, name='js-check')
    document = SV.view(geometry, {'kind': 'generated'}, SV.split_label('generated', seed=1003))
    document['labels'] = {'oracle': [{'earliest_breaks': {str(i): i for i in range(10) if i != 4}}]}
    document['pieces'] = [{'element': 'alcove', 'targets': [2, 6]}]
    ticks = [0, 1, 37, document['frames'] - 1, document['frames'], 2 * document['frames'] + 11]
    script = ("const Core = require(process.argv[1]); const doc = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
              "const out = JSON.parse(process.argv[2]).map((t) => { const i = Core.frameIndex(doc, t);"
              "return [Core.worldLines(doc, i).map((l) => [l.x0, l.y0, l.x1, l.y1, l.kind, l.platform ? 1 : 0, l.enabled ? 1 : 0]),"
              "doc.targets.map((p) => Core.hurtCentre(doc, p, i)), Core.hurtRadius(doc)]; });"
              "const never = Core.neverBroken(doc); out.push([never ? [...never] : null, [...Core.pieceTargets(doc).keys()]]);"
              "process.stdout.write(JSON.stringify(out));")
    result = subprocess.run([node, '-e', script, str(HERE / 'stage_view/viewer.js'), json.dumps(ticks)],
                            input=json.dumps(document), capture_output=True, text=True, timeout=60)
    require(result.returncode == 0, f'node failed: {result.stderr[:400]}')
    *frames, (never, seated) = json.loads(result.stdout)
    require(never == [4] and sorted(seated) == [2, 6], f'JS never-broken {never} and seated {seated}')
    for tick, (lines, targets, radius) in zip(ticks, frames):
        require(radius == MATO_RADIUS, f'JS hit-area radius {radius}')
        require([tuple(l) for l in lines] == [tuple(l) for l in geometry.expected_lines(tick)], f'JS lines differ on tick {tick}')
        require([tuple(t) for t in targets] == [tuple(p[:2]) for p in geometry.target_positions(tick)],
                f'JS targets differ on tick {tick}')
    return {'ticks': ticks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--executable', type=Path, help='unused; the gate passes it to every test')
    args = parser.parse_args()
    report = {'reachability': reach_contract(args.asset_root)}
    # The fill takes about half a second a stage; the rest of the test holds
    # the drawing to the model without it.
    with mock.patch.object(SV, 'reachability_module', lambda: (None, 'stubbed in the test')):
        report.update({'generated': generated(), 'labels': labels(), 'export_bytes': export(), 'server': server(),
                       'elements': stub_elements(), 'javascript': javascript(), 'outline': outline_agreement()})
        with tempfile.TemporaryDirectory() as folder:
            report['files'] = files_and_overlays(Path(folder))
            report['suite'] = suite_gallery(Path(folder))
        report['target_hit_area'] = target_hit_area(args.asset_root)
        if (args.asset_root / COURSES['fox-targets'].archive).is_file():
            report['courses'] = courses(args.asset_root)
        else:
            report['courses'] = 'skipped: course archives missing'
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
