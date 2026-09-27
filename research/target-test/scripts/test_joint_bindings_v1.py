import copy
import unittest

from audit_joint_bindings_v1 import joint_point, remove_read_ranges


def fixture():
    def part(address):
        return address + '00000000' * 3
    def node(index, address, next_, parent, child):
        return {'part_index': index, 'pointer': address,
                'links_flags': next_ + parent + child + '00000000'}
    p = {'tick': 1, 'fighter_pointer': '80c00000', 'root_pointer': '80c10000',
         'table_pointer': '80c20000', 'kind_table_pointer': '80c20100',
         'descriptor': '80c3000080c3010000000004', 'parts_pointer': '80c40000',
         'parts_count': 4, 'parts': part('80c10000') + part('00000000') + part('80c10100') + part('80c10200'),
         'nodes': [node(0, '80c10000', '00000000', '00000000', '80c10100'),
                   node(2, '80c10100', '80c10200', '80c10000', '00000000'),
                   node(3, '80c10200', '00000000', '80c10000', '00000000')],
         'event_range': [0, 16]}
    row = {'scene_after': 1, 'gameplay': {'fighter_pointer': p['fighter_pointer'], 'gobj': '00' * 40 + p['root_pointer'] + '00' * 12}}
    hit = bytearray(1248)
    hit[:4] = bytes.fromhex('00000002')
    hit[72:76] = bytes.fromhex('80c10100')
    g = {'tick': 1, 'fighter_pointer': p['fighter_pointer'], 'fighter_hit_capsules': hit.hex(), 'event_range': [0, 0]}
    return p, row, g


class JointBindingTests(unittest.TestCase):
    def test_reserved_slot_and_active_binding(self):
        result = joint_point(*fixture())
        self.assertEqual(result['nonnull_main_joints'], 3)
        self.assertEqual(result['active_bindings'][0]['part_index'], 2)

    def test_duplicate_joint_rejected(self):
        p, r, g = fixture()
        p['parts'] = p['parts'][:96] + p['parts'][64:96]
        p['nodes'][2]['pointer'] = p['nodes'][1]['pointer']
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            joint_point(p, r, g)

    def test_parent_backlink_rejected(self):
        p, r, g = fixture()
        p['nodes'][1]['links_flags'] = '80c10200000000000000000000000000'
        with self.assertRaisesRegex(ValueError, 'parent backlink'):
            joint_point(p, r, g)

    def test_cycle_rejected(self):
        p, r, g = fixture()
        p['nodes'][2]['links_flags'] = '80c1010080c100000000000000000000'
        with self.assertRaisesRegex(ValueError, 'cycle'):
            joint_point(p, r, g)

    def test_missing_node_rejected(self):
        p, r, g = fixture()
        p['nodes'].pop()
        with self.assertRaisesRegex(ValueError, 'correspondence'):
            joint_point(p, r, g)

    def test_unresolved_active_joint_rejected(self):
        p, r, g = fixture()
        g['fighter_hit_capsules'] = g['fighter_hit_capsules'][:144] + '817ffffc' + g['fighter_hit_capsules'][152:]
        with self.assertRaisesRegex(ValueError, 'active hitbox joint'):
            joint_point(p, r, g)

    def test_disabled_joint_not_promoted(self):
        p, r, g = fixture()
        g['fighter_hit_capsules'] = '00000000' + g['fighter_hit_capsules'][8:144] + '03030303' + g['fighter_hit_capsules'][152:]
        self.assertEqual(joint_point(p, r, g)['active_bindings'], [])

    def test_incomplete_packet_payload_rejected(self):
        p, r, g = fixture()
        with self.assertRaisesRegex(ValueError, 'packet/metadata'):
            joint_point(p, r, g, [])

    def test_cannot_strip_guest_write_or_breakpoint(self):
        for command in ('M80c10000,4:00000000', 'Z0,801a4ff0,4'):
            events = [{'direction': 'send', 'body': command}, {'direction': 'receive', 'body': 'OK'}]
            with self.assertRaises(ValueError):
                remove_read_ranges(events, [{'event_range': [0, 2]}])

    def test_overlapping_ranges_rejected(self):
        events = [{'direction': 'send', 'body': 'm80c10000,4'}, {'direction': 'receive', 'body': '00000000'}] * 2
        with self.assertRaisesRegex(ValueError, 'Overlapping'):
            remove_read_ranges(events, [{'event_range': [0, 4]}, {'event_range': [2, 4]}])


if __name__ == '__main__':
    unittest.main()
