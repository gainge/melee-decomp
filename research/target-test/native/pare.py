#!/usr/bin/env python3
"""Route paring: a route with the inputs that do nothing taken out.

A search writes whatever pad it tried on each tick, and most ticks of a route are spent in something the
pad cannot change: an attack's animation, a special's climb, a landing. More than half of a searched
route's input changes are such (419 of them on a 659-tick route of Yoshi's course, 196 once pared), and
they are what a person reading the route in the viewer, or setting it beside a player's inputs, has to
see past.

The walk visits the ticks in order and tries, for each, something plainer in its place: no input, the
tick before's input held on, the stick alone, the buttons alone (a tick of no input is left alone,
unless holding the tick before's through it joins two holds into one). The first of those that leaves every
later state of the route as it was is kept. "As it was" is everything a state reports of the fighter,
the targets, the clock and the random seed, and the further fields a capture row records (the route
server's detail: frame speed, hitlag, command variables and the like), on every tick to the route's end.
A Dolphin check of a pared route compares the rows of both captures tick for tick, and a field the state
leaves out can differ without anything after it differing: an L-cancel dropped on a landing spent in
hitlag changes only the frame speed. The engine's own hash of its state is not compared, since the
fighter keeps a few ticks of stick history that differ after any edit and show in nothing else. The
pared route takes the same ticks and breaks the same targets on the same ticks. It is a route of its
own (other inputs, another hash) and, like any, a prediction until its capture matches.

Nothing is made sooner here (trim.py does that), and a search along a pared route costs what one along
the route did: the gain is in reading it.
"""
import argparse
import json
from pathlib import Path

import route as R
import sim as S
import tidy
from dtm_intake import ROOT, require

SWEEPS = 4      # walks of the route at most
UNSEEN = ('hash', 'marks')      # of a state: the engine's hash of all of it, and what a search adds


def seen(state):
    return {key: value for key, value in state.items() if key not in UNSEEN}


def observe(snapshot, pad):
    """What paring compares of the tick a pad steps: the state as seen, and the detail beside it."""
    state = seen(snapshot.step((pad,)))
    state['detail'] = snapshot.detail()
    return state


def plainer(pad, before, after, neutral):
    """What a tick's pad may be replaced by, plainest first: nothing, the pad before held on, its stick
    alone, its buttons alone. A tick of nothing is as plain as a tick gets, and takes the pad before only
    where the pad after is the same: one hold in place of two. (A record is the buttons, the triggers,
    then the sticks.)"""
    if pad == neutral:
        return [before] if before == after != neutral else []
    stick, quiet = R.Pad(neutral.record[:4] + pad.record[4:]), R.Pad(pad.record[:6] + neutral.record[6:])
    alone = R.Pad(neutral.record[:4] + pad.record[4:6] + neutral.record[6:])
    buttons = R.Pad(pad.record[:4] + neutral.record[4:])
    return [option for option in dict.fromkeys((neutral, before, alone, stick, buttons, quiet)) if option != pad]


def pare(world, pads, neutral):
    """(the pads pared, how many were replaced): see the module's account. The walk is made again while
    it replaces anything: an input that does nothing only once the one after it is gone is found the
    next time through."""
    require(world.session.supports_detail(), 'paring needs a native build that answers the detail request')
    pads, replaced = list(pads), 0
    with world.root.keep() as walk:
        states = [observe(walk, pad) for pad in pads]
    for _ in range(SWEEPS):
        before = replaced
        with world.root.keep() as here:
            for tick, pad in enumerate(pads):
                for option in plainer(pad, pads[tick - 1] if tick else neutral, pads[tick + 1] if tick + 1 < len(pads) else neutral, neutral):
                    with here.keep() as branch:
                        if all(observe(branch, later) == states[tick + ahead]
                               for ahead, later in enumerate([option] + pads[tick + 1:])):
                            pads[tick], replaced = option, replaced + 1
                            break
                here.step((pads[tick],))
        if replaced == before:
            break
    return tuple(pads), replaced


def changes(pads):
    return sum(one != other for one, other in zip(pads, pads[1:]))


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True, help="where runs start: a fixed start such as mario@link, or a captured origin's case.json")
    parser.add_argument('--route', type=Path, required=True, help='a completing route')
    parser.add_argument('--output', type=Path, required=True, help='the pared route; its report beside it')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    return parser


def main(argv=None):
    args = argument_parser().parse_args(argv)
    tidy.mortal()
    origin = R.open_start(args.case)
    pads = R.load_route(args.route, origin).pads
    with R.RouteSession((args.build_dir / 'scene-start-probe').resolve(), args.asset_root.resolve(), origin) as session:
        was = session.run(R.Route(origin.id, pads), full=False)
        require(was.stop_reason == 'completed' and was.ticks == len(pads), 'the route does not complete on its last tick')
        with S.World(session, ticks=1, calibrate=False) as world:
            pared, replaced = pare(world, pads, origin.pad())
        now = session.run(R.Route(origin.id, pared), full=False)
        require(now.stop_reason == 'completed' and (now.ticks, now.match_frames) == (was.ticks, was.match_frames),
                'the pared route does not complete as the route did')
    args.output.write_text(json.dumps(R.Route(origin.id, pared).to_json()))
    neutral = origin.pad()
    report = {'route': str(args.route), 'ticks': len(pads), 'replaced': replaced,
              'changes': [changes(pads), changes(pared)],
              'held': [sum(pad != neutral for pad in pads), sum(pad != neutral for pad in pared)]}
    args.output.with_suffix('.pare.json').write_text(json.dumps(report, indent=1))
    print(json.dumps(report))
    return report


if __name__ == '__main__':
    main()
