"""Try everything, keep the best few hundred, repeat.

The plainest search there is, and a place to begin one of your own. From every kept state
it tries each move of a small set for a few ticks, and keeps the states with the fewest
targets left and, among those, nearest to one. Two states in much the same place count
once, or the beam would soon be copies of one idea.

It has no plan: it goes for the nearest target and may leave a far one behind. It clears
the easier courses in minutes, and shows on the harder ones what a better measure of
"nearest" would be worth. It ends when every state it kept has fallen: another --width or
--hold is then another search, and a plan of one's own (lab.reach) mostly a better one.
"""
import numpy as np


def arguments(parser):
    parser.add_argument('--width', type=int, default=300, help='states kept from one step to the next')
    parser.add_argument('--hold', type=int, default=4, help='ticks each move is held')


def place(ends):
    """What is the same for states that are much the same, a row to each."""
    return np.stack([ends.broken_targets, np.round(ends.x / 4), np.round(ends.y / 4), np.round(ends.vy), ends.jumps_used, ends.motion_id], 1)


def search(lab, args, best):
    choices, merit, fewest = lab.presses(args.hold), lab.way(*range(10)), 10
    frontier = [lab.begin]
    while frontier:
        ends = lab.ask(frontier, choices)
        ends = ends[ends.alive | ends.won]
        if not len(ends):
            return
        ends = ends[np.argsort(merit(ends), kind='stable')]
        if ends.targets[0] < fewest:
            fewest = int(ends.targets[0])
            yield ends.state(0).pads
        ends = ends[ends.alive]
        _, first = np.unique(place(ends), axis=0, return_index=True)
        following = lab.take(ends, np.sort(first)[:args.width])
        lab.free(*frontier)
        frontier = [state for state in following if state is not None]
