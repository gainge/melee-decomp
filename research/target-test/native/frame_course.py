#!/usr/bin/env python3
"""A course's route from a seed, unattended: the order search, the trimmer and the frame beam in turn.

Each of those answers one question. The order search (frame_orders.py) says which order of the
targets is worth a route; a pass of the frame beam along a route (frame_beam.py --band) says what
its order is worth searched wider; the trimmer (trim.py --techniques) takes out the ticks a beam's
cells are too coarse to tell apart. What they come to together depends on their being asked in
turn, each of what the last one found, and on the order model being told: a route refined by a pass
and a trim has pairs a dozen ticks under what the order search knew them at, and a model that has
not heard prices every order built on them as if it had not happened.

A round is the order search from the best route, then that loop on what it kept:

- Three searches run beside each other on a third of the arena each, since one search leaves a
  third of its workers idle while its director cuts and two leave as much of the host. They share
  a folder of claims (--claims), and each makes the best move from the best routes that no other
  has claimed (--moves) while any is hoped better than its base, then the model's own picks
  (--tries). Once one has kept a route sooner than the best, the others make no further
  order (--stop). The first round has no
  searched route to move from and is the model's picks alone, from the seed (--seed): a seed is a
  time to beat and a way to go by, and nothing is learned from what its pairs took. Without a seed
  the picks are searched from the origin with nothing to beat, and a first round that completes
  nothing is asked again, from what its searches had reached.
- The routes they wrote, of whichever orders, that are within `--near` of the soonest there is
  (the best route, or one of the round's own) are each trimmed, searched once more along
  themselves at `--beam` with the best routes of other orders as ways, and trimmed again, two
  side by side. On Donkey Kong's course the trimmer took three
  to six ticks from every route a pass had just been over, in six minutes, where a pass at half the
  cell size and twice the beam found none in fifty-five.
- Every round resumes from the reports of all the rounds before, with the refined routes as known.

The rounds are the cheap tier: every search in them is kept to what finds a course's routes within
the hour. They end at `--target` ticks, after `--idle` rounds in a row that kept nothing, at
`--rounds` or `--hours`. Short of the target, two dearer tiers follow if asked for, each on the
routes the rounds made and nothing else: `--deep`, one whole pass of the best few orders' routes
with every niche's best kept first (hours); then `--polish`, those routes a stretch at a time
(polish.py). What a run leaves is the account, its rounds' routes, the best route pared of
the inputs that do nothing (`pared.json`, pare.py) and one vocabulary (tidy).

 `course.json` in the output folder is the account: each round's searches, what they
kept and what refining made of it; `best.json` is the route. Run again on the same folder it goes
on from the rounds it finds there: a round cut short is not searched again, the routes its reports
had written are refined, and the next round resumes from them. `frame_course.py status DIR` prints
where a folder stands, the round under way included.
"""
import argparse
import json
import shutil
import subprocess
import sys
import pickle
import threading
import time
from pathlib import Path

import polish
import route as R
import tidy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BACK = 3            # breaks before the place a route's last pass first changed it that its next pass begins
SCREENS = 6         # narrow searches of a screen side by side
GAIN = 0.01         # a pass that gained this share of a route's ticks is worth another (frame_orders.GAIN)


def ticks_of(path):
    return len(json.loads(Path(path).read_text())['pads'])


PLANS = 60       # plans asked of throw_plan.py, of which a round takes those unlike each other
ALIKE = 0.12     # share of the pairs of targets in which two plans' orders differ for one to be searched after the other
PLANNED = 1.15   # how far past the best route's ticks a plan's first search may go
DEFERRED = 0.15  # how far behind the best a base a phase skipped may be and still be an escape's
SURVEYED = ('shots', 'commit', 'behind', 'aims', 'volleys', 'windows', 'shot_outcomes')   # what shot_survey writes to a vocabulary, per course
SURVEYS = tuple(key for key in SURVEYED if key not in ('shots', 'commit')) + ('relative', 'strikes', 'outcomes', 'launches', 'throws')   # and every other survey's
LATE_LEAD = 0.7   # the share of an order's targets down at the least, for a lead to make an ask a near miss (near_misses)


def run(tool, arguments, log):
    """One tool as a process of its own, its output to `log`: a handle to wait on."""
    with open(log, 'w') as out:
        return subprocess.Popen([sys.executable, '-B', str(HERE / tool), *map(str, arguments)], stdout=out, stderr=subprocess.STDOUT,
                                preexec_fn=tidy.tethered)


class Course:
    def __init__(self, args, run=run):
        self.args, self.run, self.out = args, run, args.output
        self.out.mkdir(parents=True, exist_ok=True)
        self.account = self.out / 'course.json'
        self.state = json.loads(self.account.read_text()) if self.account.exists() else {
            'case': str(args.case), 'seed': args.seed and str(args.seed), 'best': None, 'ticks': None, 'known': [], 'rounds': []}
        facts = R.start_facts(args.case)
        origin = facts['id']
        if (self.state.get('origin', origin) != origin or
                ('origin' not in self.state and R.start_argument(self.state['case']) != args.case)):
            raise ValueError('course output belongs to another origin')
        if args.seed and json.loads(args.seed.read_text()).get('origin') != origin:
            raise ValueError('seed route belongs to another origin')
        if 'origin' not in self.state:
            from frame_orders import read_report
            for path in self.reports():
                read_report(path, origin)
        self.state.update(origin=origin, **{mode: facts[mode] for mode in ('ibg', 'cstick', 'rng_codes')})
        self.save()
        # `known`: the routes refined so far, each with its order and ticks; `best` is the soonest of them.
        self.shared = ['--case', args.case, '--build-dir', args.build_dir, '--asset-root', args.asset_root]
        # The guide's options every search and pass is given alike.
        self.flags = [flag for flag, on in (('--lift', args.lift), ('--steer', args.steer), ('--drift', args.drift),
                                            ('--outcomes', args.outcomes), ('--chained', args.chained), ('--pin', args.pin)) if on] + \
                     (['--through-depth', args.through_depth] if args.through_depth else []) + \
                     (['--room', args.room] if args.room else []) + \
                     (['--worker-gb', round(args.memory / args.arena, 4)] if args.memory else []) + \
                     (['--intercept', '--intercept-step', args.intercept_step, '--intercept-span', args.intercept_span] if args.intercept else []) + \
                     (['--whole', args.whole] if args.whole else []) + (['--hold', args.hold] if args.hold else []) + (['--flown'] if args.flown else []) + (['--joint'] if args.joint else [])
        # The guide's tables, one copy between every search of the loop (geometry.keep).
        self.tables = ['--tables', self.out / 'tables']
        # A search reads and writes its vocabulary whole: each of those run at once has a copy of its own.
        self.vocabularies = [self.out / f'vocabulary-{letter}.pkl' for letter in 'abc']
        # (From the one this folder kept when a run of the loop last ended, else from the fighter's.)
        self.vocabulary = self.out / 'vocabulary.pkl'
        source = self.vocabulary if self.vocabulary.exists() else args.vocabulary
        for path in self.vocabularies:
            if source is not None and source.exists() and not path.exists():
                tidy.publish(path, source.read_bytes())
            if args.tether:
                # (Made here if it is not yet: every survey and search then presses what it was made for.)
                import frame_beam as F
                F.vocabulary_of(R.open_start(args.case), path, tether=True).save(path)

    def save(self):
        pending = self.account.with_suffix('.tmp')
        pending.write_text(json.dumps(self.state, indent=1))
        pending.replace(self.account)

    def reports(self):
        return sorted(self.out.glob('round-*/*/report.json'))

    def descended(self):
        """What earlier descents asked for, as a round's reports have it: for each, a report beside its searches, of the orders
        given up, by what they had reached.

        A round reads the rounds before it, and a descent's asks were forgotten with it. On Samus's course one of Peach's
        had targets 3 and 1 by a single throw from the start, sixty ticks sooner than any route, and was given up at its
        eighth for being slow over its middle: no round would have known."""
        made = []
        for log in sorted(self.out.glob('descent-*.log')):
            folder, rows = log.with_suffix(''), []
            for line in log.read_text().splitlines():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
            asked, searched = [row for row in rows if row.get('event') == 'tried' and row.get('ticks') is None], []
            given = {tuple(row['order']) for row in asked}
            for path in sorted(folder.glob('try-*.reached.json')):
                trace = Path(str(path).replace('.reached.json', '.log.jsonl'))
                order = next((json.loads(line).get('order') for line in trace.read_text().splitlines() if line.startswith('{"event": "start"')), None) if trace.exists() else None
                if order and tuple(order) in given:
                    searched.append({'order': order, 'first': None, 'again': [], 'route': None, 'gave': 'late', 'reached': str(path), 'descent': True})
            if searched:
                (folder / 'report.json').write_text(json.dumps({'origin': self.state['origin'], 'searched': searched, 'surveyed': []}) + '\n')
                made.append(folder / 'report.json')
        return made

    def searched(self, reports):
        """The soonest route of each order in some reports: {order: (ticks, path)}."""
        found = {}
        for report in reports:
            for entry in json.loads(report.read_text())['searched']:
                if entry.get('route') and entry.get('ticks') and Path(entry['route']).exists():
                    order = tuple(entry.get('found') or entry['order'])
                    found[order] = min(found.get(order, (1 << 30, '')), (entry['ticks'], entry['route']))
        return found

    def ways(self, order, count=3):
        """Ways for a pass along a route of `order`: the best route, the best of a few other orders, and
        what a few searches given up had reached."""
        found = self.searched(self.reports())
        for known in self.state['known']:
            found[tuple(known['order'])] = min(found.get(tuple(known['order']), (1 << 30, '')), (known['ticks'], known['route']))
        others = sorted(value for key, value in found.items() if key != tuple(order))[:count]
        # And what the last few searches given up had reached: the only ways there are to targets from
        # where no whole route has come to them.
        reached = [entry['reached'] for report in self.reports() for entry in json.loads(report.read_text())['searched']
                   if entry.get('reached') and Path(entry['reached']).exists()][-count:]
        return list(dict.fromkeys([*([self.state['best']] if self.state['best'] else []), *(path for _, path in others), *reached]))

    def orders(self, number, arena=None, kinds=None, pool=True):
        """A round's searches of orders, run to their end: what each was asked and how it ended."""
        args, folder = self.args, self.out / f'round-{number:02d}'
        folder.mkdir(exist_ok=True)
        # (A first round from nothing is three whatever the lanes: its picks are orders far apart, and with
        # two the third went unsearched, which on Samus's course was the soonest of them by forty ticks.)
        kinds = kinds or ('abc' if args.lanes == 3 or self.state['best'] is None else 'ac')
        common = [*self.shared, *self.tables, '--again', args.again, '--band', args.band, '--rough', args.rough, '--close', args.close,
                  *self.flags, *(['--phased'] if args.phased else []), *(['--rank-width', args.rank_width] if args.rank_width else []),
                  *(['--each', args.each] if args.each else []), '--beam', args.order_beam]
        known = [known['route'] for known in self.state['known'] if known['route'] != self.state['best']]
        # What the best order's first search from the origin came to over what has been made of it since:
        # the measure a first search of another order is given up against (frame_orders --raw).
        best = next((tuple(route['order']) for route in self.state['known'] if route['route'] == self.state['best']), None)
        firsts = [entry['first'] for report in self.reports() for entry in json.loads(Path(report).read_text())['searched']
                  if entry.get('first') and not entry.get('from') and tuple(entry.get('found') or entry['order']) == best]
        if firsts and self.state['ticks']:
            common += ['--raw', round(min(firsts) / self.state['ticks'], 3)]

        descents = self.descended()

        def resume():
            return [*(['--resume', *self.reports(), *descents] if self.reports() or descents else []), *(['--known', *known] if known else [])]

        arena = args.arena if arena is None else arena
        # (A first round's searches have no best to be given up against and hold the most states of any: --first-jobs of
        # them at once, the rest as those end, where the host has not the memory for all.)
        jobs = min(args.first_jobs or len(kinds), len(kinds)) if self.state['best'] is None else len(kinds)
        share = arena // jobs
        shares = {kind: share for kind in kinds}
        shares[kinds[0]] = arena - share * (jobs - 1)

        def stream(kind):
            """A later round's search on one share: the best move no other has claimed while any is hoped
            better than its base, then the model's picks; with --hope, `c` from beyond the moves and by hope alone."""
            return [*(['--beyond', '--hopeful'] if kind == 'c' and args.hope else []), '--arena', shares[kind], '--route', self.state['best'],
                    '--survey', args.survey, '--joins', args.joins, '--passes', args.passes, *(['--segments'] if args.segments else []), '--moves', args.moves, '--tries', args.tries, '--bases', args.bases, '--claims', folder / 'claims',
                    '--stop', folder / 'stop', *resume()]

        if pool:
            self.pool(share=True)
        kept = self.screen(folder, common, resume(), arena) if args.screen and self.state['best'] is not None else []
        afar = None
        if self.state['best'] is None:
            # (Without a seed, from the origin with nothing to beat; a round that completes nothing is asked so
            # again, resuming from what its searches given up had reached.)
            if args.seed or not args.apart:
                asked = {'a': [*(['--route', args.seed] if args.seed else []), '--seed', '--tries', args.first, '--arena', arena, *resume()]}
            else:
                # With nothing to go by, three orders far apart side by side, each the model's pick among
                # those unlike the others': which way round a course goes is settled by the first route
                # kept, and one first search says little of an order's worth.
                afar = lambda kind: ['--seed', '--tries', 1, '--arena', shares[kind], '--apart', args.apart, '--claims', folder / 'claims', *resume()]
                asked = {kind: afar(kind) for kind in kinds}
        else:
            # Three side by side, each with a third of the arena, sharing a folder of claims. (With the moves
            # to one search and the picks to another, a round in which no move was hoped better left a third
            # of the host idle. And picks all charged for their untried pairs stay by the orders known: an
            # order hoped at 656 with four pairs untried stood behind three hoped at 664 to 695 with two.)
            asked = {kind: stream(kind) + (['--ask', ','.join(map(str, kept[index]))] if index < len(kept) else [])
                     for index, kind in enumerate(kinds)}
        vocabulary = {kind: self.vocabularies['abc'.index(kind[0])] for kind in asked}
        waiting, running = list(asked), {}

        def start():
            while waiting and sum(process.poll() is None for process in running.values()) < jobs:
                name = waiting.pop(0)
                if name not in kinds and self.searched(path for path in self.reports() if path.parent.parent == folder):
                    # (Put down for a search that gave up, and an order has been completed since.)
                    del asked[name]
                    continue
                if afar:
                    # (Asked as it starts: one that waited its turn goes by what those before it met.)
                    asked[name] = afar(name[0])
                running[name] = self.run('frame_orders.py', [*common, *asked[name], '--output', folder / name, '--vocabulary', vocabulary[name]],
                                         folder / f'{name}.log')

        start()
        ended, refills, began = set(), 0, time.time()
        # (The first round's orders far apart are each searched to their end, to be set against one another.)
        # Once one of them has kept a route sooner than the best, the others are told to make no further
        # order: what is worth an hour of all three is the round after, begun from that route refined.
        while any(process.poll() is None for process in running.values()) or waiting:
            start()
            # And once the round has searched for --round-minutes: where every neighbouring order comes in
            # just behind the best, none is given up early and none ends the round. On Captain Falcon's
            # course nine did, eight of them whole and most of them twice, three and a half hours for
            # nothing kept.
            if not (folder / 'stop').exists() and ((self.state['best'] is not None or len(asked) == 1) and any((folder / name / 'best.json').exists() for name in running)
                                                   or (self.state['best'] is not None and time.time() - began > args.round_minutes * 60)):
                (folder / 'stop').write_text('')
            for name in [name for name, process in running.items() if process.poll() is not None and name not in ended]:
                ended.add(name)
                # A first round's search that gave up leaves the round an order short, and its share idle for as long as the others
                # take: hours, on a long course. Another order is searched in its place while none of the round has been completed.
                written = [folder / other / 'report.json' for other in running if (folder / other / 'report.json').exists()]
                if (afar and refills < args.refills and not (folder / 'stop').exists() and folder / name / 'report.json' in written
                        and any(entry.get('gave') for entry in json.loads((folder / name / 'report.json').read_text())['searched']) and not self.searched(written)):
                    refills += 1
                    again = f'{name[0]}-{refills}'
                    vocabulary[again], asked[again] = vocabulary[name], None
                    waiting.append(again)
                # A search that has made its orders while the others are still at theirs leaves its share of
                # the host idle until they end: on Zelda's course one gave up on its pick in minutes and its
                # third sat for most of an hour. Another takes its share, with what the round has learned.
                if (self.state['best'] is not None and refills < args.refills and not (folder / 'stop').exists()
                        and any(process.poll() is None for process in running.values())):
                    refills += 1
                    kind, again = name[0], f'{name[0]}-{refills}'
                    asked[again] = stream(kind)
                    vocabulary[again] = vocabulary[name]
                    running[again] = self.run('frame_orders.py', [*common, *asked[again], '--output', folder / again,
                                                                  '--vocabulary', vocabulary[again]], folder / f'{again}.log')
            time.sleep(args.poll)
        codes = [running[name].wait() for name in asked]
        failed = [str(folder / f'{name}.log') for name, code in zip(asked, codes) if code]
        if failed:
            print(json.dumps({'round': number, 'failed': failed}), flush=True)
        if len(failed) == len(codes):
            # Searches that all failed say nothing of the course, and the next round's would fail as they did.
            raise SystemExit(f'every search of round {number} failed: {failed[0]}')
        return {name: {'arguments': list(map(str, arguments)), 'exit': code} for (name, arguments), code in zip(asked.items(), codes)}

    def screen(self, folder, common, resume, arena):
        """The orders of many proposed that a narrow search of each finds soonest, as many as a round has
        searches for: [order].

        What an order comes to is known only by searching it, forty minutes at the beam that tells two
        orders apart, and the model's own figure for one says nothing (329 to 478 hoped of orders that
        came to 540 and over): a round asked two orders and looked at none. A search at a tenth of the
        beam is a ninth of the work. Of six orders on Samus's course it had the soonest soonest, by
        thirty ticks, and the rest in no order at all (the second soonest last): it finds an order that
        stands out and loses some that are merely good, which many looked at make up for."""
        args, out = self.args, folder / 'screen'
        out.mkdir(exist_ok=True)
        listed = self.run('frame_orders.py', [*common, '--route', self.state['best'], '--dry', '--passes', args.screen, '--moves', args.screen // 2,
                                              '--tries', 0, *(['--segments'] if args.segments else []), '--bases', args.bases, *resume,
                                              '--output', out / 'listed', '--vocabulary', self.vocabularies[0]], out / 'listed.log')
        listed.wait()
        rows = []
        for line in (out / 'listed.log').read_text().splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get('order') and row['order'] not in [known['order'] for known in rows]:
                rows.append(row)
        # Half by a route's path and half by the model's hope: neither kind's first few are the other's.
        passed, moved = [row for row in rows if row.get('passed')], [row for row in rows if not row.get('passed')]
        rows = (passed[:args.screen - min(len(moved), args.screen // 2)] + moved[:args.screen // 2])[:args.screen]
        # And the best order itself, from the earliest tick any of them parts from its route at: what a
        # narrow search makes of an order is set against what it makes of the one there is.
        best = next((known for known in self.state['known'] if known['route'] == self.state['best']), None)
        if best is not None and rows:
            rows.append({'order': list(best['order']), 'of': self.state['best'], 'from': min(row.get('from') or 0 for row in rows), 'reference': True})
        lanes = max(1, min(SCREENS, len(rows)))
        for start in range(0, len(rows), lanes):
            if (folder / 'stop').exists():
                break
            running = []
            for index, row in enumerate(rows[start:start + lanes], start):
                begun = ['--route', row['of'], '--from-tick', row['from']] if row.get('of') and row.get('from') else []
                running.append(self.run('frame_beam.py', [
                    *self.shared, *self.tables, *begun, '--order', ','.join(map(str, row['order'])), '--output', out / f'{index:02d}.json',
                    '--beam', args.screen_beam, '--arena', max(2, arena // lanes), '--scorers', 2, '--vocabulary', self.vocabularies[0], '--frozen',
                    '--limit', int(self.state['ticks'] * 1.4), *self.flags],
                    out / f'{index:02d}.out'))
            for process in running:
                process.wait()
        for index, row in enumerate(rows):
            log = out / f'{index:02d}.log.jsonl'
            last = json.loads(log.read_text().splitlines()[-1]) if log.exists() and log.stat().st_size else {}
            row['screened'] = last.get('ticks') if last.get('event') == 'end' else None
        (folder / 'screen.json').write_text(json.dumps(rows, indent=1) + '\n')
        found = sorted((row['screened'], row['order']) for row in rows if row['screened'] and not row.get('reference'))
        return [order for _, order in found[:args.lanes]]

    def unplanned(self, count):
        """The next `count` plans built round the fighter's throws that no round has searched, soonest first (throw_plan.py), each
        of an order at least ALIKE of its pairs from those before it: the soonest few are one plan with a place or two changed."""
        path = self.out / 'plans.json'
        if not path.exists():
            self.run('throw_plan.py', [*self.shared, '--vocabulary', self.vocabularies[0], '--output', path, '--count', PLANS], self.out / 'plans.log').wait()
        listed = json.loads(path.read_text())['plans'] if path.exists() else []

        def apart(one, other):
            place = {slot: index for index, slot in enumerate(other)}
            pairs = [(a, b) for index, a in enumerate(one) for b in one[index + 1:]]
            return sum(place[a] > place[b] for a, b in pairs) >= ALIKE * len(pairs)

        taken, found = [list(order) for order in self.state.get('planned', [])], []
        for plan in listed:
            if len(found) < count and all(apart(plan['order'], order) for order in taken):
                taken.append(plan['order'])
                found.append(plan)
        return found

    def planned(self, number, plans):
        """A round of searches of plans, --first-jobs at once, each its own report as a round's searches have theirs: from the
        origin, its throws from about where the plan has them."""
        import polish
        args, folder = self.args, self.out / f'round-{number:02d}'
        folder.mkdir(exist_ok=True)
        self.pool(share=True)
        lanes = max(1, min(args.first_jobs or 2, len(plans), len(self.vocabularies)))
        waiting, running = list(enumerate(plans)), {}
        while waiting or running:
            for lane in range(lanes):
                if lane in running and running[lane][0].poll() is not None:
                    _, plan, out = running.pop(lane)
                    route, reached, log = out / 'plan.json', out / 'plan.reached.json', out / 'plan.log.jsonl'
                    ticks = ticks_of(route) if route.exists() else None
                    entry = {'order': plan['order'], 'plan': plan['ticks'], 'own': True, 'first': ticks, 'again': [], 'ticks': ticks, 'route': str(route) if ticks else None}
                    if ticks:
                        entry['found'] = list(polish.breaks(args.case, args.build_dir, args.asset_root, route)[0])
                    elif reached.exists() and log.exists():
                        entry.update(gave='late', reached=str(reached))
                    (out / 'report.json').write_text(json.dumps({'origin': self.state['origin'], 'searched': [entry], 'surveyed': []}) + '\n')
                    self.state.setdefault('planned', []).append(plan['order'])
                    self.save()
                if lane not in running and waiting:
                    index, plan = waiting.pop(0)
                    out = folder / f'plan-{index}'
                    out.mkdir(exist_ok=True)
                    (out / 'plan-asked.json').write_text(json.dumps(plan) + '\n')
                    running[lane] = (self.run('frame_beam.py', [
                        *self.shared, *self.tables, '--order', ','.join(map(str, plan['claims'] if args.flown and plan.get('claims') else plan['order'])), '--throw-plan', out / 'plan-asked.json', '--output', out / 'plan.json',
                        '--beam', args.order_beam, '--arena', args.arena // lanes, '--vocabulary', self.vocabularies[lane], *self.flags,
                        *(['--limit', int(self.state['ticks'] * PLANNED)] if self.state['ticks'] else [])], out / 'plan.out'), plan, out)
            time.sleep(args.poll)

    def candidates(self, number):
        """The routes of a round worth refining, soonest first: the soonest of each order that is within
        `--near` of the soonest route there is, the round's own among them. The best route has been
        trimmed and searched wider and a round's routes have not, which has been worth fifteen ticks
        in seven hundred."""
        refined = {}
        for known in self.state['known']:
            refined[tuple(known['order'])] = min(known['ticks'], refined.get(tuple(known['order']), 1 << 30))
        # (Not a route of an order already refined to as soon: that order has had its turn.)
        # (And the round before's, where its searches ran beside its pass and ended after this was asked of it.)
        rounds = [number] + [entry['round'] for entry in self.state['rounds'][-1:] if entry.get('beside')]
        found = sorted((ticks, path, list(order)) for order, (ticks, path) in
                       self.searched(sorted(report for known in rounds for report in (self.out / f'round-{known:02d}').glob('*/report.json'))).items()
                       if ticks < refined.get(order, 1 << 30))
        # The seed is a route of its own order like any other: one already refined elsewhere is sooner
        # than what a round's searches of other orders complete, and they keep nothing (Kirby's course,
        # from an 877-tick seed), which leaves the route most worth a pass without one.
        for report in sorted((self.out / f'round-{number:02d}').glob('*/report.json')):
            told = json.loads(report.read_text())
            if self.args.seed and told.get('route') and Path(told['route']).resolve() == Path(self.args.seed).resolve() and told.get('order') \
                    and ticks_of(told['route']) < refined.get(tuple(told['order']), 1 << 30):
                # (By its own ticks: the report's estimate is the model's, which knows no pair yet, and put Bowser's 898 at
                # 383, a bar no route of the round was near.)
                found = sorted([*found, (ticks_of(told['route']), told['route'], list(told['order']))])
                break
        bar = min([self.state['ticks'] or 1 << 30, *(ticks for ticks, _, _ in found)])
        near = [route for route in found if route[0] * self.worth() <= bar * (1 + self.args.near)]
        return [*self.due(), *self.stale(), *near][:self.args.refines]

    def worth(self):
        """What refining has made of the best route's order on this course, as a share of the route its
        search first kept (1.0 before any has been refined).

        A round's route is as its search left it and the best has been trimmed and passed, more than
        once: held to `--near` of the best as they stand, an order is turned away for being unrefined.
        On Ice Climbers' course the best order's own first route was 920 ticks and refined to 870, so
        no other order's first route within 6 percent of 870 could have been its like; on Fox's and
        Pikachu's the order that won was the round's runner-up before refining. A round's routes are
        judged by what they would come to if refining were worth to them what it was to the best."""
        best = next((known for known in self.state['known'] if known['route'] == self.state['best']), None)
        if best is None or not self.state['ticks']:
            return 1.0
        first = max((row['steps'][0] for entry in self.state['rounds'] for row in entry['refined']
                     if row['order'] == best['order'] and row['steps']), default=self.state['ticks'])
        return min(1.0, self.state['ticks'] / first)

    def due(self):
        """The best route as a route to refine, with the beam to pass it at, while there is a pass of it
        still to make; else nothing. A round refines its own routes, and a pass of a 741-tick route on
        Zelda's course came to 729 with nothing searching that route after it; passed again, it came to
        720.

        A pass at the usual beam while the best's own pass gained a hundredth of it, and again whenever a round
        has searched orders since the best was last passed: a pass reads what the searches have learned
        (the vocabulary), and those of a round that kept no route learn all the same. On Pichu's course
        a pass made 619 of a 621-tick route, two rounds of orders kept nothing, and the next pass of that
        route, of whatever kind, made 606: thirteen ticks the loop reached only because its dearer tier
        happened to pass the route once more. Else one at twice the beam of the widest pass made from
        it, up to --wide-beam: a wider beam is the next effort once the cheaper has found nothing (one
        of 3000 on the climb on Zelda's course found seven ticks the passes at 1000 had not)."""
        best, entries = self.state['best'], self.state['rounds']
        rows = [(entry, row) for entry in entries for row in entry['refined']]
        last = next(((entry, row) for entry, row in rows if row['route'] == best), None)
        if not last:
            return []
        passed = [entry['round'] for entry, row in rows if row.get('from') == best]
        made = [row.get('beam', self.args.beam) for _, row in rows if row.get('from') == best]
        # (Once: a route a pass has made nothing of is passed again for what the searches since have
        # learned no more than it was the first time. On Samus's course three passes of Pichu's 536,
        # four hours between them, each came to 536.)
        learned = self.args.relearn and not passed and any(entry.get('asked') for entry in entries if entry['round'] > last[0]['round'])
        if learned or (not made and last[1]['steps'][1] - last[1]['steps'][2] >= GAIN * last[1]['steps'][1]):
            beam = self.args.beam
        else:
            widest = max(made, default=self.args.beam)
            beam = min(2 * widest, self.args.wide_beam)
            if beam <= widest:
                return []
        return [(self.state['ticks'], best, last[1]['order'], beam)]

    def stale(self):
        """The soonest refined route of another order than the best's, within --stale of the best, that has
        not been passed since the best was made; else nothing. A pass goes by the other routes' ways to
        each target, and one made before the best existed had none of its ways: on Zelda's course an
        order much as the records run it was refined once, at 734, and the right-side climb onto the
        middle platform that a later route made in 196 ticks it went on taking from the left in 210."""
        rows = [(entry['round'], row) for entry in self.state['rounds'] for row in entry['refined']]
        best = self.state['best']
        made = next((number for number, row in rows if row['route'] == best), None)
        if made is None:
            return []
        order = next(row['order'] for _, row in rows if row['route'] == best)
        soonest = {}
        for number, row in rows:
            key = tuple(row['order'])
            if row['steps'][-1] <= self.state['ticks'] * (1 + self.args.stale) and key != tuple(order):
                soonest[key] = min(soonest.get(key, (1 << 30, '')), (row['steps'][-1], row['route']))
        # Or refined in fewer rounds than the best's order has been: a round's passes have been worth five
        # ticks and more to each order they were given on Ice Climbers' course, where an order of another
        # shape altogether stood two ticks behind the best after one round to the best's two, and the
        # loop went on passing the best.
        rounds = lambda key: len({number for number, row in rows if tuple(row['order']) == key})
        for ticks, route in sorted(soonest.values()):
            passed = max(number for number, row in rows if row['route'] == route or row.get('from') == route)
            key = next(tuple(row['order']) for _, row in rows if row['route'] == route)
            if passed < made or rounds(key) < rounds(tuple(order)):
                return [(ticks, route, list(key))]
        return []

    def trims(self, routes, outputs):
        """Each route trimmed to its output, side by side: the sooner of the two, for each."""
        asked = [(route, output) for route, output in zip(routes, outputs)
                 if not output.exists()]        # (it does where the loop was stopped after this step and run again)
        running = [self.run('trim.py', [*self.shared, '--route', route, '--output', output, '--techniques',
                                        '--workers', max(1, self.args.workers // len(asked))], output.with_suffix('.log'))
                   for route, output in asked]
        for process in running:
            process.wait()
        return [output if output.exists() and ticks_of(output) < ticks_of(route) else Path(route)
                for route, output in zip(routes, outputs)]

    def refine(self, routes, number, each=None, arena=None, whole=False, pool=True):
        """A round's routes (each its ticks, path and order) trimmed, searched once more along themselves
        with other routes as ways, and trimmed again, side by side on shares of the arena: for each,
        the route this came to and its ticks after each step. A pass reads a vocabulary and writes none
        (frame_beam --frozen): made again, it is the same pass.

        A route refined alone is searched twice, side by side, from two seeds: two searches of one
        stretch differ by more than a pass finds (a pair at 45 ticks in one and 61 in the next), and
        half the arena each costs a pass little, its director being what it waits on. The second
        reckons a state one target further, from the side of its next target it is on (--depth): on
        Zelda's course passes that climbed onto the middle platform sooner landed on the edge away from
        the targets after it and paid the lead back, and of three passes of a 733-tick route, the usual,
        one keeping a stage's states longer (--wide-delta 60, about 2.7 times the states and the time)
        and one so, only the last gained (726)."""
        args, names = self.args, [self.out / f'refined-{number:02d}-{index}' for index in range(len(routes))]
        arena = args.arena if arena is None else arena
        each = args.each if each is None else each
        steps = [[ticks] for ticks, _, _, *_ in routes]
        beams = [beam[0] if beam else args.beam for _, _, _, *beam in routes]
        trimmed = self.trims([path for _, path, _, *_ in routes], [Path(f'{name}.trim.json') for name in names])
        jobs = [(index, Path(f'{name}.pass.json'), 0, []) for index, name in enumerate(names)]
        # (A wider beam's pass is made alone: two of them side by side, one with the wider margin, would
        # hold some fifteen thousand states.)
        if len(routes) == 1 and beams[0] == args.beam:
            jobs.append((0, Path(f'{names[0]}.pass-b.json'), 1, [*(['--delta', args.wide_delta] if args.wide_delta else []),
                                                                 *(['--through-depth', args.depth] if args.depth > 2 else [])]))
        running = []
        # (A pass that found nothing sooner writes no route: its log says whether it was made. Those still
        # to make share the arena: a loop run again after one of two had ended gave the other half.)
        made = lambda output: output.exists() or (output.with_suffix('.log.jsonl').exists()
                                                  and '"event": "end"' in output.with_suffix('.log.jsonl').read_text())
        left = max(1, sum(not made(output) for _, output, _, _ in jobs))
        if pool:
            self.pool(share=True)
        for index, output, seed, wide in jobs:
            ways, vocabulary = self.ways(routes[index][2]), self.vocabulary
            if not made(output):
                running.append(self.run('frame_beam.py', [
                    *self.shared, *self.tables, '--route', trimmed[index], '--output', output, '--band', args.band, '--beam', beams[index],
                    '--arena', arena // left, '--seed', seed, '--vocabulary', vocabulary, '--frozen',
                    *([] if whole else self.resumed(routes[index][1], trimmed[index])),
                    *self.flags, *(['--each', each] if each else []), *wide,
                    *(['--ways', *ways] if ways else [])], output.with_suffix('.out')))
        for process in running:
            process.wait()
        # A pass writes a route only if it is sooner; each that is, is trimmed again, and the soonest kept.
        sooner = [(index, output) for index, output, _, _ in jobs if output.exists() and ticks_of(output) < ticks_of(trimmed[index])]
        again = self.trims([output for _, output in sooner], [Path(str(output).replace('.pass', '')) for _, output in sooner])
        final, passed = list(trimmed), [ticks_of(route) for route in trimmed]
        for (index, output), route in zip(sooner, again):
            passed[index] = min(passed[index], ticks_of(output))
            if ticks_of(route) < ticks_of(final[index]):
                final[index] = route
        for index, row in enumerate(steps):
            row += [ticks_of(trimmed[index]), passed[index], ticks_of(final[index])]
        return list(zip(final, steps))

    def resumed(self, route, trimmed):
        """Where a pass of a route begins, as frame_beam's arguments: BACK breaks before the place the pass
        that made the route first changed what it was given; from the origin for a route no pass has made.

        A pass searches a route whole, and what the last one left alone the next mostly leaves alone too:
        of six passes of one route on Marth's course (Mario's, 682 ticks to 598) none changed a tick
        before the 168th, and the later ones first changed the 266th to the 520th, each having searched
        the opening again for an hour's third. It is not all of it: one of the six changed a tick a
        hundred before where its predecessor had. The loop's dearer tier passes a route whole."""
        if not self.args.partial:
            return []
        made = next((row for entry in self.state['rounds'] for row in entry['refined'] if row['route'] == str(route)), None)
        if made is None or not Path(made['from']).exists():
            return []
        before, after = (json.loads(Path(path).read_text())['pads'] for path in (made['from'], route))
        changed = next((tick for tick, (one, other) in enumerate(zip(before, after)) if one != other), None)
        if changed is None:
            return []
        _, breaks = polish.breaks(self.args.case, self.args.build_dir, self.args.asset_root, Path(trimmed))
        past = sum(1 for tick in breaks if tick <= changed)
        return ['--from-tick', breaks[past - BACK - 1]] if past > BACK else []

    def survey(self, tool, arguments, log):
        """One of the surveys made before the first round. A search goes on without what a survey would have told it, and nothing in
        its result says so: one that failed ends the loop."""
        code = self.run(tool, arguments, log).wait()
        if code:
            raise SystemExit(f'{tool} ended with {code}: see {log}')

    def cycles(self):
        """The course's moving targets surveyed by phase (window_survey.py) into every copy of the vocabulary,
        once: without it a search prices a moving target as if it stood at every place of its travel at once."""
        first = self.vocabularies[0]
        windows = (pickle.loads(first.read_bytes()).get('windows') or {}).get(self.state['origin']) if first.exists() else None
        # (Surveyed again for --outcomes where the survey kept no ways out.)
        if windows is not None and (not self.args.outcomes or all(entry.get('outcomes') for entry in windows.values())):
            return
        self.survey('window_survey.py', [*self.shared, '--vocabulary', first, '--arena', self.args.arena,
                                         *(['--grain', self.args.cycle_grain] if self.args.cycle_grain else []),
                                         *(['--every', self.args.cycle_every] if self.args.cycle_every else []),
                                         *(['--phases', self.args.cycle_phases] if self.args.cycle_phases else []),
                                         *(['--follow'] if self.args.outcomes else [])], self.out / 'cycles.log')
        for path in self.vocabularies[1:]:
            tidy.publish(path, first.read_bytes())

    def shots(self):
        """Where the fighter's projectiles break each target from, and how long firing holds it (shot_survey.py),
        into every copy of the vocabulary, once. A fresh vocabulary knows only the shots its own searches
        happened to fire, and nothing of what firing costs: priced by flight alone, and with no fighter set
        aside while a projectile flies. Mario's from-nothing runs on Marth's course had 67 places and no
        commit where the survey gives 1,439 and 43 ticks held; Pichu's on Samus's, 648 and none."""
        first = self.vocabularies[0]
        kept = pickle.loads(first.read_bytes()) if first.exists() else {}
        # (Surveyed again for --outcomes where the survey did not follow its presses.)
        if self.state['origin'] in (kept.get('commit') or {}) and (not self.args.outcomes or self.state['origin'] in (kept.get('shot_outcomes') or {})):
            return
        self.survey('shot_survey.py', [*self.shared, '--vocabulary', first, '--arena', self.args.arena], self.out / 'shots.log')
        if not first.exists():
            return      # a fighter that fires nothing, of which nothing is known yet: the survey had nothing to keep
        surveyed, origin = pickle.loads(first.read_bytes()), self.state['origin']
        for path in self.vocabularies[1:]:
            # Only what the survey wrote: each copy keeps the kinds its own searches learned.
            other = pickle.loads(path.read_bytes()) if path.exists() else {}
            for key in SURVEYED:
                if origin in (surveyed.get(key) or {}):
                    other.setdefault(key, {})[origin] = surveyed[key][origin]
            tidy.publish(path, pickle.dumps(other))

    def throws(self):
        """How the fighter comes by the items it can throw, and where each throw of one breaks each target from
        (throw_survey.py), into every copy of the vocabulary, once. Nothing for a fighter that comes by none."""
        first, origin = self.vocabularies[0], self.state['origin']
        if first.exists() and origin in (pickle.loads(first.read_bytes()).get('throws') or {}):
            return
        self.survey('throw_survey.py', [*self.shared, '--vocabulary', first, '--arena', self.args.arena, *(['--grain', self.args.throw_grain] if self.args.throw_grain else [])],
                 self.out / 'throws.log')
        surveyed = pickle.loads(first.read_bytes())
        for path in self.vocabularies[1:]:
            other = pickle.loads(path.read_bytes()) if path.exists() else {}
            other.setdefault('throws', {})[origin] = surveyed['throws'][origin]
            tidy.publish(path, pickle.dumps(other))

    def strikes(self):
        """Where each of the fighter's attacks breaks each target that stands still, and where it leaves the
        fighter (strike_survey.py), into every copy of the vocabulary, once. Without them a target under a
        thin floor is priced round the floor's end: on Marth's course every search of Mario's took target 5
        from below with his jumps spent, where the records land on the floor and down air through it."""
        first, origin = self.vocabularies[0], self.state['origin']
        if first.exists() and origin in (pickle.loads(first.read_bytes()).get('outcomes') or {}):
            return
        self.survey('strike_survey.py', [*self.shared, '--vocabulary', first, '--arena', self.args.arena], self.out / 'strikes.log')
        surveyed = pickle.loads(first.read_bytes())
        for path in self.vocabularies[1:]:
            other = pickle.loads(path.read_bytes()) if path.exists() else {}
            for key in ('strikes', 'outcomes'):
                other.setdefault(key, {})[origin] = surveyed[key][origin]
            tidy.publish(path, pickle.dumps(other))

    def launches(self):
        """Where touching the course throws the fighter, and where it can act again (launch_survey.py), into
        every copy of the vocabulary, once: the guide's ways by them (frame_beam --launches). On
        Ganondorf's course the walls and ceiling hurt, and the best route rode the right wall's throw."""
        first, origin = self.vocabularies[0], self.state['origin']
        if first.exists() and origin in (pickle.loads(first.read_bytes()).get('launches') or {}):
            return
        self.survey('launch_survey.py', [*self.shared, '--vocabulary', first, '--arena', self.args.arena, '--ticks', self.args.launch_ticks],
                 self.out / 'launches.log')
        surveyed = pickle.loads(first.read_bytes())
        for path in self.vocabularies[1:]:
            other = pickle.loads(path.read_bytes()) if path.exists() else {}
            other.setdefault('launches', {})[origin] = surveyed['launches'][origin]
            tidy.publish(path, pickle.dumps(other))

    def main(self):
        args, started, idle, longest, first = self.args, time.time(), 0, 0.0, None
        # A round is begun only with room for one as long as the longest so far, and the dearer tiers
        # only inside the hours: the hours are what an unattended run is trusted to cost. The first
        # round is not the measure once there is another: it searches from the seed and is the longest
        # by half again (on Pikachu's course 184 minutes, which left no round begun in the 176 after
        # it); alone, half of it is.
        room = lambda needed=0.0: time.time() - started + needed < args.hours * 3600
        tidy.mortal()
        tidy.sweep()
        if args.cycles or args.outcomes:
            self.cycles()
        if args.shots:
            self.shots()
        if args.throws:
            self.throws()
        if args.strikes or args.outcomes:
            self.strikes()
        if args.launch_survey:
            self.launches()
        while len(self.state['rounds']) < args.rounds and idle < args.idle and room(longest):
            if args.target and self.state['ticks'] and self.state['ticks'] <= args.target:
                break
            plans = self.unplanned(args.plans) if args.plans and args.throws and (idle or not self.state.get('planned')) else []
            if plans:
                # The first round, for a fighter whose throws say more of the course than the ways between its targets, and
                # again once a round has kept nothing, while there are plans left.
                number, began = max((int(path.name.split('-')[1]) for path in self.out.glob('round-*')), default=0) + 1, time.time()
                self.planned(number, plans)
                entry, near = {'round': number, 'best': self.state['ticks'], 'asked': None, 'plans': [plan['order'] for plan in plans], 'refined': []}, self.candidates(number)
                idle = 0 if self.keep(entry, near, self.refine(near, number) if near else [], began) else idle + 1
                continue
            if args.noise and idle and self.state['best'] is not None and self.state.get('noised') != self.state['best'] and room(longest):
                # A round that kept nothing: the best order searched again with ranking noise, once for each best
                # route. On Game & Watch's stalled 369 of Ganondorf's course six such searches of six came sooner
                # (352 to 366), where the same search with another seed or a wider beam came to 369 again.
                folders = sorted(int(path.name.split('-')[1]) for path in self.out.glob('round-*'))
                number, began, before = max(folders, default=0) + 1, time.time(), self.state['best']
                (self.out / f'round-{number:02d}').mkdir()
                near = self.noise(number)
                entry = {'round': number, 'best': self.state['ticks'], 'asked': None, 'noise': [row[1] for row in near], 'refined': []}
                if self.keep(entry, near, self.refine(near, number) if near else [], began):
                    idle = 0
                self.state['noised'] = before
                self.save()
                continue
            due = args.descend and self.state['rounds'] and self.descent_due() and self.state['best'] is not None
            # As many of a phase's descents as there is time for. (Held to time for all of them, two loops of 5.5 h that asked for
            # three of 2.5 made none, and said nothing.)
            fit = int((args.hours * 3600 - (time.time() - started)) // (args.descend_hours * 3600)) if due and args.descend_hours else args.descend
            if due and fit < 1 and not self.state.get('undescended'):
                self.state['undescended'] = True
                self.save()
                print(json.dumps({'descent': 'no time left for one', 'hours': args.hours, 'descend_hours': args.descend_hours}), flush=True)
            if due and fit >= 1:
                # Before any round of the model's neighbours: the soonest orders each bettered by the search
                # itself (order_descent.py), and what comes of them refined as a round's routes are. (Asked
                # before a round and not after one, so that a loop resumed after its first round descends
                # next, as one run through would.)
                if self.descend(most=fit):
                    idle = 0
                continue
            if args.descend and args.escape and self.state.get('phases') and not self.state.get('escaped') and self.state['best'] is not None \
                    and room(args.descend_hours * 3600):
                # Descents done: once, from the asks that led the floor most and were given up.
                # Bases a phase passed over for being far behind come first: skipped while a descent was
                # gaining, they are the other ways down once none is (Pichu's 604 on Samus's course, of the
                # family that came down to 509 there before).
                done = [row['order'] for row in self.state.get('descended', []) if row.get('folder')]
                # (Not one far behind: Pichu's skipped 604 stood 15% behind the best and came down to 509 there before;
                # Ganondorf's 686 and 704 (65%) and Mario's 753 and 756 (19%) were five hours each of nothing.)
                deferred = [row['order'] for row in self.state.get('descended', []) if row.get('skipped') and row['order'] not in done
                            and row['ticks'] <= self.state['ticks'] * (1.0 + DEFERRED)]
                # As many as there are whole descents' hours left for: held to all of them, an escape began in
                # no run whose descents had used the hours (Mario on Marth's course: 5.5 left of the 7.5 asked).
                fits = int((args.hours * 3600 - (time.time() - started)) // (args.descend_hours * 3600))
                picks = list(dict.fromkeys(map(tuple, deferred + self.near_misses(args.escape))))[:max(1, min(args.escape, fits))]
                self.state['escaped'] = [list(order) for order in picks] or [[]]
                self.save()
                if self.state['escaped'] != [[]] and self.descend(escapes=self.state['escaped']):
                    idle = 0
                continue
            if args.descend and args.after_descent >= 0 and self.state.get('phases') and self.state.get('after', 0) >= args.after_descent:
                # Descents are done: what is left goes to the dearer tiers, not to the model's picks.
                break
            folders = sorted(int(path.name.split('-')[1]) for path in self.out.glob('round-*'))
            cut = [number for number in folders if number not in {entry['round'] for entry in self.state['rounds']}]
            began, idle = time.time(), idle + 1
            # A round whose searches were cut short (the loop was stopped) is not asked again: what they
            # wrote is refined, and the next round resumes from their reports.
            number = cut[0] if cut else max(folders, default=0) + 1
            # A best route due another pass has it first, in a round of its own: what the round's searches
            # would go from is then the route that pass makes.
            again = not cut and bool(self.due() or self.stale())
            # A seed is the route there is: its pass is made beside the first round's searches, as a best
            # route's is, and not after them. (Given the whole host first, three of the model's own
            # orders, each searched and searched again, were four hours before a seed's pass began.)
            seeded = bool(args.seed) and self.state['best'] is None and not cut and args.beside and not self.state['rounds']
            if again:
                (self.out / f'round-{number:02d}').mkdir()
            if seeded:
                import polish
                self.pool(share=True)
                box, folder = {}, self.out / f'round-{number:02d}'
                folder.mkdir(exist_ok=True)
                lane = threading.Thread(target=lambda: box.update(asked=self.orders(number, arena=args.arena // 2, kinds='a', pool=False)))
                lane.start()
                entry = {'round': number, 'best': None, 'asked': None, 'beside': True, 'refined': []}
                near = [(ticks_of(args.seed), str(args.seed), list(polish.breaks(args.case, args.build_dir, args.asset_root, args.seed)[0]))]
                refined = self.refine(near, number, arena=args.arena - args.arena // 2, pool=False)
                (folder / 'stop').write_text('')
                lane.join()
                entry['asked'] = box.get('asked')
                kept = self.keep(entry, near, refined, began)
            elif again and args.beside:
                # The best route's pass and a round's searches of orders, side by side on half the arena
                # each: a search's director is what it waits on, and two at half the workers do most of
                # what each would with them all. A round to the pass alone left half the host idle, and
                # the orders unsearched for as long as passes went on gaining: on Marth's course one of
                # Mario's first nine rounds searched any.
                self.pool(share=True)
                box, folder = {}, self.out / f'round-{number:02d}'
                lane = threading.Thread(target=lambda: box.update(asked=self.orders(number, arena=args.arena // 2, kinds='ac' if args.lanes == 3 else 'a', pool=False)))
                lane.start()
                entry = {'round': number, 'best': self.state['ticks'], 'asked': None, 'beside': True, 'refined': []}
                near = self.candidates(number)
                refined = self.refine(near, number, arena=args.arena - args.arena // 2, pool=False)
                (folder / 'stop').write_text('')
                lane.join()
                entry['asked'] = box.get('asked')
                kept = self.keep(entry, near, refined, began)
            else:
                entry = {'round': number, 'best': self.state['ticks'], 'asked': None if cut or again else self.orders(number), 'refined': []}
                near = self.candidates(number)
                kept = self.keep(entry, near, self.refine(near, number), began)
            if kept:
                idle = 0
            took = time.time() - began
            if self.state.get('phases'):
                self.state['after'] = self.state.get('after', 0) + 1
                self.save()
            first, longest = (took, took / 2.0) if first is None else (first, max(took, longest if longest != first / 2.0 else 0.0))
        self.take()
        short = lambda: not (args.target and self.state['ticks'] and self.state['ticks'] <= args.target)
        if args.deep and self.state['ticks'] and short() and room():
            self.deep()
        if args.polish and self.state['ticks'] and short() and room():
            self.polish()
        self.pare()
        self.tidy()
        return self.state

    def noise(self, number):
        """The best route's order searched again from --noise seeds with ranking noise (frame_beam --soft, --heat),
        one after another on the whole arena: [(ticks, path, order)] of those that came sooner than the best.

        A loop stalls where every search and pass made from its best route is the same search again: the
        beam cuts by the same merits, and what its merits put behind never comes through. A share of the
        beam drawn at random by merit keeps some of that, and from another seed, other of it."""
        args, best = self.args, next(known for known in self.state['known'] if known['route'] == self.state['best'])
        found = []
        for seed in range(1, args.noise + 1):
            output = self.out / f'round-{number:02d}' / f'noise-{seed}.json'
            ways = self.ways(best['order'])
            self.run('frame_beam.py', [
                *self.shared, *self.tables, '--order', ','.join(map(str, best['order'])), '--output', output, '--beam', args.order_beam,
                '--arena', args.arena, '--seed', seed, '--soft', args.noise_soft, '--heat', args.noise_heat,
                '--vocabulary', self.vocabulary, '--frozen', *self.flags, *(['--ways', *ways] if ways else [])],
                output.with_suffix('.out')).wait()
            if output.exists() and ticks_of(output) < self.state['ticks']:
                found.append((ticks_of(output), str(output), list(best['order'])))
        return sorted(found)

    def own(self, order):
        """The soonest route held of `order` itself, as a way: ways() leaves an order's own routes out, being
        made for a pass along one, and a descent from any base but the best then searched it by the others'
        ways alone (Pichu's 604 order on Samus's course: nine targets at 617)."""
        found = self.searched(self.reports())
        for known in self.state['known']:
            found[tuple(known['order'])] = min(found.get(tuple(known['order']), (1 << 30, '')), (known['ticks'], known['route']))
        held = found.get(tuple(order))
        return [held[1]] if held and held[1] and Path(held[1]).exists() else []

    def near_misses(self, count):
        """The orders earlier descents asked for that led their base most somewhere and were given up:
        by the most ticks they stood ahead of the base at any stage with the same targets broken.

        A descent comes to a floor of single moves. On Mewtwo's course Ganondorf's 412 was the floor of a
        phase whose asks led it by twenty to forty ticks mid-route (the same eight targets broken 22 ticks
        sooner) and lost it on the last few: each is a route begun better than the floor and ended worse,
        whose own neighbours were never asked."""
        bases, leads = set(), {}
        for log in sorted(self.out.glob('descent-*.log')):
            base = None
            for line in log.read_text().splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get('event') == 'base':
                    base = tuple(row['order'])
                    bases.add(base)
                    # (A lead over a base far behind the best is no lead over the best.)
                    near = row.get('ticks') is not None and self.state['ticks'] is not None and \
                        row['ticks'] <= self.state['ticks'] * (1.0 + max(self.args.descend_near, 0.02))
                elif row.get('event') == 'tried' and row.get('ticks') is None and base is not None and near:
                    order = tuple(row['order'])
                    # (Only where the two have the same targets broken: inside the run a move disturbs they differ.
                    # And only late in the order: a lead with three targets down is where the fighter went first,
                    # not how the route ends; leads made early were given back by the end on both Ganondorf's
                    # and Mario's courses, in polish and descents alike.)
                    lead = max((ahead - tick for stage, (tick, ahead) in row['stages'].items()
                                if tick is not None and ahead is not None and int(stage) >= LATE_LEAD * len(order)
                                and set(order[:int(stage)]) == set(base[:int(stage)])), default=0)
                    leads[order] = max(lead, leads.get(order, 0))
        ranked = sorted((-lead, order) for order, lead in leads.items() if lead > 0 and order not in bases)
        return [list(order) for _, order in ranked[:count]]

    def descend(self, escapes=None, most=None):
        """The soonest few orders there are, each bettered a move at a time by order_descent.py for
        --descend-hours, and the routes that come of it refined. True if the best route is then one of them.

        A round's searches are of the orders the model hopes most of, and its hope is a sum of pairs
        that no route runs: from nothing on Samus's course the loop stood at 536 for seven hours with
        an order at 506 never asked for, and the descent from one of the model's own picks came to 498
        in four. More than one order, because each comes down to a floor of its own (498 and 509 there)."""
        import polish
        args, sooner = self.args, False
        # (Each phase's descents after the first go on from where the earlier ones left off: what they
        # tried is not asked again, and their routes, refined since, are the ways.)
        earlier = [Path(row['folder']).with_suffix('.log') for row in self.state.get('descended', []) if row.get('folder')]
        self.state.setdefault('descended', [])
        if escapes is None:
            self.state['phases'] = self.state.get('phases', 0) + 1
        self.save()
        self.pool()
        # (Of every order a route is held of, refined or as a round's search left it.)
        held = {tuple(order): ticks for ticks, _, order in self.soonest()}
        for order, (ticks, _) in self.searched(self.reports()).items():
            held[order] = min(ticks, held.get(order, ticks))
        done = len(self.state['descended'])
        # (The folder of an earlier descent that ended on each order, the last of them.)
        ended = {}
        for row in self.state['descended']:
            log = Path(row['folder']).with_suffix('.log') if row.get('folder') else None
            for line in (log.read_text().splitlines() if log and log.exists() else ()):
                if '"event": "end"' in line:
                    ended[tuple(json.loads(line)['order'])] = row['folder']
        # (A later phase goes on from the best order alone: the others' floors were met in the first.)
        bases = min(args.descend, most or args.descend) if self.state['phases'] == 1 else 1
        chosen = sorted((ticks, list(order)) for order, ticks in held.items())[:bases]
        if escapes is not None:
            # (Held to the best route: what one comes to is kept only if it is sooner than that.)
            chosen = [(self.state['ticks'], order) for order in escapes]
        for index, (ticks, order) in enumerate(chosen, done):
            if escapes is None and sooner and args.descend_near and self.state['ticks'] and ticks > self.state['ticks'] * (1.0 + args.descend_near):
                # A base left far behind by a descent before it in this phase: its hours go to the next phase,
                # from the best order. (Only once a descent has gained: Pichu's 541 on Samus's course gave
                # nothing, and the bases behind it are then the only other ways down.) (On Samus's course a base 5% behind the best came down to the better
                # floor, 509 against 524; on Mewtwo's, Ganondorf's 551 and 651 stood 9 and 29% behind a 505.)
                self.state['descended'].append({'order': order, 'ticks': ticks, 'came': None, 'skipped': True})
                self.save()
                continue
            began, folder = time.time(), self.out / f'descent-{index + 1:02d}'
            self.run('order_descent.py', [*self.shared, '--output', folder, '--vocabulary', self.vocabulary, '--order', ','.join(map(str, order)),
                                          '--hours', args.descend_hours, '--arena', args.arena, '--jobs', args.descend_jobs, '--turned', args.descend_turned,
                                          '--stale', args.descend_stale, *(['--both'] if args.descend_both else []),
                                          *(['--suffixes'] if args.descend_suffixes else []),
                                          *(['--known', self.out] if args.descend_known else []),
                                          *(['--ways', *self.own(order), *self.ways(order, args.descend_ways)] if args.descend_ways else []),
                                          *(['--tried', *map(str, [path for path in earlier if path.exists()])] if earlier else []),
                                          *(['--resume-base', ended[tuple(order)]] if tuple(order) in ended else []), '--',
                                          *self.flags, *(['--beam', args.descend_beam] if args.descend_beam else [])], self.out / f'{folder.name}.log').wait()
            best = folder / 'best.json'
            came = ticks_of(best) if best.exists() else None
            log = self.out / f'{folder.name}.log'
            if came is not None and came >= ticks and log.exists() and log.read_text().count('"event": "base"') < 2:
                # Its best is its base, which is the route it began from searched again by the same ways: a
                # pass of it is the pass that route already had. (An hour of passes of the 412 on Mewtwo's
                # course, after a descent that kept nothing.)
                came = None
            self.state['descended'].append({'order': order, 'ticks': ticks, 'came': came, 'folder': str(folder), 'seconds': round(time.time() - began)})
            self.save()
            if came is not None:
                number = max(int(path.name.split('-')[1]) for path in self.out.glob('round-*')) + 1
                (self.out / f'round-{number:02d}').mkdir()
                near = [(came, str(best), list(polish.breaks(args.case, args.build_dir, args.asset_root, best)[0]))]
                sooner = self.keep({'round': number, 'best': self.state['ticks'], 'asked': None, 'descent': index + 1, 'refined': []},
                                   near, self.refine(near, number), time.time()) or sooner
                # (Kept as it comes: a loop stopped inside a phase goes on, when resumed, to the next.)
                self.state['gained'] = sooner
                self.save()
        self.state['gained'] = sooner
        self.save()
        return sooner

    def descent_due(self):
        """Whether a phase of descents is next: the first, after the first round, and with --descend-again
        another while the last one made the best route sooner.

        The descent is what betters an order, and a round of the model's moves after it mostly asks what
        the model hopes of pairs no route runs. A descent ends on its hours with most of its neighbours
        unasked, and the route it ends on is then refined: from that route, as base and as a way, the
        neighbours left are searched against a sooner base."""
        phases = self.state.get('phases', 1 if self.state.get('descended') else 0)
        return phases == 0 or (phases <= self.args.descend_again and self.state.get('gained', False))

    def take(self):
        """Once no round is to follow: a searched route sooner than the best is the best, as its search
        left it, and the dearer tiers and the route to read go from it.

        A round's searches run beside its pass and end after the pass's routes were chosen, so what
        they find is the next round's to refine, and the hours may leave no next round. On Link's
        course Mario's first round searched an order to 512 ticks while its pass made 523 of the seed;
        with no room for a second round the deep pass went to the 523, and the loop ended on 515."""
        found = self.searched(self.reports())
        if found:
            order, (ticks, route) = min(found.items(), key=lambda item: item[1])
            if self.state['ticks'] is None or ticks < self.state['ticks']:
                self.state['known'].append({'route': str(route), 'order': list(order), 'ticks': ticks})
                shutil.copy(route, self.out / 'best.json')
                self.state.update(best=str(route), ticks=ticks)
                self.save()

    def keep(self, entry, near, refined, began):
        """A round's refined routes into the account: whether the best route is now one of them."""
        sooner = False
        for (_, source, order, *beam), (route, steps) in zip(near, refined):
            entry['refined'].append({'order': order, 'steps': steps, 'route': str(route), 'from': str(source),
                                     'beam': beam[0] if beam else self.args.beam})
            self.state['known'].append({'route': str(route), 'order': order, 'ticks': steps[-1]})
            if self.state['ticks'] is None or steps[-1] < self.state['ticks']:
                shutil.copy(route, self.out / 'best.json')
                self.state.update(best=str(route), ticks=steps[-1])
                sooner = True
            self.save()
        entry['seconds'] = round(time.time() - began)
        self.state['rounds'].append(entry)
        self.save()
        print(json.dumps({'round': entry['round'], 'refined': [[row['order'], row['steps']] for row in entry['refined']],
                          'ticks': self.state['ticks'], 'seconds': entry['seconds']}), flush=True)
        return sooner

    def soonest(self):
        """The soonest refined route of each order, soonest first: (ticks, path, order)."""
        found = {}
        for known in self.state['known']:
            if Path(known['route']).exists():
                key = tuple(known['order'])
                found[key] = min(found.get(key, (1 << 30, '')), (known['ticks'], known['route']))
        return sorted((ticks, route, list(order)) for order, (ticks, route) in found.items())

    def deep(self):
        """The best routes of the soonest few orders, each passed whole once more with every niche's best
        kept before the beam is filled by merit (frame_beam --each): two side by side, or one from two
        seeds. The beam is otherwise the leading way gone a thousand ways, and a way that is behind
        until it pays (a slower fall that keeps its height, a later arrival with the speed to slide)
        has no state in it from the tick it falls behind. Such a pass holds four times the states and
        takes two hours and more, which every search of every round cannot be given; made once, of a
        route the rounds have nothing more to say of, it took Zelda's course from 717 ticks to 703."""
        args = self.args
        made = {row['from'] for entry in self.state['rounds'] if entry.get('deep') for row in entry['refined']}
        asked = [route for route in self.soonest()[:args.deep] if route[1] not in made]
        for index in range(0, len(asked), 2):
            if args.target and self.state['ticks'] <= args.target:
                break
            began = time.time()
            number = max(int(path.name.split('-')[1]) for path in self.out.glob('round-*')) + 1
            (self.out / f'round-{number:02d}').mkdir()
            near = asked[index:index + 2]
            self.keep({'round': number, 'best': self.state['ticks'], 'asked': None, 'deep': args.deep_each, 'refined': []},
                      near, self.refine(near, number, args.deep_each, whole=True), began)

    def pare(self):
        """The best route with the inputs that do nothing taken out (pare.py), as `pared.json`: the route
        to read, capture and register. A search writes the pad it tried on every tick, and over half of
        a route's input changes change nothing."""
        best = self.state['best']
        if best and self.state.get('pared', {}).get('of') != best:
            self.run('pare.py', [*self.shared, '--route', best, '--output', self.out / 'pared.json'], self.out / 'pared.log').wait()
            if (self.out / 'pared.json').exists():
                self.state['pared'] = {'of': best, 'route': str(self.out / 'pared.json')}
                self.save()

    def tidy(self):
        """What a run of the loop leaves: the account, the routes and reports its rounds wrote (a later run
        resumes from them, and they are small) and one vocabulary, the three searched with put together:
        of a kind more than one of them knows, what the one that learned from it most made of it. Left
        as they were, the copies are most of a course's folder. The fighter's own (--vocabulary) is
        written too: kinds are the fighter's, and the next course's first round starts from them."""
        if self.pool():
            if self.args.vocabulary is not None:
                tidy.publish(self.args.vocabulary, self.vocabulary.read_bytes())
            for path in self.vocabularies:
                path.unlink(missing_ok=True)
        # A route's tables are its own arrangements' and are made again in half a minute.
        shutil.rmtree(self.out / 'tables', ignore_errors=True)
        tidy.sweep()

    def pool(self, share=False):
        """The searches' vocabularies put together as the folder's one (vocabulary.pkl): of a kind more than
        one of them knows, what the one that learned from it most made of it. With `share`, every search's
        copy is then that one. True if there was any.

        What one search learns is the others' only through this. On Fox's course the first round's
        searches all learned into one copy, and the second route's pass read another, as the fighter
        came to the course: its fourth target stood 13 ticks ahead of the route, and 74 with what the
        round had learned, the same pass otherwise."""
        kept = None
        for path in [self.vocabulary, *self.vocabularies]:
            if path.exists():
                read = pickle.loads(path.read_bytes())
                if kept is None:
                    kept = read
                elif all(read.get(key) == kept.get(key) for key in ('pads', 'grain', 'later')):
                    for kind, entry in read['known'].items():
                        if kind not in kept['known'] or entry[0] > kept['known'][kind][0]:
                            kept['known'][kind] = entry
                    for course, shots in read.get('shots', {}).items():
                        known = kept.setdefault('shots', {}).setdefault(course, {})
                        for shot, ticks in shots.items():
                            known[shot] = min(ticks, known.get(shot, ticks))
                    kept.setdefault('commit', {}).update(read.get('commit', {}))
                    # What a survey wrote is a course's, whole: taken where the folder's copy, which a loop run again has
                    # from before the survey, knows nothing of that course.
                    for key in SURVEYS:
                        for course, surveyed in read.get(key, {}).items():
                            if surveyed and not kept.setdefault(key, {}).get(course):
                                kept[key][course] = surveyed
        if kept is None:
            return False
        tidy.publish(self.vocabulary, pickle.dumps(kept))
        if share:
            for path in self.vocabularies:
                tidy.publish(path, self.vocabulary.read_bytes())
        return True

    def polish(self):
        """The best routes of the soonest few orders, each searched again a stretch at a time at the dear
        settings (polish.py): what the rounds' passes, kept to an hour or two, leave. One route at a time:
        its searches hold as many states as the host has room for."""
        args, soonest = self.args, self.soonest()
        done = {entry['route'] for entry in self.state.get('polished', [])}
        for ticks, route, _ in soonest[:args.polish]:
            if route in done:
                continue
            began, folder = time.time(), self.out / f"polish-{len(self.state.get('polished', [])) + 1:02d}"
            ways = [path for _, path, _ in soonest[:3] if path != route]
            self.run('polish.py', [*self.shared, '--route', route, '--output', folder, '--vocabulary', self.vocabulary,
                                   '--arena', args.arena, '--jobs', args.polish_jobs, '--passes', args.polish_passes,
                                   *(['--ways', *ways] if ways else []), '--', '--each', args.polish_each,
                                   *self.flags],
                     self.out / f'{folder.name}.log').wait()
            best = folder / 'best.json'
            came = ticks_of(best) if best.exists() else ticks
            self.state.setdefault('polished', []).append({'route': route, 'ticks': ticks, 'came': came, 'folder': str(folder),
                                                          'seconds': round(time.time() - began)})
            if came < self.state['ticks']:
                kept = self.out / f'polished-{folder.name[-2:]}.json'
                shutil.copy(best, kept)
                shutil.copy(best, self.out / 'best.json')
                self.state.update(best=str(kept), ticks=came)
            self.save()
            print(json.dumps({'polished': route, 'ticks': ticks, 'came': came, 'best': self.state['ticks']}), flush=True)
            if args.target and self.state['ticks'] <= args.target:
                break


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--case', type=R.start_argument, required=True, help="where runs start: a fixed start such as mario@link, or a captured origin's case.json")
    parser.add_argument('--seed', type=Path,
                        help='a completing route of any search: a time to beat and a way to go by. Without one the first '
                             'round searches from the origin')
    parser.add_argument('--output', type=Path, required=True, help='a folder for the rounds, the refined routes and the account')
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--arena', type=int, default=32, help='workers of the route arena, shared by the searches of a round')
    parser.add_argument('--workers', type=int, default=16, help='as trim --workers, shared by the routes trimmed at once')
    parser.add_argument('--vocabulary', type=Path, help="the fighter's vocabulary to start from (as frame_beam --vocabulary); copied")
    parser.add_argument('--rounds', type=int, default=12)
    parser.add_argument('--hours', type=float, default=24.0, help='no round is begun without room for one as long as the longest so far, and no dearer tier after this long')
    parser.add_argument('--round-minutes', type=float, default=90.0,
                        help="a round's searches begin no further order after this long (the first round's, from the seed, are not held to it)")
    parser.add_argument('--descend', type=int, default=0,
                        help='after the first round, the soonest this many orders are each bettered by order_descent.py and the routes refined')
    parser.add_argument('--first-jobs', type=int, default=0,
                        help="a first round's searches run at once (0: all three). Three at a beam of 1500 want 9 to 14 GB each: on 26 they lost states to --room hundreds of times")
    parser.add_argument('--descend-beam', type=int, default=0,
                        help="the beam of a descent's searches (0: frame_beam's own). Half the time and memory a search at 500 against 1500, and more neighbours asked for it")
    parser.add_argument('--descend-hours', type=float, default=3.0, help='the hours of each')
    parser.add_argument('--descend-ways', type=int, default=0,
                        help="a descent's searches go by the ways of the best route and this many other orders' best routes "
                             "(and as many searches given up), as a pass's do; 0: by the guide alone")
    parser.add_argument('--descend-turned', type=int, default=0, help='as order_descent --turned')
    parser.add_argument('--descend-known', action='store_true', help="as order_descent --known, with the loop's own searches")
    parser.add_argument('--descend-stale', type=int, default=0, help='as order_descent --stale')
    parser.add_argument('--descend-both', action='store_true', help='as order_descent --both')
    parser.add_argument('--descend-suffixes', action='store_true', help='as order_descent --suffixes')
    parser.add_argument('--escape', type=int, default=0,
                        help='once descents are done, this many of their given-up asks that led the base most are each searched whole and descended from')
    parser.add_argument('--after-descent', type=int, default=-1,
                        help='rounds of the model\'s orders at most once the descents are done, before the dearer tiers (-1: as many as --rounds and --idle allow)')
    parser.add_argument('--descend-near', type=float, default=0.0,
                        help="a phase's later bases more than this share behind the best route are not descended from (0: all are)")
    parser.add_argument('--descend-again', type=int, default=0,
                        help='phases of descents after the first, each while the last made the best route sooner')
    parser.add_argument('--descend-jobs', type=int, default=2,
                        help="neighbours a descent searches at once, sharing --arena: a search's director is serial, so more "
                             "searches of fewer workers each do more in all (a bench pass: four of 8 workers, 2.2 times one of 30)")
    parser.add_argument('--relearn', action=argparse.BooleanOptionalAction, default=True,
                        help='the best route is passed again once a round has searched orders since its last pass')
    parser.add_argument('--idle', type=int, default=2, help='rounds in a row that keep nothing, after which it ends')
    parser.add_argument('--noise', type=int, default=0,
                        help="after a round that keeps nothing, the best route's order searched again from this many seeds "
                             "with ranking noise (--noise-soft, --noise-heat), once for each best route (0: never)")
    parser.add_argument('--noise-soft', type=float, default=0.2, help='with --noise: as frame_beam --soft')
    parser.add_argument('--noise-heat', type=float, default=25.0, help='with --noise: as frame_beam --heat')
    parser.add_argument('--target', type=int, default=0, help='ticks at which it ends')
    parser.add_argument('--first', type=int, default=3, help="the first round's picks, from the seed")
    parser.add_argument('--apart', type=float, default=0.0,
                        help='with no seed: the first round searches three orders at least this far apart (as frame_orders --apart) side by side')
    parser.add_argument('--beside', action=argparse.BooleanOptionalAction, default=False,
                        help="a round given to the best route's pass also searches orders, on half the arena each")
    parser.add_argument('--partial', action=argparse.BooleanOptionalAction, default=False,
                        help='a pass of a route begins a few breaks before where the pass that made it first changed it')
    parser.add_argument('--moves', type=int, default=2, help='as frame_orders --moves, for each search of a later round')
    parser.add_argument('--passes', type=int, default=0, help='as frame_orders --passes, for each search of a later round')
    parser.add_argument('--segments', action='store_true', help='as frame_orders --segments, for each search of a later round')
    parser.add_argument('--screen', type=int, default=0,
                        help="orders proposed each later round that are first searched narrowly (--screen-beam), the soonest of "
                             "which the round's searches then make whole (0: none)")
    parser.add_argument('--screen-beam', type=int, default=150, help='the beam of a screen\'s searches')
    parser.add_argument('--lanes', type=int, default=3, choices=(2, 3),
                        help="searches of orders side by side in a round, on a share of the arena each (one fewer beside a pass): "
                             "three share thirty workers with their directors and scorers on a host of thirty-two cores")
    parser.add_argument('--tries', type=int, default=1, help='as frame_orders --tries, for each search of a later round')
    parser.add_argument('--bases', type=int, default=3, help='as frame_orders --bases')
    parser.add_argument('--again', type=int, default=1,
                        help="as frame_orders --again. (One: a route kept is next trimmed and passed at twice the beam, "
                             "which is the second such search made better; on Yoshi's course a second took twenty-two "
                             "minutes for a tick, and where it found six the pass after it found seven more)")
    parser.add_argument('--rough', type=float, default=1.1,
                        help="as frame_orders --rough: how far behind the best a first search may end and be searched again. "
                             "(A search begun where its order parts from a refined route ends near what its order is worth: on "
                             "Yoshi's course first searches 12 to 18 percent behind were searched again for half an hour each "
                             "and stayed 12 percent behind, and the one that became the best route began 2 percent ahead)")
    parser.add_argument('--close', type=float, default=1.01, help='as frame_orders --close')
    parser.add_argument('--band', type=int, default=2, help='as frame_beam --band, for every search along a route')
    parser.add_argument('--beam', type=int, default=1000, help="the beam of a refined route's pass along itself")
    parser.add_argument('--order-beam', type=int, default=500,
                        help="the beam of a round's searches of orders (frame_orders --beam): on Samus's course Pichu's orders "
                             "came 40 to 100 ticks sooner at 1500, at twice the time a round and near the host's memory, and "
                             "the loop ended no sooner for it")
    parser.add_argument('--poll', type=float, default=20.0, help="seconds between looks at a round's searches")
    parser.add_argument('--near', type=float, default=0.02,
                        help="how far behind the best route, as a share of its ticks, a round's route may be and still be refined")
    parser.add_argument('--refines', type=int, default=2, choices=(1, 2), help='routes refined a round, side by side, at most')
    parser.add_argument('--lift', action='store_true', help='as frame_beam --lift, for every search')
    parser.add_argument('--steer', action='store_true', help='as frame_beam --steer, for every search and pass')
    parser.add_argument('--each', type=int, default=0, help='as frame_beam --each, for every search and pass')
    parser.add_argument('--deep', type=int, default=0,
                        help="once the rounds have ended short of --target: the best routes of this many orders, soonest "
                             "first, each passed whole once more at --deep-each")
    parser.add_argument('--deep-each', type=int, default=2, help='as frame_beam --each, for the deep passes')
    parser.add_argument('--hope', action='store_true',
                        help="one of a later round's three searches picks from the orders further off, by hope alone "
                             "(on Zelda's course the last seven such picks were all given up)")
    parser.add_argument('--polish', type=int, default=0,
                        help="after the deep passes, if still short of --target: the best routes of this many orders, "
                             "soonest first, each searched again a stretch at a time (polish.py)")
    parser.add_argument('--polish-each', type=int, default=2, help='as frame_beam --each, for the polish')
    parser.add_argument('--polish-jobs', type=int, default=3, help='as polish.py --jobs')
    parser.add_argument('--polish-passes', type=int, default=1, help='as polish.py --passes')
    parser.add_argument('--cycles', action='store_true', help="survey the course's moving targets by phase first (window_survey.py)")
    parser.add_argument('--cycle-grain', type=float, default=0, help="as window_survey --grain (0: the survey's own)")
    parser.add_argument('--cycle-every', type=int, default=0, help='as window_survey --every (0: once a phase)')
    parser.add_argument('--cycle-phases', type=int, default=0, help="as window_survey --phases (0: the survey's own)")
    parser.add_argument('--pin', action='store_true', help='as frame_beam --pin, for every search')
    parser.add_argument('--phased', action='store_true', help='as frame_orders --phased, for every round')
    parser.add_argument('--launch-survey', action='store_true', help='survey where the course throws the fighter first (launch_survey.py)')
    parser.add_argument('--launch-ticks', default='130,250,370', help='as launch_survey --ticks')
    parser.add_argument('--throws', action='store_true',
                        help='survey first how the fighter comes by items and what each throw of one breaks (throw_survey.py), for a fighter that does: Peach')
    parser.add_argument('--throw-grain', type=float, default=0, help="as throw_survey --grain (0: the survey's own)")
    parser.add_argument('--plans', type=int, default=0,
                        help='with --throws: a first round of this many plans built round the throws surveyed (throw_plan.py), and another each time '
                             'a round has kept nothing, in place of orders by the distances between targets')
    parser.add_argument('--shots', action=argparse.BooleanOptionalAction, default=True,
                        help="survey the fighter's projectiles first (shot_survey.py), where the vocabulary has no record of "
                             "what firing costs: seconds for a fighter with none")
    parser.add_argument('--strikes', action='store_true',
                        help="survey where the fighter's attacks break each target that stands still first (strike_survey.py), "
                             "where the vocabulary has none")
    parser.add_argument('--tether', action='store_true',
                        help="Link, Young Link or Samus has the tether on Z in every survey and search. Off by default: of nine first searches "
                             "it completed seven where none was missed without it, and came sooner in six of those seven. Needs a "
                             "vocabulary made with it, or none yet")
    parser.add_argument('--drift', action='store_true', help='as frame_beam --drift, for every search and pass')
    parser.add_argument('--through-depth', type=int, default=0,
                        help="as frame_beam --through-depth, for every search and pass (0: frame_beam's own); --outcomes "
                             "prices the target after next only at 3 or more")
    parser.add_argument('--intercept', action='store_true',
                        help='as frame_beam and frame_orders --intercept, for every search, pass and model: each target that '
                             'moves priced by when the fighter can first meet it where it will be (intercept.py)')
    parser.add_argument('--intercept-step', type=int, default=3, help='as frame_beam --intercept-step')
    parser.add_argument('--intercept-span', type=int, default=900, help='as frame_beam --intercept-span')
    parser.add_argument('--whole', type=float, default=0.0, help='as frame_beam --whole, for every search and pass (needs --intercept or --throws)')
    parser.add_argument('--hold', type=float, default=0.0, help='as frame_beam --hold, for every search and pass')
    parser.add_argument('--flown', action='store_true', help='as frame_beam --flown, for every search and pass')
    parser.add_argument('--joint', action='store_true', help='as frame_orders and frame_beam --joint, for every search, pass and model (needs --intercept)')
    parser.add_argument('--rank-width', type=int, default=0, help='as frame_orders --rank-width, for each round')
    parser.add_argument('--memory', type=float, default=0,
                        help="gigabytes for the loop's searches together, to each by its share of the arena: it holds no more states than its share does "
                             '(frame_beam --worker-gb), whatever runs beside it. A little under the ceiling the loop is run with')
    parser.add_argument('--room', type=float, default=0,
                        help="as frame_beam --room, for every search and pass (0: frame_beam's own). Searches run "
                             "side by side each narrow only once a tick, so together they can outgrow a margin set for one")
    parser.add_argument('--outcomes', action='store_true', help='as frame_beam --outcomes, for every search and pass (surveys the strikes)')
    parser.add_argument('--chained', action='store_true', help='as frame_beam --chained, for every search and pass (with --outcomes)')
    parser.add_argument('--survey', type=int, default=0, help='as frame_orders --survey, for each search of a later round')
    parser.add_argument('--joins', type=int, default=2, help='as frame_orders --joins, for each search of a later round')
    parser.add_argument('--wide-beam', type=int, default=0,
                        help="the widest beam the best route is passed at again, once passes at narrower ones found nothing "
                             "(0: no such pass; on Zelda's course passes at 2000 and 3000 found nothing those at 1000 had not, "
                             "in ninety minutes each: what a beam keeps is bounded by its niches before its size)")
    parser.add_argument('--wide-delta', type=int, default=0,
                        help="frame_beam --delta of the second of a lone route's two passes (0: the same as the first)")
    parser.add_argument('--depth', type=int, default=3,
                        help="frame_beam --through-depth of the second of a lone route's two passes (2: the same as the first)")
    parser.add_argument('--stale', type=float, default=0.0,
                        help="how far behind the best, as a share, a route of another order may be and still be passed "
                             "again once the best has changed (0: none; on Zelda's course four such passes, of routes 1.5 to 3 "
                             "percent behind, gained 0, 0, 3 and 0 ticks)")
    parser.add_argument('--refills', type=int, default=3,
                        help="searches a round may start on the share of one that has ended while others go on")
    return parser


def parse(argv=None):
    args = argument_parser().parse_args(argv)
    # The searches write the paths they are given into their reports, which later rounds read.
    for name in ('seed', 'output', 'build_dir', 'asset_root'):
        if getattr(args, name) is not None:
            setattr(args, name, getattr(args, name).resolve())
    return args


def status(out):
    """Where a loop's folder stands, as lines: the account's rounds, then each search of the latest round
    (orders it has finished, and where its newest search is against the route it searches along).
    A round under way is described by the workers' reports and logs."""
    from search_status import course
    out = Path(out)
    state = course(out)
    lines = []
    if (out / 'course.json').exists():
        lines.append(f"best {state['ticks']} ticks: {state['best']}")
    for entry in state['rounds']:
        kept = ', '.join(f"{row['order']} {row['steps']}" for row in entry['refined'])
        lines.append(f" round {entry['round']}: {entry['seconds'] // 60} min, refined {kept or 'nothing'}")
    if state['round']:
        lines.append(f"{state['round']} under way" + (' (stop written: no further orders)' if state['stopped'] else ''))
    for worker in state['workers']:
        name, rows = worker['name'], worker['progress']
        for entry in worker['searched']:
            ended = entry.get('ticks') or entry.get('gave')
            lines.append(f" {name} done {entry['order']}: first {entry.get('first')}, again {entry.get('again')}, {ended}")
        if rows and 'end' not in rows:
            start, stage = rows.get('start', {}), rows.get('last_stage')
            where = ('no stage reached yet' if not stage else f"stage {stage['stage']} at tick {stage['tick']}"
                     + (f", route there at {stage['route']}" if stage.get('route') else ''))
            along = f"along a {start['ticks']}-tick route" if start.get('ticks') else 'first search'
            lines.append(f" {name} now {worker['log']} {start.get('order')} {along}: "
                         f"{where}; {rows.get('tick', {}).get('seconds', 0) / 60:.0f} min, log {time.time()-rows['updated']:.0f} s old")
    lines += [f"refining {row['log']}" for row in state['refining']]
    return lines


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['status']:
        print('\n'.join(status(argv[1] if len(argv) > 1 else '.')))
        return None
    return Course(parse(argv)).main()


if __name__ == '__main__':
    main()
