#!/usr/bin/env python3
"""Verify the retained route through its second fighter hit and L-cancel landing.

The new native mode is bounded to171; the sealed160 verifier stays separate.
Candidate-only comparisons are diagnostic and can never establish a runtime pass.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile

import test_integrated_fighter_hit as first

baseline = first.baseline
ROOT, SEED, HORIZON = first.ROOT, first.SEED, 171
cut, integer, bits, require = first.cut, first.integer, first.bits, first.require


def controller(samples):
    """Preserve actual digitalR; original input derives its LR/trigger state."""
    records, previous = [], None
    for sample in samples:
        raw = bytes.fromhex(sample['game'])
        value = (int.from_bytes(raw[:4], 'big') & 0xf20,
                 *struct.unpack_from('>6f', raw, 32))
        if value != previous:
            records.append((sample['scene_after'], 0, *value))
        previous = value
    payload = b'BTTINP1\0' + struct.pack('<I', len(records))
    payload += b''.join(struct.pack('<3I6f', *row) for row in records)
    require([r[0] for r in records if r[2] & 0x20] == [169], 'R press changed')
    pads = {tick: next(r for r in reversed(records) if r[0] <= tick)
            for tick in (169, 170, 171)}
    require([pads[t][2] & 0x20 for t in pads] == [0x20, 0x20, 0],
            'R hold/release changed')
    require(records[:12] == baseline.controller(samples[:160])[1],
            'original prefix160 controller changed')
    return payload, records


def geometry_points(raw):
    points = [p for p in raw['geometry_points'] if p['tick'] <= HORIZON]
    require([p['tick'] for p in points] == [1, *range(85, HORIZON+1)],
            'retained171 geometry coverage changed')
    return points


def contact_proof(hit, point, scale_y, previous, insertion):
    """Find the last reached contact, or prove initialized stored prior output.

    At168 the former final target retires. The new final live target can reject
    before output writes, so the160 last-target assumption does not apply.
    Original command spawn/clear changes state/attributes/victims and preserves
    contact storage; an earlier reached output remains initialized.
    """
    start = struct.unpack('>3f', bytes.fromhex(cut(hit, 88, 12)))
    end = struct.unpack('>3f', bytes.fromhex(cut(hit, 76, 12)))
    radius = struct.unpack('>f', bytes.fromhex(cut(hit, 28)))[0]
    if not integer(hit, 67, 1) & 0x40:
        radius *= scale_y
    # lbColl_8000ACFC checks victims_1 only, independent of either ring cursor.
    remembered = {cut(hit, 116+8*i) for i in range(12)}
    reached = None
    for target in point['items']:
        if first.item_identity(target)[0] != 209 or target['item_pointer'] in remembered:
            continue
        hurt = cut(target['hurt_capsules'], 4, 68)
        if integer(hurt, 0) == 2 or not integer(hurt, 36, 1) & 0x80:
            continue
        a = struct.unpack('>3f', bytes.fromhex(cut(hurt, 40, 12)))
        b = struct.unpack('>3f', bytes.fromhex(cut(hurt, 52, 12)))
        scale = struct.unpack('>f', bytes.fromhex(cut(target['item_header'], 56)))[0]
        expanded = radius + 3*scale*struct.unpack('>f', bytes.fromhex(cut(hurt, 28)))[0]
        if any(min(start[i], end[i])-expanded > max(a[i], b[i]) or
               max(start[i], end[i])+expanded < min(a[i], b[i]) for i in range(3)):
            continue
        reached = {'tick': point['tick'], 'mode': 'reached_output_before_overlap_result',
                   'target_serial': first.item_identity(target)[1],
                   'target_slot': first.stage_slots(point)[target['target_joint']]}
    stored = cut(hit, 100, 16)
    if insertion is not None:
        require(stored == cut(insertion['capsule_before'], 100, 16) ==
                cut(insertion['capsule_after'], 100, 16),
                '168 retained grouped insertion changed stored contact')
        require(insertion['hitbox_index'] == 1 or previous is not None,
                'grouped companion capsule lacks prior contact initialization')
        return {'tick': point['tick'], 'mode': 'retained_grouped_insertion_contact',
                'successful_hit_index': 1, 'target_serial': 9, 'target_slot': 208,
                'stored_output': 'successful_contact' if insertion['hitbox_index'] == 1 else 'rejected_contact',
                'source_bridge': 'Original return predicate selects hit1; grouped insertion order0/1 does not identify the winning capsule and changes no geometry',
                'companion_prior_initialized_tick': previous['tick'] if insertion['hitbox_index'] == 0 else None}
    require(reached is not None or previous is not None,
            'active capsule contact storage has no initialization provenance')
    if reached is not None:
        return reached
    require(stored == previous['stored'],
            'stored initialized contact changed without retained reached-output provenance')
    return {'tick': point['tick'], 'mode': 'retained_initialized_storage_after_early_rejection',
            'previous_initialized_tick': previous['tick']}


def hit_fields(point, joints, ledger, scale_y, initialized, insertions):
    raw = point['fighter_hit_capsules']
    require(len(raw) == 2496, 'primary capsule extent changed')
    bones = {cut(joints['parts'], 16*i): i for i in range(joints['parts_count'])}
    require(len(bones) == 46, 'primary joint binding changed')
    proven = {(r['hitbox'], r['array'], r['entry']): r
              for r in ledger['active_victim_references'] if r['tick'] == point['tick']}
    expected, qualifications = {}, []
    for index in range(4):
        hit = cut(raw, 312*index, 312)
        prefix = f'hit{index}.'
        expected[prefix+'state'] = integer(hit, 0)
        if not expected[prefix+'state']:
            if point['tick'] in (162, 166) and initialized[index] is not None:
                require(cut(hit, 100, 16) == initialized[index]['stored'],
                        'original clear changed previously initialized contact storage')
            continue
        expected.update({prefix+name: integer(hit, offset, signed=signed)
                         for name, (offset, signed) in first.INTEGER_HIT_FIELDS.items()})
        expected.update({prefix+'damage': cut(hit, 12), prefix+'b_offset': cut(hit, 16, 12),
                         prefix+'scale': cut(hit, 28),
                         prefix+'initialized_flags': integer(hit, 64)&first.FIGHTER_FLAGS,
                         prefix+'bone_index': bones[cut(hit, 72)],
                         prefix+'hit_grabbed_victim_only': bool(first.primary_flag(cut(hit, 308))),
                         prefix+'position': cut(hit, 76, 12), prefix+'previous_position': cut(hit, 88, 12),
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
                    ref = proven.get((index, array, entry))
                    require(ref is not None and ref['raw_pointer'] == pointer,
                            'active victim lacks original lifecycle provenance')
                    victims.append({'creation_serial': ref['creation_serial'],
                                    'timer': integer(hit, offset+8*entry+4)})
            expected[prefix+f'victims_{array}'] = victims
        proof = contact_proof(hit, point, scale_y, initialized[index],
                              insertions.get((point['tick'], index)))
        initialized[index] = {'tick': point['tick'], 'stored': cut(hit, 100, 16)}
        qualifications.append({'hit_index': index, **proof})
    return expected, qualifications


def later_hit_evidence(raw, ledger):
    points = {p['tick']: p for p in geometry_points(raw)}
    before, after = points[167], points[168]
    removed = {i['item_pointer'] for i in before['items']} - {i['item_pointer'] for i in after['items']}
    require(len(removed) == 1, 'later hit must retire exactly one target')
    address = removed.pop()
    victim = next(i for i in before['items'] if i['item_pointer'] == address)
    rec = next(r for r in ledger['identities'] if r['item_pointer'] == address)
    require(rec['kind'] == 209, 'later victim is not a target')
    callbacks = [(i, p) for i, p in enumerate(raw['damage_points'])
                 if integer(p['counters'], 0)+1 == 168]
    require([p['label'] for _, p in callbacks] == ['damage_callback_entry', 'after_counter_update'],
            'later damage callback coverage changed')
    entry_index, entry = callbacks[0]
    updated = callbacks[1][1]
    callback = next(p for p in raw['damage_geometry'] if p['point_index'] == entry_index)
    require(entry['r3'].lower() == victim['gobj_pointer'] and
            callback['item']['item_pointer'] == address and
            entry['targets'] == raw['samples'][166]['gameplay']['targets'] and
            updated['targets'] == raw['samples'][167]['gameplay']['targets'],
            'later callback victim/count changed')
    inserts = [p for p in raw['lifecycle_points'] if p['kind'] == 'victims_insert_1'
               and integer(p['counters'], 0)+1 == 168]
    require([p['hitbox_index'] for p in inserts] == [0, 1], 'later grouped victim insertions changed')
    for p in inserts:
        regs = p['registers']
        require(regs['4'] == '00000000' and regs['5'] == address and regs['43'] == '80076864' and
                int(regs['3'], 16) == int(before['fighter_pointer'], 16)+0x914+312*p['hitbox_index'],
                'later insertion caller/array identity changed')
        expected, returned = first.mutation(p['kind'], p['capsule_before'], regs['4'], regs['5'])
        require(expected == p['capsule_after'] and returned == int(p['return_r3'], 16) == 1,
                'later original victim mutation changed')
    life = [raw['lifecycle_points'][rec[k]] for k in
            ('destroy_requested', 'userdata_freed', 'gobj_freed')]
    require(all(integer(p['counters'], 0)+1 == 168 for p in life) and
            inserts[0]['event_range'][1] < entry['event_range'][0] and
            updated['event_range'][1] <= life[0]['event_range'][0] <
            life[1]['event_range'][0] < life[2]['event_range'][0], 'later lifetime order changed')
    overlaps = [struct.unpack('>f', bytes.fromhex(cut(p['capsule_before'], 112)))[0]
                for p in inserts]
    require(all(integer(p['capsule_before'], 0) != 0 for p in inserts) and
            len({integer(p['capsule_before'], 4) for p in inserts}) == 1,
            'later grouped capsules are not both active in the same group')
    require(all(math.isfinite(value) and value != 0 for value in overlaps) and
            overlaps[0] < 0 < overlaps[1], 'later capsule selection lacks strict original overlap predicate')
    # it_802703E8 tests ascending capsules. The final lbColl_80006E58 predicate
    # returns false for negative stored overlap, true for positive. The helper
    # inserts every active same-group capsule, so inserts[0] is not the winner.
    selected = next(p for p, overlap in zip(inserts, overlaps) if overlap > 0)
    hit = selected['capsule_before']
    damage = struct.unpack('>f', bytes.fromhex(cut(hit, 12)))[0]
    return {'event': {'tick': 168, 'target_serial': rec['serial'],
                      'target_slot': first.stage_slots(before)[victim['target_joint']],
                      'hit_index': selected['hitbox_index'], 'hurt_index': 0, 'damage_float_bits': cut(hit, 12),
                      'damage': int(damage), 'pending': int(damage), 'owner_player0': True,
                      'position': cut(hit, 76, 12), 'previous_position': cut(hit, 88, 12),
                      'hurt_coll_position': cut(hit, 100, 12), 'collision_distance': cut(hit, 112)},
            'victim_insertions': [0, 1], 'lifetime_order': [p['kind'] for p in life],
            'selection_proof': {'kind': 'original-source-and-DOL-contract',
                                'group_insertion_order': [0, 1],
                                'stored_overlap_bits': [cut(p['capsule_before'], 112) for p in inserts],
                                'selected_hit_index': selected['hitbox_index'],
                                'predicate': 'Ascending it_802703E8; lbColl_80006E58 returns false for negative overlap and true for positive overlap; grouped insertion writes no contact geometry.'},
            'qualification': 'Winning hit1 and F9AC geometry/pending are source-contract-derived from original predicate and pre-grouped-insertion snapshots; no direct guest F9AC pointer snapshot.'}


def reference_views(refs):
    views, causal = {}, {}
    movement = {p['tick']: p for p in refs['movement-route-01']['movement_points']}
    for name, raw in refs.items():
        ledger = first.lifetime_ledger(raw)
        causal[name] = [first.fighter_hit_evidence(raw, ledger), later_hit_evidence(raw, ledger)]
        joints = {p['tick']: p for p in raw['joint_points']}
        insertions = {(integer(p['counters'], 0)+1, p['hitbox_index']): p
                      for p in raw['lifecycle_points'] if p['kind'] == 'victims_insert_1'
                      and integer(p['counters'], 0)+1 == 168}
        target_initialized, contact_initialized, rows = {}, [None]*4, []
        for point in geometry_points(raw):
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
            hits, qualification = hit_fields(point, joints[tick], ledger, scale_y,
                                             contact_initialized, insertions)
            rows.append({'tick': tick, 'inventory': [list(i) for i in sorted(identities)],
                         'items': items, 'targets': targets, 'hits': hits,
                         'fighter_state': {'facing': point['fighter_facing'],
                                           'ground_air': integer(point['fighter_ground_air'], 0)},
                         'contact_qualification': qualification})
        views[name] = rows
    require(all(v == views['projectile-hit-01'] for v in views.values()), 'four geometry views differ')
    require(all(v == causal['projectile-hit-01'] for v in causal.values()), 'four causal views differ')
    return views, causal


def compare_events(groups, evidence):
    expected = [v['event'] for v in evidence]
    actual, missing = [], []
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
            actual.append({key: row.get(key, '<missing>') for key in expected[0]})
    diff = first.differences({'events': actual, 'unobserved_ticks': missing},
                             {'events': expected, 'unobserved_ticks': []})
    return {'reference_evidence': evidence, 'native_events': actual,
            'first_divergence': {'tick': missing[0] if missing else 168, 'fields': diff} if diff else None}


def compare_movement(groups, raw):
    first_divergence, boundaries = None, []
    for point in raw['movement_points'][:HORIZON]:
        tick, ranges = point['tick'], point['fighter_ranges']
        expected = {'damage_percent': cut(ranges['damage_jumps'], 8),
                    'hitlag_frames': cut(ranges['damage_jumps'], 308), 'scale': cut(ranges['core'], 52, 12)}
        expected['l_cancel_timer'] = integer(ranges['input_timers'], 103, 1)
        expected['anim_rate'] = cut(ranges['animation'], 8)
        course = groups[tick-1][4] if tick <= len(groups) and len(groups[tick-1]) >= 5 else {}
        state = course.get('fighter_state', {})
        actual = {k: (state[k] if k == 'l_cancel_timer' else bits(state[k])) for k in expected if k in state}
        diff = first.differences(actual, expected)
        if diff and first_divergence is None:
            first_divergence = {'tick': tick, 'fields': diff}
        if tick >= 161:
            boundaries.append({'tick': tick, **expected})
    require([row['l_cancel_timer'] for row in boundaries if row['tick'] >= 169] == [0, 0, 1],
            'retained L-cancel timer changed')
    require([row['anim_rate'] for row in boundaries if row['tick'] >= 169] ==
            ['3f800000', '4089999a', '4089999a'], 'original landing animation rate changed')
    require([row['hitlag_frames'] for row in boundaries if row['tick'] >= 168] ==
            ['40400000', '40000000', '3f800000', '00000000'], 'later hitlag interval changed')
    core = [baseline.reference_core(raw['samples'][tick-1]) for tick in (168, 169, 170, 171)]
    require(all(core[0][key] == core[1][key] for key in ('position', 'velocity', 'animation', 'action')),
            '169 original hitlag freeze changed')
    require(core[2]['action'] == 71 and core[2]['animation'] == '00000000' and
            core[2]['position'] != core[1]['position'] and core[3]['animation'] == '4089999a',
            'original landing transition during hitlag changed')
    return {'required_ticks': HORIZON, 'checked_field_count': HORIZON*5,
            'first_divergence': first_divergence, 'reference_boundaries': boundaries,
            'freeze_ticks': [169], 'landing_transition_tick': 170, 'release_tick': 171}


def decoder_provenance():
    """Pin this isolated decoder and its complete inherited static local closure."""
    return {**first.decoder_provenance(),
            str(Path(__file__).resolve().relative_to(ROOT)): baseline.digest(Path(__file__))}


def selection_binary_proof():
    """Pin original output/return predicate and unchanged winning-pointer chain."""
    instructions = {
        '80007700': 'ec3c002a', '80007704': 'ec01f028', '80007708': 'fc01f040',
        '8000770c': 'd01f0000', '8000774c': '4080000c',
        '80007750': '38600000', '80007758': '38600001',
        '80270568': '4bd97af5', '8027056c': '2c030000', '80270570': '41820118',
        '80270584': '389a0000', '80270594': '4be06275',
        '80076818': '3b040000', '80076848': '80830004',
        '8007684c': '80180004', '80076860': '4bf91e29',
        '802705ac': '801e0ca0', '802705b4': '901e0ca0',
        '802705d4': '38ba0000', '802705e4': '4bfff3c9',
        '8027069c': '3b7b0001', '802706a0': '281b0004',
        '802706a4': '3bff0138', '802706a8': '4180fe18',
    }
    dol = (ROOT/'orig/GALE01/sys/main.dol').read_bytes()
    sections = zip(struct.unpack('>18I', dol[:72]), struct.unpack('>18I', dol[72:144]),
                   struct.unpack('>18I', dol[144:216]))
    sections = list(sections)
    for pc, word in instructions.items():
        address = int(pc, 16)
        words = [dol[offset+address-base:offset+address-base+4].hex()
                 for offset, base, size in sections if base <= address <= base+size-4]
        require(words == [word], 'original selected-capsule instruction changed at'+pc)
    return {'original_dol_sha1': hashlib.sha1(dol).hexdigest(), 'instructions': instructions,
            'return_predicate': '80007708 compares allowed distance with axis distance; overlap is stored at8000770c, then8000774c returns1 for greater/equal and0 otherwise.',
            'selection_chain': '80270568 tests capsule r26; success passes unchanged r26 to ftColl_80076808 and it_8026F9AC. Group helper preserves that pointer while inserting each active same-group capsule.',
            'capture_limit': 'Selected pointer is derived by the original contract; retained registers do not directly capture guest F9AC or the helper winning argument.'}


def reject_171_commands(command, paths, payloads, asset_root, samples, directory):
    prefix = directory/'controller160.btt'
    prefix.write_bytes(baseline.controller(samples[:160])[0])
    previous = command[:]
    previous[2:5] = ['160', '--integrated-fighter-hit-probe', f'--controller-timeline={prefix}']
    # Preserve the exact17 previous corruption cases, including old mode's cap.
    target = previous[:]
    target[2:4] = ['150', '--integrated-target-probe']
    rejections = baseline.reject_corruptions(target, paths, payloads, asset_root)
    rejections.update(first.reject_fighter_commands(previous, paths, payloads, asset_root))
    beyond = command[:]
    beyond[2] = '172'
    result = subprocess.run(beyond, capture_output=True, text=True, timeout=60)
    rejections['fighter_hit171_horizon172'] = {
        'exit_code': result.returncode, 'diagnostic': result.stderr.strip(),
        'rejected': result.returncode == 2 and
        'fighter-hit171 probe supports at most 171 completed ticks' in result.stderr}
    character = first.Archive((asset_root/'PlPc.dat').read_bytes())
    table = character.pointer(character.public('ftDataPichu')+12)
    row = character.read(table+74*24, '6I')
    require(row[1:3] == (290432, 5157) and row[3] == 19008,
            'original LandingAirF row changed')
    aj = (asset_root/'PlPcAJ.dat').read_bytes()
    animation = first.Archive(aj[row[1]:row[1]+row[2]])
    tree = animation.public(character.string(row[0]))
    pc = payloads[0].index(b'BTTPCD1\0')+116
    maj = payloads[0].index(b'BTTMAJ1\0')+12
    mutations = (
        ('LandingAirF_duration', maj+row[1]+32+tree+8, struct.pack('>f', 31.),
         'Pichu Fall animation duration changed'),
        ('LandingAirF_material_effect', pc+row[3], struct.pack('>I', 0xdc000408),
         'unsupported Pichu LandingAirF material effect command'),
        ('LandingAirF_explicit_bone', pc+row[3]+12, struct.pack('>I', 0x28000000|(46<<18)),
         'unsupported Pichu LandingAirF explicit effect command'),
    )
    for label, offset, replacement, diagnostic in mutations:
        damaged = bytearray(payloads[0])
        require(0 <= offset <= len(damaged)-len(replacement), 'landing corruption outside package')
        damaged[offset:offset+len(replacement)] = replacement
        paths[0].write_bytes(damaged)
        try:
            child = subprocess.run(command, capture_output=True, text=True, timeout=60)
            rejections[label] = {'exit_code': child.returncode, 'diagnostic': child.stderr.strip(),
                                 'rejected': child.returncode == 2 and diagnostic in child.stderr}
        finally:
            paths[0].write_bytes(payloads[0])
    return rejections


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-fighter-hit171/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--candidate', type=Path, help='Diagnose WIP stdout; this cannot establish a runtime pass')
    parser.add_argument('--stderr', type=Path)
    parser.add_argument('--stdout', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    require(not args.report.exists(), 'refusing to overwrite171 report')
    require(not args.stdout or not args.stdout.exists(), 'refusing to overwrite171 stdout')
    refs, manifest, _, projectile = baseline.references()
    samples = refs['projectile-hit-01']['samples'][:HORIZON]
    require(all(r['samples'][:HORIZON] == samples for r in refs.values()), 'four strict171 prefixes differ')
    timeline, records = controller(samples)
    views, causal = reference_views(refs)
    for rows in views.values():
        by_tick = {r['tick']: r for r in rows}
        require([by_tick[t]['hits']['hit0.state'] for t in (162, 163, 166, 167)] == [0, 2, 0, 2],
                'retained loop clear/reactivation changed')
    require(samples[169]['gameplay']['fighter']['action'] == '00000047' and
            samples[169]['gameplay']['fighter']['animation'] == '00000000' and
            samples[170]['gameplay']['fighter']['animation'] == '4089999a', 'LandingAirF timing changed')
    require([baseline.reference_core(samples[t-1])['targets'][1] for t in (150, 157, 168, 171)] ==
            [9, 8, 7, 7], 'genuine target count progression changed')
    require(len(records) == 14, 'retained171 controller record count changed')
    flag_proof = first.verify_binary()
    selection_proof = selection_binary_proof()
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
        with tempfile.TemporaryDirectory(prefix='btt-fighter-hit171-') as directory:
            directory = Path(directory)
            paths = [directory/name for name in ('startup.btt', 'status.btt', 'effect.btt')]
            payloads = (first.convert_wait(args.asset_root)[0], first.convert_status(args.asset_root)[0],
                        first.convert_effect(args.asset_root, target=True)[0])
            for path, payload in zip(paths, payloads):
                path.write_bytes(payload)
                packages[path.name] = hashlib.sha256(payload).hexdigest()
            pad = directory/'controller.btt'
            pad.write_bytes(timeline)
            command = [str(args.executable.resolve()), str(paths[0]), str(HORIZON),
                       '--integrated-fighter-hit171-probe', f'--controller-timeline={pad}',
                       f'--status-package={paths[1]}', f'--effect-package={paths[2]}', f'--seed={SEED}']
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=60)
                stdout, stderr, exit_code = result.stdout, result.stderr, result.returncode
            except subprocess.TimeoutExpired as error:
                decode = lambda value: value.decode(errors='replace') if isinstance(value, bytes) else value or ''
                stdout, stderr, exit_code = decode(error.stdout), decode(error.stderr)+'\nruntime timeout after60 seconds', None
            if exit_code == 0 and not stderr:
                rejections = reject_171_commands(command, paths, payloads, args.asset_root, samples, directory)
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
    movement = {n: compare_movement(groups, refs[n]) for n in ('movement-route-01', 'movement-route-02')}
    previous = {n: baseline.compare_interaction(groups[:150], refs[n], projectile)
                for n in ('projectile-hit-01', 'projectile-hit-02')}
    earlier_hitlag = {n: first.compare_hitlag(groups[:160], refs[n])
                     for n in ('movement-route-01', 'movement-route-02')}
    stage = next((row['stage_internal'] for row in startup if 'integrated_course_ready' in row), None)
    stage_comparison = first.differences({'stage': stage}, {'stage': int(samples[0]['gameplay']['stage'], 16)})
    comparisons = [*core.values(), *geometry.values(), *events.values(), *movement.values(),
                   *previous.values(), *earlier_hitlag.values()]
    divergences = [v['first_divergence'] for v in comparisons if v['first_divergence'] is not None]
    matched = len(groups) == HORIZON and not errors and not divergences and not stage_comparison
    passed = (matched and exit_code == 0 and not stderr and provenance is not None and
              not provenance['stale_sources'] and provenance['link_exit_code'] == 0 and
              len(rejections) == 21 and all(row['rejected'] for row in rejections.values()))
    note = ROOT/'research/target-test/local/native-root-audits/fighter-hit160-next171-independent-review-20260928T214229Z.json'
    report = {'schema': 'native-fighter-hit171-validation-v1',
              'checkpoint': 'original retained route through second fighter hit and L-cancel landing',
              'passed': passed,
              'status': 'passed' if passed else 'diagnostic_complete' if args.candidate and matched else 'incomplete_or_diverged',
              'required_ticks': HORIZON,
              'reference_first_projectile_target_tick': 150,
              'reference_fighter_target_ticks': [157, 168], 'reference_landing_tick': 170,
              'calibrated_initial_seed': SEED,
              'runtime': {'executable': str(args.executable) if not args.candidate else None,
                          'candidate': str(args.candidate) if args.candidate else None,
                          'exit_code': exit_code, 'stderr': stderr,
                          'stdout_sha256': hashlib.sha256(stdout.encode()).hexdigest(),
                          'completed_tick_groups': sum(len(g) == len(baseline.GROUP_KEYS) for g in groups),
                          'available_tick_states': len(groups), 'parse_errors': errors},
              'first_divergence': min(divergences, key=lambda v: v['tick']) if divergences else None,
              'controller_records': records, 'controller_sha256': hashlib.sha256(timeline).hexdigest(),
              'reference_comparisons': core, 'geometry_comparisons': geometry,
              'fighter_collision_comparisons': events, 'movement_comparisons': movement,
              'first_target_regressions': previous, 'first_hitlag_regressions': earlier_hitlag,
              'stage_comparison': stage_comparison, 'references': manifest,
              'build': provenance, 'assets': assets, 'packages': packages,
              'decoder_sha256': decoder_provenance(), 'primary_flag_original_dol_proof': flag_proof,
              'decoder_evidence': {
                  'hit_flag_contract_sha256': baseline.digest(ROOT/'research/target-test/experiments/hit-flag-contract-v1.json'),
                  'original_dol_sha1': hashlib.sha1((ROOT/'orig/GALE01/sys/main.dol').read_bytes()).hexdigest(),
                  'selected_capsule_original_dol_proof': selection_proof},
              'semantic_source_sha256': {name: baseline.digest(ROOT/name) for name in
                                        ('src/melee/ft/ftaction.c', 'src/melee/ft/ftcoll.c',
                                         'src/melee/ft/ftcommon.c', 'src/melee/ft/ftanim.c',
                                         'src/melee/ft/kinds/ftCommon/ftCo_LandingAir.c',
                                         'src/melee/ft/kinds/ftCommon/ftCo_Landing.c',
                                         'src/melee/it/itcoll.c', 'src/melee/it/item.c',
                                         'src/melee/lb/lbcollision.c', 'src/melee/lb/types.h')},
              'source_contracts': {
                  'successful_damage_append': ['it_802703E8', 'ftColl_80076808', 'lbColl_80008688', 'it_8026F9AC'],
                  'contact_storage': ['lbColl_8000805C', 'lbColl_80006E58', 'lbColl_8000ACFC',
                                      'ftAction_8007121C', 'ftColl_800768A0'],
                  'landing_rate': ['ftCo_LandingAir_EnterWithLag', 'ftCo_LandingAir_EnterWithMsidLag',
                                   'ftAnim_SetAnimRate'],
                  'landing_rate_inputs': {'duration_bits': '41f00000', 'lag_bits': '41700000',
                                          'divisor_bits': '40000000', 'truncated_lag': 7,
                                          'separate_add_then_divide_result_bits': '4089999a'},
                  'successful_bridge_limits': 'Retained pre-victim-insertion hit0 geometry and original pending accumulation are source-linked to native F9AC; no direct guest F9AC snapshot.',
              },
              'corruption_rejections': rejections,
              'transitions': [row for row in diagnostics if 'motion_transition' in row],
              'boundary_states': {str(tick): groups[tick-1][0] for tick in
                                  (150, 156, 157, 158, 159, 160, 162, 163, 166, 167, 168, 169, 170, 171)
                                  if tick <= len(groups)},
              'last_available_state': groups[-1][0] if groups else None,
              'command': f'{args.executable} STARTUP 171 --integrated-fighter-hit171-probe --controller-timeline=CONTROLLER --status-package=STATUS --effect-package=EFFECT --seed={SEED}',
              'independent_next171_note': {'path': str(note.relative_to(ROOT)), 'sha256': baseline.digest(note)},
              'limits': ['Candidate-only comparison cannot establish a runtime pass; fresh171 runtime, source provenance and all corruption guards are required.',
                         'All four core references compare each tick1..171 with float bits, exact input80, counters0/8, live targets, timing and shared RNG; display counter4 is excluded.',
                         'All88 retained generic geometry boundaries1,85..171 compare initialized fields strictly; no geometry observation is invented for2..84. Both old projectile references retain606 comparisons each.',
                         'Active primary capsules retain F00FEDE0 initialized flags, all24 victim identities/timers and every initialized stored-contact bit. Inactive capsules expose only state; original clear162/166 preserves earlier initialized payload.',
                         'Command04 timing163/frame14 and167/frame18 is a source-contract bridge from retained clear/reactivation plus original script; CommandInfo/PC was not captured.',
                         'Original157 selected hit0 and168 selected hit1 are source/DOL-derived from captured contacts before lbColl_80008688 grouped insertion; the helper visits0/1 regardless winner. F9AC geometry/pending rely on the unchanged winning-pointer/no-geometry-write contract, not a direct retained guest F9AC snapshot.',
                         'At168 both stored contacts match original grouped insertion snapshots. At169 early rejection preserves those initialized bits; remembered/retired victim identities are resolved without stale dereferences.',
                         'Target hurt residual bone_index/flag padding and NULL victim timers are uninitialized; first-evaluated and stale initialized hurt positions stay strict.',
                         'DigitalR0x20 at169/170 releases171 through original input. All171 damage/hitlag/scale/rate/L-cancel fields compare paired movement refs;169 fully freezes,170 lands while hitlag1,171 releases at original rate4089999a.',
                         'No new Dolphin, broader actions, whole-course completion, audio/display fidelity or alternate-route oracle claim.']}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status': report['status'], 'completed_ticks': report['runtime']['completed_tick_groups'],
                      'first_divergence': report['first_divergence'], 'exit_code': exit_code,
                      'passed': passed, 'report': str(args.report)}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
