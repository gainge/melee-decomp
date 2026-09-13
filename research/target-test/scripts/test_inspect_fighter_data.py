"""Synthetic boundary regressions; no extracted game files are required."""
import struct
import unittest

from inspect_fighter_data import Archive


def make_archive(body=None, relocations=(0,)):
    # Two equivalent pointer words, but only the first is declared relocatable.
    if body is None:
        body = struct.pack('>II', 8, 8) + b'hello\0'
    tables = b''.join(struct.pack('>I', offset) for offset in relocations)
    tables += struct.pack('>II', 0, 0)
    names = b'fixture_root\0'
    size = 32 + len(body) + len(tables) + len(names)
    return struct.pack('>5I4s2I', size, len(body), len(relocations), 1, 0,
                       b'001\0', 0, 0) + body + tables + names


class FighterArchiveTests(unittest.TestCase):
    def test_registered_pointer_resolves_big_endian_body_offset(self):
        archive = Archive(make_archive())
        self.assertEqual(archive.public('fixture_root'), 0)
        self.assertEqual(archive.pointer(0), 8)
        self.assertEqual(archive.string(archive.pointer(0)), 'hello')
        self.assertEqual(archive.read(0, 'II'), (8, 8))

    def test_valid_pointer_value_requires_registered_slot(self):
        archive = Archive(make_archive())
        with self.assertRaisesRegex(ValueError, 'absent from relocation'):
            archive.pointer(4)

    def test_registered_pointer_cannot_reference_outside_body(self):
        for target in (14, 0xffffffff):
            body = struct.pack('>II', target, 8) + b'hello\0'
            with self.subTest(target=target):
                archive = Archive(make_archive(body))
                with self.assertRaisesRegex(ValueError, 'outside archive body'):
                    archive.pointer(0)

    def test_body_bounds_do_not_allow_reading_tables(self):
        archive = Archive(make_archive())
        for offset, length in [(-1, 1), (0, -1), (archive.size, 1),
                               (archive.size - 1, 2), (archive.size + 1, 0)]:
            with self.subTest(offset=offset, length=length):
                with self.assertRaisesRegex(ValueError, 'outside archive body'):
                    archive.span(offset, length)
        self.assertEqual(archive.span(archive.size, 0), b'')
        self.assertEqual(archive.span(archive.size - 1, 1), b'\0')
        with self.assertRaises(ValueError):
            archive.read(archive.size - 3, 'I')

    def test_string_must_terminate_inside_body(self):
        # Tables and public-symbol names contain NULs; none may terminate this string.
        archive = Archive(make_archive(struct.pack('>II', 8, 8) + b'hello'))
        with self.assertRaisesRegex(ValueError, 'unterminated archive string'):
            archive.string(8)

    def test_truncated_archive_rejected_before_field_access(self):
        valid = make_archive()
        for data in (b'', valid[:31], valid[:-1]):
            with self.subTest(length=len(data)):
                with self.assertRaises(ValueError):
                    Archive(data)

    def test_malformed_tables_and_relocation_slot_rejected(self):
        invalid_count = bytearray(make_archive())
        struct.pack_into('>I', invalid_count, 8, 0xffffffff)
        for data in (bytes(invalid_count), make_archive(relocations=(14,))):
            with self.subTest(data=data):
                with self.assertRaises(ValueError):
                    Archive(data)

    def test_missing_public_symbol_rejected(self):
        with self.assertRaisesRegex(ValueError, 'expected one named public symbol'):
            Archive(make_archive()).public('missing')


if __name__ == '__main__':
    unittest.main()
