import json
import unittest

from audit_gdb_inputs import BASE
from audit_transition_probe import first_difference
from hit_flag_v1 import CONTRACT, flag, verify_words
from project_reference_v5 import project as old_project
from project_reference_v6 import as_v5, project
from reference_hit_flag_controls_v1 import controls


class HitFlagBitTests(unittest.TestCase):
    def test_reader_bit_for_every_byte(self):
        for byte in range(256):
            rotated = ((byte << 25) | (byte >> 7)) & 0xffffffff
            self.assertEqual(flag(f'{byte:02x}abcdef'), rotated & 1)

    def test_residual_bits_do_not_change_flag(self):
        for value in ('00000000', '514a4a4a', '7fffffff'):
            self.assertEqual(flag(value), 0)
        for value in ('80000000', 'd14a4a4a', 'ffffffff'):
            self.assertEqual(flag(value), 1)

    def test_writer_mask_change_rejected(self):
        words = {pc: row['word'] for pc, row in json.loads(CONTRACT.read_text())['instructions'].items()}
        words['80071574'] = '50602632'
        with self.assertRaisesRegex(ValueError, 'writer rotate'):
            verify_words(words)

    def test_reader_mask_change_rejected(self):
        words = {pc: row['word'] for pc, row in json.loads(CONTRACT.read_text())['instructions'].items()}
        words['80078ea4'] = '5400cffd'
        with self.assertRaisesRegex(ValueError, 'reader rotate'):
            verify_words(words)

    def test_word_store_cannot_replace_byte_store(self):
        words = {pc: row['word'] for pc, row in json.loads(CONTRACT.read_text())['instructions'].items()}
        words['80071578'] = '901e0134'
        with self.assertRaisesRegex(ValueError, 'memory operands'):
            verify_words(words)


TRIAL = BASE/'local/gdb-r21/invocation-01/result.json'


@unittest.skipUnless(TRIAL.exists(), 'Accepted local invocation fixture required')
class HitFlagProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads(TRIAL.read_text())
        cls.baseline, cls.view = project(cls.raw)

    def test_frozen_v5_recovered_exactly(self):
        self.assertIsNone(first_difference(as_v5(self.baseline), old_project(self.raw)[0]))

    def test_captured_active_flag_coverage(self):
        self.assertEqual(len(self.view.flag_fields), 45)
        self.assertEqual({p['value'] for p in self.view.flag_fields}, {0})
        self.assertEqual(sum(p['path'][0] == 'geometry_points' for p in self.view.flag_fields), 22)
        masks = [r for r in self.view.exclusions if r['reason'] == 'primary_hit_flag_residual']
        self.assertEqual(len(masks), 45)
        self.assertEqual({r['excluded_mask'] for r in masks}, {'7fffffff'})

    def test_relocation_flag_and_residual_controls(self):
        out = controls(self.raw, self.baseline, self.view)
        self.assertEqual(out['synthetic_relocation_locations'], 53215)
        self.assertEqual([r['result'] for r in out['mutations']],
                         ['different', 'typed_view_equal_raw_different', 'typed_view_equal_raw_different'])


if __name__ == '__main__':
    unittest.main()
