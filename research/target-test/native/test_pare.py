#!/usr/bin/env python3
"""pare: what may stand in a pad's place is plainer than it, plainest first; and Fox's recorded clear with
inputs that do nothing written over it comes back with fewer ticks of input and fewer changes of it than it was given, every
state of every tick as the recording's and the same finish. Skips the engine part without the
qualified Fox case."""
import argparse
import json
from pathlib import Path

import pare as P
import route as R
import sim as S


def check_plainer():
    record = lambda flags, stick: R.Pad(R.RECORD.pack(flags, 0, 0, *stick, 128, 128))
    neutral, jump, left = record(R.CONNECTED, (128, 128)), record(R.CONNECTED | R.BUTTONS['X'], (128, 128)), record(R.CONNECTED, (40, 128))
    both = record(R.CONNECTED | R.BUTTONS['X'], (40, 128))
    assert P.plainer(both, jump, neutral, neutral) == [neutral, jump, left], 'nothing, the pad before, the stick alone; the buttons alone is the pad before'
    assert P.plainer(both, neutral, neutral, neutral) == [neutral, left, jump]
    assert P.plainer(neutral, left, left, neutral) == [left], 'a tick of nothing between two of one hold may join them'
    assert P.plainer(neutral, left, jump, neutral) == [] and P.plainer(neutral, neutral, neutral, neutral) == [], 'and is else left alone'
    assert P.plainer(left, left, neutral, neutral) == [neutral]
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path, help="where the gate keeps this run's result")
    args = parser.parse_args()
    check_plainer()
    origin = R.completing_origin('fox')
    if origin is None:
        print('skip: qualified Fox case missing')
        return 0
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session:
        result = session.run(origin.recorded, full=False)
        assert result.stop_reason == 'completed'
        whole, neutral = list(origin.recorded.pads[:result.ticks]), origin.pad()
        with S.World(session, ticks=1, calibrate=False) as world:
            with world.root.keep() as walk:
                states = [P.seen(walk.step((pad,))) for pad in whole]
            # Noise: a button on ticks of nothing where the fighter cannot act and the recording stays as it was.
            noisy, press = list(whole), origin.pad(('B',))
            for tick in range(1, len(whole) - 1):
                if whole[tick] == neutral and states[tick]['motion_id'] == states[tick - 1]['motion_id'] and tick % 3 == 0:
                    with world.root.keep(noisy[:tick]) as branch:
                        if all(P.seen(branch.step((pad,))) == states[tick + ahead] for ahead, pad in enumerate([press] + noisy[tick + 1:])):
                            noisy[tick] = press
            added = sum(one != other for one, other in zip(noisy, whole))
            assert added > 5, 'the recording has ticks where a button does nothing'
            pared, replaced = P.pare(world, noisy, neutral)
            with world.root.keep() as walk:
                assert [P.seen(walk.step((pad,))) for pad in pared] == states, 'every state of every tick as it was'
        left = sum(pad == press for pad in pared)
        print(json.dumps({'added': added, 'replaced': replaced, 'left': left, 'changes': [P.changes(whole), P.changes(noisy), P.changes(pared)]}))
        assert left * 10 <= added, 'the inputs that did nothing are gone, all but a few'
        held = lambda pads: sum(pad != neutral for pad in pads)
        assert held(pared) <= held(whole) < held(noisy) and P.changes(pared) < P.changes(noisy), 'no tick holds what it did not, and fewer hold anything'
        again = session.run(R.Route(origin.id, pared), full=False)
        assert (again.stop_reason, again.ticks, again.match_frames) == ('completed', result.ticks, result.match_frames)
    report = {'passed': True, 'ticks': result.ticks, 'noise': added, 'replaced': replaced,
              'changes': [P.changes(whole), P.changes(noisy), P.changes(pared)]}
    if args.report:
        args.report.write_text(json.dumps(report))
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
