"""Headless Dolphin capture primitives for a Linux host.

A trial runs the pinned runtime (local/dolphin/<id>/, built by
linux-host/build_dolphin.sh) as a child process with its own user directory and
GDB port, so trials are isolated from each other and can run concurrently. The
game is observed through the GDB stub (breakpoints and memory reads) and the DTM
playback position through Dolphin's own MovieManager, read from host memory.
Nothing is written into the emulated game except the gecko codes a trial names.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import time

ROOT = Path(__file__).resolve().parents[3]
LOCAL = ROOT / 'research/target-test/local'
RUNTIMES = LOCAL / 'dolphin'
RESOURCES = ROOT / 'research/target-test/resources'
ISO_SHA256 = '0de05981a34156b9cedcef73c73d4244ac05cf6149ab3c9cfed917698819e464'

# Gecko codes, by the name GALE01.ini enables them under.
BOOT_TO_BTT = ('Boot to Break the Targets', ['041BFA20 3860000F'])
IBG = ('Invincibility Bypass Glitch', ['0416B074 38600000'])
# Vanilla Melee zeroes the C-stick for human players in single-player modes
# (gm_IsCurrently1PMode_inline, read in Fighter_procInput); this lets it through in Target Test.
CSTICK = ('C-Stick in 1P', ['0416B480 60000000'])
UNLOCK_ALL = ('Unlock All', ['0445BF28 FFFFFFFF', '0445BF2C FFFFFFFF'])


def force_stage(external_stage):
    """gm_801B6428's course lookup (bl gm_801647F8) becomes li r3, stage."""
    if not 0x21 <= external_stage <= 0x3A or external_stage == 0x35:
        raise ValueError('not a normal Target Test course')
    return ('Force Stage', [f'041B659C 386000{external_stage:02X}'])


# The boot movie always selects this CSS icon (Fox's); force_character rewrites
# the character kind it stands for.
FORCED_ICON = 10
ICONS = 0x803F0B24      # mncharsel icons[25], 0x1C bytes each; char_kind at +1


def force_character(css_kind):
    """Make the CSS icon the boot movie selects stand for css_kind.

    The CSS stores icons[sel].char_kind as the player's selection and preloads
    that fighter, so the selection, the preload and everything after them agree.
    Overriding the kind later (gm_801B6428's load of the saved selection) loads
    a fighter the preload did not budget for, and lbMemory asserts.
    """
    if not (0 <= css_kind <= 0x19 or css_kind in (0x1B, 0x1C, 0x1D)):
        raise ValueError('not a CSS character kind')
    address = ICONS + 0x1C * FORCED_ICON + 1
    return ('Force Character', [f'00{address & 0xFFFFFF:06X} 000000{css_kind:02X}'])


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def runtime(identity=None):
    """The installed runtime, verified file by file against its manifest."""
    manifests = sorted(RUNTIMES.glob('*.json'))
    if identity is None:
        if len(manifests) != 1:
            raise RuntimeError(f'expected one installed runtime, found {len(manifests)}; name one')
        manifest_path = manifests[0]
    else:
        manifest_path = RUNTIMES / f'{identity}.json'
    manifest = json.loads(manifest_path.read_text())
    directory = manifest_path.with_suffix('')
    present = {p.relative_to(directory).as_posix() for p in directory.rglob('*') if p.is_file()}
    if present != set(manifest['files']):
        raise RuntimeError(f'{directory.name}: file set differs from its manifest')
    for name, digest in manifest['files'].items():
        if sha256(directory / name) != digest:
            raise RuntimeError(f'{directory.name}: {name} differs from its manifest')
    return dict(identity=directory.name, directory=directory,
                executable=directory / manifest['executable'], manifest=manifest,
                manifest_sha256=sha256(manifest_path))


_iso_verified = {}


def iso():
    """The ISO in resources/, checked against the pinned hash once per process."""
    candidates = sorted(RESOURCES.glob('*.iso'))
    if len(candidates) != 1:
        raise RuntimeError(f'expected one ISO in {RESOURCES}')
    path = candidates[0]
    stat = path.stat()
    key = (path, stat.st_size, stat.st_mtime_ns)
    if key not in _iso_verified:
        if sha256(path) != ISO_SHA256:
            raise RuntimeError(f'{path.name} is not the pinned GALE01 v1.02 image')
        _iso_verified[key] = True
    return path


REQUEST_SECONDS = 30   # any single stub reply; resumes pass their own budget


class RspError(RuntimeError):
    pass


class Rsp:
    """GDB remote serial protocol client for Dolphin's stub."""

    def __init__(self, sock):
        self.sock = sock
        self.buffer = bytearray()

    def _byte(self):
        while not self.buffer:
            # Dolphin writes its '+' and the reply separately without
            # TCP_NODELAY, so its reply waits for our ACK of the '+'. Linux
            # delays that ACK by up to 40 ms unless quick-ACK is re-armed.
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RspError('stub closed the connection')
            self.buffer += chunk
        return self.buffer.pop(0)

    def receive(self, timeout=None):
        self.sock.settimeout(timeout)
        try:
            while (byte := self._byte()) != 0x24:
                if byte == 0x2D:
                    raise RspError('negative acknowledgment')
            body = bytearray()
            while (byte := self._byte()) != 0x23:
                body.append(byte)
                if len(body) > 1 << 20:
                    raise RspError('oversized packet')
            checksum = int(bytes([self._byte(), self._byte()]), 16)
        finally:
            self.sock.settimeout(None)
        if checksum != sum(body) % 256:
            raise RspError('checksum mismatch')
        self.sock.sendall(b'+')
        return body.decode('ascii')

    def send(self, body):
        data = body.encode('ascii')
        self.sock.sendall(b'$%s#%02x' % (data, sum(data) % 256))

    def request(self, body, timeout=REQUEST_SECONDS):
        self.send(body)
        return self.receive(timeout)

    def expect_ok(self, body):
        reply = self.request(body)
        if reply != 'OK':
            raise RspError(f'{body}: {reply}')

    def memory(self, address, length):
        reply = self.request(f'm{address:x},{length:x}')
        if len(reply) != 2 * length:
            raise RspError(f'memory {address:08x}+{length}: {reply[:40]}')
        return bytes.fromhex(reply)

    def word(self, address):
        return struct.unpack('>I', self.memory(address, 4))[0]

    def register(self, number):
        return int(self.request(f'p{number:x}'), 16)

    def pc(self):
        return self.register(0x40)

    def breakpoint(self, address, on=True):
        self.expect_ok(f"{'Z' if on else 'z'}0,{address:x},4")

    def resume(self, timeout=120):
        """Continue until the next stop; returns the stop reply."""
        reply = self.request('c', timeout)
        if not reply.startswith('T05'):
            raise RspError(f'unexpected stop reply {reply}')
        return reply

    def run_to(self, address, timeout=None, code=None):
        """Continue to one breakpoint and clear it; checks the instruction if given."""
        self.breakpoint(address)
        try:
            self.resume(timeout)
        except (TimeoutError, socket.timeout):
            raise RspError(f'no stop at {address:08x} within {timeout} s '
                           '(a first continue lost to the initial pause also looks like this)') from None
        self.breakpoint(address, on=False)
        if self.pc() != address:
            raise RspError(f'stopped at {self.pc():08x}, expected {address:08x}')
        if code is not None and self.word(address) != code:
            raise RspError(f'instruction at {address:08x} is {self.word(address):08x}')

    def interrupt(self):
        """Stop a running target. Dolphin can queue more than one stop reply
        for an interrupt; drain them so later replies stay aligned."""
        self.sock.sendall(b'\x03')
        last = self.receive(timeout=10)
        while True:
            try:
                last = self.receive(timeout=0.3)
            except (TimeoutError, socket.timeout):
                return last


class MovieObserver:
    """Read-only view of Dolphin's MovieManager in the host process.

    Located by its copy of the complete DTM header and a payload vector holding
    exactly the movie's input bytes, never by a guessed address. Offsets are
    MovieManager's member layout at the pinned revision (Movie.h), identical
    under GCC and MSVC: read-only flag 0, play mode 8, header 40, input vector
    296..320, byte cursor 320, VI frame 328, input count 360.
    """
    HEADER, VECTOR, CURSOR, FRAME, INPUTS = 40, 296, 320, 328, 360

    def __init__(self, pid, movie):
        self.pid, self.movie = pid, movie
        self.mem = open(f'/proc/{pid}/mem', 'rb', buffering=0)
        self.base = None

    def close(self):
        self.mem.close()

    def _read(self, address, length):
        self.mem.seek(address)
        data = self.mem.read(length)
        if len(data) != length:
            raise RuntimeError('incomplete host memory read')
        return data

    def locate(self):
        header, payload = self.movie[:256], self.movie[256:]
        found = set()
        for line in Path(f'/proc/{self.pid}/maps').read_text().splitlines():
            fields = line.split()
            begin, end = (int(v, 16) for v in fields[0].split('-'))
            # MovieManager lives in Core::System: private, writable, readable.
            if fields[1] != 'rw-p' or end - begin > 1 << 30:
                continue
            try:
                block = self._read(begin, end - begin)
            except OSError:
                continue
            at = block.find(header)
            while at != -1:
                if at % 8 == 0 and at >= self.HEADER and self._plausible(block, at - self.HEADER, payload):
                    found.add(begin + at - self.HEADER)
                at = block.find(header, at + 1)
        if len(found) != 1:
            raise RuntimeError(f'MovieManager not uniquely located ({len(found)} candidates)')
        self.base = found.pop()
        return self.base

    def _plausible(self, block, offset, payload):
        start = offset + self.VECTOR
        if start + 40 > len(block):
            return False
        first, last, capacity, cursor = struct.unpack_from('<QQQQ', block, start)
        if last < first or last - first != len(payload) or capacity < last or cursor > len(payload) or cursor % 8:
            return False
        try:
            return self._read(first, len(payload)) == payload
        except OSError:
            return False

    def observe(self):
        state = self._read(self.base, 368)
        if state[self.HEADER:self.HEADER + 256] != self.movie[:256]:
            raise RuntimeError('movie header changed')
        cursor, frame = struct.unpack_from('<QQ', state, self.CURSOR)
        if cursor % 8 or cursor > len(self.movie) - 256:
            raise RuntimeError('invalid movie cursor')
        return dict(read_only=state[0], play_mode=struct.unpack_from('<I', state, 8)[0],
                    payload_byte=cursor, vi_frame=frame,
                    input_count=struct.unpack_from('<Q', state, self.INPUTS)[0])


def _die_with_parent():
    # A runner killed by a timeout must not leave its Dolphin running.
    ctypes.CDLL('libc.so.6', use_errno=True).prctl(1, 9)   # PR_SET_PDEATHSIG, SIGKILL


def _free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def dolphin_ini(port):
    # DebugModeEnabled is what Qt's -d sets: without it the JIT emits no
    # breakpoint checks. No memory card: the boot movie answers the prompt.
    return f"""[General]
GDBPort = {port}
[Analytics]
Enabled = False
PermissionAsked = True
[Interface]
ConfirmStop = False
UsePanicHandlers = False
DebugModeEnabled = True
[Core]
CPUThread = False
CPUCore = 1
DSPHLE = True
EnableCheats = True
SkipIPL = True
SIDevice0 = 6
SIDevice1 = 0
SIDevice2 = 0
SIDevice3 = 0
SlotA = 255
SlotB = 255
EmulationSpeed = 0.0
GFXBackend = Null
[DSP]
Backend = No Audio Output
"""


def game_settings(codes):
    names = [name for name, _ in codes]
    if len(set(names)) != len(names):
        raise ValueError('duplicate gecko code names')
    lines = ['[Gecko]']
    for name, body in codes:
        lines += [f'${name}', *body]
    lines += ['[Gecko_Enabled]', *(f'${name}' for name in names)]
    return '\n'.join(lines) + '\n'


# With a GDB port, Dolphin queues SetState(Paused) as a host job right after the
# stub accepts the connection, and the headless frontend runs host jobs every
# 100 ms. A continue handled before that job is undone by it, leaving the CPU
# paused with nothing polling the stub. The CPU is halted under the stub while
# we wait, so the wait changes no emulated state.
SETTLE_SECONDS = 1.0


class Trial:
    """One isolated Dolphin run: fresh user directory, generated settings, its
    own GDB port, the pinned runtime and ISO. Use as a context manager."""

    def __init__(self, directory, movie, codes, runtime_identity=None, connect_seconds=30):
        self.directory = Path(directory)
        if self.directory.exists():
            raise FileExistsError(f'{self.directory}: preserve prior evidence, choose a new trial name')
        self.movie_bytes = Path(movie).read_bytes()
        self.codes = list(codes)
        self.runtime = runtime(runtime_identity)
        self.iso = iso()
        self.connect_seconds = connect_seconds
        self.process = self.rsp = self.observer = None

    def __enter__(self):
        user = self.directory / 'User'
        (user / 'Config').mkdir(parents=True)
        (user / 'GameSettings').mkdir()
        self.port = _free_port()
        (user / 'Config/Dolphin.ini').write_text(dolphin_ini(self.port))
        (user / 'GameSettings/GALE01.ini').write_text(game_settings(self.codes))
        # Dolphin rewrites its settings while it runs; keep them as generated.
        shutil.copytree(user / 'Config', self.directory / 'initial-config')
        shutil.copytree(user / 'GameSettings', self.directory / 'initial-game-settings')
        movie = self.directory / 'input.dtm'
        movie.write_bytes(self.movie_bytes)
        self.log = open(self.directory / 'dolphin.log', 'wb')
        self.command = [str(self.runtime['executable']), '-p', 'headless', '-u', str(user),
                        '-e', str(self.iso), '-m', str(movie)]
        self.process = subprocess.Popen(self.command, cwd=self.directory, stdout=self.log,
                                        stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                        preexec_fn=_die_with_parent)
        deadline = time.monotonic() + self.connect_seconds
        while True:
            try:
                sock = socket.create_connection(('127.0.0.1', self.port), timeout=1)
                break
            except OSError:
                if self.process.poll() is not None or time.monotonic() > deadline:
                    self.close()
                    raise RuntimeError('no GDB stub connection')
                time.sleep(0.05)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(None)
        self.rsp = Rsp(sock)
        self.initial_stop = self.rsp.request('?', timeout=30)
        self.initial_pc = self.rsp.pc()
        time.sleep(SETTLE_SECONDS)
        self.observer = MovieObserver(self.process.pid, self.movie_bytes)
        return self

    def close(self):
        if self.observer:
            self.observer.close()
        if self.rsp:
            self.rsp.sock.close()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if getattr(self, 'log', None):
            self.log.close()

    def __exit__(self, *_):
        self.close()

    def identity(self):
        return dict(runtime=self.runtime['identity'], runtime_manifest_sha256=self.runtime['manifest_sha256'],
                    iso_sha256=ISO_SHA256, movie_sha256=hashlib.sha256(self.movie_bytes).hexdigest(),
                    gecko=[{'name': name, 'lines': body} for name, body in self.codes],
                    command=self.command)
