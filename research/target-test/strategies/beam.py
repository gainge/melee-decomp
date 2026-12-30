"""Try everything, keep the best few hundred, repeat.

The plainest search there is, and a place to begin one of your own. From every kept state
it tries each move of a small set for a few ticks, and keeps the states with the fewest
targets left and, among those, nearest to one. Two states in much the same place count
once, or the beam would soon be copies of one idea.

It has no plan: it goes for the nearest target and may leave a far one behind. It clears
the easier courses in minutes, and shows on the harder ones what a better measure of
"nearest" would be worth.
"""

FAR = 1000.0        # what a target with no way to it counts as


def arguments(parser):
    parser.add_argument('--width', type=int, default=300, help='states kept from one step to the next')
    parser.add_argument('--hold', type=int, default=4, help='ticks each move is held')


def moves(lab, hold):
    sticks = [(0, 0), (80, 0), (-80, 0), (0, 80), (0, -80), (56, 56), (-56, 56)]
    pads = [lab.pad(buttons, stick) for buttons in ((), ('X',), ('A',), ('B',)) for stick in sticks]
    pads += [lab.pad(('L',), stick) for stick in ((80, 0), (-80, 0), (56, -56), (-56, -56))]
    # A button is pressed once and let go, or the next press of it would not count.
    return [[pad] + [lab.pad(stick=stick)] * (hold - 1) for pad, stick in zip(pads, sticks * 4 + [(0, 0)] * 4)]


def merit(lab, state):
    left = [FAR if far is None else far for far in lab.distances(state).values()]
    return state.targets, min(left, default=0) + 0.2 * sum(left) / max(1, len(left))


def place(state):
    return (state['broken_targets'], round(state.x / 4), round(state.y / 4), round(state['velocity'][1]),
            state['jumps_used'], state['motion_id'])


def search(lab, args, best):
    choices, fewest = moves(lab, args.hold), 10
    # Nothing counts until the countdown is over.
    frontier = lab.keep(lab.root, [[lab.neutral] * 123])
    while frontier:
        found = {}
        for state, ends in zip(frontier, lab.look_all([(state, choices) for state in frontier])):
            for move, end in zip(choices, ends):
                if end is None or end.over and not end.won:
                    continue
                if end.targets < fewest or end.won:
                    fewest = end.targets
                    yield end.pads
                rank, key = merit(lab, end), place(end)
                if not end.over and (key not in found or rank < found[key][0]):
                    found[key] = rank, state, move
        if not fewest:
            return
        chosen = sorted(found.values(), key=lambda entry: entry[0])[:args.width]
        following = [ends[0] for ends in lab.keep_all([(state, [move]) for _, state, move in chosen])]
        lab.free(*frontier)
        frontier = following
