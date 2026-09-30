#!/usr/bin/env python3
"""Verify the retained full course through aerial Thunder and completion447.

Core has446 regular rows plus a captured terminal row. Movement ends at446;
detailed generic Item/joint geometry ends at180. Candidate comparisons cannot
establish a runtime pass or invent later contact observations.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

import test_integrated_route399 as prior

previous = prior.previous

first, baseline = previous.first, previous.baseline
ROOT, SEED, HORIZON = previous.ROOT, previous.SEED, 447
MOVEMENT_HORIZON, GUARD_COUNT = 446, 41
cut, integer, bits, require = previous.cut, previous.integer, previous.bits, previous.require
PREVIOUS_PIN = '471c78435ce4fcd1eb193b399bb48eccbd02875e34fe76f6416d126dff9570c6'
GEOMETRY_TICKS = [1, *range(85, 181)]


def decoder_provenance():
    require(baseline.digest(Path(prior.__file__)) == PREVIOUS_PIN, 'sealed399 verifier changed')
    return {**prior.decoder_provenance(),
            str(Path(__file__).resolve().relative_to(ROOT)): baseline.digest(Path(__file__))}


def retained_samples(raw):
    """Unwrap the captured scene-terminal row; never fabricate a447 sample."""
    rows, terminals = raw['samples'], raw['terminal_samples']
    require(len(rows) == 446 and [r['scene_after'] for r in rows] == list(range(1, 447)),
            'regular full-course sample coverage changed')
    require(len(terminals) == 1 and terminals[0]['tick'] == 447 and
            terminals[0]['row']['scene_after'] == 447, 'terminal447 wrapper changed')
    row = terminals[0]['row']
    require(row['finish'] == '000001bf000001be000001bf' and row['rng'] == '4dfdf8d8',
            'retained terminal447 counters/RNG changed')
    core = baseline.reference_core(row)
    require({k: core[k] for k in ('action', 'animation', 'rng', 'hud', 'phase', 'outcome',
                                'match_frames', 'timer_seconds', 'timer_subframes', 'counters0_8', 'targets')} ==
            {'action': 364, 'animation': '41000000', 'rng': 0x4dfdf8d8, 'hud': False,
             'phase': 1, 'outcome': 6, 'match_frames': 322, 'timer_seconds': 5,
             'timer_subframes': 22, 'counters0_8': [447, 447], 'targets': [10, 0]},
            'retained completion447 state changed')
    before = baseline.reference_core(rows[-1])
    require(all(core[k] == before[k] for k in core if k not in ('hud', 'phase', 'outcome', 'counters0_8')),
            'terminal447 unexpectedly advances gameplay state')
    return [*rows, row]


def controller(samples):
    payload, records = previous.controller(samples)
    require(records[:38] == prior.controller(samples[:399])[1], 'sealed399 controller prefix changed')
    require(records[38:] == [(411, 0, 512, 0., -1., 0., 0., 0., 0.),
                            (412, 0, 0, 0., 0., 0., 0., 0., 0.)],
            'original full-course controller suffix changed')
    require(len(records) == 40, 'full-course controller record count changed')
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
    # Successful157/168 contact proofs and later UpAir source identities retain
    # their sealed399 scope. Thunder has no captured winning capsule/contact.
    result = prior.compare_events(groups[:399], evidence)
    result['later_native_diagnostics'] = [
        {'tick': tick, **event}
        for tick in range(400, min(HORIZON, len(groups))+1)
        if len(groups[tick-1]) >= 5
        for event in groups[tick-1][4].get('fighter_collisions', [])]
    result['later_qualification'] = 'Later primary/item collision payloads are native diagnostics; only direct target callbacks and completed core/count boundaries have retained later observations.'
    return result

def compare_movement(groups, raw):
    earlier = prior.compare_movement(groups[:399], raw)
    divergence, boundaries = earlier['first_divergence'], []
    points = raw['movement_points'][:MOVEMENT_HORIZON]
    require([p['tick'] for p in points] == list(range(1, MOVEMENT_HORIZON+1)), 'paired movement coverage changed')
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
    require([(integer(raw['movement_points'][t-1]['fighter_ranges']['core'], 16),
              integer(raw['movement_points'][t-1]['fighter_ranges']['core'], 20))
             for t in (411, 428)] == [(363, 316), (364, 317)],
            'original aerial Thunder action/submotion changed')
    return {'required_ticks': MOVEMENT_HORIZON, 'checked_field_count': MOVEMENT_HORIZON*5,
            'first_divergence': divergence, 'reference_boundaries': boundaries,
            'previous399_movement_proof': earlier,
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
    earlier = prior.compare_route(groups[:399], diagnostics, samples)
    changes = {r['tick']: r for r in diagnostics if 'motion_transition' in r and 'tick' in r}
    ticks = (411, 428)
    expected = {'actions': [363, 364], 'submotions': [316, 317]}
    require([baseline.reference_core(samples[t-1])['action'] for t in ticks] == expected['actions'],
            'retained aerial Thunder actions changed')
    actual = {'actions': [groups[t-1][0]['motion_id'] if t <= len(groups) else '<missing>' for t in ticks],
              'submotions': [changes.get(t, {}).get('submotion', '<missing>') for t in ticks]}
    diff = first.differences(actual, expected)
    mismatches = [t for i, t in enumerate(ticks) if actual['actions'][i] != expected['actions'][i] or
                  actual['submotions'][i] != expected['submotions'][i]]
    divergence = earlier['first_divergence']
    if diff and (divergence is None or min(mismatches) < divergence['tick']):
        divergence = {'tick': min(mismatches), 'fields': diff}
    return {'previous399_route_proof': earlier, 'reference_transition_ticks': list(ticks),
            'expected': expected, 'native': actual, 'first_divergence': divergence}


def compare_terminal(groups, samples):
    wanted = baseline.reference_core(samples[-1])
    actual = baseline.native_core(groups[446]) if len(groups) >= 447 else {}
    diff = first.differences(actual, wanted)
    return {'tick': 447, 'reference': wanted, 'native': actual,
            'retained_finish_counters': [447, 446, 447],
            'first_divergence': {'tick': 447, 'fields': diff} if diff else None,
            'qualification': 'The retained terminal wrapper row is compared directly. Display counter4 and a nonexistent terminal movement range are excluded; gameplay/animation/RNG remain the captured446 values.'}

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
                 (244, 8, 207), (309, 1, 200), (315, 7, 206),
                 (425, 2, 201), (432, 5, 204), (446, 6, 205)],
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
    for tick, serial, count in ((214, 4, 7), (244, 8, 6), (309, 1, 5), (315, 7, 4),
                                (425, 2, 3), (432, 5, 2), (446, 6, 1)):
        if len(groups) < tick or any(len(groups[t-1]) < 5 for t in (tick-1, tick)):
            continue
        before = {(i['kind'], i['creation_serial']) for i in groups[tick-2][4].get('items', [])}
        after = {(i['kind'], i['creation_serial']) for i in groups[tick-1][4].get('items', [])}
        if tick > 399:
            # Later supported projectiles may spawn/retire in the same tick.
            # Only the target subset has a direct retained callback identity.
            before = {i for i in before if i[0] == 209}
            after = {i for i in after if i[0] == 209}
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
    prefix = directory/'controller399.btt'
    prefix.write_bytes(prior.controller(samples[:399])[0])
    old = command[:]
    old[2:5] = ['399', '--integrated-route399-probe', f'--controller-timeline={prefix}']
    rejections = prior.reject_route(old, paths, payloads, asset_root, samples, directory)
    beyond = command[:]
    beyond[2] = '448'
    result = subprocess.run(beyond, capture_output=True, text=True, timeout=60)
    rejections['route447_horizon448'] = {'exit_code': result.returncode, 'diagnostic': result.stderr.strip(),
                                        'rejected': result.returncode == 2 and
                                        'route447 probe supports at most 447 completed ticks' in result.stderr}
    character = first.Archive((asset_root/'PlPc.dat').read_bytes())
    table = character.pointer(character.public('ftDataPichu')+12)
    row = character.read(table+316*24, '6I')
    require(row[1:3] == (403328, 4791) and
            character.read(14960, '2I') == (0x1c000000, 14664),
            'original aerial Thunder Start316 animation/Goto changed')
    aj = (asset_root/'PlPcAJ.dat').read_bytes()
    animation = first.Archive(aj[row[1]:row[1]+row[2]])
    tree = animation.public(character.string(row[0]))
    require(tree == 4164 and animation.read(tree+8, 'f')[0] == 18.,
            'original aerial Thunder Start316 duration changed')
    pc = payloads[0].index(b'BTTPCD1\0')+116
    maj = payloads[0].index(b'BTTMAJ1\0')+12
    for label, offset, replacement, diagnostic in (
        ('aerial_Thunder_Start316_duration', maj+row[1]+32+tree+8, struct.pack('>f', 19.),
         'Pichu Fall animation duration changed'),
        ('aerial_Thunder_Start316_Goto', pc+14964, struct.pack('>I', 14668),
         'unsupported aerial Thunder script jump package'),
    ):
        damaged = bytearray(payloads[0])
        require(0 <= offset <= len(damaged)-len(replacement), 'Thunder Start corruption outside package')
        damaged[offset:offset+len(replacement)] = replacement
        paths[0].write_bytes(damaged)
        try:
            child = subprocess.run(command, capture_output=True, text=True, timeout=60)
            rejections[label] = {'exit_code': child.returncode, 'diagnostic': child.stderr.strip(),
                                 'rejected': child.returncode == 2 and diagnostic in child.stderr}
        finally:
            paths[0].write_bytes(payloads[0])
    thunder_hit = character.read(15560, 'I')[0]
    require(character.read(38236+16, 'I')[0] == 38204 and
            character.read(38208, 'I')[0] == 0 and
            thunder_hit >> 26 == 11 and (thunder_hit >> 13) & 127 == 0,
            'original Thunder model/hitbox root changed')
    for label, offset, replacement in (
        ('Thunder_model_bone_count', pc+38208, struct.pack('>I', 1)),
        ('Thunder_hitbox_bone', pc+15560, struct.pack('>I', thunder_hit | (1 << 13))),
    ):
        damaged = bytearray(payloads[0])
        require(0 <= offset <= len(damaged)-len(replacement), 'Thunder Article corruption outside package')
        damaged[offset:offset+len(replacement)] = replacement
        paths[0].write_bytes(damaged)
        try:
            child = subprocess.run(command, capture_output=True, text=True, timeout=60)
            rejections[label] = {'exit_code': child.returncode, 'diagnostic': child.stderr.strip(),
                                 'rejected': child.returncode == 2 and
                                 'unsupported Thunder descriptor/script extent' in child.stderr}
        finally:
            paths[0].write_bytes(payloads[0])
    effect = first.Archive((asset_root/'EfCoData.dat').read_bytes())
    require(payloads[2][:8] == b'BTTFX01\0' and
            1024+effect.read(1036+4*588, 'I')[0] == 72216 and
            1024+effect.read(1036+4*589, 'I')[0] == 72296 and
            effect.read(72218, 'H')[0] == 11 and effect.read(72356, 'B')[0] != 0,
            'original Thunder cloud descriptor/inline script changed')
    for label, offset, replacement, diagnostic in (
        ('Thunder_cloud588_texture_group', 12+72218, b'\xff\xff',
         'unsupported Thunder cloud particle descriptor header'),
        ('Thunder_cloud589_inline_script', 12+72356, b'\0',
         'unsupported Thunder cloud particle script extent'),
    ):
        damaged = bytearray(payloads[2])
        require(0 <= offset <= len(damaged)-len(replacement), 'Thunder cloud corruption outside package')
        damaged[offset:offset+len(replacement)] = replacement
        paths[2].write_bytes(damaged)
        try:
            child = subprocess.run(command, capture_output=True, text=True, timeout=60)
            rejections[label] = {'exit_code': child.returncode, 'diagnostic': child.stderr.strip(),
                                 'rejected': child.returncode == 2 and diagnostic in child.stderr}
        finally:
            paths[2].write_bytes(payloads[2])
    return rejections

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-route447/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--candidate', type=Path, help='Diagnose WIP stdout; this cannot establish a runtime pass')
    parser.add_argument('--stderr', type=Path)
    parser.add_argument('--stdout', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    require(not args.report.exists(), 'refusing to overwrite447 report')
    require(not args.stdout or not args.stdout.exists(), 'refusing to overwrite447 stdout')
    decoder = decoder_provenance()
    refs, manifest, _, projectile = baseline.references()
    full_samples = {n: retained_samples(raw) for n, raw in refs.items()}
    samples = full_samples['projectile-hit-01']
    require(all(rows == samples for rows in full_samples.values()), 'four full-course rows differ')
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
        with tempfile.TemporaryDirectory(prefix='btt-route447-') as directory:
            directory = Path(directory)
            paths = [directory/name for name in ('startup.btt', 'status.btt', 'effect.btt')]
            payloads = (first.convert_wait(args.asset_root)[0], first.convert_status(args.asset_root)[0],
                        first.convert_effect(args.asset_root, target=True)[0])
            for path, payload in zip(paths, payloads):
                path.write_bytes(payload)
                packages[path.name] = hashlib.sha256(payload).hexdigest()
            pad = directory/'controller.btt'
            pad.write_bytes(timeline)
            command = [str(args.executable.resolve()), str(paths[0]), str(HORIZON), '--integrated-route447-probe',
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
    core = {n: baseline.compare_core(groups, full_samples[n], HORIZON) for n, r in refs.items()}
    geometry = {n: first.compare_geometry(groups, rows) for n, rows in views.items()}
    events = {n: compare_events(groups, evidence) for n, evidence in causal.items()}
    callback_comparisons = {n: compare_callbacks(groups, rows) for n, rows in callbacks.items()}
    movement = {n: compare_movement(groups, refs[n]) for n in ('movement-route-01', 'movement-route-02')}
    earlier = {n: baseline.compare_interaction(groups[:150], refs[n], projectile)
               for n in ('projectile-hit-01', 'projectile-hit-02')}
    earlier_hitlag = {n: first.compare_hitlag(groups[:160], refs[n]) for n in ('movement-route-01', 'movement-route-02')}
    transitions = tag_transitions(stdout)
    route = compare_route(groups, transitions, samples)
    terminal = compare_terminal(groups, samples)
    stage = next((r['stage_internal'] for r in startup if 'integrated_course_ready' in r), None)
    stage_diff = first.differences({'stage': stage}, {'stage': int(samples[0]['gameplay']['stage'], 16)})
    comparisons = [*core.values(), *geometry.values(), *events.values(), *callback_comparisons.values(), *movement.values(),
                   *earlier.values(), *earlier_hitlag.values(), route, terminal]
    divergences = [r['first_divergence'] for r in comparisons if r['first_divergence'] is not None]
    matched = len(groups) == HORIZON and not errors and not divergences and not stage_diff
    passed = (matched and exit_code == 0 and not stderr and provenance is not None and
              not provenance['stale_sources'] and provenance['link_exit_code'] == 0 and
              len(rejections) == GUARD_COUNT and all(r['rejected'] for r in rejections.values()))
    report = {
        'schema': 'native-route447-validation-v1', 'checkpoint': 'original retained full course through aerial Thunder and completion447',
        'passed': passed, 'status': 'passed' if passed else 'diagnostic_complete' if args.candidate and matched else 'incomplete_or_diverged',
        'required_ticks': HORIZON, 'calibrated_initial_seed': SEED,
        'reference_first_projectile_target_tick': 150, 'reference_fighter_target_ticks': [157, 168, 214, 244, 309, 315],
        'reference_target_callback_ticks': [150, 157, 168, 214, 244, 309, 315, 425, 432, 446],
        'terminal_comparison': terminal,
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
                                   'src/melee/ft/kinds/ftPikachu/ftpikachuspeciallw.c',
                                   'src/melee/it/kinds/itpikachuthunder.c',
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
            'terminal447': 'Append exactly terminal_samples[0][row] to the446 regular samples. Original scene completion changes phase/outcome/HUD at447 with fighter gameplay state, frame8, RNG4dfdf8d8 and timer322 unchanged from446. No terminal movement snapshot exists.',
            'aerial_Thunder': {'start': [411, 363, 316], 'loop0': [428, 364, 317],
                'start_duration': 18, 'start_Goto_offset': 14960, 'start_Goto_target': 14664,
                'qualification': 'Original aerial down-special action/submotion naming is source-backed. Target-only callbacks425/432/446 provide identity/header/hurt/count observations; later source capsule, selected hit, projectile contact and inventory have no captured oracle.'},
            'later_item_contacts': 'Original supported linkedAir92 reaches the native Item-item F9AC path at425. Route447 omits its unobserved hit/contact payload, as for laterThunder82; the original damage delegate and all initialized target callback fields/counts remain strict. Native source92/serial12 evidence is not a guest winner/contact oracle.',
            'Thunder_observer': {'kind': 82, 'original_constructor': 'it_802B1DF8',
                'segment_count': 4, 'route447_generation_limit': 17,
                'behavior': 'Original399 route observes13 Item generations; the original Thunder constructor adds four segments. The read-only observer admits kind82 only in447, retains16 as the earlier-mode limit, emits capsule index/state only and omits unobserved hurt/contact tails before reading them. Original allocation, callbacks, damage/counts, scheduling and RNG remain unchanged; all10 Mato callback observations delegate to the original code.'},
            'Thunder_assets': {'article_offset': 38236, 'model_offset': 38204,
                'model_bone_count': 0, 'hitbox_script_offset': 15560, 'hitbox_script_extent': 28,
                'cloud_gfx': 1219, 'cloud_generators': [588, 589, 590, 591],
                'qualification': 'Real bounded descriptor/bytecode pins precede original constructor/interpreter access. Article model-bone count and hitbox-bone mutations plus cloud descriptor texture-group and inline-child-script mutations must reject. The cloud retains only necessary emission/lifetime/shared-RNG computations; no drawing, particle position or inventory oracle is claimed.'},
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
        'boundary_states': {str(t): groups[t-1][0] for t in (150, 157, 168, 170, 171, 177, 178, 180, 188, 207, 208, 214, 215, 216, 217, 218, 237, 238, 243, 244, 258, 260, 261, 267, 269, 270, 304, 305, 309, 313, 314, 315, 316, 317, 318, 319, 337, 338, 339, 355, 382, 383, 384, 394, 395, 396, 397, 398, 399, 410, 411, 412, 424, 425, 427, 428, 431, 432, 445, 446, 447) if t <= len(groups)},
        'last_available_state': groups[-1][0] if groups else None,
        'command': f'{args.executable} STARTUP 447 --integrated-route447-probe --controller-timeline=CONTROLLER --status-package=STATUS --effect-package=EFFECT --seed={SEED}',
        'limits': [
            'All four core references compare every tick1..447 (446regular plus the captured terminalwrapper row) with float bits, input80, counters0/8, live target counts, timing and shared RNG; display counter4 is excluded.',
            'Detailed generic geometry is retained at97 boundaries1,85..180 only. Full Item inventory, fighter capsule and joint geometry181..447 is unobserved; target-only callback snapshots provide separate initialized header/hurt comparisons.',
            'Both paired movement refs compare all446 damage, hitlag, scale, animation rate and L-cancel timer values. Original earlier hitlag/landing,214..218 release and606 first-projectile fields per paired reference remain strict.',
            'Active initialized capsule flags/scalars/vectors/contacts and all24 victim slots use the sealed171 decoder/source contract. Inactive/padding and NULL timer words remain uninitialized.',
            'Repeated238 UpAir resets animation27 to1 with action68/submotion71 unchanged. Landing258, Turn260, Dash261, Knee267, full JumpF270, JumpAerialF304 and UpAir305 compare their retained boundaries. Motion diagnostics preserve any internal same-tick transition without inventing a guest observation of it.',
            'Air neutral-special338, grounded neutral-special383 at unchanged frame46, Dash395, Knee396 and short JumpF399 compare retained action/submotion and initialized state. Later projectile inventory/contact geometry is unobserved.',
            'Route399 observer generations permit the second live projectile to reuse freed Item storage. Original allocation, destruction, callbacks, gameplay and RNG remain unchanged; retired latest-generation attribution after180 is native diagnostic only.',
            'All ten direct target callbacks through446 compare initialized target headers/hurt coordinates and count changes, ending zero targets at446 and captured completion447. Later selected hit indices, damage/pending/contact float words and full victim inventories are not guest-observed; no contact qualification is invented.',
            'Later kind82 Thunder headers and generation identities are native diagnostics. Capsule payload/contact and hurt tails are omitted; no later projectile inventory or contact oracle is claimed.',
            'Original Normal emission/lifetime RNG effects are qualified through447 by strict shared seeds and gameplay state, with no particle display, position or inventory oracle claim.',
            'All prior34 corruption cases preserve399 and earlier modes/timelines/caps. New448, reached316 duration/Goto, Thunder Article model/hitbox bone and cloud descriptor/inline-script mutations are mandatory, totaling41 rejections.',
            'Cold replay/search qualifications retain their separate140/150 bounds. No alternate-route, general-item, CPU, rumble, pause, audio/display fidelity or engine-only performance claim.'],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status': report['status'], 'completed_ticks': report['runtime']['completed_tick_groups'],
                      'first_divergence': report['first_divergence'], 'exit_code': exit_code,
                      'passed': passed, 'report': str(args.report)}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
