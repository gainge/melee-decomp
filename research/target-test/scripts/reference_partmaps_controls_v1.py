"""Typed relocation preserving archive layout, plus map/topology corruption."""
import copy

from audit_gdb_inputs import require
from audit_transition_probe import first_difference
from project_reference_v7 import project
from reference_projection_controls_v1 import replace_bytes


def relocate(raw, view):
    changed = copy.deepcopy(raw)
    mapping = {address: 0x81000000+256*(len(view.addresses)-i) for i, address in enumerate(sorted(view.addresses))}
    fighter = view.identities['player/0/entity/0/fighter']
    for identity, address in view.identities.items():
        if identity.startswith('controller/queue/slot/'):
            mapping[address] = 0x81100000+48*int(identity.rsplit('/', 1)[1])
        if identity.startswith('player/0/entity/0/hitbox/'):
            mapping[address] = mapping[fighter]+2324+312*int(identity.rsplit('/', 1)[1])
    asset = view.asset
    point, joint = raw['partmap_points'][0], raw['joint_points'][0]
    for address, offset in [(joint['table_pointer'], asset['table_offset']),
                            (joint['kind_table_pointer'], asset['descriptor_offset']),
                            (point['joint_to_part_pointer'], asset['joint_to_part_offset']),
                            (point['part_to_joint_pointer'], asset['part_to_joint_offset'])]:
        mapping[int(address, 16)] = 0x81300000+offset
    require(len(set(mapping.values())) == len(mapping), 'Part-map relocation aliases identities')
    seen = set()
    for ref in view.references:
        if ref['mode'] != 'dynamic' or ref['resolved'] is None:
            continue
        path, off = ref['path'], ref['byte_offset']
        key = (tuple(path), off)
        if key in seen:
            continue
        seen.add(key)
        replace_bytes(changed, path, off or 0, f'{mapping[int(ref["raw"], 16)]:08x}')
    return changed, len(seen)


def controls(raw, baseline, view):
    moved, count = relocate(raw, view)
    require(first_difference(baseline, project(moved)[0]) is None, 'V7 typed relocation differs')
    out = []
    cases = [
        ('changed_joint_map_byte', ['partmap_points', 0, 'joint_to_part'], 0, 'ff'),
        ('changed_common_map_byte', ['partmap_points', 0, 'part_to_joint_prefix'], 0, 'ff'),
        ('wrong_map_relocation', ['partmap_points', 0, 'joint_to_part_pointer'], 0, '817ffffc'),
        ('wrong_animation_root', ['partmap_points', 0, 'anim_root_pointer'], 0, raw['partmap_points'][0]['nodes'][1]['pointer']),
        ('broken_interpolation_parent', ['partmap_points', 0, 'nodes', 1, 'links_flags'], 4, '00000000'),
        ('unresolved_interpolation_child', ['partmap_points', 0, 'nodes', 0, 'links_flags'], 8, '817ffffc'),
    ]
    for name, path, off, bits in cases:
        changed = copy.deepcopy(raw)
        replace_bytes(changed, path, off, bits)
        try:
            project(changed)
        except ValueError as e:
            out.append({'case': name, 'result': 'rejected', 'reason': str(e)})
        else:
            raise ValueError('Part-map corruption escaped: '+name)
    changed = copy.deepcopy(raw)
    changed['partmap_points'][0]['nodes'].pop()
    try:
        project(changed)
    except ValueError as e:
        out.append({'case': 'missing_interpolation_node', 'result': 'rejected', 'reason': str(e)})
    else:
        raise ValueError('Missing interpolation node escaped')
    changed = copy.deepcopy(raw)
    d = bytes.fromhex(raw['partmap_points'][0]['nodes'][0]['links_flags'])
    replace_bytes(changed, ['partmap_points', 0, 'nodes', 0, 'links_flags'], 12,
                  f'{int.from_bytes(d[12:16], "big")^1:08x}')
    difference = first_difference(baseline, project(changed)[0])
    require(difference is not None, 'Interpolation flag bits lost')
    out.append({'case': 'changed_interpolation_flag', 'result': 'different', 'difference': difference})
    return {'synthetic_relocation_locations': count, 'relocation_difference': None, 'mutations': out,
            'scope': 'Preserves the captured common-archive relative layout and embedded fighter/controller layouts. No unobserved pointers are relocated.'}
