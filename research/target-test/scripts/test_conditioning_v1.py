import copy
import json
import struct
import unittest

from audit_gdb_inputs import BASE
from conditioning_model_v1 import condition, coverage as matrix_coverage, history, model
from make_conditioning_movie_v2 import cases

def coverage(rows):
    return matrix_coverage(rows, cases())


def raw_input(axes=(0, 0, 0, 0), triggers=(0, 0), button=0):
    return button.to_bytes(2, 'big') + struct.pack('4b2B', *axes, *triggers) + bytes(40)


class CardinalModelTests(unittest.TestCase):
    def test_main_threshold_is_inclusive_and_signed(self):
        for value, expected in [(29, 0), (-29, 0), (30, 0x80000), (-30, 0x40000)]:
            self.assertEqual(condition(raw_input((value, 0, 0, 0)))[0], expected)

    def test_cstick_directions_use_separate_bits(self):
        for axes, expected in [((0, 0, 30, 0), 0x800000), ((0, 0, -30, 0), 0x400000),
                               ((0, 0, 0, 30), 0x100000), ((0, 0, 0, -30), 0x200000)]:
            self.assertEqual(condition(raw_input(axes))[0], expected)

    def test_signed_extrema_saturate_at_eighty(self):
        for value, expected in [(127, 80), (-128, -80)]:
            _, fields = condition(raw_input((value, 0, 0, 0)))
            self.assertEqual(struct.unpack_from('b', fields)[0], expected)
            self.assertEqual(fields[8:12].hex(), '3f800000' if value > 0 else 'bf800000')

    def test_trigger_clamp_is_inclusive_and_independent(self):
        for value, expected in [(139, 139), (140, 140), (141, 140), (255, 140)]:
            button, fields = condition(raw_input(triggers=(value, 1)))
            self.assertEqual(button, 0)
            self.assertEqual(fields[4:6], bytes((expected, 1)))
            if value >= 140:
                self.assertEqual(fields[24:28].hex(), '3f800000')

    def test_button_repeat_delay_and_interval(self):
        previous, count = 0, 8
        repeated = []
        for tick in range(1, 61):
            words = history(512, previous, count)
            if words[3]:
                repeated.append(tick)
            previous, count = words[0], words[5]
        self.assertEqual(repeated, [1, 46, 54])
        self.assertEqual(history(0, previous, count), (0, 512, 0, 0, 512, 45))

    def test_diagonal_requires_separate_qualification(self):
        with self.assertRaisesRegex(ValueError, 'Diagonal'):
            condition(raw_input((30, 30, 0, 0)))


class CapturedConditioningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = BASE / 'local/gdb-r21/conditioning-03/result.json'
        if not path.exists():
            raise unittest.SkipTest('Local completed controller capture required')
        cls.rows = json.loads(path.read_text())['samples']

    def test_consumed_boundaries_and_history(self):
        self.assertEqual(model(self.rows)['rows'], 244)
        self.assertEqual(len(coverage(self.rows)['cases']), 88)

    def test_wrong_normalization_bit_rejects(self):
        rows = copy.deepcopy(self.rows)
        data = bytearray.fromhex(rows[100]['master'])
        data[35] ^= 1
        rows[100]['master'] = data.hex()
        with self.assertRaisesRegex(ValueError, 'conditioning/history'):
            model(rows)

    def test_copy_repeat_history_checked_independently(self):
        rows = copy.deepcopy(self.rows)
        data = bytearray.fromhex(rows[200]['copy'])
        data[23] ^= 1
        rows[200]['copy'] = data.hex()
        with self.assertRaisesRegex(ValueError, 'copy conditioning/history'):
            model(rows)

    def test_missing_or_reordered_raw_case_rejects(self):
        rows = copy.deepcopy(self.rows)
        rows[160]['raw'], rows[161]['raw'] = rows[161]['raw'], rows[160]['raw']
        with self.assertRaisesRegex(ValueError, 'reordered'):
            coverage(rows)


if __name__ == '__main__':
    unittest.main()
