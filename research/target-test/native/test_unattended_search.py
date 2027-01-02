#!/usr/bin/env python3
"""unattended_search.py without a search: the time to beat in ticks, the settings a course's facts call for, and what a watch says
of a loop's folder and when. No game assets needed."""
import json
import os
import tempfile
from pathlib import Path

import frame_course
import unattended_search as P


def known(ticks=586, moving=(), still=range(10), throws=False):
    return {'beat': {'ticks': ticks}, 'on_the_course': {'moving': list(moving), 'still': list(still), 'throws_fighter': throws}}


def check_time():
    """The frames under a time are the most that show one: a displayed time is two frames' at places, and equalling it is no record."""
    for shown in (770, 840, 1121, 245, 1433):
        asked = P.beat(shown)
        assert P.centiseconds(asked['frames']) < shown <= P.centiseconds(asked['frames'] + 1), shown
        assert asked['ticks'] == asked['frames'] + P.STARTS
    assert P.beat(770)['ticks'] == 586 and P.centiseconds(427) == 711
    # (The sheets name fighters and courses in their own ways.)
    assert P.sheet_time(P.SHEETS['rta'], 'bowser', 'pichu-targets') == {'centiseconds': 770}
    assert P.sheet_time(P.SHEETS['tas'], 'bowser', 'pichu-targets') is None
    assert P.sheet_time(P.SHEETS['rta'], 'captain-falcon', 'donkey-kong-targets')['centiseconds']


def check_modes():
    assert P.mismatch('bowser', 'pichu-targets') and not P.mismatch('bowser', 'bowser-targets')
    assert not P.mismatch('sheik', 'zelda-targets') and P.mismatch('giga-bowser', 'bowser-targets')
    assert P.vocabulary_of('nobody', True)[0] != P.vocabulary_of('nobody', False)[0], 'a search with the C-stick does not write over what one without it learned'


def check_settings():
    """Whatever is chosen the loop takes, and each survey is asked for where the course has what it surveys."""
    def asked(*args, hours=6.0, **more):
        words = P.settings(known(*args, **more), hours, 30, 27)
        return frame_course.parse(['--case', 'c', '--output', 'o', '--build-dir', 'b', *words])
    still, one, many = asked(), asked(moving=(8,), still=range(8)), asked(moving=range(10), still=())
    assert (still.cycles, still.intercept, still.strikes) == (False, False, True)
    assert (one.cycles, one.intercept, one.strikes) == (True, False, True)
    assert (many.cycles, many.intercept, many.strikes) == (True, True, False)
    assert asked(throws=True).launch_survey and not still.launch_survey
    assert asked(900).order_beam < still.order_beam
    assert still.seed is None and still.target == 0, 'from nothing, and on past the time to beat'
    for hours in (2.0, 6.0, 12.0):
        assert asked(hours=hours).hours == hours and asked(hours=hours).descend_hours <= hours / 4


def check_watch(folder):
    """Each thing is said once, in the order it matters, and small gains are not."""
    loop, record = folder / 'course-1-x', {'beat': {'ticks': 586}, 'hours': 6.0, 'clock': 1000.0, 'told': {}}
    (loop / 'round-01/a').mkdir(parents=True)
    written = lambda path, text, at: ((loop / path).write_text(text), os.utime(loop / path, (at, at)))
    route = lambda path, ticks, at=2000.0: written(path, json.dumps({'pads': [0] * ticks}), at)
    look = lambda alive=True, now=3000.0: P.look(record, loop, alive, now)
    assert look() is None
    written('round-01/a/order-00.log.jsonl', '{"event": "tick", "depth": 90}\n', 1500.0)
    assert look()[0] == 'searching' and look() is None
    # What a search reached, a pair's timing and a report are not routes.
    route('round-01/a/gave.reached.json', 300), route('round-01/a/gave.leader.json', 290), route('round-01/a/pair-00.json', 255), route('round-01/a/pair-00.until.json', 255)
    written('round-01/a/report.json', '{"searched": []}', 2000.0)
    assert look() is None
    route('round-01/a/order-00.json', 707)
    what, said = look()
    assert what == 'first' and said['to_go'] == 121 and look() is None
    route('refined-01-0.json', 700)
    assert look() is None, 'one in a hundred is not worth a word'
    route('refined-01-1.json', 622)
    assert look()[0] == 'gain' and look() is None
    route('best.json', 586)
    what, said = look()
    assert what == 'beaten' and said['to_go'] == 0 and said['was'] == 622 and look() is None
    assert look(now=2000.0 + P.STALL * 3600)[0] == 'stalled' and look(now=2000.0 + P.STALL * 3600) is None
    written('round-01/a.log', f'Traceback (most recent call last):\n{P.STOPPED}\n', 2500.0)
    assert look() is None, 'a helper told to end is no crash'
    written('round-01/b.log', 'Traceback (most recent call last):\nTypeError: of a kind\n', 2500.0)
    what, said = look()
    assert what == 'crash' and list(said['logs'].values()) == ['TypeError: of a kind'] and look() is None
    assert look(alive=False) == ('ended', {**look(alive=False)[1], 'at_its_limit': False, 'ticks': 586})
    assert look(alive=False, now=1000.0 + 6 * 3600)[1]['at_its_limit']


def check_records(folder):
    """A pairing's record is added once, leaves the rest of the file as it stood, and is never written over."""
    path = folder / 'records.json'
    path.write_text(P.RECORDS.read_text())
    before = json.loads(path.read_text())
    assert json.dumps(before, indent=2, ensure_ascii=False) + '\n' == path.read_text(), 'the file is written as it is kept'
    asked = {'centiseconds': 123, 'source': 'a test'}
    assert P.recorded('nobody', 'pichu-targets', asked, path) and P.recorded('nobody', 'pichu-targets', asked, path) is None
    assert 'left as it is' in P.recorded('nobody', 'pichu-targets', {**asked, 'centiseconds': 124}, path)
    after = json.loads(path.read_text())
    assert after['records'].pop('nobody/pichu-targets') == asked and after == before


def check_words():
    for words in (['launch', '--fighter', 'bowser', '--course', 'pichu-targets'], ['facts', '--fighter', 'bowser', '--course', 'pichu-targets', '--no-cstick'],
                  ['watch'], ['status', 'course-1'], ['take', '--notes', 'n'], ['resume', '--hours', '2'], ['end']):
        P.argument_parser().parse_args(words)
    assert P.argument_parser().parse_args(['launch', '--fighter', 'x', '--course', 'y']).cstick is None


def main():
    check_time()
    check_modes()
    check_settings()
    check_words()
    with tempfile.TemporaryDirectory() as folder:
        check_watch(Path(folder))
        check_records(Path(folder))
    print(json.dumps({'passed': True}))


if __name__ == '__main__':
    main()
