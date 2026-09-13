"""Synthetic fixtures only: no original game assets."""
import struct
import unittest

from inspect_assets import parse_dat


def archive():
    body = b"\0" * 8
    tables = struct.pack(">I2I", 4, 0, 0)
    names = b"map_head\0"
    size = 32 + len(body + tables + names)
    return struct.pack(">5I4s2I", size, len(body), 1, 1, 0, b"001\0", 0, 0) + body + tables + names


class ArchiveInspectionTests(unittest.TestCase):
    def test_big_endian_symbol_and_relocation(self):
        result = parse_dat(archive())
        self.assertEqual(result["relocation_count"], 1)
        self.assertEqual(result["public_symbols"], [{"name": "map_head", "data_offset": 0}])

    def test_truncation_and_wrong_size(self):
        for data in [b"", archive()[:31], archive()[:-1]]:
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                parse_dat(data)

    def test_invalid_tables_and_offsets(self):
        for position, value in [(8, 0xffffffff), (40, 8), (44, 8), (48, 100)]:
            data = bytearray(archive())
            struct.pack_into(">I", data, position, value)
            with self.subTest(position=position), self.assertRaises(ValueError):
                parse_dat(data)

    def test_unterminated_name(self):
        data = bytearray(archive())
        data[-1] = 65
        with self.assertRaises(ValueError):
            parse_dat(data)


if __name__ == "__main__":
    unittest.main()
