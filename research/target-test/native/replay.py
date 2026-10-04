"""Bounded native replay; restoring a token always starts a fresh process.

The transport accepts port 0, X and neutral analog through 140 ticks. Retained
oracles qualify the neutral prefix through125 and X126..135/release136 through140.
Neutral126..140 has native-state and replay determinism checks only; other
accepted X timelines remain subject to native unsupported-path guards. Tokens
retain inputs and provenance, not serialized engine memory.

Optional target mode accepts A/B/X/Y and the native cardinal 80-step stick
transport through150. Only the retained B90 route has target oracle qualification;
other timelines must pass unchanged native unsupported-path guards.

Worktree edits never block a session: children execute the fully pinned binary
and packages, and every request hashes those runtime artifacts and this wrapper.
An old build report whose recorded source hashes differ from the tree only
produces a rebuild advisory.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import warnings
from time import perf_counter
from typing import Iterable

from prepare_effect import convert_effect
from prepare_status import convert_status
from prepare_wait import convert_wait

ROOT = Path(__file__).resolve().parents[3]
GROUP_KEYS = ('integrated_tick', 'intro_control', 'scene_counters',
              'startup_status', 'course_tick', 'proc_order', 'motion_state',
              'landing_effect')
MAX_TICKS = 140
MODES = {'input': ('--integrated-input-probe', 140),
         'target': ('--integrated-target-probe', 150)}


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
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode()


def _json(data):
    # Native %.9g may print a floating negative zero as the integer token -0.
    return json.loads(data, parse_int=lambda value: -0.0 if value == '-0' else int(value))


def _horizon(tick: int, maximum: int = MAX_TICKS) -> None:
    if type(tick) is not int or not 1 <= tick <= maximum:
        raise ValueError(f'replay horizon must be an integer in 1..{maximum}')


@dataclass(frozen=True)
class ControllerRecord:
    tick: int
    buttons: int
    port: int = 0
    axes: tuple[float, ...] = (0.,) * 6

    def __post_init__(self):
        object.__setattr__(self, 'axes', tuple(self.axes))


def _transport(records: Iterable[ControllerRecord], tick: int, mode: str = 'input') -> bytes:
    records = tuple(records)
    if len(records) > 256:
        raise ValueError('controller timeline exceeds 256 records')
    previous = 0
    payload = bytearray(b'BTTINP1\0' + struct.pack('<I', len(records)))
    for record in records:
        if not isinstance(record, ControllerRecord):
            raise ValueError('controller timeline requires ControllerRecord values')
        if type(record.tick) is not int or not previous < record.tick <= tick:
            raise ValueError('controller records must have increasing ticks within horizon')
        if type(record.port) is not int or record.port != 0:
            raise ValueError('controller transport supports port 0 only')
        if type(record.buttons) is not int or record.buttons < 0:
            raise ValueError('controller buttons must be a nonnegative integer')
        if mode == 'input' and record.buttons not in (0, 1024):
            raise ValueError('controller transport supports neutral or X only')
        if mode == 'target' and record.buttons & ~0xf00:
            raise ValueError('target controller transport supports A/B/X/Y only')
        if len(record.axes) != 6 or any(not math.isfinite(x) for x in record.axes):
            raise ValueError('controller transport requires six finite analog values')
        if mode == 'input' and any(x != 0 for x in record.axes):
            raise ValueError('controller transport requires six neutral analog values')
        if mode == 'target' and (any(abs(x) > 1 for x in record.axes[:2]) or
                                 any(x != 0 for x in record.axes[2:])):
            raise ValueError('target controller transport requires bounded main stick and neutral other axes')
        encoded = struct.pack('<3I6f', record.tick, record.port, record.buttons, *record.axes)
        if mode == 'target':
            axes = struct.unpack_from('<6f', encoded, 12)
            # Check the actual transported f32 values and native f32 arithmetic.
            # Python's double product differs for retained -79/80 and23/80.
            raw = tuple(struct.unpack('<f', struct.pack('<f', x * 80.))[0] for x in axes[:2])
            if any(x != int(x) for x in raw) or all(raw):
                raise ValueError('unsupported target controller stick quantization/direction')
            normalized = tuple(struct.unpack('<f', struct.pack('<f', x / 80.))[0] for x in raw)
            if normalized != axes[:2]:
                raise ValueError('target controller normalized stick disagrees with source scale')
        payload += encoded
        previous = record.tick
    return bytes(payload)


def _records(payload: bytes, tick: int, mode: str = 'input') -> tuple[ControllerRecord, ...]:
    if not isinstance(payload, bytes) or len(payload) < 12 or payload[:8] != b'BTTINP1\0':
        raise ValueError('invalid checkpoint prefix transport')
    count, = struct.unpack_from('<I', payload, 8)
    if len(payload) != 12 + count * 36 or count > 256:
        raise ValueError('invalid checkpoint prefix transport size')
    rows = []
    for index in range(count):
        event_tick, port, buttons, *axes = struct.unpack_from('<3I6f', payload, 12 + index * 36)
        rows.append(ControllerRecord(event_tick, buttons, port, tuple(axes)))
    if _transport(rows, tick, mode) != payload:
        raise ValueError('checkpoint prefix transport is not canonical')
    return tuple(rows)


def _frames(stdout: bytes, tick: int) -> tuple[bytes, ...]:
    lines = stdout.splitlines()
    rows = [_json(line) for line in lines]
    frames = []
    for index, row in enumerate(rows):
        if 'integrated_tick' not in row:
            continue
        group = rows[index:index + len(GROUP_KEYS)]
        if row['integrated_tick'] != len(frames) + 1 or len(group) != len(GROUP_KEYS):
            raise RuntimeError('native replay returned incomplete or nonsequential ticks')
        if any(key not in value for key, value in zip(GROUP_KEYS, group)):
            raise RuntimeError('native replay returned an incomplete tick group')
        # Hash original observation bytes, including -0, rather than a parsed
        # numeric projection. Provenance also pins the executable/format.
        frames.append(b'[' + b','.join(lines[index:index + len(GROUP_KEYS)]) + b']')
    if len(frames) != tick:
        raise RuntimeError(f'native replay returned {len(frames)} of {tick} ticks')
    return tuple(frames)


def _state_hash(frames: tuple[bytes, ...]) -> str:
    return _hash(b'\n'.join(frames))


@dataclass(frozen=True)
class ReplayCosts:
    preflight_seconds: float
    transport_seconds: float
    process_spawn_seconds: float
    cold_replay_child_seconds: float
    parse_and_prefix_check_seconds: float
    total_seconds: float


class ReplayExecutionError(RuntimeError):
    """A native child failed; its observations are evidence, never a score."""

    def __init__(self, returncode, stdout, stderr, costs):
        self.returncode, self.stdout, self.stderr, self.costs = returncode, stdout, stderr, costs
        super().__init__(f'native replay exited {returncode}: {stderr.decode(errors="replace")}')


@dataclass(frozen=True)
class ReplayResult:
    tick: int
    seed: int
    provenance_json: bytes
    controller_transport: bytes
    stdout: bytes
    frames: tuple[bytes, ...]
    child_pid: int
    costs: ReplayCosts

    def frame(self, tick: int):
        if type(tick) is not int or not 1 <= tick <= self.tick:
            raise ValueError('frame is outside the completed replay')
        return _json(self.frames[tick - 1])

    @property
    def state_sha256(self) -> str:
        return _state_hash(self.frames)


@dataclass(frozen=True)
class ReplayToken:
    tick: int
    seed: int
    provenance_json: bytes
    prefix_transport: bytes
    prefix_sha256: str
    prefix_state_sha256: str


class ReplaySession:
    """Materialize pinned packages once and run one clean child per request.

    Use as a context manager. ``restore(token, tick, suffix_records)`` rejects
    provenance changes and records at or before the saved tick, then verifies
    that cold replay reproduces every observed prefix frame before returning.
    Cost fields measure parent spawn, subsequent child completion, validation
    and total wall time. Child completion includes initialization/replay/output
    and exit; it does not isolate engine-only stepping.
    """

    def __init__(self, executable: Path, asset_root: Path, seed: int = 749031168,
                 *, source_root: Path = ROOT, mode: str = 'input'):
        started = perf_counter()
        if type(seed) is not int or not 0 <= seed <= 0xffffffff:
            raise ValueError('seed must be a uint32 integer')
        if type(mode) is not str or mode not in MODES:
            raise ValueError('replay mode must be input or target')
        self._mode = mode
        self._native_mode, self._max_ticks = MODES[mode]
        self._seed = seed
        self._executable = Path(executable).resolve()
        self._argv_binding = (self._seed, self._executable, self._mode,
                              self._native_mode, self._max_ticks)
        self._source_root = Path(source_root).resolve()
        self._build_report = self.executable.parent / 'build-report.json'
        build_bytes = self.build_report.read_bytes()
        build = json.loads(build_bytes)
        self._pins = {self.executable: _file_hash(self.executable),
                      self.build_report: _hash(build_bytes),
                      Path(__file__).resolve(): _file_hash(Path(__file__).resolve())}
        self._verify_runtime_pins()
        _warn_if_build_predates_sources(build.get('source_sha256'), self._source_root)
        payloads = dict(zip(('startup', 'status', 'effect'),
                            (convert_wait(Path(asset_root))[0],
                             convert_status(Path(asset_root))[0],
                             convert_effect(Path(asset_root), target=mode == 'target')[0])))
        self._directory = tempfile.TemporaryDirectory(prefix='btt-replay-')
        self._closed = False
        self._packages = {}
        try:
            for name, data in payloads.items():
                path = Path(self._directory.name) / f'{name}.btt'
                path.write_bytes(data)
                self._packages[name] = path
                self._pins[path] = _hash(data)
            self._environment = os.environ.copy()
            if build['sanitized']:
                previous = self._environment.get('ASAN_OPTIONS', '')
                self._environment['ASAN_OPTIONS'] = (previous + ':' if previous else '') + 'detect_leaks=0'
            self._provenance_json = _canonical({
                'schema': 'native-cold-replay-v3', 'mode': self._native_mode,
                'seed': seed, 'max_ticks': self.max_ticks,
                'revision': build['revision'], 'tree': build.get('tree'), 'compiler': build['compiler'],
                'sanitized': build['sanitized'],
                'executable_sha256': self._pins[self.executable],
                'build_report_sha256': self._pins[self.build_report],
                'runtime_validation_policy': 'full-content-hashes-on-every-request',
                'replay_py_sha256': self._pins[Path(__file__).resolve()],
                'package_sha256': {name: _hash(data) for name, data in payloads.items()},
                'asan_options': self._environment.get('ASAN_OPTIONS'),
            })
            self._verify_runtime_pins()
        except BaseException:
            self._directory.cleanup()
            self._closed = True
            raise
        self.preparation_seconds = perf_counter() - started

    @property
    def seed(self):
        return self._seed

    @property
    def executable(self):
        return self._executable

    @property
    def build_report(self):
        return self._build_report

    @property
    def mode(self):
        return self._mode

    @property
    def max_ticks(self):
        return self._max_ticks

    @property
    def provenance_json(self):
        return self._provenance_json

    def _verify_runtime_pins(self):
        for path, expected in self._pins.items():
            if not path.is_file() or _file_hash(path) != expected:
                raise ValueError(f'replay provenance changed: {path}')

    def _ready(self):
        if self._closed:
            raise ValueError('replay session is closed')
        if (self._seed, self._executable, self._mode,
                self._native_mode, self._max_ticks) != self._argv_binding:
            raise ValueError('constructor-bound replay seed, executable or mode changed')
        self._verify_runtime_pins()

    def close(self):
        if not self._closed:
            self._directory.cleanup()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def run(self, tick: int, records: Iterable[ControllerRecord] = ()) -> ReplayResult:
        started = perf_counter()
        _horizon(tick, self.max_ticks)
        return self._run(tick, tuple(records), started)

    def checkpoint(self, result: ReplayResult) -> ReplayToken:
        self._ready()
        if result.seed != self.seed or result.provenance_json != self.provenance_json:
            raise ValueError('checkpoint result provenance mismatch')
        _horizon(result.tick, self.max_ticks)
        _records(result.controller_transport, result.tick, self.mode)
        if len(result.frames) != result.tick:
            raise ValueError('checkpoint result is incomplete')
        return ReplayToken(result.tick, result.seed, result.provenance_json,
                           result.controller_transport, _hash(result.controller_transport),
                           result.state_sha256)

    def restore(self, token: ReplayToken, tick: int | None = None,
                suffix_records: Iterable[ControllerRecord] = ()) -> ReplayResult:
        started = perf_counter()
        tick = token.tick if tick is None else tick
        _horizon(token.tick, self.max_ticks)
        _horizon(tick, self.max_ticks)
        if token.seed != self.seed or token.provenance_json != self.provenance_json:
            raise ValueError('checkpoint token provenance mismatch')
        if tick < token.tick:
            raise ValueError('restore horizon precedes checkpoint')
        if _hash(token.prefix_transport) != token.prefix_sha256:
            raise ValueError('checkpoint prefix transport changed')
        prefix = _records(token.prefix_transport, token.tick, self.mode)
        suffix = tuple(suffix_records)
        if any(not isinstance(record, ControllerRecord) or record.tick <= token.tick for record in suffix):
            raise ValueError('suffix cannot rewrite checkpoint prefix')
        return self._run(tick, prefix + suffix, started, token)

    def _run(self, tick, records, started, token=None):
        self._ready()
        checked = perf_counter()
        payload = _transport(records, tick, self.mode)
        timeline = Path(self._directory.name) / 'controller.btt'
        timeline.write_bytes(payload)
        command = [str(self.executable), str(self._packages['startup']), str(tick),
                   self._native_mode, f'--controller-timeline={timeline}',
                   f'--status-package={self._packages["status"]}',
                   f'--effect-package={self._packages["effect"]}', f'--seed={self.seed}']
        prepared = perf_counter()
        with subprocess.Popen(command, cwd=ROOT, env=self._environment,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            spawned = perf_counter()
            try:
                stdout, stderr = child.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
                raise RuntimeError('native cold replay exceeded 30 seconds')
            finished = perf_counter()
            if child.returncode or stderr:
                costs = ReplayCosts(checked - started, prepared - checked,
                                    spawned - prepared, finished - spawned,
                                    0., finished - started)
                raise ReplayExecutionError(child.returncode, stdout, stderr, costs)
            child_pid = child.pid
        frames = _frames(stdout, tick)
        if token and _state_hash(frames[:token.tick]) != token.prefix_state_sha256:
            raise RuntimeError('cold replay did not reproduce checkpoint prefix state')
        parsed = perf_counter()
        costs = ReplayCosts(checked - started, prepared - checked,
                            spawned - prepared, finished - spawned,
                            parsed - finished, parsed - started)
        return ReplayResult(tick, self.seed, self.provenance_json, payload,
                            stdout, frames, child_pid, costs)
