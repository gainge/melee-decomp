"""Bounded course replay in fresh native processes, with actual terminal ticks.

This separate API leaves the input140 and target150 wrappers unchanged. Accepted
controller transport does not imply supported gameplay or oracle qualification.
Tokens retain applied inputs and byte-exact observations, never engine memory.
They are authenticated and scoped to the issuing session. Restoring always
starts a new child; a terminal token cannot continue beyond its original end.

Worktree edits never block a session; each request fully hashes the pinned
executable, report, packages and course code. An old build report whose recorded
source hashes differ from the tree only produces a rebuild advisory. Cost fields include validation, startup, replay, output and parsing.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import secrets
import struct
import subprocess
import tempfile
import warnings
from time import perf_counter
from typing import Iterable

from runtime_backend import package_recipes

ROOT = Path(__file__).resolve().parents[3]
# host.c tags each original OSReport line with this prefix.
OSREPORT = b'osreport: '
MAX_TICKS = 447
NATIVE_MODE = '--integrated-course-probe'
GROUP_KEYS = ('integrated_tick', 'intro_control', 'scene_counters',
              'startup_status', 'course_tick', 'proc_order', 'motion_state',
              'landing_effect')
TERMINAL_KEYS = frozenset(('course_terminal', 'completed_ticks', 'outcome',
                          'remaining_targets', 'match_frames', 'timer_seconds',
                          'timer_subframes', 'stop_reason', 'stock', 'rng_seed'))
DIAGNOSTIC_KEYS = frozenset(('course_init_boundary', 'course_init_complete',
                           'integrated_course_ready', 'integrated_rng_trace',
                           'integrated_stage_onload_complete', 'checkpoint',
                           'motion_transition', 'first_platform_carry',
                           'first_platform_matrices'))


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_hash(path: Path) -> str:
    return _hash(path.read_bytes())


def _warn_if_build_predates_sources(ledger, source_root: Path) -> None:
    """Advise a rebuild when an old build report's source ledger differs from the tree.

    Behavior is validated by running the retained comparisons, not by source
    hashes, so this is advisory only and never raises. New build reports carry
    no ledger and skip the check.
    """
    if not isinstance(ledger, dict) or not ledger:
        return
    try:
        changed = sorted(name for name, expected in ledger.items()
                         if not (source_root / name).is_file()
                         or _file_hash(source_root / name) != expected)
    except Exception:
        return
    if changed:
        warnings.warn(
            f'native executable may predate the source tree ({len(changed)} recorded '
            f'source file(s) differ, first: {changed[0]}); rebuild is advisable',
            RuntimeWarning, stacklevel=3)


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _json(data):
    def invalid(value):
        raise ValueError(f'nonfinite native JSON value: {value}')
    def finite_float(value):
        result = float(value)
        if not math.isfinite(result):
            return invalid(value)
        return result
    return json.loads(data, parse_int=lambda s: -0.0 if s == '-0' else int(s),
                      parse_float=finite_float, parse_constant=invalid)


def _horizon(tick, maximum=MAX_TICKS):
    if type(tick) is not int or not 1 <= tick <= maximum:
        raise ValueError(f'course horizon must be an integer in 1..{maximum}')


@dataclass(frozen=True)
class ControllerRecord:
    tick: int
    buttons: int
    port: int = 0
    axes: tuple[float, ...] = (0.,) * 6

    def __post_init__(self):
        object.__setattr__(self, 'axes', tuple(self.axes))


def _transport(records: Iterable[ControllerRecord], horizon: int) -> bytes:
    _horizon(horizon)
    records = tuple(records)
    if len(records) > 256:
        raise ValueError('controller timeline exceeds 256 records')
    previous = 0
    payload = bytearray(b'BTTINP1\0' + struct.pack('<I', len(records)))
    for record in records:
        if not isinstance(record, ControllerRecord):
            raise ValueError('course timeline requires course ControllerRecord values')
        if type(record.tick) is not int or not previous < record.tick <= horizon:
            raise ValueError('controller records must have increasing ticks within horizon')
        if type(record.port) is not int or record.port != 0:
            raise ValueError('course controller supports port 0 only')
        if type(record.buttons) is not int or record.buttons < 0 or record.buttons & ~0xf20:
            raise ValueError('course controller supports A/B/X/Y/R only')
        if (len(record.axes) != 6 or
                any(type(x) not in (int, float) or not math.isfinite(x) for x in record.axes)):
            raise ValueError('course controller requires six finite analog values')
        if any(abs(x) > 1 for x in record.axes[:2]) or any(x != 0 for x in record.axes[2:]):
            raise ValueError('course controller requires bounded main stick and neutral other axes')
        encoded = struct.pack('<3I6f', record.tick, record.port, record.buttons, *record.axes)
        axes = struct.unpack_from('<6f', encoded, 12)
        raw = tuple(struct.unpack('<f', struct.pack('<f', x * 80.))[0] for x in axes[:2])
        if any(x != int(x) for x in raw) or (all(raw) and raw != (51., 61.)):
            raise ValueError('unsupported course stick quantization/direction')
        normalized = tuple(struct.unpack('<f', struct.pack('<f', int(x) / 80.))[0] for x in raw)
        # Bit comparison rejects -0 and noncanonical source-normalized values.
        if struct.pack('<6f', *axes) != struct.pack('<6f', *normalized, 0., 0., 0., 0.):
            raise ValueError('course normalized stick disagrees with source scale')
        payload += encoded
        previous = record.tick
    return bytes(payload)


def _records(payload: bytes, horizon: int) -> tuple[ControllerRecord, ...]:
    if type(payload) is not bytes or len(payload) < 12 or payload[:8] != b'BTTINP1\0':
        raise ValueError('invalid course prefix transport')
    count, = struct.unpack_from('<I', payload, 8)
    if count > 256 or len(payload) != 12 + count * 36:
        raise ValueError('invalid course prefix transport size')
    rows = []
    for index in range(count):
        tick, port, buttons, *axes = struct.unpack_from('<3I6f', payload, 12 + index * 36)
        rows.append(ControllerRecord(tick, buttons, port, tuple(axes)))
    if _transport(rows, horizon) != payload:
        raise ValueError('course prefix transport is not canonical')
    return tuple(rows)


class CourseProtocolError(RuntimeError):
    """Exit zero with malformed/incomplete observations is never a score."""


@dataclass(frozen=True)
class ParsedCourse:
    frames: tuple[bytes, ...]
    terminal_json: bytes | None
    outcome: int
    remaining_targets: int
    match_frames: int
    timer_seconds: int
    timer_subframes: int
    stop_reason: str


def _integer(value, minimum, maximum, name):
    if type(value) is not int or not minimum <= value <= maximum:
        raise CourseProtocolError(f'invalid course {name}')
    return value


def _parse_output(stdout: bytes, requested_horizon: int, maximum: int = MAX_TICKS) -> ParsedCourse:
    """Preserve raw eight-row groups and require a genuine terminal marker."""
    _horizon(requested_horizon, maximum)
    try:
        lines = stdout.splitlines()
        rows = [_json(line) for line in lines]
    except (ValueError, UnicodeError) as error:
        raise CourseProtocolError('invalid native course JSON') from error
    if any(type(row) is not dict for row in rows):
        raise CourseProtocolError('native course rows must be objects')
    frames, terminal, last, index = [], None, None, 0
    while index < len(rows):
        row = rows[index]
        if 'integrated_tick' in row:
            if terminal is not None:
                raise CourseProtocolError('native course continued after terminal marker')
            group = rows[index:index + 8]
            if (len(group) != 8 or type(row['integrated_tick']) is not int or
                    row['integrated_tick'] != len(frames) + 1 or
                    any(key not in value for key, value in zip(GROUP_KEYS, group)) or
                    any(set(GROUP_KEYS).intersection(value) != {key}
                        for key, value in zip(GROUP_KEYS, group))):
                raise CourseProtocolError('incomplete or nonsequential native course tick group')
            if len(frames) >= requested_horizon:
                raise CourseProtocolError('native course exceeds requested horizon')
            course = group[4]
            remaining = _integer(course.get('remaining_target_count'), 0, 10, 'remaining targets')
            if (type(course.get('target_count')) is not int or course['target_count'] != 10 or type(course.get('targets')) is not list or
                    len(course['targets']) != remaining):
                raise CourseProtocolError('inconsistent course target counts')
            _integer(row.get('match_outcome'), 0, 6, 'outcome')
            _integer(row.get('scene_phase'), 0, 1, 'phase')
            _integer(row.get('scene_frames'), 0, 0xffffffff, 'match frames')
            _integer(row.get('timer_seconds'), 0, 0xffffffff, 'timer seconds')
            _integer(row.get('timer_subframes'), 0, 59, 'timer subframes')
            _integer(row.get('rng_seed'), 0, 0xffffffff, 'RNG seed')
            if row['match_outcome'] not in (0, 4, 6) or row['scene_phase'] != int(row['match_outcome'] != 0):
                raise CourseProtocolError('unsupported course outcome/phase')
            if last is not None and last['match_outcome'] != 0:
                raise CourseProtocolError('native course continued after original outcome')
            frames.append(b'[' + b','.join(lines[index:index + 8]) + b']')
            last = row
            index += 8
            continue
        if 'course_terminal' in row:
            if (terminal is not None or not frames or index != len(rows) - 1 or
                    rows[index - 1].get('landing_effect') is not True):
                raise CourseProtocolError('misplaced or duplicate course terminal marker')
            if set(row) != TERMINAL_KEYS or row['course_terminal'] is not True:
                raise CourseProtocolError('invalid course terminal marker fields')
            expected = {'completed_ticks': len(frames), 'outcome': last['match_outcome'],
                        'remaining_targets': _json(frames[-1])[4]['remaining_target_count'],
                        'match_frames': last['scene_frames'], 'timer_seconds': last['timer_seconds'],
                        'timer_subframes': last['timer_subframes'], 'rng_seed': last['rng_seed']}
            for name, value in expected.items():
                if type(row[name]) is not int or row[name] != value:
                    raise CourseProtocolError(f'course terminal {name} disagrees with final tick')
            if (row['outcome'] not in (4, 6) or last['scene_phase'] != 1 or
                    last.get('hud_enabled') is not False or
                    row['stop_reason'] != {4: 'failed', 6: 'completed'}[row['outcome']] or
                    type(row['stock']) is not int or not 0 <= row['stock'] <= 1 or
                    (row['outcome'] == 4 and (row['stock'] != 0 or row['remaining_targets'] == 0)) or
                    (row['outcome'] == 6 and row['remaining_targets'] != 0)):
                raise CourseProtocolError('course terminal does not describe original completion/failure')
            terminal = lines[index]
        elif set(GROUP_KEYS).intersection(row):
            raise CourseProtocolError('orphan native course tick row')
        elif 'failure_state' in row or not DIAGNOSTIC_KEYS.intersection(row):
            raise CourseProtocolError('unsupported native course diagnostic row')
        index += 1
    if not frames:
        raise CourseProtocolError('native course returned no complete ticks')
    if terminal is None and (len(frames) != requested_horizon or last['match_outcome'] != 0):
        raise CourseProtocolError('native course stopped without a terminal marker')
    course = _json(frames[-1])[4]
    return ParsedCourse(tuple(frames), terminal, last['match_outcome'], course['remaining_target_count'],
                        last['scene_frames'], last['timer_seconds'], last['timer_subframes'],
                        _json(terminal)['stop_reason'] if terminal else 'horizon')


def _state_hash(frames):
    return _hash(b'\n'.join(frames))


@dataclass(frozen=True)
class CourseSummary:
    """How a run ended, without per-tick observations. Coverage tooling (the
    fighter smoke) needs only this; it cannot be checkpointed or scored."""
    requested_horizon: int
    actual_ticks: int
    seed: int
    provenance_json: bytes
    stdout: bytes
    terminal_json: bytes | None
    remaining_targets: int
    stop_reason: str
    costs: CourseCosts
    console: tuple[bytes, ...] = ()


_TICK_PREFIX = b'{"integrated_tick":'
_REMAINING = b'"remaining_target_count":'


def _summarize_output(stdout: bytes, requested_horizon: int,
                      maximum: int = MAX_TICKS) -> tuple[int, bytes | None, int, str]:
    """Check the row structure by leading key and decode only the terminal
    marker. A full parse costs about as much as the sanitized child itself."""
    _horizon(requested_horizon, maximum)
    lines = stdout.splitlines()
    keys = [line[2:line.find(b'"', 2)] if line.startswith(b'{"') else b'' for line in lines]
    group = [key.encode() for key in GROUP_KEYS]
    diagnostics = {key.encode() for key in DIAGNOSTIC_KEYS}
    ticks, terminal, last_course, index = 0, None, None, 0
    while index < len(lines):
        if keys[index] == group[0]:
            number = lines[index][len(_TICK_PREFIX):].split(b',', 1)[0]
            if (terminal is not None or keys[index:index + 8] != group or not number.isdigit() or
                    int(number) != ticks + 1):
                raise CourseProtocolError('incomplete or nonsequential native course tick group')
            ticks += 1
            if ticks > requested_horizon:
                raise CourseProtocolError('native course exceeds requested horizon')
            last_course = lines[index + 4]
            index += 8
            continue
        if keys[index] == b'course_terminal':
            if terminal is not None or not ticks or index != len(lines) - 1 or keys[index - 1] != group[-1]:
                raise CourseProtocolError('misplaced or duplicate course terminal marker')
            terminal = lines[index]
        elif keys[index] not in diagnostics:
            raise CourseProtocolError('unsupported native course diagnostic row')
        index += 1
    if not ticks:
        raise CourseProtocolError('native course returned no complete ticks')
    if terminal is None:
        if ticks != requested_horizon:
            raise CourseProtocolError('native course stopped without a terminal marker')
        start = last_course.find(_REMAINING)
        digits = last_course[start + len(_REMAINING):].split(b',', 1)[0] if start >= 0 else b''
        if not digits.isdigit():
            raise CourseProtocolError('invalid course remaining targets')
        return ticks, None, int(digits), 'horizon'
    try:
        row = _json(terminal)
    except (ValueError, UnicodeError) as error:
        raise CourseProtocolError('invalid native course JSON') from error
    if (type(row) is not dict or set(row) != TERMINAL_KEYS or row['course_terminal'] is not True or
            row['completed_ticks'] != ticks or row['stop_reason'] not in ('failed', 'completed')):
        raise CourseProtocolError('invalid course terminal marker fields')
    return ticks, terminal, _integer(row['remaining_targets'], 0, 10, 'remaining targets'), row['stop_reason']


@dataclass(frozen=True)
class CourseCosts:
    preflight_seconds: float
    transport_seconds: float
    process_spawn_seconds: float
    cold_replay_child_seconds: float
    parse_and_prefix_check_seconds: float
    total_seconds: float


def _costs(started, checked, prepared, spawned, finished, ended):
    return CourseCosts(checked - started, prepared - checked, spawned - prepared,
                       finished - spawned, ended - finished, ended - started)


class CourseExecutionError(RuntimeError):
    """Unsupported/error native executions retain evidence and receive no score."""
    def __init__(self, returncode, stdout, stderr, costs):
        self.returncode, self.stdout, self.stderr, self.costs = returncode, stdout, stderr, costs
        super().__init__(f'native course exited {returncode}: {stderr.decode(errors="replace")}')


@dataclass(frozen=True)
class CourseResult:
    requested_horizon: int
    actual_ticks: int
    seed: int
    provenance_json: bytes
    controller_transport: bytes
    stdout: bytes
    frames: tuple[bytes, ...]
    terminal_json: bytes | None
    outcome: int
    remaining_targets: int
    match_frames: int
    timer_seconds: int
    timer_subframes: int
    stop_reason: str
    child_pid: int
    costs: CourseCosts
    # The original's OSReport lines (host.c), which are console output, not errors.
    console: tuple[bytes, ...] = ()

    def frame(self, tick: int):
        if type(tick) is not int or not 1 <= tick <= self.actual_ticks:
            raise ValueError('frame is outside the completed course replay')
        return _json(self.frames[tick - 1])

    @property
    def state_sha256(self):
        return _state_hash(self.frames)


@dataclass(frozen=True)
class CourseToken:
    tick: int
    seed: int
    provenance_json: bytes
    prefix_transport: bytes
    prefix_sha256: str
    prefix_state_sha256: str
    terminal_json: bytes | None
    integrity: str


def _token_message(token):
    return _canonical({'tick': token.tick, 'seed': token.seed,
                       'provenance': token.provenance_json.hex(),
                       'transport': token.prefix_transport.hex(),
                       'transport_sha256': token.prefix_sha256,
                       'state_sha256': token.prefix_state_sha256,
                       'terminal': token.terminal_json.hex() if token.terminal_json is not None else None})


class CourseSession:
    """One pinned course backend; fresh processes for every run and restore.

    Session-scoped authenticated tokens are not persistent engine snapshots.
    A terminal token restores only its exact completed horizon, without suffix.
    """
    def __init__(self, executable: Path, asset_root: Path, seed: int = 749031168,
                 *, source_root: Path = ROOT, setup=None):
        started = perf_counter()
        setup_descriptor, recipes = package_recipes(asset_root, setup)
        if type(seed) is not int or not 0 <= seed <= 0xffffffff:
            raise ValueError('seed must be a uint32 integer')
        self._seed, self._executable = seed, Path(executable).resolve()
        self._mode, self._max_ticks = NATIVE_MODE, MAX_TICKS
        self._argv_binding = (self._seed, self._executable, self._mode, self._max_ticks)
        self._source_root = Path(source_root).resolve()
        self._build_report = self.executable.parent / 'build-report.json'
        build_bytes = self.build_report.read_bytes()
        build = json.loads(build_bytes)
        code_root = Path(__file__).resolve().parent
        # Complete local preparation closure; no older replay utility is imported.
        code_paths = (Path(__file__).resolve(), code_root / 'course_search.py',
                      *(code_root / name for name in ('prepare_wait.py', 'prepare_status.py',
                        'prepare_effect.py', 'prepare_assets.py', 'prepare_fighter.py', 'prepare_stage.py',
                        'prepare_skeleton.py', 'runtime_backend.py', 'definitions.py')),
                      code_root.parent / 'scripts/inspect_fighter_data.py',
                      code_root.parent / 'scripts/inspect_assets.py')
        self._pins = {self.executable: _file_hash(self.executable),
                      self.build_report: _hash(build_bytes),
                      **{path: _file_hash(path) for path in code_paths}}
        self._verify_runtime_pins()
        _warn_if_build_predates_sources(build.get('source_sha256'), self._source_root)
        payloads = {name: convert()[0] for name, convert, _ in recipes}
        self._directory = tempfile.TemporaryDirectory(prefix='btt-course-')
        self._closed, self._packages = False, {}
        self._token_key = secrets.token_bytes(32)
        try:
            for name, data in payloads.items():
                path = Path(self._directory.name) / f'{name}.btt'
                path.write_bytes(data)
                self._packages[name], self._pins[path] = path, _hash(data)
            self._environment = os.environ.copy()
            if build['sanitized']:
                previous = self._environment.get('ASAN_OPTIONS', '')
                self._environment['ASAN_OPTIONS'] = (previous + ':' if previous else '') + 'detect_leaks=0'
            self._provenance_json = _canonical({
                'schema': 'native-course-cold-replay-v1', 'mode': self.mode, 'seed': seed,
                'setup': setup_descriptor,
                'max_ticks': self.max_ticks, 'revision': build['revision'], 'tree': build.get('tree'),
                'compiler': build['compiler'],
                'sanitized': build['sanitized'], 'executable_sha256': self._pins[self.executable],
                'build_report_sha256': self._pins[self.build_report],
                'runtime_validation_policy': 'full-content-hashes-on-every-request',
                'course_code_sha256': {p.name: self._pins[p] for p in code_paths},
                'package_sha256': {name: _hash(data) for name, data in payloads.items()},
                'token_policy': 'session-scoped-HMAC-SHA256; applied-inputs-and-raw-prefix-only',
                'asan_options': self._environment.get('ASAN_OPTIONS'),
            })
            self._verify_runtime_pins()
        except BaseException:
            self._directory.cleanup()
            self._closed = True
            raise
        self.preparation_seconds = perf_counter() - started

    seed = property(lambda self: self._seed)
    executable = property(lambda self: self._executable)
    build_report = property(lambda self: self._build_report)
    mode = property(lambda self: self._mode)
    max_ticks = property(lambda self: self._max_ticks)
    provenance_json = property(lambda self: self._provenance_json)

    def _verify_runtime_pins(self):
        for path, expected in self._pins.items():
            if not path.is_file() or _file_hash(path) != expected:
                raise ValueError(f'course provenance changed: {path}')

    def _ready(self):
        if self._closed:
            raise ValueError('course session is closed')
        if (self._seed, self._executable, self._mode, self._max_ticks) != self._argv_binding:
            raise ValueError('constructor-bound course seed, executable or mode changed')
        self._verify_runtime_pins()

    def close(self):
        if not self._closed:
            self._directory.cleanup()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def run(self, horizon: int, records: Iterable[ControllerRecord] = ()) -> CourseResult:
        started = perf_counter()
        self._ready()
        _horizon(horizon)
        return self._run(horizon, tuple(records), started)

    def summarize(self, horizon: int, records: Iterable[ControllerRecord] = ()) -> CourseSummary:
        """A cold run reported only by how it ended (CourseSummary)."""
        started = perf_counter()
        self._ready()
        _horizon(horizon)
        checked = perf_counter()
        payload = _transport(tuple(records), horizon)
        stdout, console, _, times = self._execute(horizon, payload, started, checked)
        ticks, terminal, remaining, stop_reason = _summarize_output(stdout, horizon)
        return CourseSummary(horizon, ticks, self.seed, self.provenance_json, stdout, terminal,
                             remaining, stop_reason, _costs(*times, perf_counter()), console)

    def checkpoint(self, result: CourseResult) -> CourseToken:
        self._ready()
        if type(result) is not CourseResult or result.seed != self.seed or result.provenance_json != self.provenance_json:
            raise ValueError('course checkpoint result provenance mismatch')
        parsed = _parse_output(result.stdout, result.requested_horizon)
        if (result.actual_ticks != len(parsed.frames) or result.frames != parsed.frames or
                any(getattr(result, key) != getattr(parsed, key) for key in
                    ('terminal_json', 'outcome', 'remaining_targets', 'match_frames',
                     'timer_seconds', 'timer_subframes', 'stop_reason'))):
            raise ValueError('course checkpoint result observations changed')
        records = _records(result.controller_transport, result.requested_horizon)
        # A valid terminal request can have future inputs which never executed.
        applied = _transport((r for r in records if r.tick <= result.actual_ticks), result.actual_ticks)
        token = CourseToken(result.actual_ticks, self.seed, self.provenance_json, applied,
                            _hash(applied), result.state_sha256, result.terminal_json, '')
        signature = hmac.new(self._token_key, _token_message(token), hashlib.sha256).hexdigest()
        return CourseToken(token.tick, token.seed, token.provenance_json, token.prefix_transport,
                           token.prefix_sha256, token.prefix_state_sha256, token.terminal_json, signature)

    def restore(self, token: CourseToken, horizon: int | None = None,
                suffix_records: Iterable[ControllerRecord] = ()) -> CourseResult:
        started = perf_counter()
        self._ready()
        if type(token) is not CourseToken:
            raise ValueError('course restore requires a course token')
        try:
            expected = hmac.new(self._token_key, _token_message(token), hashlib.sha256).hexdigest()
        except (ValueError, TypeError, AttributeError) as error:
            raise ValueError('course token integrity mismatch') from error
        if type(token.integrity) is not str or not hmac.compare_digest(token.integrity, expected):
            raise ValueError('course token integrity mismatch')
        if token.seed != self.seed or token.provenance_json != self.provenance_json:
            raise ValueError('course token provenance mismatch')
        horizon = token.tick if horizon is None else horizon
        _horizon(token.tick)
        _horizon(horizon)
        suffix = tuple(suffix_records)
        if horizon < token.tick:
            raise ValueError('restore horizon precedes course checkpoint')
        if token.terminal_json is not None and (horizon != token.tick or suffix):
            raise ValueError('terminal course token cannot continue or change suffix')
        if _hash(token.prefix_transport) != token.prefix_sha256:
            raise ValueError('course prefix transport changed')
        prefix = _records(token.prefix_transport, token.tick)
        if any(not isinstance(r, ControllerRecord) or type(r.tick) is not int or r.tick <= token.tick for r in suffix):
            raise ValueError('suffix cannot rewrite course checkpoint prefix')
        return self._run(horizon, prefix + suffix, started, token)

    def _run(self, horizon, records, started, token=None):
        """Callers have checked the pins (_ready) once for this request."""
        checked = perf_counter()
        payload = _transport(records, horizon)
        stdout, console, child_pid, times = self._execute(horizon, payload, started, checked)
        parsed = _parse_output(stdout, horizon)
        if token is not None:
            if (len(parsed.frames) < token.tick or _state_hash(parsed.frames[:token.tick]) != token.prefix_state_sha256 or
                    (token.terminal_json is not None and parsed.terminal_json != token.terminal_json)):
                raise CourseProtocolError('cold replay did not reproduce course checkpoint prefix')
        return CourseResult(horizon, len(parsed.frames), self.seed, self.provenance_json, payload,
                            stdout, parsed.frames, parsed.terminal_json, parsed.outcome,
                            parsed.remaining_targets, parsed.match_frames, parsed.timer_seconds,
                            parsed.timer_subframes, parsed.stop_reason, child_pid,
                            _costs(*times, perf_counter()), console)

    def _execute(self, horizon, payload, started, checked):
        timeline = Path(self._directory.name) / 'controller.btt'
        timeline.write_bytes(payload)
        command = [str(self.executable), str(self._packages['startup']), str(horizon), self.mode,
                   f'--controller-timeline={timeline}', f'--status-package={self._packages["status"]}',
                   f'--effect-package={self._packages["effect"]}', f'--seed={self.seed}']
        prepared = perf_counter()
        with subprocess.Popen(command, cwd=ROOT, env=self._environment,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            spawned = perf_counter()
            try:
                stdout, stderr = child.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                child.kill()
                stdout, stderr = child.communicate()
                finished = perf_counter()
                costs = _costs(started, checked, prepared, spawned, finished, finished)
                raise CourseExecutionError(child.returncode, stdout, stderr + b'\nnative course timeout', costs)
            finished = perf_counter()
            console = tuple(line for line in stderr.splitlines() if line.startswith(OSREPORT))
            if child.returncode or len(console) != len(stderr.splitlines()):
                costs = _costs(started, checked, prepared, spawned, finished, finished)
                raise CourseExecutionError(child.returncode, stdout, stderr, costs)
            child_pid = child.pid
        return stdout, console, child_pid, (started, checked, prepared, spawned, finished)
