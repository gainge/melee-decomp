"""Synthetic course structures only; no extracted game assets are required."""
import struct
import unittest

from inspect_courses import inspect


HEADER_SIZE = 32
COLLISION = 0
MAP_HEAD = 48
VERTICES = 64
LINES = 80
JOINTS = 96
MAPPINGS = 136
PAIRS = 148
OBJECTS = 156
JOINT_ROOT = 208
BODY_SIZE = 212


def course_archive():
    """Smallest useful fixture for the fields this bounded decoder inspects.

    One floor connects two vertices. One collision joint owns it. Declared
    target/flipper semantic mappings share a placeholder root descriptor;
    this intentionally does not claim to encode a runnable game stage.
    """
    body = bytearray(BODY_SIZE)
    struct.pack_into('>IiIi', body, COLLISION, VERTICES, 2, LINES, 1)
    struct.pack_into('>10h', body, COLLISION + 16,
                     0, 1, -1, 0, -1, 0, -1, 0, -1, 0)
    struct.pack_into('>Ii', body, COLLISION + 36, JOINTS, 1)
    struct.pack_into('>IiIi', body, MAP_HEAD, MAPPINGS, 1, OBJECTS, 1)
    struct.pack_into('>4f', body, VERTICES, -1.0, 0.0, 1.0, 0.0)
    struct.pack_into('>2H4h2H', body, LINES, 0, 1, -1, -1, -1, -1, 0, 0)
    struct.pack_into('>10h', body, JOINTS,
                     0, 1, -1, 0, -1, 0, -1, 0, -1, 0)
    struct.pack_into('>4f2h', body, JOINTS + 20, -1.0, 0.0, 1.0, 0.0, 0, 2)
    struct.pack_into('>IIi', body, MAPPINGS, JOINT_ROOT, PAIRS, 2)
    struct.pack_into('>4h', body, PAIRS, 0, 199, 1, 252)
    struct.pack_into('>I', body, OBJECTS, JOINT_ROOT)
    relocation_slots = [0, 8, 36, 48, 56, 136, 140, 156]
    relocations = struct.pack('>8I', *relocation_slots)
    symbols = struct.pack('>4I', COLLISION, 0, MAP_HEAD, len(b'coll_data\0'))
    names = b'coll_data\0map_head\0'
    payload = body + relocations + symbols + names
    header = struct.pack('>5I4s2I', HEADER_SIZE + len(payload), BODY_SIZE,
                         len(relocation_slots), 2, 0, b'001B', 0, 0)
    return header + payload


def changed(fmt, body_offset, value):
    data = bytearray(course_archive())
    struct.pack_into('>' + fmt, data, HEADER_SIZE + body_offset, value)
    return data


class CourseInspectionTests(unittest.TestCase):
    def test_minimal_valid_course(self):
        result = inspect(course_archive())
        self.assertEqual(result['public_symbols'], ['coll_data', 'map_head'])
        self.assertEqual(result['collision']['vertices'], 2)
        self.assertEqual(result['collision']['lines'], 1)
        self.assertEqual(result['collision']['joints'], 1)
        self.assertEqual(result['collision']['line_sections']['floor'],
                         {'start': 0, 'count': 1})
        self.assertEqual(result['target_slots_present'], [199])
        self.assertEqual(result['flipper_slots_present'], [252])
        self.assertEqual(result['map_objects'], [{
            'map_id': 0, 'joint_root_present': True,
            'joint_animation_table_present': False,
            'material_animation_table_present': False,
            'shape_animation_table_present': False,
        }])

    def test_collision_pointer_outside_body(self):
        for pointer_field in [COLLISION, COLLISION + 8, COLLISION + 36]:
            with self.subTest(pointer_field=pointer_field):
                with self.assertRaisesRegex(ValueError, 'array outside DAT body'):
                    inspect(changed('I', pointer_field, BODY_SIZE))

    def test_nonfinite_vertex(self):
        for value in [float('nan'), float('inf'), -float('inf')]:
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, 'non-finite collision vertex'):
                    inspect(changed('f', VERTICES, value))

    def test_invalid_line_endpoints(self):
        for offset in [LINES, LINES + 2]:
            with self.subTest(offset=offset):
                with self.assertRaisesRegex(ValueError, 'invalid collision line reference'):
                    inspect(changed('H', offset, 2))

    def test_invalid_line_adjacency(self):
        for offset in [LINES + 4, LINES + 6, LINES + 8, LINES + 10]:
            for value in [-2, 1]:
                with self.subTest(offset=offset, value=value):
                    with self.assertRaisesRegex(ValueError, 'invalid collision line reference'):
                        inspect(changed('h', offset, value))

    def test_truncated_archive(self):
        with self.assertRaises(ValueError):
            inspect(course_archive()[:-1])


if __name__ == '__main__':
    unittest.main()
