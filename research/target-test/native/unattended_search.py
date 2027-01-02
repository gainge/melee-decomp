#!/usr/bin/env python3
"""An unattended search of a pairing, from a time to beat to a route verified in Dolphin.

The course loop (frame_course.py) finds the route and decides what is searched. This is what stands round it, which is the same for
every pairing and is got wrong when typed by hand: the time in ticks, the settings a course's own facts call for, code that does not
change under a search, a limit that holds, one place to wait, and a route's way to Dolphin, the viewer and a Lua table.

    facts   what is known of a pairing before a search of it: the time to beat, its start, what on the course moves
    launch  a search of it from nothing, as a unit of its own
    watch   waits for the next thing worth saying, and says it once
    status  where a search stands
    take    its soonest route, or a given one: pared, captured, and once it matches registered and exported
    end     the search stopped if it still runs, what it learned kept for the fighter, its copy of the code removed

Unattended is what these searches are: the loop starts from nothing and is given no order, route or input. So a launch takes no seed
route, and nothing here offers a way to steer one that runs.

A search's files stand side by side in local/tour: NAME/ (the loop's folder), NAME.search.json (what was asked and what has been
told), NAME.log, NAME.pkl (its vocabulary) and NAME.tree (the code it runs).
"""
import argparse
import csv
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import definitions as D
import references
import rng_steer
import route as R

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TT = HERE.parent
LOCAL = TT / 'local'
TOUR = LOCAL / 'tour'
ASSETS = LOCAL / 'extracted/files'
RECORDS = TT / 'runs/records.json'
SHEETS = {'rta': TT / 'resources/MM_Times_RTA.csv', 'tas': TT / 'resources/MM_Times_TAS.csv'}

STARTS = 125            # the tick a match's timer starts at
HOURS = 6.0             # a search's limit when none is asked for
LONG = 750              # ticks to beat above which a course is long: its searches hold states for longer, and the beam is narrowed to suit
MOST = 3                # targets that move from which each is worth pricing by where it will be
GAIN = 0.02             # share of a route's ticks a sooner one is worth telling for
STALL = 2.0             # hours without a sooner route that are worth telling
TOOLS = ('frame_course.py', 'frame_orders.py', 'frame_beam.py', 'order_descent.py', 'search.py')
STOPPED = 'SystemExit: 143'     # how a search's helper ends when it is told to: no crash


def require(held, message):
    if not held:
        raise SystemExit(message)


def python():
    return str(ROOT / '.venv/bin/python')


def run(*words, **options):
    return subprocess.run([str(word) for word in words], cwd=ROOT, text=True, capture_output=True, **options)


# The time to beat.

def centiseconds(frames):
    """What the timer shows at a match's frame: its hundredths are 99 to the second's last frame."""
    return frames // 60 * 100 + 99 * (frames % 60) // 59


def beat(time_to_beat):
    """The most frames, and ticks, that show a time under `time_to_beat` (centiseconds)."""
    frames = next(frames for frames in range(time_to_beat * 60 // 100 + 2, -1, -1) if centiseconds(frames) < time_to_beat)
    return {'centiseconds': time_to_beat, 'frames': frames, 'ticks': frames + STARTS}


def sheet_time(path, fighter, course):
    """The user's snapshot sheet's cell for a pairing, as references.parse_cell reads it; None where it has none."""
    rows = list(csv.reader(path.read_text().splitlines()))
    columns = [f'{references.slug(name)}-targets' for name in rows[0][1:]]
    row = next((row for row in rows[1:] if row and references.slug(row[0]) == fighter), None)
    if row is None or course not in columns or columns.index(course) + 1 >= len(row):
        return None
    return references.parse_cell(row[columns.index(course) + 1])


def recorded(fighter, course, asked, path=RECORDS):
    """The time to beat put into the run viewer's records where they have none for the pairing: what was done, in words."""
    text = path.read_text()
    value = json.loads(text)
    key, held = f'{fighter}/{course}', value['records'].get(f'{fighter}/{course}')
    if held:
        return None if held['centiseconds'] == asked['centiseconds'] else f"records.json holds {held['centiseconds'] / 100:.2f} for the pairing ({held['source']}): left as it is"
    value['records'][key] = {'centiseconds': asked['centiseconds'], 'source': asked['source']}
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')
    return f'{key} added to records.json: to be committed'


# What is known before a search.

def mismatch(fighter, course):
    """Whether the fighter is on a course not its own."""
    home = D.course_for(fighter)
    return home is None or home.name != course


def start_of(fighter, course, ibg, cstick):
    """The pairing's start for these modes, a steered fighter's with its code; None before it is calibrated."""
    found = R.calibrated_cases(D.setup_for(fighter, course), ibg=ibg, cstick=cstick, rng_codes=fighter in rng_steer.FIGHTERS)
    return found[0] if found else None


def newest_build():
    found = sorted((path.stat().st_mtime, path.parent) for path in (ROOT / 'build').glob('host-*/native-gate/scene-start-probe'))
    return found[-1][1] if found else None


def vocabulary_of(fighter, cstick):
    """(where what searches of the fighter learn is kept, what a new one starts from).

    A vocabulary is of the inputs it was made for: read by a search of other inputs, one with the C-stick is as good as empty and one
    without is half so. Each has a file of its own, and a first search with the C-stick starts from the other's, for its surveys."""
    plain, own = TOUR / f'{fighter}-vocabulary.pkl', TOUR / f"{fighter}{'-cstick' if cstick else ''}-vocabulary.pkl"
    return own, next((path for path in (own, plain) if path.exists()), None)


def course_facts(case, build):
    """What of the course moves and hurts. Which targets move is the engine's to say: on Luigi's course all of them do, and the
    stage's file has none that does."""
    import shot_survey
    import sim
    import stage_view
    origin = R.Origin(case)
    with R.RouteSession((build / 'scene-start-probe').resolve(), ASSETS.resolve(), origin) as session, sim.World(session, ticks=900, calibrate=False) as world:
        moving, targets = sorted(shot_survey.moving(world.track, STARTS)), sorted(world.track[STARTS])
    view = stage_view.load_course(D.resolve_setup(origin.setup)[1].name)
    return {'targets': len(targets), 'moving': moving, 'still': [slot for slot in targets if slot not in moving],
            'moving_floors': any(isinstance(joint['offset'][0], list) for joint in view['joints']),
            'throws_fighter': bool(view['hazards'] or view['flippers'])}


def facts(fighter, course, asked=None, ibg=False, cstick=None, build=None):
    """Everything a launch goes by, each from where it is kept. `asked`: the time to beat in seconds, else the sheet's RTA."""
    require(fighter in D.FIGHTERS, f"no fighter {fighter}: {', '.join(D.FIGHTERS)}")
    require(course in D.COURSES, f"no course {course}: {', '.join(D.COURSES)}")
    away = mismatch(fighter, course)
    cstick = away if cstick is None else cstick
    sheets = {kind: sheet_time(path, fighter, course) for kind, path in SHEETS.items()}
    sheet = (sheets['rta'] or {}).get('centiseconds')
    given = round(asked * 100) if asked is not None else None
    agrees = '; resources/MM_Times_RTA.csv agrees' if given is not None and given == sheet else ''
    source = f'record supplied by the user on {datetime.date.today().isoformat()}{agrees}' if given is not None else 'RTA record, resources/MM_Times_RTA.csv (user snapshot sheet)'
    build = Path(build).resolve() if build else newest_build()
    case, (_, vocabulary) = start_of(fighter, course, ibg, cstick), vocabulary_of(fighter, cstick)
    import frame_beam
    return {'fighter': fighter, 'course': course, 'mismatch': away, 'ibg': ibg, 'cstick': cstick, 'steered_rng': fighter in rng_steer.FIGHTERS,
            'beat': {**beat(given or sheet), 'source': source} if given or sheet else None, 'sheets': sheets,
            'case': str(case) if case else None, 'build': str(build) if build else None, 'vocabulary': str(vocabulary) if vocabulary else None,
            'articles': list(D.FIGHTERS[fighter].articles), 'throws_items': fighter in frame_beam.THROWERS, 'tether': fighter in frame_beam.TETHERS,
            'on_the_course': course_facts(case, build) if case and build else None, 'running': running()}


def running():
    """Searches on the host now: two slow each other more than they share, and the memory is one search's."""
    found = []
    for proc in Path('/proc').iterdir():
        try:
            words = (proc / 'cmdline').read_bytes().decode(errors='replace').split('\0') if proc.name.isdigit() else []
        except OSError:
            continue
        if any(Path(word).name in TOOLS for word in words[:4]) and 'status' not in words:
            found.append(f"{proc.name} {next(Path(word).name for word in words[:4] if Path(word).name in TOOLS)}")
    return found


# What a loop is asked for.

def host():
    """(workers of the arena, gigabytes a search may be given) of this host: two cores and three gigabytes are left to the rest of it."""
    total = next(int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemTotal:')) / (1 << 20)
    return max(2, (os.cpu_count() or 4) - 2), max(4, int(total) - 3)


def settings(known, hours, workers, ceiling):
    """frame_course's arguments for a pairing. Why each is what it is stands in course-loop.md's table of settings; what is chosen
    here is only which of them a course's facts call for, and how the hours are shared."""
    on, long = known['on_the_course'], known['beat']['ticks'] > LONG
    words = ['--arena', workers, '--memory', max(2, ceiling - 2), '--first-jobs', 2, '--hours', hours, '--rounds', 20,
             '--apart', 0.33, '--again', 0, '--order-beam', 1000 if long else 1500, '--beam', 500,
             # A descent for a quarter of the time at most: the first round and its refining come before one, and refining after it.
             '--descend', 2, '--descend-hours', round(min(2.0, hours / 4), 2), '--descend-beam', 500, '--descend-jobs', 2, '--descend-again', 2,
             '--descend-near', 0.06, '--descend-stale', 12, '--descend-suffixes', '--descend-turned', 6, '--descend-ways', 3, '--after-descent', 4,
             '--noise', 2, '--moves', 1, '--tries', 1, '--lift', '--steer', '--near', 0.06, '--hope', '--stale', 0.01, '--idle', 3, '--survey', 2,
             '--partial', '--beside', '--passes', 2, '--segments', '--lanes', 2, '--rank-width', 3000]
    if on['moving']:
        words += ['--cycles']
    if len(on['moving']) >= MOST:
        words += ['--intercept']
    if on['still']:
        words += ['--strikes']
    if on['throws_fighter']:
        words += ['--launch-survey']
    return [str(word) for word in words]


def left_to_choose(known):
    """What a pairing has that no setting is chosen for here: the table says what each is worth, and a launch takes them after --."""
    return [f'{what}: see course-loop.md, {flags}' for held, what, flags in (
        (known['throws_items'], 'the fighter throws items', '--throws and what goes with it'),
        (known['tether'], 'the fighter has a tether', '--tether')) if held]


# A search and what is kept of it.

def record_of(name=None):
    """A search's record: the one named, else the one begun last."""
    found = sorted(TOUR.glob('course-*.search.json'), key=lambda path: json.loads(path.read_text())['began'])
    if name:
        found = [path for path in found if path.name == f'{name}.search.json']
    require(found, f"no search {name or 'launched from here'} in {TOUR}")
    return json.loads(found[-1].read_text())


def keep(record):
    path = TOUR / f"{record['name']}.search.json"
    pending = path.with_suffix('.pending')
    pending.write_text(json.dumps(record, indent=1) + '\n')
    pending.replace(path)


def active(unit):
    return run('systemctl', '--user', 'is-active', unit).stdout.strip() in ('active', 'activating', 'deactivating')


def next_name(fighter, course, modes):
    numbers = [int(match[1]) for match in (re.match(r'course-(\d+)', path.name) for path in TOUR.glob('course-*')) if match]
    return '-'.join([f'course-{max(numbers, default=0) + 1}', fighter, course.removesuffix('-targets'), *modes])


def freeze(tree, commit=None):
    """The code as committed (or at `commit`), in a tree of its own: a loop starts its tools anew for hours, and each loads what it
    finds then."""
    changed = '' if commit else run('git', 'status', '--porcelain', '--', HERE).stdout.strip()
    require(not changed, f'the harness has changes that are not committed, and a search runs what is:\n{changed}')
    made = run('git', 'worktree', 'add', '--detach', tree, commit or 'HEAD')
    require(not made.returncode, made.stderr)
    # Captures, cases and assets are in no commit, and a case names its captures from the tree it is read in.
    (tree / TT.relative_to(ROOT) / 'local').symlink_to(LOCAL)
    return run('git', '-C', tree, 'rev-parse', 'HEAD').stdout.strip()


def begin(record):
    """The loop as a unit of its own, which ends at its hours whatever it is at: the loop begins no round it has no time for, but
    one that has begun it finishes, and the first it never holds to the clock."""
    began = run('systemd-run', '--user', '--collect', f"--unit={record['unit']}", '-p', f"MemoryMax={record['ceiling']}G", '-p', 'MemorySwapMax=0',
                '-p', f"RuntimeMaxSec={int(record['hours'] * 3600)}", '-p', f'WorkingDirectory={ROOT}', '-p', f"StandardOutput=append:{TOUR / record['name']}.log",
                '-p', 'StandardError=inherit', *record['command'])
    require(not began.returncode, began.stderr)
    time.sleep(3)
    require(active(record['unit']), f"the loop ended as it began: see {TOUR / record['name']}.log")


def launch(args):
    known = facts(args.fighter, args.course, args.time, args.ibg, args.cstick, args.build_dir)
    require(known['beat'], 'no time to beat: the sheets have none for the pairing, so give --time')
    require(known['build'], 'no search build: make one with gate.py')
    modes = [mode for mode in ('ibg', 'cstick') if known[mode]]
    require(known['case'], f"no start for {args.fighter} on {args.course} ({', '.join(modes) or 'standard'}): make one as course-loop.md says under Before a run")
    require('--seed' not in args.extra, 'an unattended search starts from nothing: no --seed')
    require(args.hours > 0, 'a search needs hours')
    workers, ceiling = host()
    name = next_name(args.fighter, args.course, modes)
    folder, tree, vocabulary = TOUR / name, TOUR / f'{name}.tree', TOUR / f'{name}.pkl'
    chosen = settings(known, args.hours, workers, ceiling) + args.extra
    command = [python(), '-B', str(tree / HERE.relative_to(ROOT) / 'frame_course.py'), '--case', known['case'], '--asset-root', str(ASSETS),
               '--output', str(folder), '--build-dir', known['build'], '--vocabulary', str(vocabulary), *chosen]
    import frame_course
    asked = frame_course.parse(command[3:])         # a word the loop does not know is found here and not once it has begun
    require(asked.hours == args.hours, 'give the limit as --hours before the --')
    record = {'name': name, 'unit': f'btt-{name}', 'fighter': args.fighter, 'course': args.course, 'modes': modes, 'steered_rng': known['steered_rng'],
              'beat': known['beat'], 'hours': args.hours, 'ceiling': ceiling, 'case': known['case'], 'build': known['build'], 'command': command,
              'vocabulary': known['vocabulary'], 'told': {}}
    said = {'name': name, 'beat': known['beat'], 'hours': args.hours, 'modes': modes, 'course': known['on_the_course'], 'settings': ' '.join(chosen),
            'vocabulary': known['vocabulary'] or 'none: learned from nothing', 'left_to_choose': left_to_choose(known)}
    if args.dry_run:
        return {**said, 'dry_run': True, 'running': known['running']}
    require(not known['running'], f"a search is running already: {', '.join(known['running'])}")
    said['records'] = recorded(args.fighter, args.course, known['beat'])
    record['commit'] = freeze(tree)
    if known['vocabulary']:
        shutil.copy(known['vocabulary'], vocabulary)
    record['began'] = record['clock'] = time.time()
    keep(record)
    begin(record)
    return {**said, 'unit': record['unit'], 'commit': record['commit']}


def resume(args):
    """A search that has ended gone on with for more hours, on the code and the settings it had."""
    record = record_of(args.name)
    require(not active(record['unit']), 'it is still running')
    require(not running(), f"a search is running already: {', '.join(running())}")
    record['command'][record['command'].index('--hours') + 1] = str(args.hours)
    record.update(hours=args.hours, clock=time.time())
    record['told'].pop('stalled', None)
    record.pop('ended', None)
    if not (TOUR / f"{record['name']}.tree").exists():
        freeze(TOUR / f"{record['name']}.tree", record['commit'])
    keep(record)
    begin(record)
    return {'name': record['name'], 'hours': args.hours}


# What has come of it.

_read = {}


def ticks_in(path):
    """The ticks of a route's file, None for any other; read again only once it has changed."""
    try:
        stamp = path.stat().st_mtime_ns
        if _read.get(path, (None,))[0] != stamp:
            value = json.loads(path.read_text())
            _read[path] = stamp, len(value['pads']) if isinstance(value, dict) and 'pads' in value else None
        return _read[path][1]
    except (OSError, ValueError):
        return None


def routes(folder):
    """[(ticks, written, path)] of the whole routes in a loop's folder, the soonest first and of equals the first written. What a
    search reached before it was given up, and the stretches it timed pairs of targets on, are routes in form and end short."""
    found = []
    for path in folder.rglob('*.json'):
        if path.name.endswith(('.reached.json', '.until.json', '.leader.json')) or path.name.startswith('pair-'):
            continue
        ticks = ticks_in(path)
        if ticks:
            found.append((ticks, path.stat().st_mtime, path))
    return sorted(found)


def crashes(folder):
    """The logs of searches that ended by a fault, each with its last line."""
    found = {}
    for path in [folder.with_name(folder.name + '.log'), *folder.rglob('*.log'), *folder.rglob('*.out')]:
        try:
            lines = [line for line in path.read_text(errors='replace').splitlines() if line.strip()]
        except OSError:
            continue
        if any('Traceback' in line or 'MemoryError' in line for line in lines) and STOPPED not in lines[-1]:
            found[str(path)] = lines[-1][:300]
    return found


def searching(folder):
    """Whether a search has got under way: its surveys are made and its frontier moves."""
    return any('"event": "tick"' in path.read_text(errors='replace') for path in folder.glob('round-*/**/*.jsonl'))


def look(record, folder, alive, now):
    """The next thing worth saying of a search, or None: (what, the rest), noted in the record as told so that it is said once.

    Said are faults, that it is under way, its first whole route, the one that beats the time, each sooner than the last told by a
    share (GAIN) of it, a stretch of hours with none (STALL), and its end. Rounds are not: most keep a tick or nothing."""
    told, target = record['told'], record['beat']['ticks']
    new = {path: line for path, line in crashes(folder).items() if path not in told.get('crashes', [])}
    if new:
        told.setdefault('crashes', []).extend(new)
        return 'crash', {'logs': new}
    if not told.get('searching') and searching(folder):
        told['searching'] = True
        return 'searching', {}
    found = routes(folder)
    if found:
        ticks, written, path = found[0]
        last = told.get('ticks')
        route = {'ticks': ticks, 'frames': ticks - STARTS, 'time': centiseconds(ticks - STARTS) / 100, 'to_go': ticks - target, 'route': str(path)}
        what = ('beaten' if ticks <= target and (last is None or last > target) else 'first' if last is None else 'gain' if ticks <= last * (1 - GAIN) else None)
        if what:
            told['ticks'] = ticks
            return what, {**route, 'was': last}
        since = (now - max(written, record['clock'])) / 3600
        if alive and since >= STALL and told.get('stalled') != ticks:
            told['stalled'] = ticks
            return 'stalled', {**route, 'hours_since': round(since, 1)}
    if not alive:
        return 'ended', {'at_its_limit': now - record['clock'] >= record['hours'] * 3600, **(route if found else {'route': None})}
    return None


def watch(args):
    record, until = record_of(args.name), time.time() + args.minutes * 60
    folder = TOUR / record['name']
    while True:
        # (Asked before the folder is looked at: what a search writes as it ends is then seen with its end or before.)
        alive = active(record['unit'])
        said = look(record, folder, alive, time.time())
        if said:
            keep(record)
            return {'event': said[0], 'name': record['name'], 'hours_in': round((time.time() - record['clock']) / 3600, 1), **said[1]}
        if time.time() >= until:
            return {'event': 'quiet', 'name': record['name'], 'hours_in': round((time.time() - record['clock']) / 3600, 1)}
        time.sleep(20)


def status(args):
    import frame_course
    record = record_of(args.name)
    folder = TOUR / record['name']
    found, now, alive = routes(folder), time.time(), active(record['unit'])
    soonest = [{'ticks': ticks, 'time': centiseconds(ticks - STARTS) / 100, 'route': str(path.relative_to(folder))} for ticks, _, path in found[:3]]
    print('\n'.join(frame_course.status(folder)))
    return {'name': record['name'], 'running': alive, 'hours_in': round((now - record['clock']) / 3600, 1), 'of': record['hours'], 'beat': record['beat'], 'soonest': soonest,
            'to_go': found[0][0] - record['beat']['ticks'] if found else None, 'hours_since_gain': round((now - found[0][1]) / 3600, 1) if found else None,
            'crashes': crashes(folder), 'taken': record.get('taken', [])}


# A route's way out.

def take(args):
    """A route pared and captured; registered and exported only if the capture matches it to its end."""
    record = record_of(args.name)
    found = routes(TOUR / record['name'])
    require(args.route or found, 'it has no whole route yet')
    route = Path(args.route or found[0][2]).resolve()
    ticks, build = ticks_in(route), record['build']
    require(ticks, f'{route} is no route')
    frames, short = ticks - STARTS, '-'.join([record['fighter'], record['course'].removesuffix('-targets'), *record['modes']])
    number = next(number for number in range(1, 100) if not (LOCAL / f'routes/beam-{short}-{frames}-{number:02d}').exists())
    name = f'beam-{short}-{frames}-{number:02d}'
    pared = TOUR / f"{record['name']}.{name}.json"

    def step(tool, *words):
        done = run(python(), '-B', HERE / tool, *words)
        require(not done.returncode, f'{tool} failed:\n{(done.stdout + done.stderr)[-2000:]}')
        return done.stdout

    step('pare.py', '--case', record['case'], '--route', route, '--output', pared, '--build-dir', build)
    step('route_capture.py', 'submit', '--case', record['case'], '--route', pared, '--name', name, '--build-dir', build)
    step('route_capture.py', 'finish', '--name', name, '--build-dir', build)
    capture = json.loads((LOCAL / f'routes/{name}/validation.json').read_text())
    said = {'name': name, 'ticks': ticks, 'frames': frames, 'time': centiseconds(frames) / 100, 'beats': ticks <= record['beat']['ticks'], 'status': capture['status']}
    if capture['status'] != 'matched_terminal':
        # The engine and the game part: a fault of the engine's to find, and no run to register.
        return {**said, 'matched_prefix': capture['matched_prefix'], 'first_failure': capture['first_failure']}
    tags = ['unattended', 'course-loop', *record['modes'], *(['steered-rng'] if record['steered_rng'] else [])]
    step('run_view.py', 'register', LOCAL / f'routes/{name}', '--name', name, '--tags', ','.join(tags), '--notes', args.notes, '--build-dir', build,
         '--source-path', (TOUR / record['name']).relative_to(ROOT), '--source-commit', record['commit'])
    run_file = TT / f"runs/{record['fighter']}/{record['course']}/{name}.json"
    exported = json.loads(step('lua_export.py', 'prepare', run_file, '--build-dir', build, '--wait').strip().splitlines()[-1])
    lua = LOCAL / f'lua-out/{name}.lua'
    if exported.get('outcome_verified'):
        lua.parent.mkdir(exist_ok=True)
        step('lua_export.py', 'download', exported['id'], '--out', lua)
    record.setdefault('taken', []).append(name)
    keep(record)
    return {**said, 'run_file': str(run_file.relative_to(ROOT)), 'lua': str(lua.relative_to(ROOT)) if exported.get('outcome_verified') else None,
            'lua_verified': bool(exported.get('outcome_verified'))}


def end(args):
    record = record_of(args.name)
    folder, tree = TOUR / record['name'], TOUR / f"{record['name']}.tree"
    if active(record['unit']):
        run('systemctl', '--user', 'stop', record['unit'])
    require(not active(record['unit']), 'it has not stopped yet: ask again')
    own, _ = vocabulary_of(record['fighter'], 'cstick' in record['modes'])
    learned = folder / 'vocabulary.pkl'
    if learned.exists():
        import tidy
        tidy.publish(own, learned.read_bytes())
    if tree.exists():
        # The link goes first, and by itself: what it leads to is every capture there is.
        (tree / TT.relative_to(ROOT) / 'local').unlink(missing_ok=True)
        gone = run('git', 'worktree', 'remove', tree)
        require(not gone.returncode, gone.stderr)
    record['ended'] = time.time()
    keep(record)
    return {'name': record['name'], 'vocabulary': str(own.relative_to(ROOT)) if learned.exists() else 'none written: the fighter keeps the one it had',
            'taken': record.get('taken', [])}


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('facts', 'launch'):
        command = commands.add_parser(name)
        command.add_argument('--fighter', required=True)
        command.add_argument('--course', required=True, help="a registered course, e.g. 'pichu-targets'")
        command.add_argument('--time', type=float, help="the time to beat in seconds, e.g. 7.70 (else the RTA sheet's)")
        command.add_argument('--ibg', action='store_true', help='with the Invincibility Bypass Glitch')
        command.add_argument('--cstick', action=argparse.BooleanOptionalAction, default=None,
                             help="with the C-stick let through (else on a course not the fighter's own, and not on its own)")
        command.add_argument('--build-dir', type=Path, help='the search build (else the newest build/host-*/native-gate)')
    command.add_argument('--hours', type=float, default=HOURS, help='the limit, which a search goes on to whether or not the time is beaten')
    command.add_argument('--dry-run', action='store_true', help='what would be launched, and nothing more')
    for name in ('resume', 'watch', 'status', 'take', 'end'):
        command = commands.add_parser(name)
        command.add_argument('name', nargs='?', help='the search (else the last begun)')
        if name == 'resume':
            command.add_argument('--hours', type=float, required=True, help='hours more')
        if name == 'watch':
            command.add_argument('--minutes', type=float, default=110.0, help='the longest wait')
        if name == 'take':
            command.add_argument('--route', type=Path, help='a route of the search (else its soonest)')
            command.add_argument('--notes', required=True, help="the run's notes: what it is, how it was found, and anything an agent or the user had a hand in")
    return parser


def main(argv=None):
    words = list(sys.argv[1:] if argv is None else argv)
    extra = words[words.index('--') + 1:] if '--' in words else []
    args = argument_parser().parse_args(words[:words.index('--')] if '--' in words else words)
    require(not extra or args.command == 'launch', 'only a launch takes settings after --')
    args.extra = extra
    asked = {'facts': lambda: facts(args.fighter, args.course, args.time, args.ibg, args.cstick, args.build_dir),
             'launch': lambda: launch(args), 'resume': lambda: resume(args), 'watch': lambda: watch(args), 'status': lambda: status(args),
             'take': lambda: take(args), 'end': lambda: end(args)}[args.command]
    said = asked()
    print(json.dumps(said, indent=1))
    return 1 if args.command == 'take' and said['status'] != 'matched_terminal' else 0


if __name__ == '__main__':
    sys.exit(main())
