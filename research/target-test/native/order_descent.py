#!/usr/bin/env python3
"""An order bettered a move at a time, each move judged by the search itself.

An order one move from a searched one agrees with it in its first targets and,
once the targets the move disturbs are all broken, has broken the same set: it
stands then in the searched order's state of the course, by another way. So a
neighbour is not searched whole. Its search begins from the searched order's
frontier where the two part (frame_beam --frontier), and is given up when it
falls behind the searched order's own search (--deadlines): search against
search, at one beam, with no model of what a pair of targets costs between
them.

Behind by how much depends on where. With the disturbed targets and one more
broken the neighbour has the base's targets but not its place: Pichu's soonest
order on Samus's course has seven targets twenty-six ticks after the order it
is one move from, and the eighth eight ticks before, having come to the
seventh on the side the eighth is. So it may be LATE there, and from the stage
after no more than SLACK behind.

What an order costs is known only by searching it, and a sum of pairs is not
it: a shot in flight makes the pair after it cheap, and orders next to each
other lie ninety ticks apart. Searched whole from the origin, a route's few
hundred neighbours are a week of the host; from where they part and to where
they rejoin, most are given up in a few minutes.

The base is searched whole once, writing its frontier at each stage. Then its
neighbours (frame_orders.segments, and each target moved alone): one that
ends sooner than the base is the next base, with
its own frontiers from where it parted and the old base's before. It ends when
the hours are out or no neighbour is left.

The neighbours are a few hundred and the hours reach a few tens, so which come
first decides what is found. Three queues are drawn from in turn:

  the route's own order   A search breaks a target when it can, not when it
                          is asked: a shot in flight lands after the targets
                          fired past. Where the base's route broke them in
                          another order than the one asked, that order is the
                          first tried.
  the fewest disturbed    A move of two or three targets is searched over a
                          few stages and is most of what has come through:
                          on Samus's course twelve of fourteen moves taken.
  the passed by           A target the base's route goes close by while on
                          its way elsewhere, broken there. Such a move may
                          disturb most of the order and so lie last among the
                          fewest disturbed: Pichu's soonest order on that
                          course is one target moved five places from an
                          order the loop held, the fifth nearest passed by
                          of eighty and past the hundredth by targets
                          disturbed.

  the thrown at           For a fighter with items to throw: a target taken
                          by one from the base's way to another, where that
                          costs least against what the base spends on it
                          (frame_orders.passing). It is nowhere near the
                          route, and moves far in the order.

Each is only an order of asking. What is taken is what the search brings
through sooner.
"""
import argparse
import itertools
import json
import math
import pickle
import shutil
import subprocess
import sys
import time
from pathlib import Path

import frame_beam as F
import frame_orders as FO
import route as R
import sim as S

HERE = Path(__file__).resolve().parent
AHEAD = 1       # targets past those a move disturbs at which a neighbour is first judged
LATE = 30       # ticks behind the base it may be there
SLACK = 8       # ticks behind the base it may be at a stage after, the base's pass being a first search too
GAIN = 2        # ticks sooner than the base it must end
PASSED = 10     # single moves asked for as passed by, the nearest
TURN = 3        # of this many neighbours asked, one is a passed by
RUN = 3         # targets in a run at least, for the runs turned about (--turned)
ENDING = 3      # targets left at most, after a near miss's lead, whose other orders are asked (--suffixes)
LEAD = 8        # ticks ahead of the base, with the same targets broken, that make an ask a near miss
RISE = 20.0     # units of climbing a run turned about must save to be asked for so
KNOWN = 10      # neighbours asked for as known sooner, those with the most to gain


def neighbours(order):
    """[(first target disturbed, last, order)], the fewest disturbed first and the latest of those first."""
    order, found = tuple(order), set(FO.segments(order))
    for at, slot in enumerate(order):
        rest = order[:at] + order[at + 1:]
        found.update(rest[:place] + (slot,) + rest[place:] for place in range(len(order)))
    found.discard(order)
    out = []
    for other in found:
        differ = [index for index, (a, b) in enumerate(zip(order, other)) if a != b]
        out.append((differ[0], differ[-1], other))
    return sorted(out, key=lambda row: (row[1] - row[0], -row[0], row[2]))


def walked(case, build, assets, path, vocabulary=None):
    """A route's own order of breaks, the tick of each, where its fighter is after each tick, and where
    each target is at each; and the orders that take a target of it by a throw on its way (thrown), of a fighter whose
    throws are in `vocabulary`."""
    origin = R.open_start(case)
    pads = R.load_route(path, origin).pads
    with R.RouteSession((build / 'scene-start-probe').resolve(), assets.resolve(), origin) as session, \
            S.World(session, ticks=len(pads), calibrate=False) as world, world.root.keep() as walker, world.root.keep() as held:
        order, ticks, places, *_ = F.breaks_of(walker, pads)
        start = next((tick for tick, pad in enumerate(pads) if not held.step((pad,))['input_disabled']), 0)
        surveyed = pickle.loads(vocabulary.read_bytes()).get('throws', {}).get(origin.id) if vocabulary is not None and vocabulary.exists() else None
        return tuple(order), ticks, places, world.track, thrown(order, ticks, places, world, surveyed, start) if surveyed else []


def thrown(order, ticks, places, world, surveyed, start):
    """The orders that take one target of a route by a throw on its way to another, the most hoped saved first
    (frame_orders.passing), the ways between by the guide at the pace the route itself makes over it. `start`: the tick the
    fighter first takes input."""
    stood = {None: places[start], **{slot: places[tick] for slot, tick in zip(order, ticks)}}
    away = lambda before, after: world.guide.distance(after, *stood[before], start) or math.dist(stood[before], world.track[start][after])
    pace = sum(away(before, after) for before, after in zip((None, *order), order)) / max(1, ticks[-1] - start)
    still = [slot for slot in order if len({tuple(row[slot]) for row in world.track[:len(places)]}) == 1]
    throw = FO.throwing(world.guide, surveyed, still, pace, start)
    rows, asked, times = FO.passing(order, ticks, places, {}, lambda before, after: away(before, after) / pace, None, throw, start), [], {}
    for _, other, slot, *_ in rows:
        # (Each target's best before any target's second: a target's moves are all hoped about alike.)
        asked.append((times.setdefault(slot, 0), other))
        times[slot] += 1
    return [other for _, other in sorted(asked, key=lambda row: row[0])][:PASSED]


def passed(order, walk):
    """The orders that move one target of `order` alone, those whose target the route goes nearest
    first: between the breaks the move would put it between, how near the fighter comes to it."""
    own, ticks, places, track, *_ = walk
    when, order, near = dict(zip(own, ticks)), tuple(order), {}
    for at, slot in enumerate(order):
        rest = order[:at] + order[at + 1:]
        for place in range(len(order)):
            if place == at:
                continue
            first = max((when[other] for other in rest[:place]), default=0)
            last = when[rest[place]] if place < len(rest) else len(places) - 1
            other = rest[:place] + (slot,) + rest[place:]
            reach = min(math.dist(places[tick], track[min(tick, len(track)) - 1][slot]) for tick in range(first, max(first, last) + 1))
            near[other] = min(reach, near.get(other, reach))
    near.pop(order, None)
    return sorted(near, key=lambda other: (near[other], other))[:PASSED]


def turned(order, walk, count):
    """The orders that turn a run of `order`'s targets about, at most `count`, those that save the most
    climbing first: between where the base's route stood at each break (and its start), the units its
    fighter rises leg by leg, in the base order and in the other.

    A fighter falls for nothing and climbs at a price, so which way a stretch of the course is gone round
    is worth most where it is a climb one way and a fall the other. Such a run turned about disturbs
    every target in it and comes last among the fewest disturbed: Ganondorf's first route on Mewtwo's
    course went down first and climbed 178 ticks from the bottom to the top targets in its middle."""
    own, ticks, places, *_ = walk
    when, order = dict(zip(own, ticks)), tuple(order)
    height = lambda slot: places[0][1] if slot is None else places[when[slot]][1]
    climb = lambda seq: sum(max(0.0, height(after) - height(before)) for before, after in zip((None,) + seq, seq))
    base, out = climb(order), []
    for start in range(len(order)):
        for end in range(start + RUN, len(order) + 1):
            other = order[:start] + order[start:end][::-1] + order[end:]
            saved = base - climb(other)
            if saved >= RISE:
                out.append((-saved, other))
    return [other for _, other in sorted(out)][:count]


def corpus(folders):
    """{frozenset of targets: (the soonest tick any search logged under `folders` first had them all broken,
    the order it broke them in)}.

    A search's stage k of its order is the order's first k targets broken, and the tick it is first reached
    is the soonest any state of that search had them. Every search a loop runs logs its stages, those
    given up included, so this is the soonest the system has come to each state of the course it has seen."""
    earliest = {}
    for folder in folders:
        for log in sorted(Path(folder).rglob('*.log.jsonl')):
            order = None
            with open(log) as stream:
                for line in stream:
                    if not line.startswith(('{"event": "start"', '{"event": "stage"')):
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row['event'] == 'start':
                        order = row.get('order')
                    elif order and row.get('stage'):
                        key = frozenset(order[:row['stage']])
                        if key not in earliest or row['tick'] < earliest[key][0]:
                            earliest[key] = (row['tick'], tuple(order[:row['stage']]))
    return earliest


def known(order, reached, earliest):
    """The orders that break the base's first k targets as the search that had them soonest did, and the
    rest as the base does, where that search had them sooner than the base's (`reached`, its stages' first
    ticks): those with the most ticks to gain first.

    A state of the course (which targets are down) reached sooner by another way is the only comparison
    that needs no model: a different set of targets down is a different course left. Such an order may be
    many moves from the base; the search, not a model, found the state, and the ask is judged by the
    search again."""
    order, gain = tuple(order), {}
    for k in range(2, len(order)):
        found = earliest.get(frozenset(order[:k]))
        if found is None or k not in reached or found[1] == order[:k] or found[0] >= reached[k]:
            continue
        other = found[1] + order[k:]
        gain[other] = max(gain.get(other, 0), reached[k] - found[0])
    return sorted(gain, key=lambda other: (-gain[other], other))[:KNOWN]


def queue(order, walk, tried, turn=0, sooner=()):
    """[(first target disturbed, last, order, which queue)] of the orders to ask for and not yet tried, as they are asked.
    `sooner`: known()'s orders, asked first of each round of the queues."""
    order = tuple(order)
    rows = {row[2]: row for row in neighbours(order) if row[2] not in tried}
    out, by = [], [other for other in passed(order, walk) if other in rows]
    up = [other for other in turned(order, walk, turn) if other in rows] if turn else []
    for other in sooner:
        if other not in rows and other not in tried and other != order:
            differ = [index for index, (a, b) in enumerate(zip(order, other)) if a != b]
            rows[other] = (differ[0], differ[-1], other)
    ahead = [other for other in sooner if other in rows]
    thrown = [other for other in (walk[4] if len(walk) > 4 else ()) if other in rows]
    if walk[0] != order and walk[0] not in tried:
        # (Any order has a first and a last target it differs in, and stands in the base's state past the last.)
        differ = [index for index, (a, b) in enumerate(zip(order, walk[0])) if a != b]
        rows.pop(walk[0], None)
        out.append((differ[0], differ[-1], walk[0], 'own'))
    few = list(rows)
    while rows:
        for name in (['known'] if ahead else []) + ['few'] * (TURN - 1) + ['passed'] + (['thrown'] if thrown else []) + (['turned'] if turn else []):
            source = by if name == 'passed' else thrown if name == 'thrown' else up if name == 'turned' else ahead if name == 'known' else few
            while source and source[0] not in rows:
                source.pop(0)
            if source:
                out.append((*rows.pop(source.pop(0)), name))
    return out


def stages(log):
    """{targets broken: the tick a search first had them}, and its ticks if it ended with a route."""
    reached, ticks = {}, None
    for line in log.read_text().splitlines() if log.exists() else ():
        row = json.loads(line)
        if row['event'] == 'stage':
            for stage in range(row['stage'], 0, -1):
                if reached.setdefault(stage, row['tick']) != row['tick']:
                    break
        elif row['event'] == 'end':
            ticks = row['ticks']
    return reached, ticks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=HERE.parent / 'local/extracted/files')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--vocabulary', type=Path, required=True, help='read, never written (frame_beam --frozen)')
    parser.add_argument('--order', type=lambda text: tuple(int(slot) for slot in text.split(',')), required=True, help='the order begun from')
    parser.add_argument('--hours', type=float, default=4.0)
    parser.add_argument('--arena', type=int, default=28, help='workers in all, shared by the searches running at once')
    parser.add_argument('--jobs', type=int, default=2, help='neighbours searched at once')
    parser.add_argument('--both', action='store_true',
                        help='search the base by the ways and by the guide alone side by side, and go on as the sooner did')
    parser.add_argument('--resume-base', type=Path,
                        help="an earlier descent's folder: if it ended on this order, its base and frontiers are taken, not searched again")
    parser.add_argument('--tried', type=Path, nargs='*', default=[],
                        help="earlier descents' logs: the orders they asked for and began from are not asked again")
    parser.add_argument('--suffixes', action='store_true',
                        help='an ask that led the base by LEAD ticks with the same targets broken and then lost has its last few targets asked in their other orders, from its own frontier')
    parser.add_argument('--stale', type=int, default=0,
                        help='end once this many asks in a row have come to nothing sooner (0: on the hours alone): its route is '
                             'then refined and a later phase goes on from it. On Mewtwo\'s course the 495 a descent ended on was '
                             'refined to 432, and its last hour of asks had found nothing')
    parser.add_argument('--turned', type=int, default=0,
                        help='a fourth queue, one ask in four: at most this many runs turned about, those saving the most climbing first (0: none)')
    parser.add_argument('--known', type=Path, nargs='*', default=[],
                        help="folders of searches' logs (a loop's own): where one of them had the base's first targets down "
                             "sooner, that order of them and the base's after is asked first of each round of the queues (known())")
    parser.add_argument('--ways', type=Path, nargs='*', default=[],
                        help='known routes whose ways to each target every search goes by (frame_beam --ways): a base '
                             'searched by the guide alone starts behind the refined route its order came from')
    parser.add_argument('settings', nargs=argparse.REMAINDER, help='after --: settings for every search, as frame_beam takes them')
    args = parser.parse_args(argv)
    out, began = args.output, time.time()
    out.mkdir(parents=True, exist_ok=True)
    settings = [setting for setting in args.settings if setting != '--']

    guided = False      # the searches go by the guide alone, not the ways (--both, where that base was sooner)

    def search(name, order, arena, frontier=None, deadlines=None, save=None):
        command = [sys.executable, '-B', str(HERE / 'frame_beam.py'), '--case', str(args.case), '--build-dir', str(args.build_dir), '--asset-root', str(args.asset_root),
                   '--arena', str(arena), '--vocabulary', str(args.vocabulary), '--frozen', '--tables', str(out / 'tables'),
                   '--output', str(out / f'{name}.json'), '--order', ','.join(map(str, order)), *settings,
                   *(['--frontier', str(frontier)] if frontier else []), *(['--save-frontiers', str(save)] if save else []),
                   *(['--deadlines', ','.join(map(str, deadlines))] if deadlines else []),
                   *(['--ways', *map(str, args.ways)] if args.ways and not guided else [])]
        return subprocess.Popen(command, stdout=open(out / f'{name}.out', 'w'), stderr=subprocess.STDOUT)

    def say(**row):
        print(json.dumps({**row, 'hours': round((time.time() - began) / 3600, 2)}), flush=True)

    base, number = args.order, 0
    resumed = None
    if args.resume_base is not None and args.resume_base.with_suffix('.log').exists():
        # An earlier descent that ended on this order: its base, the ticks of its stages and its frontiers are
        # this one's, and searching them again is half an hour of the same search.
        rows = [json.loads(line) for line in args.resume_base.with_suffix('.log').read_text().splitlines() if line.startswith('{')]
        bases = [row for row in rows if row.get('event') == 'base' and row.get('ticks')]
        held = args.resume_base / f'frontiers-{len(bases) - 1:02d}'
        if bases and tuple(bases[-1]['order']) == base and held.is_dir() and (args.resume_base / 'best.json').exists():
            shutil.copytree(held, out / 'frontiers-00')
            shutil.copy(args.resume_base / 'best.json', out / 'base-00.json')
            resumed = ({int(stage): tick for stage, tick in bases[-1]['stages'].items()}, bases[-1]['ticks'])
    if resumed is None and args.both and args.ways:
        # The base by the ways and by the guide alone: the ways bring a base level with the
        # refined route it came from (538 against 688 on Mewtwo's course) and can also hold it to that
        # route where a search on its own does better (553 against 539 on Samus's).
        # The ways first, then the guide alone held to them: given up once LATE behind at a stage. (Side by
        # side, Mario's on Marth's course had two targets when the ways' base had six, and the descent
        # waited on it.)
        search('base-00', base, args.arena, save=out / 'frontiers-00').wait()
        one = stages(out / 'base-00.log.jsonl')
        guided = True
        bar = [one[0][stage] + LATE for stage in range(1, len(base))] + [one[1] - GAIN] if one[1] is not None else None
        search('base-00g', base, args.arena, deadlines=bar, save=out / 'frontiers-00g').wait()
        guided = False
        other = stages(out / 'base-00g.log.jsonl')
        if other[1] is not None and (one[1] is None or other[1] < one[1]):
            say(event='guided', ticks=other[1], ways=one[1])
            guided = True
            for name in ('base-00.json', 'base-00.log.jsonl'):
                (out / name).unlink(missing_ok=True)
            shutil.rmtree(out / 'frontiers-00', ignore_errors=True)
            (out / 'base-00g.json').rename(out / 'base-00.json')
            (out / 'base-00g.log.jsonl').rename(out / 'base-00.log.jsonl')
            (out / 'frontiers-00g').rename(out / 'frontiers-00')
        else:
            shutil.rmtree(out / 'frontiers-00g', ignore_errors=True)
    elif resumed is None:
        search('base-00', base, args.arena, save=out / 'frontiers-00').wait()
    reached, ticks = resumed or stages(out / 'base-00.log.jsonl')
    if ticks is None:
        say(event='base', order=base, ticks=None)
        return
    say(event='base', order=base, ticks=ticks, stages=reached)
    # (The base's own route is the best there is until a neighbour's is sooner.)
    shutil.copy(out / 'base-00.json', out / 'best.json')
    tried = {base}
    for log in args.tried:
        for line in log.read_text().splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get('event') in ('tried', 'base') and row.get('order'):
                tried.add(tuple(row['order']))
    stale = 0       # asks answered since the base last changed
    asks = 0        # searches begun, by which each is named: `tried` has a near miss's endings before they are asked
    while time.time() - began < args.hours * 3600:
        sooner = known(base, reached, corpus([*args.known, out])) if args.known else ()
        if sooner:
            say(event='known', orders=[list(other) for other in sooner])
        waiting = queue(base, walked(args.case, args.build_dir, args.asset_root, out / 'best.json', args.vocabulary), tried, args.turned, sooner)
        if not waiting:
            break
        running, better, stale = [], None, 0
        while (waiting or running) and better is None and time.time() - began < args.hours * 3600 and not (args.stale and stale >= args.stale):
            while waiting and len(running) < args.jobs:
                first, last, order, why, *near = waiting.pop(0)
                tried.add(order)
                judged = min(last + 1 + AHEAD, len(order))
                # With the same targets broken it is not yet in the base's place: it may come there late and better
                # placed, which the stage after shows. Past that it is never far behind, and at the last stage sooner.
                last_stage = len(order)
                deadlines = [1 << 30] * (judged - 1) + [reached[stage] + (LATE if stage == judged else SLACK) for stage in range(judged, last_stage)] + [reached[last_stage] - GAIN]
                asks += 1
                name = f'try-{number:02d}-{asks:03d}'
                frontier = out / f'frontiers-{number:02d}' / f'stage-{first:02d}.pkl' if first else None
                if near:
                    # Another ending of a near miss, from its own frontier: only its end is held to the base's.
                    frontier = near[0]['folder'] / f'stage-{first:02d}.pkl'
                    deadlines = [1 << 30] * (last_stage - 1) + [reached[last_stage] - GAIN]
                running.append((search(name, order, args.arena // args.jobs, frontier, deadlines, out / f'{name}-frontiers'), name, first, order, why, time.time(), *near))
            time.sleep(5)
            for entry in [entry for entry in running if entry[0].poll() is not None]:
                running.remove(entry)
                _, name, first, order, why, since, *near = entry
                came, total = stages(out / f'{name}.log.jsonl')
                say(event='tried', order=order, parts=first, queue=why, ticks=total, seconds=round(time.time() - since),
                    stages={stage: [tick, reached.get(stage)] for stage, tick in came.items() if stage > first})
                stale += 1
                if total is not None and total < ticks and better is None:
                    better = (total, name, first, order, came, *near)
                    continue
                # A near miss: the base's targets broken well before it, and lost on the few after. Those few were
                # only ever asked in its own order: on Mewtwo's course an ask had the 412's eight targets 22 ticks
                # sooner, from the far side of the course, and the two left in the order that suited the base.
                led = next((stage for stage, tick in sorted(came.items()) if args.suffixes and first < stage and 2 <= len(order) - stage <= ENDING
                            and set(order[:stage]) == set(base[:stage]) and stage in reached and tick <= reached[stage] - LEAD
                            and (out / f'{name}-frontiers' / f'stage-{stage:02d}.pkl').exists()), None)
                if led is None:
                    shutil.rmtree(out / f'{name}-frontiers', ignore_errors=True)
                    continue
                miss = {'folder': out / f'{name}-frontiers', 'first': first, 'came': came}
                for tail in itertools.permutations(order[led:]):
                    other = tuple(order[:led]) + tail
                    if other != tuple(order) and other not in tried:
                        waiting.insert(0, (led, len(order) - 1, other, 'ending', miss))
                        tried.add(other)
        for process, name, _, order, *_ in running:  # (an ending's miss rides at the end of its entry)
            # (One sooner than the base ends the others: they were searched from a base that is no longer the
            # best. They were not answered, and are asked again of the new base if they are its neighbours:
            # with three asked at once, the base route's own order was lost so on Mewtwo's course.)
            process.terminate()
            process.wait()
            tried.discard(order)
            shutil.rmtree(out / f'{name}-frontiers', ignore_errors=True)
        if better is None:
            break
        total, name, first, order, came, *near = better
        # The new base's frontiers: its own from where it parted, the old base's before (and for an ending, the
        # near miss's between where that parted and where this did).
        fresh = out / f'frontiers-{number + 1:02d}'
        (out / f'{name}-frontiers').rename(fresh)
        parted = near[0]['first'] if near else first
        for stage in range(1, first + 1):
            path = (near[0]['folder'] if near and stage > parted else out / f'frontiers-{number:02d}') / f'stage-{stage:02d}.pkl'
            if path.exists() and not (fresh / path.name).exists():
                shutil.copy(path, fresh / path.name)
        before = {**{stage: tick for stage, tick in reached.items() if stage <= parted}, **({stage: tick for stage, tick in near[0]['came'].items() if parted < stage <= first} if near else {})}
        reached = {**before, **{stage: tick for stage, tick in came.items() if stage > first}}
        base, ticks, number = order, total, number + 1
        shutil.copy(out / f'{name}.json', out / 'best.json')
        say(event='base', order=base, ticks=ticks, stages=reached, route=f'{name}.json')
    say(event='end', order=base, ticks=ticks)


if __name__ == '__main__':
    main()
