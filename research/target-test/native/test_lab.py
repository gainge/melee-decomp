#!/usr/bin/env python3
"""The search API (lab.py), the example strategies and the `btt` command, from fixed starts.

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
        for refused, wrong in ((ValueError, lambda: lab.look(kept[0], [[right]])),
                               (MemoryError, lambda: lab.keep(begin, [[right]] * 65))):
            try:
                wrong()
            except refused:
                continue
            raise AssertionError(f'{refused.__name__} expected')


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
    with tempfile.TemporaryDirectory() as folder:
        done = btt('search', START, '--minutes', '0.3', '--workers', '2', '--output', folder, '--width', '40')
        assert not done.returncode, done.stdout + done.stderr
        report = json.loads((Path(folder) / 'report.json').read_text())
        assert report['settings']['width'] == '40' and report['found'] and report['moves']
        again = btt('replay', folder)
        assert f"{10 - report['final']['remaining_targets']} of 10 targets" in again.stdout, again.stdout + again.stderr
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
    strategies(build, args.asset_root)
    command(build)
    print('lab: states, strategies and the btt command hold')


if __name__ == '__main__':
    main()
