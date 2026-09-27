"""Offline relocation and mutation controls; never writes a raw fixture."""
import copy

from project_reference_v1 import project
from audit_transition_probe import first_difference


def replace_bytes(raw, path, offset, bits):
    obj = raw
    for key in path[:-1]:
        obj = obj[key]
    key = path[-1]
    old = obj[key]
    obj[key] = old[:offset * 2] + bits + old[offset * 2 + len(bits):]


def relocate(raw, view):
    """Rewrite only explicitly typed dynamic references, never scan hex values."""
    changed = copy.deepcopy(raw)
    # Reverse address ordering as well as moving it; pointer-sorted IDs must fail.
    mapping = {address: 0x81000000 + 0x100 * (len(view.addresses) - i)
               for i, address in enumerate(sorted(view.addresses))}
    # The physical controller queue still has contiguous 48-byte elements.
    for identity, address in view.identities.items():
        if identity.startswith('controller/queue/slot/'):
            mapping[address] = 0x81100000 + 48 * int(identity.rsplit('/', 1)[1])
    seen = set()
    for ref in view.references:
        if ref['mode'] != 'dynamic' or ref['resolved'] is None:
            continue
        path, offset = ref['path'], ref['byte_offset']
        key = (tuple(path), offset)
        if key in seen:
            continue
        seen.add(key)
        bits = f'{mapping[int(ref["raw"], 16)]:08x}'
        replace_bytes(changed, path, 0 if offset is None else offset, bits)
    return changed, len(seen)


def counterexamples(raw, baseline):
    """Returns reproducible measured outcomes, used by tests and the report."""
    cases = [
        ('input_history', ('samples', 129, 'gameplay', 'control', 'input'), 60, '00000001', False),
        ('raw_button', ('samples', 84, 'raw'), 0, '0001', False),
        ('controller_padding', ('samples', 0, 'master'), 67, '01', False),
        ('position_one_bit', ('samples', 0, 'gameplay', 'fighter', 'position'), 0, '41c4bb9b', False),
        ('signed_zero', ('samples', 0, 'gameplay', 'fighter', 'position'), 8, '80000000', False),
        ('nan_payload', ('samples', 0, 'gameplay', 'fighter', 'velocity'), 0, '7fc00001', False),
        ('export_byte', ('export_points', 1, 'exit_info'), 8839, '01', False),
        ('target_identity', ('damage_points', 0, 'r3'), 0, raw['geometry_points'][0]['items'][1]['gobj_pointer'], False),
        ('known_callback', ('samples', 0, 'gameplay', 'control', 'input_callback'), 0, '800ccd38', False),
        ('unresolved_callback', ('samples', 0, 'gameplay', 'control', 'input_callback'), 0, '7fffffff', True),
        ('unresolved_reference', ('geometry_points', 0, 'items', 0, 'gobj'), 16, '817ffffc', True),
        ('ambiguous_slot', ('geometry_points', 0, 'stage_target_slots'), 4,
         raw['geometry_points'][0]['stage_target_slots'][:8], True),
        ('broken_backlink', ('geometry_points', 0, 'items', 0, 'item_header'), 4, '817ffffc', True),
        ('duplicate_serial', ('geometry_points', 0, 'items', 1, 'item_header'), 28, '00000000', True),
        ('unsupported_hurt_count', ('geometry_points', 0, 'items', 0, 'hurt_capsules'), 0, '02', True),
    ]
    results = []
    for name, path, offset, bits, reject in cases:
        changed = copy.deepcopy(raw)
        replace_bytes(changed, path, offset, bits)
        try:
            projected, _ = project(changed)
        except ValueError as error:
            if not reject:
                raise
            results.append({'case': name, 'mutation': {'path': path, 'offset': offset, 'bits': bits},
                            'result': 'rejected', 'reason': str(error)})
        else:
            diff = first_difference(baseline, projected)
            if reject or diff is None:
                raise AssertionError(f'Counterexample escaped: {name}')
            results.append({'case': name, 'mutation': {'path': path, 'offset': offset, 'bits': bits},
                            'result': 'different', 'first_difference': diff})
    return results


