"""Reject misleading CSS readiness and controller/cursor observations."""
import struct
import unittest
from audit_css_probe import decode


def example():
    flags = bytearray(16)
    flags[9] = 1
    flags[11] = 1
    cursor = bytearray(20)
    struct.pack_into('>I', cursor, 0, 0x81000000)
    struct.pack_into('>ff', cursor, 12, -20.0, 0.0)
    doors = bytearray(144)
    doors[14] = 18
    copy = bytearray(272)
    struct.pack_into('>I', copy, 8, 0x1000)
    return {'label': 'start_ready_test', 'route': '0f0f01000000',
            'flags': flags.hex(), 'cursor': cursor.hex(), 'doors': doors.hex(),
            'model': bytes(24).hex(), 'copy': copy.hex(), 'master': copy.hex(), 'game': copy.hex(),
            'trigger_r7': '00001000', 'cursor_pointer': '81000100',
            'cursor_backlink': '81000100', 'model_pointer': '81000200'}


class CSSProbeTests(unittest.TestCase):
    def test_false_ready_flag_rejected(self):
        row = example()
        self.assertEqual(decode(row)['selected_icon'], 18)
        flags = bytearray.fromhex(row['flags'])
        flags[11] = 0
        row['flags'] = flags.hex()
        with self.assertRaisesRegex(ValueError, 'Ready flag inconsistent'):
            decode(row)

    def test_wrong_controller_source_rejected(self):
        row = example()
        row['copy'] = bytes(272).hex()
        with self.assertRaisesRegex(ValueError, 'trigger not sourced'):
            decode(row)

    def test_cursor_backlink_rejected(self):
        row = example()
        row['cursor_backlink'] = '81000300'
        with self.assertRaisesRegex(ValueError, 'backlink mismatch'):
            decode(row)


if __name__ == '__main__':
    unittest.main()
