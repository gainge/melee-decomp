#!/usr/bin/env python3
"""The route arena's director: states kept as images in shared memory, branches
run by a pool of workers that undo each in place (route_arena.c).

A search's states are slots of the arena, not processes: any worker loads any
slot, runs what is asked from it and comes back, so the work of a tick is dealt
to whichever workers are free and nothing is forked while the search runs. The
replies are the route server's binary state records.
"""
import mmap
import os
import re
import selectors
import socket
import struct
import subprocess
import tempfile
from pathlib import Path

import route as R
import tidy

PAGE = 4096
ORIGIN = 0xFFFFFFFF
GIVES_BACK = hasattr(mmap, 'MADV_REMOVE')
MARK = struct.Struct('<II')
STOPS = ('complete', 'terminal', 'budget', 'timeout')
MESSAGE = 24 << 20                 # route_arena.c reads messages up to 32 MiB
SHARE = 20000          # ticks of moves from one state that go to one worker
PROGRAMS = 8192                    # programs kept packed at most
RETAIN = 4096                      # free slots left holding their pages at most (Arena.release)
GUIDE, FLOOR = 2, 32               # a batch: what is left / (GUIDE x workers), at least the whole / (FLOOR x workers)
KEYS = ('tick', 'terminal', 'outcome', 'remaining_targets', 'broken_targets', 'break_order', 'match_frames',
        'timer_seconds', 'timer_subframes', 'stock', 'rng_seed', 'motion_id', 'anim_frame', 'allow_interrupt',
        'ground_or_air', 'facing', 'jumps_used', 'percent', 'jumpsquat', 'on_platform', 'input_disabled', 'wall',
        'wall_jumps_used', 'can_wall_jump', 'items', 'own_items', 'flying', *R.STEER_KEYS, *R.HAND_KEYS)


def columns(names, layout):
    """The numpy layout of a struct format's record, a field to a name."""
    kinds = {'B': 'u1', 'I': '<u4', 'i': '<i4', 'Q': '<u8', 'd': '<f8'}
    codes = ''.join(code * int(count or 1) for count, code in re.findall(r'(\d*)([A-Za-z])', layout))
    return [(name, kinds[code]) for name, code in zip(names, codes, strict=True)]


RECORD = columns(('status', *KEYS, *R.LOOSE_KEYS, 'x', 'y', 'vx', 'vy', 'hash'), R.STATE_RECORD.format)


def state_of(fields):
    """The route server's state dict of one unpacked record (as route.decode_state)."""
    state = dict(zip(KEYS, fields[1:1 + len(KEYS)]))
    state['route_server'] = 'state'
    state['terminal'] = bool(state['terminal'])
    state['break_order'] = format(state['break_order'], 'x')
    *loose, x, y, vx, vy, word = fields[1 + len(KEYS):]
    state['loose'] = R.loose_of(loose)
    state['position'], state['velocity'], state['hash'] = [x, y], [vx, vy], format(word, '016x')
    return state


def shared_memory(size):
    """A descriptor of `size` bytes of memory that has no name and is gone with its last holder. Pages
    take room only once they are written."""
    if hasattr(os, 'memfd_create'):
        memory = os.memfd_create('btt-arena')
    else:
        import _posixshmem
        name = f'/btt-{os.getpid()}-{os.urandom(4).hex()}'
        memory = _posixshmem.shm_open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
        _posixshmem.shm_unlink(name)
    os.ftruncate(memory, size)
    return memory


class Park:
    """A kept state: a slot of the arena, until closed."""
    __slots__ = ('arena', 'slot', 'state', 'tick')

    def __init__(self, arena, slot, state):
        self.arena, self.slot, self.state, self.tick = arena, slot, state, state['tick']

    def close(self):
        if self.slot is not None:
            self.arena.release(self.slot)
            self.slot = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class Arena:
    """`workers` processes of the native executable sharing `slots` images of at most
    `slot_pages` pages each. Requests are (op, slot, items); see the methods."""

    def __init__(self, session, workers=None, slots=4096, slot_pages=1024, base_pages=1 << 15):
        self.session, self.origin = session, session.origin
        R.require(session.record, 'this build predates the state record: rebuild it (gate.py)')
        workers = workers or tidy.cores()
        head = self.head = -(-(8 + 4 * slot_pages) // PAGE) * PAGE
        self.slot_bytes, self.slots_at = head + slot_pages * PAGE, (1 + base_pages) * PAGE
        self._memory = shared_memory(self.slots_at + slots * self.slot_bytes)
        self._map = mmap.mmap(self._memory, self.slots_at + slots * self.slot_bytes)
        self._free, self._held = list(range(slots - 1, -1, -1)), 0     # the last `_held` of them hold pages
        self._programs = {}     # {id: (a program, its bytes in a request)}
        pairs = [socket.socketpair() for _ in range(workers)]
        self._sockets = [ours for ours, _ in pairs]
        theirs = [other.fileno() for _, other in pairs]
        origin = session.origin
        self._startup = Path(session._directory.name) / f'arena-{id(self)}.raw'
        self._startup.write_bytes(b'BTTRAW1\0' + struct.pack('>I', 0) + bytes.fromhex(origin.startup['pad_lib']) +
                                  b''.join(bytes.fromhex(origin.startup[k]) for k in ('master', 'copy', 'game')))
        command = session.command(self._startup, R.MAX_TICKS)
        command[3] = '--route-arena'
        # No restartable sequences: the kernel keeps their area in memory an image holds (route_arena.c).
        tunables = ':'.join(filter(None, [session.environment.get('GLIBC_TUNABLES'), 'glibc.pthread.rseq=0']))
        environment = dict(session.environment, GLIBC_TUNABLES=tunables,
                           BTT_ARENA_SHM=str(self._memory), BTT_ARENA_BASE_PAGES=str(base_pages),
                           BTT_ARENA_SLOTS=str(slots), BTT_ARENA_SLOT_PAGES=str(slot_pages),
                           BTT_ARENA_SOCKETS=','.join(map(str, theirs)))
        self._stderr = tempfile.TemporaryFile()
        self._child = subprocess.Popen(command, cwd=R.ROOT, env=environment, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=self._stderr, pass_fds=[self._memory, *theirs])
        for _, other in pairs:
            other.close()
        try:
            for ours in self._sockets:
                magic, self.pages = struct.unpack('<II', self._read(ours, 8))
                R.require(magic == 0x41545442, 'route arena hello expected')
        except BaseException:
            self.close()
            raise
        self.sent = self.items = 0

    def _read(self, connection, size):
        data = bytearray()
        while len(data) < size:
            try:
                part = connection.recv(size - len(data))
            except ConnectionResetError:    # the worker ended with a request unread
                part = b''
            if not part:
                self._stderr.seek(0)
                raise R.RouteExecutionError(self._child.poll() or -1, b'', self._stderr.read()[-4096:])
            data += part
        return data

    def release(self, slot):
        # A freed slot keeps its pages, and the slot freed last is the next one used: a search keeps some two
        # thousand states a tick and lets as many go, and pages given back are allocated and cleared again,
        # some five hundred a state, under one lock of the kernel's. Past RETAIN free slots, the one freed
        # longest ago gives its pages back.
        self._free.append(slot)
        self._held += 1
        if self._held > RETAIN:
            self._drop(self._free[-self._held])
            self._held -= 1

    def trim(self):
        """Every free slot's pages back to the system: what they hold is no use to a host short of memory."""
        for slot in self._free[len(self._free) - self._held:]:
            self._drop(slot)
        self._held = 0

    def _take(self):
        self._held = max(0, self._held - 1)
        return self._free.pop()

    def _drop(self, slot):
        # Only the pages it holds (its head says how many): the call's cost is in the range it is given.
        # macOS takes back no page of memory that processes share: there a slot's pages stay with the arena
        # until it closes, are written over by the slot's next state, and may be compressed meanwhile.
        if not GIVES_BACK:
            return
        at = self.slots_at + slot * self.slot_bytes
        held = self.head + struct.unpack_from('<I', self._map, at)[0] * PAGE
        self._map.madvise(mmap.MADV_REMOVE, at, min(self.slot_bytes, -(-held // PAGE) * PAGE))

    def _request(self, op, slot, items, packed_items):
        """One request's bytes and, per item, the slot it keeps into (or None)."""
        rows, payload, kept = self.origin.rows, bytearray(op + struct.pack('<II', slot, len(items))), []
        if op == b'B':
            # The same branches are mostly asked of every state of a frontier: packed once a call.
            body = packed_items.get(id(items))
            if body is None:
                body = packed_items[id(items)] = b''.join(struct.pack('<I', len(item)) + rows(item) for item in items)
            return payload + body, kept
        for item in items:
            if op == b'N':
                # A program asked for again is sent as it was packed: a search follows its states with a few
                # hundred programs of ninety steps each, some ten thousand times a tick, and packing them
                # anew was a fifth of its director's time. Held with its bytes, so its id stays its own.
                packed = self._programs.get(id(item))
                if packed is None:
                    body = bytearray(struct.pack('<III', len(item.steps), min(item.limit, R.MAX_TICKS),
                                                 int(item.abort_on_timeout) | (int(item.checkpoints) << 1)))
                    for step in item:
                        body += rows((step.pad,)) + struct.pack('<HHBxf', step.min, step.max, R.CONDITIONS[step.until], step.param)
                    packed = (item, bytes(body))
                    if len(self._programs) < PROGRAMS:
                        self._programs[id(item)] = packed
                payload += packed[1]
                continue
            if op == b'K':
                R.require(self._free, 'the route arena has no free slot')
                kept.append(self._take())
                payload += struct.pack('<I', kept[-1])
            payload += struct.pack('<I', len(item)) + rows(item)
        return payload, kept

    def _parse(self, op, count, kept, data, at):
        """One request's replies from `data` at `at`: per item (status, state or None[, stop, marks]), and where they end."""
        out, unpack, size = [], R.STATE_RECORD.unpack_from, R.STATE_RECORD.size
        for index in range(count):
            fields = unpack(data, at)
            at += size
            state = None if fields[0] else state_of(fields)
            if op == b'N':
                stop, marks = data[at], data[at + 1] | data[at + 2] << 8
                at += 3
                out.append((fields[0], state, STOPS[stop], [MARK.unpack_from(data, at + 8 * k) for k in range(marks)]))
                at += 8 * marks
            elif op == b'K':
                if state is None:
                    self.release(kept[index])
                    out.append((fields[0], None))
                else:
                    out.append((fields[0], Park(self, kept[index], state)))
            else:
                out.append((fields[0], state))
        return out, at

    @staticmethod
    def _records(op, count, kept, data, at):
        """As _parse for b'B' and b'K', the records left as they came: ((bytes, slots kept into), end)."""
        end = at + count * R.STATE_RECORD.size
        return (bytes(data[at:end]), kept), end

    def run(self, requests, records=False):
        """Each (op, slot, items) request's replies, in order. `op` is b'B' (items are pad sequences:
        (status, state) each), b'N' (items are route.Programs: (status, state, stop, marks) each, the
        marks being the (tick, targets broken) of the program's checkpoints) or b'K' (items are pad
        sequences, which may be empty: (status, Park) each) or b'S' (as b'B', each then stopped as the
        game stops itself, for tests). A status other than 0 comes with None:
        1 where the game stopped, 2 where the slot's run had already ended. `slot` is a Park's, or
        ORIGIN. Requests are dealt out a share at a time to whichever worker is free.
        With `records`, a b'B' or b'K' request is answered by (its replies' bytes, an item to a RECORD,
        the slots kept into), and a slot whose status is not 0 is the caller's to release."""
        parse = self._records if records else self._parse
        requests = list(requests)
        shares = [self._shares(op, items) for op, _, items in requests]
        if any(len(share) > 1 for share in shares):
            answers = iter(self.run([(op, slot, items[cut]) for (op, slot, items), share in zip(requests, shares) for cut in share], records))
            whole = []
            for share in shares:
                parts = [next(answers) for _ in share]
                whole.append(parts[0] if len(parts) == 1 else sum(parts, []) if not records else
                             (b''.join(data for data, _ in parts), [slot for _, kept in parts for slot in kept]))
            return whole
        out = [None] * len(requests)
        if not requests:
            return out
        packed = {}
        built = [self._request(op, slot, items, packed) for op, slot, items in requests]
        batches = self._batches([len(payload) for payload, _ in built], len(self._sockets))
        batch = next(batches, None)
        selector, idle, busy, replied = selectors.DefaultSelector(), list(self._sockets), {}, []
        try:
            while batch is not None or busy:
                while idle and batch is not None:
                    connection = idle.pop()
                    body = b''.join(built[index][0] for index in batch)
                    connection.sendall(struct.pack('<I', len(body)) + body)
                    busy[connection] = batch
                    selector.register(connection, selectors.EVENT_READ)
                    self.sent += 1
                    batch = next(batches, None)
                # A reply is read and its worker given the next share before anything is made of it:
                # the workers are many and the one process that reads them is what they would wait on.
                for key, _ in selector.select(0 if replied else None):
                    connection = key.fileobj
                    replied.append((busy.pop(connection), self._read(connection, struct.unpack('<I', self._read(connection, 4))[0])))
                    selector.unregister(connection)
                    idle.append(connection)
                if replied and not (idle and batch is not None):
                    self._replies(parse, requests, built, out, *replied.pop())
            for batch, data in replied:
                self._replies(parse, requests, built, out, batch, data)
        finally:
            selector.close()
        return out

    @staticmethod
    def _shares(op, items):
        """Slices of a request's items that are each a message's worth and no more: one for nearly all. A request is one
        worker's, so many long moves from one state would keep the rest waiting, and past MESSAGE end the worker."""
        if op not in (b'B', b'K') or len(items) < 2 or (ticks := sum(map(len, items))) <= SHARE:
            return [slice(None)]
        each = max(1, len(items) * SHARE // ticks)
        return [slice(at, at + each) for at in range(0, len(items), each)]

    @staticmethod
    def _batches(weight, workers):
        """The requests' indices in batches, each a share of the payload still to go. A settle's programs run
        from one tick to ninety, so a long batch dealt last keeps the call waiting while most workers stand
        idle: the last batches are made small, down to a floor (each batch is a message and a reply)."""
        index, left = 0, sum(weight)
        floor = max(1, left // (FLOOR * workers))
        while index < len(weight):
            share, batch, held = max(floor, left // (GUIDE * workers)), [], 0
            while index < len(weight) and not (batch and held + weight[index] > min(max(share, weight[index]), MESSAGE)):
                batch.append(index)
                held += weight[index]
                index += 1
            left -= held
            yield batch

    def _replies(self, parse, requests, built, out, batch, data):
        at = 0
        for index in batch:
            op, _, items = requests[index]
            out[index], at = parse(op, len(items), built[index][1], data, at)
            self.items += len(items)
        R.require(at == len(data), 'route arena reply length')

    def keep(self, pads=(), slot=ORIGIN):
        """The state `pads` on from a slot's (the origin's by default), kept: a Park."""
        (((status, park),),) = self.run([(b'K', slot, [tuple(pads)])])
        if status:
            self._stderr.seek(0)
            raise R.RouteExecutionError(status, b'', b'the game stopped on the way to a kept state\n' + self._stderr.read()[-2048:])
        return park

    def close(self):
        for connection in self._sockets:
            connection.close()
        if self._child.poll() is None:
            try:
                self._child.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self._child.kill()
        self._stderr.close()
        self._map.close()
        os.close(self._memory)
        self._startup.unlink(missing_ok=True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
