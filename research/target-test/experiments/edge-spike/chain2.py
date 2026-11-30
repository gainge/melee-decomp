"""Spike: an order searched a section at a time, going on from several arrivals.

A section's search hands on the first state through its target at each place and by each move
(frame_beam --until-more), and the next section is searched from the WIDTH soonest of all the arrivals of
all the sections before it that differ so. The first state through a target is the one that took it by
whatever was quickest, and is often the worst off for the target after: a climbing special that leaves the
fighter helpless, ten ticks ahead of an aerial that leaves it a jump and a cycle of the next target sooner.
"""
import json, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT, CASE, BUILD, VOCABULARY = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
ORDER, WIDTH, MORE, BAND = [int(slot) for slot in sys.argv[5].split(',')], int(sys.argv[6]), int(sys.argv[7]), sys.argv[8]
SLACK, AGAIN = int(sys.argv[9]), int(sys.argv[10])
PLACE = 48.0       # the grain of the places arrivals are taken turn about from
OUT.mkdir(parents=True, exist_ok=True)


def search(name, count, route, tick, workers, way=None):
    """The arrivals through the order's `count`th target from a state: [(route, tick, place, air, motion)];
    for the last target, the routes that complete the course."""
    out = OUT / f'{name}.json'
    start = ['--route', str(route), '--from-tick', str(tick)] if route else []
    last = count == len(ORDER)
    command = [str(ROOT / '.venv/bin/python'), '-B', str(ROOT / 'research/target-test/native/frame_beam.py'), '--case', str(CASE),
               '--build-dir', str(BUILD), '--arena', str(workers), '--beam', '1000', *(['--ways', str(way)] if way else []), '--vocabulary', str(VOCABULARY), '--frozen',
               '--tables', str(OUT / 'tables'), '--lift', '--steer', '--band', BAND, *start, '--order', ','.join(map(str, ORDER)),
               *([] if last else ['--until', str(count), '--until-more', str(MORE)]), '--output', str(out)]
    try:
        subprocess.run(command, stdout=open(out.with_suffix('.txt'), 'w'), stderr=subprocess.STDOUT, timeout=1800)
    except subprocess.TimeoutExpired:
        return []
    if last:
        return [(out, len(json.loads(out.read_text())['pads']), None, None, None, len(json.loads(out.read_text())['pads']), len(ORDER), (route, tick))] if out.exists() else []
    index = out.with_suffix('.arrivals.json')
    return [(OUT / entry['route'], entry['tick'], entry['place'], entry['air'], entry['motion'], entry['acts'], entry['stage'], (route, tick))
            for entry in json.loads(index.read_text())] if index.exists() else []


started, nodes = time.time(), [(None, 0, None, None, None, 0, 0, None)]
for count in range(1, len(ORDER) + 1):
    # A state that took this target with the one before (a move that breaks two, or a shot that landed
    # while it went for the next) is through this section as it stands.
    through = [node for node in nodes if node[6] >= count]
    # Gone on from only if it can act within SLACK ticks of the soonest: one further behind than that is
    # behind by more than the search of its section would make up, and each costs a search.
    ahead = [node for node in nodes if node[6] < count]
    ahead = [node for node in ahead if node[5] <= min(other[5] for other in ahead) + SLACK]
    with ThreadPoolExecutor(WIDTH) as pool:
        found = through + [arrival for arrivals in pool.map(lambda item: search(f's{count:02d}-{item[0]}', count, item[1][0], item[1][1], 28 // len(ahead)),
                                                              enumerate(ahead))
                           for arrival in arrivals]
    searched = [arrival for arrival in found if arrival not in through]
    if searched and AGAIN:
        # Once more along the way of the arrival that can soonest act, from where its search began: a first
        # search's arrivals are what that search happened on, and the one worth going on from may be in none.
        best = min(searched, key=lambda arrival: arrival[5])
        found += search(f's{count:02d}-again', count, *best[7], 28, best[0])
    # By the tick each can next act, the places they can act from turn about. The soonest through the target
    # are so many ways of doing the quickest thing, and what a state is worth to the section after is when
    # and where it can begin it.
    places = {}
    for arrival in sorted(found, key=lambda arrival: arrival[5]):
        place = arrival[2]
        places.setdefault(place and (round(place[0] / PLACE), round(place[1] / PLACE)), []).append(arrival)
    nodes, rank = [], 0
    while len(nodes) < WIDTH and any(len(group) > rank for group in places.values()):
        nodes += [group[rank] for group in sorted(places.values(), key=lambda group: group[0][5]) if len(group) > rank][:WIDTH - len(nodes)]
        rank += 1
    print(json.dumps({'section': count, 'target': ORDER[count - 1], 'arrivals': len(found),
                      'searched': len(ahead), 'kept': [[tick, acts, motion, place, stage] for _, tick, place, _, motion, acts, stage, _ in nodes], 'minutes': round((time.time() - started) / 60, 1)}), flush=True)
    if not nodes:
        break
if nodes:
    print(json.dumps({'order': ORDER, 'ticks': nodes[0][1], 'route': str(nodes[0][0]), 'minutes': round((time.time() - started) / 60, 1)}), flush=True)
