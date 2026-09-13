#!/usr/bin/env python3
"""Audit original-DOL initial Pichu boundaries; no full reference qualification."""
import argparse
import json
import math
import struct
from pathlib import Path
from audit_gdb_inputs import BASE, digest, require
from audit_css_probe import pointer


def audit(path):
    result = json.loads((path / 'result.json').read_text())
    require(result['status'] == 'pichu_initialization_capture_pass' and result['runtime_closed'], 'No closed passing initialization')
    require(digest(path / 'input.dtm') == result['movie_sha256'], 'Movie changed')
    events = json.loads((path / 'rsp-events.json').read_text())
    require(len(events) % 2 == 0, 'Unpaired packets')
    pairs = []
    for request, response in zip(events[::2], events[1::2]):
        require(request['direction'] == 'send' and response['direction'] == 'receive', 'Packet order')
        require(not request['body'].startswith(('M', 'P', 'G', 'X')) and request['body'] != 's', 'Guest write or unexpected single step')
        pairs.append((request['body'], response['body'].lower()))
    starts = [i for i, (q, v) in enumerate(pairs) if q == 'm801a4ff0,4']
    rows = result['samples']
    require(len(starts) == len(rows) >= 2, 'Boundary/sample count')
    decoded = []
    previous = None
    for i, (start, row) in enumerate(zip(starts, rows)):
        chunk = pairs[start:starts[i + 1] if i + 1 < len(starts) else len(pairs)]
        values = {}
        for q, v in chunk:
            values.setdefault(q, []).append(v)
        def reads(address, length):
            return values.get('m' + format(address, 'x') + ',' + format(length, 'x'), [])
        require(reads(0x801A4FF0, 4) == ['481d924d'], 'Wrong boundary opcode')
        for address, length, key in [(0x80479D30, 6, 'route'), (0x80479D58, 12, 'counters'),
            (0x80453080, 16, 'player'), (0x8049E750, 4, 'stage'), (0x8049ED9A, 4, 'targets'), (0x8046B6A0, 48, 'match')]:
            require(reads(address, length) == [row[key]], 'Payload mismatch: ' + key)
        route = bytes.fromhex(row['route'])
        player = bytes.fromhex(row['player'])
        require(route[0] == 15 and route[3] == 1, 'Not Target Test gameplay')
        require(int.from_bytes(player[4:8], 'big') == 24 and player[12] <= 1, 'Wrong Pichu player/transform')
        require(row['stage'] == '00000038' and row['targets'] == '000a000a', 'Wrong course/target counts')
        gobj_hex, = reads(0x80453130 + 4 * player[12], 4)
        gobj = pointer(gobj_hex, 0x38)
        fighter_hex, = reads(gobj + 44, 4)
        fighter = pointer(fighter_hex, 0x23EC)
        require(reads(fighter, 4) == [gobj_hex], 'Wrong fighter backlink')
        require(reads(fighter + 4, 4) == ['00000017', '00000017'], 'Wrong fighter kind')
        for offset, length, key in [(4, 4, 'kind'), (16, 4, 'action'), (176, 12, 'position'), (128, 12, 'velocity'), (2196, 4, 'animation'), (1562, 1, 'controller')]:
            require(reads(fighter + offset, length)[-1:] == [row['fighter'][key]], 'Fighter payload mismatch: ' + key)
        require(row['fighter']['controller'] == '00', 'Unexpected fighter controller')
        rng_hex, = reads(0x804D5F94, 4)
        rng = pointer(rng_hex, 4)
        require(reads(rng, 4) == [row['rng']], 'Wrong RNG payload')
        counters = struct.unpack('>III', bytes.fromhex(row['counters']))
        if previous is not None:
            require(counters[2] == (previous + 1) % (1 << 32), 'Nonconsecutive completed boundaries')
        previous = counters[2]
        pos = struct.unpack('>fff', bytes.fromhex(row['fighter']['position']))
        velocity = struct.unpack('>fff', bytes.fromhex(row['fighter']['velocity']))
        anim, = struct.unpack('>f', bytes.fromhex(row['fighter']['animation']))
        require(all(math.isfinite(x) for x in (*pos, *velocity, anim)), 'Nonfinite fighter value')
        match = bytes.fromhex(row['match'])
        decoded.append({'counters': counters, 'player_state': int.from_bytes(player[:4], 'big'),
                        'gobj': gobj_hex, 'fighter': fighter_hex, 'rng_pointer': rng_hex, 'position': pos, 'velocity': velocity,
                        'action': int(row['fighter']['action'], 16), 'animation': anim,
                        'phase': match[0], 'outcome': match[8], 'match_frames': int.from_bytes(match[36:40], 'big')})
    return result, decoded


def comparable(result):
    # Wall-clock capture timestamps are observer metadata, not guest state.
    return [{k: v for k, v in row.items() if k != 'captured_utc'} for row in result['samples']]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trials', nargs='+')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = {'status': 'initial_pichu_boundaries_audited', 'runs': {}, 'evidence_sha256': {},
              'limits': ['Initial boundaries only; input consumption not sampled here',
                         'No restore, observer nonperturbation, cross-core parity or throughput qualification',
                         'GObj classifier and fighter player-id not sampled by this candidate']}
    runs = []
    for name in args.trials:
        require(Path(name).name == name, 'Trial must be a basename')
        path = BASE / 'local/gdb-r21' / name
        result, decoded = audit(path)
        runs.append(result)
        report['runs'][name] = {'result': result, 'decoded': decoded}
        for file in [path / 'result.json', path / 'rsp-events.json', path / 'input.dtm']:
            report['evidence_sha256'][str(file.relative_to(BASE))] = digest(file)
        print(name, json.dumps(decoded))
    if len(runs) > 1:
        baseline = next(iter(report['runs'].values()))['decoded']
        report['all_recorded_guest_fields_equal'] = all(comparable(r) == comparable(runs[0]) for r in runs[1:]) and all(r['decoded'] == baseline for r in report['runs'].values())
        fields = ['cpu_core', 'cpu_thread', 'fixed_rtc', 'advance_mode', 'initial_save_sha256', 'dolphin_sha256', 'script_sha256']
        require(all(all(r[k] == runs[0][k] for k in fields) for r in runs[1:]), 'Different comparison configuration')
        print('All captured guest fields, including pointer evidence, equal:', report['all_recorded_guest_fields_equal'])
        report['comparison_exclusions'] = ['captured_utc (host wall-clock metadata only)']
        require(len({r['movie_sha256'] for r in runs}) == 1, 'Different movies')
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
