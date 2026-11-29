"""Where a route's ticks go, between its breaks: the ticks the fighter could act, and those it could not
by what held it (a landing, a helpless fall, an attack or special it was inside, standing with nothing
pressed). A section that is mostly held ticks is one a better way through would be shorter than."""
import collections, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'native'))
import frame_beam as F, route as R, sim as S

case, build, path = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
first = int(sys.argv[4]) if len(sys.argv) > 4 else 85
origin = R.Origin(case)
route = R.load_route(path, origin)
LANDINGS = {42: 'landing', 43: 'landing after a special', **{motion: 'landing out of an aerial' for motion in range(70, 75)}}


def held(state, before):
    motion = state['motion_id']
    if motion in LANDINGS:
        return LANDINGS[motion]
    if motion in F.HELPLESS:
        return 'helpless fall'
    if not state['ground_or_air'] and motion == 14 and before is not None and before['motion_id'] == 14:
        return 'standing'
    if F.free(state):
        return None
    if motion in F.AERIALS:
        return 'inside an aerial'
    if motion >= 341:
        return 'inside a special'
    if 75 <= motion <= 91:
        return 'struck'
    return 'other move'


with R.RouteSession((build / 'scene-start-probe').resolve(), Path(__file__).resolve().parents[2] / 'local/extracted/files', origin) as session:
    with S.World(session, calibrate=False, geometry=False) as world, world.root.keep() as walker:
        state, before, section, sections, mask = walker.state, None, collections.Counter(), [], 0
        for tick, pad in enumerate(route.pads, 1):
            state, before = walker.step((pad,)), state
            if tick <= first:
                continue
            section[held(state, before) or 'free'] += 1
            if state['broken_targets'] != mask or tick == len(route.pads):
                sections.append((tick, bin(state['broken_targets'] ^ mask).count('1'), dict(section)))
                section, mask = collections.Counter(), state['broken_targets']
total = collections.Counter()
last = first
for tick, broke, counts in sections:
    total.update(counts)
    spent = tick - last
    print(f'to tick {tick} ({spent:3} ticks, {broke} broken): ' + ', '.join(f'{name} {ticks}' for name, ticks in sorted(counts.items(), key=lambda item: -item[1])))
    last = tick
print('in all: ' + ', '.join(f'{name} {ticks}' for name, ticks in sorted(total.items(), key=lambda item: -item[1])))
