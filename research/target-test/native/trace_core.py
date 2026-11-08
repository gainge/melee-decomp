"""The per-tick core fields shared by native output and Dolphin captures.

The native harness prints each scene tick as a group of JSON rows (GROUP_KEYS);
parse_stdout splits them, native_core and reference_core reduce a native group
and a captured row to the same core fields, and core_fields types them for a
btt.trace.v1 observation.
"""
import json
import struct

from prepare_effect import convert_effect
from prepare_status import convert_status
from prepare_wait import convert_wait

GROUP_KEYS = ('integrated_tick', 'intro_control', 'scene_counters',
              'startup_status', 'course_tick', 'proc_order', 'motion_state',
              'landing_effect')
# Probes that replay a route through the shared course path with its packages.
MODE = '--integrated-course-probe'


def bits(value):
    values = value if isinstance(value, list) else [value]
    return struct.pack('>' + 'f' * len(values), *values).hex()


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


def core_fields(core):
    result = {}
    for name, value in core.items():
        if name in ('position', 'velocity'):
            field = {'type': 'f32_bits_array', 'value': [value[i:i+8] for i in range(0, len(value), 8)]}
        elif name == 'animation':
            field = {'type': 'f32_bits', 'value': value}
        elif name == 'input80':
            field = {'type': 'bytes', 'value': value}
        else:
            kind = 'bool' if type(value) is bool else 'u32_array' if type(value) is list else 'u32'
            field = {'type': kind, 'value': value}
        result[name] = field
    return result


def course_payloads(asset_root):
    """Startup, status and effect packages of the shared course path."""
    return (convert_wait(asset_root)[0], convert_status(asset_root, failure=True)[0],
            convert_effect(asset_root, fighter='pichu')[0])
