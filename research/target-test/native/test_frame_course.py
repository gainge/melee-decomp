#!/usr/bin/env python3
"""frame_course: the loop round the order search, the trimmer and the frame beam, with
each tool replaced by a stand-in that writes what it is told to (their own tests cover
them). The first round is the model's picks from the seed on the whole arena; later
rounds are three searches on a third each, sharing their claims (each makes moves
and then a pick, one of them from beyond the moves) and resumed from every report
so far with the refined routes as known; the routes of a round within
reach of the soonest there is are trimmed, passed over with other orders'
routes as ways and trimmed again, the soonest becoming the best route; it ends after
rounds that keep nothing, and run again on its folder goes on from the next round,
refining first what a round cut short had written."""
import argparse
import json
import pickle
import tempfile
from pathlib import Path

import frame_course as C


def route(ticks):
    return json.dumps({'origin': 'fixture', 'pads': [0] * ticks})


class Done:
    """A process that has ended by the second look at it."""
    looks = 0

    def wait(self):
        return 0

    def poll(self):
        self.looks += 1
        return None if self.looks == 1 else 0


def check(folder):
    calls = []
    # What each round's searches write: {search: [(order, ticks)]}. Round 1: two routes. Round 2: a move sooner
    # than the best and a pick just behind it. Rounds 3 and 4: nothing within reach.
    script = iter([{'a': [([1, 0, 2], 900), ([0, 1, 2], 800)]},
                   {'a': [([0, 2, 1], 770)], 'b': [([2, 1, 0], 785)], 'c': []},
                   {'a': [([2, 0, 1], 990)], 'b': [([0, 2, 1], 768)], 'c': []},
                   {'a': [], 'b': [], 'c': []},
                   {'a': [], 'b': [], 'c': [([1, 2, 0], 700)]}])
    rounds = {}

    def stand_in(tool, arguments, log):
        arguments = list(map(str, arguments))
        value = lambda flag: arguments[arguments.index(flag) + 1]
        many = lambda flag: [] if flag not in arguments else \
            arguments[arguments.index(flag) + 1:next((k for k in range(arguments.index(flag) + 1, len(arguments))
                                                      if arguments[k].startswith('--')), len(arguments))]
        calls.append((tool, arguments))
        if tool == 'shot_survey.py':
            # As the survey does: what firing costs, recorded for the course, so it is not surveyed again.
            path = Path(value('--vocabulary'))
            held = pickle.loads(path.read_bytes()) if path.exists() else {}
            held.setdefault('commit', {})['fixture'] = {'held': 43, 'lead': 13}
            path.write_bytes(pickle.dumps(held))
            return Done()
        output = Path(value('--output'))
        if tool == 'frame_orders.py':
            if output.parent.name not in rounds:
                rounds[output.parent.name] = next(script)
            wrote = rounds[output.parent.name][output.name]
            output.mkdir()
            entries, bar = [], C.ticks_of(value('--route'))
            for number, (order, ticks) in enumerate(wrote):
                (output / f'order-{number:02d}.json').write_text(route(ticks))
                entries.append({'order': order, 'found': order, 'ticks': ticks, 'route': str(output / f'order-{number:02d}.json')})
                if ticks < bar:
                    bar = ticks
                    (output / 'best.json').write_text(route(ticks))
            # One search given up, as every report has: no route, no ticks, and what it had reached.
            (output / 'gave.reached.json').write_text(route(300))
            entries.append({'order': [9, 9, 9], 'route': None, 'first': None, 'reached': str(output / 'gave.reached.json')})
            (output / 'report.json').write_text(json.dumps({'searched': entries}))
        elif tool == 'pare.py':
            output.write_text(route(C.ticks_of(value('--route'))))
        elif tool == 'trim.py':
            # The trimmer takes three ticks from a route of the order search or the beam, none from one already trimmed.
            before = C.ticks_of(value('--route'))
            output.write_text(route(before - (0 if '.trim' in value('--route') else 3)))
        else:
            # A pass finds five ticks in a route over 780 ticks and nothing in one under.
            before = C.ticks_of(value('--route'))
            if before > 780:
                output.write_text(route(before - 5))
        return Done()

    seed = folder / 'seed.json'
    seed.write_text(route(2900))
    learned = lambda **known: pickle.dumps({'pads': 2, 'grain': (1.0, 0.25), 'later': 3, 'known': known})
    (folder / 'vocabulary.pkl').write_bytes(learned(run=[3, 'fighter']))
    argv = ['--case', str(folder / 'case.json'), '--seed', str(seed), '--output', str(folder / 'out'), '--build-dir', str(folder),
            '--arena', '32', '--vocabulary', str(folder / 'vocabulary.pkl'), '--idle', '2', '--poll', '0', '--wide-beam', '1000', '--stale', '0', '--hope', '--no-relearn']
    parser_args = C.parse(argv)
    course = C.Course(parser_args, stand_in)
    assert json.loads(course.account.read_text())['origin'] == 'fixture'
    other = folder / 'ibg-case.json'
    other.write_text(json.dumps({'id': 'fixture-ibg', 'origin': {'initialization': {'ibg': True}}}))
    try:
        C.Course(C.parse([*argv, '--case', str(other)]), stand_in)
    except ValueError as error:
        assert 'course output belongs to another origin' in str(error)
    else:
        raise AssertionError('the first round must already be bound to its boot mode')
    assert (folder / 'out' / 'vocabulary-a.pkl').read_bytes() == (folder / 'out' / 'vocabulary-c.pkl').read_bytes() == learned(run=[3, 'fighter']), \
        'each search has a vocabulary of its own'
    # What two of the searches learn: a kind only one knows, and one both do, the first from fewer expansions.
    (folder / 'out' / 'vocabulary-a.pkl').write_bytes(learned(run=[3, 'fighter'], fall=[4, 'a'], jump=[5, 'a']))
    (folder / 'out' / 'vocabulary-b.pkl').write_bytes(learned(run=[3, 'fighter'], fall=[9, 'b']))
    state = course.main()
    out = folder / 'out'
    orders = [arguments for tool, arguments in calls if tool == 'frame_orders.py']
    first = orders[0]
    assert '--seed' in first and first[first.index('--route') + 1] == str(seed) and first[first.index('--arena') + 1] == '32', \
        'the first round is the picks from the seed, on the whole arena'
    assert '--resume' not in first and '--moves' not in first
    assert not list(out.glob('vocabulary-?.pkl')), 'a run that has ended leaves no copy of the vocabulary'
    assert state['pared'] == {'of': state['best'], 'route': str(out / 'pared.json')} and C.ticks_of(out / 'pared.json') == state['ticks'], \
        'and its best route pared'
    assert pickle.loads((out / 'vocabulary.pkl').read_bytes())['known'] == {'run': [3, 'fighter'], 'fall': [9, 'b'], 'jump': [5, 'a']}, \
        'and one vocabulary: of a kind two searches know, what the one that learned from it most made of it'
    assert (folder / 'vocabulary.pkl').read_bytes() == (out / 'vocabulary.pkl').read_bytes(), "which is the fighter's from then on"
    # Round 1: the sooner route is refined and is the best (800 -> 797 trimmed -> 792 passed -> 789); the other is far behind it.
    one = state['rounds'][0]
    assert [row['steps'] for row in one['refined']] == [[800, 797, 792, 789]], one['refined']
    three = orders[1:4]
    best = str(out / 'refined-01-0.json')
    for asked in three:
        assert asked[asked.index('--route') + 1] == best and '--seed' not in asked
        assert asked[asked.index('--resume') + 1] == str(out / 'round-01' / 'a' / 'report.json'), 'a round resumes from every report'
        assert '--known' not in asked, 'the one refined route is its own'
        assert asked[asked.index('--claims') + 1] == str(out / 'round-02' / 'claims'), 'the three share their claims'
        assert asked[asked.index('--stop') + 1] == str(out / 'round-02' / 'stop'), 'and the word to stop'
        assert asked[asked.index('--moves') + 1] == '2' and asked[asked.index('--tries') + 1] == '1', 'each makes moves, then a pick'
    assert [asked[asked.index('--arena') + 1] for asked in three] == ['12', '10', '10'], 'and the arena'
    assert ['--beyond' in asked and '--hopeful' in asked for asked in three] == [False, False, True], \
        'one of them picks from beyond the moves, by hope alone'
    assert len({asked[asked.index('--vocabulary') + 1] for asked in three}) == 3
    assert (out / 'round-02' / 'stop').exists() and not (out / 'round-03' / 'stop').exists(), \
        'the others are told to stop once one has kept a route sooner than the best, and not otherwise'
    # Round 2: the move (770) is sooner than the best (789) and the pick (785) within reach of the move: both are refined.
    # A pass finds nothing under 780 ticks, so the move is trimmed once (767) and is the best; the pick is trimmed to
    # 782, passed to 777 and trimmed to 774: known, and not the best.
    two = state['rounds'][1]
    assert [row['steps'] for row in two['refined']] == [[770, 767, 767, 767], [785, 782, 777, 774]], two['refined']
    passes = [arguments for tool, arguments in calls if tool == 'frame_beam.py']
    alone = [arguments for arguments in passes if arguments[arguments.index('--output') + 1].endswith('.pass-b.json')]
    assert alone and all(arguments[arguments.index('--through-depth') + 1] == '3' and '--delta' not in arguments for arguments in alone), \
        'a lone route\'s second pass reckons a target further'
    assert all('--through-depth' not in arguments for arguments in passes if arguments[arguments.index('--output') + 1].endswith('.pass.json'))
    ways = passes[2][passes[2].index('--ways') + 1:]
    assert ways[0] == best and ways[1] == str(out / 'round-02' / 'b' / 'order-00.json') and len(set(ways)) == len(ways) == 6, \
        'a pass goes by the best route and the best of other orders'
    assert ways[3:] == [str(out / folder / 'gave.reached.json') for folder in ('round-02/a', 'round-02/b', 'round-02/c')], \
        'and by what searches given up had reached'
    assert passes[2][passes[2].index('--beam') + 1] == '1000' and passes[2][passes[2].index('--band') + 1] == '2'
    assert [asked[asked.index('--arena') + 1] for asked in passes[:4]] == ['16'] * 4, 'on half the arena each'
    assert [asked[asked.index('--route') + 1] for asked in passes[:2]] == [str(out / 'refined-01-0.trim.json')] * 2 and \
        [asked[asked.index('--seed') + 1] for asked in passes[:2]] == ['0', '1'], 'a route refined alone is searched from two seeds'
    assert passes[2][passes[2].index('--route') + 1] != passes[3][passes[3].index('--route') + 1] and \
        [asked[asked.index('--seed') + 1] for asked in passes[2:4]] == ['0', '0'], 'two routes are refined side by side, once each'
    assert {asked[asked.index('--vocabulary') + 1] for asked in passes[:4]} == {str(out / 'vocabulary.pkl')}, 'every pass reads the pooled vocabulary'
    tools = [tool for tool, _ in calls]
    assert tools[0] == 'shot_survey.py' and tools.count('shot_survey.py') == 1, 'shots are surveyed once, before the first round'
    tools = tools[1:]
    assert tools[:6] == ['frame_orders.py', 'trim.py', 'frame_beam.py', 'frame_beam.py', 'trim.py', 'trim.py'], tools[:8]
    assert tools[6:14] == ['frame_orders.py'] * 3 + ['trim.py', 'trim.py', 'frame_beam.py', 'frame_beam.py', 'trim.py'], tools[:15]
    # Rounds 3 and 4 keep nothing within reach (a route of the best order, a tick behind what that order was refined
    # to, is not refined again): it ends, the 700 of a fifth round never asked for.
    assert len(state['rounds']) == 4 and state['ticks'] == 767 and state['rounds'][2]['refined'] == [] and state['rounds'][3]['refined'] == []
    assert C.ticks_of(out / 'best.json') == 767 and state['best'] == str(out / 'refined-02-0.trim.json')
    assert [known['ticks'] for known in state['known']] == [789, 767, 774]
    assert json.loads((out / 'course.json').read_text()) == state
    # Run again on the folder: it goes on with a fifth round from what it had, and at its target ends.
    state = C.Course(C.parse(argv + ['--target', '700']), stand_in).main()
    assert [entry['round'] for entry in state['rounds']] == [1, 2, 3, 4, 5] and state['ticks'] == 697
    last = [arguments for tool, arguments in calls if tool == 'frame_orders.py'][-3]
    assert last[last.index('--route') + 1] == str(out / 'refined-02-0.trim.json') and len(last[last.index('--resume') + 1:last.index('--known')]) == 10
    assert last[last.index('--known') + 1:last.index('--output')] == [best, str(out / 'refined-02-1.json')], \
        'a round knows the refined routes that are not its own'
    state = C.Course(C.parse(argv + ['--target', '700']), stand_in).main()
    assert len(state['rounds']) == 5, 'at its target it asks for nothing more'
    # Short of a target with its rounds made, and asked for deep passes: the best routes of the two soonest orders,
    # side by side, each passed whole once more with every niche's best kept first, reading a vocabulary they do not write.
    before = len([tool for tool, _ in calls if tool == 'frame_beam.py'])
    state = C.Course(C.parse(argv + ['--rounds', '5', '--deep', '2']), stand_in).main()
    deep = [arguments for tool, arguments in calls if tool == 'frame_beam.py'][before:]
    assert len(deep) == 2 and all(asked[asked.index('--each') + 1] == '2' and '--frozen' in asked for asked in deep), deep
    assert state['rounds'][-1]['deep'] == 2 and state['rounds'][-1]['round'] == 6 and state['rounds'][-1]['asked'] is None
    assert [row['steps'][0] for row in state['rounds'][-1]['refined']] == [697, 767], 'the two soonest orders'
    assert all('--each' not in asked and '--frozen' in asked for asked in passes), 'a round\'s passes keep to the cheap settings'
    state = C.Course(C.parse(argv + ['--rounds', '5', '--deep', '2']), stand_in).main()
    assert len(state['rounds']) == 6, 'a route passed so once is not passed so again'
    # Stopped in its first round and run again: the round's searches are not asked again, what they wrote is refined
    # (a step already taken is not taken again), and the second round resumes from their report.
    cut = folder / 'cut'
    (cut / 'round-01' / 'a').mkdir(parents=True)
    (cut / 'round-01' / 'a' / 'order-00.json').write_text(route(850))
    (cut / 'round-01' / 'a' / 'report.json').write_text(json.dumps({'searched': [
        {'order': [0, 1, 2], 'found': [0, 1, 2], 'ticks': 850, 'route': str(cut / 'round-01' / 'a' / 'order-00.json')}]}))
    (cut / 'refined-01-0.trim.json').write_text(route(840))
    del calls[:]
    rounds['round-02'] = {'a': [], 'b': [], 'c': []}
    again = C.Course(C.parse([*argv[:4], '--output', str(cut), *argv[6:], '--rounds', '2']), stand_in).main()
    assert [tool for tool, _ in calls] == ['frame_beam.py', 'frame_beam.py', 'trim.py', 'trim.py'] + ['frame_orders.py'] * 3 + ['pare.py']
    assert again['rounds'][0]['asked'] is None and again['rounds'][0]['refined'][0]['steps'] == [850, 840, 835, 832]
    assert str(cut / 'round-01' / 'a' / 'report.json') in calls[4][1] and '--seed' not in calls[4][1]
    # A pass that found nothing sooner left no route, and is not made again for that: its log says it was made.
    for name in ('refined-01-0.pass.json', 'refined-01-0.json', 'refined-01-0.pass-b.json', 'refined-01-0-b.json'):
        (cut / name).unlink()
    for name in ('refined-01-0.pass.log.jsonl', 'refined-01-0.pass-b.log.jsonl'):
        (cut / name).write_text(json.dumps({'event': 'end', 'ticks': 840}) + '\n')
    (cut / 'course.json').unlink()
    del calls[:]
    again = C.Course(C.parse([*argv[:4], '--output', str(cut), *argv[6:], '--rounds', '1']), stand_in).main()
    assert [tool for tool, _ in calls] == ['pare.py'] and again['rounds'][0]['refined'][0]['steps'] == [850, 840, 840, 840], calls
    # Its status: the account's rounds, and a round under way search by search, against the route searched along.
    under = out / 'round-07' / 'a'
    under.mkdir(parents=True)
    (under / 'report.json').write_text(json.dumps({'searched': [{'order': [2, 1, 0], 'first': 760, 'again': [740], 'ticks': 740}]}))
    (under / 'move-00.log.jsonl').write_text('\n'.join(json.dumps(row) for row in [
        {'event': 'start', 'ticks': 760, 'order': [1, 2, 0]}, {'event': 'stage', 'stage': 1, 'tick': 300, 'route': 310},
        {'event': 'tick', 'depth': 40, 'seconds': 120.0}]) + '\n')
    (out / 'round-07' / 'stop').write_text('')
    lines = C.status(out)
    assert lines[0].startswith('best 697 ticks') and len([line for line in lines if line.startswith(' round ')]) == 6, lines
    assert 'round-07 under way (stop written: no further orders)' in lines, lines
    assert ' a done [2, 1, 0]: first 760, again [740], 740' in lines, lines
    assert any(line.startswith(' a now move-00.log.jsonl [1, 2, 0] along a 760-tick route: stage 1 at tick 300, route there at 310; 2 min')
               for line in lines), lines
    return {'rounds': [[row['steps'] for row in entry['refined']] for entry in state['rounds']], 'ticks': state['ticks']}


class Lasting:
    """A process that has ended by its `looks`-th look."""

    def __init__(self, looks):
        self.looks, self.left = looks, looks

    def wait(self):
        return 0

    def poll(self):
        self.left -= 1
        return None if self.left > 0 else 0


def check_refill(folder):
    """A search that ends while the others go on has its share taken by another of its kind, which resumes
    from what the round has written, with the ended one's vocabulary; none once the round is told to stop."""
    started = []

    def stand_in(tool, arguments, log):
        arguments = list(map(str, arguments))
        output = Path(arguments[arguments.index('--output') + 1])
        output.mkdir()
        (output / 'report.json').write_text(json.dumps({'searched': []}))
        started.append((output.name, arguments))
        # `a` goes on for a while; `b` ends at once, and so does each search started in its place.
        return Lasting(12 if output.name == 'a' else 2)

    best = folder / 'best.json'
    best.write_text(route(700))
    argv = ['--case', str(folder / 'case.json'), '--output', str(folder / 'out'), '--build-dir', str(folder),
            '--arena', '30', '--poll', '0', '--refills', '2', '--no-shots']
    course = C.Course(C.parse(argv), stand_in)
    course.state.update(best=str(best), ticks=700)
    course.orders(2)
    names = [name for name, _ in started]
    assert names[:3] == ['a', 'b', 'c'] and len(names) == 5, ('two refills at most', names)
    assert all(name[0] in 'bc' and name[1:] in ('-1', '-2') for name in names[3:]), ('only the ones that ended, never a', names)
    refill = dict(started)[names[3]]
    kind = names[3][0]
    assert refill[refill.index('--arena') + 1] == '10' and ('--beyond' in refill) == (kind == 'c'), 'the ended one\'s share and kind'
    assert str(folder / 'out' / 'round-02' / 'a' / 'report.json') in refill, 'it resumes from what the round has written'
    vocabulary = dict(started)[kind][dict(started)[kind].index('--vocabulary') + 1]
    assert refill[refill.index('--vocabulary') + 1] == vocabulary, 'with the ended one\'s vocabulary'
    stopped = folder / 'stopped'
    started.clear()
    course = C.Course(C.parse([*argv[:3], str(stopped), *argv[4:]]), stand_in)
    course.state.update(best=str(best), ticks=700)
    (stopped / 'round-02').mkdir(parents=True)
    (stopped / 'round-02' / 'stop').write_text('')
    course.orders(2)
    assert [name for name, _ in started] == ['a', 'b', 'c'], 'no refill once the round is told to stop'
    return names


def check_again(folder):
    """The best route is refined again: at the usual beam while its own pass gained or orders have been searched since, then at
    twice the beam of the widest pass made from it, up to --wide-beam, and no more."""
    argv = ['--case', str(folder / 'case.json'), '--output', str(folder / 'out'), '--build-dir', str(folder), '--poll', '0', '--wide-beam', '3000']
    course = C.Course(C.parse(argv), lambda *_: Done())
    (folder / 'out' / 'round-03').mkdir(parents=True)
    best = str(folder / 'best.json')
    made = lambda beam: {'round': 3, 'refined': [{'order': [1, 0], 'steps': [729, 729, 729, 729], 'route': 'b.json', 'from': best, 'beam': beam}]}
    course.state.update(best=best, ticks=729, rounds=[
        {'round': 2, 'refined': [{'order': [1, 0], 'steps': [741, 741, 729, 729], 'route': best, 'from': 'a.json'}]}])
    assert course.candidates(3) == [(729, best, [1, 0], 1000)], 'its pass gained twelve ticks: once more'
    course.state['rounds'].append(made(1000))
    assert course.due() == [(729, best, [1, 0], 2000)], 'that found nothing: wider'
    course.state['rounds'].append(made(2000))
    assert course.due() == [(729, best, [1, 0], 3000)]
    course.state['rounds'].append(made(3000))
    assert course.due() == [], 'and no wider than --wide-beam'
    course.state['rounds'] = [{'round': 2, 'refined': [{'order': [1, 0], 'steps': [745, 744, 729, 729], 'route': best}]}]
    assert course.due() == [(729, best, [1, 0], 1000)], 'a refinement from before sources were kept'
    course.state['rounds'] = [{'round': 2, 'refined': [{'order': [1, 0], 'steps': [735, 734, 731, 729], 'route': best}]}]
    assert course.due() == [(729, best, [1, 0], 2000)], 'a pass that gained under a hundredth: the next is wider'
    course.state['rounds'] = [{'round': 2, 'refined': [{'order': [1, 0], 'steps': [729, 729, 729, 729], 'route': best}]}]
    course.args.wide_beam = 0
    assert course.due() == [], 'a pass that gained nothing, and nothing learned since'
    course.args.wide_beam = 3000
    course.state['rounds'].append({'round': 3, 'asked': {'a': {}}, 'refined': []})
    assert course.due() == [(729, best, [1, 0], 1000)], 'a round has searched orders since: what they learned is a pass more'
    course.state['rounds'].append({'round': 4, 'refined': [{'order': [1, 0], 'steps': [729, 729, 729, 729], 'route': 'b.json', 'from': best, 'beam': 1000}]})
    assert course.due() == [(729, best, [1, 0], 2000)], 'passed since, for nothing: wider'
    return True


def check_stale(folder):
    """A refined route of another order within reach of the best, not passed since the best was made, is
    refined again with the ways it never had; once passed, it is not; one out of reach never is."""
    argv = ['--case', str(folder / 'case.json'), '--output', str(folder / 'out'), '--build-dir', str(folder), '--poll', '0',
            '--stale', '0.03']
    course = C.Course(C.parse(argv), lambda *_: Done())
    best = str(folder / 'best.json')
    course.state.update(best=best, ticks=720, rounds=[
        {'round': 9, 'refined': [{'order': [2, 1, 0], 'steps': [800, 800, 800, 800], 'route': 'far.json'}]},
        {'round': 10, 'refined': [{'order': [1, 0, 2], 'steps': [734, 734, 733, 733], 'route': 'left.json'}]},
        {'round': 11, 'refined': [{'order': [0, 1, 2], 'steps': [729, 729, 721, 720], 'route': best, 'from': 'b.json'}]}])
    assert course.stale() == [(733, 'left.json', [1, 0, 2])], 'passed before the best was made, and within reach'
    course.state['rounds'].append({'round': 12, 'refined': [
        {'order': [1, 0, 2], 'steps': [733, 733, 733, 733], 'route': 'left2.json', 'from': 'left.json'}]})
    assert course.stale() == [], 'passed since'
    return True


def check_due_round(folder):
    """A best route due another pass has a round of its own, with no searches, before any order is asked."""
    calls = []

    def stand_in(tool, arguments, log):
        arguments = list(map(str, arguments))
        calls.append(tool)
        output = Path(arguments[arguments.index('--output') + 1])
        before = C.ticks_of(arguments[arguments.index('--route') + 1])
        output.write_text(route(before - (2 if tool == 'frame_beam.py' else 0)))
        return Done()

    best = folder / 'best.json'
    best.write_text(route(720))
    argv = ['--case', str(folder / 'case.json'), '--output', str(folder / 'out'), '--build-dir', str(folder), '--poll', '0', '--no-shots', '--wide-beam', '3000', '--rounds', '2']
    course = C.Course(C.parse(argv), stand_in)
    (folder / 'out' / 'round-01').mkdir(parents=True)
    course.state.update(best=str(best), ticks=720, rounds=[
        {'round': 1, 'refined': [{'order': [1, 0], 'steps': [729, 729, 721, 720], 'route': str(best), 'from': 'a.json'}]}])
    state = course.main()
    two = state['rounds'][1]
    assert two['round'] == 2 and two['asked'] is None and 'frame_orders.py' not in calls, 'the pass first, and no search'
    assert two['refined'][0]['from'] == str(best) and two['refined'][0]['steps'][0] == 720
    assert (folder / 'out' / 'round-02').is_dir(), 'its number kept'
    # That pass made 718 of it, gaining under a hundredth: the next round passes 718 alone at twice the beam.
    calls.clear()
    beams = []
    wider = lambda tool, arguments, log: (beams.append([str(a) for a in arguments]) if tool == 'frame_beam.py' else None, stand_in(tool, arguments, log))[1]
    course = C.Course(C.parse([*argv[:-1], '3']), wider)
    state = course.main()
    three = state['rounds'][2]
    assert three['asked'] is None and three['refined'][0]['beam'] == 2000, three
    assert len(beams) == 1 and beams[0][beams[0].index('--beam') + 1] == '2000' and '--through-depth' not in beams[0], 'alone'
    return [row['steps'] for row in two['refined']]


def check_descend_beam(folder):
    """A descent's searches are given --descend-beam after their own settings, and nothing without it."""
    asked = []
    for name, extra in (('narrow', ['--descend-beam', '500']), ('plain', [])):
        best = folder / 'best.json'
        best.write_text(route(720))

        def stand_in(tool, arguments, log):
            arguments = list(map(str, arguments))
            if tool == 'order_descent.py':
                asked.append((name, arguments[arguments.index('--') + 1:]))
            elif tool in ('trim.py', 'pare.py'):
                Path(arguments[arguments.index('--output') + 1]).write_text(route(C.ticks_of(arguments[arguments.index('--route') + 1])))
            return Done()

        course = C.Course(C.parse(['--case', str(folder / 'case.json'), '--output', str(folder / name), '--build-dir', str(folder), '--poll', '0', '--no-shots',
                                   '--hours', '4', '--descend', '1', '--descend-hours', '1.25', '--lift', *extra]), stand_in)
        course.state.update(best=str(best), ticks=720, known=[{'route': str(best), 'order': [1, 0], 'ticks': 720}])
        course.descend()
    assert asked == [('narrow', ['--lift', '--beam', '500']), ('plain', ['--lift'])], asked
    flags = C.Course(C.parse(['--case', str(folder / 'case.json'), '--output', str(folder / 'memory'), '--build-dir', str(folder), '--arena', '30', '--memory', '24']), None).flags
    assert flags[flags.index('--worker-gb') + 1] == 0.8, 'each search is told its share by its workers'
    return len(asked)


def check_first_jobs(folder):
    """A first round's three searches are all made, --first-jobs of them at once on a like share of the arena each."""
    out = {}
    for name, extra in (('two', ['--first-jobs', '2']), ('all', [])):
        live, most, shares = [], [0], {}

        class Search:
            """A process that ends at the fourth look at it."""
            def __init__(self):
                self.looks = 0
                live.append(self)

            def poll(self):
                self.looks += 1
                if self.looks < 4:
                    return None
                if self in live:
                    live.remove(self)
                return 0

            def wait(self):
                return 0

        def stand_in(tool, arguments, log):
            arguments = list(map(str, arguments))
            if tool != 'frame_orders.py':
                return Done()
            output = Path(arguments[arguments.index('--output') + 1])
            output.mkdir(parents=True, exist_ok=True)
            (output / 'report.json').write_text(json.dumps({'searched': []}))
            shares[output.name] = arguments[arguments.index('--arena') + 1]
            process = Search()
            most[0] = max(most[0], len(live))
            return process

        course = C.Course(C.parse(['--case', str(folder / 'case.json'), '--output', str(folder / name), '--build-dir', str(folder), '--poll', '0', '--no-shots',
                                   '--apart', '0.33', '--arena', '30', *extra]), stand_in)
        course.orders(1)
        out[name] = most[0], shares
    assert out == {'two': (2, {'a': '15', 'b': '15', 'c': '15'}), 'all': (3, {'a': '10', 'b': '10', 'c': '10'})}, out
    return out['two'][0]


def check_first_refill(folder):
    """A first round's search that gives up has another in its place, asked from what the round has met; none once a route is kept."""
    out = {}
    for name, ends in (('lost', {}), ('kept', {'a': 500}), ('late', {'b': 500})):
        started = []

        def stand_in(tool, arguments, log):
            arguments = list(map(str, arguments))
            if tool != 'frame_orders.py':
                return Done()
            output = Path(arguments[arguments.index('--output') + 1])
            output.mkdir(parents=True, exist_ok=True)
            ticks = ends.get(output.name)
            found = output / 'order-00.json'
            if ticks:
                found.write_text(route(ticks))
            entry = {'order': [1, 0], 'ticks': ticks, 'route': str(found) if ticks else None, **({} if ticks else {'gave': 'patience'})}
            (output / 'report.json').write_text(json.dumps({'searched': []}))
            started.append((output.name, arguments))

            class Search(Lasting):
                """What it came to is in its report from when it has ended."""
                def poll(self):
                    code = super().poll()
                    if code is not None:
                        (output / 'report.json').write_text(json.dumps({'searched': [entry]}))
                    return code

            return Search({'a': 3, 'b': 9}.get(output.name, 30))

        course = C.Course(C.parse(['--case', str(folder / 'case.json'), '--output', str(folder / f'refill-{name}'), '--build-dir', str(folder), '--poll', '0',
                                   '--no-shots', '--apart', '0.33', '--arena', '30', '--first-jobs', '2', '--refills', '2']), stand_in)
        course.orders(1)
        out[name] = [search for search, _ in started]
        waited = dict(started)['c']
        assert str(folder / f'refill-{name}' / 'round-01' / 'a' / 'report.json') in waited, 'one that waited is asked from what those before it met'
    # One put down while another is still at its order is not begun once that one is kept.
    assert out['late'] == ['a', 'b', 'c'], out
    assert out['kept'] == ['a', 'b', 'c'] and out['lost'][:3] == ['a', 'b', 'c'] and len(out['lost']) == 5, ('two refills at most', out)
    return out['lost']


def check_pooled(folder):
    """A survey made by a loop run again on its folder, whose own vocabulary is from before it, is every copy's after the
    copies are put together; one the folder's copy has stays as it is."""
    course = C.Course(C.parse(['--case', str(folder / 'case.json'), '--output', str(folder / 'pooled'), '--build-dir', str(folder), '--poll', '0']), lambda *_: Done())
    plain = {'pads': 3, 'grain': (1.0, 0.25), 'later': 3, 'known': {}, 'shots': {}, 'commit': {}}
    course.vocabulary.write_bytes(C.pickle.dumps({**plain, 'strikes': {'there': {(1, 1, 0): 4}, 'here': {}}}))
    for path in course.vocabularies:
        path.write_bytes(C.pickle.dumps({**plain, **{key: {'here': {(0, 0, 1): 9}, 'there': {(1, 1, 0): 7}} for key in C.SURVEYS}}))
    assert course.pool(share=True)
    for path in (course.vocabulary, *course.vocabularies):
        read = C.pickle.loads(path.read_bytes())
        assert all(read[key]['here'] == {(0, 0, 1): 9} for key in C.SURVEYS), path
        assert read['strikes']['there'] == {(1, 1, 0): 4}, path
    return len(C.SURVEYS)


def check_unarmed(folder):
    """The first loop there is of a fighter that fires nothing: its survey keeps nothing, and the loop goes on without it."""
    asked = []
    course = C.Course(C.parse(['--case', str(folder / 'case.json'), '--output', str(folder / 'unarmed'), '--build-dir', str(folder), '--poll', '0']),
                      lambda tool, *_: asked.append(tool) or Done())
    assert not any(path.exists() for path in course.vocabularies)
    course.shots()
    assert asked == ['shot_survey.py'] and not any(path.exists() for path in course.vocabularies)
    return True


def check_planned(folder):
    """A loop asked for plans searches them first, unlike ones, one at a time to each lane; refines what comes near; and searches the next
    ones only once a round has kept nothing."""
    import polish
    asked, listed = [], [{'ticks': 500 + index, 'order': order, 'breaks': [], 'throws': []} for index, order in
                         enumerate(([0, 1, 2, 3, 4], [0, 1, 2, 4, 3], [4, 3, 2, 1, 0], [2, 1, 0, 3, 4]))]

    def run(tool, arguments, log):
        arguments = list(map(str, arguments))
        out = Path(arguments[arguments.index('--output') + 1]) if '--output' in arguments else None
        if tool == 'throw_plan.py':
            out.write_text(json.dumps({'origin': 'o', 'plans': listed}))
        elif '--throw-plan' in arguments:
            order = [int(slot) for slot in arguments[arguments.index('--order') + 1].split(',')]
            assert json.loads(Path(arguments[arguments.index('--throw-plan') + 1]).read_text())['order'] == order
            asked.append(order)
            if order[0] == 0:
                out.write_text(json.dumps({'pads': ['0'] * 600, 'order': order}))
        return Done()

    course = C.Course(C.parse(['--case', str(folder / 'case.json'), '--output', str(folder / 'planned'), '--build-dir', str(folder), '--poll', '0', '--plans', '2', '--throws',
                               '--first-jobs', '2']), run)
    breaks, polish.breaks = polish.breaks, lambda case, build, assets, path: (json.loads(Path(path).read_text())['order'], [])
    try:
        first = course.unplanned(2)
        assert [plan['order'] for plan in first] == [[0, 1, 2, 3, 4], [4, 3, 2, 1, 0]], 'not the second, which is the first with two turned about'
        (course.out / 'round-01').mkdir()
        course.planned(1, first)
    finally:
        polish.breaks = breaks
    assert asked == [plan['order'] for plan in first] == course.state['planned']
    assert [(ticks, order) for ticks, _, order in course.candidates(1)] == [(600, [0, 1, 2, 3, 4])], 'the one that came through is the round\'s to refine'
    assert [plan['order'] for plan in course.unplanned(2)] == [[2, 1, 0, 3, 4]], 'then those left'


def check_descended(folder):
    """What a descent's searches given up had reached is there for the rounds after it, by the order each was asked; one that
    came through, and one without a log, are not."""
    course = C.Course(C.parse(['--case', str(folder / 'case.json'), '--output', str(folder / 'descended'), '--build-dir', str(folder), '--poll', '0']), lambda *_: Done())
    assert course.descended() == [], 'no descent, no report'
    asks = course.out / 'descent-01'
    asks.mkdir()
    rows = [{'event': 'base', 'order': [0, 1, 2], 'ticks': 300}, {'event': 'tried', 'order': [1, 0, 2], 'ticks': None}, {'event': 'tried', 'order': [2, 0, 1], 'ticks': 290}]
    asks.with_suffix('.log').write_text('\n'.join(map(json.dumps, rows)) + '\nTraceback\n')
    for name, order in (('try-00-002', [1, 0, 2]), ('try-00-003', [2, 0, 1])):
        (asks / f'{name}.log.jsonl').write_text(json.dumps({'event': 'start', 'order': order}) + '\n')
        (asks / f'{name}.reached.json').write_text('{}')
    (asks / 'try-00-004.reached.json').write_text('{}')
    (made,) = course.descended()
    report = json.loads(made.read_text())
    assert [(entry['order'], entry['descent']) for entry in report['searched']] == [([1, 0, 2], True)] and report['origin'] == course.state['origin']
    assert made not in course.reports(), 'a round\'s report is a round\'s'


def check_failed(folder):
    """A round whose searches all fail ends the loop and says where to look; one that lost some goes on."""
    class Failed(Done):
        def wait(self):
            return 1

        def poll(self):
            return 1

    ended = []
    for name, lost in (('some', 'ab'), ('all', 'abc')):
        def stand_in(tool, arguments, log):
            arguments = list(map(str, arguments))
            return Failed() if tool == 'frame_orders.py' and Path(arguments[arguments.index('--output') + 1]).name in lost else Done()

        course = C.Course(C.parse(['--case', str(folder / 'case.json'), '--output', str(folder / name), '--build-dir', str(folder), '--poll', '0',
                                   '--no-shots', '--apart', '0.33']), stand_in)
        try:
            course.orders(1)
        except SystemExit as error:
            ended.append((name, str(error)))
    assert [name for name, _ in ended] == ['all'] and 'round-01' in ended[0][1], ended
    return len(ended)


def check_descents_fit(folder):
    """A phase makes as many of its descents as there is time for, and one with no time for any says so."""
    asked = {}
    for name, hours in (('some', '4'), ('none', '1')):
        orders = [[1, 0], [0, 1], [2, 0]]
        known = []
        for index, order in enumerate(orders):
            path = folder / f'{name}-{index}.json'
            path.write_text(route(720 + index))
            known.append({'route': str(path), 'order': order, 'ticks': 720 + index})
        asked[name] = []

        def stand_in(tool, arguments, log):
            arguments = list(map(str, arguments))
            if tool == 'order_descent.py':
                asked[name].append(arguments[arguments.index('--order') + 1])
            elif tool == 'frame_orders.py':
                output = Path(arguments[arguments.index('--output') + 1])
                output.mkdir(parents=True, exist_ok=True)
                (output / 'report.json').write_text(json.dumps({'searched': []}))
            elif tool in ('trim.py', 'pare.py'):
                Path(arguments[arguments.index('--output') + 1]).write_text(route(C.ticks_of(arguments[arguments.index('--route') + 1])))
            return Done()

        course = C.Course(C.parse(['--case', str(folder / 'case.json'), '--output', str(folder / name), '--build-dir', str(folder), '--poll', '0', '--no-shots',
                                   '--wide-beam', '0', '--stale', '0', '--rounds', '2', '--idle', '1', '--hours', hours, '--descend', '3', '--descend-hours', '1.5']), stand_in)
        course.state.update(best=known[0]['route'], ticks=720, known=known, rounds=[
            {'round': 1, 'refined': [{'order': [1, 0], 'steps': [720, 720, 720, 720], 'route': known[0]['route'], 'from': 'a.json'}]}])
        (folder / name / 'round-01').mkdir(parents=True)
        course.main()
        assert bool(course.state.get('undescended')) == (name == 'none')
    assert asked == {'some': ['1,0', '0,1'], 'none': []}, asked
    return len(asked['some'])


def check_noise(folder):
    """After a round that keeps nothing, the best route's order is searched again from --noise seeds with ranking noise,
    one after another on the whole arena; one sooner is refined and is the best, and is itself searched so after the next
    round that keeps nothing; a best route already searched so is not searched again; without --noise, never."""
    calls = []

    def stand_in(tool, arguments, log):
        arguments = list(map(str, arguments))
        value = lambda flag: arguments[arguments.index(flag) + 1]
        calls.append((tool, arguments))
        output = Path(value('--output'))
        if tool == 'frame_orders.py':
            output.mkdir(parents=True, exist_ok=True)
            (output / 'report.json').write_text(json.dumps({'searched': []}))
        elif tool == 'frame_beam.py' and '--soft' in arguments:
            # Seed 2 comes to 700, seed 1 to 730, whatever the best.
            output.write_text(route(700 if value('--seed') == '2' else 730))
        elif tool in ('trim.py', 'pare.py'):
            output.write_text(route(C.ticks_of(value('--route'))))
        return Done()

    best = folder / 'best.json'
    best.write_text(route(720))
    argv = ['--case', str(folder / 'case.json'), '--output', str(folder / 'out'), '--build-dir', str(folder), '--poll', '0', '--no-shots',
            '--wide-beam', '0', '--stale', '0', '--rounds', '8', '--idle', '2', '--arena', '30', '--order-beam', '1500', '--noise', '2']
    course = C.Course(C.parse(argv), stand_in)
    (folder / 'out' / 'round-01').mkdir(parents=True)
    course.state.update(best=str(best), ticks=720, known=[{'route': str(best), 'order': [1, 0], 'ticks': 720}], rounds=[
        {'round': 1, 'refined': [{'order': [1, 0], 'steps': [720, 720, 720, 720], 'route': str(best), 'from': 'a.json'}]}])
    state = course.main()
    noisy = [arguments for tool, arguments in calls if tool == 'frame_beam.py' and '--soft' in arguments]
    assert [(a[a.index('--seed') + 1], a[a.index('--order') + 1], a[a.index('--arena') + 1], a[a.index('--beam') + 1],
             a[a.index('--soft') + 1], a[a.index('--heat') + 1]) for a in noisy[:2]] == \
        [('1', '1,0', '30', '1500', '0.2', '25.0'), ('2', '1,0', '30', '1500', '0.2', '25.0')], 'two seeds, one after another, the whole arena'
    three = state['rounds'][2]
    assert three['round'] == 3 and three['asked'] is None and three['noise'] == [str(folder / 'out' / 'round-03' / 'noise-2.json')], three
    assert state['ticks'] == 700 and three['refined'][0]['steps'][0] == 700, 'the sooner one refined, and the best'
    assert len(noisy) == 4, 'the new best searched so once, after the next round that kept nothing; the old one not again'
    assert state['noised'] == state['best'] and [row['round'] for row in state['rounds']] == [1, 2, 3, 4, 5, 6], state['rounds']
    calls.clear()
    plain = C.Course(C.parse([*argv[:-2], '--output', str(folder / 'plain')]), stand_in)
    (folder / 'plain' / 'round-01').mkdir(parents=True)
    plain.state.update(best=str(best), ticks=720, known=[{'route': str(best), 'order': [1, 0], 'ticks': 720}], rounds=[
        {'round': 1, 'refined': [{'order': [1, 0], 'steps': [720, 720, 720, 720], 'route': str(best), 'from': 'a.json'}]}])
    plain.main()
    assert not any('--soft' in arguments for _, arguments in calls), 'without --noise, never'
    return [row['round'] for row in state['rounds']]


def check_seeded(folder):
    """After a seeded first round, its own route and the seed are refined, the soonest first, the seed by its own ticks
    and not by what the order model reckons its order at."""
    seed, found = folder / 'seed.json', folder / 'out' / 'round-01' / 'a' / 'order-00.json'
    seed.write_text(route(898))
    course = C.Course(C.parse(['--case', str(folder / 'case.json'), '--seed', str(seed), '--output', str(folder / 'out'), '--build-dir', str(folder)]))
    found.parent.mkdir(parents=True)
    found.write_text(route(893))
    (found.parent / 'report.json').write_text(json.dumps({
        'route': str(seed), 'order': [1, 0, 2], 'estimate': 383, 'searched': [{'order': [0, 1, 2], 'route': str(found), 'ticks': 893}]}))
    near = [row[0] for row in course.candidates(1)]
    assert near == [893, 898], near
    return near


def check_tether(folder):
    """--tether: every lane's vocabulary is made with it, one made without is refused, and so is a fighter with none."""
    import pickle
    import frame_beam as F
    case = lambda name: C.HERE.parent / f'local/phase5/{name}-cal-01-case/case.json'
    if not case('samus').exists() or not case('fox').exists():
        return None
    begin = lambda name, out, *more: C.Course(C.parse(['--case', str(case(name)), '--output', str(folder / out), '--build-dir', str(folder), *more]), None)
    pads = lambda course: {pickle.loads(path.read_bytes())['pads'] for path in course.vocabularies if path.exists()}
    count = len(F.STICKS) * len(F.BUTTONS)
    assert pads(begin('samus', 'with', '--tether')) == {count + len(F.STICKS)}
    assert pads(begin('samus', 'without')) == set(), 'made by the first survey or search, without it'
    F.Vocabulary(count).save(folder / 'plain.pkl')
    for name, out, more in (('samus', 'refused', ['--vocabulary', str(folder / 'plain.pkl')]), ('fox', 'none', [])):
        try:
            begin(name, out, '--tether', *more)
        except ValueError as error:
            assert 'tether' in str(error)
        else:
            raise AssertionError(f'{name} began with a tether')
    return count + len(F.STICKS)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path)
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    def case(folder):
        (Path(folder) / 'case.json').write_text(json.dumps({'id': 'fixture', 'origin': {'initialization': {}}}))
        return Path(folder).resolve()
    with tempfile.TemporaryDirectory() as folder:
        report = {'passed': True, **check(case(folder))}
    with tempfile.TemporaryDirectory() as folder:
        report['refills'] = check_refill(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['again'] = check_again(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['due'] = check_due_round(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['stale'] = check_stale(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['noise'] = check_noise(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['descend_beam'] = check_descend_beam(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['first_jobs'] = check_first_jobs(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['first_refill'] = check_first_refill(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['failed'] = check_failed(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['pooled'] = check_pooled(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        check_descended(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        check_planned(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['unarmed'] = check_unarmed(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['descents_fit'] = check_descents_fit(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['seeded'] = check_seeded(case(folder))
    with tempfile.TemporaryDirectory() as folder:
        report['tether'] = check_tether(Path(folder).resolve())
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
