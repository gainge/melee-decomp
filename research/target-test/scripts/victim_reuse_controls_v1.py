"""Relocation and semantic counterexamples for remembered victim address reuse."""
import copy

from allocation_controls_v1 import relocate as relocate_allocations
from audit_gdb_inputs import require
from audit_transition_probe import first_difference
from reference_projection_controls_v1 import replace_bytes
from victim_reuse_v1 import project


def relocate(raw, life, locations):
    moved, count = relocate_allocations(raw, life)
    # The frozen allocation relocation orders allocations and four table pointers.
    addresses = {int(a, 16) for kind, a in life.history}
    tables = ('plink_heads_pointer', 'plink_tails_pointer', 'queue_heads_pointer', 'queue_index_pointer')
    addresses.update(int(p[k], 16) for p in raw['scheduler_points'] for k in tables)
    mapping = {a: 0x81000000 + 256*(len(addresses)-i) for i, a in enumerate(sorted(addresses))}
    for path, offset in locations:
        value = raw
        for key in path:
            value = value[key]
        address = int(value[2*offset:2*offset+8], 16)
        require(address in mapping, 'Typed victim relocation lacks allocation')
        replace_bytes(moved, list(path), offset, f'{mapping[address]:08x}')
    return moved, count + len(locations)


def split_reused_item(raw):
    """Synthetic counterfactual: place only the new item at a different address."""
    changed = copy.deepcopy(raw)
    birth = next(p for p in changed['lifecycle_points'] if p['kind'] == 'item_identity_initialized')
    old = birth['subject']['item_pointer']
    new = '812ffffc'
    birth['subject']['item_pointer'] = birth['registers']['1c'] = new
    replace_bytes(changed, ['lifecycle_points', birth['index'], 'subject', 'gobj'], 44, new)
    for i, p in enumerate(changed['geometry_points']):
        if p['tick'] < int(birth['counters'][:8], 16)+1:
            continue
        for j, it in enumerate(p['items']):
            if it['item_pointer'] == old:
                it['item_pointer'] = new
                replace_bytes(changed, ['geometry_points', i, 'items', j, 'gobj'], 44, new)
    return changed


def controls(raw, expected, life, locations):
    relocated, count = relocate(raw, life, locations)
    require(first_difference(expected, project(relocated)[0]) is None,
            'Victim relocation changes canonical comparison')
    out = []
    boundary = next(i for i, p in enumerate(raw['geometry_points']) if p['tick'] == 238)
    insertion = next(p for p in raw['lifecycle_points'] if p['kind'] == 'victims_insert_1')
    cases = [
        ('stale_slot_rebound', ['geometry_points', boundary, 'fighter_hit_capsules'], 116, '80c3f2c0'),
        ('stale_timeout_changed', ['geometry_points', boundary, 'fighter_hit_capsules'], 120, '00000001'),
        ('insertion_return_changed', ['lifecycle_points', insertion['index'], 'return_r3'], 0, '00000000'),
        ('insertion_argument_unresolved', ['lifecycle_points', insertion['index'], 'registers', '5'], 0, '812ffffc'),
        ('wrong_copy_source', ['lifecycle_points', 73, 'registers', '3'], 0, '812ffffc'),
    ]
    for name, path, off, bits in cases:
        changed = copy.deepcopy(raw)
        replace_bytes(changed, path, off, bits)
        try:
            project(changed)
        except ValueError as e:
            out.append({'case': name, 'result': 'rejected', 'reason': str(e)})
        else:
            raise ValueError('Victim corruption escaped: ' + name)
    changed = copy.deepcopy(raw)
    # Keep sequence numbering valid to exercise provenance, not index checks.
    del changed['lifecycle_points'][insertion['index']]
    for i, p in enumerate(changed['lifecycle_points']):
        p['index'] = i
    try:
        project(changed)
    except ValueError as e:
        out.append({'case': 'missing_insertion', 'result': 'rejected', 'reason': str(e)})
    else:
        raise ValueError('Missing insertion escaped')
    split = project(split_reused_item(raw))[0]
    difference = first_difference(expected, split)
    require(difference is not None and split['counts']['aliases_new_generation'] == 0,
            'Separating reused address failed to remove victim alias')
    # Provenance survives the change; pointer equality is an independent field.
    require([(r['id'], r['insert_event']) for r in expected['references']] ==
            [(r['id'], r['insert_event']) for r in split['references']],
            'Synthetic address separation changed remembered insertion history')
    out.append({'case': 'separate_new_allocation_address', 'result': 'different',
                'remembered_provenance_equal': True, 'aliases_before': expected['counts']['aliases_new_generation'],
                'aliases_after': split['counts']['aliases_new_generation'], 'first_difference': difference})
    return {'synthetic_relocation_locations': count, 'victim_reference_locations': len(locations),
            'relocation_difference': None, 'mutations': out,
            'scope': 'Typed allocation/victim fields only. Synthetic controls do not rewrite packets or qualify an executed collision with the replacement.'}
