#!/usr/bin/env python3
"""Audit paired Pichu raw-input/conditioned-input/gameplay records."""
import argparse
import json
import struct
from pathlib import Path
from audit_gdb_inputs import BASE, audit as audit_inputs, digest, require
from audit_css_probe import pointer
from audit_pichu_initialization import comparable, audit as audit_initial


def validate_object(g):
    player = bytes.fromhex(g['player'])
    header = bytes.fromhex(g['fighter_header'])
    obj = bytes.fromhex(g['gobj'])
    require(len(player) == 16 and len(header) == 16 and len(obj) == 56, 'Object payload size')
    require(int.from_bytes(player[:4], 'big') == 2 and int.from_bytes(player[4:8], 'big') == 24 and player[12] <= 1, 'Pichu player identity')
    require(int(g['entity_address'], 16) == 0x80453130 + 4 * player[12], 'Wrong player entity slot')
    pointer(g['gobj_pointer'], 56)
    pointer(g['fighter_pointer'], 0x23EC)
    require(obj[:2] == b'\x00\x04' and obj[7] == 4, 'Wrong GObj classifier/userdata kind')
    require(obj[44:48].hex() == g['fighter_pointer'] and header[:4].hex() == g['gobj_pointer'], 'Wrong fighter/GObj linkage')
    require(int.from_bytes(header[4:8], 'big') == 23 and header[12] == 0 and g['fighter']['kind'] == '00000017' and g['fighter']['controller'] == '00', 'Wrong fighter kind/player/controller')
    require(g['stage'] == '00000038' and g['targets'] == '000a000a', 'Wrong course/targets')


def validate_pads(row):
    require(bytes.fromhex(row['raw'])[:11] == bytes(11), 'Not connected neutral raw input')
    for key in ('master', 'copy', 'game'):
        data = bytes.fromhex(row[key])
        require(len(data) == 272 and data[65] == 0, 'Invalid pad layer')
        held, last, pressed, repeat, released = struct.unpack_from('>5I', data)
        require(held == 0 and pressed == held & ~last and released == last & ~held, 'Wrong conditioned neutral input/history')


def project(row):
    g = row['gameplay']
    return {**{k: g[k] for k in ('player', 'stage', 'targets', 'match', 'fighter')},
            'route': row['route'], 'counters': row['finish'], 'rng': row['rng']}


def audit(path):
    result = audit_inputs(path, expected_status='pichu_paired_input_capture_pass', neutral=False)
    events = json.loads((path / 'rsp-events.json').read_text())
    pairs = [(a['body'], b['body'].lower()) for a, b in zip(events[::2], events[1::2])]
    starts = [i for i, (q, v) in enumerate(pairs) if q == 'm801a4de8,4']
    for i, (start, row) in enumerate(zip(starts, result['samples'])):
        chunk = pairs[start:starts[i+1] if i+1 < len(starts) else len(pairs)]
        values = {}
        for q, v in chunk:
            values.setdefault(q, []).append(v)
        g = row['gameplay']
        validate_object(g)
        validate_pads(row)
        expected = [('804c20bc', 272, row['copy']), ('80453080', 16, g['player']),
                    ('8049e750', 4, g['stage']), ('8049ed9a', 4, g['targets']),
                    ('8046b6a0', 48, g['match']), (g['entity_address'], 4, g['gobj_pointer']),
                    (g['gobj_pointer'], 56, g['gobj']), (g['fighter_pointer'], 16, g['fighter_header'])]
        address = int(g['fighter_pointer'], 16)
        for offset, size, key in [(16, 4, 'action'), (176, 12, 'position'), (128, 12, 'velocity'), (2196, 4, 'animation'), (1562, 1, 'controller')]:
            expected.append((format(address + offset, 'x'), size, g['fighter'][key]))
        for address, size, value in expected:
            require(values.get('m' + address + ',' + format(size, 'x')) == [value], 'Paired payload mismatch: ' + address)
        require(row['route'][:2] == '0f' and row['route'][6:8] == '01', 'Not Target Test gameplay')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trials', nargs='+')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = {'status': 'paired_pichu_neutral_corpus_audited', 'runs': {}, 'evidence_sha256': {},
              'limits': ['Eight initial ticks only; not first controllable frame or timer activation',
                         'Neutral input only; no restore/cross-core/full observer qualification']}
    baseline_path = BASE / 'local/gdb-r21/navigation-05'
    baseline, _ = audit_initial(baseline_path)
    report['initial_capture_reference'] = 'local/gdb-r21/navigation-05'
    for file in [baseline_path / 'result.json', baseline_path / 'rsp-events.json', baseline_path / 'input.dtm']:
        report['evidence_sha256'][str(file.relative_to(BASE))] = digest(file)
    initial = comparable(baseline)
    for name in args.trials:
        require(Path(name).name == name, 'Invalid trial name')
        path = BASE / 'local/gdb-r21' / name
        result = audit(path)
        projected = [project(row) for row in result['samples']]
        equal = projected == initial
        report['runs'][name] = {'result': result, 'shared_gameplay_fields_equal_initial_capture': equal}
        for file in [path / 'result.json', path / 'rsp-events.json', path / 'input.dtm']:
            report['evidence_sha256'][str(file.relative_to(BASE))] = digest(file)
        print(name, 'audited ticks:', len(result['samples']), 'shared gameplay matches previous capture:', equal)
    runs = [r['result'] for r in report['runs'].values()]
    if len(runs) > 1:
        keys = ['movie_sha256', 'dolphin_sha256', 'initial_save_sha256', 'cpu_core', 'cpu_thread', 'fixed_rtc', 'advance_mode', 'script_sha256']
        require(all(all(r[k] == runs[0][k] for k in keys) for r in runs[1:]), 'Different paired configurations')
        report['all_sample_fields_equal'] = all(r['samples'] == runs[0]['samples'] for r in runs[1:])
        print('All paired sample fields equal:', report['all_sample_fields_equal'])
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
