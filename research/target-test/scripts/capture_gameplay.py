#!/usr/bin/env python3
"""Capture a per-tick gameplay reference on the Linux runtime (dtm-gameplay-linux-v4).

Breakpoints at the scene tick, controller production and consumption, each
checked against its expected instruction, record the per-tick observations a
case is built from (dtm_reference.py), for a btt.capture-request.v4 (a
generated boot movie plus gecko codes). It stops at the first original outcome
or at the request's tick budget.

  capture_gameplay.py --request local/phase3/<name>/capture-request.json --trial <name>-reference-01

The trial lands in local/captures/<trial>/ with the executed sources beside the
result (result.json.gz), whose hashes the result records.
"""
from __future__ import annotations

import argparse
import datetime
import gzip
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dolphin_linux as dl  # noqa: E402

RUNNER_VERSION = 'dtm-gameplay-linux-v4'
EXECUTED = ('capture_gameplay.py', 'dolphin_linux.py', 'boot_movie.py')
ARENA_END = 0x817FFFFC   # last word of GameCube MEM1 the runner accepts as a pointer

# Original instruction words at every stop, so a different image or a moved
# breakpoint fails instead of observing the wrong place.
BOOT = (0x8015FFA8, 0x4BEC83E5)          # after the boot seed store
COURSE_SETUP = (0x801B6428, 0x7C0802A6)  # gm_801B6428 entry
FIGHTER_SPAWN = 0x8016E2BC
TICK_START = (0x801A4DE8, 0x4BE74AF9)
CONSUME = (0x80377538, 0x881E0003)       # raw queue entry selected
CONSUMED = (0x80377584, 0x3B7E0028)
MASTER_READY = (0x801A4DEC, 0x800D9368)
TICK_END = (0x801A4FF0, 0x481D924D)
PRODUCE = (0x80376A28, 0x2C1E0000)       # raw sample produced into the queue


class Rejected(RuntimeError):
    pass


def check(ok, message):
    if not ok:
        raise Rejected(message)


def checked_address(value, size):
    check(value % 4 == 0 and 0x80000000 <= value and value + size <= ARENA_END + 4, 'pointer out of bounds')
    return value


class Runner:
    def __init__(self, trial, request):
        self.trial, self.g, self.request = trial, trial.rsp, request
        self.productions = []
        self.observe_production = False
        self.sequence = 0

    def mem(self, address, length):
        return self.g.memory(address, length).hex()

    def word(self, address):
        return self.g.word(address)

    def movie(self):
        state = self.trial.observer.observe()
        check(state['read_only'] == 1 and state['play_mode'] == 2, 'movie exhausted or playback not read-only')
        return state

    def rng(self):
        pointer = checked_address(self.word(0x804D5F94), 4)
        return self.mem(pointer, 4)

    def stop_at(self, stop):
        address, code = stop
        check(self.g.pc() == address and self.word(address) == code, f'wrong breakpoint/code at {address:08x}')

    def progress(self, stage, detail=''):
        print(f'{datetime.datetime.now():%H:%M:%S} {stage} {detail}', file=sys.stderr, flush=True)

    def move(self, old, new, timeout):
        """Continue from breakpoint `old` to `new`, recording each raw production
        the game makes on the way when production observation is on."""
        self.g.breakpoint(new)
        self.g.breakpoint(old, on=False)
        self.g.resume(timeout)
        while self.observe_production and self.g.pc() == PRODUCE[0]:
            self.stop_at(PRODUCE)
            stack = self.g.register(1)
            self.sequence += 1
            self.productions.append({'sequence': self.sequence, 'movie': self.movie(),
                                     'raw': self.mem(stack + 44, 48), 'pad_lib': self.mem(0x804C1F78, 52),
                                     'origin': self.mem(0x804A89B0, 48)})
            self.g.breakpoint(PRODUCE[0], on=False)
            check(self.g.request('s').startswith('T05'), 'unexpected producer single-step reply')
            self.g.breakpoint(PRODUCE[0])
            self.g.resume(timeout)

    def gameplay(self):
        player = self.g.memory(0x80453080, 16)
        row = {'player': player.hex(), 'stage': self.word(0x8049E750), 'targets': self.mem(0x8049ED9A, 4),
               'match': self.mem(0x8046B6A0, 48), 'rng': int(self.rng(), 16), 'counters': self.mem(0x80479D58, 12)}
        row['ibg_instruction'] = self.word(0x8016B074)
        check(row['ibg_instruction'] == (0x38600000 if self.request.get('ibg') else 0x38600001),
              'unexpected IBG instruction at gameplay start')
        row['cstick_instruction'] = self.word(0x8016B480)
        check(row['cstick_instruction'] == (0x60000000 if self.request.get('cstick') else 0x48000008),
              'unexpected C-stick instruction at gameplay start')
        row['ckind'] = int.from_bytes(player[4:8], 'big')
        check(player[0:4] == b'\0\0\0\2' and row['targets'] == '000a000a', 'wrong human player/initial target counts')
        row['targets_initial'] = row['targets_remaining'] = 10
        check(player[12] == 0, 'unexpected transformed fighter')
        gobj = checked_address(self.word(0x80453130), 56)
        row['gobj_pointer'] = f'{gobj:08x}'
        gobj_bytes = self.g.memory(gobj, 56)
        row['gobj'] = gobj_bytes.hex()
        fighter = checked_address(int.from_bytes(gobj_bytes[44:48], 'big'), 9196)
        row['fighter_pointer'] = f'{fighter:08x}'
        header = self.g.memory(fighter, 16)
        row['fighter_header'] = header.hex()
        check(header[0:4] == gobj.to_bytes(4, 'big') and header[12] == 0, 'wrong fighter backlink/player')
        row['ftkind'] = int.from_bytes(header[4:8], 'big')
        row['position'] = self.mem(fighter + 176, 12)
        row['action'] = self.mem(fighter + 16, 4)
        row['costume'] = self.g.memory(fighter + 1561, 1)[0]
        row['controller'] = self.mem(fighter + 1562, 1)
        check(row['controller'] == '00', 'wrong fighter controller')
        return row

    def core(self):
        fighter = checked_address(self.word(self.word(0x80453130) + 44), 9196)
        m = lambda offset, size: self.mem(fighter + offset, size)
        return {'stage': self.mem(0x8049E750, 4), 'targets': self.mem(0x8049ED9A, 4), 'match': self.mem(0x8046B6A0, 48),
                'fighter': {'kind': m(4, 4), 'action': m(16, 4), 'position': m(176, 12), 'velocity': m(128, 12),
                            'animation': m(2196, 4)},
                'control': {'flags': m(8728, 16), 'input': m(1568, 80)},
                'collision': m(0x6F0, 0x1A0), 'stock': self.mem(0x8045310E, 1),
                'state': {'facing': m(0x2C, 4), 'air': m(0xE0, 16), 'frame_speed': m(0x89C, 4),
                          'percent': m(0x1830, 4), 'hitlag_frames': m(0x195C, 4), 'jumps': m(0x1968, 2),
                          'command_vars': m(0x2200, 16), 'damage_protection': m(0x198C, 8)}}

    def entities(self):
        table = checked_address(self.word(0x804D782C), 40)
        current = self.word(table + 36)
        slots = self.g.memory(0x8049EC64, 84)
        items, seen = [], set()
        while current:
            check(current not in seen and len(items) < 256, 'cyclic or oversized item list')
            seen.add(current)
            gobj = self.g.memory(checked_address(current, 56), 56)
            check(gobj[0:3] == b'\x00\x06\x09' and gobj[7] == 6, 'unexpected item GObj type')
            item = checked_address(int.from_bytes(gobj[44:48], 'big'), 4044)
            header = self.g.memory(item, 88)
            check(int.from_bytes(header[4:8], 'big') == current, 'item entity backlink mismatch')
            row = {'header': header.hex()}
            if int.from_bytes(header[16:20], 'big') == 0xD1:
                joint = self.g.memory(item + 3540, 4)
                slot = next((199 + j for j in range(21) if slots[4 * j:4 * j + 4] == joint), None)
                check(slot is not None, 'target has no stable stage slot')
                row['target_slot'] = slot
            items.append(row)
            current = int.from_bytes(gobj[8:12], 'big')
        return items

    def run(self, result, budget, expected, timeout):
        g = self.g
        g.run_to(BOOT[0], timeout=timeout, code=BOOT[1])
        result['rng_initial'] = int(self.rng(), 16)
        result['movie_observer_address'] = f'{self.trial.observer.locate():x}'
        result['movie_at_boot'] = self.movie()
        self.progress('boot', f"seed {result['rng_initial']:08x}")
        self.move(BOOT[0], COURSE_SETUP[0], timeout)
        self.stop_at(COURSE_SETUP)
        result['before_course_setup'] = {'rng': self.rng(), 'movie': self.movie(), 'route': self.mem(0x80479D30, 6)}
        result['raw_productions'] = self.productions
        self.observe_production = True
        g.breakpoint(PRODUCE[0])
        self.move(COURSE_SETUP[0], FIGHTER_SPAWN, timeout)
        result['before_fighter_spawn'] = {'rng': self.rng(), 'movie': self.movie()}
        self.progress('course setup', f"seed {result['before_course_setup']['rng']}")
        self.move(FIGHTER_SPAWN, TICK_START[0], timeout)
        self.stop_at(TICK_START)
        result['gameplay'] = setup = self.gameplay()
        result['startup'] = {'rng': self.rng(), 'movie': self.movie(), 'pad_lib': self.mem(0x804C1F78, 52),
                             'master': self.mem(0x804C1FAC, 272), 'copy': self.mem(0x804C20BC, 272),
                             'game': self.mem(0x804C21CC, 272), 'origin': self.mem(0x804A89B0, 48),
                             'serial_mode_spec': self.mem(0x804D5C40, 8)}
        check((setup['ckind'], setup['ftkind'], setup['stage'], setup['costume']) ==
              (expected['selection'], expected['fighter'], expected['stage'], expected['costume']),
              'unexpected fighter/course/costume setup')
        rows = result['samples'] = []
        for tick in range(1, budget + 1):
            row = {'tick': tick, 'before': self.mem(0x80479D58, 12), 'movie_before': self.movie()}
            self.move(TICK_START[0], CONSUME[0], timeout)
            self.stop_at(CONSUME)
            lib = self.g.memory(0x804C1F78, 52)
            slots, read, queued = lib[0], lib[1], lib[3]
            pointer = int.from_bytes(lib[8:12], 'big')
            check(slots and read < slots and 1 <= queued <= slots and 0x80000000 <= pointer
                  and pointer + 48 * slots <= ARENA_END + 4, 'invalid input queue')
            selected = pointer + 48 * read
            self.sequence += 1
            row.update(consumption_sequence=self.sequence, pad_lib=lib.hex(), raw=self.mem(selected, 48),
                       movie_consumption=self.movie(), origin=self.mem(0x804A89B0, 48))
            self.move(CONSUME[0], CONSUMED[0], timeout)
            self.stop_at(CONSUMED)
            check(g.register(25) == selected, 'selected raw queue entry differs')
            self.move(CONSUMED[0], MASTER_READY[0], timeout)
            self.stop_at(MASTER_READY)
            row['master'] = self.mem(0x804C1FAC, 272)
            self.move(MASTER_READY[0], TICK_END[0], timeout)
            self.stop_at(TICK_END)
            row['finish'] = self.mem(0x80479D58, 12)
            row['rng'] = self.rng()
            row['gameplay'] = self.core()
            row['entities'] = self.entities()
            row['game'] = self.mem(0x804C21CC, 272)
            row['copy'] = self.mem(0x804C20BC, 272)
            row['movie_after'] = self.movie()
            rows.append(row)
            if tick % 60 == 0 or tick <= 2:
                self.progress('tick', tick)
            outcome = int(row['gameplay']['match'][16:18], 16)
            if outcome:
                result['terminal_tick'], result['terminal_outcome'] = tick, outcome
                break
            if tick < budget:
                self.move(TICK_END[0], TICK_START[0], timeout)
        result['endpoint'] = 'terminal' if 'terminal_tick' in result else 'bounded'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--request', type=Path, required=True)
    parser.add_argument('--trial', required=True, help='fresh trial name: lowercase, digits, hyphens')
    parser.add_argument('--timeout', type=int, default=120, help='seconds allowed between two stops')
    args = parser.parse_args()
    result_path = capture(args.request, args.trial, args.timeout)
    result = json.loads(gzip.decompress(result_path.read_bytes()))
    print(json.dumps({k: result.get(k) for k in ('status', 'error', 'endpoint', 'terminal_tick', 'terminal_outcome')}
                     | {'ticks': len(result.get('samples', [])), 'result': str(result_path)}, indent=2))
    return 0 if result['status'] == 'observed' else 2


def capture(request_path, trial_name, timeout=120):
    if not trial_name.replace('-', '').isalnum() or trial_name != trial_name.lower():
        raise ValueError('trial names are lowercase letters, digits and hyphens')
    request_path = Path(request_path).resolve()
    request_bytes = request_path.read_bytes()
    request = json.loads(request_bytes)
    if request.get('schema') != 'btt.capture-request.v4':
        raise ValueError('the Linux runner captures btt.capture-request.v4 requests')
    root = dl.LOCAL / 'captures' / trial_name
    movie_path = dl.ROOT / next(a['path'] for a in request['artifacts'] if a['role'] == 'movie')
    codes = [(code['name'], code['lines']) for code in request['gecko']]
    endpoint = request['endpoint']
    budget = min(request['limits']['max_ticks'], endpoint['tick'] if endpoint['kind'] == 'bounded' else 10**9)
    result = {'status': 'running', 'schema_version': 2, 'runner_version': RUNNER_VERSION, 'platform': 'linux',
              'capture_request_sha256': hashlib.sha256(request_bytes).hexdigest(), 'tick_budget': budget,
              'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    trial = dl.Trial(root, movie_path, codes, request['runtime']['identity'])
    with trial:
        movie = trial.movie_bytes
        executed = {}
        for name in EXECUTED:
            data = (HERE / name).read_bytes()
            (root / f'executed-{name}').write_bytes(data)
            executed[f'executed-{name}'] = hashlib.sha256(data).hexdigest()
        (root / 'capture-request.json').write_bytes(request_bytes)
        result.update(trial.identity(), executed=executed, movie_sha256=hashlib.sha256(movie).hexdigest(),
                      recording_start_time=int.from_bytes(movie[129:137], 'little'),
                      game_md5=movie[113:129].hex(), embedded_configuration=movie[137:169].hex(),
                      force_stage=request.get('force_stage'), initial_pc=f'{trial.initial_pc:08x}',
                      initial_stop=trial.initial_stop)
        if result['game_md5'] != request['movie']['game_md5']:
            raise ValueError('movie and request disagree on the game image')
        runner = Runner(trial, request)
        try:
            runner.run(result, budget, request['expected_setup'], timeout)
            result['status'] = 'observed'
        except (Rejected, dl.RspError, RuntimeError, OSError) as error:
            result.update(status='rejected', error=f'{type(error).__name__}: {error}')
    after = dl.runtime(request['runtime']['identity'])
    result['stable_installation_unchanged'] = after['manifest_sha256'] == trial.runtime['manifest_sha256']
    result['runtime_closed'] = trial.process.poll() is not None
    if not result['stable_installation_unchanged'] and result['status'] == 'observed':
        result.update(status='rejected', error='runtime installation changed during the trial')
    result['finished_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    path = root / 'result.json.gz'
    path.write_bytes(gzip.compress((json.dumps(result) + '\n').encode(), compresslevel=6, mtime=0))
    return path


if __name__ == '__main__':
    sys.exit(main())
