#!/usr/bin/env python3
"""Search dashboard contracts with a temporary job store, build, and qualified origin."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import sys
import time
import unittest
from unittest.mock import patch
import uuid

import searchctl as C
import search_launch as L
import search_status as S
import run_view as V

PAD = '0040000080808080'
LIVE_SYSTEMD = False


class Dashboard(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.build = self.root / 'build'
        self.build.mkdir()
        (self.build / 'scene-start-probe').write_bytes(b'fixture')
        self.case = self.root / 'case.json'
        self.case.write_text(json.dumps({'id': 'fixture'}))
        self.seed = self.root / 'best.json'
        self.route = {'schema': V.ROUTE_SCHEMA, 'origin': 'fixture', 'pads': [PAD]}
        self.seed.write_text(json.dumps(self.route))
        self.req = {'tool': 'frame_course', 'fighter': 'fox', 'course': 'fox-targets', 'origin': 'fixture', 'route': str(self.seed)}
        for obj, name, value in ((L, 'BUILD', self.build), (V, 'origin_case', lambda origin:self.case),
                                 (V, 'origin_rules', lambda origin:('fox', 'fox-targets', False, False)),
                                 (V, 'origin_seed', lambda origin:None), (V, 'origin_cstick', lambda origin:False)):
            self.stack.enter_context(patch.object(obj, name, value))

    def test_a_fighter_with_a_steered_rng_code_is_searched_with_it(self):
        # ('older' was captured before some rule of the fighter's code: for the runs made from it, and no default.)
        rows = [dict(id=name, fighter='luigi', course='luigi-targets', ibg=False, rng_codes=rng_codes, current=name != 'older')
                for name, rng_codes in (('older', True), ('steered', True), ('standard', False))]
        with patch.object(L, 'origins', lambda: rows), patch.object(V, 'origin_rules', lambda origin: (
                'luigi', 'luigi-targets', False, origin != 'standard')):
            request = dict(self.req, fighter='luigi', course='luigi-targets', origin=None, route=None)
            launch = lambda **changes: L.launch(self.root, dict(request, **changes), uuid.uuid4().hex)
            self.assertEqual(launch()['origin'], 'steered')
            self.assertEqual(launch(origin='older')['origin'], 'older')
            self.assertEqual(launch(rng_codes=False)['origin'], 'standard')
            self.assertIs(launch(origin='standard')['rng_codes'], False)     # an origin named says its own mode
            with self.assertRaisesRegex(ValueError, 'differs'):
                launch(origin='steered', rng_codes=False)
            with self.assertRaisesRegex(ValueError, 'no steered RNG code'):
                L.launch(self.root, dict(request, fighter='fox', course='fox-targets', rng_codes=True), uuid.uuid4().hex)

    def submit(self, **options):
        job = uuid.uuid4().hex
        C.enqueue(self.root, job, dict(self.req, **options))
        return job

    def row(self, job):
        with C.database(self.root) as db:
            return C.get(db, job)

    def state(self, job, value):
        with C.database(self.root, True) as db:
            db.execute('UPDATE jobs SET state=? WHERE id=?', (value, job))

    def test_a_chosen_seeds_origin_is_not_offered(self):
        paths = []
        for name, extra in (('boot', {}), ('chosen', {'seed_set': True})):
            paths.append(self.root / f'{name}.json')
            paths[-1].write_text(json.dumps({'id': name, 'origin': {'setup': {}, 'initialization': extra}}))
        with patch.object(V, '_case_paths', lambda: paths), patch.object(V, 'pairing_of_setup', lambda setup: ('fox', 'fox-targets')):
            self.assertEqual([row['id'] for row in L.origins()], ['boot'])

    def test_tools_and_paths(self):
        for tool in L.TOOLS:
            with self.subTest(tool=tool):
                job = uuid.uuid4().hex
                req = dict(self.req, tool=tool)
                if tool == 'shot_survey':
                    req.pop('route')
                if tool == 'polish':
                    req['args'] = '-- --steer --grain 0.5,0.125'
                spec = L.launch(self.root, req, job, save=True)
                ns = L.parser_for(tool).parse_args(spec['command'][3:])
                self.assertEqual(ns.case, self.case)
                self.assertEqual(ns.build_dir, self.build)
                self.assertEqual('output' in vars(ns), tool != 'shot_survey')
                json.dumps(L.fields(tool))
        for args in ('--out /tmp/x', '--output=/tmp/x', '--beam=--output=/tmp/x', '-- --output=/tmp/x',
                     '-- --beam=--case', '-- --ways /etc/passwd', '-- -h', '-- --bad-flag'):
            with self.subTest(args=args), self.assertRaises(ValueError):
                L.launch(self.root, dict(self.req, tool='polish', args=args), uuid.uuid4().hex)
        with self.assertRaisesRegex(ValueError, 'another origin'):
            L.snapshot(self.root, self.seed, 'other')
        for mode in ('fresh', 'copy', 'shared'):
            plan = L.launch(self.root, dict(self.req, vocabulary=mode), uuid.uuid4().hex)
            self.assertEqual(Path(plan['vocabulary']).is_relative_to(self.root / 'vocabularies'), mode == 'shared')

    def test_queue_races_and_blockers(self):
        job = uuid.uuid4().hex
        with ThreadPoolExecutor(4) as pool:
            receipts = list(pool.map(lambda _:C.enqueue(self.root, job, self.req), range(4)))
        self.assertEqual(receipts, [{'id': job}] * 4)
        self.assertEqual(C.enqueue(self.root, job, dict(self.req, label=None, vocabulary='shared', ibg=False,
                                                      vocab_name='', args='')), {'id': job})
        with self.assertRaisesRegex(ValueError, 'already used'):
            C.enqueue(self.root, job, dict(self.req, label='changed'))
        other = self.submit()
        C.control(self.root, 'move', other, {'before': job})
        with patch.object(S, 'processes', return_value=[{'managed': False}]):
            C.dispatch(self.root)
        self.assertEqual(self.row(other)['state'], 'queued')
        with patch.object(S, 'processes', return_value=[]):
            C.dispatch(self.root)
            C.dispatch(self.root)
        self.assertEqual(self.row(job)['state'], 'queued')
        self.assertEqual(self.row(other)['state'], 'starting')
        with patch.object(C, 'unit_status', return_value={'LoadState': 'not-found'}), patch.object(C, 'run_unit') as runner:
            C.reconcile(self.root)
            runner.assert_called_once_with(self.root, other)
        with patch.object(C, 'unit_status', return_value={'LoadState': 'loaded', 'SubState': 'running'}), patch.object(C, 'run_unit') as runner:
            C.reconcile(self.root)
            runner.assert_not_called()
        with patch.object(C, 'unit_status', return_value={'LoadState': 'loaded', 'SubState': 'failed', 'Result': 'oom-kill', 'ExecMainStatus': '9'}), patch.object(C, 'system'):
            C.reconcile(self.root)
        self.assertIn('oom-kill', self.row(other)['error'])
        C.control(self.root, 'cancel', job, {})
        self.assertEqual(self.row(job)['state'], 'cancelled')

    def test_resume_and_rerun(self):
        job = self.submit()
        out = Path(self.row(job)['spec']['output'])
        out.mkdir(parents=True)
        (out / 'course.json').write_text('{}')
        self.state(job, 'interrupted')
        self.seed.write_text(json.dumps(dict(self.route, pads=[PAD] * 2)))
        resume = C.request(self.root, 'resume', {'id': job, 'key': uuid.uuid4().hex})['id']
        again = C.request(self.root, 'rerun', {'id': job, 'key': uuid.uuid4().hex})['id']
        self.assertEqual(self.row(job)['spec']['output'], self.row(resume)['spec']['output'])
        self.assertNotEqual(self.row(job)['spec']['output'], self.row(again)['spec']['output'])
        self.assertEqual(self.row(job)['spec']['repeat']['route'], self.row(again)['spec']['repeat']['route'])
        with self.assertRaisesRegex(ValueError, 'already has'):
            C.request(self.root, 'resume', {'id': job, 'key': uuid.uuid4().hex})
        self.state(again, 'running')
        with C.database(self.root, True) as db:
            db.execute('UPDATE jobs SET boot=? WHERE id=?', ('old-boot', again))
        with patch.object(C, 'unit_status', return_value={'LoadState': 'not-found'}):
            C.reconcile(self.root)
        self.assertEqual(self.row(again)['state'], 'interrupted')

    def test_round_stop_is_scoped(self):
        job = self.submit()
        folder = Path(self.row(job)['spec']['output'])
        current = folder / 'round-01'
        current.mkdir(parents=True)
        self.state(job, 'running')
        with patch.object(C, 'order_processes', return_value=[]), self.assertRaisesRegex(ValueError, 'no longer'):
            C.control(self.root, 'finish-orders', job, {'round': 'round-01'})
        with patch.object(C, 'order_processes', return_value=[{}]):
            C.control(self.root, 'finish-orders', job, {'round': 'round-01'})
            C.control(self.root, 'finish-orders', job, {'round': 'round-01'})
            self.assertTrue((current / 'stop').is_file())
            with self.assertRaisesRegex(ValueError, 'no longer'):
                C.control(self.root, 'finish-orders', job, {'round': 'round-02'})

    def test_live_systemd_units(self):
        if not LIVE_SYSTEMD:
            self.skipTest('pass --systemd for the live cgroup check')
        for oom in (False, True):
            job = self.submit()
            pidfile = self.root / 'child.pid'
            script = ("import time, subprocess, pathlib, sys; "
                      "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(180)']); "
                      "pathlib.Path(sys.argv[1]).write_text(str(p.pid)); time.sleep(180)")
            if oom:
                script = 'buffer=bytearray(256*1024*1024)'
            spec = self.row(job)['spec']
            spec.update(command=[sys.executable, '-c', script, str(pidfile)], vocabulary=None)
            with C.database(self.root, True) as db:
                db.execute("UPDATE jobs SET state='starting',boot=?,spec=? WHERE id=?", (C.BOOT, json.dumps(spec), job))
            try:
                with patch.object(L, 'MEMORY', '64M'):
                    C.reconcile(self.root)
                if not oom:
                    for _ in range(100):
                        if pidfile.exists():
                            break
                        time.sleep(0.1)
                    child = Path('/proc') / pidfile.read_text()
                    self.assertTrue(child.is_dir())
                    C.control(self.root, 'stop', job, {})
                for _ in range(100):
                    C.reconcile(self.root)
                    row = self.row(job)
                    if row['state'] in C.TERMINAL:
                        break
                    time.sleep(0.1)
                if oom:
                    self.assertEqual(row['state'], 'failed')
                    self.assertIn('oom', row['error'])
                else:
                    self.assertEqual(row['state'], 'stopped')
                    self.assertFalse(child.is_dir())
            finally:
                C.system('systemctl', '--user', 'stop', C.unit(job), check=False)

    def test_calibration_dependency(self):
        req = dict(self.req, origin=None, route=None, calibrate=True, ibg=True)
        with patch.object(L, 'origins', return_value=[]):
            job = uuid.uuid4().hex
            C.enqueue(self.root, job, req)
            sibling = uuid.uuid4().hex
            C.enqueue(self.root, sibling, req)
            self.assertEqual(self.row(sibling)['dependency'], self.row(job)['dependency'])
            self.assertEqual(self.row(sibling)['spec']['case'], self.row(job)['spec']['case'])
        dependent = self.row(job)
        parent = dependent['dependency']
        self.assertTrue(self.row(parent)['spec']['ibg'])
        with patch.object(S, 'processes', return_value=[]):
            C.dispatch(self.root)
            self.assertEqual(self.row(job)['state'], 'queued')
            self.state(parent, 'failed')
            C.dispatch(self.root)
            self.assertEqual(self.row(job)['state'], 'failed')

    def test_progress_and_evidence(self):
        log = self.root / 'test.jsonl'
        log.write_bytes(b'{"event":"start"}\n{"event":"stage","stage":1')
        self.assertNotIn('stage', S.events(log))
        with log.open('ab') as stream:
            stream.write(b'}\n')
        self.assertEqual(S.events(log)['last_stage']['stage'], 1)
        record = self.root / 'captures' / 'one'
        record.mkdir(parents=True)
        sha = V.route_sha256(self.route)
        (record / 'capture.json').write_text(json.dumps({'name': 'one', 'route_sha256': sha}))
        with patch.object(V.R, 'ROUTES', record.parent):
            self.assertEqual(V.evidence_for(sha)['status'], 'captured')
            (record / 'validation.json').write_text('{"status":"diverged","matched_prefix":38}')
            self.assertEqual(V.evidence_for(sha)['matched_prefix'], 38)
        snap, item = L.snapshot(self.root, self.seed)
        self.seed.write_text(json.dumps(dict(item, pads=[PAD] * 3)))
        self.assertEqual(V.route_of(snap), item)
        with patch.object(V, 'replay_summary', return_value={'match_frames': 15, 'outcome': 6}), patch.object(V, 'evidence_for', return_value={'status': 'prediction'}):
            payload = {'path': str(snap), 'name': 'fixture-run', 'notes': 'dashboard test', 'tags': ['check']}
            C.register(self.root, payload, save=False, runs_root=self.root / 'runs')
            self.assertFalse((self.root / 'runs').exists())
            result = C.register(self.root, payload, save=True, runs_root=self.root / 'runs')
            self.assertEqual(C.register(self.root, payload, save=True, runs_root=self.root / 'runs'), result)
            with self.assertRaisesRegex(ValueError, 'already exists'):
                C.register(self.root, dict(payload, notes='different'), save=True, runs_root=self.root / 'runs')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--systemd', action='store_true')
    parser.add_argument('--executable')
    parser.add_argument('--asset-root')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    LIVE_SYSTEMD = args.systemd
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Dashboard))
    if args.report:
        args.report.write_text(json.dumps({'passed': result.wasSuccessful(), 'tests': result.testsRun}) + '\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
