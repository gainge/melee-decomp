#!/usr/bin/env python3
"""Refine a kept route by digging its stretches with every core at once.

A tour run finds orders and a controller that can run them, and then stalls a
few seconds short of what the course allows: the stretches that are slow are
slow by several decisions at once (a different way off a ledge, a special
that also carries the fighter on, a jump kept for later), and a policy that
changes one decision at a time is paid nothing until all of them are in
place. A dig (rl_tour.Dig) has no such gradient to climb. It keeps the
earliest state seen per cell of fighter state and starts segments from
cells, so each step of such a stretch is kept once seen and built on. Inside
a tour run the digs are one worker's each, a few hundred cells apiece, and
turn over before they are deep. Here one dig is all the workers': each
explores its own copy with the run's controller, some decisions at random,
and every few seconds trades cells with the rest, so what one finds every
other builds on.

A dig is a window of the route: from one of its breaks through the next few
targets of its order. Its archive starts with the route's own states over
the window, so the search improves on the route rather than repeats it, and
the route itself is every worker's best (TourEnv.join): a grounded state that
stands where the route does, sooner, is tried with the rest of the route
replayed, which is how a window in the middle of a route becomes a whole
route again. The last windows run to the end of the course and need no such
luck. A sweep takes the windows in turn, last to first and over again, and
each starts from the best route so far. Every other pass takes each window
with its first two targets swapped.

A window can be done sooner and the route be no better for it: the stretch
ends somewhere the rest of the route does not start from, and the controller
alone does not make up the difference. The rest of the route is then tried
from the end of the stretch behind every short bridge (splice): a few ticks
standing or walking, the rest taken up a little later. The same is tried all
through a window from every state that stands where the route stands, sooner
than it does, which is where a stretch done another way is likeliest to take
the route up again. Failing that, such a window is followed by a dig from
the state that ended it to the route's next target, and that one by another
for as long as each is still ahead of the route: a chain of short digs to
the end of the course. One dig through every target left was tried first and
came in far behind the route each time, with nothing of the route to start
from and a dozen goals to share its starts.

The controller is the run's (policy.pt) and is not trained here; the route
written is a native prediction like any other.
"""
import argparse
import gc
import json
import math
import queue
import multiprocessing
import random
import time
from multiprocessing.connection import wait
from pathlib import Path

import torch

import rl_course as C
import rl_course_train as T
import rl_tour as U
import route as R
import trim as M

NOISE = (0.05, 0.15, 0.3, 0.5)      # share of decisions made at random, by worker in turn
AHEAD = 3               # states standing ahead of the route a worker reports per trade
END = 4                 # targets left at which a dig that carries a window on runs through them all
BRIDGE = 12             # ticks of standing, or of walking either way, tried between a stretch and the rest of its route
AFTER = 40              # ticks past the route's own break from which its rest is tried


def breaks_of(world, pads):
    """(tick, broken set) after each break of a route, the origin's first, and its order."""
    found = list(U.arrivals_along(world, pads))
    require(found and found[-1]['complete'], 'the route does not complete its course')
    return [(0, world.root.state['broken_targets'])] + [(arrival['tick'], arrival['key'][0]) for arrival in found[:-1]], \
        found[-1]['order']


def require(condition, message):
    if not condition:
        raise ValueError(message)


def windows(breaks, order, goals):
    """(first tick, targets) per window of a route, last to first: from the
    origin or a break through the next `goals` targets of its order. Then
    the same windows with their first two targets the other way round: the
    route's states are in such a dig too, but its segments set out for the
    later target first, which is how a target that lies on the way to the
    one before it is found to."""
    rest = [(tick, [slot for slot in order if not mask >> slot & 1]) for tick, mask in reversed(breaks)]
    return [(tick, tuple(left[:goals])) for tick, left in rest] \
        + [(tick, tuple([left[1], left[0]] + left[2:goals])) for tick, left in rest if len(left) > 1]


def splice(session, workers, made, route, done, before=0, after=AFTER, bridge=BRIDGE):
    """(ticks, pad hex) of the soonest whole route made of a stretch dug
    sooner (`made`, to a state the route is in about its tick `done`) and
    the rest of the route it was dug from, or None. The stretch seldom ends
    where the route stood, to the unit and the frame, and the rest replayed
    from any other state usually goes wrong; but often enough it ends on the
    same floor a step away or a few frames further through the same motion,
    and then a few ticks of standing or walking, and the rest taken up a
    little sooner or later, is all the bridge it needs. Every such bridge
    is run."""
    prefix, whole = C.pads_of(made), C.pads_of(route)
    actions, neutral = U.S.Actions(session.origin, 'full'), session.origin.neutral()
    bridges = [()] + [(actions.pad((), stick),) * ticks for stick in ((0, 0), (-80, 0), (80, 0)) for ticks in range(1, bridge + 1)]
    family = [bridge + whole[first:] + (neutral,) * 8 for bridge in bridges
              for first in range(max(len(prefix) + 1, done - before), min(done + after, len(whole)))]
    if not family:
        return None
    with M.Trimmer(session, workers) as trimmer:
        trimmer.rewind(prefix)
        states = trimmer.evaluate(family)
    finished = [(state['tick'], index) for index, state in enumerate(states) if state is not None and M.completion(state) is not None]
    if not finished:
        return None
    ticks, index = min(finished)
    return ticks, ''.join(pad.hex() for pad in prefix + family[index][:ticks - len(prefix)])


STAND = 4.0             # units per cell of where a route stands, for a state that stands there sooner
NARROW = (2, 14, 8)     # splice's before, after and bridge for such a state: it is where the route was already


def bridges(inbox, outbox, args):
    """The process that splices: states that stood where the route stands,
    sooner, come in from the workers all through a window, and each is a
    few hundred replays that would hold the sweep up."""
    origin = R.Origin(args.case)
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        while True:
            job = inbox.get()
            if job is None:
                return
            made, route, done = job
            try:
                outbox.put(splice(session, args.splicers, made, route, done, *NARROW))
            except (R.RouteExecutionError, ValueError):
                outbox.put(None)


def seed(env, dig, pads):
    """Offer a dig the states of the route it is a window of."""
    with dig.parked.keep() as walker:
        mask, since, origin, standing = dig.parked.state['broken_targets'], 0, dig.origin, set(dig.goals)
        lead = U.NO_LEAD
        for i, pad in enumerate(pads):
            state = walker.step((pad,))
            lead = U.Lead(lead, (pad,))
            if state['terminal']:
                return
            if state['broken_targets'] != mask:
                mask, since, origin = state['broken_targets'], i + 1, U.key_of(state)[1:3]
                standing = {goal for goal in standing if not mask >> goal & 1}
                if not standing:
                    return
            dig.offer(state, lambda: lead, since, origin)


class Leads:
    """One Lead per way in a process. A cell that comes from another worker
    brings its whole chain with it, and most of a chain is one this process
    already holds."""

    def __init__(self):
        self.held, self.pads = {}, {}

    def adopt(self, lead, seen):
        """The Lead held for the same way, taking this one where there is none. `seen` is per message:
        its cells share links, which arrive as one object each."""
        if lead is None:
            return None
        found = seen.get(id(lead))
        if found is None:
            before = self.adopt(lead.before, seen)
            key = (id(before), lead.pads)
            found = self.held.get(key)
            if found is None:
                found = self.held[key] = U.Lead(before, tuple(self.pads.setdefault(pad, pad) for pad in lead.pads))
            seen[id(lead)] = found
        return found


def work(index, pipe, args, course):
    """One worker: digs the window it is given and trades cells until told the next."""
    torch.set_num_threads(1)
    checkpoint = torch.load(args.policy, weights_only=False)
    config = U.Config(case=str(args.case), executable=str(args.executable), asset_root=str(args.asset_root),
                      geometry=True, course=course, horizon=args.horizon, track_ticks=args.track_ticks, dig_share=1.0)
    model = T.networks(tuple(checkpoint['hidden']), 0.0, width=len(U.OBSERVATION_NAMES), courses=len(checkpoint['courses']))
    model.load_state_dict(checkpoint['model'])
    env = U.TourEnv(config, ([], {}, []), 0, seed=args.seed + index)
    rng, noise = random.Random(args.seed + index), NOISE[index % len(NOISE)]
    leads = Leads()
    pipe.send(('ready', None, None, None, 0, None, ()))
    serial, dig, sent, decisions = None, None, {}, 0
    observation = motion = None
    try:
        while True:
            message = pipe.recv()
            if message is None:
                return
            if message[0] == 'dig':
                _, serial, route, order, prefix, goals = message
                name, first = f'window-{serial}', len(prefix) // 16
                row = (name, first, prefix, {goals[0]: 1.0})
                env.assign([row], {}, [(name, prefix, goals)], orders=[(route, order)])
                dig = env.digs[name, goals]
                if route.startswith(prefix):
                    seed(env, dig, C.pads_of(route)[first:])
                leads = Leads()
                # Where the route first stands, by what is broken and the place: a state that stands there
                # sooner may take up the rest of the route behind a short bridge (bridges).
                known, stands, stood = env.best, {}, {}
                for tick, x, y in known.stands:
                    stands.setdefault((known.masks[tick], math.floor(x / STAND), math.floor(y / STAND)), tick)
                for episode in env.episodes:
                    episode.snap.close()
                env.episodes = [env.start() for _ in range(args.envs)]
                observation, motion = env.observe()
                sent = {}
            else:
                seen = {}
                for key, cell in message[1].items():
                    if key not in dig.cells or cell[0] < dig.cells[key][0]:
                        dig.cells[key] = [cell[0], leads.adopt(cell[1], seen), cell[2], 0, cell[4], cell[5]]
                        sent[key] = cell[0]
                        if cell[2] is not None:
                            dig.far[key[0]] = max(dig.far[key[0]], cell[2])
            best, made, until = None, None, time.time() + args.sync
            while time.time() < until:
                with torch.no_grad():
                    heads, _ = model(torch.from_numpy(observation), torch.from_numpy(motion))
                    action = torch.stack([head.sample() for head in heads], -1).numpy()
                for slot in range(len(action)):
                    if rng.random() < noise:
                        action[slot] = [rng.randrange(size) for size in C.SIZES]
                observation, motion, _, _, _, found, _ = env.step(action)
                decisions += len(action)
                for episode in env.episodes:
                    state = episode.snap.state
                    if not state['ground_or_air'] and not state['terminal']:
                        x, y = state['position']
                        at = stands.get((state['broken_targets'], math.floor(x / STAND), math.floor(y / STAND)))
                        lead = at - (state['tick'] - env.base) if at is not None else 0
                        if lead >= 2 and lead > stood.get(at, (0,))[0]:
                            stood[at] = (lead, episode.prefix + tuple(episode.pads), False)
                for arrival in found:
                    if arrival['complete'] and (best is None or arrival['tick'] < best[0]):
                        best = (arrival['tick'], arrival['route'], arrival['order'], arrival['via'])
                    if all(arrival['key'][0] >> goal & 1 for goal in dig.goals) and (made is None or arrival['tick'] < made[0]):
                        made = (arrival['tick'], arrival['route'], arrival['key'][0])
            delta = {key: cell for key, cell in dig.cells.items() if cell[0] < sent.get(key, R.MAX_TICKS)}
            sent.update((key, cell[0]) for key, cell in delta.items())
            # The few that stood furthest ahead of the route since the last trade, each place once per lead.
            ahead = sorted(((lead, at) for at, (lead, _, told) in stood.items() if not told), reverse=True)[:AHEAD]
            for lead, at in ahead:
                stood[at] = (lead, stood[at][1], True)
            ahead = [(lead, at, ''.join(pad.hex() for pad in stood[at][1])) for lead, at in ahead]
            pipe.send(('cells', serial, delta, best, decisions, made, ahead))
    finally:
        env.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--policy', type=Path, required=True, help="a tour run's policy.pt")
    parser.add_argument('--course', required=True, help="the course's name in the policy's run")
    parser.add_argument('--route', type=Path, required=True, help='the route to refine (btt.route.v1)')
    parser.add_argument('--output', type=Path, required=True, help='where the best route so far is written')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=Path(__file__).resolve().parents[1] / 'local/extracted/files')
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--envs', type=int, default=32)
    parser.add_argument('--goals', type=int, default=3, help='targets a window runs through')
    parser.add_argument('--minutes', type=float, default=5.0, help='per window')
    parser.add_argument('--chain', type=int, default=1,
                        help='targets a dig that carries a quicker window on runs through, before the next such dig takes over')
    parser.add_argument('--cells', type=int, default=150000,
                        help='a window ends early once its archive holds this many: memory, not time, bounds a sweep')
    parser.add_argument('--splicers', type=int, default=8, help='route servers that try bridges from a quicker stretch to the rest of the route')
    parser.add_argument('--gain', type=int, default=3,
                        help='ticks sooner than the route a window must be done for a dig to carry it on to the end')
    parser.add_argument('--hours', type=float, default=1.0)
    parser.add_argument('--skip', type=int, default=0, help='windows to pass over at the start: the sweep begins at the next')
    parser.add_argument('--one', action='store_true', help='dig that window only, over and over')
    parser.add_argument('--window', help="dig one window of your own, over and over: 'TICK:A,B' is from the route's tick "
                        "through targets A then B, whatever the route's order (for asking what a stretch could take)")
    parser.add_argument('--last', type=int, help="sweep only this many windows, the route's last, in the route's own order")
    parser.add_argument('--horizon', type=int, default=400)
    parser.add_argument('--track-ticks', type=int, default=2800)
    parser.add_argument('--sync', type=float, default=15.0, help="seconds between a worker's trades of cells with the rest")
    parser.add_argument('--seed', type=int, default=1)
    args = parser.parse_args(argv)
    args.case, args.policy = args.case.resolve(), args.policy.resolve()
    args.executable = (args.build_dir / 'scene-start-probe').resolve()
    args.asset_root = args.asset_root.resolve()
    origin = R.Origin(args.case)
    names = torch.load(args.policy, weights_only=False)['courses']
    require(args.course in names, f'the policy has no course {args.course!r}: {names}')
    session = R.RouteSession(args.executable, args.asset_root, origin)
    world = U.S.World(session, ticks=args.track_ticks, calibrate=False)
    whole = R.load_route(args.route, origin).pads
    with world.root.keep() as walker:
        # The route's own breaks, and so what they open: no neutral run shows it.
        U.GUIDES[str(args.case), args.track_ticks] = U.S.Guide.along(walker, whole, world.track, world.guide)
    breaks, order = breaks_of(world, whole)
    text = ''.join(pad.hex() for pad in whole)
    cold = T.verified(session, text)
    require(cold is not None, 'the route does not complete on its last tick')
    best = (len(whole), text, order, cold.match_frames)
    log = args.output.with_suffix('.log.jsonl')

    def note(**row):
        row['seconds'] = round(time.time() - started, 1)
        with log.open('a') as stream:
            stream.write(json.dumps(row) + '\n')
        print(json.dumps(row), flush=True)

    def write():
        args.output.write_text(json.dumps(R.Route(origin.id, C.pads_of(best[1])).to_json()) + '\n')

    # The collector would walk what the workers inherit, the guide above all, and so copy it for each.
    gc.collect()
    gc.freeze()
    context = multiprocessing.get_context('fork')
    pipes, workers = [], []
    for index in range(args.workers):
        ours, theirs = context.Pipe()
        workers.append(context.Process(target=work, args=(index, theirs, args, names.index(args.course)), daemon=True))
        workers[-1].start()
        theirs.close()
        pipes.append(ours)
    inbox, outbox = context.Queue(), context.Queue()
    splicer = context.Process(target=bridges, args=(inbox, outbox, args), daemon=True)
    splicer.start()
    workers.append(splicer)
    started, serial, turn, waiting, tried = time.time(), 0, args.skip, 0, 0
    note(event='start', ticks=best[0], frames=best[3], order=order, workers=args.workers)
    todo = windows(breaks, order, args.goals)
    cells, has, total, until = {}, [{} for _ in pipes], [0] * len(pipes), 0.0
    window, made, before, leads = None, None, best[0], Leads()
    try:
        while time.time() - started < args.hours * 3600:
            for pipe in wait(pipes):
                index = pipes.index(pipe)
                kind, theirs, delta, found, decisions, quickest, ahead = pipe.recv()
                total[index] = decisions
                if theirs == serial and best[0] == before:
                    for lead, at, text in ahead:
                        # A few at a time: each is seconds of replays, and a window brings hundreds.
                        if waiting < 2 * AHEAD:
                            inbox.put((text, best[1], at))
                            waiting, tried = waiting + 1, tried + 1
                while True:
                    try:
                        joined = outbox.get_nowait()
                    except queue.Empty:
                        break
                    waiting -= 1
                    cold = T.verified(session, joined[1]) if joined is not None and joined[0] < best[0] else None
                    if cold is not None:
                        best = (joined[0], joined[1], breaks_of(world, C.pads_of(joined[1]))[1], cold.match_frames)
                        write()
                        note(event='better', ticks=best[0], frames=best[3], order=best[2], via='bridge', window=window)
                if kind == 'cells' and theirs == serial:
                    if quickest is not None and (made is None or quickest[0] < made[0]):
                        made = quickest
                    seen = {}
                    for key, cell in delta.items():
                        has[index][key] = cell[0]
                        if key not in cells or cell[0] < cells[key][0]:
                            cell[1] = leads.adopt(cell[1], seen)
                            cells[key] = cell
                cold = T.verified(session, found[1]) if found is not None and found[0] < best[0] else None
                if cold is not None:
                    best = (*found[:3], cold.match_frames)
                    write()
                    note(event='better', ticks=best[0], frames=best[3], order=best[2], via=found[3], window=window)
                if time.time() >= until or len(cells) > args.cells:
                    onward = None
                    if window is not None:
                        note(event='window', window=window, cells=len(cells), decisions=sum(total), ticks=best[0],
                             route=window['done'] - window['first'], dig=made and made[0] - window['first'], bridges=tried)
                        if made is not None and made[0] < window['done']:
                            # The quicker stretch, for a look at what it does: the route's start through the window's last break.
                            args.output.with_suffix('.made.json').write_text(
                                json.dumps(R.Route(origin.id, C.pads_of(made[1])).to_json()) + '\n')
                            joined = splice(session, args.splicers, made[1], best[1], window['done']) if best[0] == before else None
                            cold = T.verified(session, joined[1]) if joined is not None and joined[0] < best[0] else None
                            if cold is not None:
                                best = (joined[0], joined[1], breaks_of(world, C.pads_of(joined[1]))[1], cold.match_frames)
                                write()
                                note(event='better', ticks=best[0], frames=best[3], order=best[2], via='splice', window=window)
                        # A window done sooner that left the route no better: the stretch was found and could
                        # not be carried to the end by the route's own way on. The next dig starts where it
                        # ended and goes for the route's next target, and so on while each is ahead of the route.
                        if best[0] == before and made is not None and made[0] <= window['done'] - args.gain:
                            rest = tuple(slot for slot in best[2] if not made[2] >> slot & 1)
                            # The last few targets are one dig: it reaches the end of the course itself, and a
                            # target taken greedily there (a fall through several of them) costs the next its line.
                            rest = rest if len(rest) <= END else rest[:args.chain]
                            if rest:
                                broken = made[2] | sum(1 << slot for slot in rest)
                                done = [tick for tick, mask in breaks if mask & broken == broken]
                                onward = {'first': made[0], 'goals': rest, 'done': done[0] if done else best[0], 'onward': True,
                                          'prefix': made[1]}
                    if best[0] < len(whole) or window is None:
                        whole = C.pads_of(best[1])
                        breaks, order = breaks_of(world, whole)
                        todo = windows(breaks, order, args.goals)
                    if onward is not None:
                        window = onward
                    else:
                        first, goals = todo[(args.skip if args.one else turn) % (args.last or len(todo))]
                        if args.window:
                            first, goals = int(args.window.split(':')[0]), tuple(int(slot) for slot in args.window.split(':')[1].split(','))
                        done = [tick for tick, mask in breaks if all(mask >> goal & 1 for goal in goals)]
                        window = {'first': first, 'goals': goals, 'done': done[0] if done else len(whole), 'onward': False,
                                  'prefix': best[1][:first * 16]}
                        turn += 1
                    prefix = window.pop('prefix')
                    serial, until = serial + 1, time.time() + args.minutes * 60
                    cells, has, made, before, leads, tried = {}, [{} for _ in pipes], None, best[0], Leads(), 0
                    told = set()
                if index not in told:
                    told.add(index)
                    pipe.send(('dig', serial, best[1], best[2], prefix, window['goals']))
                else:
                    out = {key: cell for key, cell in cells.items() if cell[0] < has[index].get(key, R.MAX_TICKS)}
                    has[index].update((key, cell[0]) for key, cell in out.items())
                    pipe.send(('cells', out))
    finally:
        note(event='end', ticks=best[0], frames=best[3], decisions=sum(total))
        write()
        for worker in workers:
            worker.terminate()
        # The splicer can no longer receive queued bridge candidates. Joining
        # the parent feeder on exit would wait for a reader that has gone away.
        inbox.cancel_join_thread()
        inbox.close()
        outbox.close()
        for worker in workers:
            worker.join()
        for pipe in pipes:
            pipe.close()
        world.close()
        session.close()
    return best[0]


if __name__ == '__main__':
    main()
