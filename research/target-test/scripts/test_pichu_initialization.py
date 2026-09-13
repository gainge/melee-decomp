"""Reject reference corpora with missing ticks or inconsistent guest payloads."""
import json
import struct
import tempfile
import unittest
from pathlib import Path
from audit_gdb_inputs import digest
from audit_pichu_initialization import audit


def fixture(root, *, counters=(1, 2), wrong_backlink=False, wrong_rng=False):
    rows = []
    events = []
    def pair(address, length, value):
        query = 'm' + format(address, 'x') + ',' + format(length, 'x')
        events.extend([{'direction': 'send', 'body': query}, {'direction': 'receive', 'body': value}])
    for tick in counters:
        row = {'route': '0f0f01010000', 'counters': struct.pack('>III', tick, tick, tick).hex(),
               'player': struct.pack('>4I', 2, 24, 0, 0).hex(), 'stage': '00000038',
               'targets': '000a000a', 'match': bytes(48).hex(), 'rng': '12345678',
               'fighter': {'kind': '00000017', 'action': '0000000e', 'position': bytes(12).hex(),
                           'velocity': bytes(12).hex(), 'animation': bytes(4).hex(), 'controller': '00'}}
        rows.append(row)
        pair(0x801A4FF0, 4, '481d924d')
        for address, length, key in [(0x80479D30, 6, 'route'), (0x80479D58, 12, 'counters'),
            (0x80453080, 16, 'player'), (0x8049E750, 4, 'stage'), (0x8049ED9A, 4, 'targets'), (0x8046B6A0, 48, 'match')]:
            pair(address, length, row[key])
        pair(0x80453130, 4, '81000000')
        pair(0x8100002C, 4, '81100000')
        pair(0x81100000, 4, '81000004' if wrong_backlink else '81000000')
        pair(0x81100004, 4, '00000017')
        for offset, length, key in [(4, 4, 'kind'), (16, 4, 'action'), (176, 12, 'position'), (128, 12, 'velocity'), (2196, 4, 'animation'), (1562, 1, 'controller')]:
            pair(0x81100000 + offset, length, row['fighter'][key])
        pair(0x804D5F94, 4, '804d5f90')
        pair(0x804D5F90, 4, '87654321' if wrong_rng else row['rng'])
    (root / 'input.dtm').write_bytes(b'synthetic fixture')
    (root / 'result.json').write_text(json.dumps({'status': 'pichu_initialization_capture_pass',
        'runtime_closed': True, 'movie_sha256': digest(root / 'input.dtm'), 'samples': rows}))
    (root / 'rsp-events.json').write_text(json.dumps(events))


class PichuInitializationTests(unittest.TestCase):
    def test_missing_tick_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root)
            audit(root)
            fixture(root, counters=(1, 3))
            with self.assertRaisesRegex(ValueError, 'Nonconsecutive'):
                audit(root)

    def test_fighter_backlink_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root, wrong_backlink=True)
            with self.assertRaisesRegex(ValueError, 'fighter backlink'):
                audit(root)

    def test_rng_payload_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root, wrong_rng=True)
            with self.assertRaisesRegex(ValueError, 'RNG payload'):
                audit(root)


if __name__ == '__main__':
    unittest.main()
