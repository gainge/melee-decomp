"""Reject wrong fighter domains and misleading conditioned-input records."""
import struct
import unittest
from audit_paired_probe import validate_object, validate_pads


def object_fixture():
    gobj = bytearray(56)
    gobj[:2] = b'\x00\x04'
    gobj[7] = 4
    struct.pack_into('>I', gobj, 44, 0x81100000)
    return {'player': struct.pack('>4I', 2, 24, 0, 0).hex(), 'gobj': gobj.hex(),
            'gobj_pointer': '81000000', 'fighter_pointer': '81100000',
            'entity_address': '80453130', 'fighter_header': struct.pack('>4I', 0x81000000, 23, 7, 0).hex(),
            'fighter': {'kind': '00000017', 'controller': '00'}, 'stage': '00000038', 'targets': '000a000a'}


class PairedProbeTests(unittest.TestCase):
    def test_nonfighter_object_rejected(self):
        g = object_fixture()
        validate_object(g)
        g['gobj'] = '0003' + g['gobj'][4:]
        with self.assertRaisesRegex(ValueError, 'classifier'):
            validate_object(g)

    def test_wrong_player_rejected(self):
        g = object_fixture()
        data = bytearray.fromhex(g['fighter_header'])
        data[12] = 1
        g['fighter_header'] = data.hex()
        with self.assertRaisesRegex(ValueError, 'player/controller'):
            validate_object(g)

    def test_copy_press_without_held_input_rejected(self):
        row = {'raw': bytes(48).hex(), **{key: bytes(272).hex() for key in ('master', 'copy', 'game')}}
        validate_pads(row)
        data = bytearray(272)
        struct.pack_into('>I', data, 8, 0x1000)
        row['copy'] = data.hex()
        with self.assertRaisesRegex(ValueError, 'neutral input/history'):
            validate_pads(row)


if __name__ == '__main__':
    unittest.main()
