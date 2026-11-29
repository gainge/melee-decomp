"""Spike: orders grown an edge at a time, best first.

A node is the targets broken in their order, with a route that breaks them. It is taken up in order of its
ticks so far and the least the targets left could add: each of them from whichever of the others (or the
node's last) it is cheapest after, by the pairs measured so far, and by a hopeful guess for a pair not yet
measured (the way between the two at a pace, or the way to a place a shot breaks the second from and the
shot's ticks). Taken up, a node is searched on to the WIDTH targets it is guessed cheapest to, each a search
of minutes begun a break back (edges.py). What an edge took is what its pair is known to cost, from then on.
"""
import collections, heapq, json, math, pickle, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT, CASE, BUILD, VOCABULARY, HOURS = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), float(sys.argv[5])
TARGETS = json.loads(sys.argv[6])           # {target: [x, y]}
TARGETS = {int(slot): tuple(place) for slot, place in TARGETS.items()}
START = tuple(json.loads(sys.argv[7]))      # where the fighter starts, and the tick it first moves
WIDTH, AT_ONCE, LIMIT, PACE, FIRST = 5, 5, 1500, 1.3, 85
learned = pickle.loads(VOCABULARY.read_bytes())
origin = json.loads(CASE.read_text())['origin']['id']
shots, lead = collections.defaultdict(list), learned.get('commit', {}).get(origin, {}).get('lead', 0)
for (x, y, slot), ticks in learned.get('shots', {}).get(origin, {}).items():
    shots[slot].append((x, y, ticks + lead))
measured = {}       # {(before, after): the least ticks an edge between them has taken}


def guess(before, after):
    start = START if before is None else TARGETS[before]
    walk = math.dist(start, TARGETS[after]) / PACE
    return min([walk] + [math.dist(start, (x, y)) / PACE + ticks for x, y, ticks in shots.get(after, ())])


def cost(before, after):
    return measured.get((before, after), guess(before, after))


def left(order):
    rest = [slot for slot in TARGETS if slot not in order]
    last = order[-1] if order else None
    return sum(min(cost(before, slot) for before in [last] + rest if before != slot) for slot in rest)


def edge(node, target):
    prefix, route, tick = node
    out = OUT / ('e-' + '-'.join(map(str, prefix + (target,))) + '.json')
    log = out.with_suffix('.log.jsonl')
    if not log.exists() or '"event": "end"' not in log.read_text():
        order = list(prefix) + [target] + [slot for slot in TARGETS if slot not in prefix and slot != target]
        start = ['--route', str(route), '--from-tick', str(tick)] if route and tick else []
        command = [str(ROOT / '.venv/bin/python'), '-B', str(ROOT / 'research/target-test/native/frame_beam.py'), '--case', str(CASE),
                   '--build-dir', str(BUILD), '--arena', '6', '--beam', '600', '--vocabulary', str(VOCABULARY), '--frozen',
                   '--tables', str(OUT / 'tables'), '--lift', '--steer', *start, '--order', ','.join(map(str, order)),
                   '--until', str(len(prefix) + 1), '--output', str(out)]
        try:
            subprocess.run(command, stdout=open(out.with_suffix('.txt'), 'w'), stderr=subprocess.STDOUT, timeout=LIMIT)
        except subprocess.TimeoutExpired:
            return None
    until = out.with_suffix('.until.json')
    rows = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    stages = {row['stage']: row['tick'] for row in rows if row.get('event') == 'stage'}
    if not until.exists() or len(prefix) + 1 not in stages:
        return None
    return (prefix + (target,), until, stages.get(len(prefix), tick), len(json.loads(until.read_text())['pads']))


OUT.mkdir(parents=True, exist_ok=True)
started, queue, seen, best, done = time.time(), [(left(()) + FIRST, 0, ((), None, 0, FIRST))], set(), {}, []
count = 0
while queue and time.time() - started < HOURS * 3600:
    hoped, _, node = heapq.heappop(queue)
    order, ticks = node[0], node[3]
    rest = sorted((slot for slot in TARGETS if slot not in order), key=lambda slot: cost(order[-1] if order else None, slot))[:WIDTH]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        found = [child for child in pool.map(lambda slot: edge(node[:3], slot), rest) if child]
    for child in found:
        pair, took = (order[-1] if order else None, child[0][-1]), child[3] - ticks
        measured[pair] = min(took, measured.get(pair, took))
        key = (frozenset(child[0]), child[0][-1])
        if len(child[0]) == len(TARGETS):
            done.append((child[3], list(child[0])))
        elif child[3] < best.get(key, math.inf):
            best[key] = child[3]
            count += 1
            heapq.heappush(queue, (child[3] + left(child[0]), count, child))
    # A node's place in the queue is by what was known when it was put there: said again with what is known now.
    queue = [(entry[2][3] + left(entry[2][0]), entry[1], entry[2]) for entry in queue]
    heapq.heapify(queue)
    with open(OUT / 'explored.jsonl', 'a') as out:
        out.write(json.dumps({'minutes': round((time.time() - started) / 60, 1), 'node': list(order), 'ticks': ticks, 'hoped': round(hoped),
                              'found': sorted([list(child[0]), child[3]] for child in found), 'done': sorted(done)[:3],
                              'next': [[list(entry[2][0]), entry[2][3], round(entry[0])] for entry in heapq.nsmallest(4, queue)]}) + '\n')
(OUT / 'measured.json').write_text(json.dumps([[before, after, ticks] for (before, after), ticks in sorted(measured.items(), key=str)]))
