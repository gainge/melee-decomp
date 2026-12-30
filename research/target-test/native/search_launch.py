"""Resolve dashboard launches against the native tools' own parsers and qualified origins."""
import argparse
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import sys
import tidy

import rng_steer
import run_view as V
from definitions import FIGHTERS, COURSES

HERE, ROOT = V.HERE, V.ROOT
LOCAL = V.TT / 'local'
DEFAULT_ROOT = LOCAL / 'search-dashboard'


def setting(name, default):
    if name in os.environ:
        return os.environ[name]
    settings = Path.home() / '.config/btt-search.env'
    if settings.is_file():
        for line in settings.read_text().splitlines():
            key, sep, value = line.partition('=')
            if sep and key.strip() == name:
                words = shlex.split(value, comments=True)
                V.require(len(words) == 1, f'invalid value of {name} in {settings}')
                return words[0]
    return default


# The browser and CLI must resolve the same host build even in different login environments.
BUILD = (ROOT / setting('BTT_SEARCH_BUILD', 'build/host-32/native-gate')).resolve()
MEMORY = setting('BTT_SEARCH_MEMORY', '27G')
TOOLS = {
    'frame_course': ('Course loop', 'Find and refine routes over successive rounds. Start from the origin or a completing seed.', ['hours', 'rounds', 'arena', 'workers', 'target']),
    'search': ('Seed search', 'Explore from spawn to find a first route. Inspect the best route and partial frontier afterwards.', ['minutes', 'workers', 'seed', 'target-frames']),
    'frame_orders': ('Order search', 'Try target orders and keep the routes and timings for each.', ['tries', 'arena', 'beam']),
    'frame_beam': ('Frame beam', 'Follow a completing route or supply a target order. A stretch can produce partial arrivals.', ['order', 'beam', 'arena', 'from-tick', 'until']),
    'trim': ('Trim', 'Shorten a route by editing its inputs. With no route, trim the origin’s recorded inputs.', ['workers', 'passes', 'max-drop']),
    'polish': ('Stretch polish', 'Search stretches of a completing route and confirm improvements through to the finish.', ['passes', 'arena', 'jobs', 'beam']),
    'pare': ('Pare', 'Simplify a completing route’s inputs while preserving its states and completion time.', []),
    'shot_survey': ('Projectile shot survey', 'Measure firing positions and update this fighter’s vocabulary for the selected origin.', ['arena', 'tick', 'grain']),
}
VOCAB = {'frame_course', 'frame_orders', 'frame_beam', 'polish', 'shot_survey'}
ROUTE_FLAG = {'search': 'seed-route', 'frame_course': 'seed', 'shot_survey': None}
FILE_OUTPUT = {'frame_beam', 'trim', 'pare'}
ROUTE_ARGS = {'--ways', '--known', '--prefix-route', '--seed-route'}
MANAGED = {'--help', '-h', '--output', '--asset-root', '--build-dir', '--case', '--vocabulary', '--tables',
           '--stop', '--claims', '--virtual-stage'}
require = V.require


def identifier(value):
    require(isinstance(value, str) and re.fullmatch('[a-f0-9]{32}', value), 'expected a 32-character request ID')
    return value


def label(value):
    require(isinstance(value, str) and re.fullmatch('[a-z0-9][a-z0-9-]{0,63}', value), 'use lowercase letters, digits or hyphens for names')
    return value


def comparable_request(request):
    values = dict(request)
    for field, default in (('tool', 'frame_course'), ('vocabulary', 'shared'), ('vocab_name', 'default'),
                           ('ibg', False), ('rng_codes', rng_steer.default(values.get('fighter'))), ('calibrate', False)):
        if values.get(field) in (None, '', default):
            values.pop(field, None)
    for field in ('label', 'route', 'origin', 'vocab_source'):
        if values.get(field) in (None, ''):
            values.pop(field, None)
    args = values.get('args', [])
    values['args'] = shlex.split(args) if isinstance(args, str) else args
    return values


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def snapshot(root, source, origin=None, save=True):
    source = input_path(root, source)
    require(source.stat().st_size <= V.SCAN_LIMIT, 'route exceeds the viewer file size limit')
    value = json.loads(source.read_text())
    require(isinstance(value, dict), 'expected a route or registered run')
    if value.get('schema') == V.RUN_SCHEMA:
        value = V.validate_run(value)['route']
    route = V.R.Route.from_json(value).to_json()
    require(not origin or origin == route['origin'], 'route belongs to another origin')
    sha = V.route_sha256(route)
    path = root / 'snapshots' / (sha + '.json')
    if save and not path.exists():
        tidy.publish(path, json.dumps(route).encode())
    return path, route


def input_path(root, value):
    path = Path(value)
    path = (path if path.is_absolute() or path.is_file() else V.TT / path).resolve()
    roots = [V.RUNS, LOCAL / 'tour', LOCAL / 'search', LOCAL / 'routes', root, *V._extra_roots]
    require(any(path.is_relative_to(Path(r).resolve()) for r in roots) and path.is_file(), 'input must be an existing search artifact, run, or saved route')
    return path


def parser_for(tool):
    parser = importlib.import_module(tool).argument_parser()
    parser.allow_abbrev = False
    def error(message):
        raise ValueError(f'{tool}: {message}')
    parser.error = error
    return parser


def origins():
    rows = []
    for path in V._case_paths():
        case = json.loads(path.read_text())
        if case['origin']['initialization'].get('seed_set'):
            continue        # a chosen seed is one run's, not a start to search from
        if case['origin']['initialization'].get('cstick'):
            continue        # (searched from a terminal: a request names no such start)
        fighter, course = V.pairing_of_setup(case['origin']['setup'])
        rows.append(dict(id=case['id'], fighter=fighter, course=course, **{
            mode: case['origin']['initialization'].get(mode, False) for mode in ('ibg', 'rng_codes')},
            current=not case['origin']['initialization'].get('rng_codes') or V.R.current(path)))
    return rows


def fields(tool):
    parser = parser_for(tool)
    route_flag = ROUTE_FLAG.get(tool, 'route')
    return [{'flags': a.option_strings, 'help': a.help or '', 'default': str(a.default) if isinstance(a.default, Path) else a.default,
             'managed': any(flag in MANAGED or flag == '--' + str(route_flag) for flag in a.option_strings)}
            for a in parser._actions if a.option_strings and a.dest != 'help']


def options(root):
    vocabularies = {fighter: {'shared': [], 'sources': []} for fighter in FIGHTERS}
    for path in sorted((root / 'vocabularies').glob('*/*.pkl')):
        fighter = path.parent.name
        if fighter in vocabularies:
            vocabularies[fighter]['shared'].append(path.stem)
            vocabularies[fighter]['sources'].append(V.display_path(path))
    for path in sorted((LOCAL / 'tour').glob('*.pkl')):
        fighter = next((f for f in FIGHTERS if path.name.startswith(f + '-')), None)
        if fighter:
            vocabularies[fighter]['sources'].append(V.display_path(path))
    return {'tools': {k: dict(title=v[0], help=v[1], common=v[2], flags=fields(k)) for k, v in TOOLS.items()},
            'fighters': sorted(FIGHTERS), 'steered': sorted(rng_steer.FIGHTERS), 'courses': sorted(COURSES), 'origins': origins(),
            'build': str(BUILD), 'vocabularies': vocabularies,
            'memory': MEMORY}


def advanced(tool, words, root, origin, save, nested=False):
    parser = parser_for(tool)
    actions = parser._option_string_actions
    resolved = []
    route_flag = ROUTE_FLAG.get(tool, 'route')
    i = 0
    while i < len(words):
        word = words[i]
        if word == '--' and tool == 'polish':
            tail = advanced('frame_beam', words[i + 1:], root, origin, save, True)
            parser_for('frame_beam').parse_args(['--case', 'case', '--build-dir', 'build', '--output', 'out', *tail])
            return resolved + ['--', *tail]
        flag, eq, attached = word.partition('=')
        require(flag in actions and flag not in MANAGED and (flag != '--' + str(route_flag) or tool == 'search'),
                f'{flag} is unknown or set by the launch form')
        if nested:
            require(flag not in {'--arena', '--from-tick', '--until', '--seed', '--order'},
                    f'polish controls {flag} for each stretch')
        action = actions[flag]
        resolved.append(flag)
        i += 1
        vals = [attached] if eq else []
        if not eq:
            while i < len(words) and not words[i].startswith('--') and words[i] != '-h':
                vals.append(words[i])
                i += 1
        require(all(not v.startswith('--') and v != '-h' for v in vals), 'option supplied as a flag value')
        if action.type is Path:
            for value in vals:
                p = input_path(root, value)
                if flag in ROUTE_ARGS:
                    p, _ = snapshot(root, p, origin, save)
                resolved.append(str(p))
        else:
            resolved.extend(vals)
    return resolved


def launch(root, request, job, *, save=False, output_id=None, build=None):
    require(isinstance(request, dict) and set(request) <= {'tool', 'fighter', 'course', 'ibg', 'rng_codes', 'origin', 'route', 'args',
            'vocabulary', 'vocab_name', 'vocab_source', 'calibrate', 'label'}, 'invalid search request fields')
    tool = request.get('tool', 'frame_course')
    require(tool in TOOLS, 'unknown search tool')
    fighter, course = request.get('fighter'), request.get('course')
    require(fighter in FIGHTERS and course in COURSES, 'choose a registered fighter and course')
    ibg = request.get('ibg', False)
    require(type(ibg) is bool, 'ibg must be boolean')
    # A fighter with a steered RNG code is searched with it, unless the origin named or the request says otherwise.
    rng_codes = request.get('rng_codes')
    if rng_codes is None:
        rng_codes = V.origin_rules(request['origin'])[3] if request.get('origin') else rng_steer.default(fighter)
    require(type(rng_codes) is bool, 'rng_codes must be boolean')
    require(not rng_codes or fighter in rng_steer.FIGHTERS, f'{fighter} has no steered RNG code')
    origin = request.get('origin')
    pending = False
    if origin:
        case_path = V.start_ref(origin)
    else:
        choices = [v for v in origins() if (v['fighter'], v['course'], v['ibg'], v['rng_codes']) == (fighter, course, ibg, rng_codes) and v['current']]
        if choices:
            origin = choices[0]['id']
            case_path = V.origin_case(origin)
        else:
            pending = request.get('calibrate') is True
            if pending:
                case_path = LOCAL / 'phase5' / ('web-cal-' + job + '-case') / 'case.json'
            else:
                start = V.R.origin_for(V.setup_for(fighter, course), ibg=ibg, rng_codes=rng_codes)
                case_path, origin = start.case_path, start.id
    if not pending:
        require(V.origin_rules(origin) == (fighter, course, ibg, rng_codes), 'origin differs from fighter, course or mode')
    build = build or BUILD
    require((build / 'scene-start-probe').is_file(), f'search build is unavailable: {build}')
    base = root / 'jobs' / identifier(output_id or job)
    output = base / 'output'
    argv = ['--case', str(case_path), '--build-dir', str(build)]
    if tool != 'shot_survey':
        argv += ['--output', str(output / 'route.json' if tool in FILE_OUTPUT else output)]
    route_flag = ROUTE_FLAG.get(tool, 'route')
    if request.get('route'):
        require(route_flag and not pending, 'this launch cannot accept a route before its origin exists')
        path, _ = snapshot(root, request['route'], origin, save)
        argv += ['--' + route_flag, str(path)]
    vocab = source = None
    mode = request.get('vocabulary', 'shared')
    require(mode in ('shared', 'copy', 'fresh'), 'unknown vocabulary mode')
    if tool in VOCAB:
        shared = root / 'vocabularies' / fighter / (label(request.get('vocab_name') or 'default') + '.pkl')
        source = shared
        if request.get('vocab_source'):
            source = input_path(root, request['vocab_source'])
            require(source.suffix == '.pkl' and (source.is_relative_to(LOCAL / 'tour') or source.is_relative_to(root / 'vocabularies') or source.is_relative_to(root / 'jobs')), 'choose a trusted fighter vocabulary')
            if source.is_relative_to(root / 'vocabularies'):
                require(source.parent == shared.parent, 'choose a vocabulary for the selected fighter')
            require(mode != 'fresh', 'a fresh vocabulary starts empty')
        elif shared.name == 'default.pkl' and not shared.exists():
            baseline = LOCAL / 'tour' / (fighter + '-vocabulary.pkl')
            if baseline.is_file():
                source = baseline
        vocab = shared if mode == 'shared' else base / 'vocabulary.pkl'
        argv += ['--vocabulary', str(vocab)]
    raw = request.get('args', [])
    words = shlex.split(raw) if isinstance(raw, str) else raw
    require(isinstance(words, list) and all(isinstance(w, str) for w in words), 'args must be flags or a list of words')
    resolved = advanced(tool, words, root, origin, save)
    argv += resolved
    ns = parser_for(tool).parse_args(argv)
    if tool == 'frame_orders':
        require(ns.route or not (ns.swaps or ns.windows), 'swaps and windows require a route')
    if tool == 'frame_beam':
        if ns.order:
            require(len(ns.order) == len(set(ns.order)) and all(0 <= slot < 10 for slot in ns.order),
                    'order needs distinct target slots from 0 through 9')
        require(len(ns.grain) == 2 and all(v > 0 for v in ns.grain), 'grain needs two positive values')
    if tool == 'search' and ns.order:
        order = [int(s) for s in ns.order.split(',')]
        require(len(order) == len(set(order)) and all(0 <= s < 10 for s in order), 'invalid opening order')
    for key in ('hours', 'minutes', 'round_minutes'):
        require(getattr(ns, key, 0) >= 0, f'--{key.replace("_", "-")} must be nonnegative')
    if tool == 'frame_beam' and ns.from_tick:
        require(ns.route, '--from-tick requires a route')
    if tool == 'frame_beam':
        require(ns.order is not None or ns.route, 'frame beam needs a route or --order')
    for key in ('workers', 'jobs', 'beam', 'poll'):
        require(getattr(ns, key, 1) > 0, f'--{key} must be positive')
    require(getattr(ns, 'arena', 0) >= 0, '--arena must be nonnegative')
    require(all(math.isfinite(v) for v in vars(ns).values() if isinstance(v, float)), 'budgets must be finite')
    repeat = dict(request, args=resolved, origin=origin)
    if request.get('route'):
        repeat['route'] = str(path)
    return dict(repeat=repeat, tool=tool, fighter=fighter, course=course, ibg=ibg, rng_codes=rng_codes, origin=origin, case=str(case_path), output=str(output),
                command=[sys.executable, '-B', str(HERE / (tool + '.py')), *argv], build=str(build),
                vocabulary=str(vocab) if vocab else None, vocab_source=str(source) if source else None, mode=mode,
                arena=getattr(ns, 'arena', None), workers=getattr(ns, 'workers', None), calibration=pending)
