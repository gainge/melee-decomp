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
import lua_pare as P
from lua_inputs import parse, parse_table, render, with_pre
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

    def prepared_context(self, ibg=False):
        setup = {'selection': 25, 'fighter': 25, 'stage': 46, 'costume': 0, 'port': 0}
        case = {'id': self.value['origin'], 'origin': {'initialization': {'seed': 1, 'clock': 2}},
                'artifacts': []}
        if ibg:
            case['origin']['initialization']['ibg'] = True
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
            id=self.value['origin'], setup=setup, seed=1, clock=2, ibg=ibg, cstick=False, rng_codes=False, rules=())))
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

    def test_pre_field_grammar(self):
        main = [['idle', 1], ['right', 2, 208]]
        pre = [['sticks', 1, 168, 128, 128, 128]]
        self.assertEqual(parse_table(render(main)), (main, []))
        self.assertEqual(parse_table(render(main, pre)), (main, pre))
        self.assertEqual(parse(render(main, pre)), main)
        for text in ('local inputs = {pre = {{"right", 1, 168}}, {"idle", 1}}; return inputs',
                     'local inputs = {{"idle", 1}, pre = {{"right", 1, 168},},}\nreturn inputs'):
            with self.subTest(text=text):
                self.assertEqual(parse_table(text), ([['idle', 1]], [['right', 1, 168]]))
        self.assertEqual(parse_table('local inputs = {{"idle", 1}, pre = {}}; return inputs'), ([['idle', 1]], []))
        for bad in ('local inputs = {{"idle", 1}, pre = {{"idle", 85}}}; return inputs',
                    'local inputs = {{"idle", 1}, pre = {{"idle", 1}}, pre = {{"idle", 1}}}; return inputs',
                    'local inputs = {{"idle", 1}, pre = {{"all", 1, "DU", 0,0,0,0}}}; return inputs',
                    'local inputs = {{"idle", 1}, post = {{"idle", 1}}}; return inputs',
                    'local inputs = {{"idle", 1}, pre = {{"idle", 1}} {"idle", 1}}; return inputs',
                    'local inputs = {pre = {{"idle", 1}}}; return inputs'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_table(bad)

    def test_pre_is_added_to_a_saver_table_as_its_last_field(self):
        body = 'local inputs = {\n{"idle", 3},\n{"right", 1, 208}\n}\nreturn inputs'
        self.assertEqual(with_pre(body, []), body)
        joined = with_pre(body, [['right', 1, 168]])
        self.assertEqual(joined, 'local inputs = {\n{"idle", 3},\n{"right", 1, 208},\npre = {\n{"right", 1, 168},\n},\n}\n'
                                 'return inputs')
        self.assertEqual(parse_table(joined), ([['idle', 3], ['right', 1, 208]], [['right', 1, 168]]))
        with self.assertRaisesRegex(ValueError, 'already'):
            with_pre(joined, [['idle', 1]])

    def test_pre_run_samples_are_checked_against_the_hook(self):
        def row(tick, x):
            master = bytearray(272)
            master[24] = x
            data = {'tick': tick, 'raw': bytes(12).hex(), 'master': master.hex(), 'gameplay': {'input_saver_count': 2 * tick}}
            data['gameplay']['input_saver_last'] = E.saver_sample(data).hex()
            return data
        rows = [row(tick, 40 if tick >= 83 else 0) for tick in range(1, 90)]
        rows[-1]['gameplay']['input_saver_count'] = rows[-2]['gameplay']['input_saver_count'] + 2
        self.assertNotIn('pre=', E.extraction_request({'samples': rows}))
        request = E.extraction_request({'samples': rows}, pre_from=82)
        high, low = E.saver_sample(rows[83]), E.saver_sample(rows[81])
        self.assertTrue(request.endswith(',pre={{%d,%d},{%d,%d},{%d,%d}}}' % (
            int.from_bytes(low[:4], 'big'), int.from_bytes(low[4:], 'big'),
            *(int.from_bytes(high[:4], 'big'), int.from_bytes(high[4:], 'big')) * 2)), request)
        rows[82]['gameplay']['input_saver_last'] = '0040000080808080'
        with self.assertRaisesRegex(ValueError, 'tick 83'):
            E.extraction_request({'samples': rows}, pre_from=82)

    def test_replay_failure_names_pre_run_ticks_first(self):
        follows = {'ticks': 393, 'targets': True, 'positions': 393}
        matched, changed = {'matched': True, 'differences': {}}, {'matched': False, 'differences': {
            'outcome': {'expected': 6, 'observed': 4}}}
        self.assertIsNone(E.replay_failure(matched, follows, [84], 1))
        self.assertEqual(E.replay_failure(changed, follows, [], 0),
                         'Lua replay changed the outcome, timer or targets: {"outcome": {"expected": 6, "observed": 4}}')
        message = E.replay_failure(changed, follows, [76, 77, 78, 84], 9)
        self.assertTrue(message.startswith("The route has inputs before tick 85 (ticks 76-78, 84); the table's pre "
                                           'field plays ticks 76-84. Lua replay changed the outcome'), message)
        self.assertIn('reads them all as neutral', E.replay_failure(changed, follows, [3], 0))
        self.assertIn('stands where', E.replay_failure(matched, follows | {'positions': 300}, [84], 1))
        self.assertNotIn('standard', message + E.replay_failure(changed, follows, [], 0))

    def test_pre_run_ticks_are_the_non_neutral_pads_before_run_start(self):
        neutral = object()
        pads = [neutral] * 80 + ['held'] * 2 + [neutral] + ['held'] + ['gameplay'] * 10
        self.assertEqual(E.pre_run_ticks(pads, neutral), [81, 82, 84])
        self.assertEqual(E.pre_run_ticks([neutral] * 100, neutral), [])

    def test_pare_lua_upload_is_reserialized_as_data(self):
        source = '-- ignored\rerror("do not run")\nlocal inputs = {{"idle", 1}}; return inputs'
        commands, pre, header = P.read_table(source)
        self.assertEqual((header, pre), ({}, []))
        self.assertEqual(parse(render(commands)), [['idle', 1]])
        self.assertNotIn('error', render(commands))
        with self.assertRaisesRegex(ValueError, 'Start'):
            P.read_table(render([['all', 1, 'S', 128, 128, 128, 128]]))
        with self.assertRaisesRegex(ValueError, 'Start'):
            P.read_table(render([['idle', 1]], [['all', 1, 'S', 128, 128, 128, 128]]))
        commands, pre, _ = P.read_table(render([['idle', 1]], [['right', 1, 168]]))
        self.assertEqual(parse_table(render(commands, pre)), ([['idle', 1]], [['right', 1, 168]]))

    def test_pare_lua_upload_checks_mismatch_pairing_and_modes(self):
        fighter, course = 'ganondorf', 'fox-targets'
        config = {'pairing': [fighter, course], 'setup': E.I.setup_for(fighter, course),
                  'codes': E.I.gecko_for(fighter, course, ibg=True)}
        table = render([['idle', 1]])
        text = '-- BTT playback: ' + json.dumps(config) + '\n' + table
        with self.assertRaisesRegex(ValueError, 'another fighter or course'):
            P.prepare(text, fighter, 'mario-targets', start=False)
        with self.assertRaisesRegex(ValueError, 'select the mode'):
            P.prepare(text, fighter, course, start=False)
        config['codes'] = E.X.codes_for(fighter, course, ['ucf'])
        text = '-- BTT playback: ' + json.dumps(config) + '\n' + table
        with self.assertRaisesRegex(ValueError, 'extra or unregistered'):
            P.prepare(text, fighter, course, start=False)

    def test_exact_endpoint(self):
        expected = {'outcome': 6, 'timer_seconds': 13, 'timer_subframes': 58, 'remaining_slots': []}
        self.assertTrue(E.compare(expected, expected)['matched'])
        for changed in ({'timer_subframes': 59}, {'outcome': 0}, {'remaining_slots': [199]}):
            self.assertFalse(E.compare(expected, expected | changed)['matched'])

    def test_final_frame_coverage_is_separate_from_outcome(self):
        extraction = {'recorded_frames': 878, 'appended_final': False}
        with self.assertRaisesRegex(ValueError, 'ends before'):
            E.input_coverage([['idle', 878]], extraction, 963)
        self.assertEqual(E.input_coverage([['idle', 878]], extraction, 962)['duration'], 878)
        extraction['appended_final'] = True
        commands = [['idle', 878], ['all', 1, 'A', 48, 128, 128, 128]]
        self.assertEqual(E.input_coverage(commands, extraction, 963)['duration'], 879)

    def test_final_sample_uses_observed_input_not_previous_input(self):
        previous = {'tick': 962, 'raw': bytes(48).hex(), 'master': bytes(272).hex(),
                    'gameplay': {'input_saver_count': 1923, 'input_saver_last': '0040000080808080'}}
        master = bytearray(272)
        master[24:28] = bytes.fromhex('b0d00010')
        final = {'tick': 963, 'raw': '0440b02000108c0000000000', 'master': master.hex(),
                 'gameplay': {'input_saver_count': 1923}}
        self.assertEqual(E.saver_sample(final).hex(), '08488c0030508090')
        request = E.extraction_request({'samples': [previous, final]})
        self.assertIn('append_final=true', request)
        self.assertIn(f'high={int("08488c00", 16)}', request)
        self.assertIn(f'low={int("30508090", 16)}', request)
        self.assertIn('steered=false', request)
        self.assertIn('steered=true', E.extraction_request({'samples': [previous, final]}, steered=True))
        final['gameplay']['input_saver_count'] += 2
        self.assertIn('append_final=false', E.extraction_request({'samples': [previous, final]}))
        final['gameplay']['input_saver_count'] -= 2
        previous['gameplay']['input_saver_last'] = '0840000080808080'
        with self.assertRaisesRegex(ValueError, 'reconstructed consistently'):
            E.extraction_request({'samples': [previous, final]})

    def test_input_saver_trigger_encoding_matches_captured_hook(self):
        master = bytearray(272)
        master[24] = 80
        # Captured on beam-553-01, tick 677: SDK L with analog L=140.
        previous = {'tick': 677, 'raw': '0040500000008c000000004c', 'master': master.hex(),
                    'gameplay': {'input_saver_count': 1353, 'input_saver_last': '00488c00d0808080'}}
        self.assertEqual(E.saver_sample(previous).hex(), previous['gameplay']['input_saver_last'])
        final = {'tick': 678, 'raw': bytes(48).hex(), 'master': bytes(272).hex(),
                 'gameplay': {'input_saver_count': 1353}}
        self.assertIn('append_final=true', E.extraction_request({'samples': [previous, final]}))
        for raw, packed in [('002050000000008c00000000', '0044008cd0808080'),
                            ('0060500000008c8c00000000', '004c8c8cd0808080')]:
            with self.subTest(raw=raw):
                self.assertEqual(E.saver_sample(previous | {'raw': raw}).hex(), packed)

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

    def test_ibg_export_identity(self):
        exports = self.root / 'exports'
        with self.prepared_context(ibg=True):
            job = E.prepare(self.route, root=exports, start=False)
        identity = json.loads((exports / job['id'] / 'identity.json').read_text())
        self.assertEqual(identity['codes'], E.I.gecko_for('ganondorf', 'fox-targets', ibg=True) + [E.seed_code(1)])

    def test_lua_boot_must_reach_the_origin_startup_rng(self):
        origin = SimpleNamespace()
        with patch.object(E, 'origin_startup_rng', return_value='b1357c5b'):
            E.check_startup_rng(origin, {'startup': {'rng': 'b1357c5b'}}, 'The Lua boot')
            with self.assertRaisesRegex(ValueError, "RNG 79474984, not the origin's b1357c5b"):
                E.check_startup_rng(origin, {'startup': {'rng': '79474984'}}, 'The Lua boot')

    def test_header_names_the_seed_code_only_when_present(self):
        identity = {'pairing': ['ganondorf', 'mewtwo-targets'], 'clock': 1, 'runtime': 'r',
                    'setup': {'costume': 0}, 'game': 'g', 'route': 'h', 'reference': {'kind': 'observed_reference'},
                    'codes': E.I.gecko_for('ganondorf', 'mewtwo-targets')}
        self.assertNotIn(E.SEED_NAME, E.metadata(identity, {}))
        identity['codes'] = identity['codes'] + [E.seed_code(0x5AF86E3F)]
        header = E.metadata(identity, {})
        self.assertIn('-- $Set RNG Seed\n-- C21B65BC 00000004\n-- 3C605AF8 60636E3F', header)
        self.assertIn('without it, runs that use randomness', header)

    def test_seed_code_stores_the_origin_seed_through_the_rng_pointer(self):
        code = E.seed_code(0x5AF86E3F)
        self.assertEqual(code['lines'], ['C21B65BC 00000004', '3C605AF8 60636E3F', '3C80804D 80845F94',
                                         '90640000 8001001C', '60000000 00000000'])
        for bad in (-1, 1 << 32, '1', 1.0):
            with self.assertRaisesRegex(ValueError, 'invalid RNG seed'):
                E.seed_code(bad)

    def test_playback_codes_split_into_mode_seed_and_extras(self):
        fighter, course = 'ice-climbers', 'luigi-targets'
        origin = SimpleNamespace(setup=E.I.setup_for(fighter, course), seed=0x5AF86E3F, cstick=False, ibg=False, rng_codes=False, rules=())
        codes = E.playback_codes(origin, ['ucf', 'cstick'])
        self.assertEqual(codes, E.I.gecko_for(fighter, course) + [E.seed_code(0x5AF86E3F)]
                         + E.X.codes_for(fighter, course, ['cstick', 'ucf'])[len(E.I.gecko_for(fighter, course)):])
        self.assertEqual(E.code_parts(fighter, course, codes), (False, False, 0x5AF86E3F, ['cstick', 'ucf']))
        ibg = E.playback_codes(SimpleNamespace(**vars(origin) | {'ibg': True}))
        self.assertEqual(E.code_parts(fighter, course, ibg), (True, False, 0x5AF86E3F, []))
        # Tables exported before the seed code still name only the pairing codes.
        self.assertEqual(E.code_parts(fighter, course, E.I.gecko_for(fighter, course)), (False, False, None, []))
        steered = E.playback_codes(SimpleNamespace(setup=E.I.setup_for('sheik', course), seed=1, cstick=False, ibg=False, rng_codes=True, rules=()))
        self.assertEqual(E.code_parts('sheik', course, steered), (False, True, 1, []))
        tampered = [dict(code) for code in codes]
        tampered[len(E.I.gecko_for(fighter, course))]['lines'] = ['C21B65BC 00000001', '3C605AF8 60636E3F']
        for bad in (tampered, codes[1:], ibg + [E.X.registered('ucf')],
                    codes + [{'name': 'Mine', 'lines': ['04000000 00000000']}]):
            with self.assertRaises(ValueError):
                E.code_parts(fighter, course, bad)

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
            with patch.object(E, 'launch_job', side_effect=TimeoutError('bounded timeout')):
                E.worker(exports)
        current = E.status(first['id'], exports)
        self.assertEqual(current['state'], 'blocked')
        self.assertIn('bounded timeout', current['message'])

    def test_requests_import_fresh_sources(self):
        with patch.object(E, 'LOADED_SOURCES', {}):
            with self.assertRaisesRegex(ValueError, 'code changed'):
                E.prepare(self.route, root=self.root / 'direct', start=False)
            value = V.export_request('prepare', self.root / 'fresh', path=str(self.route), build=str(V.DEFAULT_BUILD))
        self.assertEqual(value['state'], 'blocked')
        self.assertIn('absent-test-origin', value['message'])
        self.assertNotIn('code changed', value['message'])

    def test_export_sources_exclude_viewer_rendering_and_search(self):
        sources = set(E.sources())
        for name in ('native/search.py', 'native/rl_model.py', 'native/navigation.py', 'native/stage_view.py'):
            self.assertNotIn(name, sources)
        for name in ('native/route.py', 'native/runtime_backend.py', 'native/definitions.py',
                     'scripts/lua_dolphin.py', 'scripts/lua_export_runner.lua'):
            self.assertIn(name, sources)

    def test_worker_launches_current_job_code(self):
        script = self.root / 'lua_export.py'
        job = self.root / ('a' * 64)
        job.mkdir()
        marker = job / 'version'
        for version in ('one', 'two'):
            script.write_text(f'from pathlib import Path\nPath({str(marker)!r}).write_text({version!r})\n')
            with patch.object(E, '__file__', str(script)):
                E.launch_job(job)
            self.assertEqual(marker.read_text(), version)

    def test_download_and_http_read_only(self):
        exports = self.root / 'exports'
        first = E.prepare(self.route, root=exports, start=False)
        folder = exports / first['id']
        table = b'local inputs = {{"idle", 1}}; return inputs'
        (folder / 'export.lua').write_bytes(table)
        E.write_json(folder / 'format.json', {'duration': 1, 'endpoint_scene_tick': 85})
        E.update(folder, 'ready', 'Lua outcome verified', outcome_verified=True, lua_sha256=E.sha(table),
                 endpoint={'scene_ticks': 85})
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
                    prepare.assert_not_called()
                    request.add_header('Origin', 'https://unrelated.example')
                    with self.assertRaises(HTTPError) as error:
                        urlopen(request)
                    self.assertEqual(error.exception.code, 403)
                    error.exception.close()
                # The job has no runtime, so the viewer relays the runner's refusal.
                with self.assertRaises(HTTPError) as error:
                    urlopen(base + '/api/lua-export/input-runner?id=' + first['id'])
                self.assertEqual(error.exception.code, 400)
                error.exception.close()
            runtime = self.root / 'runtime'
            (runtime / 'upstream/lua').mkdir(parents=True)
            (runtime / 'upstream/lua/input_runner.lua').write_bytes(b'-- patched runner')
            identity = json.loads((folder / 'identity.json').read_text()) | {'runtime': 'r'}
            (folder / 'identity.json').write_text(json.dumps(identity))
            with patch.object(E.L, 'runtime', return_value=(runtime, {'runner_patch_sha256': 'p'})) as installed:
                self.assertEqual(E.runner(first['id'], exports), b'-- patched runner')
                installed.assert_called_with('r')
            with patch.object(E.L, 'runtime', return_value=(runtime, {})), self.assertRaisesRegex(ValueError, 'unpatched'):
                E.runner(first['id'], exports)
            (folder / 'export.lua').write_bytes(table + b'\n-- changed')
            with self.assertRaisesRegex(ValueError, 'changed'):
                E.download(first['id'], exports)
            with self.assertRaisesRegex(ValueError, 'changed'):
                E.runner(first['id'], exports)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_legacy_exports_require_inclusive_coverage_verification(self):
        exports = self.root / 'exports'
        first = E.prepare(self.route, root=exports, start=False)
        folder = exports / first['id']
        table = b'local inputs = {{"idle", 878}}; return inputs'
        (folder / 'export.lua').write_bytes(table)
        E.write_json(folder / 'format.json', {'duration': 878})
        E.update(folder, 'ready', 'Lua outcome verified', outcome_verified=True, lua_sha256=E.sha(table),
                 endpoint={'scene_ticks': 963})
        with patch.object(E, 'wake') as wake:
            self.assertEqual(E.status(first['id'], exports)['state'], 'blocked')
            with self.assertRaisesRegex(ValueError, 'final frame'):
                E.download(first['id'], exports)
            wake.assert_not_called()
        # Historical evidence stays intact; only its availability changes.
        self.assertEqual(json.loads((folder / 'status.json').read_text())['state'], 'ready')
        E.write_json(folder / 'format.json', {'duration': 879, 'endpoint_scene_tick': 963})
        with self.assertRaisesRegex(ValueError, 'omits the final frame'):
            E.download(first['id'], exports)

    def test_independent_playback_rejects_a_short_table_before_boot(self):
        config = {'pairing': ['ganondorf', 'fox-targets'], 'endpoint': {'scene_ticks': 963},
                  'setup': E.I.setup_for('ganondorf', 'fox-targets'),
                  'codes': E.I.gecko_for('ganondorf', 'fox-targets')}
        path = self.root / 'short.lua'
        path.write_text('-- BTT playback: ' + json.dumps(config) + '\nlocal inputs = {{"idle",878}}; return inputs')
        with patch.object(E.L, 'Trial') as trial:
            with self.assertRaisesRegex(ValueError, 'omits the final frame'):
                E.playback(path, self.root / 'playback')
            trial.assert_not_called()


    def test_production_one_group_behind_the_cursor(self):
        """Where the poll clock jitters, the cursor can pass the group the game
        sampled; that production is measured at the group it read."""
        R = E.R
        neutral = R.RECORD.pack(R.CONNECTED, 0, 0, 128, 128, 128, 128)
        shield = R.RECORD.pack(R.CONNECTED | R.BUTTONS['L'], 140, 0, 48, 128, 128, 128)
        movie = bytes(256) + shield * 4 + neutral * 4
        origin = bytes(48)
        sample = lambda record: b''.join(E.F.sdk_sample(record, origin[:12]) + b'\0' for _ in range(4))
        production = lambda seq, cursor, record: {'sequence': seq, 'origin': origin.hex(), 'raw': sample(record).hex(),
                                                  'movie': {'payload_byte': cursor}}
        result = {'raw_productions': [production(1, 32, shield), production(2, 64, shield), production(3, 64, neutral)]}
        lagging, fixed = E.lagging_productions(result, movie)
        self.assertEqual(lagging, [2])
        self.assertEqual([p['movie']['payload_byte'] for p in fixed['raw_productions']], [32, 32, 64])
        self.assertEqual(result['raw_productions'][1]['movie']['payload_byte'], 64)

    def test_playback_accepts_registered_extras_only(self):
        config = {'pairing': ['ganondorf', 'fox-targets'], 'endpoint': {'scene_ticks': 963},
                  'setup': E.I.setup_for('ganondorf', 'fox-targets'),
                  'codes': E.X.codes_for('ganondorf', 'fox-targets', ['cstick', 'ucf'])}
        path = self.root / 'extras.lua'
        path.write_text('-- BTT playback: ' + json.dumps(config) + '\nlocal inputs = {{"idle",878}}; return inputs')
        with patch.object(E.L, 'Trial') as trial:
            # Past the code check: the short table is the next refusal.
            with self.assertRaisesRegex(ValueError, 'omits the final frame'):
                E.playback(path, self.root / 'extras-playback')
            origin = SimpleNamespace(setup=config['setup'], seed=7, cstick=False, ibg=False, rng_codes=False, rules=())
            config['codes'] = E.playback_codes(origin, ['cstick'])
            path.write_text('-- BTT playback: ' + json.dumps(config) + '\nlocal inputs = {{"idle",878}}; return inputs')
            with self.assertRaisesRegex(ValueError, 'omits the final frame'):
                E.playback(path, self.root / 'seed-playback')
            config['codes'] = config['codes'] + [{'name': 'Mine', 'lines': ['04000000 00000000']}]
            path.write_text('-- BTT playback: ' + json.dumps(config) + '\nlocal inputs = {{"idle",963}}; return inputs')
            with self.assertRaisesRegex(ValueError, 'registered pairing codes'):
                E.playback(path, self.root / 'other-playback')
            trial.assert_not_called()

    def test_default_worker_serves_each_lua_workflow_with_its_entry(self):
        self.assertEqual(E.job_roots(E.ROOT), [E.ROOT, E.CONVERSIONS, E.PARE_ROOT])
        self.assertEqual(E.job_roots(self.root), [self.root])
        job = self.root / ('c' * 64)
        job.mkdir()
        self.assertEqual(E.job_entry(job), (Path(E.__file__).resolve(), E.JOB_SECONDS))
        E.write_json(job / 'identity.json', {'integration': E.CONVERT_INTEGRATION})
        self.assertEqual(E.job_entry(job), (Path(E.__file__).resolve().with_name('lua_convert.py'), E.CONVERT_SECONDS))
        E.write_json(job / 'identity.json', {'integration': E.PARE_INTEGRATION})
        self.assertEqual(E.job_entry(job), (Path(E.__file__).resolve().with_name('lua_pare.py'), E.JOB_SECONDS))

    def test_claimed_reference_is_labelled(self):
        identity = {'pairing': ['ganondorf', 'fox-targets'], 'clock': 1, 'runtime': 'r', 'game': 'g',
                    'setup': E.I.setup_for('ganondorf', 'fox-targets'), 'route': 'x',
                    'codes': E.X.codes_for('ganondorf', 'fox-targets', ['cstick']),
                    'reference': {'kind': 'claimed_dolphin'}}
        text = E.metadata(identity, {'scene_ticks': 703})
        self.assertIn('Reference: claimed_dolphin', text)
        self.assertIn('not native or capture evidence', text)
        self.assertIn('-- 0416B480 60000000', text)
        identity['reference'] = {'kind': 'native_prediction'}
        self.assertNotIn('not native or capture evidence', E.metadata(identity, {'scene_ticks': 703}))

    def test_what_a_replay_follows_and_the_callback(self):
        row = lambda targets, position: {'gameplay': {'targets': targets, 'fighter': {'position': position}}}
        source = {'samples': [row('a', 'p1'), row('a', 'p2'), row('b', 'p3')]}
        self.assertEqual(E.following(source, source), {'ticks': 3, 'targets': True, 'positions': 3})
        # A replay a tick early: the endpoint can agree while the break did not come when the source's did.
        early = {'samples': [row('a', 'p2'), row('b', 'p3'), row('b', 'p3')]}
        self.assertEqual(E.following(source, early), {'ticks': 3, 'targets': False, 'positions': 1})
        self.assertFalse(E.following(source, {'samples': source['samples'][:2]})['targets'])
        identity = {'pairing': ['ganondorf', 'zelda-targets'], 'clock': 1, 'runtime': 'r', 'setup': {'costume': 0},
                    'codes': [], 'game': 'g', 'route': 'h', 'reference': {'kind': 'observed_reference'}}
        text = E.metadata(identity, {'scene_ticks': 703})
        self.assertIn('executeInputs(Melee_core.timerCurrentFrame() + 1)', text)
        self.assertNotIn('executeInputs(Melee_core.timerNextInput', text)
        runner = (E.V.TT / 'scripts/lua_export_runner.lua').read_text()
        self.assertIn('runner.executeInputs(core.timerCurrentFrame() + 1)', runner, 'the header documents the callback the runner makes')

    def test_action_annotations(self):
        import struct
        A = E.A
        text = ('-- header {not a command}\nlocal inputs = {\n{"all", 3, "X", 49, 126, 128, 128},\n'
                '{"left", 4, 49},\n{"sticks", 1, 49, 126, 128, 208},\n{"idle", 4}\n}\nreturn inputs')
        frames = lambda f: struct.pack('>f', f).hex()
        # Ticks 84..96 feed frames 0..12; frame 1 is tick 85.
        states = {84: (14, 9.0), 85: (24, 1.0), 86: (24, 2.0), 87: (24, 3.0), 88: (25, 1.0), 89: (25, 2.0),
                  90: (25, 3.0), 91: (25, 0.0), 92: (68, 1.0), 93: (68, 2.0), 94: (68, 1.0), 95: (68, 0.0), 96: (68, 1.0)}
        samples = [{'tick': t, 'action': a, 'animation': frames(f), 'timer_seconds': 9, 'timer_subframes': 38}
                   for t, (a, f) in states.items()]
        with patch.object(A, 'reference_core', lambda row: row), \
                patch.object(A, 'motion_names', lambda fighter: {'24': 'KneeBend', '25': 'JumpF'}):
            starts = A.action_starts(E.parse(text), samples, 85, 'ganondorf')
            annotated = A.annotate(text, starts)
        # Ticks 85-87 play the jump, 88-91 the held left, 92 the C-stick and
        # 93-96 idle. Starts on a command's first frame (85, 92) and while an
        # input is held (88) are noted; same-state restarts in the middle of
        # a command (94, 96) and loops (91, 95) are not. Timer: 9 s + 38/60.
        self.assertEqual([(s['tick'], s['label']) for s in starts],
                         [(85, 'KneeBend (24)'), (88, 'JumpF (25)'), (92, 'motion 68')])
        self.assertIn('-- KneeBend (24) tick: 85 [9.63]\n{"all", 3', annotated)
        self.assertIn('-- JumpF (25) tick: 88 [9.63]\n{"left", 4', annotated)
        self.assertIn('-- motion 68 tick: 92 [9.63]\n{"sticks", 1', annotated)
        self.assertEqual(E.parse(annotated), E.parse(text))
        # A second up air: the same state restarted by the C-stick command's input.
        restart = [dict(s, action=68, animation=frames(5.0)) if s['tick'] == 91 else s for s in samples]
        with patch.object(A, 'reference_core', lambda row: row), patch.object(A, 'motion_names', lambda f: {}):
            again = A.action_starts(E.parse(text), restart, 85, 'ganondorf')
        self.assertEqual([s['tick'] for s in again], [85, 88, 91, 92])

    def test_annotations_skip_the_pre_field(self):
        A = E.A
        text = ('local inputs = {\n{"all", 3, "X", 49, 126, 128, 128},\n{"idle", 4},\npre = {\n'
                '{"right", 2, 168},\n},\n}\nreturn inputs')
        starts = [{'frame': 1, 'tick': 85, 'label': 'KneeBend (24)', 'timer': '0.00'},
                  {'frame': 5, 'tick': 89, 'label': 'Wait (14)', 'timer': '0.07'}]
        annotated = A.annotate(text, starts)
        self.assertIn('-- KneeBend (24) tick: 85 [0.00]\n{"all", 3', annotated)
        self.assertIn('-- Wait (14) tick: 89 [0.07]\n{"idle", 4}', annotated)
        self.assertIn('pre = {\n{"right", 2, 168}', annotated)
        self.assertEqual(parse_table(annotated), parse_table(text))

    def test_header_explains_pre_only_when_present(self):
        identity = {'pairing': ['ganondorf', 'mewtwo-targets'], 'clock': 1, 'runtime': 'r', 'game': 'g',
                    'setup': E.I.setup_for('ganondorf', 'mewtwo-targets'), 'route': 'x',
                    'codes': E.I.gecko_for('ganondorf', 'mewtwo-targets'), 'reference': {'kind': 'observed_reference'}}
        plain, held = E.metadata(identity, {'scene_ticks': 393}), E.metadata(identity, {'scene_ticks': 393}, pre_frames=1)
        self.assertNotIn('pre field', plain)
        self.assertIn('This table has a pre field: the inputs of tick 84, before', held)
        for text in (plain, held):
            self.assertIn('input-runner-pre.patch', text)
            self.assertIn('index 0 is tick 84', text)
            self.assertEqual(parse(text + render([['idle', 1]])), [['idle', 1]])

    def test_annotation_legend_only_when_annotated(self):
        identity = {'pairing': ['ganondorf', 'fox-targets'], 'clock': 1, 'runtime': 'r', 'game': 'g',
                    'setup': E.I.setup_for('ganondorf', 'fox-targets'), 'route': 'x',
                    'codes': E.I.gecko_for('ganondorf', 'fox-targets'), 'reference': {'kind': 'native_prediction'}}
        self.assertNotIn('action starts', E.metadata(identity, {'scene_ticks': 703}))
        self.assertIn(E.A.LEGEND, E.metadata(identity, {'scene_ticks': 703}, annotated=True))

if __name__ == '__main__':
    unittest.main()
