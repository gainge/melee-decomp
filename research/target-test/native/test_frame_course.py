#!/usr/bin/env python3
"""frame_course: the loop round the order search, the trimmer and the frame beam, with
each tool replaced by a stand-in that writes what it is told to (their own tests cover
them). The first round is the model's picks from the seed on the whole arena; later
rounds are three searches on a third each (moves, the picks beyond them, and what
those two leave), sharing their claims and resumed from every report so far with
the refined routes as known; the routes of a round within
reach of the soonest there is are trimmed, passed over with other orders'
routes as ways and trimmed again, the soonest becoming the best route; it ends after
rounds that keep nothing, and run again on its folder goes on from the next round,
refining first what a round cut short had written."""
import argparse
import json
import tempfile
from pathlib import Path

import frame_course as C


def route(ticks):
    return json.dumps({'pads': [0] * ticks})


class Done:
    def wait(self):
        return 0


def check(folder):
    calls = []
    # What each round's searches write: {search: [(order, ticks)]}. Round 1: two routes. Round 2: a move sooner
    # than the best and a pick just behind it. Rounds 3 and 4: nothing within reach.
    script = iter([{'picks': [([1, 0, 2], 900), ([0, 1, 2], 800)]},
                   {'moves': [([0, 2, 1], 770)], 'picks': [([2, 1, 0], 785)], 'more': []},
                   {'moves': [([2, 0, 1], 990)], 'picks': [], 'more': []},
                   {'moves': [], 'picks': [], 'more': []},
                   {'moves': [], 'picks': [], 'more': [([1, 2, 0], 700)]}])
    rounds = {}

    def stand_in(tool, arguments, log):
        arguments = list(map(str, arguments))
        value = lambda flag: arguments[arguments.index(flag) + 1]
        many = lambda flag: [] if flag not in arguments else \
            arguments[arguments.index(flag) + 1:next((k for k in range(arguments.index(flag) + 1, len(arguments))
                                                      if arguments[k].startswith('--')), len(arguments))]
        calls.append((tool, arguments))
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
    (folder / 'vocabulary.pkl').write_bytes(b'v')
    argv = ['--case', str(folder / 'case.json'), '--seed', str(seed), '--output', str(folder / 'out'), '--build-dir', str(folder),
            '--arena', '32', '--vocabulary', str(folder / 'vocabulary.pkl'), '--idle', '2']
    parser_args = C.parse(argv)
    state = C.Course(parser_args, stand_in).main()
    out = folder / 'out'
    orders = [arguments for tool, arguments in calls if tool == 'frame_orders.py']
    first = orders[0]
    assert '--seed' in first and first[first.index('--route') + 1] == str(seed) and first[first.index('--arena') + 1] == '32', \
        'the first round is the picks from the seed, on the whole arena'
    assert '--resume' not in first and '--moves' not in first
    assert (out / 'vocabulary-a.pkl').read_bytes() == (out / 'vocabulary-b.pkl').read_bytes() == b'v', 'each search has a vocabulary of its own'
    # Round 1: the sooner route is refined and is the best (800 -> 797 trimmed -> 792 passed -> 789); the other is far behind it.
    one = state['rounds'][0]
    assert [row['steps'] for row in one['refined']] == [[800, 797, 792, 789]], one['refined']
    moves, picks, more = orders[1:4]
    best = str(out / 'refined-01-0.json')
    for asked in (moves, picks, more):
        assert asked[asked.index('--route') + 1] == best and '--seed' not in asked
        assert asked[asked.index('--resume') + 1] == str(out / 'round-01' / 'picks' / 'report.json'), 'a round resumes from every report'
        assert '--known' not in asked, 'the one refined route is its own'
        assert asked[asked.index('--claims') + 1] == str(out / 'round-02' / 'claims'), 'the three share their claims'
    assert [asked[asked.index('--arena') + 1] for asked in (moves, picks, more)] == ['12', '10', '10'], 'and the arena'
    assert moves[moves.index('--moves') + 1] == '3' and moves[moves.index('--tries') + 1] == '0'
    assert '--beyond' in picks and '--moves' not in picks and '--beyond' not in more and more[more.index('--moves') + 1] == '3'
    assert len({asked[asked.index('--vocabulary') + 1] for asked in (moves, picks, more)}) == 3
    # Round 2: the move (770) is sooner than the best (789) and the pick (785) within reach of the move: both are refined.
    # A pass finds nothing under 780 ticks, so the move is trimmed once (767) and is the best; the pick is trimmed to
    # 782, passed to 777 and trimmed to 774: known, and not the best.
    two = state['rounds'][1]
    assert [row['steps'] for row in two['refined']] == [[770, 767, 767, 767], [785, 782, 777, 774]], two['refined']
    passes = [arguments for tool, arguments in calls if tool == 'frame_beam.py']
    ways = passes[1][passes[1].index('--ways') + 1:]
    assert ways[0] == best and ways[1] == str(out / 'round-02' / 'picks' / 'order-00.json') and len(set(ways)) == len(ways) == 6, \
        'a pass goes by the best route and the best of other orders'
    assert ways[3:] == [str(out / folder / 'gave.reached.json') for folder in ('round-02/more', 'round-02/moves', 'round-02/picks')], \
        'and by what searches given up had reached'
    assert passes[1][passes[1].index('--beam') + 1] == '1000' and passes[1][passes[1].index('--band') + 1] == '2'
    assert passes[0][passes[0].index('--arena') + 1] == '32' and [asked[asked.index('--arena') + 1] for asked in passes[1:3]] == ['16', '16'], \
        'two routes are refined side by side, on half the arena each'
    assert passes[1][passes[1].index('--vocabulary') + 1] != passes[2][passes[2].index('--vocabulary') + 1]
    tools = [tool for tool, _ in calls]
    assert tools[4:12] == ['frame_orders.py'] * 3 + ['trim.py', 'trim.py', 'frame_beam.py', 'frame_beam.py', 'trim.py'], tools[:13]
    # Rounds 3 and 4 keep nothing within reach: it ends, the 700 of a fifth round never asked for.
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
    # Stopped in its first round and run again: the round's searches are not asked again, what they wrote is refined
    # (a step already taken is not taken again), and the second round resumes from their report.
    cut = folder / 'cut'
    (cut / 'round-01' / 'picks').mkdir(parents=True)
    (cut / 'round-01' / 'picks' / 'order-00.json').write_text(route(850))
    (cut / 'round-01' / 'picks' / 'report.json').write_text(json.dumps({'searched': [
        {'order': [0, 1, 2], 'found': [0, 1, 2], 'ticks': 850, 'route': str(cut / 'round-01' / 'picks' / 'order-00.json')}]}))
    (cut / 'refined-01-0.trim.json').write_text(route(840))
    del calls[:]
    rounds['round-02'] = {'moves': [], 'picks': [], 'more': []}
    again = C.Course(C.parse([*argv[:4], '--output', str(cut), *argv[6:], '--rounds', '2']), stand_in).main()
    assert [tool for tool, _ in calls] == ['frame_beam.py', 'trim.py'] + ['frame_orders.py'] * 3
    assert again['rounds'][0]['asked'] is None and again['rounds'][0]['refined'][0]['steps'] == [850, 840, 835, 832]
    assert str(cut / 'round-01' / 'picks' / 'report.json') in calls[2][1] and '--seed' not in calls[2][1]
    return {'rounds': [[row['steps'] for row in entry['refined']] for entry in state['rounds']], 'ticks': state['ticks']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path)
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        report = {'passed': True, **check(Path(folder).resolve())}
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
