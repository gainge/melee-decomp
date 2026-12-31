"""Try everything, keep the best few hundred, repeat.

The plainest search there is, and a place to begin one of your own. From every kept state
it tries each move of a small set for a few ticks, and keeps the states with the fewest
targets left and, among those, nearest to one: `lab.way` is the measure, with a share of the
width to each target still standing, and says which states can no longer land. `lab.pick`
counts two states in much the same place once, or the beam would soon be copies of one idea.

It has no plan: it goes for what is near and may leave a far target behind. It clears the
easier courses in minutes, and shows on the harder ones what a better measure would be
worth. It ends when every state it kept has fallen: another --width or --hold is then
another search, and a plan of one's own (lab.reach) mostly a better one.
"""


def arguments(parser):
    parser.add_argument('--width', type=int, default=300, help='states kept from one step to the next')
    parser.add_argument('--hold', type=int, default=4, help='ticks each move is held')


def search(lab, args, best):
    choices = [tuple(move) for move in lab.presses(args.hold)]
    # Most moves come to nothing in the middle of something: those are found out, and not asked again.
    matters, measure, fewest = lab.matters(choices), lab.way(*range(10), each=True), 10
    frontier = [lab.begin]
    while frontier:
        ends = lab.ask(frontier, choices, matters)
        there = ends[ends.alive | ends.won]
        if len(there) and there.targets.min() < fewest:
            fewest = int(there.targets.min())
            yield there.state(int(there.targets.argmin())).pads
        following = lab.take(ends, lab.pick(ends, measure, args.width))
        lab.free(*frontier)
        frontier = [state for state in following if state is not None]
