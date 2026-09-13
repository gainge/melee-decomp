#!/usr/bin/env python3
"""Audit CSS readiness snapshots against source domains and RSP payloads."""
import argparse
import json
import math
import struct
from pathlib import Path
from audit_gdb_inputs import BASE, digest, require

SITES = {'first_readiness': ('80263250', '880db652'),
         'start_ready_test': ('80263264', '880db657'),
         'after_start_test': ('80263334', '80010034')}


def pointer(value, size):
    address = int(value, 16)
    require(0x80000000 <= address and address + size <= 0x81800000 and address % 4 == 0, 'Invalid CSS pointer')
    return address


def decode(row):
    flags = bytes.fromhex(row['flags'])
    cursor = bytes.fromhex(row['cursor'])
    model = bytes.fromhex(row['model'])
    doors = bytes.fromhex(row['doors'])
    require(len(flags) == 16 and len(cursor) == 20 and len(model) == 24 and len(doors) == 144, 'CSS payload size')
    require(row['route'] == '0f0f01000000', 'Not Target Test CSS')
    require(flags[9] == 1 and flags[4] < 4, 'Not one-player CSS/valid port')
    pointer(row['cursor_pointer'], 20)
    pointer(row['model_pointer'], 24)
    pointer(cursor[:4].hex(), 48)
    require(row['cursor_pointer'] == row['cursor_backlink'], 'Cursor backlink mismatch')
    for name in ('copy', 'master', 'game'):
        require(len(bytes.fromhex(row[name])) == 272, 'Input payload size')
    copy = bytes.fromhex(row['copy'])[68 * flags[4]:68 * (flags[4] + 1)]
    require(copy[65] == 0, 'Disconnected CSS controller')
    xy = struct.unpack_from('>ff', cursor, 12)
    require(all(math.isfinite(x) for x in xy), 'Nonfinite cursor coordinate')
    if row['label'] != 'after_start_test':
        expected_ready = int(cursor[5] != 1 and doors[14] < 25)
        require(flags[11] == expected_ready, 'Ready flag inconsistent with single-player cursor/selection')
        require(int(row['trigger_r7'], 16) == int.from_bytes(copy[8:12], 'big'), 'CSS trigger not sourced from selected copy buffer')
    if row['label'] == 'start_ready_test':
        require(flags[6] == 0 and int.from_bytes(copy[8:12], 'big') & 0x1000, 'Not eligible Start decision')
    return {'label': row['label'], 'css_tick': int.from_bytes(flags[:4], 'big'),
            'port': flags[4], 'cooldown': flags[6], 'pending': flags[10], 'ready': flags[11],
            'cursor_state': cursor[5], 'cursor_xy': xy, 'model_state': model[5],
            'selected_icon': doors[14], 'copy_held': int.from_bytes(copy[:4], 'big'),
            'copy_pressed': int.from_bytes(copy[8:12], 'big')}


def audit(path):
    result = json.loads((path / 'result.json').read_text())
    events = json.loads((path / 'rsp-events.json').read_text())
    require(result['runtime_closed'], 'Runtime still open')
    require(digest(path / 'input.dtm') == result['movie_sha256'], 'Movie identity mismatch')
    require(result['css_samples'], 'No CSS snapshots')
    require(not any(e['direction'] == 'send' and e['body'].startswith(('M', 'P', 'G', 'X')) for e in events), 'Guest write in trace')
    cursor = 0
    decoded = []
    for row in result['css_samples']:
        decoded.append(decode(row))
        pc, opcode = SITES[row['label']]
        require(row['pc'] == pc, 'Wrong CSS site')
        gobj = pointer(row['cursor'][:8], 48)
        expected = [('m' + pc + ',4', opcode), ('m80479d30,6', row['route']),
                    ('m80479d58,c', row['counters']), ('m804d6cec,10', row['flags']),
                    ('m804c20bc,110', row['copy']), ('m804c1fac,110', row['master']),
                    ('m804c21cc,110', row['game']), ('p7', row['trigger_r7']),
                    ('m803f0dfc,90', row['doors']), ('m804a0bc0,4', row['cursor_pointer']),
                    ('m' + row['cursor_pointer'] + ',14', row['cursor']),
                    ('m' + format(gobj + 44, 'x') + ',4', row['cursor_backlink']),
                    ('m804a0bd0,4', row['model_pointer']), ('m' + row['model_pointer'] + ',18', row['model'])]
        if 'pad_lib' in row:
            expected.insert(4, ('m804c1f78,34', row['pad_lib']))
        for query, reply in expected:
            while cursor < len(events) and events[cursor] != {'direction': 'send', 'body': query}:
                cursor += 1
            require(cursor + 1 < len(events), 'Missing CSS capture: ' + query)
            require(events[cursor + 1]['direction'] == 'receive' and events[cursor + 1]['body'].lower() == reply.lower(), 'CSS payload mismatch: ' + query)
            cursor += 2
    if result['status'] == 'css_start_decision_captured':
        require([d['label'] for d in decoded] == list(SITES), 'Missing CSS decision snapshots')
        before, after = decoded[-2:]
        require(before['css_tick'] == after['css_tick'], 'Start decision crossed tick')
        require(after['pending'] == before['ready'] and after['cooldown'] == (255 if before['ready'] else 0), 'Wrong Start acceptance outcome')
    return result, decoded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trials', nargs='+')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = {'status': 'css_snapshot_evidence_audited', 'runs': {}, 'evidence_sha256': {},
              'limits': ['CSS snapshots, not raw input consumption coverage or gameplay parity', 'No observer nonperturbation claim']}
    for name in args.trials:
        require(Path(name).name == name, 'Trial must be a basename')
        path = BASE / 'local/gdb-r21' / name
        result, decoded = audit(path)
        report['runs'][name] = {'result': result, 'decoded': decoded}
        for file in [path / 'result.json', path / 'rsp-events.json', path / 'input.dtm']:
            report['evidence_sha256'][str(file.relative_to(BASE))] = digest(file)
        print(name, json.dumps(decoded))
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
