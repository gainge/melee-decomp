#!/usr/bin/env python3
"""The search API (lab.py), the example strategies and the `btt` command, from fixed starts.

What is asked in columns is what is asked a state at a time; a search ends where it says, saved
states come back as they were, and a fighter put somewhere never gets into a route.

States looked at, kept and branched from again are those a cold run of their pads reaches;
beam breaks targets with routes that check; tweak shortens a registered run given with time
to lose; and `btt` says a wrong start in words, searches and exports."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent / 'strategies'))

import numpy as np

import beam
from lab import Lab
from lua_inputs import parse_table
import route as R
import tweak

START = 'mario@link'


def states(build, assets):
    with Lab(START, build=build, assets=assets, workers=2, slots=64) as lab:
        right, jump = lab.pad(stick=(80, 0)), lab.pad(('X',), stick=(80, 0))
        begin = lab.keep(lab.root, [[lab.neutral] * 123])[0]
        moves = [[right] * 9, [jump] * 3 + [right] * 9, [lab.neutral] * 5]
        seen = lab.look(begin, moves)
        kept = lab.keep(begin, moves)
        assert [s.fields for s in seen] == [s.fields for s in kept] == [s.fields for s in lab.look(begin, moves)]
        assert [s.tick for s in kept] == [132, 135, 128] and not seen[0].kept
        onward = lab.look(kept[1], [[right] * 7])[0]
        assert onward.pads == tuple([lab.neutral] * 123 + moves[1] + [right] * 7)
        cold = lab.look(lab.root, [onward.pads])[0]
        assert cold.fields == onward.fields
        result = lab.check(onward.pads)
        assert (result.ticks, result.remaining_targets) == (onward.tick, onward.targets)
        assert set(lab.distances(kept[0])) == set(range(10)) and len(lab.target_positions(130)) == 10
        lab.free(*kept)
        refuses(ValueError, lambda: lab.look(kept[0], [[right]]))
        refuses(MemoryError, lambda: lab.keep(begin, [[right]] * 65))


def refuses(error, wrong):
    try:
        wrong()
    except error:
        return
    raise AssertionError(f'{error.__name__} expected')


def questions(build, assets):
    with Lab(START, build=build, assets=assets, workers=2, slots=1024) as lab, tempfile.TemporaryDirectory() as folder:
        # The next pad after `begin` is the first that acts, and the timer has not started.
        assert lab.begin['input_disabled'] and not lab.look(lab.begin, [[lab.neutral]])[0]['input_disabled'] and not lab.begin.frames
        moves = lab.presses()[:12]
        two = lab.keep(lab.begin, [[lab.neutral] * 3, [lab.pad(stick=(80, 0))] * 9])
        ends = lab.ask(two, moves)
        single = [state for asked in lab.look_all([(state, moves) for state in two]) for state in asked]
        assert [ends.state(i).fields for i in range(len(ends))] == [state.fields for state in single]
        assert (ends.x == [state.x for state in single]).all() and (ends.standing == [state.standing for state in single]).all()
        some = [20, 3]
        kept = lab.take(ends, some)
        assert [state.fields for state in kept] == [single[i].fields for i in some] and all(state.kept for state in kept)
        on = lab.follow(ends[some], [lab.neutral] * 5)
        assert [on.state(i).fields for i in range(2)] == [lab.look(state, [[lab.neutral] * 5])[0].fields for state in kept]

        # A route's targets, asked for by number: from before the registered run's third break, that break.
        pads = tuple(lab.start.recorded.pads)
        states = lab.trace(pads)
        assert states[-1].won and states[-1].over and states[-1].pads == pads
        third = next(state for state in states if state.targets == 7)
        goal = min(third.broken - states[third.tick - 2].broken)
        near = lab.play(pads[:third.tick - 12])
        found = lab.reach(near, goal, width=40, ticks=60)
        assert found and all(goal in state.broken and state.kept for state in found) and found[0].tick <= third.tick + 8, found
        cold = lab.look(lab.root, [found[0].pads])[0]
        assert cold.fields == found[0].fields
        held = len(lab._arena._free)
        nowhere = lab.reach(near, done=lambda e: e.y > 1e6, toward=lambda e: -e.y, width=10, ticks=20)
        assert not nowhere and nowhere.why and nowhere.nearest and len(lab._arena._free) == held

        # Over ground it can land, and out past the edge of everything it cannot.
        west, low = (min(min(line[i], line[i + 2]) for line in lab.lines()) for i in (0, 1))
        assert lab.short(near)[0] == 0 and lab.short(lab.place(west - 40, low - 20))[0] > 0
        ends = lab.ask(near, lab.presses())
        rows = lab.way(goal, 3, each=True)(ends)
        assert rows.shape == (3, len(ends)) and np.array_equal(rows[0], lab.way(goal, 3)(ends))
        picked = lab.pick(ends, lab.way(goal, 3, each=True), 8)
        assert len(picked) == 8 == len(set(picked.tolist())) and ends[picked].alive.all()
        # Starts at different ticks, one where the search comes to by itself, and a cost to each of two goals.
        spread = [near, *lab.keep(near, [[lab.neutral] * ticks for ticks in (3, 4)])]
        assert lab.reach(spread, [goal, 3], width=30, ticks=12).asked
        # Short of time or room it gives what it has and says so.
        assert 'seconds' in lab.reach(near, done=lambda e: e.y > 1e6, seconds=0).why
        # What a limit stopped can be gone on from; what plans have in common is searched once.
        stopped = lab.reach(near, done=lambda e: e.y > 1e6, ticks=8)
        assert not stopped and stopped.front and lab.again(stopped.front[:2])[0].kept
        legs = []
        ranked = lab.compare(near, [[goal, (1e5, 1e5)], [goal]], told=lambda *leg: legs.append(leg), width=20, ticks=60)
        assert [bool(ends) for _, ends in ranked] == [True, False] and ranked[1][1].why.startswith('leg 2 of 2') and len(legs) == 2
        # The rest of a route from a state of its own way is that route.
        whole = lab.start.recorded.pads if lab.start.recorded else None
        if whole:
            again = lab.graft(lab.play(whole[:200]), whole)
            assert again and lab.check(again[0].pads).ticks <= lab.check(whole).ticks
            assert list(lab.breaks(whole).values()) == sorted(lab.breaks(whole).values())
        # Asked only what matters, a state answers what it answers when asked everything.
        moves = [tuple(move) for move in lab.presses()]
        dodge = lab.keep(near, [[lab.pad(('L',), triggers=(140, 0))] + [lab.neutral] * 6])[0]
        for _ in range(8):
            some = lab.ask(dodge, moves, lab.matters(moves))
        every, columns = lab.ask(dodge, moves), ('x', 'y', 'vx', 'vy', 'motion_id', 'broken_targets', 'jumps_used')
        assert len(some) < len(every) and all(set(some[name].tolist()) == set(every[name].tolist()) for name in columns)
        # The same ends, no later and with no less broken.
        ends = lab.reach(near, goal, width=30, ticks=60)
        if ends:
            shorter = lab.trim(ends, near, rounds=4, tries=20)
            assert shorter[0].tick <= ends[0].tick and all(goal in end.broken for end in shorter)
        # The way round: the least it adds up to, held to an order that it keeps to.
        table = {at: {to: 10 if to == (at + 1 if at is not None else 0) else 100 for to in range(10) if to != at} for at in [None, *range(10)]}
        assert lab.orders(1, table) == [(100, tuple(range(10)))] and lab.orders(1, table, first=(3,), last=(0,))[0][1][::9] == (3, 0)
        tour = lab.tour(range(10), table)
        assert np.isfinite(tour(every)).all() and lab.tour(table and range(10), table, each=True)(every).shape == (11, len(every))
        path = lab.save(Path(folder) / 'found.json', found)
        assert [state.fields for state in lab.load(path)] == [state.fields for state in found]
        route = lab.write(Path(folder) / 'route.json', pads)
        # (The hash is of the process's own memory, and a trace is another process.)
        assert {**lab.load(route)[0].fields, 'hash': 0} == {**states[-1].fields, 'hash': 0}

        put = lab.place(0, 60)
        assert abs(put.x) < 1 and abs(put.y - 60) < 3
        assert lab.place(lab.root.x, lab.root.y + 5, stand=True).standing
        for wrong in (lambda: lab.check(put.pads), lambda: lab.save('never', put), lambda: lab.write('never', put)):
            refuses(ValueError, wrong)
        places = lab.where(goal, [lab.pad(('A',))], follow=8)
        x, y = lab.target_positions(130)[goal]
        assert places and all(np.hypot(px - x, py - y) < 40 for px, py, *_ in places)
        px, py, side, took = places[0]
        base = lab.play([lab.neutral] * 130)
        assert goal in lab.look(base, [[lab.put(px, py, side, lab.pad(('A',)))] + [lab.neutral] * (took - 1)])[0].broken
        assert lab.picture(Path(folder) / 'course.png', routes=[pads], places=places).read_bytes()[:4] == b'\x89PNG'
        assert any(one['strikes'] and one['vx'] > 0 for one in lab.flight(base, [lab.pad(('B',))] + [lab.neutral] * 30))
        assert lab.names[lab.look(put, [[lab.pad(('A',))] * 2])[0]['motion_id']] == 'AttackAirN'
        far = lab.distances(lab.begin)
        assert all(far[slot] == lab.distance(slot, [lab.begin.x], [lab.begin.y], lab.begin.tick)[0] for slot in far if far[slot])
    with Lab(START, build=build, assets=assets, workers=2, slots=64) as lab:
        assert 'not room' in lab.reach(lab.begin, 3, ticks=40).why


def joined(build, assets):
    with Lab(START, build=build, assets=assets, workers=2, slots=256) as lab:
        # A whole run with time lost in the middle, and the beginning of one that lost none: what is good of both.
        pads = tuple(lab.start.recorded.pads)
        late = pads[:240] + pads[240:241] * 4 + pads[240:]
        assert lab.check(late).ticks == len(pads) + 4
        assert lab.check(lab.whole(lab.splice(pads[:300], late))).ticks <= len(pads)
        refuses(ValueError, lambda: lab.splice(pads[:300], pads[:200]))
        # A route's end is where its time stands, whatever it is given with too many pads or one too few.
        assert lab.whole(pads + (lab.neutral,) * 5) == pads and lab.whole(pads[:200]) == pads[:200]
        # Every timing, or so many of them; and moves enough for several messages answered in order.
        right, jump = lab.pad(stick=(80, 0)), lab.pad(('X',))
        ways = lab.timings((right, range(1, 21)), (jump, 1), (lab.sticks(8), [3, 6]))
        assert len(ways) == 20 * 8 * 2 and len(lab.timings((right, range(1, 200)), (jump, range(1, 200)), most=500)) == 500
        many = [[right] * wait + [lab.neutral] * (100 - wait) for wait in range(100)] * 6
        ends = lab.ask(lab.begin, many)
        assert len(ends) == 600 and ends.x[:100].tolist() == ends.x[100:200].tolist() == lab.ask(lab.begin, many[:100]).x.tolist()
        # What hits says of a place holds there.
        found = lab.hits(targets=[3], step=16)
        x, y, side, move = next(places[0] for targets, places in found.items() if 3 in targets)
        base = lab.play([lab.neutral] * 130)
        press = lab.attacks()[move]
        assert 3 in lab.look(base, [[lab.put(x, y, side, press[0]), *press[1:], *[lab.neutral] * 30]])[0].broken
        nowhere = lab.reach([], 3)
        assert not nowhere and 'no states' in nowhere.why
        assert 'nothing came nearer' in lab.reach(lab.begin, done=lambda e: e.x > 9e9, toward=lambda e: e.x * 0, width=5, ticks=200, patience=40).why
        # A beginning that is sooner than a route, and one that is a little off it, made to go on to its end.
        sooner = lab.play(pads[:250])
        for ends in (lab.along(sooner, late, tries=20, width=12), lab.join(sooner, late, seconds=6)):
            assert ends and ends[0].won and lab.check(lab.whole(ends[0].pads)).ticks <= len(pads) + 4
        assert not lab.take(lab.ask(lab.begin, [[right]]), [])
        far = lab.evolve(lab.begin, [[right] * 5 + [lab.neutral] * 25], lambda e: -e.x, seconds=1, tries=200)
        assert far and far[0].x >= lab.look(lab.begin, [[right] * 5 + [lab.neutral] * 25])[0].x and len(far[0].pads) == far[0].tick
        rows = lab.slack(pads, most=1, width=20, holds=(4,), seconds=0.5)
        assert rows == sorted(rows, key=lambda row: -row[0]) and all(row[4][0].broken >= set(row[1]) for row in rows)
        away, end = lab.play([right] * 100), lab.play([lab.neutral] * 110)
        refuses(ValueError, lambda: lab.trim(end, away))


def sunk(build, assets):
    """Targets set in the ground have a place beside them that a leg can begin from."""
    for course, target in (('falco', 0), ('pichu', 1)):
        with Lab(f'mario@{course}', build=build, assets=assets, workers=1, slots=64) as lab:
            for slot, (x, y) in lab.target_positions(130).items():
                near = lab.beside(x, y)
                assert lab.place(*near).kept and np.hypot(near[0] - x, near[1] - y) < 16, (course, slot, near)
            assert np.isfinite(lab.distance(target, lab.root.x, lab.root.y + 6, 130)), (course, target)


def strategies(build, assets):
    with Lab(START, build=build, assets=assets, workers=2, slots=256) as lab:
        found = beam.search(lab, SimpleNamespace(width=60, hold=4), None)
        for wanted in (1, 2):
            assert lab.check(next(found)).remaining_targets == 10 - wanted
    with Lab(START, build=build, assets=assets, workers=2, slots=256) as lab:
        # Time to lose: one input of the registered run held four ticks longer, where it still clears the course.
        pads = tuple(lab.start.recorded.pads)
        slow = pads[:240] + pads[240:241] * 4 + pads[240:]
        before = lab.check(slow)
        assert not before.remaining_targets and before.ticks == len(pads) + 4
        after = lab.check(next(tweak.search(lab, SimpleNamespace(seed=0, batch=200), slow)))
        assert not after.remaining_targets and after.ticks < before.ticks


def command(build):
    environment = {**os.environ, 'BTT_BUILD': str(build)}

    def btt(*words):
        return subprocess.run([sys.executable, '-B', HERE / 'btt.py', *words], env=environment, capture_output=True, text=True)
    wrong = btt('replay', 'nobody@link')
    assert wrong.returncode == 1 and "no fighter 'nobody'" in wrong.stderr and 'Traceback' not in wrong.stderr
    shown = json.loads(btt('show', START, '--json').stdout)
    assert shown['end']['won'] and sum(len(leg['targets']) for leg in shown['legs']) == 10 and not shown['end']['left']
    assert json.loads(btt('replay', START, '--json').stdout)['match_frames'] == shown['end']['frames']
    assert json.loads(btt('fighter', START, '--json').stdout)['ground']['full hop']['rises'] > 20
    assert btt('python', '-c', 'from lab import Lab; print(Lab("mario@link").start.id)').stdout.strip() == R.open_start(START).id
    with tempfile.TemporaryDirectory() as folder:
        drawn = json.loads(btt('map', START, '--json', '--out', str(Path(folder) / 'map.png')).stdout)
        assert len(drawn['targets']) == 10 and drawn['floors'] and Path(drawn['picture']).is_file()
        run = next((R.ROOT / 'research/target-test/runs/mario/link-targets').glob('*.json'))
        start = R.open_start(START)
        assert R.load_route(run, start).origin_id == start.id
        done = btt('search', START, '--minutes', '0.3', '--workers', '2', '--output', folder, '--width', '40')
        assert not done.returncode, done.stdout + done.stderr
        report = json.loads((Path(folder) / 'report.json').read_text())
        assert report['settings']['width'] == '40' and report['found'] and report['moves']
        again = btt('replay', folder)
        assert (f"{10 - left} of 10 targets" if (left := report['final']['remaining_targets']) else 'cleared in') in again.stdout, again.stdout + again.stderr
        broken = Path(folder) / 'broken.py'
        broken.write_text('def search(lab, args, best):\n    yield [lab.neutral] * 130\n    raise ValueError("mine")\n')
        kept = Path(folder) / 'kept'
        done = btt('search', START, '--strategy', str(broken), '--output', str(kept))
        assert done.returncode == 1 and 'broken.py", line 3' in done.stderr and (kept / 'best.json').is_file(), done.stderr
        out = Path(folder) / 'run.lua'
        assert not btt('export', START, '--out', str(out)).returncode
        text = out.read_text()
        commands, before = parse_table(text)
        ticks = len(R.open_start(START).recorded.pads)
        assert 'NOT VERIFIED' in text and sum(row[1] for row in commands) == ticks - 84


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    args = parser.parse_args()
    build = args.executable.resolve().parent
    states(build, args.asset_root)
    questions(build, args.asset_root)
    joined(build, args.asset_root)
    sunk(build, args.asset_root)
    strategies(build, args.asset_root)
    command(build)
    print('lab: states, questions, strategies and the btt command hold')


if __name__ == '__main__':
    main()
