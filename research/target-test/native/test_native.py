#!/usr/bin/env python3
"""Analytic animation fixtures and corruption checks; no game assets required."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from prepare_assets import convert

EXE = Path('build/native-target-test/animation').resolve()
ASSET_ROOT = None
REAL_RESULTS = []


def package(stream, value_format=128, slope_format=128, nodes=1):
    header = b'BTTANM1\0' + struct.pack('<IIf', nodes, 1, 10.)
    formats = 5 | (value_format << 8) | (slope_format << 16)
    return header + struct.pack('<IIII', 0, formats, len(stream), 0) + stream


class NativeAnimationTests(unittest.TestCase):
    def execute(self, payload, ticks=3, trace=True):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fixture.bin'
            path.write_bytes(payload)
            return subprocess.run([str(EXE), str(path), str(ticks),
                                   *(['--trace'] if trace else [])],
                                  capture_output=True, text=True, timeout=10)

    def values(self, payload, ticks=3):
        result = self.execute(payload, ticks)
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = [json.loads(row) for row in result.stdout.splitlines()]
        self.assertEqual(rows[-1]['live_objects_after_teardown'], 0)
        return [struct.unpack('<f', struct.pack('<I', row['bits']))[0] for row in rows[:-1]]

    def test_linear_unsigned(self):
        # Two linear keys: 0 at frame 0, 4 at frame 2.
        self.assertEqual(self.values(package(bytes([0x12, 0, 2, 4]))), [0., 2., 4.])

    def test_linear_signed(self):
        stream = bytes([0x12]) + struct.pack('<h', -4) + bytes([2]) + struct.pack('<h', 4)
        self.assertEqual(self.values(package(stream, 32)), [-4., 0., 4.])

    def test_linear_float(self):
        stream = bytes([0x12]) + struct.pack('<f', -4.) + bytes([2]) + struct.pack('<f', 4.)
        self.assertEqual(self.values(package(stream, 0)), [-4., 0., 4.])

    def test_constant(self):
        self.assertEqual(self.values(package(bytes([0x11, 3, 2, 9]))), [3., 3., 9.])

    def test_zero_slope_hermite(self):
        self.assertEqual(self.values(package(bytes([0x13, 0, 2, 4]))), [0., 2., 4.])

    def test_explicit_slope_hermite(self):
        self.assertEqual(self.values(package(bytes([0x14, 0, 0, 2, 4, 0]))), [0., 2., 4.])

    def test_real_assets(self):
        if ASSET_ROOT is None:
            self.skipTest('supply --asset-root for local game assets')
        for fighter in ('pichu', 'falcon'):
            with self.subTest(fighter=fighter):
                payload, metadata = convert(ASSET_ROOT, fighter)
                ticks = int(metadata['duration']) + 1
                first = self.execute(payload, ticks, trace=False)
                second = self.execute(payload, ticks, trace=False)
                self.assertEqual(first.returncode, 0, first.stderr)
                self.assertEqual(second.returncode, 0, second.stderr)
                self.assertEqual(first.stdout, second.stdout)
                result = json.loads(first.stdout)
                self.assertEqual(result['tracks'], metadata['tracks'])
                self.assertEqual(result['nodes'], metadata['nodes'])
                self.assertEqual(result['live_objects_after_teardown'], 0)
                self.assertGreater(result['callbacks'], 0)
                REAL_RESULTS.append({'asset': metadata, 'execution': result,
                                     'fresh_process_repeat_equal': True})

    def test_repeat(self):
        payload = package(bytes([0x12, 0, 2, 4]))
        first, second = self.execute(payload), self.execute(payload)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)

    def test_invalid_packages(self):
        good = package(bytes([0x12, 0, 2, 4]))
        bad = {
            'magic': b'BADMAGIC' + good[8:],
            'truncated_header': good[:12],
            'truncated_payload': good[:-1],
            'trailing_data': good + b'\0',
            'no_operand': package(bytes([0x12])),
            'short_float': package(bytes([0x12, 1, 2]), 0),
            'invalid_opcode': package(bytes([0x17, 0, 2, 4])),
            'invalid_format': package(bytes([0x12, 0, 2, 4]), 255),
            'packet_overflow': package(bytes([0xf2, 255, 255, 1, 0])),
            'wait_overflow': package(bytes([0x12, 0, 255, 255, 255, 255, 1, 4])),
            'excessive_nodes': package(bytes([0x12, 0, 2, 4]), nodes=141),
        }
        for name, payload in bad.items():
            with self.subTest(name=name):
                result = self.execute(payload)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('native:', result.stderr)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=EXE)
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    EXE = args.executable.resolve()
    ASSET_ROOT = args.asset_root
    result = unittest.main(argv=[__file__], verbosity=2, exit=False).result
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps({
            'scope': 'native animation component; no Dolphin parity established',
            'successful': result.wasSuccessful(), 'tests_run': result.testsRun,
            'skipped': len(result.skipped), 'real_assets': REAL_RESULTS,
        }, indent=2) + '\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
