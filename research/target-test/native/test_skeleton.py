#!/usr/bin/env python3
"""Analytic hierarchy tests, malformed inputs and optional real Pichu checks."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import unittest

from prepare_skeleton import convert_skeleton, NONE

EXE = Path('build/native-skeleton/skeleton').resolve()
ASSET_ROOT = REFERENCE = None
REAL_RESULTS = {}


def joint(child=NONE, sibling=NONE, flags=8, rotation=(0., 0., 0.),
          scale=(1., 1., 1.), position=(0., 0., 0.)):
    return struct.pack('<4I21f', flags, child, sibling, 0,
                       *rotation, *scale, *position, *((0.,) * 12))


def package(joints, tracks=None):
    if tracks is None:
        tracks = [(0, 5, bytes([0x12, 0, 2, 4]))]  # Root X: 0,2,4.
    motion = bytearray(b'BTTANM1\0' + struct.pack('<IIf', len(joints), len(tracks), 10.))
    for node, channel, stream in tracks:
        motion += struct.pack('<4I', node, channel | (128 << 8) | (128 << 16), len(stream), 0)
        motion += stream
    return b'BTTJNT1\0' + struct.pack('<4I', len(joints), 1, 0, len(motion)) + b''.join(joints) + motion


class SkeletonTests(unittest.TestCase):
    def execute(self, payload, samples=3, trace=True):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'skeleton.bin'
            path.write_bytes(payload)
            return subprocess.run([str(EXE), str(path), str(samples),
                                   *(['--trace'] if trace else [])],
                                  capture_output=True, text=True, timeout=20)

    def matrices(self, payload, samples=3):
        result = self.execute(payload, samples)
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(rows[-1]['live_objects_after_teardown'], 0)
        return {(row['tick'], row['joint']):
                [struct.unpack('<f', struct.pack('<I', bits))[0] for bits in row['matrix_bits']]
                for row in rows[:-1]}

    def assertMatrix(self, actual, expected):
        self.assertEqual(len(actual), 12)
        for a, b in zip(actual, expected):
            self.assertAlmostEqual(a, b, delta=1e-6)

    def test_parent_animation_dirties_descendants(self):
        rows = self.matrices(package([joint(child=1), joint(position=(1., 2., 3.))]))
        for tick in range(3):
            self.assertMatrix(rows[tick, 1], [1, 0, 0, 1 + tick * 2, 0, 1, 0, 2, 0, 0, 1, 3])

    def test_child_rotation_and_parent_nonuniform_scale(self):
        # Classical scale: parent * child; this exercises in-place SDK concat.
        rows = self.matrices(package([
            joint(child=1, scale=(2., 3., 4.)),
            joint(rotation=(0., 0., math.pi / 2), position=(1., 2., 3.)),
        ]), 1)
        self.assertMatrix(rows[0, 1], [0, -2, 0, 2, 3, 0, 0, 6, 0, 0, 4, 12])

    def test_nonclassical_scale_compensation(self):
        # Keep these two joints unanimated: binding a type-1 tree deliberately
        # sets CLASSICAL_SCALE on animated joints. Animate a separate sibling.
        rows = self.matrices(package([
            joint(child=1, flags=0, scale=(2., 3., 4.)),
            joint(sibling=2, flags=0, rotation=(0., 0., math.pi / 2)),
            joint(),
        ], [(2, 5, bytes([0x12, 0, 2, 4]))]), 1)
        self.assertMatrix(rows[0, 1], [0, -3, 0, 0, 2, 0, 0, 0, 0, 0, 4, 0])

    def test_distinct_tracks_bind_to_distinct_joints(self):
        rows = self.matrices(package([joint(child=1), joint()], [
            (0, 5, bytes([0x12, 0, 2, 4])),
            (1, 6, bytes([0x12, 0, 2, 6])),
        ]))
        self.assertMatrix(rows[1, 1], [1, 0, 0, 2, 0, 1, 0, 3, 0, 0, 1, 0])

    def test_unsupported_and_malformed(self):
        good = package([joint(child=1), joint()])
        cases = {
            'magic': b'BADMAGIC' + good[8:],
            'truncated': good[:-1],
            'trailing': good + b'\0',
            'instance': package([joint(flags=0x1000)]),
            'IK': package([joint(flags=1 << 21)]),
            'quaternion': package([joint(flags=1 << 17)]),
            'out_of_range_child': package([joint(child=2), joint()]),
            'cycle': package([joint(child=0)]),
            'shared_child': package([joint(child=1, sibling=1), joint()]),
            'unreachable': package([joint(), joint()]),
            'zero_scale': package([joint(scale=(0., 1., 1.))]),
            'nonfinite': package([joint(position=(math.nan, 0., 0.))]),
            'path_channel': package([joint()], [(0, 4, bytes([0x12, 0, 2, 4]))]),
            'particle_channel': package([joint()], [(0, 40, bytes([0x12, 0, 2, 4]))]),
        }
        for name, payload in cases.items():
            with self.subTest(name=name):
                result = self.execute(payload)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('native:', result.stderr)

    def test_real_pichu(self):
        if ASSET_ROOT is None:
            self.skipTest('supply --asset-root for Pichu assets')
        payload, metadata = convert_skeleton(ASSET_ROOT)
        first = self.execute(payload, 181)
        second = self.execute(payload, 181)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        summary = json.loads(first.stdout.splitlines()[-1])
        self.assertEqual(summary['joints'], 46)
        self.assertEqual(summary['tracks'], 107)
        self.assertEqual(summary['matrices'], 46 * 181)
        self.assertEqual(summary['inverse_bind_matrices'], metadata['inverse_bind_matrices'])
        self.assertEqual(summary['live_objects_after_teardown'], 0)
        REAL_RESULTS.update(asset=metadata, execution=summary,
                            trace_sha256=hashlib.sha256(first.stdout.encode()).hexdigest(),
                            fresh_process_repeat_equal=True)
        if REFERENCE is not None:
            # Existing original-DOL capture contains topology, not matrices.
            raw = REFERENCE.read_bytes()
            captured = json.loads(raw)['records']['joint_points']
            def index(ref):
                if ref is None:
                    return -1
                name = ref['id']
                return 0 if name.endswith('/root_joint') else int(re.search(r'/part/(\d+)/joint$', name)[1])
            for record in captured:
                expected = []
                for node in record['nodes']:
                    links = {f['offset']: f.get('reference') for f in node['links_flags']}
                    expected.append([index(links[4]), index(links[8]), index(links[0])])
                self.assertEqual(summary['topology'], expected)
            REAL_RESULTS['reference_topology'] = {'sha256': hashlib.sha256(raw).hexdigest(),
                                                  'captures_matched': len(captured),
                                                  'scope': 'links only; not matrix parity'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=EXE)
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--reference-joints', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    EXE, ASSET_ROOT, REFERENCE = args.executable.resolve(), args.asset_root, args.reference_joints
    result = unittest.main(argv=[__file__], verbosity=2, exit=False).result
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps({'scope': 'native skeleton; no gameplay or Dolphin matrix parity',
                                          'successful': result.wasSuccessful(), 'tests_run': result.testsRun,
                                          'skipped': len(result.skipped), 'real_pichu': REAL_RESULTS}, indent=2) + '\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
