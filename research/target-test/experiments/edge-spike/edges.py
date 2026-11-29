"""Spike: orders grown an edge at a time. An edge is a short search from a kept state to the break of one
more target; each level keeps the KEEP soonest states of distinct target sets and tries every target left."""
import json, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path('/home/gibson/projects/melee-decomp')
E = Path(__file__).parent
CASE = ROOT / 'research/target-test/local/phase5/mario-on-marth-ibg-cal-01-case/case.json'
KEEP, AT_ONCE, LIMIT = int(sys.argv[1]), 5, 1500
TARGETS = list(range(10))

def edge(node, target):
    """From a node to the break of one more target. A node is (the targets broken, in their order; a route
    that breaks them; the tick to search on from). The search is begun a break back, from where the route
    stood when the target before last broke: the first state to break a target is often one that cannot go
    on (it dies, or is deep in a move), and the state that takes the last target is the search's to choose
    for what comes next."""
    prefix, route, tick = node
    name = '-'.join(map(str, prefix + (target,)))
    out = E / f'e-{name}.json'
    log = out.with_suffix('.log.jsonl')
    if not log.exists() or '"event": "end"' not in log.read_text():
        order = list(prefix) + [target] + [t for t in TARGETS if t not in prefix and t != target]
        start = ['--route', str(route), '--from-tick', str(tick)] if route and tick else []
        command = [str(ROOT / '.venv/bin/python'), '-B', str(ROOT / 'research/target-test/native/frame_beam.py'), '--case', str(CASE),
                   '--build-dir', str(ROOT / 'build/host-21/native-gate'), '--arena', '6', '--beam', '600', '--vocabulary', str(E / 'v.pkl'),
                   '--frozen', '--tables', str(E / 'tables'), '--lift', '--steer', *start, '--order', ','.join(map(str, order)),
                   '--until', str(len(prefix) + 1), '--output', str(out)]
        try:
            subprocess.run(command, stdout=open(out.with_suffix('.txt'), 'w'), stderr=subprocess.STDOUT, timeout=LIMIT)
        except subprocess.TimeoutExpired:
            return None
    until = out.with_suffix('.until.json')
    if not until.exists():
        return None
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    stages = {row['stage']: row['tick'] for row in rows if row.get('event') == 'stage'}
    if len(prefix) + 1 not in stages:
        return None
    # The tick of the break: the route to it is that long. The next search goes on from where a state first
    # had the target before it down.
    return (prefix + (target,), until, stages.get(len(prefix), tick), len(json.loads(until.read_text())['pads']))

level, started = [((), None, 0, 0)], time.time()
results = E / 'levels.jsonl'
for depth in range(1, 11):
    asked = [(node[:3], target) for node in level for target in TARGETS if target not in node[0]]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        found = [node for node in pool.map(lambda pair: edge(*pair), asked) if node]
    best = {}
    for node in sorted(found, key=lambda node: node[3]):
        best.setdefault(frozenset(node[0]), node)
    level = sorted(best.values(), key=lambda node: node[3])[:KEEP]
    row = {'depth': depth, 'minutes': round((time.time() - started) / 60, 1), 'asked': len(asked),
           'found': sorted(([list(node[0]), node[3]] for node in found), key=lambda pair: pair[1]), 'kept': [[list(node[0]), node[3]] for node in level]}
    with open(results, 'a') as out:
        out.write(json.dumps(row) + '\n')
    if not level:
        break
