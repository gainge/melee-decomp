#!/usr/bin/env python3
"""Verify the real controller route through its first projectile target hit.

Writes a failure report before returning nonzero, including partial WIP output.
The calibrated startup seed is fixture qualification, not menu/profile parity.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from prepare_effect import convert_effect
from prepare_assets import Archive
from prepare_status import convert_status
from prepare_wait import convert_wait

ROOT = Path(__file__).resolve().parents[3]
PINS = {
    'projectile-hit-01': '5ebb23649e77c8a4ef243a484259c73c9599ca16e497b6e317ce3d0a979de600',
    'projectile-hit-02': '92ce014bb5d8d8a3be0ed5561fe0537148e585ada563fcc18c1da2a3bb179f4f',
    'movement-route-01': '9fa45b99a7bf839a83e15451edee5c3b10720154ca7c2e204e3ba9870048c4a8',
    'movement-route-02': '07590e2fe4e0c9ae4ff535a56cae9b28ef9e1eb77802d9eae10ffd8f74ed32b1',
}
GROUP_KEYS = ('integrated_tick', 'intro_control', 'scene_counters',
              'startup_status', 'course_tick', 'proc_order', 'motion_state',
              'landing_effect')
SEED = 749031168


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def bits(value):
    values = value if isinstance(value, list) else [value]
    return struct.pack('>' + 'f' * len(values), *values).hex()


def integer(raw, offset, size=4, signed=False):
    return int.from_bytes(bytes.fromhex(raw)[offset:offset+size], 'big',
                          signed=signed)


def cut(raw, offset, size=4):
    return raw[2*offset:2*(offset+size)]


def references():
    results, manifest = {}, []
    for name, pin in PINS.items():
        path = ROOT/'research/target-test/local/gdb-r21'/name/'result.json'
        if digest(path) != pin:
            raise ValueError(f'reference hash changed: {path}')
        data = load(path)
        if not data['runtime_closed'] or len(data['samples']) != 446:
            raise ValueError(f'reference capture incomplete: {path}')
        results[name] = data
        manifest.append({'path': str(path.relative_to(ROOT)), 'sha256': pin})
    common = results['projectile-hit-01']['samples']
    hit_ticks = []
    previous = integer(common[0]['gameplay']['targets'], 2, 2)
    for sample in common:
        remaining = integer(sample['gameplay']['targets'], 2, 2)
        if remaining != previous:
            hit_ticks.append(sample['scene_after'])
        previous = remaining
    horizon = hit_ticks[0]
    if horizon != 150 or [s['scene_after'] for s in common[:horizon]] != list(range(1, horizon+1)):
        raise ValueError('first-target capture alignment changed')
    for name, data in results.items():
        if data['samples'][:horizon] != common[:horizon]:
            raise ValueError(f'reference route prefix differs: {name}')
    # Reuse the independently audited causal decoder, including containing-array
    # bindings and the original caller contract; pointer values never enter native
    # comparisons. Full raw captures remain authoritative.
    sys.path.insert(0, str(ROOT/'research/target-test/scripts'))
    from projectile_hit_model_v1 import view
    causal = [view(results[name]) for name in ('projectile-hit-01', 'projectile-hit-02')]
    if causal[0] != causal[1]:
        raise ValueError('paired projectile causal evidence differs')
    return results, manifest, horizon, causal[0]


def controller(samples):
    """Read normalized human pad values at the retained scene OnFrame boundary."""
    records, previous = [], None
    for sample in samples:
        raw = bytes.fromhex(sample['game'])
        buttons = int.from_bytes(raw[:4], 'big') & 0xf00  # A/B/X/Y, source conditions directions.
        axes = struct.unpack_from('>6f', raw, 32)
        value = (buttons, axes)
        if value != previous:
            records.append((sample['scene_after'], 0, buttons, *axes))
        previous = value
    payload = b'BTTINP1\0' + struct.pack('<I', len(records))
    payload += b''.join(struct.pack('<3I6f', *row) for row in records)
    return payload, records


def parse_stdout(stdout):
    rows, errors = [], []
    for n, line in enumerate(stdout.splitlines(), 1):
        try:
            # %.9g serializes IEEE negative zero as -0. Keep its sign even
            # though the JSON token has integer spelling.
            row = json.loads(line, parse_int=lambda token: -0.0 if token == '-0' else int(token))
            if not isinstance(row, dict):
                raise ValueError('record is not an object')
            rows.append(row)
        except (ValueError, json.JSONDecodeError) as error:
            errors.append({'line': n, 'error': str(error), 'text': line[:200]})
    groups, diagnostics, startup, group = [], [], [], None
    for row in rows:
        if 'integrated_tick' in row:
            if group is not None:
                groups.append(group)
            group = [row]
        elif group is not None and len(group) < len(GROUP_KEYS) and GROUP_KEYS[len(group)] in row:
            group.append(row)
        elif group is None:
            startup.append(row)
        else:
            diagnostics.append(row)
    if group is not None:
        groups.append(group)
    for n, group in enumerate(groups, 1):
        if group[0]['integrated_tick'] != n:
            errors.append({'tick': n, 'error': 'nonsequential tick', 'actual': group[0]['integrated_tick']})
        if len(group) != len(GROUP_KEYS):
            errors.append({'tick': n, 'error': 'incomplete tick group', 'rows': len(group)})
    return startup, groups, diagnostics, errors


def reference_core(sample):
    game = sample['gameplay']
    fighter, match = game['fighter'], bytes.fromhex(game['match'])
    finish = struct.unpack('>3I', bytes.fromhex(sample['finish']))
    return {
        'position': fighter['position'], 'velocity': fighter['velocity'],
        'animation': fighter['animation'], 'action': int(fighter['action'], 16),
        'kind': int(fighter['kind'], 16),
        'stage': int(game['stage'], 16),
        'rng': int(sample['rng'], 16), 'input80': game['control']['input'],
        'input_disabled': bool(bytes.fromhex(game['control']['flags'])[5] & 8),
        'hud': bool(match[5]), 'phase': match[0], 'outcome': match[8],
        'match_frames': int.from_bytes(match[36:40], 'big'),
        'timer_seconds': int.from_bytes(match[40:44], 'big'),
        'timer_subframes': int.from_bytes(match[44:46], 'big'),
        'counters0_8': [finish[0], finish[2]],
        'targets': list(struct.unpack('>2H', bytes.fromhex(game['targets']))),
    }


def native_core(group):
    state = group[0]
    fields = {'position': bits(state['position']), 'velocity': bits(state['self_velocity']),
              'animation': bits(state['anim_frame']), 'action': state['motion_id'],
              'rng': state['rng_seed'], 'kind': state.get('kind', '<missing>'),
              'stage': state.get('stage', '<missing>')}
    for key, name in (('input_disabled', 'input_disabled'), ('hud', 'hud_enabled'),
                      ('phase', 'scene_phase'), ('outcome', 'match_outcome'),
                      ('match_frames', 'scene_frames'), ('timer_seconds', 'timer_seconds'),
                      ('timer_subframes', 'timer_subframes')):
        fields[key] = state[name]
    if len(group) >= 2:
        fields['input80'] = group[1]['input_bytes']
    if len(group) >= 3:
        fields['counters0_8'] = [group[2]['scene_counters'][i] for i in (0, 2)]
    if len(group) >= 5:
        fields['targets'] = [group[4]['target_count'], group[4]['remaining_target_count']]
    return fields


def differences(actual, expected):
    return {key: {'native': actual.get(key, '<missing>'), 'reference': value}
            for key, value in expected.items() if actual.get(key, '<missing>') != value}


def compare_core(groups, samples, horizon):
    first, by_field, equal = None, {}, 0
    for n in range(1, horizon+1):
        expected = reference_core(samples[n-1])
        actual = native_core(groups[n-1]) if n <= len(groups) else {}
        mismatch = differences(actual, expected)
        if mismatch:
            if first is None:
                first = {'tick': n, 'fields': mismatch}
            for key, value in mismatch.items():
                by_field.setdefault(key, {'tick': n, **value})
        elif len(groups[n-1]) == len(GROUP_KEYS):
            equal += 1
    prefix = (first['tick']-1) if first else horizon
    prefix = min(prefix, next((i for i, group in enumerate(groups) if len(group) != len(GROUP_KEYS)), len(groups)))
    return {'required_ticks': horizon, 'equal_complete_ticks': equal, 'equal_prefix_ticks': prefix,
            'first_divergence': first, 'first_divergence_by_field': by_field,
            'fields': list(reference_core(samples[0]))}


def item_fields(item, owner):
    raw = item['data']
    result = {
        'kind': integer(raw, 16), 'creation_serial': integer(raw, 28),
        'motion': integer(raw, 0x24, signed=True),
        'position': cut(raw, 0x4c, 12), 'self_velocity': cut(raw, 0x40, 12),
        'life': cut(raw, 0xd44), 'owner_player0': cut(raw, 0x518) == owner,
        'damage_total': integer(raw, 0xc9c, signed=True),
        'damage_pending': integer(raw, 0xca0, signed=True),
    }
    for index in range(4):
        hit = cut(raw, 0x5d4+0x13c*index, 0x138)
        if not integer(hit, 0):
            continue
        prefix = f'hit{index}.'
        result.update({prefix+'state': integer(hit, 0), prefix+'damage': cut(hit, 12),
                       prefix+'scale': cut(hit, 28),
                       prefix+'initialized_flags': integer(hit, 64)&0xffffffe0,
                       prefix+'position': cut(hit, 76, 12), prefix+'previous_position': cut(hit, 88, 12),
                       prefix+'hurt_coll_position': cut(hit, 100, 12),
                       prefix+'collision_distance': cut(hit, 112),
                       prefix+'victim_counts': [integer(hit, 68, 1), integer(hit, 69, 1)]})
        # NULL entries' x4 bytes are uninitialized in the retained reference.
        # Check all victim identities; check x4 only when the entry is live.
        for name, offset in (('victims_1', 116), ('victims_2', 212)):
            victims = []
            for i in range(12):
                pointer = cut(hit, offset+8*i)
                if pointer != '00000000':
                    raise ValueError('boundary fixture gained a live hit victim; extend its identity binding')
                victims.append(None)
            result[prefix+name] = victims
    result['active_hit_indices'] = [i for i in range(4) if integer(raw, 0x5d4+0x13c*i)]
    for index in range(integer(raw, 0xac8, 1)):
        hurt = cut(raw, 0xacc+68*index, 68)
        prefix = f'hurt{index}.'
        result.update({prefix+'state': integer(hurt, 0),
                       prefix+'a_offset': cut(hurt, 4, 12), prefix+'b_offset': cut(hurt, 16, 12),
                       prefix+'scale': cut(hurt, 28), prefix+'a_position': cut(hurt, 40, 12),
                       prefix+'b_position': cut(hurt, 52, 12),
                       prefix+'skip_update_pos': bool(integer(hurt, 36, 1)&0x80),
                       prefix+'root_alias': cut(hurt, 32) == item['root_pointer']})
        # it_8027163C resolves descriptor bone_id into hurt->bone and assigns
        # state/offsets/scale; it never initializes HurtCapsule.bone_idx.
        # The supported item collision routines use the bone pointer/geometry.
    result['hurt_indices'] = list(range(integer(raw, 0xac8, 1)))
    return result


def native_item_fields(item):
    floats = ('position', 'self_velocity', 'life')
    fields = {key: bits(item[key]) if key in floats else item[key]
              for key in ('kind', 'creation_serial', 'motion', 'position', 'self_velocity',
                          'life', 'owner_player0', 'damage_total', 'damage_pending') if key in item}
    hits = item.get('hitboxes', [])
    fields['active_hit_indices'] = [h['index'] for h in hits if h['state']]
    for hit in hits:
        if not hit['state']:
            continue
        for key in ('state', 'damage', 'scale', 'position', 'previous_position', 'hurt_coll_position', 'collision_distance',
                    'victim_counts', 'victims_1', 'victims_2'):
            if key in hit:
                fields[f'hit{hit["index"]}.{key}'] = bits(hit[key]) if key in (
                    'damage', 'scale', 'position', 'previous_position', 'hurt_coll_position', 'collision_distance') else hit[key]
        if 'flags' in hit:
            fields[f'hit{hit["index"]}.initialized_flags'] = int(hit['flags'], 16)&0xffffffe0
    hurts = item.get('hurtboxes', [])
    fields['hurt_indices'] = [h['index'] for h in hurts]
    for hurt in hurts:
        for key in ('state', 'a_offset', 'b_offset', 'scale', 'a_position', 'b_position',
                    'skip_update_pos', 'root_alias'):
            if key in hurt:
                fields[f'hurt{hurt["index"]}.{key}'] = bits(hurt[key]) if key in (
                    'a_offset', 'b_offset', 'scale', 'a_position', 'b_position') else hurt[key]
    return fields


def compare_interaction(groups, reference, causal):
    first, boundaries, contact_qualification, field_count = None, [], [], 0

    def check(tick, subject, actual, expected):
        nonlocal first, field_count
        mismatch = differences(actual, expected)
        field_count += len(expected)
        if mismatch and first is None:
            first = {'tick': tick, 'subject': subject, 'fields': mismatch}
        return not mismatch

    geometry = next(p for p in reference['geometry_points'] if p['tick'] == 148)
    slots = {geometry['stage_target_slots'][8*i:8*i+8]: 199+i for i in range(21)}
    for boundary in reference['projectile_boundaries']:
        tick = boundary['tick']
        course = groups[tick-1][4] if tick <= len(groups) and len(groups[tick-1]) >= 5 else {}
        guest_items = {(integer(i['data'], 16), integer(i['data'], 28)): i for i in boundary['items']}
        if (91, 10) in guest_items:
            # lbColl_80006E58 writes contact and overlap even when its final
            # narrowphase returns false. This captured target199 pair passes
            # every early AABB rejection; its negative margins at148/149 are
            # initialized stored results and remain strict comparisons.
            projectile, target = guest_items[(91, 10)], guest_items[(209, 0)]
            hit = bytes.fromhex(cut(projectile['data'], 0x5d4, 0x138))
            hurt = bytes.fromhex(cut(target['data'], 0xacc, 68))
            start, end = struct.unpack_from('>3f', hit, 88), struct.unpack_from('>3f', hit, 76)
            a, b = struct.unpack_from('>3f', hurt, 40), struct.unpack_from('>3f', hurt, 52)
            radius = struct.unpack_from('>f', hurt, 28)[0]*3 + struct.unpack_from('>f', hit, 28)[0]
            if any(min(start[i], end[i])-radius > max(a[i], b[i]) or
                   max(start[i], end[i])+radius < min(a[i], b[i]) for i in range(3)):
                raise ValueError('stored contact initialization qualification changed')
            contact_qualification.append({'tick': tick, 'target_slot': 199,
                                          'source': 'lbColl_80006E58 writes outputs before final overlap rejection',
                                          'expanded_radius': radius, 'early_AABB_reject': False})
        native_items = {(i['kind'], i['creation_serial']): i for i in course.get('items', [])}
        expected_ids = [list(i) for i in sorted(guest_items)]
        equality = check(tick, 'live Item inventory',
                         {'identities': [list(i) for i in sorted(native_items)],
                          'unique_count': len(course.get('items', []))},
                         {'identities': expected_ids, 'unique_count': len(guest_items)})
        owner = reference['samples'][tick-1]['gameplay']['gobj_pointer']
        target_fields = {}
        for identity, guest in guest_items.items():
            expected = item_fields(guest, owner)
            actual = native_item_fields(native_items[identity]) if identity in native_items else {}
            equality &= check(tick, f'Item kind{identity[0]} serial{identity[1]}', actual, expected)
            if identity[0] == 209:
                slot = slots[cut(guest['data'], 0xdd4)]
                target_fields[slot] = cut(guest['data'], 0x4c, 12)
        native_targets = {t['slot']: bits(t['position']) for t in course.get('targets', [])}
        equality &= check(tick, 'live target slots/positions',
                          {'targets': native_targets}, {'targets': target_fields})
        boundaries.append({'tick': tick, 'reference_item_identities': expected_ids,
                           'reference_target_slots': sorted(target_fields), 'equal': equality})
    expected_hits = causal['hits']
    collisions, missing = [], []
    for tick in range(1, 151):
        course = groups[tick-1][4] if tick <= len(groups) and len(groups[tick-1]) >= 5 else {}
        if 'collisions' not in course:
            missing.append(tick)
        else:
            collisions.extend({'tick': tick, **row} for row in course['collisions'])
    expected = [{'tick': hit['tick'], 'projectile_serial': 10, 'target_serial': 0,
                 'target_slot': hit['target_slot'], 'hit_index': hit['hit_index'],
                 'hurt_index': hit['hurt_index'], 'damage': hit['damage_integer'],
                 'pending': hit['victim_damage_at_append']['pending'], 'owner_player0': True,
                 'damage_float_bits': hit['damage_float_bits'],
                 'position': hit['stored_hit_positions'][:24],
                 'previous_position': hit['stored_hit_positions'][24:48],
                 'hurt_coll_position': hit['stored_hit_positions'][48:72],
                 'collision_distance': hit['stored_collision_distance']}
                for hit in expected_hits]
    for event in collisions:
        if 'damage' in event:
            event['damage_float_bits'] = bits(event['damage'])
        for key in ('position', 'previous_position', 'hurt_coll_position', 'collision_distance'):
            if key in event:
                event[key] = bits(event[key])
    selected = [{key: event.get(key, '<missing>') for key in expected[0]} for event in collisions]
    check(150, 'original damage-log appends',
          {'collisions': selected, 'unobserved_ticks': missing},
          {'collisions': expected, 'unobserved_ticks': []})
    return {'retained_boundary_comparisons': boundaries, 'checked_field_count': field_count,
            'stored_contact_qualification': contact_qualification,
            'native_collision_events': collisions, 'reference_collision_events': expected,
            'first_divergence': first,
            'scope': 'live Item identities/core fields, active hit0 geometry/damage/initialized flags/victim identities and declared target hurt0 geometry at148–150; original pending-damage append, hit geometry and stable victim stage slot at150'}


def source_provenance(executable):
    path = executable.parent/'build-report.json'
    report = load(path)
    stale = [name for name, pin in report['source_sha256'].items()
             if not (ROOT/name).is_file() or digest(ROOT/name) != pin]
    return {'report': str(path), 'sha256': digest(path), 'compiler': report['compiler'],
            'sanitized': report['sanitized'], 'stale_sources': stale,
            'executable_sha256': digest(executable),
            'link_exit_code': report['scene_probe_link']['returncode'],
            'verifier_sha256': digest(Path(__file__))}


def reject_corruptions(command, paths, payloads, asset_root):
    """Exercise new pointer/script/bank guards before unsafe host decoding."""
    pc = payloads[0].find(b'BTTPCD1\0') + 116
    pk = payloads[2].find(b'BTTFXPK1')
    if pc < 116 or pk < 0:
        raise ValueError('target package footer missing')
    mutations = [
        ('article_pointer', 0, pc+38308, b'\xff'*4, 'ground projectile Article identity changed'),
        ('projectile_model', 0, pc+38260, b'\xff'*4, 'unsupported PlPc ground projectile model graph'),
        ('projectile_script', 0, pc+15172, b'\0'*4, 'unsupported PlPc projectile hitbox command graph'),
        ('projectile_effect_header', 2, pk, b'BADFXPK1', 'invalid projectile effect package header'),
        ('projectile_effect_bank', 2, pk+12+128, b'\0'*4, 'unsupported projectile effect roots/bank'),
        ('projectile_effect_script', 2, pk+12+184+60, b'\0', 'unsupported projectile particle script'),
    ]
    common_effect = Archive((asset_root/'EfCoData.dat').read_bytes())
    particle_bank = common_effect.pointer(0)
    electric = particle_bank + common_effect.read(particle_bank+12+12*4, 'I')[0]
    mutations.extend([
        ('electric_hit_descriptor', 2, 12+electric+2, b'\xff'*2,
         'unsupported electric hit effect descriptor'),
        ('electric_hit_script', 2, 12+electric+60, b'\0',
         'unsupported electric hit particle script'),
    ])
    for child in (13, 478):
        descriptor = particle_bank + common_effect.read(particle_bank+12+child*4, 'I')[0]
        mutations.append((f'target_particle_child{child}_script', 2,
                          12+descriptor+60, b'\0',
                          'unsupported target particle script extent'))
        if child == 478:
            mutations.append(('target_particle_child478_texture_bounds', 2,
                              12+descriptor+2, b'\xff'*2,
                              'unsupported target particle descriptor header'))
    character = Archive((asset_root/'PlPc.dat').read_bytes())
    fighter_root = character.public('ftDataPichu')
    effect_bones = character.pointer(fighter_root+0x54)
    mutations.append(('effect_bone_bounds', 0, pc+effect_bones, struct.pack('>I', 46),
                      'invalid Pichu effect bone index'))
    motion_table = character.pointer(fighter_root+12)
    aj = (asset_root/'PlPcAJ.dat').read_bytes()
    aj_body = payloads[0].index(b'BTTMAJ1\0')+12
    for submotion, suffix in ((19, 'node_count'), (69, 'stream')):
        row = character.read(motion_table+submotion*24, '6I')
        animation = Archive(aj[row[1]:row[1]+row[2]])
        tree = animation.public(character.string(row[0]))
        if suffix == 'node_count':
            offset, value, message = animation.pointer(tree+12), b'\xff', 'invalid Pichu Fall node graph count'
        else:
            tracks = animation.pointer(tree+16)
            offset, value, message = animation.pointer(tracks+8), b'\0', 'unsupported animation opcode'
        mutations.append((f'motion{submotion}_{suffix}', 0, aj_body+row[1]+32+offset, value, message))
    results = {}
    for name, package, offset, value, message in mutations:
        damaged = bytearray(payloads[package])
        damaged[offset:offset+len(value)] = value
        paths[package].write_bytes(damaged)
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
        results[name] = {'exit_code': result.returncode, 'diagnostic': result.stderr.strip(),
                         'rejected': result.returncode == 2 and message in result.stderr}
        paths[package].write_bytes(payloads[package])
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--candidate', type=Path, help='Diagnose retained WIP stdout without executing it')
    parser.add_argument('--stderr', type=Path, help='Retained WIP stderr for --candidate')
    parser.add_argument('--stdout', type=Path, help='Keep full runtime stdout outside the concise report')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    refs, manifest, horizon, causal = references()
    samples = refs['projectile-hit-01']['samples'][:horizon]
    timeline, records = controller(samples)
    assets, packages, provenance, command, rejections = {}, {}, None, None, {}
    if args.candidate:
        stdout = args.candidate.read_text()
        stderr = args.stderr.read_text() if args.stderr else ''
        exit_code = None
    else:
        if not args.asset_root:
            parser.error('--asset-root is required for runtime verification')
        provenance = source_provenance(args.executable.resolve())
        with tempfile.TemporaryDirectory(prefix='btt-target-') as directory:
            directory = Path(directory)
            paths = [directory/name for name in ('startup.btt', 'status.btt', 'effect.btt')]
            payloads = (convert_wait(args.asset_root)[0], convert_status(args.asset_root)[0],
                        convert_effect(args.asset_root, target=True)[0])
            for path, payload in zip(paths, payloads):
                path.write_bytes(payload)
                packages[path.name] = hashlib.sha256(payload).hexdigest()
            pad = directory/'controller.btt'
            pad.write_bytes(timeline)
            command = [str(args.executable.resolve()), str(paths[0]), str(horizon),
                       '--integrated-target-probe', f'--controller-timeline={pad}',
                       f'--status-package={paths[1]}', f'--effect-package={paths[2]}', f'--seed={SEED}']
            result = subprocess.run(command, capture_output=True, text=True, timeout=60)
            stdout, stderr, exit_code = result.stdout, result.stderr, result.returncode
            if result.returncode == 0 and not result.stderr:
                rejections = reject_corruptions(command, paths, payloads, args.asset_root)
        for name in ('GrTPc.dat', 'ItCo.usd', 'TyDatai.usd', 'PdPm.dat', 'PlCo.dat',
                     'PlPc.dat', 'PlPcNr.dat', 'PlPcAJ.dat', 'IfAll.usd', 'EfCoData.dat', 'EfPkData.dat'):
            assets[name] = digest(args.asset_root/name)
    if args.stdout:
        args.stdout.parent.mkdir(parents=True, exist_ok=True)
        args.stdout.write_text(stdout)
    startup, groups, diagnostics, errors = parse_stdout(stdout)
    core = compare_core(groups, samples, horizon)
    interaction = compare_interaction(groups, refs['projectile-hit-01'], causal)
    stage = next((row['stage_internal'] for row in startup if 'integrated_course_ready' in row), None)
    stage_comparison = differences({'stage': stage}, {'stage': int(samples[0]['gameplay']['stage'], 16)})
    if any(sample['gameplay']['stage'] != samples[0]['gameplay']['stage'] for sample in samples):
        raise ValueError('reference stage changed inside fixture')
    passed = (exit_code == 0 and not stderr and not errors and len(groups) == horizon
              and core['first_divergence'] is None and interaction['first_divergence'] is None
              and not stage_comparison and provenance is not None and not provenance['stale_sources']
              and provenance['link_exit_code'] == 0 and len(rejections) == 14
              and all(row['rejected'] for row in rejections.values()))
    report = {
        'checkpoint': 'original integrated controller route through first Thunder Jolt target hit',
        'status': 'passed' if passed else 'incomplete_or_diverged',
        'required_ticks': horizon, 'reference_first_target_tick': horizon,
        'calibrated_initial_seed': SEED, 'controller_records': records,
        'controller_sha256': hashlib.sha256(timeline).hexdigest(),
        'runtime': {'executable': str(args.executable) if not args.candidate else None,
                    'candidate': str(args.candidate) if args.candidate else None,
                    'exit_code': exit_code, 'stderr': stderr,
                    'stdout_sha256': hashlib.sha256(stdout.encode()).hexdigest(),
                    'completed_tick_groups': sum(len(g) == 8 for g in groups),
                    'available_tick_states': len(groups), 'parse_errors': errors},
        'reference_comparison': core, 'stage_comparison': stage_comparison,
        'interaction_comparison': interaction,
        'references': manifest, 'build': provenance, 'assets': assets, 'packages': packages,
        'causal_decoder_sha256': {str(path.relative_to(ROOT)): digest(path) for path in
                                  (ROOT/'research/target-test/scripts'/name for name in (
                                      'projectile_hit_model_v1.py', 'audit_gdb_inputs.py',
                                      'audit_phase_items_v1.py', 'gameplay_phase_view_v1.py'))},
        'corruption_rejections': rejections,
        'transitions': [row for row in diagnostics if 'motion_transition' in row],
        'boundary_states': {str(n): groups[n-1][0] for n in (148, 149, 150) if n <= len(groups)},
        'last_available_state': groups[-1][0] if groups else None,
        'command': f'{args.executable} STARTUP 150 --integrated-target-probe --controller-timeline=CONTROLLER --status-package=STATUS --effect-package=EFFECT --seed={SEED}',
        'limits': ['Counters at offsets0 and8 are gameplay scheduling; offset4 is excluded display counter.',
                   'The four full retained route samples agree through150; item comparisons cover retained148–150 boundaries and the one original append, not complete Item serialization.',
                   'Active hit flags compare maskffffffe0 initialized by original it_802790C0; NULL victim entries exclude uninitialized timer words, and target hurt flags compare the initialized skip-update bit.',
                   'Mato HurtCapsule.bone_index is uninitialized by src/melee/it/itcoll.c:it_8027163C and unused by supported item collision; bone/root binding, offsets, scale and world positions remain strict.',
                   'The fixture ends AttackAirF at frame3, before its frame10 fighter hitbox command; it does not establish forward-air attack-hit support.',
                   'Calibrated startup seed does not establish menu/profile parity or a general search/throughput claim.'],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status': report['status'], 'completed_ticks': report['runtime']['completed_tick_groups'],
                      'first_divergence': core['first_divergence'],
                      'first_interaction_divergence': interaction['first_divergence'],
                      'exit_code': exit_code, 'report': str(args.report)}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
