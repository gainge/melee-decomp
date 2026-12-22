#!/usr/bin/env python3
"""Shared CLI, durable queue and systemd worker for the Target Test search dashboard."""
import argparse
from contextlib import contextmanager
import fcntl
from functools import lru_cache
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import uuid

import tidy
import search_launch as L
import search_status as S
import run_view as V

ROOT = L.DEFAULT_ROOT
ACTIVE = ('starting', 'running', 'stopping')
TERMINAL = ('completed', 'failed', 'stopped', 'interrupted', 'cancelled')
BOOT = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
EXTERNAL = set(L.TOOLS) | {'portfolio', 'tour', 'rl_tour', 'rl_tour_dig', 'benchmark', 'rl_tour_train', 'rl_course_train'}
require = L.require


@contextmanager
def database(root, write=False):
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / 'jobs.sqlite', timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, state TEXT NOT NULL, position INTEGER NOT NULL,
            created REAL NOT NULL, started REAL, ended REAL, boot TEXT, request TEXT NOT NULL,
            spec TEXT NOT NULL, parent TEXT, dependency TEXT, error TEXT)""")
        if write:
            db.execute('BEGIN IMMEDIATE')
        yield db
        if write:
            db.commit()
    finally:
        db.close()


def get(db, job):
    row = db.execute('SELECT * FROM jobs WHERE id=?', (L.identifier(job),)).fetchone()
    require(row, 'unknown search job')
    return dict(row) | {'spec': json.loads(row['spec']), 'request': json.loads(row['request'])}


def insert(db, job, kind, request, spec, parent=None, dependency=None):
    position = db.execute('SELECT COALESCE(MAX(position),0)+1 FROM jobs').fetchone()[0]
    db.execute('INSERT INTO jobs(id,kind,state,position,created,request,spec,parent,dependency) VALUES(?,?,?,?,?,?,?,?,?)',
               (job, kind, 'queued', position, time.time(), json.dumps(request), json.dumps(spec), parent, dependency))
    return job


def enqueue(root, job, request, parent=None, resume=False):
    L.identifier(job)
    with database(root, True) as db:
        if db.execute('SELECT id FROM jobs WHERE id=?', (job,)).fetchone():
            old = get(db, job)
            require(old['kind'] == 'search' and old['parent'] == parent and
                    L.comparable_request(old['request']) == L.comparable_request(request), 'request ID already used')
            if parent:
                same_output = old['spec']['output'] == get(db, parent)['spec']['output']
                require(same_output == resume, 'request ID already used for a different attempt')
            return {'id': job}
        output_id = None
        build = None
        if parent:
            old = get(db, parent)
            require(old['kind'] == 'search', 'choose a search to rerun')
            if resume:
                require(old['state'] in TERMINAL and old['spec']['tool'] == 'frame_course', 'only a finished course attempt can resume')
                require((Path(old['spec']['output']) / 'course.json').is_file(), 'this attempt has no saved rounds to resume')
                build = Path(old['spec']['build'])
                require(L.digest(build / 'scene-start-probe') == old['spec']['build_sha256'], 'course build changed; rerun in a fresh folder')
                output_id = Path(old['spec']['output']).parent.name
                for row in db.execute("SELECT spec FROM jobs WHERE kind='search' AND state IN ('queued','starting','running','stopping')"):
                    require(json.loads(row['spec'])['output'] != old['spec']['output'], 'this course folder already has an active or queued attempt')
        spec = L.launch(root, request, job, output_id=output_id, build=build, save=True)
        spec['build_sha256'] = L.digest(Path(spec['build']) / 'scene-start-probe')
        dependency = None
        if spec['calibration']:
            preparing = db.execute("""SELECT id, spec FROM jobs WHERE kind='calibrate'
                AND state IN ('starting','running') AND json_extract(spec,'$.fighter')=?
                AND json_extract(spec,'$.course')=? AND json_extract(spec,'$.ibg')=?
                AND COALESCE(json_extract(spec,'$.rng_codes'),0)=?
                AND json_extract(spec,'$.build_sha256')=?""",
                (spec['fighter'], spec['course'], spec['ibg'], spec.get('rng_codes', False), spec['build_sha256'])).fetchone()
            if preparing:
                dependency = preparing['id']
                name = json.loads(preparing['spec'])['name']
                spec['case'] = str(L.LOCAL / 'phase5' / (name + '-case') / 'case.json')
                spec['command'][spec['command'].index('--case') + 1] = spec['case']
            else:
                dependency = uuid.uuid4().hex
                capture = dict(name='web-cal-' + job, fighter=spec['fighter'], course=spec['course'], ibg=spec['ibg'], rng_codes=spec.get('rng_codes', False),
                               build=spec['build'], build_sha256=spec['build_sha256'])
                insert(db, dependency, 'calibrate', {}, capture)
                db.execute("UPDATE jobs SET state='starting',started=?,boot=? WHERE id=?", (time.time(), BOOT, dependency))
        insert(db, job, 'search', request, spec, parent, dependency)
    return {'id': job}


def unit(job):
    return 'btt-search-job-' + L.identifier(job) + '.service'


def system(*args, check=True):
    r = subprocess.run(args, capture_output=True, text=True, timeout=30)
    if check and r.returncode:
        raise RuntimeError(r.stderr.strip() or 'systemd command failed')
    return r


def unit_status(job):
    result = system('systemctl', '--user', 'show', unit(job), '--property=LoadState,ActiveState,SubState,Result,ExecMainStatus,ControlGroup', check=False)
    props = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    if 'LoadState' not in props:
        if 'could not be found' in result.stderr:
            return {'LoadState': 'not-found'}
        raise RuntimeError(result.stderr or 'systemd status unavailable')
    return props


def run_unit(root, job):
    folder = root / 'attempts' / job
    folder.mkdir(parents=True, exist_ok=True)
    system('systemd-run', '--user', '--quiet', '--unit=' + unit(job), '--service-type=exec',
           '--property=RemainAfterExit=yes', '--property=KillMode=control-group', '--property=MemoryAccounting=yes',
           '--property=MemoryMax=' + L.MEMORY, '--property=MemorySwapMax=0',
           '--property=WorkingDirectory=' + str(L.ROOT), '--property=StandardOutput=append:' + str(folder / 'worker.log'),
           '--property=StandardError=inherit', '--setenv=PYTHONUNBUFFERED=1',
           sys.executable, '-B', str(Path(__file__).resolve()), '--root', str(root), 'execute', job)


def write_result(root, job, data):
    tidy.publish(root / 'attempts' / job / 'result.json', json.dumps(data).encode())


def evidence(root, row):
    from route_capture import ROUTES, calibrate, submit, finish
    spec, job = row['spec'], row['id']
    folder = ROUTES / spec['name']
    validation = folder / 'validation.json'
    def phase(message):
        tidy.publish(root / 'attempts' / job / 'phase', message.encode())
        print(message, flush=True)
    if not validation.is_file():
        if not (folder / 'capture.json').is_file():
            phase('Capturing on Dolphin')
            if row['kind'] == 'calibrate':
                calibrate(spec['fighter'], spec['course'], spec['name'], ibg=spec['ibg'], rng_codes=spec.get('rng_codes', False))
            else:
                submit(Path(spec['case']), Path(spec['route']), spec['name'], Path(spec['build']))
        phase('Importing and comparing capture')
        finish(spec['name'], Path(spec['build']))
    result = json.loads(validation.read_text())
    write_result(root, job, result)
    if row['kind'] == 'calibrate':
        require(result.get('case_file'), f"calibration produced no case: {result['status']}")


def execute(root, job):
    with database(root) as db:
        row = get(db, job)
    spec = row['spec']
    require(L.digest(Path(spec['build']) / 'scene-start-probe') == spec['build_sha256'], 'search build changed since submission')
    if row['kind'] != 'search':
        return evidence(root, row)
    out = Path(spec['output'])
    out.parent.mkdir(parents=True, exist_ok=True)
    if spec['tool'] in L.FILE_OUTPUT:
        out.mkdir(exist_ok=True)
    if spec['vocabulary']:
        vocab = Path(spec['vocabulary'])
        vocab.parent.mkdir(parents=True, exist_ok=True)
        source = Path(spec['vocab_source'])
        if spec['mode'] != 'fresh' and not vocab.exists() and source != vocab:
            if row['request'].get('vocab_source'):
                require(source.is_file(), 'the selected starting vocabulary is unavailable')
            if source.is_file():
                tidy.publish(vocab, source.read_bytes())
        spec['vocabulary_sha256'] = L.digest(vocab) if vocab.is_file() else None
        with database(root, True) as db:
            db.execute('UPDATE jobs SET spec=? WHERE id=?', (json.dumps(spec), job))
    print('Starting', spec['command'], flush=True)
    os.execv(spec['command'][0], spec['command'])


def finish_job(db, job, state, error=None):
    db.execute('UPDATE jobs SET state=?, ended=?, error=? WHERE id=?', (state, time.time(), error, job))


def reconcile(root):
    with database(root) as db:
        active = [get(db, r[0]) for r in db.execute("SELECT id FROM jobs WHERE state IN ('starting','running','stopping')")]
    for row in active:
        job, state = row['id'], row['state']
        props = unit_status(job)
        missing = props['LoadState'] == 'not-found'
        if row['boot'] != BOOT:
            final, error = 'interrupted', 'host rebooted'
        elif missing and state == 'starting':
            try:
                run_unit(root, job)
            except RuntimeError as exc:
                if unit_status(job)['LoadState'] != 'not-found':
                    continue
                final, error = 'failed', str(exc)
            else:
                with database(root, True) as db:
                    db.execute("UPDATE jobs SET state='running' WHERE id=? AND state='starting'", (job,))
                continue
        elif state == 'stopping' and not missing and props.get('SubState') not in ('dead', 'failed'):
            system('systemctl', '--user', 'stop', '--no-block', unit(job))
            continue
        elif not missing and props.get('SubState') not in ('exited', 'dead', 'failed'):
            with database(root, True) as db:
                db.execute("UPDATE jobs SET state='running' WHERE id=? AND state='starting'", (job,))
            continue
        elif state == 'stopping':
            final, error = 'stopped', None
        elif missing:
            final, error = 'interrupted', 'job unit disappeared'
        elif props.get('Result') == 'success' and props.get('ExecMainStatus') == '0':
            final, error = 'completed', None
        else:
            final, error = 'failed', f"{props.get('Result')}, exit {props.get('ExecMainStatus')}"
        with database(root, True) as db:
            finish_job(db, job, final, error)
        if not missing:
            system('systemctl', '--user', 'stop', unit(job), check=False)
            system('systemctl', '--user', 'reset-failed', unit(job), check=False)


def dispatch(root):
    with database(root) as db:
        if not db.execute("SELECT 1 FROM jobs WHERE state='queued' LIMIT 1").fetchone():
            return
    external = [g for g in S.processes(EXTERNAL) if not g['managed']]
    with database(root, True) as db:
        busy = db.execute("SELECT 1 FROM jobs WHERE kind='search' AND state IN ('starting','running','stopping')").fetchone()
        for item in db.execute("SELECT id FROM jobs WHERE state='queued' ORDER BY position").fetchall():
            row = get(db, item[0])
            if row['dependency'] and row['spec'].get('calibration'):
                dep = get(db, row['dependency'])
                if dep['state'] != 'completed':
                    if dep['state'] in TERMINAL:
                        finish_job(db, row['id'], 'failed', 'calibration ' + dep['state'])
                    else:
                        busy = True
                    continue
                spec = row['spec']
                try:
                    case_id = json.loads(Path(spec['case']).read_text())['id']
                except (OSError, ValueError, KeyError) as exc:
                    finish_job(db, row['id'], 'failed', f'calibration case unavailable: {exc}')
                    continue
                spec.update(origin=case_id, calibration=False)
                spec.setdefault('repeat', dict(row['request']))['origin'] = case_id
                db.execute('UPDATE jobs SET spec=? WHERE id=?', (json.dumps(spec), row['id']))
            if row['kind'] == 'search':
                if busy or external:
                    continue
                busy = True
            db.execute("UPDATE jobs SET state='starting',started=?,boot=? WHERE id=?", (time.time(), BOOT, row['id']))


def worker(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / 'worker.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            try:
                reconcile(root)
                dispatch(root)
                (root / 'heartbeat').touch()
            except Exception as exc:
                print(f'Queue poll failed: {exc}', file=sys.stderr, flush=True)
            time.sleep(1)


def summary(row):
    spec = row['spec']
    return {k: row[k] for k in ('id', 'kind', 'state', 'created', 'started', 'ended', 'error', 'dependency', 'parent')} | {
        k: spec.get(k) for k in ('tool', 'fighter', 'course', 'ibg', 'rng_codes', 'origin', 'arena', 'workers', 'name')} | {'label': row['request'].get('label')}


def past():
    return [{'id': 'past-' + p.parent.name, 'name': p.parent.name, 'ticks': S.document(p).get('ticks'),
             'rounds': len(S.document(p).get('rounds', []))} for p in sorted((L.LOCAL / 'tour').glob('*/course.json'),
                                                                          key=lambda p:p.stat().st_mtime, reverse=True)]


def metrics(row):
    cg = Path('/sys/fs/cgroup')
    candidates = cg.glob('user.slice/user-*.slice/user@*.service/**/' + unit(row['id']))
    folder = next(candidates, None)
    if folder is None:
        return {}
    try:
        stats = dict(s.split() for s in (folder / 'cpu.stat').read_text().splitlines())
        return dict(cpu_usec=int(stats['usage_usec']), memory=int((folder / 'memory.current').read_text()),
                    ceiling=(folder / 'memory.max').read_text().strip(), processes=len((folder / 'cgroup.procs').read_text().split()))
    except OSError:
        return {}


def direct_pairing(group):
    value = S.option(group['args'], '--case')
    if value:
        case = (Path(f"/proc/{group['pid']}/cwd") / value).resolve()
        if case.name == 'case.json' and case.is_relative_to(V.TT):
            origin = S.document(case).get('origin', {})
            if 'setup' in origin:
                try:
                    fighter, course = V.pairing_of_setup(origin['setup'])
                    return dict(fighter=fighter, course=course, **{
                        mode: origin.get('initialization', {}).get(mode, False) for mode in ('ibg', 'rng_codes')})
                except (ValueError, KeyError):
                    pass
    return {}


def listing(root):
    with database(root) as db:
        rows = [get(db, r[0]) for r in db.execute("SELECT id FROM jobs ORDER BY position")]
    groups = S.processes(EXTERNAL)
    jobs = []
    for r in rows:
        data = summary(r)
        if r['kind'] != 'search' and r['state'] in TERMINAL:
            data['comparison'] = S.document(root / 'attempts' / r['id'] / 'result.json').get('status')
        if r['state'] in ACTIVE:
            data.update(metrics(r))
            data['streams'] = [stream for g in groups if g['unit'] == unit(r['id']) for stream in g['streams']]
        jobs.append(data)
    heartbeat = root / 'heartbeat'
    return dict(jobs=jobs, external=[g | direct_pairing(g) for g in groups if not g['managed']], host=S.host(),
                online=heartbeat.is_file() and time.time() - heartbeat.stat().st_mtime < 12)


def output_files(out):
    for directory, folders, files in os.walk(out):
        folders[:] = [f for f in folders if f not in ('tables', 'claims')]
        for name in files:
            if name.endswith('.json'):
                yield Path(directory) / name


@lru_cache(maxsize=4096)
def artifact(path, stamp, size):
    if size > V.SCAN_LIMIT or path.name in ('archive.json', 'report.json', 'course.json'):
        return None
    doc = S.document(path)
    if not isinstance(doc, dict) or doc.get('schema') != V.ROUTE_SCHEMA:
        return None
    partial = any(key in path.name for key in ('arrival', 'until', 'reached', 'frontier', 'solved', 'stop-'))
    return dict(path=V.display_path(path), sha=V.route_sha256(doc), ticks=len(doc['pads']),
                kind='partial arrival' if partial else 'route')


def artifacts(out):
    found = []
    for path in output_files(out):
        try:
            stat = path.stat()
            item = None if path.is_symlink() else artifact(path, stat.st_mtime_ns, stat.st_size)
        except FileNotFoundError:
            continue
        if item:
            found.append(dict(item, name=str(path.relative_to(out))))
    return sorted(found, key=lambda r: (r['name'] not in ('pared.json', 'best.json', 'route.json'), r['name']))


def detail(root, job):
    if job.startswith('direct-'):
        group = next((g for g in S.processes(EXTERNAL) if not g['managed'] and job == f"direct-{g['pid']}-{g['start']}"), None)
        if not group:
            return dict(id=job, kind='direct', state='exited', label='Direct CLI process has exited')
        result = dict(id=job, kind='direct', state='observed', tool=group['tool'], allocation=group, **direct_pairing(group))
        output = S.option(group['args'], '--output')
        if output:
            out = Path(f"/proc/{group['pid']}/cwd", output).resolve()
            if group['tool'] == 'frame_course' and out.is_relative_to(L.LOCAL):
                result.update(progress=S.course(out), artifacts=artifacts(out))
        return result
    if job.startswith('past-'):
        require(job in {r['id'] for r in past()}, 'unknown historical loop')
        out = L.LOCAL / 'tour' / job[5:]
        return dict(id=job, kind='search', state='historical', tool='frame_course', progress=S.course(out),
                    artifacts=artifacts(out), command=None)
    with database(root) as db:
        row = get(db, job)
    spec = row['spec']
    data = summary(row) | dict(spec=spec, log=S.tail(root / 'attempts' / job / 'worker.log'),
                               result=S.document(root / 'attempts' / job / 'result.json'), request=row['request'])
    if row['kind'] != 'search':
        data['phase'] = S.tail(root / 'attempts' / job / 'phase')
        if row['kind'] == 'verify':
            data['artifacts'] = [dict(name='Captured inputs', path=spec['route_path'], sha=spec['route_sha256'],
                                      ticks=spec['ticks'], kind='route')]
        evidence_dir = L.LOCAL / 'routes' / spec['name']
        data['resumable'] = (evidence_dir / 'capture.json').is_file() and not (evidence_dir / 'validation.json').exists()
        return data
    out = Path(spec['output'])
    if row['state'] in ACTIVE:
        data['streams'] = [s for g in S.processes(EXTERNAL) if g['unit'] == unit(job) for s in g['streams']]
    if spec['tool'] == 'frame_course':
        progress = S.course(out)
    else:
        logs = sorted(out.glob('*.jsonl'), key=lambda p:p.stat().st_mtime)
        if spec['tool'] in ('trim', 'pare', 'shot_survey'):
            logs = [root / 'attempts' / job / 'worker.log']
        report = S.document(out / 'report.json') or S.document(out / 'route.report.json') or S.document(out / 'route.pare.json')
        progress = dict(latest= S.events(logs[-1]) if logs else {}, report={k: v for k, v in report.items()
                        if k in ('best_frames', 'targets', 'rounds', 'program_ticks', 'branches', 'seconds', 'initial', 'final', 'passes', 'searched', 'ticks', 'changes', 'replaced')})
    if spec['tool'] == 'shot_survey' and spec.get('vocabulary') and Path(spec['vocabulary']).is_file():
        data['survey_vocabulary'] = spec['vocabulary']
    data.update(progress=progress, artifacts=artifacts(out), resumable=spec['tool'] == 'frame_course' and (out / 'course.json').is_file())
    if row['state'] == 'running' and spec['tool'] == 'frame_course' and progress['round'] and not progress['stopped']:
        marker = str(out / progress['round'] / 'stop')
        data['finish_orders'] = any(marker in g['args'] for g in order_processes(marker))
    return data


def order_processes(marker):
    # A first round does not pass --stop to its streams.
    return [p for p in S.processes({'frame_orders'}) if p['managed'] and '--stop' in p['args']
            and p['args'][p['args'].index('--stop') + 1] == marker]


def control(root, action, job, payload):
    with database(root, True) as db:
        row = get(db, job)
        if action == 'cancel':
            require(row['state'] in ('cancelled', 'queued'), 'only queued work can be cancelled')
            if row['state'] == 'queued':
                finish_job(db, job, 'cancelled')
        elif action == 'stop':
            require(row['state'] in (*ACTIVE, 'stopped'), 'only active jobs can be stopped')
            if row['state'] != 'stopped':
                db.execute("UPDATE jobs SET state='stopping' WHERE id=?", (job,))
        elif action == 'move':
            queued = [r[0] for r in db.execute("SELECT id FROM jobs WHERE kind='search' AND state='queued' ORDER BY position")]
            require(job in queued, 'only queued searches can be moved')
            queued.remove(job)
            before = payload.get('before')
            require(not before or before in queued, 'target is no longer queued')
            queued.insert(queued.index(before) if before else len(queued), job)
            for i, key in enumerate(queued):
                db.execute('UPDATE jobs SET position=? WHERE id=?', (i + 1, key))
        elif action == 'finish-orders':
            require(row['state'] == 'running' and row['spec']['tool'] == 'frame_course', 'no active course loop')
            number = payload.get('round', '')
            require(isinstance(number, str) and number.startswith('round-') and number[6:].isdigit(), 'select a round')
            out = Path(row['spec']['output'])
            marker = out / number / 'stop'
            if not marker.exists():
                require(S.course(out)['round'] == number and order_processes(str(marker)), 'workers are no longer accepting this signal')
                marker.touch(exist_ok=True)
        else:
            raise ValueError('unknown job control')
    return {'id': job}


def result_build(root, job=None):
    if job and job.startswith('direct-'):
        for group in S.processes(EXTERNAL):
            if not group['managed'] and job == f"direct-{group['pid']}-{group['start']}":
                value = S.option(group['args'], '--build-dir')
                if value:
                    directory = (Path(f"/proc/{group['pid']}/cwd") / value).resolve()
                    require((directory / 'scene-start-probe').is_file(), 'the direct search build is unavailable')
                    return directory
                return L.BUILD
        raise ValueError('direct search exited; select its saved route from History to use the configured search build')
    if not job or job.startswith('past-'):
        return L.BUILD
    with database(root) as db:
        spec = get(db, job)['spec']
    build = Path(spec['build'])
    require(L.digest(build / 'scene-start-probe') == spec['build_sha256'], 'the build used for this result has changed')
    return build


def selected(root, source, expected=None):
    path, route = L.snapshot(root, source)
    require(not expected or path.stem == expected, 'the route has changed; select its updated result')
    fighter, course, ibg, rng_codes = V.origin_rules(route['origin'])
    return dict(route_path=V.display_path(path), route_sha256=path.stem, name=Path(source).name,
                origin=route['origin'], fighter=fighter, course=course, ibg=ibg, rng_codes=rng_codes, ticks=len(route['pads']),
                evidence=V.evidence_for(path.stem))


def inspect_result(root, payload):
    item = selected(root, payload['path'], payload.get('sha'))
    job = payload.get('job')
    if job and not job.startswith(('past-', 'direct-')):
        with database(root) as db:
            row = get(db, job)
        if row['kind'] == 'verify':
            require(row['spec']['route_sha256'] == item['route_sha256'], 'capture belongs to another route')
            capture = L.LOCAL / 'routes' / row['spec']['name'] / 'capture.json'
            if capture.is_file():
                sha, item['evidence'] = V.capture_evidence(capture)
                require(sha == item['route_sha256'], 'captured inputs have changed')
    if payload.get('inspect'):
        build = result_build(root, job)
        route = V.R.Route.from_json(V.route_of(L.input_path(root, item['route_path'])))
        with V.R.RouteSession(build / 'scene-start-probe', V.ASSET_ROOT, V.load_origin(item['origin'])) as session:
            item['prediction'] = V.R.summary(session.run(route, full=False))
    return item


def verify(root, payload):
    job = L.identifier(payload['key'])
    request = {'path': payload['path'], 'name': payload.get('name') or 'web-route-' + job, 'job': payload.get('job')}
    build = result_build(root, request['job'])
    with database(root, True) as db:
        if db.execute('SELECT 1 FROM jobs WHERE id=?', (job,)).fetchone():
            old = get(db, job)
            require(old['kind'] == 'verify' and old['request'] == request, 'request ID already used')
            return {'id': job}
        item = selected(root, request['path'])
        from dtm_intake import slug
        name = slug(request['name'])
        require(not (L.LOCAL / 'routes' / name).exists(), 'capture name already exists')
        require(not db.execute("SELECT 1 FROM jobs WHERE json_extract(spec,'$.name')=?", (name,)).fetchone(), 'capture name already requested')
        spec = dict(item, name=name, case=str(V.origin_case(item['origin'])), route=str(L.input_path(root, item['route_path'])),
                    build=str(build), build_sha256=L.digest(build / 'scene-start-probe'))
        insert(db, job, 'verify', request, spec)
        db.execute("UPDATE jobs SET state='starting',started=?,boot=? WHERE id=?", (time.time(), BOOT, job))
    return {'id': job}


def register(root, payload, *, save, runs_root=None):
    item = inspect_result(root, payload)
    name = payload['name']
    require(isinstance(name, str) and V.NAME.fullmatch(name), 'invalid registration name')
    tags, notes = payload.get('tags', []), payload.get('notes', '')
    require(isinstance(tags, list) and all(isinstance(t, str) for t in tags) and isinstance(notes, str), 'invalid notes or tags')
    route = L.input_path(root, item['route_path'])
    source = {'kind': 'search', 'path': payload.get('source') or item['route_path']}
    if payload.get('job'):
        source['search_job'] = payload['job']
    capture = item['evidence'].get('capture')
    report = V.resolve_path(capture) if capture else None
    build = result_build(root, payload.get('job'))
    claim = V.replay_summary(V.route_of(route), build)
    if report:
        expected = V.claim_from_report(S.document(report))
        require(not expected or all(expected.get(k) is None or claim.get(k) == expected[k] for k in ('match_frames', 'outcome')),
                'capture claim disagrees with replay')
    result = dict(item, name=name, tags=tags, notes=notes, claimed=claim, build=str(build))
    if save:
        dest = (runs_root or V.RUNS) / item['fighter'] / item['course'] / (name + '.json')
        # Retrying an identical browser write returns its original receipt.
        if dest.exists():
            existing = V.validate_run(json.loads(dest.read_text()))
            require(existing['route_sha256'] == item['route_sha256'] and existing['tags'] == sorted(set(tags))
                    and existing['notes'] == notes and existing['source'].get('path') == source['path'], 'run name already exists')
        else:
            captured = report.parent / 'route.json' if report else None
            if captured is not None:
                require(V.route_sha256(V.route_of(captured)) == item['route_sha256'], 'capture belongs to another route')
            dest = V.register(captured or route, name, report, tags, notes, source, runs_root or V.RUNS, build_dir=build)
        result['registered'] = V.display_path(dest)
    return result


def routes(root, origin):
    fighter, course, *_ = V.origin_rules(origin)
    paths = list((V.RUNS / fighter / course).glob('*.json'))
    for folder in (L.LOCAL / 'tour', L.LOCAL / 'search'):
        paths.extend(folder.glob('*/best.json'))
    paths.extend((root / 'jobs').glob('*/output/best.json'))
    paths.extend((root / 'jobs').glob('*/output/route.json'))
    found = []
    for p in paths:
        doc = S.document(p)
        route = doc.get('route', doc)
        if isinstance(route, dict) and route.get('schema') == V.ROUTE_SCHEMA and route.get('origin') == origin:
            found.append(dict(path=V.display_path(p), ticks=len(route['pads'])))
    return sorted(found, key=lambda r:(r['ticks'], r['path']))


def request(root, op, p, *, runs_root=None):
    if op == 'options':
        return L.options(root)
    if op == 'origins':
        return L.origins()
    if op == 'routes':
        return routes(root, p['origin'])
    if op == 'list':
        return listing(root)
    if op == 'history':
        return past()
    if op == 'detail':
        return detail(root, p['id'])
    if op == 'preview':
        spec = L.launch(root, p['request'], L.identifier(p['key']), save=True)
        req = spec['repeat']
        cli = [sys.executable, '-B', str(L.HERE / 'searchctl.py'), 'submit', spec['tool'], '--key', p['key']]
        for name in ('fighter', 'course', 'origin', 'route', 'vocabulary', 'vocab_name', 'vocab_source', 'label'):
            if req.get(name):
                cli.extend(['--' + name.replace('_', '-'), req[name]])
        for name in ('ibg', 'calibrate'):
            if req.get(name):
                cli.append('--' + name)
        if req.get('rng_codes') is False:
            cli.append('--no-rng-codes')
        spec['managed_command'] = [*cli, '--', *req['args']]
        return spec
    if op == 'submit':
        return enqueue(root, p['key'], p['request'])
    if op in ('stop', 'cancel', 'finish-orders', 'move'):
        return control(root, op, p['id'], p)
    if op in ('resume', 'rerun'):
        with database(root) as db:
            old = get(db, p['id'])
        if op == 'resume' and old['kind'] != 'search':
            # Continue an interrupted comparison from its durable capture.
            folder = L.LOCAL / 'routes' / old['spec']['name']
            require((folder / 'capture.json').is_file() and not (folder / 'validation.json').exists(),
                    'no pending capture comparison')
            job = L.identifier(p['key'])
            with database(root, True) as db:
                if db.execute('SELECT 1 FROM jobs WHERE id=?', (job,)).fetchone():
                    require(get(db, job)['parent'] == old['id'], 'request ID already used')
                else:
                    require(old['state'] in ('interrupted', 'failed', 'stopped'), 'capture is still active')
                    require(not db.execute("""SELECT 1 FROM jobs WHERE kind=? AND json_extract(spec,'$.name')=?
                                  AND state IN ('starting','running','stopping')""", (old['kind'], old['spec']['name'])).fetchone(),
                            'this capture is already being compared')
                    insert(db, job, old['kind'], old['request'], old['spec'], parent=old['id'])
                    db.execute("UPDATE jobs SET state='starting',started=?,boot=? WHERE id=?", (time.time(), BOOT, job))
            return {'id': job}
        return enqueue(root, p['key'], old['spec'].get('repeat', old['request']), old['id'], op == 'resume')
    if op == 'select':
        return inspect_result(root, p)
    if op == 'verify':
        return verify(root, p)
    if op in ('registration', 'register'):
        return register(root, p, save=op == 'register', runs_root=runs_root)
    raise ValueError('unknown search operation')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    cmds = parser.add_subparsers(dest='op', required=True)
    cmds.add_parser('routes').add_argument('origin')
    for name in ('options', 'origins', 'history', 'list', 'worker'):
        cmds.add_parser(name)
    for name in ('detail', 'follow', 'execute', 'stop', 'cancel', 'finish-orders', 'move', 'resume', 'rerun'):
        sub = cmds.add_parser(name)
        sub.add_argument('id')
        if name in ('resume', 'rerun'):
            sub.add_argument('--key', default=uuid.uuid4().hex)
        if name == 'move':
            sub.add_argument('--before', help='queued job ID; omit to move to the end')
        if name == 'finish-orders':
            sub.add_argument('--round', required=True)
    for name in ('preview', 'submit'):
        sub = cmds.add_parser(name)
        sub.add_argument('tool', choices=L.TOOLS)
        sub.add_argument('--fighter', required=True)
        sub.add_argument('--course', required=True)
        sub.add_argument('--origin')
        sub.add_argument('--ibg', action='store_true')
        sub.add_argument('--no-rng-codes', dest='rng_codes', action='store_const', const=False,
                         help="the origin without the fighter's steered RNG code, which one that has it gets (rng_steer.py)")
        sub.add_argument('--calibrate', action='store_true')
        sub.add_argument('--route')
        sub.add_argument('--label')
        sub.add_argument('--vocab-name')
        sub.add_argument('--vocab-source')
        sub.add_argument('--vocabulary', choices=('shared', 'copy', 'fresh'), default='shared')
        sub.add_argument('--key', default=uuid.uuid4().hex)
    for name in ('select', 'verify', 'registration', 'register'):
        sub = cmds.add_parser(name)
        sub.add_argument('path')
        sub.add_argument('--job', help='use the producing job’s native build and capture provenance')
        if name == 'select':
            sub.add_argument('--inspect', action='store_true', help='replay the selected route')
        if name == 'verify':
            sub.add_argument('--key', default=uuid.uuid4().hex)
        if name != 'select':
            sub.add_argument('--name', required=name != 'verify')
        if name in ('registration', 'register'):
            sub.add_argument('--notes', default='')
            sub.add_argument('--tags', nargs='*', default=[])
    words = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if '--' in words:
        pos = words.index('--')
        words, extra = words[:pos], words[pos + 1:]
    p = vars(parser.parse_args(words))
    root, op = p.pop('root').resolve(), p.pop('op')
    if op == 'worker':
        return worker(root)
    if op == 'execute':
        return execute(root, p['id'])
    if op == 'follow':
        previous = None
        while True:
            item = detail(root, p['id'])
            update = {k: item.get(k) for k in ('state', 'phase', 'progress', 'log', 'error', 'result')}
            if update != previous:
                print(json.dumps(update, default=str), flush=True)
                previous = update
            if item['state'] in (*TERMINAL, 'historical', 'exited'):
                return
            time.sleep(3)
    key = p.pop('key', uuid.uuid4().hex)
    payload = {'request': dict(p, args=extra), 'key': key} if op in ('submit', 'preview') else dict(p, key=key)
    print(json.dumps(request(root, op, payload), indent=2, default=str))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, RuntimeError) as exc:
        sys.exit(str(exc))
