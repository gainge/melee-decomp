#!/usr/bin/env python3
"""Fixed starts: the short form and the id name one start, what is not a start is refused in
words, and every registered fighter begins on every course and answers its controller.

Runs replayed from fixed starts to their claimed results are replay_runs.py's; this covers
the pairings no run has been registered for. The engine part skips without assets."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
import os
from pathlib import Path

import fixed_start as X
import route as R
from definitions import COURSES, FIGHTERS

TICKS = 126     # the start's countdown, after which the controller counts
ACTED = 12      # not longer: a flipper of Luigi's course hits who still stands at its start at tick 143


def names():
    assert X.identity(X.parse('mario@link')) == 'fixed.mario.link-targets.00000001'
    assert X.identity(X.parse('mario@')) == 'fixed.mario.mario-targets.00000001'
    seen = set()
    for spec in ('mario@link', 'mario@link:ibg', 'mario@link:seed=0x2', 'peach@luigi', 'peach@luigi:plain', 'peach@luigi:ibg:seed=7',
                 'bowser@pichu:cstick', 'peach@luigi:ibg:cstick'):
        start = R.open_start(spec)
        assert R.open_start(start.id).__dict__ == start.__dict__ | {'_rows': {}} and R.start_argument(spec) == start.id, spec
        assert R.start_facts(spec) == R.start_facts(start.id) and Path(start.id).name == start.id
        seen.add(start.id)
    assert len(seen) == 8
    assert X.identity(X.parse('peach@luigi:cstick:ibg')) == X.identity(X.parse('peach@luigi:ibg:cstick'))
    assert R.open_start('peach@luigi').rng_codes and not R.open_start('peach@luigi:plain').rng_codes
    for wrong in ('maro@link', 'mario@lnk', 'mario@link:ibq', 'mario@link:seed=0x100000000', 'mario@link:seed=x', 'fixed.mario.link-targets',
                  'fixed.mario.link-targets.steered.00000001', 'fixed.mario.link-targets.1'):
        try:
            R.start_argument(wrong)
        except argparse.ArgumentTypeError as error:
            assert str(error)
        else:
            raise AssertionError(f'{wrong} was taken for a start')
    assert not X.is_spec('/a/b@c/case.json') and not X.is_spec('case.json')
    fixed = R.open_start('mario@link')
    try:
        fixed.movie_for(R.Route(fixed.id, [fixed.neutral()]))
    except ValueError as error:
        assert 'not captured' in str(error)
    else:
        raise AssertionError('a movie was made from a start that has none')


def plays(pairing, executable, asset_root):
    """Why a pairing's start is not one a run can be made from, or None."""
    start = R.open_start('@'.join(pairing))
    still = start.neutral()
    try:
        with R.RouteSession(executable, asset_root, start) as session, R.RouteServer(session) as server:
            begun = server.step([still] * TICKS)
            if begun['terminal'] or begun['remaining_targets'] != 10:
                return pairing, f"doing nothing for {TICKS} ticks came to {begun}"
            stood, left, right, jumped = server.branches(
                [pad] * ACTED for pad in (still, start.pad(stick=(-80, 0)), start.pad(stick=(80, 0)), start.pad(buttons=('X',))))
    except R.RouteExecutionError as error:
        return pairing, error.stderr.decode(errors='replace').strip()[-300:]
    for state in (stood, left, right, jumped):
        if isinstance(state, Exception):
            return pairing, str(state)[-300:]
    # Not which way each went: some spawns are against a wall or at a ledge.
    motions = {(state['motion_id'], state['facing'], *state['position']) for state in (stood, left, right)}
    if len(motions) < 3:
        return pairing, 'the stick does nothing'
    return pairing, None if jumped['position'][1] > stood['position'][1] else 'the fighter does not jump'


def cstick(executable, asset_root):
    """The C-stick attacks where a start lets it through, and nowhere else."""
    for spec, attacks in (('mario@link', False), ('mario@link:cstick', True)):
        start = R.open_start(spec)
        still, pushed = start.neutral(), start.pad(cstick=(0, 80))
        with R.RouteSession(executable, asset_root, start) as session, R.RouteServer(session) as server:
            server.step([still] * TICKS)
            stood, struck = server.branches([[still] * ACTED, [pushed] * ACTED])
        assert (stood['motion_id'] != struck['motion_id']) == attacks, (spec, stood, struck)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    names()
    pairings = [(fighter, course) for fighter in FIGHTERS for course in COURSES]
    if not args.asset_root.is_dir():
        print('skip: no assets')
        return
    cstick(args.executable, args.asset_root)
    with ProcessPoolExecutor(os.cpu_count() or 1) as pool:
        failed = {'@'.join(pairing): why for pairing, why in
                  pool.map(partial(plays, executable=args.executable, asset_root=args.asset_root), pairings, chunksize=8) if why}
    report = {'fighters': len(FIGHTERS), 'courses': len(COURSES), 'pairings': len(pairings), 'failed': failed}
    if args.report:
        args.report.write_text(json.dumps(report, indent=1) + '\n')
    print(json.dumps(report))
    assert not failed, f'{len(failed)} pairings do not start'


if __name__ == '__main__':
    main()
