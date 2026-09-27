"""Synthetic controls for the V2 projection; raw captures are never modified."""
import copy

from audit_gdb_inputs import require
from audit_transition_probe import first_difference
from project_reference_v2 import project
from reference_projection_controls_v1 import relocate, replace_bytes


def controls(raw, baseline, view):
    moved, locations = relocate(raw, view)
    require(first_difference(baseline, project(moved)[0]) is None, 'V2 relocation changes projection')
    active = next(r for r in view.references if r['path'][-1] == 'fighter_hit_capsules')
    path, offset = active['path'], active['byte_offset']
    point_index = path[1]
    alternative = next(n['pointer'] for n in raw['joint_points'][point_index]['nodes']
                       if n['pointer'] != active['raw'])
    cases = [('known_active_joint', path, offset, alternative, False),
             ('unresolved_active_joint', path, offset, '817ffffc', True),
             ('joint_flag_bit', ['joint_points', 0, 'nodes', 0, 'links_flags'], 12,
              f'{int(raw["joint_points"][0]["nodes"][0]["links_flags"][24:32], 16) ^ 1:08x}', False)]
    outcomes = []
    for name, path, offset, bits, rejection in cases:
        changed = copy.deepcopy(raw)
        replace_bytes(changed, path, offset, bits)
        try:
            projected, _ = project(changed)
        except ValueError as error:
            require(rejection, 'Unexpected control rejection: ' + str(error))
            outcome = {'result': 'rejected', 'reason': str(error)}
        else:
            diff = first_difference(baseline, projected)
            require(not rejection and diff is not None, 'Joint mutation escaped: ' + name)
            outcome = {'result': 'different', 'first_difference': diff}
        outcomes.append({'case': name, 'path': path, 'offset': offset, 'bits': bits, **outcome})
    return {'synthetic_relocation_locations': locations, 'relocation_difference': None,
            'mutations': outcomes}
