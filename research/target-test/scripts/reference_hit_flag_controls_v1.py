"""V6 flag changes, raw-only residuals, and inherited typed relocation."""
import copy

from audit_gdb_inputs import require
from audit_transition_probe import first_difference
from project_reference_v6 import project
from reference_lifetime_controls_v1 import relocate
from reference_projection_controls_v1 import replace_bytes


def controls(raw, baseline, view):
    moved, count = relocate(raw, view)
    require(first_difference(baseline, project(moved)[0]) is None, 'V6 relocation differs')
    field = next(r for r in view.flag_fields if r['path'][0] == 'geometry_points')
    path, offset = field['path'], field['byte_offset']
    old = bytes.fromhex(field['raw_word'])
    changed = copy.deepcopy(raw)
    replace_bytes(changed, path, offset, f'{old[0]^128:02x}')
    difference = first_difference(baseline, project(changed)[0])
    require(difference is not None and difference['field'].endswith('.value'), 'Active flag change escaped')
    out = [{'case': 'active_flag_set', 'result': 'different', 'difference': difference}]
    changed = copy.deepcopy(raw)
    residual = (int(field['raw_word'], 16) ^ 0x7fffffff).to_bytes(4, 'big').hex()
    replace_bytes(changed, path, offset, residual)
    require(first_difference(baseline, project(changed)[0]) is None, 'Unqualified residual bits became semantic')
    raw_difference = first_difference(raw, changed)
    require(raw_difference is not None, 'Residual corruption escaped raw comparison')
    out.append({'case': 'all_31_residual_bits_changed', 'result': 'typed_view_equal_raw_different',
                'raw_difference_field': raw_difference['field']})
    changed = copy.deepcopy(raw)
    # Hitbox 2 is disabled throughout this accepted geometry corpus.
    inactive_offset = 2*312+308
    value = raw['geometry_points'][path[1]]['fighter_hit_capsules']
    old_byte = int(value[inactive_offset*2:inactive_offset*2+2], 16)
    replace_bytes(changed, path, inactive_offset, f'{old_byte^128:02x}')
    require(first_difference(baseline, project(changed)[0]) is None, 'Inactive flag promoted without qualification')
    require(first_difference(raw, changed) is not None, 'Inactive corruption escaped raw comparison')
    out.append({'case': 'inactive_flag_changed', 'result': 'typed_view_equal_raw_different'})
    return {'synthetic_relocation_locations': count, 'relocation_difference': None, 'mutations': out,
            'scope': 'Synthetic flag-set coverage only. Typed-view equality does not waive any original raw-byte or packet comparison.'}
