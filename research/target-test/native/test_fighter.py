#!/usr/bin/env python3
"""Validate the bounded Pichu fighter pose and attribute package."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from prepare_fighter import convert_fighter
from test_skeleton import joint, package

EXE = Path('build/native-skeleton/skeleton').resolve()
ASSET_ROOT = None
RESULTS = {}


def synthetic(model_scale=0.5):
    attrs = bytearray(0x184)
    struct.pack_into('<f', attrs, 0x8C, model_scale)
    return (b'BTTJNT2\0' + package([joint()])[8:] + b'BTTFTR1\0' +
            struct.pack('<3f', 60., 0.28, 0.05) + attrs)


class FighterPoseTests(unittest.TestCase):
    def run_package(self, payload, *args, samples=1):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fighter.bin'
            path.write_bytes(payload)
            return subprocess.run([str(EXE), str(path), str(samples), *args],
                                  capture_output=True, text=True, timeout=20)

    @staticmethod
    def matrix(result):
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        return [struct.unpack('<f', struct.pack('<I', bits))[0]
                for bits in rows[0]['matrix_bits']], rows[-1]

    def test_original_scale_and_facing_affect_root_matrix(self):
        payload = synthetic()
        right = self.run_package(payload, '--trace')
        left = self.run_package(payload, '--trace', '--face-left')
        self.assertEqual(right.returncode, 0, right.stderr)
        self.assertEqual(left.returncode, 0, left.stderr)
        right_matrix, right_summary = self.matrix(right)
        left_matrix, left_summary = self.matrix(left)
        self.assertAlmostEqual(right_matrix[2], 0.5, delta=1e-6)
        self.assertAlmostEqual(right_matrix[8], -0.5, delta=1e-6)
        self.assertAlmostEqual(left_matrix[2], -0.5, delta=1e-6)
        self.assertAlmostEqual(left_matrix[8], 0.5, delta=1e-6)
        for summary, facing in ((right_summary, 1), (left_summary, -1)):
            self.assertEqual(summary['scope'], 'native_fighter_idle_pose')
            self.assertEqual((summary['motion_id'], summary['anim_id']), (14, 2))
            self.assertEqual(summary['facing'], facing)
            self.assertEqual(summary['model_scale'], 0.5)
            self.assertEqual(summary['shield_health'], 60)
            self.assertEqual(summary['live_objects_after_teardown'], 0)

    def test_rejects_bad_fighter_attributes(self):
        good = synthetic()
        cases = {'truncated': good[:-1], 'bad_footer': good.replace(b'BTTFTR1', b'BTTBAD1'),
                 'zero_model_scale': synthetic(0.), 'nonfinite_model_scale': synthetic(float('nan'))}
        for name, payload in cases.items():
            with self.subTest(name=name):
                result = self.run_package(payload)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('native:', result.stderr)

    def test_real_pichu_fighter_pose(self):
        if ASSET_ROOT is None:
            self.skipTest('supply --asset-root for Pichu assets')
        payload, metadata = convert_fighter(ASSET_ROOT)
        runs = [self.run_package(payload, samples=181),
                self.run_package(payload, samples=181),
                self.run_package(payload, '--face-left', samples=181)]
        for run in runs:
            self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(runs[0].stdout, runs[1].stdout)
        right, left = [json.loads(run.stdout) for run in (runs[0], runs[2])]
        self.assertEqual((right['joints'], right['tracks'], right['matrices']),
                         (46, 107, 46 * 181))
        self.assertEqual(right['model_scale'], metadata['fighter_data']['model_scaling'])
        self.assertEqual(right['shield_health'], metadata['fighter_data']['start_shield_health'])
        self.assertEqual(right['topology'], left['topology'])
        self.assertNotEqual(right['digest'], left['digest'])
        RESULTS.update(asset=metadata, right=right, left=left,
                       fresh_process_repeat_equal=True,
                       right_stdout_sha256=hashlib.sha256(runs[0].stdout.encode()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=EXE)
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    EXE, ASSET_ROOT = args.executable.resolve(), args.asset_root
    result = unittest.main(argv=[__file__], verbosity=2, exit=False).result
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps({'scope': 'Pichu ground Wait1 pose; no action callbacks',
                                          'successful': result.wasSuccessful(), 'tests_run': result.testsRun,
                                          'skipped': len(result.skipped), 'real_pichu': RESULTS}, indent=2) + '\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
