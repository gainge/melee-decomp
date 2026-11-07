import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import check_local


def digest(data):
    return hashlib.sha256(data).hexdigest()


class CheckLocalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        tt = self.root / 'research/target-test'
        self.local = tt / 'local'
        for entry, _ in check_local.ESSENTIAL:
            path = self.local / entry
            if entry.endswith('.json'):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('{}')
            else:
                path.mkdir(parents=True, exist_ok=True)
        asset = b'dat'
        (self.local / 'extracted/files/A.dat').write_bytes(asset)
        dol = b'dol'
        (self.root / 'orig/GALE01/sys').mkdir(parents=True)
        (self.root / 'orig/GALE01/sys/main.dol').write_bytes(dol)
        (tt / 'manifests').mkdir()
        (tt / 'manifests/assets.json').write_text(json.dumps({
            'expected_dol_sha1': hashlib.sha1(dol).hexdigest(),
            'assets': [{'path': 'files/A.dat', 'size': len(asset), 'sha256': digest(asset)}]}))
        self.reference = self.local / 'captures/trial/result.json'
        self.reference.parent.mkdir(parents=True)
        self.reference.write_bytes(b'reference')
        dolphin = self.local / 'dolphin-stable/Dolphin.exe'
        dolphin.write_bytes(b'exe')
        recipe = b'recipe'
        (self.local / 'qualified-recipes' / digest(recipe)).write_bytes(recipe)
        # Recorded by another checkout, as frozen cases are.
        case = {'artifacts': [
            {'role': 'boundary_observations', 'sha256': digest(b'reference'),
             'path': '/mnt/c/elsewhere/research/target-test/local/captures/trial/result.json'},
            {'role': 'definitions', 'sha256': digest(recipe),
             'path': '/old/research/target-test/native/definitions.py'},
            {'role': 'dolphin', 'sha256': digest(b'exe'),
             'path': 'C:\\old\\research\\target-test\\local\\dolphin-stable\\Dolphin.exe'},
            {'role': 'game', 'sha256': '0' * 64, 'path': 'C:/ISOs/game.iso'}]}
        self.case = self.local / 'phase5/case.json'
        self.case.write_text(json.dumps(case))
        (tt / 'native/coverage').mkdir(parents=True)
        self.floors = tt / 'native/coverage/ratchet-floors.json'
        self.write_floor(digest(self.case.read_bytes()))

    def write_floor(self, case_sha256):
        self.floors.write_text(json.dumps({'cases': [
            {'id': 'case', 'case_file': 'research/target-test/local/phase5/case.json',
             'case_sha256': case_sha256}]}))

    def test_complete_data_passes(self):
        report = check_local.check(self.root)
        self.assertEqual(report.errors, [])
        self.assertEqual(report.warnings, [])
        self.assertIn('ratchet cases: 1/1 complete', report.notes)
        self.assertIn('not checked (outside the checkout): game', report.notes)

    def test_changed_reference_fails(self):
        self.reference.write_bytes(b'changed')
        errors = check_local.check(self.root).errors
        self.assertEqual(len(errors), 1)
        self.assertIn('boundary_observations differs', errors[0])
        self.assertEqual(check_local.check(self.root, sizes_only=True).errors, [])

    def test_changed_case_and_asset_fail(self):
        self.write_floor('0' * 64)
        (self.local / 'extracted/files/A.dat').write_bytes(b'xyz')
        errors = check_local.check(self.root).errors
        self.assertTrue(any('case file differs' in e for e in errors))
        self.assertTrue(any('asset differs' in e for e in errors))

    def test_missing_entries_split_by_need(self):
        (self.local / 'search').rmdir()
        (self.local / 'dolphin-stable/Dolphin.exe').unlink()
        report = check_local.check(self.root)
        self.assertEqual(report.errors, [])
        self.assertTrue(any('local/search' in w for w in report.warnings))
        self.assertTrue(any('evidence-only artifact missing' in w for w in report.warnings))
        (self.local / 'phase3').rmdir()
        self.assertTrue(any('local/phase3' in e for e in check_local.check(self.root).errors))

    def test_dangling_symlink_and_missing_local(self):
        moved = self.root / 'moved'
        self.local.rename(moved)
        self.assertTrue(any('is missing' in e for e in check_local.check(self.root).errors))
        self.local.symlink_to(self.root / 'nowhere')
        self.assertTrue(any('dangling symlink' in e for e in check_local.check(self.root).errors))


if __name__ == '__main__':
    unittest.main()
