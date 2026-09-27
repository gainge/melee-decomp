"""Map validation, complete interpolation topology, and packet integrity."""
import unittest

from audit_partmaps_v1 import point_packets
from partmaps_asset_v1 import ASSET, decode, load_asset
from partmaps_model_v1 import check_point


def fixture():
    asset = load_asset()
    archive_base = 0x81300000
    joint = {'tick': 1, 'fighter_pointer': '80c01000', 'parts_count': 46,
             'table_pointer': f'{archive_base+asset["table_offset"]:08x}',
             'kind_table_pointer': f'{archive_base+asset["descriptor_offset"]:08x}',
             'descriptor': f'{archive_base+asset["joint_to_part_offset"]:08x}{archive_base+asset["part_to_joint_offset"]:08x}0000002e',
             'event_range': [0, 10]}
    nodes, main, records = [], [], []
    for i in range(46):
        address = 0x80c10000+i*256
        # A chain of children exercises every parent backlink and traversal edge.
        nodes.append({'part_index': i, 'pointer': f'{address:08x}',
                      'links_flags': f'00000000{address-256 if i else 0:08x}{address+256 if i<45 else 0:08x}00000000'})
        main.append({'pointer': f'{0x80c20000+i*256:08x}'})
        records.append(main[-1]['pointer']+nodes[-1]['pointer']+'0000000000000000')
    joint.update(nodes=main, parts=''.join(records))
    point = {'tick': 1, 'fighter_pointer': joint['fighter_pointer'], 'anim_root_pointer': nodes[0]['pointer'],
             'joint_to_part_pointer': joint['descriptor'][:8], 'part_to_joint_pointer': joint['descriptor'][8:16],
             'joint_to_part': asset['joint_to_part'], 'part_to_joint_prefix': asset['part_to_joint_prefix'],
             'nodes': nodes, 'event_range': [10, 108]}
    stream = [('unused', 'unused')]*5 + [
        ('m80c018ac,4', point['anim_root_pointer']),
        ('m'+point['joint_to_part_pointer']+',2e', point['joint_to_part']),
        ('m'+point['part_to_joint_pointer']+',36', point['part_to_joint_prefix'])]
    stream += [('m'+f'{int(n["pointer"],16)+8:x}'+',10', n['links_flags']) for n in nodes]
    return point, joint, asset, stream


@unittest.skipUnless(ASSET.exists(), 'Original common asset required')
class PartMapTests(unittest.TestCase):
    def test_asset_map_inverses_and_bounded_prefix(self):
        asset = load_asset()
        self.assertEqual((asset['parts_count'], asset['common_prefix_count']), (46, 54))
        self.assertEqual(bytes.fromhex(asset['part_to_joint_prefix'])[52:], bytes((44, 45)))

    def test_invalid_asset_inverse_rejected(self):
        asset = load_asset();data = bytearray(ASSET.read_bytes())
        data[32+asset['part_to_joint_offset']] = 1
        with self.assertRaisesRegex(ValueError, 'inverse'):
            decode(bytes(data))

    def test_complete_graph_and_read_packets(self):
        p, j, a, stream = fixture()
        self.assertEqual(point_packets(p, j, stream, a)['nodes'], 46)

    def test_graph_cycle_rejected(self):
        p, j, a, _ = fixture()
        p['nodes'][-1]['links_flags'] = p['nodes'][-1]['links_flags'][:16]+p['nodes'][0]['pointer']+'00000000'
        with self.assertRaisesRegex(ValueError, 'cycle'):
            check_point(p, j, a)

    def test_orphan_subtree_rejected(self):
        p, j, a, _ = fixture();p['nodes'][0]['links_flags'] = '00'*16
        with self.assertRaisesRegex(ValueError, 'traversal'):
            check_point(p, j, a)

    def test_instance_graph_not_silently_traversed(self):
        p, j, a, _ = fixture();p['nodes'][0]['links_flags'] = p['nodes'][0]['links_flags'][:24]+'00001000'
        with self.assertRaisesRegex(ValueError, 'instance'):
            check_point(p, j, a)

    def test_primary_joint_alias_rejected(self):
        p, j, a, _ = fixture();j['nodes'][0]['pointer'] = p['nodes'][0]['pointer']
        with self.assertRaisesRegex(ValueError, 'primary'):
            check_point(p, j, a)

    def test_read_payload_corruption_rejected(self):
        p, j, a, stream = fixture();stream[5] = (stream[5][0], '817ffffc')
        with self.assertRaisesRegex(ValueError, 'packet'):
            point_packets(p, j, stream, a)

    def test_packet_range_association_rejected(self):
        p, j, a, stream = fixture();p['event_range'] = [12, 110]
        with self.assertRaisesRegex(ValueError, 'follow old'):
            point_packets(p, j, stream, a)


if __name__ == '__main__':
    unittest.main()
