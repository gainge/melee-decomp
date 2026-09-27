"""Address equality must survive reuse without rewriting insertion provenance."""
import unittest

from audit_item_lifetimes_v1 import mutation
from victim_reuse_v1 import RememberedSlots


OLD = '80c00000'
OTHER = '80c00100'


def point(state, kind, r4='00000000', r5=OLD, hitbox=0, index=1, source=None):
    before = state.data[hitbox].hex()
    src = None if source is None else state.data[source].hex()
    after, returned = mutation(kind, before, r4, r5, src)
    return {'index': index, 'kind': kind, 'hitbox_index': hitbox,
            'registers': {'4': r4, '5': r5}, 'capsule_before': before,
            'capsule_after': after, 'copy_source': src,
            'return_r3': f'{returned or 0:08x}'}


class VictimReuseTests(unittest.TestCase):
    def seeded(self):
        state = RememberedSlots(['00'*312]*4)
        state.apply(point(state, 'victims_insert_1'), {OLD: 'old-generation'})
        return state

    def test_reused_address_is_duplicate_without_rebinding(self):
        state = self.seeded()
        p = point(state, 'victims_insert_1', index=2)
        self.assertEqual(state.apply(p, {OLD: 'replacement'}), 0)
        self.assertEqual(state.origins[0][0], {'id': 'old-generation', 'insert_event': 1})

    def test_distinct_address_inserts_new_generation(self):
        state = self.seeded()
        p = point(state, 'victims_insert_1', r5=OTHER, index=2)
        self.assertEqual(state.apply(p, {OTHER: 'replacement'}), 1)
        self.assertEqual(state.origins[0][0]['id'], 'old-generation')
        self.assertEqual(state.origins[0][1]['id'], 'replacement')

    def test_clear_then_same_address_binds_replacement(self):
        state = self.seeded()
        state.apply(point(state, 'victims_clear'), {})
        state.apply(point(state, 'victims_insert_1', index=3), {OLD: 'replacement'})
        self.assertEqual(state.origins[0][0], {'id': 'replacement', 'insert_event': 3})

    def test_copy_keeps_original_insertion_even_after_reuse(self):
        state = self.seeded()
        state.apply(point(state, 'victims_copy', hitbox=1, source=0), {OLD: 'replacement'}, 0)
        self.assertEqual(state.origins[1][0], {'id': 'old-generation', 'insert_event': 1})
        state.apply(point(state, 'victims_clear'), {})
        self.assertEqual(state.origins[1][0]['id'], 'old-generation')

    def test_remove_uses_address_even_for_replacement(self):
        state = self.seeded()
        state.apply(point(state, 'victims_remove_1', r4=OLD), {OLD: 'replacement'})
        self.assertIsNone(state.origins[0][0])

    def test_insertion_requires_live_item(self):
        state = self.seeded()
        with self.assertRaisesRegex(ValueError, 'live item'):
            state.apply(point(state, 'victims_insert_1'), {})

    def test_forged_duplicate_return_rejects(self):
        state = self.seeded()
        p = point(state, 'victims_insert_1');p['return_r3'] = '00000001'
        with self.assertRaisesRegex(ValueError, 'return differs'):
            state.apply(p, {OLD: 'replacement'})

    def test_unobserved_pointer_change_rejects(self):
        state = self.seeded()
        cap = bytearray(state.data[0]);cap[116:120] = bytes.fromhex(OTHER)
        with self.assertRaisesRegex(ValueError, 'Unobserved victim'):
            state.observe(0, cap.hex())

    def test_disabled_seed_pointer_lookalike_is_unproven(self):
        cap = bytearray(312);cap[116:120] = bytes.fromhex(OLD)
        state = RememberedSlots([cap.hex()]+['00'*312]*3)
        self.assertFalse(state.initialized[0]);self.assertIsNone(state.origins[0][0])
        with self.assertRaisesRegex(ValueError, 'unproven seed'):
            state.apply(point(state, 'victims_insert_1'), {OLD: 'replacement'})

    def test_second_array_reuse_also_preserves_provenance(self):
        state = RememberedSlots(['00'*312]*4)
        state.apply(point(state, 'victims_insert_2'), {OLD: 'old-generation'})
        state.apply(point(state, 'victims_insert_2', index=2), {OLD: 'replacement'})
        self.assertEqual(state.origins[0][12]['id'], 'old-generation')

    def test_full_array_replacement_records_new_insertion(self):
        state = RememberedSlots(['00'*312]*4)
        for i in range(12):
            address = f'{0x80c00000+i*256:08x}'
            state.apply(point(state, 'victims_insert_1', r5=address, index=i), {address: f'old/{i}'})
        address = '80c01000'
        state.apply(point(state, 'victims_insert_1', r5=address, index=12), {address: 'new'})
        self.assertEqual(state.origins[0][0], {'id': 'new', 'insert_event': 12})
        self.assertEqual(state.data[0][68], 1)


if __name__ == '__main__':
    unittest.main()
