"""Break the Targets, simulated: set up, check, replay, search and watch, from one command.

    ./btt setup                       once: the tools, the game's files from your ISO, the simulator
    ./btt doctor                      what is in place, and what to do about what is not
    ./btt starts                      the fighters and courses there are
    ./btt map mario@link              a course as text and a picture: targets, floors, coordinates
    ./btt fighter mario@link          what the fighter's plain moves do
    ./btt legs START                  what each target costs from each other, and likely orders
    ./btt show ROUTE                  what a route does, break by break and action by action
    ./btt replay mario@link           play the best registered run of a pairing, or any route file
    ./btt search mario@link           look for a route (strategies/README.md)
    ./btt python FILE                 a script of your own on the search API (native/lab.py)
    ./btt view                        watch runs in the browser
    ./btt export ROUTE                a Lua input table to try in your own Dolphin

A start is FIGHTER@COURSE, with options after colons: `peach@luigi:ibg:seed=7`. What the simulator
says of a route is a prediction until Dolphin has played it (portable-plan.md).
"""
import argparse
import functools
import datetime as dt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
import time
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
TT = HERE.parent
ROOT = TT.parents[1]
STRATEGIES = TT / 'strategies'
RESOURCES = TT / 'resources'
EXTRACTED = TT / 'local/extracted'
DOL = ROOT / 'orig/GALE01/sys/main.dol'
DTK = ROOT / 'build/tools/dtk'
BUILD = Path(os.environ.get('BTT_BUILD', ROOT / 'build/btt/native-gate'))
SEARCHES = ROOT / 'build/btt/searches'
MANIFEST = json.loads((TT / 'manifests/assets.json').read_text())
DOL_SHA1 = MANIFEST['expected_dol_sha1']
SCENE = 'scene-start-probe'
GIGABYTE = 1 << 30


class Problem(Exception):
    """Something the person at the keyboard can put right: said in words, with no traceback."""


# ---------------------------------------------------------------------------
# What a host needs, each with how to tell and how to put it right

def iso():
    found = sorted(path for path in RESOURCES.glob('*') if path.suffix.lower() in ('.iso', '.gcm', '.rvz', '.ciso'))
    return found[0] if found else None


def sources_newer():
    """A source of the simulator changed since it was built, or None."""
    built = (BUILD / SCENE).stat().st_mtime
    for folder, patterns in ((HERE, ('*.c', '*.h', '*.inc')), (ROOT / 'src', ('*.c', '*.h', '*.inc'))):
        for pattern in patterns:
            for path in folder.rglob(pattern):
                if path.stat().st_mtime > built:
                    return path
    return None


def host_problem():
    system, machine = platform.system(), platform.machine()
    if (system, machine) in (('Darwin', 'arm64'), ('Linux', 'x86_64')):
        return None
    if system == 'Windows':
        return 'Windows runs this through WSL: install Ubuntu there and start again inside it'
    return f'{system} on {machine} is not supported: Linux on x86-64 and macOS on Apple silicon are'


def compiler_problem():
    import toolchain
    if shutil.which(toolchain.DEFAULT_CC):
        works = subprocess.run([toolchain.DEFAULT_CC, '--version'], capture_output=True, text=True)
        if not works.returncode:
            return None
    return 'no C compiler: run `xcode-select --install`' if sys.platform == 'darwin' else \
        'no C compiler: run `sudo apt install build-essential`'


def packages_problem():
    missing = [name for name, module in (('ninja', 'ninja'), ('libclang', 'clang'), ('numpy', 'numpy')) if importlib.util.find_spec(module) is None]
    return f'missing from .venv: {", ".join(missing)}' if missing else None


def game_problem():
    if not DOL.is_file() or not (EXTRACTED / 'files').is_dir():
        return 'the game\'s files are not extracted'
    if hashlib.sha1(DOL.read_bytes()).hexdigest() != DOL_SHA1:
        return f'{DOL.relative_to(ROOT)} is not from Melee NTSC 1.02, the only version this simulates'
    wanted = {entry['path']: entry['size'] for entry in MANIFEST['assets']}
    wrong = [name for name, size in wanted.items() if not (path := EXTRACTED / name).is_file() or path.stat().st_size != size]
    return f'{len(wrong)} of the game\'s files are missing or cut short, {wrong[0]} for one' if wrong else None


def objects_problem():
    return None if (ROOT / 'build/GALE01/config.json').is_file() and (ROOT / 'build/binutils/powerpc-eabi-nm').is_file() else \
        'the original program is not split into objects, which the build checks itself against'


def simulator_problem():
    if not (BUILD / SCENE).is_file():
        return 'the simulator is not built'
    newer = sources_newer()
    return f'{newer.relative_to(ROOT)} has changed since the simulator was built' if newer else None


def runs_problem():
    done = subprocess.run([sys.executable, '-B', HERE / 'replay_runs.py', '--executable', BUILD / SCENE,
                           '--asset-root', EXTRACTED / 'files'], capture_output=True, text=True)
    return None if not done.returncode else 'registered runs do not replay as they should:\n' + (done.stdout + done.stderr)[-1500:]


def run(what, *command, **options):
    print(f'      {what}', flush=True)
    log = ROOT / 'build/btt/setup.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, 'w') as stream:
        done = subprocess.run([str(part) for part in command], cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, **options)
    if done.returncode:
        raise Problem(f'{what}: this failed. The end of {log.relative_to(ROOT)}:\n' + log.read_text()[-1500:])


def fetch_dtk():
    if not DTK.is_file():
        tag = json.loads((ROOT / 'flake.lock').read_text())['nodes']['decomp-toolkit']['original']['ref']
        DTK.parent.mkdir(parents=True, exist_ok=True)
        run('downloading decomp-toolkit, which reads the disc image', sys.executable, 'tools/download_tool.py', 'dtk', DTK, '--tag', tag)


def install_packages():
    run('installing Python packages into .venv', sys.executable, '-m', 'pip', 'install', '-q', '--disable-pip-version-check',
        '-r', TT / 'requirements.txt')


def extract_game():
    image = iso()
    if image is None:
        raise Problem(f'put your own disc image of Super Smash Bros. Melee (NTSC 1.02) in {RESOURCES.relative_to(ROOT)}/ and run this again')
    fetch_dtk()
    DOL.parent.mkdir(parents=True, exist_ok=True)
    # As they are on the disc (--no-decompress), which is what the manifests describe.
    copy = (DTK, 'vfs', 'cp', '--no-decompress', '-q')
    run('reading the game\'s program', *copy, f'{image}:sys/main.dol', DOL)
    if hashlib.sha1(DOL.read_bytes()).hexdigest() != DOL_SHA1:
        raise Problem(f'{image.name} is not Melee NTSC 1.02, the only version this simulates')
    for part in ('files', 'sys'):
        (EXTRACTED / part).mkdir(parents=True, exist_ok=True)
        run(f'extracting {part}/ (about a gigabyte)' if part == 'files' else 'extracting sys/', *copy, f'{image}:{part}/', f'{EXTRACTED / part}/')


def split_objects():
    ninja = Path(sys.executable).parent / 'ninja'
    run('preparing the original program', sys.executable, 'configure.py', '--ninja', ninja, '--no-always-apply', '--no-progress')
    run('splitting it into objects', ninja, 'build/GALE01/config.json', 'build/binutils')


def build_simulator():
    run('building the simulator (a minute or two)', sys.executable, '-B', HERE / 'build_skeleton.py', '--out', BUILD)


# (name, what is wrong with it or None, how setup puts it right or None)
NEEDS = (
    ('this computer', host_problem, None),
    ('C compiler', compiler_problem, None),
    ('Python packages', packages_problem, install_packages),
    ('game files', game_problem, extract_game),
    ('original objects', objects_problem, split_objects),
    ('simulator', simulator_problem, build_simulator),
    ('registered runs replay', runs_problem, None),
)


def setup(args):
    for name, problem, repair in NEEDS:
        wrong = problem()
        if wrong and repair:
            print(f'...   {name}: {wrong.splitlines()[0]}', flush=True)
            repair()
            wrong = problem()
        if wrong:
            raise Problem(f'{name}: {wrong}')
        print(f'ok    {name}', flush=True)
    print('\nReady. Try `./btt replay mario@link`, then `./btt search mario@link`.')


def doctor(args):
    import tidy
    bad = 0
    for name, problem, repair in NEEDS:
        # Each stands on those before it, so what follows a failure would only repeat it.
        wrong = problem()
        print(f'{"FAIL" if wrong else "ok":5} {name}' + (f': {wrong}' if wrong else ''), flush=True)
        if wrong:
            bad += 1
            if repair:
                print('      `./btt setup` puts this right')
            break
    print(f'      a search would have {tidy.cores()} workers and up to {tidy.available() * 0.6 / GIGABYTE:.0f} GB')
    optional = TT / 'local/dolphin'
    print(f'      Dolphin captures (optional, Linux only): {"set up" if optional.is_dir() else "not set up; nothing here needs them"}')
    return bad


# ---------------------------------------------------------------------------
# Routes

def simulator():
    if not (BUILD / SCENE).is_file():
        raise Problem('the simulator is not built yet: run `./btt setup`')
    return BUILD / SCENE


def said(result):
    if result.stop_reason == 'completed' and not result.remaining_targets:
        return f'cleared in {result.centiseconds / 100:.2f} ({result.match_frames} frames)'
    ending = 'fell' if result.terminal_json else 'the inputs end'
    return f'{10 - result.remaining_targets} of 10 targets, then {ending} (tick {result.ticks})'


def rank(result):
    """Fewer targets left, then sooner: what `search` keeps the best by."""
    return result.remaining_targets, result.match_frames if not result.remaining_targets else result.ticks


def read_route(path):
    """The route in a file, whether a bare route, a registered run or a search's folder."""
    import route as R
    path = Path(path)
    if path.is_dir():
        path = next((path / name for name in ('best.json', 'route.json') if (path / name).is_file()), path)
    try:
        value = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise Problem(f'cannot read a route from {path}: {error}') from None
    if isinstance(value, dict) and value.get('schema') == 'btt.states.v1' and value['states']:
        value = {'schema': 'btt.route.v1', 'origin': value['start'], 'pads': value['states'][0]['pads']}
    if not isinstance(value, dict) or 'pads' not in value.get('route', value):
        raise Problem(f'{path} holds no route')
    return R.Route.from_json(value.get('route', value)), value


def start_and_route(name):
    """(start, route) for a file, or for a start with a registered run."""
    from run_view import load_origin
    import fixed_start
    import replay_runs
    import route as R
    if fixed_start.is_spec(name) and not Path(name).exists():
        start = R.open_start(name)
        if start.recorded is None:
            raise Problem(f'no registered run plays from {name}: look for one with `./btt search {name}`')
        return start, start.recorded
    route, value = read_route(name)
    if value.get('schema') == 'btt.run.v1':
        start = replay_runs.start_of(value, json.loads(replay_runs.SEEDS.read_text())['seeds'])
    else:
        try:
            start = load_origin(route.origin_id)
        except (OSError, ValueError) as error:
            start = replay_runs.stand_in(route)
            if start is None:
                raise Problem(f'{name} begins from {route.origin_id}, which this computer does not have: {error}') from None
    return start, R.Route(start.id, route.pads)


def starts(args):
    from definitions import COURSES, FIGHTERS
    print('Fighters: ' + ', '.join(sorted(FIGHTERS)))
    print('\nCourses:  ' + ', '.join(sorted(name.removesuffix('-targets') for name in COURSES)))
    print('\nAny fighter on any course: `mario@link`. Options: `:ibg`, `:cstick`, `:plain` (no steered RNG), `:seed=N`.')


def replay(args):
    import route as R
    executable = simulator()
    start, route = start_and_route(args.route)
    with R.RouteSession(executable, EXTRACTED / 'files', start) as session:
        result = session.run(route, full=False)
    if args.json:
        print(json.dumps({'start': start.id, **R.summary(result)}))
    else:
        print(f'{start.id}: {said(result)}, simulated in {result.seconds * 1000:.0f} ms')


def course_map(args):
    import see
    from lab import Lab
    start, routes = None, []
    for name in args.of:
        import fixed_start
        if fixed_start.is_spec(name) and not Path(name).exists():
            import route as R
            own = R.open_start(name)
        else:
            own, route = start_and_route(name)
            routes.append(route.pads)
        if start is not None and own.setup != start.setup:
            raise Problem(f'{name} is of {own.id}, not of {start.id}: a map is of one course')
        start = start or own
    simulator()
    with Lab(start, build=BUILD, workers=1) as lab:
        value = see.course(lab)
        out = args.out or ROOT / 'build/btt/maps' / f'{start.id}.png'
        value['picture'] = str(lab.picture(out, args.tick, routes))
    print(json.dumps(value) if args.json else see.course_text(value) + f'\n\npicture: {value["picture"]}')


def show(args):
    import see
    from lab import Lab
    simulator()
    start, route = start_and_route(args.route)
    with Lab(start, build=BUILD, workers=1) as lab:
        if args.ticks:
            print(see.ticks_text(lab, route.pads, *args.ticks))
            return
        value = see.run(lab, route.pads)
        text = said(lab.check(route.pads))
        if args.out:
            value['picture'] = str(lab.picture(args.out, routes=[route.pads]))
    print(json.dumps(value) if args.json else see.run_text(value, text))


def legs(args):
    import see
    from lab import Lab
    simulator()
    with Lab(args.start, build=BUILD, workers=args.workers) as lab:
        table = lab.legs(told=None if args.json else lambda target, row: print(f'measured from {target}', file=sys.stderr, flush=True))
        orders = lab.orders(args.orders, table)
    print(json.dumps({'legs': {str(at): row for at, row in table.items()}, 'orders': orders}) if args.json else see.legs_text(table, orders))


def fighter(args):
    import see
    from lab import Lab
    simulator()
    with Lab(args.start, build=BUILD) as lab:
        value = see.fighter(lab)
    print(json.dumps(value) if args.json else see.fighter_text(value))


def python(args):
    """Not a search: whatever a script asks of the simulator, with its modules on the path."""
    environment = {**os.environ, 'BTT_BUILD': str(BUILD),
                   'PYTHONPATH': os.pathsep.join(filter(None, [str(HERE), str(STRATEGIES), os.environ.get('PYTHONPATH')]))}
    os.execve(sys.executable, [sys.executable, '-B', *args.own], environment)


def strategy_at(name):
    path = Path(name) if name.endswith('.py') else STRATEGIES / f'{name}.py'
    if not path.is_file():
        known = ', '.join(sorted(p.stem for p in STRATEGIES.glob('*.py')))
        raise Problem(f'no strategy {name!r}: give a file, or one of {known}')
    # So that a strategy can import others and anything of the simulator's.
    sys.path[:0] = [str(path.resolve().parent), str(STRATEGIES)]
    spec = importlib.util.spec_from_file_location(f'strategy_{path.stem}', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, 'search'):
        raise Problem(f'{path} has no search(lab, args, best): see {STRATEGIES.relative_to(ROOT)}/README.md')
    return path, module


class Stop(BaseException):
    """The clock or Ctrl-C. Not an Exception, or a strategy's own `except` could swallow it."""


class Clock:
    """Ends a strategy wherever it stands, but never the check of a route it has already given."""

    def __init__(self, minutes):
        self.busy, self.due = False, False
        signal.signal(signal.SIGALRM, self._ring)
        signal.signal(signal.SIGINT, self._ring)
        signal.signal(signal.SIGTERM, self._ring)
        signal.setitimer(signal.ITIMER_REAL, max(0.001, minutes * 60))

    def _ring(self, *_):
        if self.due or self.busy:
            self.due = True
            return
        self.due = True
        raise Stop

    def __enter__(self):
        self.busy = True

    def __exit__(self, *_):
        self.busy = False
        if self.due:
            raise Stop

    def stop(self):
        signal.setitimer(signal.ITIMER_REAL, 0)


def slack(args):
    from lab import Lab
    simulator()
    start, route = start_and_route(args.route)
    folder = args.out
    with Lab(start, build=BUILD, workers=args.workers) as lab:
        print('ticks sooner than the route that a fresh search of each stretch comes to by itself:\n')
        def told(row):
            sooner, goals, first, last, ends = row
            if not ends:
                print(f'    -  {",".join(map(str, goals)):<8} from {first}: not there by {last + 12}', flush=True)
                return
            path = folder / f'slack-{first}-{"-".join(map(str, goals))}.json'
            lab.save(path.resolve(), ends)
            end = ends[0]
            print(f'{sooner:>5}  {",".join(map(str, goals)):<8} from {first} to {last - sooner} (route {last})   ends ({end.x:.0f}, {end.y:.0f}) '
                  f'{"standing" if end.standing else "in the air"}, {end["jumps_used"]} jumps used   {path}', flush=True)
            lab.free(*ends)
        lab.slack(lab.whole(route.pads), most=args.most, seconds=args.seconds, told=told)
    print('\nIt need not fit what follows: lab.join(lab.load(FILE), route) tries.')


def splice(args):
    from lab import Lab
    from tidy import publish
    import route as R
    simulator()
    loaded = [start_and_route(path) for path in args.routes]
    start = loaded[0][0]
    if any(origin.setup != start.setup for origin, _ in loaded):
        raise Problem('these are routes of different starts')
    with Lab(start, build=BUILD, workers=args.workers) as lab:
        pads = lab.whole(lab.splice(*(route.pads for _, route in loaded)))
        for path, (_, route) in zip(args.routes, loaded):
            print(f'{said(lab.check(lab.whole(route.pads)))}: {path}')
        print(f'{said(lab.check(pads))}: {args.out}')
        publish(args.out, json.dumps(R.Route(start.id, pads).to_json()) + '\n')


def search(args, rest):
    import route as R
    from lab import Lab
    from tidy import publish
    simulator()
    path, module = strategy_at(args.strategy)
    own = argparse.ArgumentParser(prog=f'btt search ... --strategy {args.strategy}', description=module.__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    getattr(module, 'arguments', lambda parser: None)(own)
    if not getattr(module, 'PASSES_ON', None):
        # Nothing else is there to take them.
        args.own, rest = args.own + rest, []
    settings = own.parse_args(args.own)
    start = R.open_start(args.start)
    given = None
    if args.route:
        origin, route = start_and_route(args.route)
        if origin.setup != start.setup:
            raise Problem(f'{args.route} is a route of {origin.id}, not of {start.id}')
        given = route.pads
    output = Path(args.output or SEARCHES / f'{start.id}-{path.stem}-{dt.datetime.now():%Y%m%d-%H%M%S}').resolve()
    output.mkdir(parents=True, exist_ok=True)
    # The viewer looks in one folder.
    listed = output.is_relative_to(SEARCHES)
    settings.output, settings.rest, settings.minutes = output, rest, args.minutes
    report = {'schema': 'btt.lab-search.v1', 'start': start.id, 'strategy': path.stem, 'minutes': args.minutes,
              'settings': {key: str(value) for key, value in vars(settings).items() if key != 'output'}, 'found': []}
    best, failed, began = None, False, time.monotonic()

    def consider(lab, pads):
        nonlocal best
        try:
            result = lab.check(pads)
            if not result.remaining_targets and result.stop_reason != 'completed':
                # Its last target is broken and the run is over a tick on, where its time stands.
                pads = (*pads, *[lab.neutral] * 10)
                result = lab.check(pads)
                pads = pads[:result.ticks]
        except R.RouteExecutionError as error:
            print(f'a route the simulator cannot play was passed over: {str(error)[:200]}', flush=True)
            return
        if best is not None and rank(result) >= rank(best):
            return
        best = result
        minutes = (time.monotonic() - began) / 60
        report['found'].append({'minutes': round(minutes, 2), 'targets': 10 - result.remaining_targets, 'ticks': result.ticks,
                                'match_frames': result.match_frames})
        publish(output / 'best.json', json.dumps(R.Route(start.id, tuple(pads)).to_json()) + '\n')
        report['final'] = {'ticks': result.ticks, 'remaining_targets': result.remaining_targets, **{
            name: getattr(result, name) for name in ('stop_reason', 'outcome', 'match_frames', 'timer_seconds', 'timer_subframes')}}
        publish(output / 'report.json', json.dumps(report, indent=1) + '\n')
        print(f'{minutes:6.1f} min  {said(result)}', flush=True)

    print(f'{start.id} with {path.stem}, for {args.minutes:g} minutes or until Ctrl-C\nkept in {output}', flush=True)
    ended = None
    with Lab(start, build=BUILD, workers=args.workers) as lab:
        if given is not None:
            consider(lab, given)
        limit, ideas = Clock(args.minutes), None
        try:
            try:
                ideas = module.search(lab, settings, given)
                for pads in ideas:
                    if pads is not None:
                        with limit:
                            consider(lab, pads)
                # A tool a strategy runs is given a little less than its minutes.
                ended = 'its minutes were up' if time.monotonic() - began > 60 * args.minutes - 20 else 'the strategy had nothing left to try'
            except Stop:
                ended = 'stopped by the clock or by hand'
            except Exception:
                # A mistake in the strategy: whoever writes it needs to see where. What it found stands.
                traceback.print_exc()
                ended, failed = 'the strategy failed', True
        finally:
            limit.stop()
            if ideas is not None and hasattr(ideas, 'close'):
                ideas.close()
        moves = lab.moves
    report.update(moves=moves, ended=ended, seconds=round(time.monotonic() - began, 1))
    publish(output / 'report.json', json.dumps(report, indent=1) + '\n')
    print(f'\n{f"{moves:,} moves tried in " if moves else ""}{report["seconds"]:.0f} s of {args.minutes * 60:.0f}: {ended}')
    if best is None:
        print('No route came of it.')
        return 1
    where = output.relative_to(ROOT) if output.is_relative_to(ROOT) else output
    print(f'Best: {said(best)}, a prediction until Dolphin has played it.\n'
          f'  ./btt show {where}' + ('\n  ./btt view            (it is in the list)' if listed else ''))
    if not best.remaining_targets:
        print(f'  ./btt search {args.start} --strategy tweak --route {where}')
    return int(failed)


def view(args):
    import socket
    import tidy
    simulator()
    with socket.socket() as probe:
        if not probe.connect_ex(('127.0.0.1', args.port)):
            raise Problem(f'something already answers at http://127.0.0.1:{args.port}/, a viewer perhaps: open that, or give another --port')
    tidy.mortal()
    SEARCHES.mkdir(parents=True, exist_ok=True)
    url = f'http://127.0.0.1:{args.port}/'
    server = subprocess.Popen([sys.executable, '-B', HERE / 'run_view.py', 'serve', '--host', '127.0.0.1', '--port', str(args.port),
                               '--build-dir', BUILD, '--scan', f'searches={SEARCHES}'], preexec_fn=tidy.tethered)
    try:
        time.sleep(1.5)
        if server.poll() is None and not args.no_browser:
            import webbrowser
            webbrowser.open(url)
        return server.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        if server.poll() is None:
            server.terminate()
            server.wait()


def export(args):
    import route as R
    from lua_export import FIRST_INPUT, playback_codes
    from lua_inputs import parse_table, render
    from lua_pare import commands_for
    start, route = start_and_route(args.route)
    with R.RouteSession(simulator(), EXTRACTED / 'files', start) as session:
        result = session.run(route, full=False)
    first = FIRST_INPUT - 1
    held = [tick for tick, pad in enumerate(route.pads[:first]) if pad != start.neutral()]
    before = commands_for(start, route.pads[held[0]:first]) if held else []
    fighter, course = (item.name for item in __import__('definitions').resolve_setup(start.setup))
    lines = [
        'Target Test: NOT VERIFIED. Written by the simulator and never played in Dolphin.',
        f'{fighter} on {course}. The simulator says: {said(result)}.',
        f'Route SHA-256: {route.sha256()}',
        'Played by input_runner.lua on a Dolphin with Lua, Melee NTSC 1.02: research/target-test/lua-exports.md',
        'says how. Index 1 of the table is tick 85 of the scene, countdown included; do not trim it.',
        *(['This table has a `pre` field, which only the patched input_runner.lua plays.'] if before else []),
        *(['Sheik: hold A while the stage loads.'] if fighter == 'sheik' else []),
        'Gecko codes to enable, and no others:',
    ]
    for code in playback_codes(start):
        lines += ['$' + code['name'], *code['lines']]
    text = '\n'.join('-- ' + line for line in lines) + '\n\n' + render(commands_for(start, route.pads[first:]), before)
    parse_table(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    print(f'{args.out}: {said(result)}. Not verified: play it in Dolphin to know.')


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ['python']:
        simulator()
        return python(argparse.Namespace(own=argv[1:] or ['-']))
    argv, rest = (argv[:argv.index('--')], argv[argv.index('--') + 1:]) if '--' in argv else (argv, [])
    parser = argparse.ArgumentParser(prog='btt', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(
        dest='command', required=True, metavar='COMMAND',
        # `--out` is a flag of some commands, and must not be taken for the `--output` of another.
        parser_class=functools.partial(argparse.ArgumentParser, allow_abbrev=False))
    commands.add_parser('setup', help='make this computer ready; safe to run again')
    commands.add_parser('doctor', help='say what is in place and what is not')
    commands.add_parser('starts', help='list the fighters and courses')
    one = commands.add_parser('map', help='a course as text and a picture, with the ways routes went')
    one.add_argument('of', nargs='+', metavar='START|ROUTE', help='a start, and any routes of it to draw')
    one.add_argument('--tick', type=int, default=130, help='when, for a course that moves (default 130)')
    one.add_argument('--out', type=Path, help='the picture (default: build/btt/maps/START.png)')
    one.add_argument('--json', action='store_true')
    one = commands.add_parser('legs', help='what each target costs from each other, and the orders that adds up to least for')
    one.add_argument('start')
    one.add_argument('--orders', type=int, default=10, help='how many orders to give')
    one.add_argument('--workers', type=int, help='default: one for each fast processor core')
    one.add_argument('--json', action='store_true')
    one.set_defaults(run=legs)
    one = commands.add_parser('fighter', help='what the plain moves of a start\'s fighter do')
    one.add_argument('start', metavar='START')
    one.add_argument('--json', action='store_true')
    one = commands.add_parser('show', help='what a route does: its breaks, where its time goes, its actions')
    one.add_argument('route', metavar='START|ROUTE')
    one.add_argument('--out', type=Path, help='a picture of the way it went')
    one.add_argument('--ticks', nargs=2, type=int, metavar=('FROM', 'TO'), help='the state after each of these ticks instead')
    one.add_argument('--json', action='store_true')
    commands.add_parser('python', help='run a script (or -c, or - for stdin) on the search API')
    one = commands.add_parser('replay', help='play a route and say what it comes to')
    one.add_argument('route', metavar='START|ROUTE', help='a start with a registered run, a route or run file, or a search\'s folder')
    one.add_argument('--json', action='store_true')
    one = commands.add_parser('slack', help='which stretches of a route a fresh search does sooner, and by how much')
    one.add_argument('route', metavar='START|ROUTE')
    one.add_argument('--most', type=int, default=2, help='targets in a stretch, at most')
    one.add_argument('--seconds', type=float, default=4, help='for each search of a stretch, of which there are two')
    one.add_argument('--out', type=Path, default=ROOT / 'build/btt/slack', help='folder for the ends found, a file to a stretch')
    one.add_argument('--workers', type=int, help='default: one for each fast processor core')
    one = commands.add_parser('splice', help='the soonest route to be had by going from one of some routes on to another')
    one.add_argument('routes', nargs='+', metavar='ROUTE')
    one.add_argument('--out', type=Path, default=Path('spliced.json'))
    one.add_argument('--workers', type=int, help='default: one for each fast processor core')
    one.set_defaults(run=splice)
    one = commands.add_parser('search', help='look for a route', epilog='Flags of the strategy itself may follow: --own-help lists them.')
    one.add_argument('start', metavar='START', help='FIGHTER@COURSE')
    one.add_argument('--strategy', default='beam', help='a name in strategies/, or a Python file (default: beam)')
    one.add_argument('--minutes', type=float, default=5)
    one.add_argument('--route', help='a route to begin from')
    one.add_argument('--output', '--out', help='folder to keep it in (default: a new one under build/btt/searches)')
    one.add_argument('--workers', type=int, help='default: one for each fast processor')
    one.add_argument('--own-help', action='store_true', help='the strategy\'s own flags')
    one = commands.add_parser('view', help='watch runs in the browser')
    one.add_argument('--port', type=int, default=8766)
    one.add_argument('--no-browser', action='store_true')
    one = commands.add_parser('export', help='write a Lua input table, not verified')
    one.add_argument('route', metavar='START|ROUTE')
    one.add_argument('--out', type=Path, default=Path('export.lua'))
    args, args.own = parser.parse_known_args(argv)
    if args.command != 'search' and (args.own or rest):
        parser.error('unrecognized: ' + ' '.join(args.own + rest))
    try:
        if args.command == 'search':
            if args.own_help or {'-h', '--help'} & {*args.own, *rest}:
                args.own = ['--help']
            return search(args, rest) or 0
        return {'map': course_map}.get(args.command, globals().get(args.command))(args) or 0
    except Problem as problem:
        print(f'btt: {problem}', file=sys.stderr)
    except ValueError as error:
        # What the project's own checks raise (a fighter that does not exist, a route of another start).
        if os.environ.get('BTT_DEBUG'):
            raise
        print(f'btt: {error}', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
