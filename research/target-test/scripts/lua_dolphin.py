"""Isolated TASLabz execution and observations for Lua exports.

This runtime has its own evidence identity. Nothing here registers canonical
native/Dolphin qualifications or changes the existing capture runtime.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import time

import dolphin_linux as dl
import capture_gameplay as cg

ROOT = dl.ROOT
RUNTIMES = dl.LOCAL / 'lua-dolphin'


def runtime(identity=None):
    pointer = RUNTIMES / 'current.json'
    if identity is None and not pointer.is_file():
        raise ValueError('Lua runtime missing: run scripts/linux-host/build_lua_dolphin.py')
    identity = identity or json.loads(pointer.read_text())['identity']
    if len(identity) != 64 or any(c not in '0123456789abcdef' for c in identity):
        raise ValueError('invalid Lua runtime identity')
    folder = RUNTIMES / identity
    manifest = json.loads((folder / 'manifest.json').read_text())
    import hashlib
    identity_fields = {k: v for k, v in manifest.items() if k != 'identity'}
    if hashlib.sha256(json.dumps(identity_fields, sort_keys=True).encode()).hexdigest() != identity:
        raise ValueError('Lua runtime manifest changed')
    for name, expected in manifest['files'].items():
        path = (folder / name).resolve()
        if not path.is_relative_to(folder.resolve()) or dl.sha256(path) != expected:
            raise ValueError(f'Lua runtime file changed: {name}')
    return folder, manifest


def symbols(executable):
    found = {}
    for line in subprocess.check_output(['nm', '-C', str(executable)], text=True).splitlines():
        parts = line.split(maxsplit=2)
        if len(parts) == 3 and parts[2] in ('Movie::s_currentByte', 'Movie::s_playMode',
                'Movie::s_bReadOnly', 'Movie::g_currentFrame', 'Movie::g_currentInputCount',
                'Movie::tmpInput', 'Memory::m_pRAM'):
            found[parts[2]] = int(parts[0], 16)
    if len(found) != 7:
        raise ValueError('Lua runtime lacks the expected observation symbols')
    return found


class Observer:
    def __init__(self, process, executable):
        self.mem = open(f'/proc/{process.pid}/mem', 'rb', buffering=0)
        self.symbols = symbols(executable)
        # The pinned build is non-PIE; fail rather than reading arbitrary memory
        # if a host toolchain silently changes its executable layout.
        maps = Path(f'/proc/{process.pid}/maps').read_text().splitlines()
        if not any(line.startswith('00400000-') and str(executable) in line for line in maps):
            raise ValueError('Lua runtime observer requires its non-PIE executable')

    def value(self, name, size=8):
        return int.from_bytes(os.pread(self.mem.fileno(), size, self.symbols[name]), 'little')

    def observe(self):
        return dict(payload_byte=self.value('Movie::s_currentByte'),
                    vi_frame=self.value('Movie::g_currentFrame'),
                    input_count=self.value('Movie::g_currentInputCount'),
                    play_mode=self.value('Movie::s_playMode', 4),
                    read_only=self.value('Movie::s_bReadOnly', 1))

    def locate(self):
        return self.symbols['Movie::s_currentByte']

    def payload(self):
        size = self.value('Movie::s_currentByte')
        if not 0 <= size <= 4_000_000 or size % 8:
            raise ValueError('invalid Lua movie size')
        data = bytearray(os.pread(self.mem.fileno(), size, self.value('Movie::tmpInput')))
        if len(data) != size:
            raise ValueError('truncated Lua movie')
        for i in range(0, size, 8):
            data[i + 1] |= 0x40
        return bytes(data)

    def close(self):
        self.mem.close()


def movie_header(original, records):
    header = bytearray(original[:256])
    header[81:97] = b'OGL'.ljust(16, b'\0')
    header[143] = 1  # JIT; the observation patch connects its existing breakpoints.
    header[149:151] = b'\0\0'  # This revision stores UseXFB/UseRealXFB here.
    struct.pack_into('<Q', header, 21, records)
    struct.pack_into('<Q', header, 13, records // 8)
    struct.pack_into('<Q', header, 237, 486_000_000 * max(60, records // 120))
    return bytes(header)


class Trial:
    def __init__(self, directory, movie, codes, script, continue_recording=False, files=None, identity=None):
        self.directory = Path(directory)
        self.movie_bytes = movie
        self.codes = codes
        self.script = script
        self.continue_recording = continue_recording
        self.files = files or {}
        self.identity = identity
        self.process = self.rsp = self.observer = self.log = None

    def __enter__(self):
        try:
            installed, manifest = runtime(self.identity)
            self.manifest = manifest
            self.directory.mkdir(parents=True, exist_ok=False)
            executable = self.directory / 'dolphin-emu-nogui'
            os.link(installed / 'dolphin-emu-nogui', executable)
            shutil.copytree(installed / 'Sys', self.directory / 'Sys')
            scripts = self.directory / 'Sys/Scripts'
            scripts.mkdir(exist_ok=True)
            (scripts / 'inputfiles').mkdir()
            (scripts / '_export.lua').write_text(self.script)
            for name in ('Melee_core.lua', 'input_runner.lua'):
                shutil.copy2(installed / 'upstream/lua' / name, scripts / name)
            shutil.copy2(installed / 'upstream/Sys/Scripts/input_saver.lua', scripts)
            for name, content in self.files.items():
                path = self.directory / name
                if not path.resolve().is_relative_to(self.directory.resolve()):
                    raise ValueError('trial file is outside its directory')
                path.write_bytes(content if isinstance(content, bytes) else content.encode())
            user = self.directory / 'User'
            (user / 'Config').mkdir(parents=True)
            (user / 'GameSettings').mkdir()
            port = dl._free_port()
            ini = dl.dolphin_ini(port).replace('GFXBackend = Null', 'GFXBackend = OGL')
            # Four ports keep DTM polling unambiguous; only port 1 is a player.
            for n in range(1, 4):
                ini = ini.replace(f'SIDevice{n} = 0', f'SIDevice{n} = 6')
            (user / 'Config/Dolphin.ini').write_text(ini)
            (user / 'GameSettings/GALE01.ini').write_text(dl.game_settings(self.codes))
            shutil.copytree(user, self.directory / 'initial-user')
            movie = self.directory / 'input.dtm'
            movie.write_bytes(self.movie_bytes)
            env = dict(os.environ, BTT_USER=str(user), BTT_MOVIE=str(movie),
                       EGL_PLATFORM='surfaceless', LIBGL_ALWAYS_SOFTWARE='1', LP_NUM_THREADS='2')
            env.pop('BTT_CONTINUE', None)
            if self.continue_recording:
                env['BTT_CONTINUE'] = '1'
            self.log = (self.directory / 'dolphin.log').open('wb')
            self.process = subprocess.Popen([str(executable), '-e', str(dl.iso())],
                cwd=self.directory, env=env, stdin=subprocess.DEVNULL, stdout=self.log,
                stderr=subprocess.STDOUT, preexec_fn=dl._die_with_parent)
            deadline = time.monotonic() + 30
            while True:
                try:
                    sock = socket.create_connection(('127.0.0.1', port), timeout=1)
                    break
                except OSError:
                    if self.process.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError('Lua Dolphin failed to start; see dolphin.log')
                    time.sleep(.05)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.rsp = dl.Rsp(sock)
            initial = self.rsp.receive(timeout=30)
            if not initial.startswith('T05'):
                raise RuntimeError('unexpected Lua Dolphin initial debugger reply')
            self.observer = Observer(self.process, executable)
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.observer:
            self.observer.close()
        if self.rsp:
            self.rsp.sock.close()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self.log:
            self.log.close()

    def __exit__(self, *_):
        self.close()


class Runner(cg.Runner):
    def __init__(self, trial, request):
        super().__init__(trial, request)
        # Instrument all boundaries before JIT compilation. Enabling a new
        # breakpoint inside the block currently executing cannot rewrite it.
        for address in (cg.BOOT[0], cg.COURSE_SETUP[0], cg.FIGHTER_SPAWN,
                        cg.TICK_START[0], cg.CONSUME[0], cg.CONSUMED[0],
                        cg.MASTER_READY[0], cg.TICK_END[0], cg.PRODUCE[0]):
            self.g.breakpoint(address)
            self.g.breakpoint(address, on=False)

    def movie(self):
        return self.trial.observer.observe()

    def core(self):
        game = super().core()
        if self.request.get('input_saver'):
            count = self.word(0x804E6BF0)
            if not 1 <= count <= 4 * 10000:
                raise ValueError('invalid InputSaver buffer count')
            game['input_saver_count'] = count
            game['input_saver_last'] = self.mem(0x804E6BF4 + (count - 1) * 8, 8)
        return game

    def move(self, old, new, timeout):
        g = self.g
        g.breakpoint(new)
        g.breakpoint(old, on=False)
        g.resume(timeout)
        while self.observe_production and g.pc() == cg.PRODUCE[0]:
            self.stop_at(cg.PRODUCE)
            self.sequence += 1
            self.productions.append(dict(sequence=self.sequence, movie=self.movie(),
                raw=self.mem(g.register(1) + 44, 48), pad_lib=self.mem(0x804C1F78, 52),
                origin=self.mem(0x804A89B0, 48)))
            # JIT resumes after its breakpoint callback, executing this
            # instruction before the next visit. No single-step is needed.
            g.resume(timeout)

