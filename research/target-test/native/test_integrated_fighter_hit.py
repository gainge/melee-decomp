#!/usr/bin/env python3
"""Verify the retained route through its first fighter hit and hitlag release.

The native mode is bounded to160. Partial captures produce a diagnostic report;
only a fresh, successful runtime with all required observations can pass.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import test_integrated_target as baseline
from prepare_assets import Archive
from prepare_effect import convert_effect
from prepare_status import convert_status
from prepare_wait import convert_wait

ROOT, SEED, HORIZON = baseline.ROOT, baseline.SEED, 160
sys.path.insert(0, str(ROOT/'research/target-test/scripts'))
from audit_item_lifetimes_v1 import lifetime_ledger, mutation
from hit_flag_v1 import flag as primary_flag, verify_binary

# ftAction_8007121C initializes these bits. It leaves x40_b4, x42_b3/b6
# and x43_b3..7 untouched; these are allocator bytes in this primary hit fixture.
FIGHTER_FLAGS = 0xF00FEDE0
FLOAT_HIT_FIELDS = ('damage', 'b_offset', 'scale', 'position', 'previous_position',
                    'hurt_coll_position', 'collision_distance')
INTEGER_HIT_FIELDS = {'group': (4, False), 'damage_unstaled': (8, False),
                     'kb_angle': (32, True), 'kbg': (36, False), 'wsk': (40, False),
                     'bkb': (44, False), 'element': (48, False),
                     'shield_damage': (52, True), 'sfx_severity': (56, True),
                     'sfx_kind': (60, True)}
cut, integer, bits, differences = baseline.cut, baseline.integer, baseline.bits, baseline.differences


def require(value, reason):
    if not value:
        raise ValueError(reason)


def geometry_points(raw):
    points = [p for p in raw['geometry_points'] if p['tick'] <= HORIZON]
    require([p['tick'] for p in points] == [1, *range(85, HORIZON+1)],
            'retained geometry coverage changed')
    return points


def item_identity(item):
    return integer(item['item_header'], 16), integer(item['item_header'], 28)


def stage_slots(point):
    values = [cut(point['stage_target_slots'], 4*i) for i in range(21)]
    result = {value: 199+i for i, value in enumerate(values) if value != '00000000'}
    require(len(result) == 10, 'target stage identities are incomplete or ambiguous')
    return result


def target_fields(item, initialized):
    header, hurts = item['item_header'], item['hurt_capsules']
    require(integer(header, 16) == 209 and len(hurts) == 280,
            'target header/hurt extent changed')
    count = integer(hurts, 0, 1)
    require(count <= 2, 'invalid declared target hurt count')
    expected = {'kind': 209, 'creation_serial': integer(header, 28),
                'motion': integer(header, 36, signed=True),
                'position': cut(header, 76, 12), 'self_velocity': cut(header, 64, 12),
                'facing': cut(header, 44), 'scale': cut(header, 56),
                'hurt_indices': list(range(count))}
    for index in range(count):
        hurt = cut(hurts, 4+68*index, 68)
        skip = bool(integer(hurt, 36, 1)&0x80)
        initialized[index] |= skip
        prefix = f'hurt{index}.'
        expected.update({prefix+'state': integer(hurt, 0),
                         prefix+'a_offset': cut(hurt, 4, 12),
                         prefix+'b_offset': cut(hurt, 16, 12),
                         prefix+'scale': cut(hurt, 28),
                         prefix+'skip_update_pos': skip,
                         prefix+'root_alias': cut(hurt, 32) == cut(item['gobj'], 40)})
        if initialized[index]:
            expected.update({prefix+'a_position': cut(hurt, 40, 12),
                             prefix+'b_position': cut(hurt, 52, 12)})
    return expected


def contact_qualification(capsule, point, scale_y):
    """Prove a reached stored output; do not treat every active hit as initialized.

    it_802703E8 traverses the live targets. Its final live target's hurt0 passes
    lbColl_80006E58's early AABB checks here; that function writes both outputs
    before its final overlap rejection. Coordinates/radii come from guest bytes.
    """
    targets = [item for item in point['items'] if item_identity(item)[0] == 209]
    require(targets, 'active fighter capsule without retained targets')
    target = targets[-1]
    pointer = target['item_pointer']
    require(all(cut(capsule, start+8*i) != pointer
                for start in (116, 212) for i in range(12)),
            'final target contact was skipped as a remembered victim')
    hurt = cut(target['hurt_capsules'], 4, 68)
    require(integer(hurt, 0) != 2 and bool(integer(hurt, 36, 1)&0x80),
            'final target hurt geometry was not evaluated')
    start = struct.unpack('>3f', bytes.fromhex(cut(capsule, 88, 12)))
    end = struct.unpack('>3f', bytes.fromhex(cut(capsule, 76, 12)))
    a = struct.unpack('>3f', bytes.fromhex(cut(hurt, 40, 12)))
    b = struct.unpack('>3f', bytes.fromhex(cut(hurt, 52, 12)))
    hit_radius = struct.unpack('>f', bytes.fromhex(cut(capsule, 28)))[0]
    if not integer(capsule, 67, 1)&0x40:
        hit_radius *= scale_y
    hurt_radius = struct.unpack('>f', bytes.fromhex(cut(hurt, 28)))[0]
    item_scale = struct.unpack('>f', bytes.fromhex(cut(target['item_header'], 56)))[0]
    radius = hurt_radius*(3*item_scale)+hit_radius
    require(not any(min(start[i], end[i])-radius > max(a[i], b[i]) or
                    max(start[i], end[i])+radius < min(a[i], b[i]) for i in range(3)),
            'active stored contact lacks an initialized output qualification')
    return {'tick': point['tick'], 'target_serial': item_identity(target)[1],
            'target_slot': stage_slots(point)[target['target_joint']],
            'expanded_radius': radius, 'early_AABB_reject': False}


def fighter_hit_fields(point, joints, ledger, scale_y):
    raw = point['fighter_hit_capsules']
    require(len(raw) == 2496, 'primary fighter capsule extent changed')
    bones = {cut(joints['parts'], 16*i): i for i in range(joints['parts_count'])}
    require(len(bones) == 46, 'ambiguous primary joint binding')
    proven = {(r['hitbox'], r['array'], r['entry']): r
              for r in ledger['active_victim_references'] if r['tick'] == point['tick']}
    expected, qualifications = {}, []
    for index in range(4):
        hit = cut(raw, 312*index, 312)
        prefix = f'hit{index}.'
        state = integer(hit, 0)
        expected[prefix+'state'] = state
        if not state:
            continue
        expected.update({prefix+name: integer(hit, offset, signed=signed)
                         for name, (offset, signed) in INTEGER_HIT_FIELDS.items()})
        expected.update({prefix+'damage': cut(hit, 12), prefix+'b_offset': cut(hit, 16, 12),
                         prefix+'scale': cut(hit, 28),
                         prefix+'initialized_flags': integer(hit, 64)&FIGHTER_FLAGS,
                         prefix+'bone_index': bones[cut(hit, 72)],
                         prefix+'hit_grabbed_victim_only': bool(primary_flag(cut(hit, 308))),
                         prefix+'position': cut(hit, 76, 12),
                         prefix+'previous_position': cut(hit, 88, 12),
                         prefix+'hurt_coll_position': cut(hit, 100, 12),
                         prefix+'collision_distance': cut(hit, 112),
                         prefix+'victim_counts': [integer(hit, 68, 1), integer(hit, 69, 1)]})
        for array, offset in ((1, 116), (2, 212)):
            victims = []
            for entry in range(12):
                pointer = cut(hit, offset+8*entry)
                if pointer == '00000000':
                    victims.append(None)
                else:
                    reference = proven.get((index, array, entry))
                    require(reference is not None and reference['raw_pointer'] == pointer,
                            'active victim has no original insertion/lifetime provenance')
                    victims.append({'creation_serial': reference['creation_serial'],
                                    'timer': integer(hit, offset+8*entry+4)})
            expected[prefix+f'victims_{array}'] = victims
        qualifications.append({'hit_index': index, **contact_qualification(hit, point, scale_y)})
    return expected, qualifications


def fighter_hit_evidence(raw, ledger):
    """Bind original insertion, callback, count change and retirement at157.

    The first grouped victim insertion is immediately before the original
    it_802703E8 damage accumulation and F9AC append. That source sequence does
    not mutate capsule geometry; the append geometry has a source-contract
    bridge rather than a direct retained F9AC register snapshot.
    """
    geometry = {p['tick']: p for p in geometry_points(raw)}
    before, after = geometry[156], geometry[157]
    removed = set(i['item_pointer'] for i in before['items'])-set(i['item_pointer'] for i in after['items'])
    require(len(removed) == 1, 'first fighter hit must retire exactly one target')
    address = removed.pop()
    victim = next(i for i in before['items'] if i['item_pointer'] == address)
    rec = next(r for r in ledger['identities'] if r['item_pointer'] == address)
    require(rec['kind'] == 209 and all(rec[key] is not None for key in
                                    ('destroy_requested', 'userdata_freed', 'gobj_freed')),
            'removed target lacks original destruction proof')
    slot = stage_slots(before)[victim['target_joint']]
    callbacks = [(i, p) for i, p in enumerate(raw['damage_points'])
                 if integer(p['counters'], 0)+1 == 157]
    require(len(callbacks) == 2 and [p['label'] for _, p in callbacks] ==
            ['damage_callback_entry', 'after_counter_update'], 'fighter target callback coverage')
    entry_index, entry = callbacks[0]
    _, updated = callbacks[1]
    callback_geometry = next(p for p in raw['damage_geometry'] if p['point_index'] == entry_index)
    require(entry['r3'].lower() == victim['gobj_pointer'] and
            callback_geometry['item']['item_pointer'] == address and
            callback_geometry['item']['target_joint'] == victim['target_joint'] and
            entry['targets'] == raw['samples'][155]['gameplay']['targets'] and
            updated['targets'] == raw['samples'][156]['gameplay']['targets'],
            'original callback victim/count differs')
    inserts = [p for p in raw['lifecycle_points'] if p['kind'] == 'victims_insert_1'
               and integer(p['counters'], 0)+1 == 157]
    require(len(inserts) == 2 and [p['hitbox_index'] for p in inserts] == [0, 1],
            'original grouped victim insertions differ')
    for p in inserts:
        regs = p['registers']
        require(regs['4'] == '00000000' and regs['5'] == address and
                regs['43'] == '80076864' and regs['3'] == p['capsule_pointer'] and
                int(regs['3'], 16) == int(before['fighter_pointer'], 16)+0x914+312*p['hitbox_index'],
                'fighter hit containing-array/caller binding differs')
        expected, returned = mutation(p['kind'], p['capsule_before'], regs['4'], regs['5'])
        require(expected == p['capsule_after'] and returned == int(p['return_r3'], 16) == 1,
                'original inserted victim differs from leaf semantics')
    first = inserts[0]
    require(first['event_range'][1] < entry['event_range'][0], 'callback precedes collision insertion')
    life_events = [raw['lifecycle_points'][rec[key]] for key in
                   ('destroy_requested', 'userdata_freed', 'gobj_freed')]
    require(all(integer(p['counters'], 0)+1 == 157 for p in life_events) and
            updated['event_range'][1] <= life_events[0]['event_range'][0] <
            life_events[1]['event_range'][0] < life_events[2]['event_range'][0],
            'target retirement is not after original decrement within157')
    hit = first['capsule_before']
    damage = struct.unpack('>f', bytes.fromhex(cut(hit, 12)))[0]
    return {'event': {'tick': 157, 'target_serial': rec['serial'], 'target_slot': slot,
                      'hit_index': first['hitbox_index'], 'hurt_index': 0,
                      'damage_float_bits': cut(hit, 12), 'damage': int(damage),
                      'pending': int(damage), 'owner_player0': True,
                      'position': cut(hit, 76, 12), 'previous_position': cut(hit, 88, 12),
                      'hurt_coll_position': cut(hit, 100, 12), 'collision_distance': cut(hit, 112)},
            'target_callback': {'tick': 157, 'creation_serial': rec['serial'], 'slot': slot,
                                'from_targets': entry['targets'], 'to_targets': updated['targets'],
                                'position': cut(callback_geometry['item']['item_header'], 76, 12)},
            'victim_insertions': [p['hitbox_index'] for p in inserts],
            'lifetime_order': [p['kind'] for p in life_events],
            'damage_geometry_qualification': 'hit0 successful contact captured at lbColl_80008688 immediately before it_802703E8 damage accumulation; original source preserves geometry until F9AC append; pending is source-derived first damage accumulation',
            'ledger_window': ledger['window'], 'allocations_in_ledger_window': ledger['created'],
            'address_reuse_observed': ledger['address_reuse_observed']}


def reference_views(refs):
    views, causal, ledgers = {}, {}, {}
    scale_rows = {p['tick']: p for p in refs['movement-route-01']['movement_points']}
    for name, raw in refs.items():
        ledger = lifetime_ledger(raw)
        ledgers[name] = ledger
        causal[name] = fighter_hit_evidence(raw, ledger)
        joints = {p['tick']: p for p in raw['joint_points']}
        initialized, rows = {}, []
        for point in geometry_points(raw):
            tick = point['tick']
            identities = [item_identity(i) for i in point['items']]
            require(len(identities) == len(set(identities)), 'duplicate retained Item identity')
            require(point['fighter_pointer'] == raw['samples'][tick-1]['gameplay']['fighter_pointer'],
                    'retained primary fighter geometry binding differs')
            targets, items = {}, {}
            for item in point['items']:
                identity = item_identity(item)
                if identity[0] == 209:
                    state = initialized.setdefault(identity, [False, False])
                    items[identity] = target_fields(item, state)
                    targets[stage_slots(point)[item['target_joint']]] = cut(item['item_header'], 76, 12)
                else:
                    header = item['item_header']
                    items[identity] = {'kind': identity[0], 'creation_serial': identity[1],
                                       'motion': integer(header, 36, signed=True),
                                       'position': cut(header, 76, 12),
                                       'self_velocity': cut(header, 64, 12),
                                       'facing': cut(header, 44), 'scale': cut(header, 56)}
            scale = cut(scale_rows[tick]['fighter_ranges']['core'], 52, 12)
            scale_y = struct.unpack('>3f', bytes.fromhex(scale))[1]
            hits, qualification = fighter_hit_fields(point, joints[tick], ledger, scale_y)
            rows.append({'tick': tick, 'inventory': [list(i) for i in sorted(identities)],
                         'items': items, 'targets': targets, 'hits': hits,
                         'fighter_state': {'facing': point['fighter_facing'],
                                           'ground_air': integer(point['fighter_ground_air'], 0)},
                         'contact_qualification': qualification})
        views[name] = rows
    common = views['projectile-hit-01']
    require(all(view == common for view in views.values()), 'normalized initialized geometry differs between four refs')
    require(all(view == causal['projectile-hit-01'] for view in causal.values()),
            'four retained fighter causal views differ')
    return views, causal, ledgers


def native_hits(course):
    hits = course.get('fighter_hitboxes', [])
    expected, seen = {}, []
    for hit in hits:
        index = hit['index']
        seen.append(index)
        prefix = f'hit{index}.'
        expected[prefix+'state'] = hit['state']
        if not hit['state']:
            continue
        for name in (*INTEGER_HIT_FIELDS, *FLOAT_HIT_FIELDS, 'bone_index',
                     'hit_grabbed_victim_only', 'victim_counts', 'victims_1', 'victims_2'):
            if name in hit:
                expected[prefix+name] = bits(hit[name]) if name in FLOAT_HIT_FIELDS else hit[name]
        if 'flags' in hit:
            expected[prefix+'initialized_flags'] = int(hit['flags'], 16)&FIGHTER_FLAGS
    expected['indices'] = seen
    return expected


def compare_geometry(groups, rows):
    first, fields, equal, qualifications = None, 0, 0, []
    def check(tick, subject, actual, expected):
        nonlocal first, fields
        fields += len(expected)
        mismatch = differences(actual, expected)
        if mismatch and first is None:
            first = {'tick': tick, 'subject': subject, 'fields': mismatch}
        return not mismatch
    for row in rows:
        tick = row['tick']
        group = groups[tick-1] if tick <= len(groups) else []
        course = group[4] if len(group) >= 5 else {}
        native_items = {(i['kind'], i['creation_serial']): i for i in course.get('items', [])}
        ok = check(tick, 'live Item inventory',
                   {'identities': [list(i) for i in sorted(native_items)],
                    'unique_count': len(course.get('items', []))},
                   {'identities': row['inventory'], 'unique_count': len(row['inventory'])})
        for identity, expected in row['items'].items():
            actual = baseline.native_item_fields(native_items[identity]) if identity in native_items else {}
            for key in ('facing', 'scale'):
                if key in native_items.get(identity, {}):
                    actual[key] = bits(native_items[identity][key])
            ok &= check(tick, f'Item kind{identity[0]} serial{identity[1]}', actual, expected)
        ok &= check(tick, 'live target slots/positions',
                    {'targets': {t['slot']: bits(t['position']) for t in course.get('targets', [])}},
                    {'targets': row['targets']})
        state = course.get('fighter_state', {})
        actual = {'facing': bits(state['facing'])} if 'facing' in state else {}
        if group:
            actual['ground_air'] = group[0].get('ground_or_air', '<missing>')
        ok &= check(tick, 'primary fighter facing/air', actual, row['fighter_state'])
        ok &= check(tick, 'four primary fighter capsules', native_hits(course),
                    {**row['hits'], 'indices': list(range(4))})
        equal += bool(ok)
        qualifications += row['contact_qualification']
    return {'required_retained_geometry_ticks': [r['tick'] for r in rows],
            'equal_geometry_ticks': equal, 'checked_field_count': fields,
            'first_divergence': first, 'stored_contact_qualification': qualifications}


def compare_fighter_collision(groups, evidence):
    expected, actual, missing = evidence['event'], [], []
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
            actual.append({key: row.get(key, '<missing>') for key in expected})
    mismatch = differences({'events': actual, 'unobserved_ticks': missing},
                          {'events': [expected], 'unobserved_ticks': []})
    return {'reference_evidence': evidence, 'native_events': actual,
            'first_divergence': {'tick': missing[0] if missing else 157,
                                 'subject': 'original fighter damage append', 'fields': mismatch} if mismatch else None}


def compare_hitlag(groups, raw):
    expected, first = [], None
    for point in raw['movement_points'][:HORIZON]:
        tick = point['tick']
        data = point['fighter_ranges']['damage_jumps']
        wanted = {'damage_percent': cut(data, 8), 'hitlag_frames': cut(data, 308),
                  'scale': cut(point['fighter_ranges']['core'], 52, 12)}
        course = groups[tick-1][4] if tick <= len(groups) and len(groups[tick-1]) >= 5 else {}
        state = course.get('fighter_state', {})
        actual = {key: bits(state[key]) for key in wanted if key in state}
        mismatch = differences(actual, wanted)
        if mismatch and first is None:
            first = {'tick': tick, 'subject': 'fighter damage/scale/hitlag', 'fields': mismatch}
        if tick >= 155:
            expected.append({'tick': tick, **wanted})
    samples = raw['samples']
    core = [baseline.reference_core(samples[tick-1]) for tick in (157, 158, 159, 160)]
    require(all(core[0][key] == state[key] for state in core[1:3]
                for key in ('position', 'velocity', 'animation', 'action')),
            'retained hitlag freeze differs')
    require(core[3]['animation'] != core[2]['animation'] and core[3]['position'] != core[2]['position'],
            'retained160 does not release hitlag')
    return {'required_ticks': HORIZON, 'checked_field_count': HORIZON*3,
            'first_divergence': first, 'reference_boundary_fields': expected,
            'freeze_ticks': [158, 159], 'release_tick': 160}


def decoder_provenance():
    """Pin static local import closure, including helper code outside build ledger."""
    roots = [Path(__file__).resolve(), Path(baseline.__file__).resolve(),
             ROOT/'research/target-test/scripts/projectile_hit_model_v1.py',
             ROOT/'research/target-test/scripts/audit_item_lifetimes_v1.py',
             ROOT/'research/target-test/scripts/hit_flag_v1.py']
    directories = [ROOT/'research/target-test/native', ROOT/'research/target-test/scripts']
    seen, todo = set(), roots[:]
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        for node in ast.walk(ast.parse(path.read_text())):
            names = ([node.module] if isinstance(node, ast.ImportFrom) and node.module else
                     [n.name for n in node.names] if isinstance(node, ast.Import) else [])
            for name in names:
                for directory in directories:
                    candidate = directory/(name.replace('.', '/')+'.py')
                    if candidate.is_file():
                        todo.append(candidate.resolve())
    return {str(path.relative_to(ROOT)): baseline.digest(path) for path in sorted(seen)}


def reject_fighter_commands(command, paths, payloads, asset_root):
    """Reject an original active command before indexing host hit/joint arrays."""
    character = Archive((asset_root/'PlPc.dat').read_bytes())
    root = character.public('ftDataPichu')
    motion = character.pointer(root+12)
    cursor = character.pointer(motion+69*24+12)
    while True:
        word = character.read(cursor, 'I')[0]
        opcode = word >> 26
        require(opcode, 'AttackAirF has no original hitbox command')
        if opcode == 11:
            break
        cursor += 4*(3 if opcode == 17 else 5 if opcode == 10 else 1)
    pc = payloads[0].index(b'BTTPCD1\0')+116
    results = {}
    for name, replacement in (
            ('fighter_hitbox_index', (word&~(7<<23))|(4<<23)),
            ('fighter_hitbox_bone', (word&~(255<<11))|(46<<11))):
        damaged = bytearray(payloads[0])
        damaged[pc+cursor:pc+cursor+4] = struct.pack('>I', replacement)
        paths[0].write_bytes(damaged)
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=60)
            results[name] = {'exit_code': result.returncode, 'diagnostic': result.stderr.strip(),
                             'rejected': result.returncode == 2 and
                             'unsupported target fighter hitbox index/bone' in result.stderr}
        finally:
            paths[0].write_bytes(payloads[0])
    beyond = command[:]
    beyond[2] = '161'
    result = subprocess.run(beyond, capture_output=True, text=True, timeout=60)
    results['fighter_hit_horizon161'] = {
        'exit_code': result.returncode, 'diagnostic': result.stderr.strip(),
        'rejected': result.returncode == 2 and
        'fighter-hit probe supports at most 160 completed ticks' in result.stderr}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-fighter-hit/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--candidate', type=Path, help='Diagnose WIP stdout; this cannot establish a runtime pass')
    parser.add_argument('--stderr', type=Path)
    parser.add_argument('--stdout', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    refs, manifest, _, projectile_causal = baseline.references()
    samples = refs['projectile-hit-01']['samples'][:HORIZON]
    require([s['scene_after'] for s in samples] == list(range(1, HORIZON+1)), 'core fixture alignment')
    require(all(raw['samples'][:HORIZON] == samples for raw in refs.values()), 'four core prefixes differ through160')
    views, causal, _ = reference_views(refs)
    flag_proof = verify_binary()
    timeline, records = baseline.controller(samples)
    assets, packages, provenance, rejections = {}, {}, None, {}
    if args.candidate:
        stdout = args.candidate.read_text()
        stderr = args.stderr.read_text() if args.stderr else ''
        exit_code = None
    else:
        if not args.asset_root:
            parser.error('--asset-root is required for runtime verification')
        provenance = baseline.source_provenance(args.executable.resolve())
        provenance['verifier_sha256'] = baseline.digest(Path(__file__))
        with tempfile.TemporaryDirectory(prefix='btt-fighter-hit-') as directory:
            directory = Path(directory)
            paths = [directory/name for name in ('startup.btt', 'status.btt', 'effect.btt')]
            payloads = (convert_wait(args.asset_root)[0], convert_status(args.asset_root)[0],
                        convert_effect(args.asset_root, target=True)[0])
            for path, payload in zip(paths, payloads):
                path.write_bytes(payload)
                packages[path.name] = hashlib.sha256(payload).hexdigest()
            pad = directory/'controller.btt'
            pad.write_bytes(timeline)
            command = [str(args.executable.resolve()), str(paths[0]), str(HORIZON),
                       '--integrated-fighter-hit-probe', f'--controller-timeline={pad}',
                       f'--status-package={paths[1]}', f'--effect-package={paths[2]}', f'--seed={SEED}']
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=60)
                stdout, stderr, exit_code = result.stdout, result.stderr, result.returncode
            except subprocess.TimeoutExpired as error:
                decode = lambda value: value.decode(errors='replace') if isinstance(value, bytes) else value or ''
                stdout, stderr, exit_code = decode(error.stdout), decode(error.stderr)+'\nruntime timeout after60 seconds', None
            if exit_code == 0 and not stderr:
                baseline_command = command[:]
                baseline_command[2:4] = ['150', '--integrated-target-probe']
                rejections = baseline.reject_corruptions(baseline_command, paths, payloads, args.asset_root)
                rejections.update(reject_fighter_commands(command, paths, payloads, args.asset_root))
        assets = {name: baseline.digest(args.asset_root/name) for name in
                  ('GrTPc.dat', 'ItCo.usd', 'TyDatai.usd', 'PdPm.dat', 'PlCo.dat', 'PlPc.dat',
                   'PlPcNr.dat', 'PlPcAJ.dat', 'IfAll.usd', 'EfCoData.dat', 'EfPkData.dat')}
    if args.stdout:
        args.stdout.parent.mkdir(parents=True, exist_ok=True)
        args.stdout.write_text(stdout)
    startup, groups, diagnostics, errors = baseline.parse_stdout(stdout)
    core = {name: baseline.compare_core(groups, raw['samples'], HORIZON) for name, raw in refs.items()}
    geometry = {name: compare_geometry(groups, rows) for name, rows in views.items()}
    first_target = {name: baseline.compare_interaction(groups[:150], refs[name], projectile_causal)
                    for name in ('projectile-hit-01', 'projectile-hit-02')}
    fighter_collision = {name: compare_fighter_collision(groups, evidence) for name, evidence in causal.items()}
    hitlag = {name: compare_hitlag(groups, refs[name]) for name in ('movement-route-01', 'movement-route-02')}
    stage = next((row['stage_internal'] for row in startup if 'integrated_course_ready' in row), None)
    stage_comparison = differences({'stage': stage}, {'stage': int(samples[0]['gameplay']['stage'], 16)})
    comparisons = [*core.values(), *geometry.values(), *first_target.values(), *fighter_collision.values(), *hitlag.values()]
    passed = (exit_code == 0 and not stderr and not errors and len(groups) == HORIZON
              and all(view['first_divergence'] is None for view in comparisons) and not stage_comparison
              and provenance is not None and not provenance['stale_sources'] and provenance['link_exit_code'] == 0
              and len(rejections) == 17 and all(row['rejected'] for row in rejections.values()))
    report = {
        'checkpoint': 'original retained route through first fighter target hit and hitlag release',
        'status': 'passed' if passed else 'incomplete_or_diverged', 'required_ticks': HORIZON,
        'reference_first_projectile_target_tick': 150, 'reference_first_fighter_target_tick': 157,
        'calibrated_initial_seed': SEED, 'controller_records': records,
        'controller_sha256': hashlib.sha256(timeline).hexdigest(),
        'runtime': {'executable': str(args.executable) if not args.candidate else None,
                    'candidate': str(args.candidate) if args.candidate else None, 'exit_code': exit_code,
                    'stderr': stderr, 'stdout_sha256': hashlib.sha256(stdout.encode()).hexdigest(),
                    'completed_tick_groups': sum(len(g) == len(baseline.GROUP_KEYS) for g in groups),
                    'available_tick_states': len(groups), 'parse_errors': errors},
        'reference_comparisons': core, 'geometry_comparisons': geometry,
        'first_target_regressions': first_target, 'fighter_collision_comparisons': fighter_collision,
        'hitlag_comparisons': hitlag, 'stage_comparison': stage_comparison,
        'references': manifest, 'build': provenance, 'assets': assets, 'packages': packages,
        'decoder_sha256': decoder_provenance(), 'primary_flag_original_dol_proof': flag_proof,
        'decoder_evidence': {
            'hit_flag_contract_sha256': baseline.digest(ROOT/'research/target-test/experiments/hit-flag-contract-v1.json'),
            'original_dol_sha1': hashlib.sha1((ROOT/'orig/GALE01/sys/main.dol').read_bytes()).hexdigest()},
        'semantic_source_sha256': {name: baseline.digest(ROOT/name) for name in
                                  ('src/melee/ft/ftaction.c', 'src/melee/ft/ftcoll.c',
                                   'src/melee/ft/ftcommon.c', 'src/melee/it/itcoll.c',
                                   'src/melee/it/item.c', 'src/melee/lb/lbcollision.c',
                                   'src/melee/lb/types.h')},
        'corruption_rejections': rejections,
        'transitions': [row for row in diagnostics if 'motion_transition' in row],
        'boundary_states': {str(tick): groups[tick-1][0] for tick in (150, 156, 157, 158, 159, 160) if tick <= len(groups)},
        'last_available_state': groups[-1][0] if groups else None,
        'command': f'{args.executable} STARTUP 160 --integrated-fighter-hit-probe --controller-timeline=CONTROLLER --status-package=STATUS --effect-package=EFFECT --seed={SEED}',
        'limits': [
            'All four core route references compare every tick1..160 with float bits, input80, counters0/8, target counts, timers and shared RNG; display counter4 is excluded.',
            'Generic geometry compares every retained point1,85..160. No geometry observation is invented for ticks2..84. Paired first-projectile boundaries148..150 retain606 initialized-field comparisons each.',
            'All four fighter capsule states compare; active capsules compare every initialized scalar/vector/flag, containing-joint identity and all24 victim slots. Inactive payloads/padding remain raw-only.',
            'Primary flags use F00FEDE0; x40_b4, x42_b3/b6, x43_b3..7 are untouched by original spawn. Only original-DOL-proven bit80 of owner/flag byte134 is meaningful here. NULL victim timer words remain uninitialized.',
            'Target hurt bone_index/residual flag bits are not initialized by it_8027163C. Bone/root alias, offsets, radius, state and skip-update remain strict. Stored hurt positions compare only after their first observed evaluation; stale initialized positions still compare.',
            'Original154..180 lifetime evidence proves no allocation/reuse and supports retired victim identity through160; native execution is qualified only through160.',
            'Fighter successful hit0 geometry is captured before original grouped victim insertion; its native damage append comparison relies on the original it_802703E8 no-geometry-write source sequence. This is not a direct guest F9AC register snapshot; pending is source-derived.',
            'AttackAirF first active command and resulting hitlag are bounded here. Later loop iterations, LandingAirF, R/L-cancel, other attacks, general items, rendering and audio fidelity are outside this checkpoint.',
            'Calibrated startup seed does not establish menu/profile parity or an alternate-route oracle.'],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2)+'\n')
    divergences = [view['first_divergence'] for view in comparisons if view['first_divergence'] is not None]
    first = min(divergences, key=lambda row: row['tick']) if divergences else None
    print(json.dumps({'status': report['status'], 'completed_ticks': report['runtime']['completed_tick_groups'],
                      'first_divergence': first, 'exit_code': exit_code, 'report': str(args.report)}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
