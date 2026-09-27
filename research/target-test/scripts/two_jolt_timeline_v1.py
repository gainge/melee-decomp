"""Verify successful standing specials from consumed inputs and item identities."""
import hashlib
import struct

from audit_gdb_inputs import BASE, require
from inspect_fighter_data import Archive
from make_two_jolt_movie_v1 import COUNT, SPECIAL_TICKS


def animation_metadata():
    root = BASE / 'local/extracted/files'
    core, motion = [(root / name).read_bytes() for name in ('PlPc.dat', 'PlPcAJ.dat')]
    require(hashlib.sha256(core).hexdigest() ==
            'b4683893f3face7492dfbb1141c0f17e8cb8a4cb9599657a4a997c462119f169', 'Original Pichu core differs')
    require(hashlib.sha256(motion).hexdigest() ==
            '62d4611039faba41fce2c938b9332d7a67b8c31ec24b91fa7901835ec198591d', 'Original Pichu motion differs')
    arc = Archive(core)
    table = arc.pointer(arc.public('ftDataPichu') + 12)
    slot = table + 295 * 24
    symbol = arc.string(arc.pointer(slot))
    require(symbol == 'PlyPichu5K_Share_ACTION_SpecialN_figatree', 'Wrong special animation')
    offset, size = arc.read(slot + 4, 'II')
    segment = motion[offset:offset + size]
    anim = Archive(segment)
    kind, flags, frames = anim.read(anim.public(symbol), 'IIf')
    require((kind, flags, frames) == (1, 0, 58.0), 'Special animation metadata differs')
    return {'submotion': 295, 'symbol': symbol, 'container_offset': offset,
            'segment_size': size, 'declared_frames': frames,
            'segment_sha256': hashlib.sha256(segment).hexdigest(),
            'asset_sha256': {name: hashlib.sha256(data).hexdigest()
                             for name, data in zip(('PlPc.dat', 'PlPcAJ.dat'), (core, motion))}}


def timeline(raw):
    rows = raw['samples']
    require(len(rows) == COUNT and raw['terminal_trigger'] is None, 'Incomplete surviving horizon')
    actions = [int(r['gameplay']['fighter']['action'], 16) for r in rows]
    require(all(a not in (20, 21) for a in actions[176:]), 'Dash/run in standing suffix')
    for tick, row in enumerate(rows[176:], 177):
        expected = (512 if tick in SPECIAL_TICKS else 0).to_bytes(2, 'big') + bytes(9)
        require(bytes.fromhex(row['raw'])[:11] == expected, 'Wrong standing suffix input')
        for name in ('master', 'copy', 'game'):
            held, last, pressed, repeat, released = struct.unpack_from('>5I', bytes.fromhex(row[name]))
            if tick >= 178:
                previous = 512 if tick - 1 in SPECIAL_TICKS else 0
                button = 512 if tick in SPECIAL_TICKS else 0
                require((held, last, pressed, released) ==
                        (button, previous, button & ~previous, previous & ~button),
                        'Wrong special press/release edges')
    attempts = []
    for tick, end in zip(SPECIAL_TICKS, (SPECIAL_TICKS[1] - 1, COUNT)):
        require(actions[tick - 2] == 14 and actions[tick - 1] == 341,
                'Special must start from Wait')
        recovered = next((t for t in range(tick + 1, end + 1) if actions[t - 1] == 14), None)
        require(recovered is not None, 'Special did not recover before next action/horizon')
        require(all(a == 341 for a in actions[tick - 1:recovered - 1]),
                'Special interrupted before recovery')
        attempts.append({'press_tick': tick, 'before_action': 14, 'after_action': 341,
                         'first_wait_tick': recovered})
    births = []
    for point in raw['lifecycle_points']:
        if point['kind'] != 'item_identity_initialized':
            continue
        subject = point['subject']
        data = bytes.fromhex(subject['item_header'])
        kind, serial = struct.unpack_from('>I', data, 16)[0], struct.unpack_from('>I', data, 28)[0]
        if kind == 91:
            births.append({'tick': int(point['counters'][:8], 16) + 1, 'kind': kind,
                           'serial': serial, 'item_pointer': subject['item_pointer'],
                           'gobj_pointer': subject['gobj_pointer'], 'event_index': point['index']})
    require(len(births) == 2 and len({b['serial'] for b in births}) == 2,
            'Expected two distinct Thunder Jolt births')
    geometry = {p['tick']: p for p in raw['geometry_points']}
    for attempt, birth in zip(attempts, births):
        require(attempt['press_tick'] <= birth['tick'] < attempt['first_wait_tick'],
                'Jolt birth outside its special')
        require(any(it['item_pointer'] == birth['item_pointer'] and
                    it['item_header'][32:40] == '0000005b' and
                    int(it['item_header'][56:64], 16) == birth['serial']
                    for it in geometry[birth['tick']]['items']), 'Birth missing from live item snapshot')
    identities = {birth['serial']: birth for birth in births}
    retirements = []
    for point in raw['lifecycle_points']:
        if point['kind'] != 'item_userdata_free':
            continue
        subject = point['subject']
        serial = int(subject['item_header'][56:64], 16)
        if serial not in identities:
            continue
        birth = identities[serial]
        require(subject['item_header'][32:40] == '0000005b' and
                subject['item_pointer'] == birth['item_pointer'] and
                subject['gobj_pointer'] == birth['gobj_pointer'], 'Retired jolt identity changed')
        retirements.append({'tick': int(point['counters'][:8], 16) + 1, 'serial': serial,
                            'event_index': point['index']})
    overlap = [tick for tick, point in geometry.items()
               if identities.keys() <= {int(it['item_header'][56:64], 16) for it in point['items']
                                        if it['item_header'][32:40] == '0000005b'}]
    require(overlap and overlap == list(range(overlap[0], overlap[-1] + 1)),
            'Expected a continuous interval with two live jolts')
    require([b['tick'] for b in raw['boundary_points']] == list(range(1, COUNT + 1)),
            'Incomplete survival boundaries')
    require(all(bytes.fromhex(b['stock_stats'])[6] != 0 for b in raw['boundary_points']),
            'Stock lost before horizon')
    positions = [struct.unpack('>3f', bytes.fromhex(r['gameplay']['fighter']['position']))
                 for r in rows[176:]]
    return {'attempts': attempts, 'jolt_births': births, 'survived_through_tick': COUNT,
            'jolt_userdata_retirements': retirements,
            'two_live_jolt_ticks': [overlap[0], overlap[-1]], 'two_live_jolt_snapshots': len(overlap),
            'suffix_y_range': [min(p[1] for p in positions), max(p[1] for p in positions)],
            'final_position': list(positions[-1]), 'final_action': actions[-1],
            'remaining_targets': int(rows[-1]['gameplay']['targets'][4:], 16)}
