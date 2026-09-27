"""Map-slice asset binding and complete observed interpolation joint topology."""
from audit_css_probe import pointer
from audit_gdb_inputs import require
from project_reference_v1 import unhex, word

KEYS = set('tick fighter_pointer anim_root_pointer joint_to_part_pointer part_to_joint_pointer joint_to_part part_to_joint_prefix nodes event_range'.split())


def check_point(point, joint, asset):
    require(set(point) == KEYS, 'Part-map field inventory differs')
    require(point['tick'] == joint['tick'] and point['fighter_pointer'] == joint['fighter_pointer'],
            'Part-map/fighter boundary differs')
    count = joint['parts_count']
    require(count == asset['parts_count'] == 46, 'Pichu interpolation part count differs')
    base = int(joint['table_pointer'], 16)-asset['table_offset']
    pointer(f'{base:08x}', 4)
    require(int(joint['kind_table_pointer'], 16) == base+asset['descriptor_offset'], 'Relocated descriptor binding differs')
    descriptor = unhex(joint['descriptor'], 12)
    for key, off, index in [('joint_to_part_pointer', 'joint_to_part_offset', 0),
                            ('part_to_joint_pointer', 'part_to_joint_offset', 4)]:
        require(int(point[key], 16) == base+asset[off] and point[key] == descriptor[index:index+4].hex(),
                'Relocated map pointer differs')
    require(word(descriptor, 8) == count, 'Descriptor count differs')
    require(point['joint_to_part'] == asset['joint_to_part'] and
            point['part_to_joint_prefix'] == asset['part_to_joint_prefix'], 'Runtime map bytes differ from asset slices')
    parts = unhex(joint['parts'], count*16)
    expected = [(i, parts[i*16+4:i*16+8].hex()) for i in range(count)]
    nodes = point['nodes']
    require(all(set(n) == {'part_index', 'pointer', 'links_flags'} for n in nodes), 'Interpolation node fields differ')
    require([(n['part_index'], n['pointer']) for n in nodes] == expected, 'Interpolation part/node correspondence differs')
    by_address = {n['pointer']: n for n in nodes}
    require(len(by_address) == count and '00000000' not in by_address, 'Interpolation null/alias')
    main = {n['pointer'] for n in joint['nodes']}
    require(not main.intersection(by_address), 'Interpolation aliases primary joint')
    root = point['anim_root_pointer']
    require(root == expected[0][1], 'Animation root is not interpolation part zero')
    for node in nodes:
        pointer(node['pointer'], 136)
        d = unhex(node['links_flags'], 16)
        require(not word(d, 12) & 4096, 'Interpolation instance traversal needs another contract')
        require(all(d[i:i+4].hex() == '00000000' or d[i:i+4].hex() in by_address for i in (0, 4, 8)),
                'Interpolation link outside observed graph')
    require(unhex(by_address[root]['links_flags'])[:8] == bytes(8), 'Interpolation root has parent/sibling')
    visited, traversal = set(), []

    def visit(address, parent):
        while address != '00000000':
            require(address not in visited, 'Interpolation cycle/alias')
            visited.add(address)
            node = by_address[address]
            d = unhex(node['links_flags'], 16)
            require(d[4:8].hex() == parent, 'Interpolation parent backlink differs')
            traversal.append(node['part_index'])
            visit(d[8:12].hex(), address)
            address = d[:4].hex()

    visit(root, '00000000')
    require(traversal == list(range(count)), 'Interpolation traversal differs from part order')
    return {'tick': point['tick'], 'archive_base': f'{base:08x}', 'nodes': count,
            'joint_to_part_entries': count, 'part_to_joint_prefix_entries': 54}
