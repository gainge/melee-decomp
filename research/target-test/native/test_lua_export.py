"""Export safety contracts; emulator qualification is an explicit separate run."""
import json
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import lua_export as E
from lua_inputs import parse
import run_view as V


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.route = self.root / 'route.json'
        self.value = {'schema': 'btt.route.v1', 'origin': 'absent-test-origin',
                      'pads': ['0040000080808080'] * 200}
        self.route.write_text(json.dumps(self.value))

    def prepared_context(self):
        setup = {'selection': 25, 'fighter': 25, 'stage': 46, 'costume': 0, 'port': 0}
        case = {'id': self.value['origin'], 'origin': {'initialization': {'seed': 1, 'clock': 2}},
                'artifacts': []}
        for role, content in [('movie', b'movie'), ('boundary_observations', b'{}')]:
            path = self.root / role
            path.write_bytes(content)
            case['artifacts'].append({'role': role, 'path': str(path), 'sha256': E.sha(content)})
        case['artifacts'].append({'role': 'game', 'path': str(self.root / 'game.iso'), 'sha256': 'game'})
        case_path = self.root / 'case.json'
        case_path.write_text(json.dumps(case))
        stack = ExitStack()
        stack.enter_context(patch.object(V, 'origin_case', return_value=case_path))
        stack.enter_context(patch.object(E.R, 'Origin', return_value=SimpleNamespace(
            id=self.value['origin'], setup=setup, seed=1, clock=2)))
        stack.enter_context(patch.object(V, 'pairing_of_setup', return_value=('ganondorf', 'fox-targets')))
        stack.enter_context(patch.object(E.L, 'runtime', return_value=(self.root, {'identity': 'runtime-a'})))
        stack.enter_context(patch.object(E, 'reference', return_value=({'kind': 'observed_reference',
                            'endpoint': {'outcome': 0}, 'files': {}}, {})))
        return stack

    def test_format_and_injection(self):
        text = '''-- metadata
local inputs = {{"idle", 1}, {'all', 2, 'ABXYZLRS', 0, 255, 128, 129},
{"sticks", 3, 1, 2, 3, 4}, {"up", 4, 255}, {"down", 5, 0},
{"left", 6, 48}, {"right", 7, 208},}; return inputs;'''
        self.assertEqual(sum(row[1] for row in parse(text)), 28)
        for bad in ('local inputs = {}; return inputs',
                    'local inputs = {{"idle", 0}}; return inputs',
                    'local inputs = {{"all", 1, "DU", 0,0,0,0}}; return inputs',
                    'local inputs = {{"sticks", 1, 256,0,0,0}}; return inputs',
                    'local inputs = {{"idle", 10001}}; return inputs',
                    'local inputs = {{"idle", 1}}; os.execute("echo bad"); return inputs',
                    'local inputs = {{"all", 1, "A", 0,0,0,0,140}}; return inputs'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(bad)

    def test_exact_endpoint(self):
        expected = {'outcome': 6, 'timer_seconds': 13, 'timer_subframes': 58, 'remaining_slots': []}
        self.assertTrue(E.compare(expected, expected)['matched'])
        for changed in ({'timer_subframes': 59}, {'outcome': 0}, {'remaining_slots': [199]}):
            self.assertFalse(E.compare(expected, expected | changed)['matched'])

    def test_snapshot_deduplication_and_missing_origin(self):
        exports = self.root / 'exports'
        first = E.prepare(self.route, root=exports, start=False)
        self.assertEqual(first['state'], 'blocked')
        self.assertIn('origin', first['message'])
        duplicate = E.prepare(self.route, root=exports, start=False)
        self.assertEqual(first['id'], duplicate['id'])
        self.value['pads'][199] = '0840000080808080'
        self.route.write_text(json.dumps(self.value))
        second = E.prepare(self.route, root=exports, start=False)
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(json.loads((exports / first['id'] / 'route.json').read_text())['pads'][199], '0040000080808080')
        with self.assertRaises(ValueError):
            E.download(first['id'], exports)
        with self.assertRaises(ValueError):
            E.job_dir('../escape', exports)

    def test_native_only_override_rejected(self):
        self.value['rng_override'] = 123
        self.route.write_text(json.dumps(self.value))
        with self.assertRaisesRegex(ValueError, 'overrides'):
            E.prepare(self.route, root=self.root / 'exports', start=False)

    def test_concurrent_requests_cache_identity_and_retry(self):
        exports = self.root / 'exports'
        with self.prepared_context():
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: E.prepare(self.route, root=exports, start=False), range(4)))
            self.assertEqual(len({row['id'] for row in results}), 1)
            first = results[0]
            self.assertEqual(first['state'], 'queued')
            with patch.object(E.L, 'runtime', return_value=(self.root, {'identity': 'runtime-b'})):
                changed = E.prepare(self.route, root=exports, start=False)
            self.assertNotEqual(first['id'], changed['id'])
            folder = exports / first['id']
            E.update(folder, 'interrupted', 'stopped')
            retry = E.prepare(self.route, root=exports, start=False, retry=True)
            self.assertEqual(retry['id'], first['id'])
            self.assertEqual(retry['state'], 'queued')
            self.assertEqual(len(list((exports / 'history').iterdir())), 1)
            with patch.object(E.L, 'runtime', side_effect=ValueError('Lua runtime missing')):
                blocked = E.prepare(self.route, root=exports, start=False)
            self.assertEqual(blocked['state'], 'blocked')
            self.assertIn('runtime missing', blocked['message'])

    def test_worker_crash_timeout_and_recovery(self):
        exports = self.root / 'exports'
        first = E.prepare(self.route, root=exports, start=False)
        folder = exports / first['id']
        E.update(folder, 'verifying', 'old worker died')
        # Avoid changing the unit-test process's priority and resource limits.
        with patch.object(E.os, 'setpriority'), patch.object(E.resource, 'setrlimit'):
            E.worker(exports)
            self.assertEqual(E.status(first['id'], exports)['state'], 'interrupted')
            E.update(folder, 'queued', 'retry')
            with patch.object(E, 'execute', side_effect=TimeoutError('bounded timeout')):
                E.worker(exports)
        current = E.status(first['id'], exports)
        self.assertEqual(current['state'], 'blocked')
        self.assertIn('bounded timeout', current['message'])

    def test_download_and_http_read_only(self):
        exports = self.root / 'exports'
        first = E.prepare(self.route, root=exports, start=False)
        folder = exports / first['id']
        table = b'local inputs = {{"idle", 1}}; return inputs'
        (folder / 'export.lua').write_bytes(table)
        E.update(folder, 'ready', 'Lua outcome verified', outcome_verified=True, lua_sha256=E.sha(table))
        server = V.make_server('127.0.0.1', 0, V.Index(self.root / 'runs'), None)
        server.export_root = exports
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with patch.object(E, 'wake') as wake, patch.object(E, 'prepare', return_value=first) as prepare:
                with urlopen(base + '/api/lua-export?id=' + first['id']) as response:
                    self.assertEqual(json.load(response)['state'], 'ready')
                with urlopen(base + '/api/lua-export/download?id=' + first['id']) as response:
                    self.assertEqual(response.read(), table)
                    self.assertIn('attachment;', response.headers['Content-Disposition'])
                prepare.assert_not_called()
                wake.assert_not_called()
                with patch.object(V, 'allowed_roots', return_value=[self.root]):
                    request = Request(base + '/api/lua-export', data=json.dumps({'path': str(self.route)}).encode(),
                                      headers={'Content-Type': 'application/json'}, method='POST')
                    with urlopen(request) as response:
                        self.assertEqual(response.status, 202)
                    prepare.assert_called_once()
                    request.add_header('Origin', 'https://unrelated.example')
                    with self.assertRaises(HTTPError) as error:
                        urlopen(request)
                    self.assertEqual(error.exception.code, 403)
                    error.exception.close()
            (folder / 'export.lua').write_bytes(table + b'\n-- changed')
            with self.assertRaisesRegex(ValueError, 'changed'):
                E.download(first['id'], exports)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
