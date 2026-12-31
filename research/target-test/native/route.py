"""Routes: per-tick controller input from a qualified start state, run natively and
written back out as a capturable DTM.

A route is one port-1 DTM controller record per scene tick. Search works in that
byte space, so every route a search finds can be written into a movie that the
unmodified game replays; SDK values the controller cannot produce never arise.

The start state comes from a qualified case of the same pairing and boot: its
recording supplies every movie record before gameplay (the boot prefix and the
load period, which fix the seed and the controller history), its capture supplies
the seed, the controller startup state and each port's calibrated origin. Loading
an origin re-derives every consumed sample of its own case from those parts, so a
schedule or conversion error stops here rather than at capture import.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
import hashlib
import json
import os
from pathlib import Path
import selectors
import socket
import struct
import subprocess
import tempfile
import threading
from time import perf_counter

from course_replay import CourseProtocolError, OSREPORT, _parse_output, _summarize_output
from dtm_intake import ROOT, canonical, locate, read_json, require
from dtm_reference import sdk_sample
import fixed_start
import rng_steer
from runtime_backend import package_recipes
import tidy

HEADER = 256
RECORD = struct.Struct('<H6B')
PORTS = 4
GROUP = PORTS                     # records per poll group
TICK_RECORDS = 2 * GROUP          # two poll groups per scene tick
MAX_TICKS = 10000                 # native ceiling (skeleton.c)
ORIGIN_TICKS = 240                # an origin's checked start: a calibration's whole run
CONNECTED = 0x4000
# DTM flag bits a route may press. Start pauses and the d-pad only taunts, both
# outside the runner's input domain.
BUTTONS = {'A': 0x2, 'B': 0x4, 'X': 0x8, 'Y': 0x10, 'Z': 0x20, 'L': 0x400, 'R': 0x800}
ALLOWED = CONNECTED | sum(BUTTONS.values())


def poll_gain(k):
    """The k-th poll-clock gain on the generated boot, measured
    in all 26 fighters' tours: gains 0-13 sit at 7772 + 4000k, plus 12 for odd k
    and 20 for k = 1, about every 500.5 VI frames."""
    return 7772 + 4000 * k + (20 if k == 1 else 12 if k & 1 else 0)


def consumed_offsets(first, ticks):
    """Movie record index of the poll group each scene tick consumes.

    Ticks consume every second poll group, except that the emulated poll clock
    gains a group about every 500 ticks, and that tick consumes the very next
    group. The gains sit at the same absolute records for every course and load
    length (`poll_gain`). Shortly after a gain the consumed group
    can also jitter by one (strides 4 and 12 instead of 8 and 8), depending on
    the frame's work, so a capture's observed consumption, not this schedule,
    is what a case replays.
    """
    require(first % GROUP == 0, 'first gameplay record must start a poll group')
    offsets, current, k = [], first, 0
    while poll_gain(k) <= first:
        k += 1
    for _ in range(ticks):
        offsets.append(current)
        gain = poll_gain(k)
        if current + GROUP == gain:
            current, k = gain, k + 1
        else:
            current += TICK_RECORDS
    return offsets


@dataclass(frozen=True)
class Pad:
    """Port-1 controller input for one scene tick: the packed DTM record."""
    record: bytes

    def __post_init__(self):
        require(type(self.record) is bytes and len(self.record) == RECORD.size, 'pad record is 8 bytes')
        flags = RECORD.unpack(self.record)[0]
        require(flags & CONNECTED and not flags & ~ALLOWED,
                'pad must be connected and press only A/B/X/Y/Z/L/R')

    @classmethod
    def from_hex(cls, text):
        return cls(bytes.fromhex(text))

    def hex(self):
        return self.record.hex()


@dataclass(frozen=True)
class Route:
    origin_id: str
    pads: tuple[Pad, ...]

    def __post_init__(self):
        object.__setattr__(self, 'pads', tuple(self.pads))
        require(1 <= len(self.pads) <= MAX_TICKS, f'route length must be 1..{MAX_TICKS} ticks')

    def to_json(self):
        return {'schema': 'btt.route.v1', 'origin': self.origin_id,
                'pads': [pad.hex() for pad in self.pads]}

    @classmethod
    def from_json(cls, value):
        require(value.get('schema') == 'btt.route.v1', 'unknown route schema')
        return cls(value['origin'], tuple(Pad.from_hex(text) for text in value['pads']))

    def sha256(self):
        return hashlib.sha256(json.dumps(self.to_json(), sort_keys=True).encode()).hexdigest()


def _artifact(case, role):
    return next(entry for entry in case['artifacts'] if entry['role'] == role)


def _verified(entry):
    path = locate(entry['path'])
    require(hashlib.sha256(path.read_bytes()).hexdigest() == entry['sha256'],
            f"origin artifact changed: {entry['role']}")
    return path


class Start:
    """Where routes begin: a pairing, its rules, an RNG seed and the controller's state.

    A captured start (Origin) is read from a qualified case. A fixed one (FixedStart) is
    made from the pairing and a chosen seed, with no Dolphin. Tools take either through
    `open_start` and need not know which they have; only what a capture alone holds, its
    boot movie, is asked of `captured`. `recorded` is a route known to be worth playing from
    here, or None: the capture's own, or the soonest registered run of a fixed start."""
    captured = False
    movie = recorded = None

    def _sample(self, group):
        return b''.join(sdk_sample(group[8 * p:8 * p + 8], self.pad_origin[12 * p:12 * p + 12]) + b'\0'
                        for p in range(PORTS))

    def _group(self, pad):
        return pad.record + b''.join(self.others)

    def pad(self, buttons=(), stick=(0, 0), cstick=(0, 0), triggers=(0, 0)):
        """A port-1 pad from the values the SDK reports: signed sticks, triggers
        above their origin. Raises when no controller byte produces a value."""
        flags = CONNECTED
        for name in buttons:
            require(name in BUTTONS, f'unsupported button {name!r}')
            flags |= BUTTONS[name]
        origin = self.pad_origin[:12]
        axes = []
        for i, value in enumerate((*stick, *cstick)):
            offset = int.from_bytes(origin[2 + i:3 + i], 'big', signed=True)
            byte = max(0, min(255, value + 128 + offset))
            require(max(-128, min(127, byte - 128 - offset)) == value, f'stick value {value} is not producible')
            axes.append(byte)
        levels = []
        for i, value in enumerate(triggers):
            byte = value + origin[6 + i] if value else 0
            require(0 <= value and byte <= 255, f'trigger value {value} is not producible')
            levels.append(byte)
        return Pad(RECORD.pack(flags, *levels, *axes))

    def rows(self, pads):
        """Raw transport rows (the SDK sample of every port) for pads; routes
        repeat pads heavily, so each pad converts once."""
        cache = self._rows
        out = []
        for pad in pads:
            row = cache.get(pad.record)
            if row is None:
                row = cache[pad.record] = self._sample(self._group(pad))
            out.append(row)
        return b''.join(out)

    def neutral(self):
        return self.pad()

    def transport(self, route):
        """BTTRAW1: startup controller state, then the SDK sample of each tick."""
        self._check(route)
        return (b'BTTRAW1\0' + struct.pack('>I', len(route.pads)) + bytes.fromhex(self.startup['pad_lib']) +
                b''.join(bytes.fromhex(self.startup[k]) for k in ('master', 'copy', 'game')) +
                self.rows(route.pads))

    def movie_for(self, route, tail_ticks=300):
        raise ValueError(f'{self.id} was not captured, so it has no boot movie to write a DTM from; '
                         'calibrate the pairing in Dolphin first')

    def _check(self, route):
        require(type(route) is Route and route.origin_id == self.id, 'route belongs to another origin')


class FixedStart(Start):
    """A start made from `FIGHTER@COURSE` and a chosen seed (fixed_start.py)."""

    def __init__(self, spec):
        for name, value in fixed_start.fields(spec).items():
            setattr(self, name, value)
        # Ports 2-4 are connected and untouched, as the capture boot's are.
        self.others = (RECORD.pack(CONNECTED, 0, 0, 128, 128, 128, 128),) * (PORTS - 1)
        self._rows = {}

    @cached_property
    def recorded(self):
        from replay_runs import soonest
        return soonest(self)


class Origin(Start):
    """A qualified case's start state, reusable by any route on its pairing."""
    captured = True

    def __init__(self, case_path):
        case_path = Path(case_path).resolve()
        case = json.loads(case_path.read_text())
        require(case.get('schema') == 'btt.case.v2', 'route origins need a cold-boot v2 case')
        self.case_path = case_path
        self.case_sha256 = hashlib.sha256(case_path.read_bytes()).hexdigest()
        self.id = case['id']
        self.setup = case['origin']['setup']
        self.ibg = case['origin']['initialization'].get('ibg', False)
        require('ibg' not in case['origin']['initialization'] or self.ibg is True, 'invalid origin IBG mode')
        self.cstick = case['origin']['initialization'].get('cstick', False)
        require('cstick' not in case['origin']['initialization'] or self.cstick is True, 'invalid origin C-stick mode')
        self.rng_codes = case['origin']['initialization'].get('rng_codes', False)
        require('rng_codes' not in case['origin']['initialization'] or self.rng_codes is True, 'invalid origin steered-RNG mode')
        self.seed = case['origin']['initialization']['seed']
        # Whether the seed was chosen, and set by code in the capture, or is the boot's own.
        self.seed_set = case['origin']['initialization'].get('seed_set', False)
        require('seed_set' not in case['origin']['initialization'] or self.seed_set is True, 'invalid origin chosen-seed mode')
        self.clock = case['origin']['initialization']['clock']
        self.startup = {k: case['input']['startup'][k] for k in ('pad_lib', 'master', 'copy', 'game')}
        self.movie_path = _verified(_artifact(case, 'movie'))
        self.movie = self.movie_path.read_bytes()
        capture = read_json(_verified(_artifact(case, 'boundary_observations')))
        if self.ibg or 'ibg_instruction' in capture.get('gameplay', {}):
            require(capture['gameplay'].get('ibg_instruction') == (0x38600000 if self.ibg else 0x38600001),
                    'origin mode differs from its captured instruction')
        if self.cstick or 'cstick_instruction' in capture.get('gameplay', {}):
            require(capture['gameplay'].get('cstick_instruction') == (0x60000000 if self.cstick else 0x48000008),
                    'origin C-stick mode differs from its captured instruction')
        # The rules it was captured with (rng_steer.Rule): not always all there are now.
        self.rules = rng_steer.rules_in(capture['gecko']) if self.rng_codes else ()
        self.pad_origin = bytes.fromhex(capture['startup']['origin'])
        require(len(self.pad_origin) == 12 * PORTS, 'capture lacks per-port controller origins')
        consumption = case['input']['consumption']
        sources = [row['sources'] for row in consumption]
        require(all(len(s) == 1 for s in sources), 'origin case merged controller productions')
        indices = [s[0]['movie_indices'] for s in sources]
        self.first = indices[0][0]
        require(case['origin']['kind'] == 'generated_cold_boot', 'origin is not a generated-boot capture')
        require(all(ix == list(range(ix[0], ix[0] + PORTS)) for ix in indices), 'unexpected poll layout')
        observed, scheduled = [ix[0] for ix in indices], consumed_offsets(self.first, len(indices))
        # An origin starts routes, so only its start must follow the schedule;
        # later jitter is the case's own observation.
        require(observed[:ORIGIN_TICKS] == scheduled[:ORIGIN_TICKS], 'origin case does not follow the poll schedule')
        # Ports 2-4 are not players; hold their first gameplay records for the
        # whole route so the generated movie and the transport agree by construction.
        self.others = tuple(self._record(self.first + port) for port in range(1, PORTS))
        self._rows = {}
        for row, ix in zip(case['input']['records'], indices):
            expected = bytes.fromhex(row['raw'])
            actual = self._sample(b''.join(self._record(i) for i in ix))
            require(all(actual[12 * p:12 * p + 11] == expected[12 * p:12 * p + 11] for p in range(PORTS)),
                    f"origin conversion disagrees with its capture at tick {row['index']}")
        self.recorded = Route(self.id, tuple(Pad(self._record(ix[0])) for ix in indices))

    def _record(self, index):
        return self.movie[HEADER + 8 * index:HEADER + 8 * index + 8]

    def movie_for(self, route, tail_ticks=300):
        """A four-port cold-boot DTM: this origin's recording up to the first
        gameplay poll, then the route. Each tick's pad fills its poll groups up
        to the next consumed one, and a neutral tail lets the run reach its
        result after the route's last tick."""
        self._check(route)
        require(type(tail_ticks) is int and 0 <= tail_ticks <= MAX_TICKS, 'invalid tail')
        pads = route.pads + (self.neutral(),) * tail_ticks
        offsets = consumed_offsets(self.first, len(pads))
        body = bytearray(self.movie[HEADER:HEADER + 8 * self.first])
        for index, pad in enumerate(pads):
            end = offsets[index + 1] if index + 1 < len(offsets) else offsets[index] + TICK_RECORDS
            require(len(body) == 8 * offsets[index], 'route schedule out of step')
            body += self._group(pad) * ((end - offsets[index]) // GROUP)
        header = bytearray(self.movie[:HEADER])
        source = struct.unpack_from('<Q', self.movie, 21)[0]
        count = len(body) // 8
        # Frame and tick totals scale with the input count; playback ends at the
        # last input either way.
        struct.pack_into('<Q', header, 21, count)
        for offset in (13, 237):
            struct.pack_into('<Q', header, offset, struct.unpack_from('<Q', self.movie, offset)[0] * count // source)
        return bytes(header) + bytes(body)


def open_start(value):
    """The start a tool's --case names: a case file, or a fixed start such as mario@link."""
    if isinstance(value, Start):
        return value
    return FixedStart(value) if fixed_start.is_spec(value) else Origin(value)


def start_argument(text):
    """--case as argparse takes it: a fixed start's id, or a case file's path. Every tool passes the
    value on to the tools it runs, so a fixed start travels as text."""
    if not fixed_start.is_spec(text):
        return Path(text).resolve()
    try:
        return fixed_start.identity(fixed_start.parse(text))
    except fixed_start.StartError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def start_facts(value):
    """{id, setup, ibg, cstick, rng_codes, seed} of what a --case names, without opening it: a case's movie and
    capture are read only by those who play from it. `seed` is None where it is the boot's own."""
    if fixed_start.is_spec(value):
        start = FixedStart(value)
        return dict(id=start.id, setup=start.setup, ibg=start.ibg, cstick=start.cstick, rng_codes=start.rng_codes, seed=start.seed)
    case = json.loads(Path(value).read_text())
    begun = case['origin']['initialization']
    return dict(id=case['id'], setup=case['origin'].get('setup'), ibg=begun.get('ibg', False),
                cstick=begun.get('cstick', False), rng_codes=begun.get('rng_codes', False), seed=begun['seed'] if begun.get('seed_set') else None)


@dataclass(frozen=True)
class RouteResult:
    ticks: int
    stop_reason: str
    outcome: int
    remaining_targets: int
    match_frames: int
    timer_seconds: int
    timer_subframes: int
    terminal_json: bytes | None = field(repr=False)
    stdout: bytes = field(repr=False)
    seconds: float
    console: tuple[bytes, ...] = field(default=(), repr=False)

    @property
    def centiseconds(self):
        return self.timer_seconds * 100 + 99 * self.timer_subframes // 59


class RouteExecutionError(RuntimeError):
    """A native stop (unsupported path, trap, crash). The route has no score."""
    def __init__(self, returncode, stdout, stderr):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr
        super().__init__(f'native route exited {returncode}: {stderr.decode(errors="replace")[-2000:]}')


class RouteSession:
    """Prepared packages for one origin; each run is a fresh native process."""

    def __init__(self, executable, asset_root, origin: Origin, seed=None, setup=None, virtual_stage=None,
                 integrated=None):
        """`seed` replaces the origin's observed seed and `setup` its pairing (the
        same fighter on another course). No capture starts from either, so their
        runs are native-only what-ifs, never evidence. `virtual_stage` (a
        virtual_stage.Geometry) replaces the course's map with a synthetic one
        on the pairing's course as host: training data for geometry-general
        movement, never evidence either. `integrated` forces the integrated
        stage path (runtime_backend.startup_package)."""
        self.origin = origin
        self.virtual_stage = virtual_stage
        self.seed = origin.seed if seed is None else seed
        self.setup = origin.setup if setup is None else setup
        require(all(self.setup[k] == origin.setup[k] for k in ('selection', 'fighter', 'costume', 'port')),
                'a setup override changes only the course')
        self.executable = Path(executable).resolve()
        self._image = self.executable.read_bytes()
        self.executable_sha256 = hashlib.sha256(self._image).hexdigest()
        # Whether the build steers RNG and reports it (STATE_RECORD), read as supports_fighter is.
        self.steering = b'"steer_draws":' in self._image
        require(not origin.rng_codes or self.steering, 'this build predates steered RNG: rebuild it (gate.py)')
        require(not origin.rules or b'--rng-rules=' in self._image, "this build predates a start's own RNG rules: rebuild it (gate.py)")
        # Whether its binary state is STATE_RECORD: the last field that joined it is in the build.
        self.record = b'"loose":' in self._image
        build = json.loads((self.executable.parent / 'build-report.json').read_text())
        self.environment = os.environ.copy()
        if build['sanitized']:
            previous = self.environment.get('ASAN_OPTIONS', '')
            self.environment['ASAN_OPTIONS'] = (previous + ':' if previous else '') + 'detect_leaks=0'
        self._pool = None
        self._directory = tidy.scratch()
        folder = Path(self._directory.name)
        self.packages = {}
        _, recipes = package_recipes(Path(asset_root).resolve(), self.setup, virtual_stage, integrated)
        for name, convert, _ in recipes:
            path = folder / f'{name}.btt'
            path.write_bytes(convert()[0])
            self.packages[name] = path

    def supports_fighter(self):
        """Whether the build answers 'F': its reply's format string is in the
        executable, so no server has to be risked on the probe."""
        return b'"route_server":"fighter"' in self._image

    def supports_detail(self):
        """Whether the build answers 'D' (RouteServer.detail), read as supports_fighter is."""
        return b'"route_server":"detail"' in self._image

    def snapshot_pool(self):
        """The socket kept snapshots connect to; quiet servers name it."""
        if self._pool is None:
            self._pool = SnapshotPool(Path(self._directory.name) / 'snapshots.sock')
        return self._pool

    def close(self):
        if self._pool is not None:
            self._pool.close()
        self._directory.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def command(self, timeline, ticks):
        return [str(self.executable), str(self.packages['startup']), str(ticks), '--dtm-course-probe',
                f'--controller-timeline={timeline}', f'--status-package={self.packages["status"]}',
                f'--effect-package={self.packages["effect"]}', f'--seed={self.seed}'] + (['--ibg'] if self.origin.ibg else []) + (['--cstick'] if self.origin.cstick else []) + (['--rng-codes'] if self.origin.rng_codes else []) + (
                    ['--rng-rules=' + ','.join(self.origin.rules)] if self.origin.rules else [])

    def run(self, route: Route, full=True) -> RouteResult:
        """Run to the route's last tick or the original outcome. `full` keeps
        and checks every tick's observations; otherwise only the ending is read."""
        started = perf_counter()
        with tempfile.NamedTemporaryFile(dir=self._directory.name, suffix='.raw', delete=False) as handle:
            handle.write(self.origin.transport(route))
        try:
            child = subprocess.run(self.command(handle.name, len(route.pads)), cwd=ROOT,
                                   env=self.environment, capture_output=True, timeout=120)
        finally:
            os.unlink(handle.name)
        console = tuple(line for line in child.stderr.splitlines() if line.startswith(OSREPORT))
        if child.returncode or len(console) != len(child.stderr.splitlines()):
            raise RouteExecutionError(child.returncode, child.stdout, child.stderr)
        horizon = len(route.pads)
        if full:
            parsed = _parse_output(child.stdout, horizon, MAX_TICKS)
            values = (len(parsed.frames), parsed.stop_reason, parsed.outcome, parsed.remaining_targets,
                      parsed.match_frames, parsed.timer_seconds, parsed.timer_subframes, parsed.terminal_json)
        else:
            ticks, terminal, remaining, stop = _summarize_output(child.stdout, horizon, MAX_TICKS)
            if terminal:
                row = json.loads(terminal)
                values = (ticks, stop, row['outcome'], remaining, row['match_frames'],
                          row['timer_seconds'], row['timer_subframes'], terminal)
            else:
                last = json.loads(child.stdout[child.stdout.rindex(b'{"integrated_tick"'):].split(b'\n', 1)[0])
                values = (ticks, stop, last['match_outcome'], remaining, last['scene_frames'],
                          last['timer_seconds'], last['timer_subframes'], None)
        return RouteResult(*values, child.stdout, perf_counter() - started, console)


def score(result):
    """Completion outranks a live horizon, which outranks failure; then fewer
    targets remaining, then fewer original timer frames (course_search's order)."""
    rank = {'completed': 0, 'horizon': 1, 'failed': 2}[result.stop_reason]
    return (rank, result.remaining_targets, result.match_frames)


def search(session, routes):
    """Run named routes and rank them. A native stop is reported, never scored;
    names break ties, so evaluation order cannot change the winner."""
    require(routes and len(routes) == len(set(routes)), 'search needs uniquely named routes')
    rows = {}
    for name, route in routes.items():
        try:
            result = session.run(route, full=False)
            rows[name] = {'score': score(result), **summary(result)}
        except RouteExecutionError as error:
            rows[name] = {'score': None, 'native_error': error.stderr.decode(errors='replace')[-2000:]}
    scored = [name for name, row in rows.items() if row['score'] is not None]
    best = min(scored, key=lambda name: (rows[name]['score'], name)) if scored else None
    return {'schema': 'btt.route-search.v1', 'origin': session.origin.id, 'ibg': session.origin.ibg, 'cstick': session.origin.cstick, 'rng_codes': session.origin.rng_codes, 'seed': session.seed,
            'best': best, 'candidates': rows}


FLOORS = Path(__file__).resolve().parent / 'coverage/ratchet-floors.json'


@lru_cache(maxsize=None)
def rules_of(case_path):
    """The rules a steered case was captured with, and those one of its fighter is captured with now."""
    from definitions import resolve_setup
    case = json.loads(Path(case_path).read_text())
    return (rng_steer.rules_in(read_json(locate(_artifact(case, 'boundary_observations')['path']))['gecko']),
            rng_steer.rules_now(resolve_setup(case['origin']['setup'])[0].name))


def current(case_path):
    """Whether a steered start has every rule there now is: one that lacks some is kept for what was made from it."""
    had, now = rules_of(case_path)
    return had == now


def origin_cases(setup=None, terminal=False, *, ibg=False, rng_codes=False, cstick=False):
    """Floor cases for the selected setup and mode. Use ibg=None to look up an
    explicit origin ID across every mode, steered RNG included. A steered start
    is found by its mode only with every rule there now is (current)."""
    cases = json.loads(FLOORS.read_text())['cases']
    # Floors whose cases this host does not hold (another host's evidence) cannot start a route.
    return [ROOT / row['case_file'] for row in cases
            if (not terminal or row['endpoint']['kind'] == 'terminal') and (setup is None or row['setup'] == setup)
            and (ibg is None or (row.get('ibg', False), row.get('rng_codes', False), row.get('cstick', False)) == (ibg, rng_codes, cstick)) and (ROOT / row['case_file']).is_file()
            and (ibg is None or not rng_codes or current(ROOT / row['case_file']))]


def completing_cases(fighter, course=None, *, ibg=False):
    """The fighter's floor cases that run to a completion (real full clears)."""
    from definitions import setup_for
    return [path for path in origin_cases(setup_for(fighter, course), terminal=True, ibg=ibg)
            if json.loads(path.read_text())['endpoint']['outcome'] == 6]


def completing_origin(fighter, course=None, *, ibg=False):
    """The fighter's first full clear, which the search and refinement tests take
    as their origin; None until one is qualified."""
    found = completing_cases(fighter, course, ibg=ibg)
    return Origin(found[0]) if found else None


def _check_case(check, executable, asset_root, case_path, extra):
    origin = open_start(case_path)
    with RouteSession(executable, asset_root, origin) as session:
        return check(session, origin, *extra)


def map_origins(check, executable, asset_root, case_paths, extra=None, workers=8):
    """check(session, origin, *extra) for each case, each in its own process and
    session; the results in order. A check is the engine's time and Python
    decoding its output, so threads would serialize on the interpreter. `check`
    must be a module-level function."""
    from concurrent.futures import ProcessPoolExecutor
    case_paths = list(case_paths)
    extra = extra or [()] * len(case_paths)
    with ProcessPoolExecutor(min(workers, len(case_paths)) or 1) as pool:
        return list(pool.map(_check_case, [check] * len(case_paths), [executable] * len(case_paths),
                             [asset_root] * len(case_paths), case_paths, extra))


ROUTES = ROOT / 'research/target-test/local/routes'


def calibrated_cases(setup=None, *, ibg=False, rng_codes=False, rng_seed=None, cstick=False):
    """Mismatch pairings' imported calibration cases (route_capture.py
    calibrate). The start state comes from the capture, so it holds whether or
    not the native run matched yet. A case of a chosen seed is for the runs that
    need that seed: it is found by `rng_seed`, or across every mode (ibg=None),
    and never as a pairing's start."""
    found = []
    for record in sorted(ROUTES.glob('*/validation.json')):
        value = json.loads(record.read_text())
        capture = json.loads((record.parent / 'capture.json').read_text())
        if (capture.get('calibration') and value.get('case_file')
                and (ibg is None or (capture.get('ibg', False), capture.get('rng_codes', False), capture.get('cstick', False), capture.get('rng_seed')) == (ibg, rng_codes, cstick, rng_seed))
                and (setup is None or capture['setup'] == setup)
                and (ibg is None or not rng_codes or current(ROOT / value['case_file']))):
            found.append(ROOT / value['case_file'])
    return found


def origin_for(setup, *, ibg=False, rng_codes=False, cstick=False):
    """A pairing's start: its first qualified full-run case, else its calibration case, else the fixed
    start, which every pairing has."""
    found = origin_cases(setup, ibg=ibg, rng_codes=rng_codes, cstick=cstick) or calibrated_cases(setup, ibg=ibg, rng_codes=rng_codes, cstick=cstick)
    if found:
        return Origin(found[0])
    from definitions import resolve_setup
    fighter, course = resolve_setup(setup)
    return FixedStart(f'{fighter.name}@{course.name}' + (':ibg' if ibg else '') + (':cstick' if cstick else '') + ('' if rng_codes else ':plain'))


# SDK button bits of the course controller records (course_replay.ControllerRecord).
SDK_BUTTONS = {0x100: 'A', 0x200: 'B', 0x400: 'X', 0x800: 'Y', 0x10: 'Z', 0x40: 'L', 0x20: 'R'}


def route_from_records(origin, records, horizon):
    """A route from sparse course records: each record's state holds from its
    tick until the next one. Normalized axes scale by the SDK's stick (80) and
    trigger (140) ranges."""
    records = sorted(records, key=lambda r: r.tick)
    require(len({r.tick for r in records}) == len(records), 'duplicate record ticks')
    pads, current, index = [], origin.neutral(), 0
    for tick in range(1, horizon + 1):
        while index < len(records) and records[index].tick == tick:
            r = records[index]
            require(not r.buttons & ~sum(SDK_BUTTONS), f'unsupported SDK buttons {r.buttons:#x}')
            scaled = [round(x * 80) for x in r.axes[:4]] + [round(x * 140) for x in r.axes[4:6]]
            current = origin.pad(tuple(name for bit, name in SDK_BUTTONS.items() if r.buttons & bit),
                                 tuple(scaled[:2]), tuple(scaled[2:4]), tuple(scaled[4:6]))
            index += 1
        pads.append(current)
    require(index == len(records), 'records past the horizon')
    return Route(origin.id, tuple(pads))


class RouteServer:
    """A native run held at a tick boundary, with fork snapshots (route_server.c).

    step() advances it; push() saves the current state and pop() returns to the
    last saved one. branch() runs pads from the current state and comes back.
    A native stop inside a pushed branch ends only that branch: step() raises
    RouteExecutionError and the server is back at the snapshot."""

    def __init__(self, session: RouteSession, observe=False):
        self.session, self.depth, self.tick = session, 0, 0
        folder = Path(session._directory.name)
        self._startup = folder / f'server-{id(self)}.raw'
        origin = session.origin
        self._startup.write_bytes(b'BTTRAW1\0' + struct.pack('>I', 0) + bytes.fromhex(origin.startup['pad_lib']) +
                                  b''.join(bytes.fromhex(origin.startup[k]) for k in ('master', 'copy', 'game')))
        command = session.command(self._startup, MAX_TICKS)
        command[3] = '--route-server-observe' if observe else '--route-server'
        environment = session.environment
        if not observe:
            environment = dict(environment, BTT_ROUTE_SOCKET=str(session.snapshot_pool().path))
        self._stderr, self._stderr_read = tempfile.TemporaryFile(), 0
        self._child = subprocess.Popen(command, cwd=ROOT, env=environment, stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=self._stderr)
        self.observed = []
        self.state = self._reply('state')

    def _reply(self, expected):
        while True:
            line = self._child.stdout.readline()
            if not line:
                raise RouteExecutionError(self._child.wait(), b'', self._new_stderr())
            if not line.startswith(b'{"route_server"'):
                self.observed.append(line.rstrip(b"\n"))
                continue
            value = json.loads(line)
            kind = value['route_server']
            if kind == 'error':
                raise ValueError(value['message'])
            if kind == 'popped' and expected != 'popped':
                # The branch's process stopped mid-command; its parent reports it.
                self.depth, self.tick = value['depth'], value['tick']
                raise RouteExecutionError(value['child_status'], b'', self._new_stderr())
            require(kind == expected, f'route server replied {kind}, expected {expected}')
            return value

    def _new_stderr(self):
        """What the server wrote to stderr since the last read: one stop's report."""
        self._stderr.seek(self._stderr_read)
        data = self._stderr.read()
        self._stderr_read = self._stderr.tell()
        return data

    def _send(self, data):
        self._child.stdin.write(data)
        self._child.stdin.flush()

    def step(self, pads):
        pads = tuple(pads)
        require(pads and self.tick + len(pads) <= MAX_TICKS, 'step must stay within the native ceiling')
        origin = self.session.origin
        rows = origin.rows(pads)
        self._send(b'S' + struct.pack('<I', len(pads)) + rows)
        self.state = self._reply('state')
        self.tick = self.state['tick']
        return self.state

    def branches(self, branches):
        """Run each pad sequence from the current state and come back: one fork
        per branch, one request for the batch. Returns, in order, each branch's
        final state, or the RouteExecutionError of a native stop."""
        return _branches(self.session.origin, self.tick, branches, self._send,
                         self._child.stdout.readline, self.observed)

    def geometry(self):
        """Every collision line as it is now: (x0, y0, x1, y1, kind, platform, enabled)."""
        self._send(b'G')
        return [tuple(line) for line in self._reply('geometry')['lines']]

    def items(self):
        """Every live item as it is now: (kind, serial, x, y, vx, vy, facing, own, airborne, state, hits)."""
        self._send(b'I')
        return [tuple(item) for item in self._reply('items')['items']]

    def fighter(self):
        """The fighter's silhouette as it is now (route_server.c 'F'): position,
        facing, animation id, the ECB relative to the position, every hurt
        capsule's world segment and radius and every hit capsule's state and
        segment. For drawing a run; a server built before the command stops
        on it (RouteSession.supports_fighter)."""
        self._send(b'F')
        return self._reply('fighter')

    def detail(self):
        """The fighter and scene fields a capture row records that the state
        leaves out (route_server.c 'D'): what paring compares beside the state.
        A server built before the command stops on it (RouteSession.supports_detail)."""
        self._send(b'D')
        return self._reply('detail')

    def programs(self, programs):
        """Run step sequences or bounded Programs from here and come back.

        Results unpack as (state, pads); durations and stop describe execution.
        """
        return _programs(self.session.origin, self.tick, programs, self._send,
                         self._child.stdout.readline, self.observed)

    def keep(self, pads=()):
        """A snapshot `pads` ticks on from here; the server stays where it was."""
        return _keep(self.session, self.tick, pads, self._send, self._child.stdout.readline, self.observed)

    def push(self):
        self._send(b'P')
        value = self._reply('pushed')
        self.depth = value['depth']

    def pop(self):
        require(self.depth, 'no snapshot to pop')
        self._send(b'Q')
        value = self._reply('popped')
        require(value['child_status'] == 0, f"branch exited {value['child_status']}")
        self.depth, self.tick = value['depth'], value['tick']

    def branch(self, pads):
        """The state after pads from here; the server stays where it was."""
        self.push()
        state = self.step(pads)
        self.pop()
        return state

    def close(self):
        if self._child.poll() is None:
            self._child.stdin.close()
            self._child.wait(timeout=30)
        self._stderr.close()
        self._startup.unlink(missing_ok=True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def branch_request(origin, branches):
    """The request that runs each pad sequence from a server's state and comes back (route_server.c 'B')."""
    payload = bytearray(b'B' + struct.pack('<I', len(branches)))
    for pads in branches:
        payload += struct.pack('<I', len(pads))
        payload += origin.rows(pads)
    return bytes(payload)


def keep_request(origin, pads):
    """The request for a snapshot `pads` ticks on from a server's state (route_server.c 'K')."""
    return b'K' + struct.pack('<I', len(pads)) + origin.rows(pads)


# json.loads on a line of bytes spends as long finding its encoding, decoding it and matching whitespace
# as scanning it, and a search reads tens of thousands of state lines a tick.
_scan = json.JSONDecoder().scan_once


def exchange(requests, final):
    """Send each (snapshot, request bytes, replies expected) and read every
    reply as it comes. Snapshots are processes of their own and answer at
    once, but a socket holds only some tens of reply lines: read one snapshot
    at a time and every other waits on its full buffer, which is the whole
    batch run in turn. A snapshot answers as it reads, too: a request longer
    than its socket holds is written as the socket takes it, between reads,
    or the two ends wait on each other for good. Returns, per request, its
    `final` replies in order, each as (reply, the replies before it by kind):
    a branch's 'state' precedes its 'branch' line, a program's 'state' and
    'durations' its 'program' line (with every state it reported, its
    checkpoints included, under 'states'), and a keep answers 'kept' alone."""
    selector = selectors.DefaultSelector()
    out, partial, before, left = [[] for _ in requests], [b''] * len(requests), [{} for _ in requests], 0
    unsent = [memoryview(payload) for _, payload, _ in requests]
    try:
        for index, (snapshot, payload, count) in enumerate(requests):
            if count:
                snapshot.connection.setblocking(False)
                selector.register(snapshot.connection, selectors.EVENT_READ | selectors.EVENT_WRITE, index)
                left += 1
        while left:
            for key, events in selector.select():
                index = key.data
                if events & selectors.EVENT_WRITE:
                    try:
                        unsent[index] = unsent[index][key.fileobj.send(unsent[index]):]
                    except BlockingIOError:
                        pass
                    if not unsent[index]:
                        selector.modify(key.fileobj, selectors.EVENT_READ, index)
                if not events & selectors.EVENT_READ:
                    continue
                try:
                    data = key.fileobj.recv(1 << 17)
                except BlockingIOError:
                    continue
                if not data:
                    raise RouteExecutionError(-1, b'', b'snapshot stopped mid-request')
                lines = (partial[index] + data).split(b'\n')
                partial[index] = lines.pop()
                for line in lines:
                    if not line.startswith(b'{"route_server"'):
                        continue
                    value = _scan(line.decode(), 0)[0]
                    kind = value['route_server']
                    require(kind != 'error', f"route server error: {value.get('message')}")
                    if kind == final:
                        out[index].append((value, before[index]))
                        before[index] = {}
                    else:
                        before[index][kind] = value
                        if kind == 'state':
                            # Every state before the final line, in order: a program's checkpoints, then its last.
                            before[index].setdefault('states', []).append(value)
                if len(out[index]) == requests[index][2]:
                    selector.unregister(key.fileobj)
                    left -= 1
    finally:
        selector.close()
        for snapshot, _, count in requests:
            if count:
                snapshot.connection.setblocking(True)
    return out


def program_request(origin, tick, programs):
    """The request that runs each Program from a server's state at `tick` and comes back (route_server.c 'N')."""
    payload = bytearray(b'N' + struct.pack('<I', len(programs)))
    for program in programs:
        payload += struct.pack('<III', len(program.steps), min(program.limit, MAX_TICKS - tick),
                               int(program.abort_on_timeout) | (int(program.checkpoints) << 1))
        for step in program:
            payload += origin.rows((step.pad,)) + struct.pack('<HHBxf', step.min, step.max,
                                                            CONDITIONS[step.until], step.param)
    return bytes(payload)


def _branches(origin, tick, branches, send, readline, observed):
    branches = [tuple(pads) for pads in branches]
    require(branches and all(pads and tick + len(pads) <= MAX_TICKS for pads in branches),
            'branches must be nonempty and stay within the native ceiling')
    # Replies can fill the pipe before a large batch is written, so write
    # from another thread while this one reads.
    writer = threading.Thread(target=send, args=(branch_request(origin, branches),))
    writer.start()
    results, state = [], None
    try:
        while len(results) < len(branches):
            line = readline()
            if not line:
                raise RouteExecutionError(-1, b'', b'route server exited')
            if not line.startswith(b'{"route_server"'):
                observed.append(line.rstrip(b'\n'))
                continue
            value = json.loads(line)
            if value['route_server'] == 'state':
                state = value
            elif value['route_server'] == 'branch':
                if value['child_status']:
                    results.append(RouteExecutionError(value['child_status'], b'', value['stderr'].encode()))
                else:
                    require(state is not None, 'branch reply without its state')
                    results.append(state)
                state = None
            else:
                raise ValueError(f"unexpected route server reply {value['route_server']}")
    finally:
        writer.join()
    return results


# Conditions a program step waits for (build_outcome.py ROUTE_*); each reads
# state the game keeps and writes nothing.
CONDITIONS = {'none': 0, 'grounded': 1, 'airborne': 2, 'wall': 3, 'falling': 4, 'actionable': 5,
              'motion-changed': 6, 'target-broke': 7, 'near-floor': 8, 'free': 9}
PROGRAM_STEPS = 256


@dataclass(frozen=True)
class Step:
    """Hold `pad` at least `min` ticks, then until `until` holds (checked before
    each tick, with `param` for near-floor's height) or `max` ticks."""
    pad: Pad
    min: int = 0
    max: int = 1
    until: str = 'none'
    param: float = 0.0

    def __post_init__(self):
        require(self.until in CONDITIONS and 0 <= self.min <= self.max <= 0xFFFF, f'invalid program step {self}')


class Place:
    """Guidance and never evidence (controller_raw.c's placing row): nothing in the original does this.
    A pad whose row puts the fighter in the air at (x, y) facing `facing` before its tick, and then is
    `pad`: at rest, or moving across at `drift` of its fastest drift in the air and up at `rising` of the
    speed its jump leaves the ground with. The targets of the mask `hide` are struck by nothing from then on."""

    def __init__(self, origin, x, y, facing, pad, drift=0.0, rising=0.0, hide=0):
        placing = b'PLCE' + struct.pack('<ffbffI', x, y, facing, drift, rising, hide)
        self.record = placing + pad.record
        origin._rows[self.record] = origin._sample(origin._group(pad))[:12] + placing + bytes(36 - len(placing))


@dataclass(frozen=True)
class Program:
    """Steps sharing an actual elapsed-tick budget. A timed-out prerequisite
    stops the program by default; plain step sequences retain legacy behavior.
    Optional checkpoints observe intermediate arrivals without changing inputs."""
    steps: tuple
    limit: int
    abort_on_timeout: bool = True
    checkpoints: bool = False

    def __post_init__(self):
        object.__setattr__(self, 'steps', tuple(self.steps))
        require(0 < len(self.steps) <= PROGRAM_STEPS, 'programs need 1..256 steps')
        require(type(self.limit) is int and 0 < self.limit <= MAX_TICKS, 'invalid program budget')

    def __iter__(self):
        return iter(self.steps)


@dataclass
class ProgramResult:
    state: dict
    pads: tuple
    durations: tuple
    stop: str
    motions: dict
    checkpoints: tuple = ()

    def arrivals(self):
        """Observed intermediate arrivals followed by the final state, once each."""
        return (*self.checkpoints, self.state)

    def __iter__(self):
        # Preserve the original two-value unpacking API.
        return iter((self.state, self.pads))


def _programs(origin, tick, programs, send, readline, observed):
    """Run each program from here and come back. Returns, in order, (state, pads)
    with the pads the program actually held tick by tick, or the
    RouteExecutionError of a native stop."""
    programs = [p if isinstance(p, Program) else Program(tuple(p), MAX_TICKS - tick, False)
                for p in programs]
    require(programs, 'empty program batch')
    require(0 <= tick < MAX_TICKS, 'program must start before the native ceiling')
    writer = threading.Thread(target=send, args=(program_request(origin, tick, programs),))
    writer.start()
    results, state, durations, stop, motions = [], None, None, None, {}
    checkpoints = []
    try:
        while len(results) < len(programs):
            line = readline()
            if not line:
                raise RouteExecutionError(-1, b'', b'route server exited')
            if not line.startswith(b'{"route_server"'):
                observed.append(line.rstrip(b'\n'))
                continue
            value = json.loads(line)
            kind = value['route_server']
            if kind == 'state':
                if state is not None and state['tick'] < value['tick']:
                    checkpoints.append(state)
                state = value
            elif kind == 'durations':
                durations = value['ticks']
                stop = value['stop']
                motions = {int(k): v for k, v in value.get('motions', {}).items()}
            elif kind == 'program':
                if value['child_status']:
                    results.append(RouteExecutionError(value['child_status'], b'', value['stderr'].encode()))
                else:
                    require(state is not None and durations is not None, 'program reply without its state')
                    program = programs[len(results)]
                    require(len(durations) == len(program.steps) and
                            all(type(t) is int and 0 <= t <= s.max for s, t in zip(program, durations)) and
                            sum(durations) == state['tick'] - tick and sum(durations) <= program.limit,
                            'invalid program durations')
                    pads = tuple(step.pad for step, ticks in zip(program, durations) for _ in range(ticks))
                    require(all(tick < s['tick'] < state['tick'] for s in checkpoints),
                            'checkpoint outside the executed program')
                    results.append(ProgramResult(state, pads, tuple(durations), stop, motions,
                                                 tuple(checkpoints)))
                state = durations = stop = None
                checkpoints = []
            else:
                raise ValueError(f'unexpected route server reply {kind}')
    finally:
        writer.join()
    return results


def _keep(session, tick, pads, send, readline, observed):
    pads = tuple(pads)
    require(tick + len(pads) <= MAX_TICKS, 'keep must stay within the native ceiling')
    send(keep_request(session.origin, pads))
    while True:
        line = readline()
        if not line:
            raise RouteExecutionError(-1, b'', b'route server exited')
        if line.startswith(b'{"route_server"'):
            break
        observed.append(line.rstrip(b'\n'))
    value = json.loads(line)
    if value['route_server'] == 'error':
        raise ValueError(value['message'])
    require(value['route_server'] == 'kept', f"route server replied {value['route_server']}, expected kept")
    if not value['pid']:
        raise RouteExecutionError(1, b'', value['stderr'].encode())
    return session.snapshot_pool().accept(value['pid'], session)


class SnapshotPool:
    """Where kept snapshots connect (route_server.c 'K'): each says hello with
    its pid, and the keeper's reply names the pid, so concurrent keeps pair up."""

    def __init__(self, path):
        self.path = path
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._listener.bind(str(path))
        self._listener.listen(1024)
        self._pending, self._lock = {}, threading.Lock()

    def accept(self, pid, session):
        with self._lock:
            while pid not in self._pending:
                connection, _ = self._listener.accept()
                stream = connection.makefile('rb')
                hello = json.loads(stream.readline())
                require(hello['route_server'] == 'snapshot', 'snapshot hello expected')
                self._pending[hello['pid']] = connection, stream
            connection, stream = self._pending.pop(pid)
        return Snapshot(session, connection, stream, pid)

    def close(self):
        with self._lock:
            for connection, stream in self._pending.values():
                stream.close()
                connection.close()
            self._pending.clear()
        self._listener.close()


# The binary state reply (route_server.c 'T'): a status byte, then the fields of
# the JSON state in its order, little-endian. Floats are the JSON values (the
# server prints each with %.9g and reads it back), so a decoded record equals
# the JSON state dict field for field.
STATE_RECORD = struct.Struct('<BIBIiIQIIIiIidiidIddiiiIiIIIIIIIII2I12dddddQ')
# Steered RNG (rng_steer.py): how many steerable draws the run has made, and of the last its site, how many outcomes
# it has and the one the game rolled (from 0; `steer_options` or past it where none is what the game rolled).
STEER_KEYS = ('steer_draws', 'steer_site', 'steer_options', 'steer_drawn')
# The item in the fighter's hand (its kind from 1, or 0), and with one whether a throw would be strong for how lately
# the stick came to its direction (bit 0 across, bit 1 up or down). With none, whether the tether of this air is spent (bit 2).
HAND_KEYS = ('hand', 'taps')
# The record's items for `loose_of`: the kinds of two, then what there is of each.
LOOSE_KEYS = ('loose_0', 'loose_1', *(f'loose_{index}_{name}' for index in range(2) for name in ('x', 'y', 'vx', 'vy', 'gravity', 'fall')))


def loose_of(fields):
    """The fighter's own items it could take up and throw, the nearest first: [kind from 1, x, y, vx, vy, gravity, fastest fall]."""
    return [[kind, *fields[2 + 6 * index:8 + 6 * index]] for index, kind in enumerate(fields[:2]) if kind]


def decode_state(data):
    """(status, state dict) of one binary state reply."""
    (status, tick, terminal, outcome, remaining, broken, order, frames, seconds, subframes, stock, seed, motion,
     anim, allow, air, facing, jumps, percent, squat, platform, disabled, wall, wall_jumps, can_wall, items, own, flying,
     *rest, x, y, vx, vy, h) = STATE_RECORD.unpack(data)
    return status, {'route_server': 'state', 'tick': tick, 'terminal': bool(terminal), 'outcome': outcome,
                    'remaining_targets': remaining, 'broken_targets': broken, 'break_order': format(order, 'x'),
                    'match_frames': frames, 'timer_seconds': seconds, 'timer_subframes': subframes, 'stock': stock,
                    'rng_seed': seed, 'motion_id': motion, 'anim_frame': anim, 'allow_interrupt': allow,
                    'ground_or_air': air, 'facing': facing, 'jumps_used': jumps, 'percent': percent,
                    'jumpsquat': squat, 'on_platform': platform, 'input_disabled': disabled, 'wall': wall,
                    'wall_jumps_used': wall_jumps, 'can_wall_jump': can_wall, 'items': items, 'own_items': own, 'flying': flying,
                    **dict(zip((*STEER_KEYS, *HAND_KEYS), rest)),
                    'loose': loose_of(rest[-len(LOOSE_KEYS):]),
                    'position': [x, y], 'velocity': [vx, vy], 'hash': format(h, '016x')}


class Snapshot:
    """A kept state, held by a parked server process of its own. It can branch
    and keep further snapshots any number of times, from any thread (one request
    at a time per snapshot), until closed.

    A step is split into `send_step` and `receive_step` so a client stepping
    many snapshots can send every request before reading any reply: each
    snapshot is its own process, so they run at once without client threads."""

    def __init__(self, session, connection, stream, pid=None):
        self.session, self._connection, self._stream, self.pid = session, connection, stream, pid
        self._lock = threading.Lock()
        self._binary = False
        self.state = json.loads(stream.readline())
        require(self.state['route_server'] == 'state', 'snapshot state expected')
        self.tick = self.state['tick']

    def _send(self, data):
        self._connection.sendall(data)

    @property
    def connection(self):
        """The socket, for exchange(): requests to many snapshots, replies read as they come."""
        return self._connection

    def step(self, pads, binary=False):
        """Advance this snapshot itself; what it held is gone. `binary` asks for
        the server's binary state reply (STATE_RECORD), which older servers lack."""
        self.send_step(pads, binary)
        return self.receive_step()

    def send_step(self, pads, binary=False):
        """Send a step; the snapshot is locked until receive_step reads its reply."""
        pads = tuple(pads)
        require(pads and self.tick + len(pads) <= MAX_TICKS, 'step must stay within the native ceiling')
        self._lock.acquire()
        try:
            # An older build's binary record is another length; its JSON reads as ever.
            self._binary = binary = binary and self.session.record
            self._send((b'T' if binary else b'S') + struct.pack('<I', len(pads)) + self.session.origin.rows(pads))
        except BaseException:
            self._lock.release()
            raise

    def receive_step(self):
        try:
            if self._binary:
                try:
                    data = self._stream.read(STATE_RECORD.size)
                except ConnectionResetError:   # the process stopped with the request unread
                    data = b''
                if len(data) != STATE_RECORD.size:
                    raise RouteExecutionError(-1, b'', b'snapshot stopped while stepping')
                status, value = decode_state(data)
                if status:
                    raise ValueError('run already ended')
            else:
                value = json.loads(self._stream.readline() or b'{"route_server":"exited"}')
                if value['route_server'] == 'exited':
                    raise RouteExecutionError(-1, b'', b'snapshot stopped while stepping')
                if value['route_server'] == 'error':
                    raise ValueError(value['message'])
        finally:
            self._lock.release()
        self.state, self.tick = value, value['tick']
        return value

    def supports_binary_step(self):
        """Whether the server answers 'T'. An older server stops on an unknown
        command, so the probe steps a throwaway keep of this snapshot."""
        with self.keep() as probe:
            try:
                probe.step((self.session.origin.neutral(),), binary=True)
            except RouteExecutionError:
                return False
        return True

    def branches(self, branches):
        """As RouteServer.branches, from this snapshot."""
        with self._lock:
            return _branches(self.session.origin, self.tick, branches, self._send, self._stream.readline, [])

    def send_geometry(self):
        """Ask for the geometry; receive_geometry reads it. Split as a step is, so many snapshots answer at once."""
        self._lock.acquire()
        try:
            self._send(b'G')
        except BaseException:
            self._lock.release()
            raise

    def receive_geometry(self):
        try:
            value = json.loads(self._stream.readline())
        finally:
            self._lock.release()
        require(value['route_server'] == 'geometry', 'geometry reply expected')
        return value['lines']

    def geometry(self):
        """As RouteServer.geometry, at this snapshot's tick."""
        with self._lock:
            self._send(b'G')
            value = json.loads(self._stream.readline())
        require(value['route_server'] == 'geometry', 'geometry reply expected')
        return [tuple(line) for line in value['lines']]

    def items(self):
        """As RouteServer.items, at this snapshot's tick."""
        with self._lock:
            self._send(b'I')
            value = json.loads(self._stream.readline())
        require(value['route_server'] == 'items', 'items reply expected')
        return [tuple(item) for item in value['items']]

    def detail(self):
        """As RouteServer.detail, at this snapshot's tick."""
        with self._lock:
            self._send(b'D')
            value = json.loads(self._stream.readline())
        require(value['route_server'] == 'detail', 'detail reply expected')
        return value

    def programs(self, programs):
        """As RouteServer.programs, from this snapshot."""
        with self._lock:
            return _programs(self.session.origin, self.tick, programs, self._send, self._stream.readline, [])

    def keep(self, pads=()):
        with self._lock:
            return _keep(self.session, self.tick, pads, self._send, self._stream.readline, [])

    def close(self):
        if self._connection.fileno() >= 0:
            self._stream.close()
            self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def load_route(path, origin):
    """The route of a file, bare or in a registered run. A run's is of a captured origin: from a fixed start of the
    same setup it is that start's own route."""
    value = json.loads(Path(path).read_text())
    route = Route.from_json(value.get('route', value))
    if 'route' in value and route.origin_id != origin.id and not origin.captured:
        from replay_runs import stand_in
        stand = stand_in(route)
        if stand is not None and stand.id == origin.id:
            return Route(origin.id, route.pads)
    require(route.origin_id == origin.id, f'route origin {route.origin_id} is not {origin.id}')
    return route


def summary(result):
    return {'ticks': result.ticks, 'stop_reason': result.stop_reason, 'outcome': result.outcome,
            'remaining_targets': result.remaining_targets, 'match_frames': result.match_frames,
            'timer': [result.timer_seconds, result.timer_subframes],
            'centiseconds': result.centiseconds if result.stop_reason == 'completed' else None,
            'seconds': round(result.seconds, 4)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    extract = commands.add_parser('extract', help="Write a case's own recorded route")
    extract.add_argument('--case', type=start_argument, required=True)
    extract.add_argument('--output', type=Path, required=True)
    run = commands.add_parser('run', help='Run a route natively and report how it ends')
    run.add_argument('--case', type=start_argument, required=True)
    run.add_argument('--route', type=Path, required=True)
    run.add_argument('--build-dir', type=Path, required=True)
    run.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    movie = commands.add_parser('dtm', help='Write a route as a capturable cold-boot DTM')
    movie.add_argument('--case', type=start_argument, required=True)
    movie.add_argument('--route', type=Path, required=True)
    movie.add_argument('--output', type=Path, required=True)
    movie.add_argument('--tail-ticks', type=int, default=300)
    args = parser.parse_args()
    origin = open_start(args.case)
    if args.command == 'extract':
        require(origin.recorded, 'no route is registered for this start')
        require(not args.output.exists(), 'preserve existing route')
        args.output.write_text(json.dumps(origin.recorded.to_json()) + '\n')
        print(json.dumps({'origin': origin.id, 'ticks': len(origin.recorded.pads), 'route': str(args.output)}))
    elif args.command == 'run':
        with RouteSession(args.build_dir / 'scene-start-probe', args.asset_root, origin) as session:
            try:
                print(json.dumps(summary(session.run(load_route(args.route, origin)))))
            except RouteExecutionError as error:
                parser.exit(1, str(error) + '\n')
    else:
        require(not args.output.exists(), 'preserve existing movie')
        data = origin.movie_for(load_route(args.route, origin), args.tail_ticks)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(data)
        print(json.dumps({'origin': origin.id, 'movie': str(args.output),
                          'sha256': hashlib.sha256(data).hexdigest(), 'records': (len(data) - HEADER) // 8,
                          'source': canonical(origin.movie_path)}))


if __name__ == '__main__':
    main()
