"""Cold-replay errors must remain attempted, unverified panel observations."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import route_quality as Q


class ReplayEvidenceTests(unittest.TestCase):
    def test_failed_replay_still_writes_attempt(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('case.json', 'suite.json', 'search.py', 'scene-start-probe'):
                (root / name).write_text('{}')
            args = SimpleNamespace(output=root, data_root=root, search=root / 'search.py',
                                   build_dir=root, asset_root=root, suite=root / 'suite.json', extra=[])
            case = dict(id='example', case='case.json', case_sha256=Q.digest(root / 'case.json'), strata=[])
            suite = dict(discovery=dict(program_ticks=100, minutes=1, workers=1,
                                        branches=1, snapshot_cap=1, checkpoints=[100]))

            def search(*args, **kwargs):
                folder = root / 'example-s11'
                folder.mkdir()
                report = dict(best_frames=50, first=dict(frames=50), program_ticks=100)
                (folder / 'report.json').write_text(json.dumps(report))
                (folder / 'log.jsonl').write_text('')
                for name in ('first', 'best'):
                    (folder / (name + '.json')).write_text('{}')
                return SimpleNamespace(returncode=0)

            with patch.object(Q.subprocess, 'run', side_effect=search), \
                    patch.object(Q.R, 'Origin', side_effect=RuntimeError('native replay failed')):
                row = Q.run_one(case, 11, args, suite)
            saved = json.loads((root / 'example-s11.metrics.json').read_text())
            self.assertEqual(saved, row)
            self.assertEqual(saved['returncode'], 0)
            for name in ('first', 'best'):
                self.assertFalse(saved[name + '_replay']['agrees'])
                self.assertEqual(saved[name + '_replay']['error']['type'], 'RuntimeError')
                self.assertIn('route_file_sha256', saved[name + '_replay'])


if __name__ == '__main__':
    unittest.main()
