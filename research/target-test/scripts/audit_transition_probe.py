#!/usr/bin/env python3
"""Audit bounded Pichu transition captures without changing accepted v1 evidence."""
import argparse
import json
import struct
from pathlib import Path
from audit_gdb_inputs import BASE, audit as audit_inputs, digest, require
from audit_paired_probe import validate_object, project


def validate_input(rows, action=False):
    previous = 0x1000  # Accepted first-tick CSS Start history, in all three layers.
    counts = {k: None for k in ('master', 'copy', 'game')}
    edges = {'press_ticks': [], 'hold_ticks': [], 'release_ticks': []}
    for tick, row in enumerate(rows, 1):
        raw = bytes.fromhex(row['raw'])
        button = int.from_bytes(raw[:2], 'big')
        require(button in ((0, 0x400) if action else (0,)) and raw[2:11] == bytes(9), 'Unexpected raw input')
        lib = bytes.fromhex(row['pad_lib'])
        start, interval = struct.unpack_from('>2I', lib, 12)
        for key in counts:
            data = bytes.fromhex(row[key])
            require(len(data) == 272 and data[65] == 0, 'Invalid pad layer')
            held, last, pressed, repeat, released, count = struct.unpack_from('>6I', data)
            require((held, last, pressed, released) == (button, previous, button & ~previous, previous & ~button), 'Wrong conditioned input/history')
            if button != previous:
                expected_repeat, expected_count = button & ~previous, start
            else:
                require(counts[key] is not None, 'Missing initial repeat state')
                expected_count = (counts[key] - 1) & 0xffffffff
                expected_repeat = 0
                if expected_count == 0:
                    expected_repeat, expected_count = button, interval
            require((repeat, count) == (expected_repeat, expected_count), 'Wrong repeat state')
            counts[key] = count
        if button == 0x400:
            edges['hold_ticks' if previous == button else 'press_ticks'].append(tick)
        if previous == 0x400 and button == 0:
            edges['release_ticks'].append(tick)
        previous = button
    return edges


def validate_fighter_input(rows):
    """Source-limited neutral/X history model; excludes pause, hitlag and CPU paths."""
    prior = [0, 0, 0]
    history_valid = False
    for row in rows:
        c = row['gameplay']['control']
        flags = bytes.fromhex(c['flags'])
        require(not (flags[1] & 4 or flags[7] & 16 or flags[12] & 32), 'Unsupported fighter input gate')
        button = int(row['raw'][:4], 16)
        held = [button, prior[0] if history_valid else prior[2], prior[2]]
        pressed, released = held[0] & ~held[1], held[1] & ~held[0]
        reset = bool(flags[5] & 8)
        if reset:
            held = [0, 0, button]
            pressed = released = 0
        expected = bytearray(80)
        struct.pack_into('>5I', expected, 60, *held, pressed, released)
        require(c['input'] == expected.hex(), 'Fighter input/history differs from neutral/X source model')
        require(bool(flags[5] & 16) == (not reset), 'Fighter history flag mismatch')
        prior, history_valid = held, not reset


def transitions(rows):
    hud = timer = unlock = None
    for tick, row in enumerate(rows, 1):
        data = bytes.fromhex(row['gameplay']['match'])
        require(len(data) == 48 and data[0] == data[8] == 0, 'Match phase/outcome changed')
        if data[5] and hud is None:
            hud = tick
        if int.from_bytes(data[36:40], 'big') and timer is None:
            timer = tick
        flags = bytes.fromhex(row['gameplay']['control']['flags'])
        if not flags[5] & 8 and unlock is None:  # fp+221D, MSB-first b4
            unlock = tick
    for tick, row in enumerate(rows, 1):
        data = bytes.fromhex(row['gameplay']['match'])
        frame = int.from_bytes(data[36:40], 'big')
        expected = max(0, tick - timer + 1) if timer else 0
        require(frame == expected, 'Match timer discontinuity')
        require(int.from_bytes(data[40:44], 'big') == frame // 60 and int.from_bytes(data[44:46], 'big') == frame % 60, 'Timer seconds/subframes mismatch')
        require(data[5] == int(hud is not None and tick >= hud), 'HUD transition discontinuity')
    return {'first_hud_tick': hud, 'first_timer_tick': timer, 'first_input_reset_gate_clear_tick': unlock}


def audit(path, action=False):
    result = audit_inputs(path, expected_status='pichu_paired_input_capture_pass', neutral=False)
    require(result['schema_version'] == 2 and len(result['samples']) == result['tick_budget'], 'Incomplete bounded capture')
    require(result['fixed_rtc'] and result['connected_requested'] and result['cpu_core'] == 1 and result['cpu_thread'] is False and result['advance_mode'] == 'Continue', 'Unexpected transition configuration')
    require(digest(path / 'input.dtm') == result['movie_sha256'], 'Movie hash mismatch')
    events = json.loads((path / 'rsp-events.json').read_text())
    pairs = [(a['body'], b['body'].lower()) for a, b in zip(events[::2], events[1::2])]
    starts = [i for i, (q, v) in enumerate(pairs) if q == 'm801a4de8,4']
    rows = result['samples']
    for i, (start, row) in enumerate(zip(starts, rows)):
        values = {}
        for q, v in pairs[start:starts[i+1] if i+1 < len(starts) else len(pairs)]:
            values.setdefault(q, []).append(v)
        g = row['gameplay']
        validate_object(g)
        expected = [('804c20bc', 272, row['copy']), ('80453080', 16, g['player']),
                    ('8049e750', 4, g['stage']), ('8049ed9a', 4, g['targets']),
                    ('8046b6a0', 48, g['match']), (g['entity_address'], 4, g['gobj_pointer']),
                    (g['gobj_pointer'], 56, g['gobj']), (g['fighter_pointer'], 16, g['fighter_header'])]
        address = int(g['fighter_pointer'], 16)
        for offset, size, key in [(16, 4, 'action'), (176, 12, 'position'), (128, 12, 'velocity'), (2196, 4, 'animation'), (1562, 1, 'controller')]:
            expected.append((format(address + offset, 'x'), size, g['fighter'][key]))
        for offset, size, key in [(0x2218, 16, 'flags'), (0x620, 80, 'input'), (0x219c, 4, 'input_callback')]:
            require(len(bytes.fromhex(g['control'][key])) == size, 'Control payload size')
            expected.append((format(address + offset, 'x'), size, g['control'][key]))
        for address, size, value in expected:
            require(values.get('m' + address + ',' + format(size, 'x')) == [value], 'Paired payload mismatch: ' + address)
        require(row['route'] == '0f0f01010000', 'Not calibrated Target Test gameplay')
        require(struct.unpack('>3I', bytes.fromhex(row['before'])) == (i, i, i), 'Before counter discontinuity')
        require(struct.unpack('>3I', bytes.fromhex(row['finish'])) == (i+1, i, i+1), 'Finish counter discontinuity')
    edges = validate_input(rows, action)
    validate_fighter_input(rows)
    found = transitions(rows)
    for key in ('first_hud_tick', 'first_timer_tick'):
        require(found[key] == result[key], 'Reported transition mismatch')
    return result, {'transitions': found, 'edges': edges}


def first_difference(a, b, path=''):
    if type(a) is not type(b):
        return {'field': path, 'left': a, 'right': b}
    if isinstance(a, dict):
        if a.keys() != b.keys():
            return {'field': path, 'left_keys': sorted(a), 'right_keys': sorted(b)}
        for key in sorted(a):
            diff = first_difference(a[key], b[key], path + '.' + key)
            if diff:
                return diff
    elif isinstance(a, list):
        for i, (x, y) in enumerate(zip(a, b)):
            diff = first_difference(x, y, path + '[' + str(i) + ']')
            if diff:
                return diff
        if len(a) != len(b):
            return {'field': path + '.length', 'left': len(a), 'right': len(b)}
    elif a != b:
        return {'field': path, 'left': a, 'right': b}
    return None


def prefix_comparison(rows, baseline):
    require(len(baseline) == 8 and len(rows) >= 8, 'Eight-tick prefix required')
    # v1 has no control payload. Every field it did retain must compare.
    selected = []
    for row in rows[:8]:
        row = {**row, 'gameplay': {k:v for k,v in row['gameplay'].items() if k != 'control'}}
        selected.append(row)
    return first_difference(baseline, selected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trials', nargs='+')
    parser.add_argument('--action', action='store_true')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    baseline = json.loads((BASE / 'local/gdb-r21/paired-01/result.json').read_text())['samples']
    report = {'schema_version': 1, 'runs': {}, 'evidence_sha256': {}, 'sample_fields_excluded_from_repeat_comparison': []}
    runs = []
    for name in args.trials:
        require(Path(name).name == name, 'Invalid trial name')
        path = BASE / 'local/gdb-r21' / name
        result, summary = audit(path, args.action)
        summary['eight_tick_prefix_first_difference'] = prefix_comparison(result['samples'], baseline)
        report['runs'][name] = {'result': result, **summary}
        runs.append(result)
        for file in [path / 'result.json', path / 'rsp-events.json', path / 'input.dtm', *path.joinpath('initial-config').glob('*')]:
            report['evidence_sha256'][str(file.relative_to(BASE))] = digest(file)
        print(name, len(result['samples']), json.dumps(summary))
    if len(runs) > 1:
        keys = ['movie_sha256', 'dolphin_sha256', 'initial_save_sha256', 'cpu_core', 'cpu_thread', 'fixed_rtc', 'advance_mode', 'script_sha256', 'tick_budget']
        require(all(all(r[k] == runs[0][k] for k in keys) for r in runs[1:]), 'Different comparison configurations')
        report['repeat_first_differences'] = [first_difference(runs[0]['samples'], r['samples']) for r in runs[1:]]
        print('Repeat first differences:', json.dumps(report['repeat_first_differences']))
    if args.output:
        require(not args.output.exists(), 'Preserve existing report')
        args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
