#!/usr/bin/env python3
"""Check original Wait selection and the bounded selected-motion handoff."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from prepare_fighter import convert_fighter
from prepare_wait import convert_wait
from test_fighter import synthetic

EXE = Path('build/native-skeleton/skeleton').resolve()
ASSET_ROOT = None
RESULTS = {}


def synthetic_wait():
    choices = ((2, 70), (3, 20), (4, 10), (-1, -1))
    return (b'BTTJNT3\0' + synthetic()[8:] + b'BTTWAIT1' +
            struct.pack('<I', 4) + b''.join(struct.pack('<ii', *row) for row in choices))


class WaitTests(unittest.TestCase):
    def run_package(self, payload, samples, *args):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'wait.bin'
            path.write_bytes(payload)
            return subprocess.run([str(EXE), str(path), str(samples), *args],
                                  capture_output=True, text=True, timeout=20)

    def test_bad_choice_tables_are_rejected(self):
        good = synthetic_wait()
        cases = {'truncated': good[:-1],
                 'bad_magic': good.replace(b'BTTWAIT1', b'BTTBAD01'),
                 'bad_count': good[:-36] + struct.pack('<I', 3) + good[-32:],
                 'bad_weight': good[:-28] + struct.pack('<i', 69) + good[-24:]}
        for name, payload in cases.items():
            with self.subTest(name=name):
                result = self.run_package(payload, 1)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('native:', result.stderr)

    def test_bad_selected_motions_are_rejected(self):
        if ASSET_ROOT is None:
            self.skipTest('supply --asset-root for Pichu assets')
        good, _ = convert_wait(ASSET_ROOT)
        script_term = good.index(b'BTTSCPT1') + 12 + 8 + 52 - 4
        script_start = good.index(b'BTTSCPT1') + 12 + 8
        subroutine_start = good.index(b'BTTSUB1\0') + 12 + 8
        cases = {'extension_length': good[:-4] + struct.pack('<I', 1),
                 'motion_count': good.replace(b'BTTMOT7\0\x02\x00\x00\x00',
                                              b'BTTMOT7\0\x03\x00\x00\x00'),
                 'part_index': good.replace(b'BTTX8D1\0\x11\x00\x00\x00',
                                            b'BTTX8D1\0\xff\x00\x00\x00'),
                 'part_map_count': good.replace(b'BTTMAP1\0\x2e\x00\x00\x00',
                                                b'BTTMAP1\0\x2d\x00\x00\x00'),
                 'subroutine_count': good.replace(b'BTTSUB1\0\x02\x00\x00\x00',
                                                  b'BTTSUB1\0\x03\x00\x00\x00'),
                 'unsupported_main_opcode': good[:script_start] + b'\xfc' +
                                            good[script_start + 1:],
                 'unsupported_subroutine_opcode': good[:subroutine_start] + b'\xfc' +
                                                  good[subroutine_start + 1:],
                 'script_terminator': good[:script_term] + b'\x01' + good[script_term + 1:],
                 'stage_footer': good.replace(b'BTTSTG4\0', b'BTTBAD4\0'),
                 'stage_vertex_count': good.replace(
                     b'BTTSTG4\0\x58\x00\x00\x00',
                     b'BTTSTG4\0\x59\x00\x00\x00'),
                 'truncated': good[:-1]}
        for name, payload in cases.items():
            with self.subTest(name=name):
                result = self.run_package(payload, 1, '--animation-only')
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('native:', result.stderr)

    def test_real_wait_selection_and_motion_binding(self):
        if ASSET_ROOT is None:
            self.skipTest('supply --asset-root for Pichu assets')
        wait_payload, metadata = convert_wait(ASSET_ROOT)
        pose_payload, _ = convert_fighter(ASSET_ROOT)
        self.assertEqual(metadata['wait_choices']['entries'],
                         [(2, 70), (3, 20), (4, 10), (-1, -1)])
        self.assertEqual(metadata['wait1_blend'], [6, 0])
        self.assertEqual([row['length'] for row in metadata['action_scripts']],
                         [52, 40, 40])
        self.assertEqual([row['source_offset'] for row in metadata['action_subroutines']],
                         [0x33c8, 0x33e8])
        right = self.run_package(wait_payload, 180, '--animation-only')
        repeat = self.run_package(wait_payload, 180, '--animation-only')
        left = self.run_package(wait_payload, 180, '--animation-only', '--face-left')
        pose = self.run_package(pose_payload, 180)
        unsupported = self.run_package(wait_payload, 1)
        blended = self.run_package(wait_payload, 181, '--animation-only', '--seed=1')
        selected = {id: self.run_package(wait_payload, 182, '--animation-only', f'--seed={seed}')
                    for id, seed in ((3, 600018), (4, 100003))}
        for result in (right, repeat, left, pose, *selected.values()):
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(right.stdout, repeat.stdout)
        summaries = [json.loads(result.stdout) for result in (right, left, pose)]
        self.assertEqual(summaries[0]['wait_callbacks'], 180)
        self.assertEqual(summaries[0]['scope'], 'native_wait_animation_only')
        self.assertEqual(summaries[0]['matrices'], 180 * 46)
        self.assertEqual(summaries[0]['digest'], summaries[2]['digest'])
        self.assertNotEqual(summaries[0]['digest'], summaries[1]['digest'])
        selections = {id: json.loads(result.stdout) for id, result in selected.items()}
        for id, summary in selections.items():
            self.assertEqual((summary['anim_id'], summary['first_selection_id'],
                              summary['wait_selections']), (id, id, 1))
            self.assertEqual(summary['matrices'], 182 * 46)
        self.assertEqual(len({s['digest'] for s in selections.values()}), 2)
        self.assertEqual(blended.returncode, 2, blended.stderr)
        self.assertIn('unsupported blended Wait animation request', blended.stderr)
        self.assertEqual(unsupported.returncode, 2, unsupported.stderr)
        self.assertIn('unsupported Wait action scripts', unsupported.stderr)
        RESULTS.update(asset=metadata, right=summaries[0], left=summaries[1],
                       repeat_equal=True,
                       right_stdout_sha256=hashlib.sha256(right.stdout.encode()).hexdigest(),
                       selected=selections,
                       wait1_repeat_boundary=blended.stderr.strip())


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
        args.report.write_text(json.dumps({'scope': 'original Wait selection with bounded motion binding and packaged action scripts',
                                          'successful': result.wasSuccessful(), 'tests_run': result.testsRun,
                                          'skipped': len(result.skipped), 'real_pichu': RESULTS}, indent=2) + '\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
