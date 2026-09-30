#!/usr/bin/env python3
"""Verify the retained route through a second neutral special and short JumpF399.

Core and paired movement observations cover every tick through399. Detailed
Item/joint geometry is retained only at1,85..180; no later geometry is invented.
Candidate-only comparisons cannot establish a runtime pass.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

import test_integrated_route315 as prior

previous = prior.previous

first, baseline = previous.first, previous.baseline
ROOT, SEED, HORIZON = previous.ROOT, previous.SEED, 399
cut, integer, bits, require = previous.cut, previous.integer, previous.bits, previous.require
PREVIOUS_PIN = 'ea206d38af5bf5a4be36f7e8aebda32c63789bc1296c2251833346f4cbd6f663'
GEOMETRY_TICKS = [1, *range(85, 181)]


def decoder_provenance():
    require(baseline.digest(Path(prior.__file__)) == PREVIOUS_PIN, 'sealed315 verifier changed')
    return {**prior.decoder_provenance(),
            str(Path(__file__).resolve().relative_to(ROOT)): baseline.digest(Path(__file__))}


def controller(samples):
    payload, records = previous.controller(samples)
    require(records[:32] == prior.controller(samples[:315])[1], 'sealed315 controller prefix changed')
    require(records[32:] == [(338, 0, 512, 0., 0., 0., 0., 0., 0.),
                            (339, 0, 0, 1., 0., 0., 0., 0., 0.),
                            (342, 0, 0, 0., 0., 0., 0., 0., 0.),
                            (395, 0, 0, 1., 0., 0., 0., 0., 0.),
                            (396, 0, 2048, 1., 0., 0., 0., 0., 0.),
                            (398, 0, 0, 1., 0., 0., 0., 0., 0.)], 'original route399 controller suffix changed')
    return payload, records


def reference_views(refs):
    views, causal = {}, {}
    movement = {p['tick']: p for p in refs['movement-route-01']['movement_points']}
    for name, raw in refs.items():
        ledger = first.lifetime_ledger(raw)
        causal[name] = [first.fighter_hit_evidence(raw, ledger), previous.later_hit_evidence(raw, ledger)]
        joints = {p['tick']: p for p in raw['joint_points']}
        points = [p for p in raw['geometry_points'] if p['tick'] <= HORIZON]
        require([p['tick'] for p in points] == GEOMETRY_TICKS, 'retained geometry coverage changed')
        insertions = {(integer(p['counters'], 0)+1, p['hitbox_index']): p
                      for p in raw['lifecycle_points'] if p['kind'] == 'victims_insert_1'
                      and integer(p['counters'], 0)+1 == 168}
        target_initialized, contact_initialized, rows = {}, [None]*4, []
        for point in points:
            tick = point['tick']
            identities = [first.item_identity(i) for i in point['items']]
            require(len(set(identities)) == len(identities), 'duplicate Item identity')
            targets, items = {}, {}
            for item in point['items']:
                identity = first.item_identity(item)
                if identity[0] == 209:
                    items[identity] = first.target_fields(item, target_initialized.setdefault(identity, [False]*2))
                    targets[first.stage_slots(point)[item['target_joint']]] = cut(item['item_header'], 76, 12)
                else:
                    header = item['item_header']
                    items[identity] = {'kind': identity[0], 'creation_serial': identity[1],
                                       'motion': integer(header, 36, signed=True), 'position': cut(header, 76, 12),
                                       'self_velocity': cut(header, 64, 12), 'facing': cut(header, 44), 'scale': cut(header, 56)}
            scale_y = struct.unpack('>3f', bytes.fromhex(cut(movement[tick]['fighter_ranges']['core'], 52, 12)))[1]
            hits, proof = previous.hit_fields(point, joints[tick], ledger, scale_y, contact_initialized, insertions)
            rows.append({'tick': tick, 'inventory': [list(i) for i in sorted(identities)],
                         'items': items, 'targets': targets, 'hits': hits,
                         'fighter_state': {'facing': point['fighter_facing'],
                                           'ground_air': integer(point['fighter_ground_air'], 0)},
                         'contact_qualification': proof})
        views[name] = rows
    require(all(v == views['projectile-hit-01'] for v in views.values()), 'four geometry views differ')
    require(all(v == causal['projectile-hit-01'] for v in causal.values()), 'four causal views differ')
    return views, causal


def compare_events(groups, evidence):
    expected, actual, missing = [v['event'] for v in evidence], [], []
    for tick in range(1, HORIZON+1):
        course = groups[tick-1][4] if tick <= len(groups) and len(groups[tick-1]) >= 5 else {}
        if 'fighter_collisions' not in course:
            missing.append(tick)
        for event in course.get('fighter_collisions', []):
            row = {'tick': tick, **event}
            if 'damage' in row:
                row['damage_float_bits'] = bits(row['damage'])
            for key in ('position', 'previous_position', 'hurt_coll_position', 'collision_distance'):
                if key in row:
                    row[key] = bits(row[key])
            if tick in (214, 244, 309, 315):
                keys = ('tick', 'source_motion_id', 'target_serial', 'target_slot', 'owner_player0')
            else:
                keys = expected[0]
            actual.append({key: row.get(key, '<missing>') for key in keys})
    expected.extend({'tick': tick, 'source_motion_id': 68, 'target_serial': serial,
                     'target_slot': slot, 'owner_player0': True}
                    for tick, serial, slot in ((214, 4, 203), (244, 8, 207), (309, 1, 200), (315, 7, 206)))
    diff = first.differences({'events': actual, 'unobserved_ticks': missing},
                             {'events': expected, 'unobserved_ticks': []})
    mismatch_ticks = missing[:]
    for index in range(max(len(expected), len(actual))):
        wanted = expected[index] if index < len(expected) else None
        observed = actual[index] if index < len(actual) else None
        if wanted != observed:
            mismatch_ticks.extend(row['tick'] for row in (wanted, observed) if row is not None)
    return {'reference_evidence': evidence, 'native_events': actual,
            'first_divergence': {'tick': min(mismatch_ticks), 'fields': diff} if diff else None}


def compare_movement(groups, raw):
    earlier = prior.compare_movement(groups[:315], raw)
    divergence, boundaries = earlier['first_divergence'], []
    points = raw['movement_points'][:HORIZON]
    require([p['tick'] for p in points] == list(range(1, HORIZON+1)), 'paired movement coverage changed')
    for point in points:
        tick, ranges = point['tick'], point['fighter_ranges']
        wanted = {'damage_percent': cut(ranges['damage_jumps'], 8),
                  'hitlag_frames': cut(ranges['damage_jumps'], 308), 'scale': cut(ranges['core'], 52, 12),
                  'l_cancel_timer': integer(ranges['input_timers'], 103, 1), 'anim_rate': cut(ranges['animation'], 8)}
        course = groups[tick-1][4] if tick <= len(groups) and len(groups[tick-1]) >= 5 else {}
        state = course.get('fighter_state', {})
        actual = {k: state[k] if k == 'l_cancel_timer' else bits(state[k]) for k in wanted if k in state}
        diff = first.differences(actual, wanted)
        if diff and divergence is None:
            divergence = {'tick': tick, 'fields': diff}
        if tick >= 170:
            boundaries.append({'tick': tick, **wanted})
    core = raw['movement_points'][187]['fighter_ranges']['core']
    require(integer(core, 16) == 25 and integer(core, 20) == 16 and cut(core, 132) == '40266666',
            'original188 JumpF action/animation/full jump velocity changed')
    late = {t: raw['movement_points'][t-1]['fighter_ranges']['core']
            for t in (338, 383, 395, 396, 399)}
    require([(integer(late[t], 16), integer(late[t], 20)) for t in late] ==
            [(342, 296), (341, 295), (20, 12), (24, 15), (25, 16)] and
            cut(late[399], 132) == '3fd9999a', 'original399 action/submotion/short jump velocity changed')
    require([cut(raw['movement_points'][t-1]['fighter_ranges']['damage_jumps'], 308)
             for t in range(315, 320)] ==
            ['40800000', '40400000', '40000000', '3f800000', '00000000'],
            'original315 hitlag interval/release changed')
    return {'required_ticks': HORIZON, 'checked_field_count': HORIZON*5,
            'first_divergence': divergence, 'reference_boundaries': boundaries,
            'previous315_movement_proof': earlier,
            'hitlag214_release_proof': {
                'ticks': list(range(214, 219)),
                'hitlag_bits': [cut(raw['movement_points'][t-1]['fighter_ranges']['damage_jumps'], 308)
                                for t in range(214, 219)],
                'qualification': 'All five movement fields and core animation/position/velocity/RNG compare strictly through the original214..218 hitlag interval and release.'},
            'hitlag315_release_proof': {
                'ticks': list(range(315, 320)),
                'hitlag_bits': [cut(raw['movement_points'][t-1]['fighter_ranges']['damage_jumps'], 308)
                                for t in range(315, 320)],
                'qualification': 'Strict core and movement observations cover the original315..319 hitlag interval and release.'},
            'reference_jump188': {'action': 25, 'submotion': 16, 'velocity_y': '40266666'}}


def compare_route(groups, diagnostics, samples):
    ticks = (177, 178, 185, 188, 207, 208, 238, 258, 260, 261, 267, 270, 304, 305, 338, 383, 395, 396, 399)
    expected_actions = (18, 20, 24, 25, 27, 68, 68, 42, 18, 20, 24, 25, 27, 68, 342, 341, 20, 24, 25)
    expected_submotions = (10, 12, 15, 16, 18, 71, 71, 35, 10, 12, 15, 16, 18, 71, 296, 295, 12, 15, 16)
    require([baseline.reference_core(samples[t-1])['action'] for t in ticks] == list(expected_actions),
            'retained399 transition actions changed')
    # Original Anim/Input may change motion twice within one completed tick.
    # Compare the final transition of each retained boundary, preserving any
    # earlier same-tick transition as a native diagnostic rather than inventing
    # a guest observation of it.
    changes = {r['tick']: r for r in diagnostics if 'motion_transition' in r and 'tick' in r}
    expected = {'actions': list(expected_actions), 'submotions': list(expected_submotions),
                'jump_velocity_y': '40266666', 'jump270_velocity_y': '40266666',
                'repeat238_animation': '3f800000', 'ground_special383_animation': '42380000',
                'short_jump399_velocity_y': '3fd9999a'}
    actual = {'actions': [groups[t-1][0]['motion_id'] if t <= len(groups) else '<missing>' for t in ticks],
              'submotions': [changes.get(t, {}).get('submotion', '<missing>') for t in ticks]}
    if len(groups) >= 188:
        actual['jump_velocity_y'] = bits(groups[187][0]['self_velocity'][1])
    if len(groups) >= 270:
        actual['jump270_velocity_y'] = bits(groups[269][0]['self_velocity'][1])
    if len(groups) >= 238:
        actual['repeat238_animation'] = bits(groups[237][0]['anim_frame'])
    if len(groups) >= 383:
        actual['ground_special383_animation'] = bits(groups[382][0]['anim_frame'])
    if len(groups) >= 399:
        actual['short_jump399_velocity_y'] = bits(groups[398][0]['self_velocity'][1])
    diff = first.differences(actual, expected)
    mismatches = [tick for index, tick in enumerate(ticks)
                  if actual['actions'][index] != expected['actions'][index] or
                  index >= len(actual['submotions']) or actual['submotions'][index] != expected['submotions'][index]]
    if actual.get('jump_velocity_y') != expected['jump_velocity_y']:
        mismatches.append(188)
    if actual.get('jump270_velocity_y') != expected['jump270_velocity_y']:
        mismatches.append(270)
    if actual.get('repeat238_animation') != expected['repeat238_animation']:
        mismatches.append(238)
    for key, tick in (('ground_special383_animation', 383), ('short_jump399_velocity_y', 399)):
        if actual.get(key) != expected[key]:
            mismatches.append(tick)
    return {'reference_transition_ticks': list(ticks), 'expected': expected, 'native': actual,
            'first_divergence': {'tick': min(mismatches, default=HORIZON), 'fields': diff} if diff else None}


def tag_transitions(stdout):
    """Bind original callbacks to the next completed integrated_tick line."""
    pending, transitions = [], []
    for line in stdout.splitlines():
        try:
            row = json.loads(line)
        except (ValueError, TypeError):
            continue
        if 'motion_transition' in row:
            pending.append(row)
        elif 'integrated_tick' in row:
            transitions.extend({'tick': row['integrated_tick'], **r} for r in pending)
            pending = []
    return transitions


def callback_views(refs):
    """Decode target-only snapshots at the actual damage callback entry.

    Later fighter capsules, winning-pointer registers and contact coordinates
    were not captured. The target header/capsule and count update were.
    """
    views = {}
    for name, raw in refs.items():
        slots = first.stage_slots(raw['geometry_points'][0])
        rows = []
        for index, entry in enumerate(raw['damage_points']):
            tick = integer(entry['counters'], 0)+1
            if entry['label'] != 'damage_callback_entry' or tick > HORIZON:
                continue
            after = raw['damage_points'][index+1]
            snapshot = next(p for p in raw['damage_geometry'] if p['point_index'] == index)
            item = snapshot['item']
            require(after['label'] == 'after_counter_update' and
                    integer(after['counters'], 0)+1 == tick and
                    entry['r3'].lower() == item['gobj_pointer'] and
                    entry['event_range'][1] == snapshot['event_range'][0] and
                    snapshot['event_range'][1] <= after['event_range'][0],
                    'target callback snapshot/count ordering changed')
            wanted = first.target_fields(item, [False]*2)
            require(all(wanted[f'hurt{i}.skip_update_pos'] for i in wanted['hurt_indices']),
                    'callback target hurt coordinates are not initialized')
            before_count, after_count = integer(entry['targets'], 2, 2), integer(after['targets'], 2, 2)
            require(before_count == after_count+1 and
                    before_count == integer(raw['samples'][tick-2]['gameplay']['targets'], 2, 2) and
                    after_count == integer(raw['samples'][tick-1]['gameplay']['targets'], 2, 2),
                    'target callback counts disagree with retained completed boundaries')
            rows.append({'tick': tick, 'target_slot': slots[item['target_joint']],
                         'remaining_before': before_count, 'remaining_after': after_count,
                         'item': wanted,
                         'evidence': {'entry_index': index, 'updated_index': index+1,
                                      'callback_pc': entry['pc'], 'updated_pc': after['pc'],
                                      'snapshot_event_range': snapshot['event_range']}})
        require([(r['tick'], r['item']['creation_serial'], r['target_slot']) for r in rows] ==
                [(150, 0, 199), (157, 3, 202), (168, 9, 208), (214, 4, 203),
                 (244, 8, 207), (309, 1, 200), (315, 7, 206)],
                'retained callback target identities changed')
        views[name] = rows
    projection = lambda rows: [{k: v for k, v in row.items() if k != 'evidence'} for row in rows]
    require(all(projection(rows) == projection(views['projectile-hit-01']) for rows in views.values()),
            'four retained callback views differ')
    return views


def compare_callbacks(groups, rows):
    actual, missing = [], []
    for tick in range(1, HORIZON+1):
        course = groups[tick-1][4] if tick <= len(groups) and len(groups[tick-1]) >= 5 else {}
        if 'target_damage_callbacks' not in course:
            missing.append(tick)
        for callback in course.get('target_damage_callbacks', []):
            item = callback.get('item', {})
            fields = baseline.native_item_fields(item)
            for key in ('facing', 'scale'):
                if key in item:
                    fields[key] = bits(item[key])
            actual.append({'tick': tick,
                           **{key: callback.get(key, '<missing>') for key in
                              ('target_slot', 'remaining_before', 'remaining_after')}, 'item': fields})
    divergence, checked = None, 0
    for index in range(max(len(actual), len(rows))):
        observed = actual[index] if index < len(actual) else {}
        wanted = {key: value for key, value in rows[index].items() if key != 'evidence'} if index < len(rows) else {}
        # Extra fields are diagnostic; compare every initialized retained word.
        if wanted and 'item' in observed:
            observed = {**observed, 'item': {key: observed['item'].get(key, '<missing>') for key in wanted['item']}}
        diff = first.differences(observed, wanted)
        checked += len(wanted)+len(wanted.get('item', {}))
        if diff and divergence is None:
            divergence = {'tick': min(r.get('tick', HORIZON) for r in (observed, wanted)), 'fields': diff}
    if missing and (divergence is None or missing[0] < divergence['tick']):
        divergence = {'tick': missing[0], 'fields': {'target_damage_callbacks': 'missing observation'}}
    if len(actual) > len(rows) and divergence is None:
        divergence = {'tick': actual[len(rows)]['tick'],
                      'fields': {'unexpected_callback': actual[len(rows)]}}
    retired = []
    for tick, serial, count in ((214, 4, 7), (244, 8, 6), (309, 1, 5), (315, 7, 4)):
        if len(groups) < tick or any(len(groups[t-1]) < 5 for t in (tick-1, tick)):
            continue
        before = {(i['kind'], i['creation_serial']) for i in groups[tick-2][4].get('items', [])}
        after = {(i['kind'], i['creation_serial']) for i in groups[tick-1][4].get('items', [])}
        removed = sorted(before-after)
        diff = first.differences({'removed': [list(i) for i in removed], 'added': [list(i) for i in sorted(after-before)],
                                  'target_counts': [sum(k == 209 for k, _ in before), sum(k == 209 for k, _ in after)]},
                                 {'removed': [[209, serial]], 'added': [], 'target_counts': [count, count-1]})
        if diff and divergence is None:
            divergence = {'tick': tick, 'fields': diff}
        retired.append({'tick': tick, 'removed': [list(i) for i in removed], 'remaining_native_inventory': [list(i) for i in sorted(after)],
                        'qualification': 'Native inventory invariant linked to the direct target callback identity/count; no retained full later inventory snapshot.'})
    return {'reference_callback_evidence': rows, 'native_callback_projection': actual,
            'checked_field_count': checked, 'later_retirements': retired, 'first_divergence': divergence,
            'qualification': 'Direct retained target-only callback headers/hurt coordinates and count updates; no later fighter capsule, winning hit, damage float, pending word or contact geometry oracle.'}


def reject_route(command, paths, payloads, asset_root, samples, directory):
    prefix = directory/'controller315.btt'
    prefix.write_bytes(prior.controller(samples[:315])[0])
    old = command[:]
    old[2:5] = ['315', '--integrated-route315-probe', f'--controller-timeline={prefix}']
    rejections = prior.reject_route(old, paths, payloads, asset_root, samples, directory)
    beyond = command[:]
    beyond[2] = '400'
    result = subprocess.run(beyond, capture_output=True, text=True, timeout=60)
    rejections['route399_horizon400'] = {'exit_code': result.returncode, 'diagnostic': result.stderr.strip(),
                                        'rejected': result.returncode == 2 and
                                        'route399 probe supports at most 399 completed ticks' in result.stderr}
    character = first.Archive((asset_root/'PlPc.dat').read_bytes())
    table = character.pointer(character.public('ftDataPichu')+12)
    row = character.read(table+295*24, '6I')
    require(row == (8448, 310368, 8126, 14000, 23, 0), 'original ground SpecialN295 row changed')
    aj = (asset_root/'PlPcAJ.dat').read_bytes()
    animation = first.Archive(aj[row[1]:row[1]+row[2]])
    tree = animation.public(character.string(row[0]))
    require(animation.read(tree+8, 'f')[0] == 58. and
            character.read(14016, 'I')[0] == 0x08000012,
            'original ground SpecialN295 duration/async command changed')
    pc = payloads[0].index(b'BTTPCD1\0')+116
    maj = payloads[0].index(b'BTTMAJ1\0')+12
    for label, offset, replacement, diagnostic in (
        ('ground_SpecialN295_duration', maj+row[1]+32+tree+8, struct.pack('>f', 59.),
         'Pichu Fall animation duration changed'),
        ('ground_SpecialN295_async_command', pc+14016, struct.pack('>I', 0x08000013),
         'unsupported ground SpecialN command package'),
    ):
        damaged = bytearray(payloads[0])
        require(0 <= offset <= len(damaged)-len(replacement), 'ground SpecialN corruption outside package')
        damaged[offset:offset+len(replacement)] = replacement
        paths[0].write_bytes(damaged)
        try:
            child = subprocess.run(command, capture_output=True, text=True, timeout=60)
            rejections[label] = {'exit_code': child.returncode, 'diagnostic': child.stderr.strip(),
                                 'rejected': child.returncode == 2 and diagnostic in child.stderr}
        finally:
            paths[0].write_bytes(payloads[0])
    require(character.read(38364+16, 'I')[0] == 38332 and
            character.read(38336, 'I')[0] == 8 and
            character.read(118992, 'B')[0] != 0,
            'original linked Air projectile model/stream changed')
    for label, offset, replacement in (
        ('linked_Air_model_bone_count', pc+38336, struct.pack('>I', 9)),
        ('linked_Air_bone4_rotation_stream', pc+118992, b'\0'),
    ):
        damaged = bytearray(payloads[0])
        require(0 <= offset <= len(damaged)-len(replacement), 'linked Air corruption outside package')
        damaged[offset:offset+len(replacement)] = replacement
        paths[0].write_bytes(damaged)
        try:
            child = subprocess.run(command, capture_output=True, text=True, timeout=60)
            rejections[label] = {'exit_code': child.returncode, 'diagnostic': child.stderr.strip(),
                                 'rejected': child.returncode == 2 and
                                 'unsupported linked projectile descriptor/script extent' in child.stderr}
        finally:
            paths[0].write_bytes(payloads[0])
    return rejections


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-route399/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--candidate', type=Path, help='Diagnose WIP stdout; this cannot establish a runtime pass')
    parser.add_argument('--stderr', type=Path)
    parser.add_argument('--stdout', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    require(not args.report.exists(), 'refusing to overwrite399 report')
    require(not args.stdout or not args.stdout.exists(), 'refusing to overwrite399 stdout')
    decoder = decoder_provenance()
    refs, manifest, _, projectile = baseline.references()
    samples = refs['projectile-hit-01']['samples'][:HORIZON]
    require(all(r['samples'][:HORIZON] == samples for r in refs.values()), 'four strict399 prefixes differ')
    timeline, records = controller(samples)
    views, causal = reference_views(refs)
    callbacks = callback_views(refs)
    flag_proof, selection_proof = first.verify_binary(), previous.selection_binary_proof()
    assets, packages, provenance, rejections = {}, {}, None, {}
    if args.candidate:
        stdout = args.candidate.read_text()
        stderr, exit_code = args.stderr.read_text() if args.stderr else '', None
    else:
        if not args.asset_root:
            parser.error('--asset-root is required for runtime verification')
        provenance = baseline.source_provenance(args.executable.resolve())
        provenance['verifier_sha256'] = baseline.digest(Path(__file__))
        with tempfile.TemporaryDirectory(prefix='btt-route399-') as directory:
            directory = Path(directory)
            paths = [directory/name for name in ('startup.btt', 'status.btt', 'effect.btt')]
            payloads = (first.convert_wait(args.asset_root)[0], first.convert_status(args.asset_root)[0],
                        first.convert_effect(args.asset_root, target=True)[0])
            for path, payload in zip(paths, payloads):
                path.write_bytes(payload)
                packages[path.name] = hashlib.sha256(payload).hexdigest()
            pad = directory/'controller.btt'
            pad.write_bytes(timeline)
            command = [str(args.executable.resolve()), str(paths[0]), str(HORIZON), '--integrated-route399-probe',
                       f'--controller-timeline={pad}', f'--status-package={paths[1]}',
                       f'--effect-package={paths[2]}', f'--seed={SEED}']
            try:
                child = subprocess.run(command, capture_output=True, text=True, timeout=60)
                stdout, stderr, exit_code = child.stdout, child.stderr, child.returncode
            except subprocess.TimeoutExpired as error:
                decode = lambda value: value.decode(errors='replace') if isinstance(value, bytes) else value or ''
                stdout, stderr, exit_code = decode(error.stdout), decode(error.stderr)+'\nruntime timeout after60 seconds', None
            if exit_code == 0 and not stderr:
                rejections = reject_route(command, paths, payloads, args.asset_root, samples, directory)
        assets = {name: baseline.digest(args.asset_root/name) for name in
                  ('GrTPc.dat', 'ItCo.usd', 'TyDatai.usd', 'PdPm.dat', 'PlCo.dat', 'PlPc.dat',
                   'PlPcNr.dat', 'PlPcAJ.dat', 'IfAll.usd', 'EfCoData.dat', 'EfPkData.dat')}
    if args.stdout:
        args.stdout.parent.mkdir(parents=True, exist_ok=True)
        args.stdout.write_text(stdout)
    startup, groups, diagnostics, errors = baseline.parse_stdout(stdout)
    core = {n: baseline.compare_core(groups, r['samples'], HORIZON) for n, r in refs.items()}
    geometry = {n: first.compare_geometry(groups, rows) for n, rows in views.items()}
    events = {n: compare_events(groups, evidence) for n, evidence in causal.items()}
    callback_comparisons = {n: compare_callbacks(groups, rows) for n, rows in callbacks.items()}
    movement = {n: compare_movement(groups, refs[n]) for n in ('movement-route-01', 'movement-route-02')}
    earlier = {n: baseline.compare_interaction(groups[:150], refs[n], projectile)
               for n in ('projectile-hit-01', 'projectile-hit-02')}
    earlier_hitlag = {n: first.compare_hitlag(groups[:160], refs[n]) for n in ('movement-route-01', 'movement-route-02')}
    transitions = tag_transitions(stdout)
    route = compare_route(groups, transitions, samples)
    stage = next((r['stage_internal'] for r in startup if 'integrated_course_ready' in r), None)
    stage_diff = first.differences({'stage': stage}, {'stage': int(samples[0]['gameplay']['stage'], 16)})
    comparisons = [*core.values(), *geometry.values(), *events.values(), *callback_comparisons.values(), *movement.values(),
                   *earlier.values(), *earlier_hitlag.values(), route]
    divergences = [r['first_divergence'] for r in comparisons if r['first_divergence'] is not None]
    matched = len(groups) == HORIZON and not errors and not divergences and not stage_diff
    passed = (matched and exit_code == 0 and not stderr and provenance is not None and
              not provenance['stale_sources'] and provenance['link_exit_code'] == 0 and
              len(rejections) == 34 and all(r['rejected'] for r in rejections.values()))
    report = {
        'schema': 'native-route399-validation-v1', 'checkpoint': 'original retained route through second neutral special and short JumpF399',
        'passed': passed, 'status': 'passed' if passed else 'diagnostic_complete' if args.candidate and matched else 'incomplete_or_diverged',
        'required_ticks': HORIZON, 'calibrated_initial_seed': SEED,
        'reference_first_projectile_target_tick': 150, 'reference_fighter_target_ticks': [157, 168, 214, 244, 309, 315],
        'controller_records': records, 'controller_sha256': hashlib.sha256(timeline).hexdigest(),
        'runtime': {'executable': str(args.executable) if not args.candidate else None,
                    'candidate': str(args.candidate) if args.candidate else None, 'exit_code': exit_code,
                    'stderr': stderr, 'stdout_sha256': hashlib.sha256(stdout.encode()).hexdigest(),
                    'completed_tick_groups': sum(len(g) == len(baseline.GROUP_KEYS) for g in groups),
                    'available_tick_states': len(groups), 'parse_errors': errors},
        'first_divergence': min(divergences, key=lambda r: r['tick']) if divergences else None,
        'reference_comparisons': core, 'geometry_comparisons': geometry,
        'fighter_collision_comparisons': events, 'movement_comparisons': movement,
        'target_callback_comparisons': callback_comparisons,
        'first_target_regressions': earlier, 'first_hitlag_regressions': earlier_hitlag,
        'route_transition_comparison': route, 'stage_comparison': stage_diff,
        'references': manifest, 'build': provenance, 'assets': assets, 'packages': packages,
        'decoder_sha256': decoder, 'primary_flag_original_dol_proof': flag_proof,
        'decoder_evidence': {'original_dol_sha1': selection_proof['original_dol_sha1'],
                             'selected_capsule_original_dol_proof': selection_proof},
        'semantic_source_sha256': {name: baseline.digest(ROOT/name) for name in
                                  ('src/melee/ft/ftaction.c', 'src/melee/ft/ftcoll.c', 'src/melee/ft/ftcommon.c',
                                   'src/melee/ft/ftanim.c', 'src/melee/ft/fighter.c',
                                   'src/melee/ft/kinds/ftCommon/ftCo_Jump.c', 'src/melee/ft/kinds/ftCommon/ftCo_KneeBend.c',
                                   'src/melee/ft/kinds/ftCommon/ftCo_AttackAir.c',
                                   'src/melee/ft/kinds/ftPikachu/ftpikachuspecialn.c',
                                   'src/melee/ft/kinds/ftPikachu/forward.h',
                                   'src/melee/ft/forward.h',
                                   'src/melee/it/kinds/itpikachutjoltair.c',
                                   'src/melee/it/kinds/itpikachutjoltground.c',
                                   'src/melee/ft/kinds/ftCommon/ftCo_LandingAir.c',
                                   'src/melee/it/itcoll.c', 'src/melee/it/item.c', 'src/melee/it/kinds/itmato.c',
                                   'src/melee/gr/ground.c', 'src/melee/lb/lbcollision.c',
                                   'src/melee/ef/efsync.c', 'src/melee/ef/efasync.c', 'src/melee/ef/eflib.c',
                                   'src/sysdolphin/baselib/particle.c')},
        'source_contracts': {
            'damage_append': 'Selected157 hit0 and168 hit1 are source/DOL-linked to native F9AC from pre-grouped-insertion geometry; no direct guest F9AC selected-pointer snapshot.',
            'jump188_schedule': 'Original Fighter procAnim priority1 precedes procInput priority3. KneeBend Anim selects JumpF/sets full jump using187 held Y/left;188 release is conditioned afterward. First Jump Phys skips gravity via original jump.x4.',
            'jump188': {'motion': 25, 'submotion': 16, 'full_velocity_y_bits': '40266666',
                        'original_functions': ['ftCo_Jump_Enter', 'ftCo_800CB110', 'ftCo_Jump_Phys']},
            'later_attacks': {'motion': 68, 'submotion': 71, 'entry_ticks': [208, 238, 305],
                             'qualified_callbacks': [[214, 4, 203], [244, 8, 207], [309, 1, 200], [315, 7, 206]],
                             'callback': 'Original it_802D85F4 invokes Ground_801C4338 then returns true; processCallback requests destruction after this returns. Read-only target snapshots are copied before the original delegate, counts after it; no later selected fighter capsule/contact snapshot exists.'},
            'jump270_schedule': 'Original procAnim priority1 selects JumpF and full hop using269 held Y/right before procInput conditions270 Y release. Captured270 vertical velocity is40266666. No input/state/velocity override is introduced.',
            'UpAir_interrupt': {'original_function': 'ftAction_80071950', 'dispatch_index': 13,
                                'opcode': 23, 'raw_offset': 18864, 'command_bits': '5c000000',
                                'behavior': 'Original body sets allow_interrupt true and advances NEXT_CMD. The reached route315 primary UpAir68/anim71 command with zero payload is bound; reserved nonzero payload rejects before the original body.'},
            'second_neutral_special': {
                'air_entry': [338, 342, 296], 'ground_transition': [383, 341, 295],
                'ground_frame_bits': '42380000',
                'behavior': 'Original ftPk_SpecialAirN_Coll converts ground state, clears self_vel.y and changes motion at the existing animation frame. The original collision flags include UpdateCmd, selecting ftAction_8007349C in Fighter_ChangeMotionState; frame46 and strict shared RNG are retained. Later projectile inventories/contacts have no guest snapshots.'},
            'short_jump399': {
                'motion': 25, 'submotion': 16, 'velocity_y_bits': '3fd9999a',
                'behavior': 'Y releases at398 while KneeBend remains active. Original IASA marks short hop; procAnim399 uses the prior conditioned input and original Jump entry/physics. No state or velocity injection.'},
            'observer_generations': 'Route399 appends immutable live Item pointer/creation-serial generations within the existing16-entry cap. Live storage resolves first; retired addresses prefer the latest observed generation. Rebinding an address still held by an active primary capsule rejects. Old modes retain reuse rejection and forward lookup. Later identity attribution is a native diagnostic without a guest lifetime/inventory oracle.',
            'linked_Air_projectile': {
                'kind': 92, 'article_offset': 38364, 'model_offset': 38332,
                'model_joint_count': 8, 'script_offset': 15364, 'script_extent': 52,
                'behavior': 'Original ground-jolt terrain collision enters state1 and it_802B4224 creates the linked kind+1 Air projectile. Real joint/animation and hitbox scripts feed original callbacks; shared RNG/core/movement/counts remain strict. All later Air capsule diagnostics expose index/state only, avoiding position/contact payload before initialization. Generic initialized headers and generation identities are native diagnostics with no later guest inventory/capsule oracle.'},
            'normal_impact_rng': 'The reached Normal impact retains original model9/10 joint channel40, real particle descriptor/scripts, generator emission/lifetime and shared RNG computations. Original synchronous/async animation queue processing can emit at creation before the later particle scheduler; no215-only start is assumed. Drawing/material/shape output is excluded.',
        },
        'corruption_rejections': rejections,
        'transitions': transitions,
        'boundary_states': {str(t): groups[t-1][0] for t in (150, 157, 168, 170, 171, 177, 178, 180, 188, 207, 208, 214, 215, 216, 217, 218, 237, 238, 243, 244, 258, 260, 261, 267, 269, 270, 304, 305, 309, 313, 314, 315, 316, 317, 318, 319, 337, 338, 339, 355, 382, 383, 384, 394, 395, 396, 397, 398, 399) if t <= len(groups)},
        'last_available_state': groups[-1][0] if groups else None,
        'command': f'{args.executable} STARTUP 399 --integrated-route399-probe --controller-timeline=CONTROLLER --status-package=STATUS --effect-package=EFFECT --seed={SEED}',
        'limits': [
            'All four core references compare every tick1..399 with float bits, input80, counters0/8, live target counts, timing and shared RNG; display counter4 is excluded.',
            'Detailed generic geometry is retained at97 boundaries1,85..180 only. Full Item inventory, fighter capsule and joint geometry181..399 is unobserved; target-only callback snapshots provide separate initialized header/hurt comparisons.',
            'Both paired movement refs compare all399 damage, hitlag, scale, animation rate and L-cancel timer values. Original earlier hitlag/landing,214..218 release and606 first-projectile fields per paired reference remain strict.',
            'Active initialized capsule flags/scalars/vectors/contacts and all24 victim slots use the sealed171 decoder/source contract. Inactive/padding and NULL timer words remain uninitialized.',
            'Repeated238 UpAir resets animation27 to1 with action68/submotion71 unchanged. Landing258, Turn260, Dash261, Knee267, full JumpF270, JumpAerialF304 and UpAir305 compare their retained boundaries. Motion diagnostics preserve any internal same-tick transition without inventing a guest observation of it.',
            'Air neutral-special338, grounded neutral-special383 at unchanged frame46, Dash395, Knee396 and short JumpF399 compare retained action/submotion and initialized state. Later projectile inventory/contact geometry is unobserved.',
            'Route399 observer generations permit the second live projectile to reuse freed Item storage. Original allocation, destruction, callbacks, gameplay and RNG remain unchanged; retired latest-generation attribution after180 is native diagnostic only.',
            'All seven direct target callbacks through399 compare initialized target headers/hurt coordinates and count changes, ending three targets through399. Later selected hit indices, damage/pending/contact float words and full victim inventories are not guest-observed; no contact qualification is invented.',
            'Original Normal emission/lifetime RNG effects are qualified through399 by strict shared seeds and gameplay state, with no particle display, position or inventory oracle claim.',
            'All prior29 corruption cases preserve315 and earlier modes/timelines/caps. The new400 limit, newly reached ground SpecialN295 duration/async command and linked Air model/rotation-stream mutations are mandatory, totaling34 rejections.',
            'Cold replay/search qualifications retain their separate140/150 bounds. No whole-course, alternate-route, general-item, CPU, rumble, pause, audio/display fidelity or engine-only performance claim.'],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status': report['status'], 'completed_ticks': report['runtime']['completed_tick_groups'],
                      'first_divergence': report['first_divergence'], 'exit_code': exit_code,
                      'passed': passed, 'report': str(args.report)}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
