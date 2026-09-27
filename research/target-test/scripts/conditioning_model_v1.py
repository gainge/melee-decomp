"""Pinned HSD port0 cardinal clamp/ADC/scale and independent layer history model.

Other ports, diagonal math, cross_dir/padding and fighter conversion remain raw
evidence, not silently included in this semantic model.
"""
import struct

from audit_gdb_inputs import require
from make_conditioning_movie_v1 import cases


def settings(data):
    data = bytes.fromhex(data)
    require(len(data) == 52, 'PadLibData size')
    require(data[20:22] == bytes((0, 30)) and data[24:28] == bytes(4), 'Unsupported ADC settings')
    require(data[28:42] == bytes((0, 1, 80, 0, 1, 140, 0, 0, 255, 0, 80, 140, 255, 0)),
            'Unsupported clamp/scale/cross settings')
    start, interval = struct.unpack_from('>2I', data, 12)
    require((start, interval) == (45, 8), 'Unsupported repeat settings')
    return start, interval


def condition(raw):
    raw = bytes.fromhex(raw) if isinstance(raw, str) else raw
    require(len(raw) == 48 and raw[10] == 0, 'Expected connected four-port raw record')
    button = int.from_bytes(raw[:2], 'big')
    axes = list(struct.unpack_from('4b', raw, 2))
    for i in (0, 2):
        x, y = axes[i:i + 2]
        require(x == 0 or y == 0, 'Diagonal conditioning not qualified')
        x, y = max(-80, min(80, x)), max(-80, min(80, y))
        axes[i:i + 2] = [x, y]
        up, down, left, right = ((0x10000, 0x20000, 0x40000, 0x80000) if i == 0
                                 else (0x100000, 0x200000, 0x400000, 0x800000))
        if abs(x) >= 30:
            button |= right if x > 0 else left
        if abs(y) >= 30:
            button |= up if y > 0 else down
    analog = [min(raw[6], 140), min(raw[7], 140), raw[8], raw[9]]
    channels = struct.pack('4b4B', *axes, *analog)
    normalized = struct.pack('>8f', *(v / 80 for v in axes),
                             analog[0] / 140, analog[1] / 140, analog[2] / 255, analog[3] / 255)
    return button, channels + normalized


def history(button, previous, count, start=45, interval=8):
    pressed, released = button & ~previous, previous & ~button
    if button != previous:
        repeat, count = pressed, start
    else:
        require(count is not None, 'Missing repeat history seed')
        count = (count - 1) & 0xffffffff
        repeat = 0
        if count == 0:
            repeat, count = button, interval
    return (button, previous, pressed, repeat, released, count)


def model(rows):
    prior = {key: (0x1000, None) for key in ('master', 'copy', 'game')}
    repeats = {key: [] for key in prior}
    modeled = []
    for tick, row in enumerate(rows, 1):
        start, interval = settings(row['pad_lib'])
        button, channels = condition(row['raw'])
        for key in prior:
            data = bytes.fromhex(row[key])
            require(len(data) == 272 and data[65] == 0, 'Conditioned layer/error size')
            words = history(button, *prior[key], start, interval)
            expected = struct.pack('>6I', *words) + channels
            require(data[:64] == expected, f'HSD port0 {key} conditioning/history differs at tick{tick}')
            prior[key] = button, words[5]
            if words[3] and not words[2]:
                repeats[key].append({'tick': tick, 'button': words[3]})
        modeled.append({'tick': tick, 'button': button, 'channels': channels.hex()})
    return {'port': 0, 'modeled_bytes_per_layer': 65, 'rows': len(rows),
            'repeat_events': repeats, 'conditioned': modeled,
            'excluded': 'Port0 cross_dir byte64 and padding66..67; all other ports; diagonals and fighter input conversion. Complete raw comparisons retain them.'}


def signature(entry):
    return (entry['button'].to_bytes(2, 'big') + struct.pack('4b2B', *entry['axes'], *entry['triggers'])
            + bytes(3)).hex()


def coverage(rows, planned_cases=None):
    require(len(rows) >= 240, 'Incomplete matrix horizon')
    planned_cases = cases() if planned_cases is None else planned_cases
    actual = [r['raw'][:22] for r in rows[84:]]
    planned = [signature(e) for e in planned_cases for _ in range(e['candidate_ticks'])]
    def collapse(values):
        runs = []
        for value in values:
            if not runs or runs[-1]['raw'] != value:
                runs.append({'raw': value, 'count': 1})
            else:
                runs[-1]['count'] += 1
        return runs
    expected_runs, actual_runs = collapse(planned), collapse(actual)
    require([r['raw'] for r in actual_runs] == [r['raw'] for r in expected_runs],
            'Missing, reordered or unexpected consumed matrix case')
    observed = []
    for entry in planned_cases:
        ticks = [t for t, r in enumerate(rows, 1) if t >= 85 and r['raw'][:22] == signature(entry)]
        require(ticks, 'Unconsumed boundary case: ' + entry['label'])
        observed.append({'label': entry['label'], 'raw_port0': signature(entry), 'ticks': ticks})
    held = next(e['ticks'] for e in observed if e['label'] == 'b_hold_60')
    require(len(held) >= 54 and held == list(range(held[0], held[-1] + 1)),
            'B hold must cover the initial repeat and following interval')
    require(rows[held[-1]]['raw'][:22] == '00' * 11, 'B release missing')
    return {'cases': observed, 'distinct_raw_cases': len(set(planned)), 'consumed_runs': actual_runs,
            'b_hold_ticks': [held[0], held[-1]], 'b_hold_consumed_ticks': len(held),
            'b_release_tick': held[-1] + 1,
            'scope': 'Ordered consumed value runs and measured B hold covering delay45/interval8; candidate60 is a movie schedule, not an assumed tick count. Repeated neutral signatures do not uniquely identify movie polls or separate labels.'}
