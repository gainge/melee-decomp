#!/usr/bin/env python3
"""The walk the sketch takes for an order, place by place with its times: walk.py CASE BUILD VOCABULARY ORDER..."""
import pickle
import sys
from pathlib import Path

import sketch as K
from sketch import R, S

case, build, vocabulary, *orders = sys.argv[1:]
origin = R.Origin(Path(case))
with R.RouteSession((Path(build) / 'scene-start-probe').resolve(), (K.LOCAL / 'extracted/files').resolve(), origin) as session:
    with S.World(session, calibrate=False) as world:
        field, targets = world.guide.field_at(130), dict(world.track[130])
        with world.root.keep() as walker:
            state, K.START = walker.state, 0
            while state['input_disabled'] and K.START < 400:
                state, K.START = walker.step((origin.neutral(),)), K.START + 1
            start = tuple(state['position'])
        speeds = K.speeds_of(world, K.START)
        climb = sum(K.F.climbing(world)[0])
learned = pickle.loads(Path(vocabulary).read_bytes())
commit = learned.get('commit', {}).get(origin.id, {})
K.PRESS, K.HELD = float(commit.get('lead', K.PRESS)), float(commit.get('held', K.HELD))
sketch = K.Sketch(field, targets, learned.get('shots', {}).get(origin.id, {}), learned.get('behind', {}).get(origin.id, {}), start, speeds, climb,
                  learned.get('volleys', {}).get(origin.id, {}))
print('start', [round(v) for v in start], 'tick', K.START, 'speeds', [round(v, 2) for v in speeds], 'climb', round(climb, 1))
for text in orders:
    order = [int(slot) for slot in text.split(',')]
    price, picks = sketch.price(order)
    print(order, round(price, 1))
    last, clock, busy = len(sketch.nodes), float(K.START), float(K.START)
    for slot, n in zip(order, picks):
        node, travel, shared = sketch.nodes[n], sketch.table[last, n], sketch.one[last, n]
        began = clock - sketch.cost[n] if shared else max(clock + travel, busy)
        clock, busy = (clock, busy) if shared else (began + sketch.cost[n], began + sketch.held[n])
        x, y = field.centre(node[2])
        print(f'  target {slot} at {tuple(round(v) for v in targets[slot])}: {"shot" if node[6] else "hit "} from ({x:.0f},{y:.0f}) travel {travel:5.1f}'
              f' begins {began:4.0f} breaks {clock + node[4]:4.0f}' + (' (the same shot)' if shared else ''))
        last = n
