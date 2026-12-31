"""A course and a run as text and as a picture, for a reader with no browser.

The viewer (run_view.py) is for watching; this is for reading: what a script or an agent needs
to reason about a course is where things are, and about a run, what it did when.
"""
import math
from pathlib import Path
import struct
import zlib

import numpy as np

DIGITS = {'0': '111101101101111', '1': '010110010010111', '2': '111001111100111', '3': '111001111001111', '4': '101101111001001',
          '5': '111100111001111', '6': '111100111101111', '7': '111001010010010', '8': '111101111101111', '9': '111101111001111',
          '-': '000000111000000'}
FLOOR, PASSABLE, CEILING, WALL = (235, 235, 235), (90, 170, 255), (150, 95, 95), (130, 130, 130)
ROUTES = ((255, 200, 60), (110, 230, 130), (240, 120, 230), (90, 220, 230), (255, 140, 80))
LONG = 1400         # pixels on the longer side


def png(path, pixels):
    height, width, _ = pixels.shape
    rows = b''.join(b'\0' + pixels[row].tobytes() for row in range(height))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) +
                     chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def draw(path, lines, targets, spawn, ways=(), places=(), grid=50, broken=()):
    lines = [line for line in lines if line[6]]
    xs = [v for line in lines for v in line[0:3:2]] + [x for x, _ in targets.values()]
    ys = [v for line in lines for v in line[1:4:2]] + [y for _, y in targets.values()]
    x0, x1, y0, y1 = min(xs) - 25, max(xs) + 25, min(ys) - 25, max(ys) + 25
    scale = LONG / max(x1 - x0, y1 - y0)
    canvas = np.full((int((y1 - y0) * scale), int((x1 - x0) * scale), 3), 16, np.uint8)

    def at(x, y):
        return int((x - x0) * scale), int((y1 - y) * scale)

    def dot(x, y, colour, size=1):
        px, py = at(x, y)
        canvas[max(0, py - size):max(0, py + size + 1), max(0, px - size):max(0, px + size + 1)] = colour

    def line(a, b, colour, size=1):
        steps = int(math.dist(a, b) * scale) + 1
        for step in range(steps + 1):
            dot(a[0] + (b[0] - a[0]) * step / steps, a[1] + (b[1] - a[1]) * step / steps, colour, size)

    def text(px, py, words, colour, size=3):
        for index, letter in enumerate(words):
            for cell, on in enumerate(DIGITS[letter]):
                if on == '1':
                    top, left = py + cell // 3 * size, px + (index * 4 + cell % 3) * size
                    canvas[max(0, top):max(0, top + size), max(0, left):max(0, left + size)] = colour

    for x in range(math.ceil(x0 / grid) * grid, int(x1) + 1, grid):
        line((x, y0), (x, y1), (62, 62, 62) if not x else (36, 36, 36), 0)
        text(at(x, 0)[0] + 3, canvas.shape[0] - 14, str(x), (120, 120, 120), 2)
    for y in range(math.ceil(y0 / grid) * grid, int(y1) + 1, grid):
        line((x0, y), (x1, y), (62, 62, 62) if not y else (36, 36, 36), 0)
        text(3, at(0, y)[1] + 3, str(y), (120, 120, 120), 2)
    for a, b, c, d, kind, passable, _ in lines:
        line((a, b), (c, d), PASSABLE if passable else {1: FLOOR, 2: CEILING}.get(kind, WALL))
    for x, y, *_ in places:
        dot(x, y, (200, 80, 255), 2)
    for index, way in enumerate(ways):
        colour = ROUTES[index % len(ROUTES)]
        for before, after in zip(way, way[1:]):
            line(before, after, colour, 0)
        for x, y in way[::10]:
            dot(x, y, colour, 2)
    dot(*spawn, (60, 230, 90), 6)
    for number, (x, y) in targets.items():
        dot(x, y, (70, 45, 45) if number in broken else (215, 45, 45), int(6 * scale))
        px, py = at(x, y)
        text(px - 6, py - 10, str(number), (255, 255, 255), 4)
    png(path, canvas)


def floors(lines):
    """[(x0, x1, y0, y1, whether it can be passed through)], the floors that are there, joined ends made one."""
    ends = sorted((min(a, c), max(a, c), b if a <= c else d, d if a <= c else b, bool(passable))
                  for a, b, c, d, kind, passable, there in lines if there and kind == 1)
    out = []
    for floor in ends:
        joined = next((one for one in out if one[4] == floor[4] and math.dist((one[1], one[3]), (floor[0], floor[2])) < 0.1), None)
        if joined:
            joined[1], joined[3] = floor[1], floor[3]
        else:
            out.append(list(floor))
    return [tuple(round(v, 1) for v in floor[:4]) + (floor[4],) for floor in out]


def timetable(track, often, slack=3.0):
    """[[tick, x, y]] of something that moves, as few as have it go straight on between them, to within `slack`."""
    keep, spans = {0, len(track) - 1}, [(0, len(track) - 1)]
    while spans:
        first, last = spans.pop()
        if last - first < 2:
            continue
        part = np.linspace(0, 1, last - first + 1)[:, None]
        off = np.hypot(*(track[first:last + 1] - (track[first] + part * (track[last] - track[first]))).T)
        if off.max() > slack:
            middle = first + int(off.argmax())
            keep.add(middle)
            spans += [(first, middle), (middle, last)]
    return [[(index + 1) * often, round(float(track[index, 0]), 1), round(float(track[index, 1]), 1)] for index in sorted(keep)]


def course(lab):
    """What there is on a course, as plain values."""
    from ways import OFTEN
    ways, spawn = lab._ways, lab.root
    settled = lab.lines(130)
    unmoved = set.intersection(*({line[:4] for line in lines} for lines in ways.lines))
    out = {'start': lab.start.id, 'spawn': [round(spawn.x, 1), round(spawn.y, 1)], 'targets': [], 'floors': [], 'moving_floors': []}
    for slot, place in lab.target_positions(130).items():
        track = ways.track[:, slot]
        entry = {'target': slot, 'x': round(place[0], 1), 'y': round(place[1], 1),
                 'way_from_spawn': round(float(lab.distance(slot, spawn.x, spawn.y + 6, 130)), 0)}
        if slot in ways.moving:
            low, high = track.min(0), track.max(0)
            entry['moves'] = {'x': [round(float(low[0]), 1), round(float(high[0]), 1)], 'y': [round(float(low[1]), 1), round(float(high[1]), 1)]}
        out['targets'].append(entry)
    for x0, x1, y0, y1, passable in floors([line for line in settled if line[:4] in unmoved]):
        out['floors'].append({'x': [x0, x1], 'y': [y0, y1], 'passable': passable})
    # A line keeps its place in the list as it moves.
    soon = lab.lines(140)
    for index, line in enumerate(settled):
        over_time = [lines[index] for lines in ways.lines if index < len(lines)]
        if line[4] == 1 and line[:4] not in unmoved and any(seen[6] for seen in over_time):
            xs, ys = [min(seen[0], seen[2]) for seen in over_time], [seen[1] for seen in over_time]
            out['moving_floors'].append({'x': round(min(line[0], line[2]), 1), 'y': round(line[1], 1), 'width': round(abs(line[2] - line[0]), 1),
                                         'speed': [round((soon[index][axis] - line[axis]) / 10, 2) for axis in (0, 1)],
                                         'between': [[round(min(xs), 1), round(min(ys), 1)], [round(max(xs), 1), round(max(ys), 1)]],
                                         'passable': bool(line[5]),
                                         'times': timetable(np.stack([ways.moving_lines[:, index, [0, 2]].min(1), ways.moving_lines[:, index, 1]], 1), OFTEN)})
    return out


def course_text(value):
    rows = [f'{value["start"]}: spawn at ({value["spawn"][0]}, {value["spawn"][1]})', '', 'target       x       y   way from spawn']
    for one in value['targets']:
        moves = f'   moves: x {one["moves"]["x"][0]} to {one["moves"]["x"][1]}, y {one["moves"]["y"][0]} to {one["moves"]["y"][1]}' if 'moves' in one else ''
        rows.append(f'{one["target"]:>6} {one["x"]:>7} {one["y"]:>7} {one["way_from_spawn"]:>16}{moves}')
    rows += ['', 'floors (x from, to; y): ' + '; '.join(
        f'{one["x"][0]} to {one["x"][1]} at {one["y"][0]}' + (f'..{one["y"][1]}' if one['y'][0] != one['y'][1] else '') +
        (' (pass through)' if one['passable'] else '') for one in value['floors'])]
    alike = {}
    for one in value['moving_floors']:
        alike.setdefault((round(one['width']), *(round(v, 1) for v in one['speed'])), []).append(one)
    if alike:
        rows.append('moving floors, by width and speed a tick, each by its left end at tick 130:')
    for (width, across, up), same in sorted(alike.items()):
        low, high = [[pick(one['between'][end][axis] for one in same) for axis in (0, 1)] for end, pick in ((0, min), (1, max))]
        rows.append(f'  {width} wide, ({across:+}, {up:+}): ' + ' '.join(f'({one["x"]:g}, {one["y"]:g})' for one in same) +
                    f'; over time x {low[0]:g} to {high[0]:g}, y {low[1]:g} to {high[1]:g}')
        # Many in a row are a belt, which its speed tells of; a few are lifts, and when they are where matters.
        for one in same if len(same) <= 3 else ():
            rows.append('    ' + ' -> '.join(f'tick {tick} ({x:g}, {y:g})' for tick, x, y in one['times'][:9]) + (' ...' if len(one['times']) > 9 else ''))
    return '\n'.join(rows)


def fighter_name(lab):
    from definitions import resolve_setup
    return resolve_setup(lab.start.setup)[0].name


def actions(lab):
    """{motion id: name}, as the viewer has them."""
    from run_view import motion_names
    return {int(number): name for number, name in motion_names(fighter_name(lab)).items()}


def can_act(state):
    from frame_beam import free
    return free(state)


def run(lab, pads):
    """What a route did: {'legs': to each break, 'actions': each it began, 'result'}."""
    states, names = lab.trace(pads), actions(lab)
    legs, begun, before = [], [], lab.root
    leg, prices, at = None, lab.legs(measure=False) or {}, None
    for state in states:
        if state['motion_id'] != before['motion_id'] and state.tick >= lab.begin.tick:
            begun.append({'tick': state.tick, 'action': names.get(state['motion_id'], str(state['motion_id'])),
                          'x': round(state.x, 1), 'y': round(state.y, 1)})
        if leg is None:
            leg = {'from': before, 'still': 0, 'held': 0, 'path': 0.0}
        if state.tick > lab.begin.tick:
            moved = math.dist((state.x, state.y), (before.x, before.y))
            leg['path'] += moved
            leg['still'] += moved < 0.3
            leg['held'] += not can_act(state.fields)
        new = state.broken - before.broken
        if new:
            start = leg['from']
            since = max(start.tick, lab.begin.tick)
            legs.append({'targets': sorted(new), 'tick': state.tick, 'frames': state.frames, 'ticks': state.tick - since, 'x': round(state.x, 1), 'y': round(state.y, 1),
                         'action': names.get(state['motion_id'], str(state['motion_id'])), 'standing': state.standing, 'jumps_used': state['jumps_used'],
                         'still': int(leg['still']), 'held': int(leg['held']),
                         'alone': min((prices.get(at, {}).get(target) for target in new if prices.get(at, {}).get(target)), default=None),
                         'path': round(leg['path']), 'straight': round(math.dist((start.x, start.y), (state.x, state.y)))})
            leg, at = None, max(new)
        before = state
    last = states[-1]
    return {'start': lab.start.id, 'legs': legs, 'actions': begun,
            'end': {'tick': last.tick, 'frames': last.frames, 'over': last.over, 'won': last.won, 'x': round(last.x, 1), 'y': round(last.y, 1),
                    'left': sorted(set(range(10)) - last.broken)}}


def run_text(value, said):
    rows = [f'{value["start"]}: {said}', '',
            '  tick  frames  ticks  alone  target   broken from, doing                     still  held   path / straight']
    for leg in value['legs']:
        place = f'({leg["x"]}, {leg["y"]}) {leg["action"]}'
        rows.append(f'{leg["tick"]:>6} {leg["frames"]:>7} {leg["ticks"]:>6} {leg["alone"] or "-":>6}  {"+".join(map(str, leg["targets"])):<8} {place:<40} {leg["still"]:>4} {leg["held"]:>5} '
                    f'{leg["path"]:>6} / {leg["straight"]}')
    if value['end']['left']:
        rows.append(f'  never broken: {value["end"]["left"]}; it ends at tick {value["end"]["tick"]}, ({value["end"]["x"]}, {value["end"]["y"]})')
    if any(leg['alone'] for leg in value['legs']):
        rows.append('  alone: what a quick search took for the leg by itself, from rest (./btt legs). Far under the ticks, a leg is worth a look')
    rows += ['', 'actions, by the tick each began:']
    line = ' '
    for one in value['actions']:
        word = f' {one["tick"]} {one["action"]}'
        if len(line) + len(word) > 150:
            rows.append(line)
            line = ' '
        line += word + ','
    return '\n'.join(rows + [line.rstrip(',')])


def legs_text(table, orders):
    rows = ['ticks to each target from each other, by itself and from rest (- : not within 360)', '', '  from' + ''.join(f'{to:>5}' for to in range(10))]
    rows += [f'{"start" if at is None else at:>6}' + ''.join(f'{row.get(to, "-"):>5}' for to in range(10)) for at, row in table.items()]
    return '\n'.join(rows + ['', 'orders this adds up to least for:'] + [f'{ticks:>6}  {",".join(map(str, order))}' for ticks, order in orders])


def ticks_text(lab, pads, first, last):
    names, rows = actions(lab), ['  tick        x        y      vx      vy  jumps used  acts  action']
    for state in lab.trace(pads)[max(first, 1) - 1:last]:
        vx, vy = state['velocity']
        rows.append(f'{state.tick:>6} {state.x:>8.1f} {state.y:>8.1f} {vx:>7.2f} {vy:>7.2f} {state["jumps_used"]:>11}  {"yes" if can_act(state.fields) else "no":<4}  '
                    f'{names.get(state["motion_id"], state["motion_id"])}{"" if state.standing else " (air)"}, targets left {sorted(set(range(10)) - state.broken)}')
    return '\n'.join(rows)


def fighter(lab):
    """What the fighter does with each plain press, measured where it has room: guidance, by lab.put."""
    from landing import high_place
    names, neutral = actions(lab), lab.neutral
    base = lab.keep(lab.root, [[neutral] * 129])[0]
    x, y = high_place(lab)
    out = {'fighter': fighter_name(lab), 'air': {}, 'ground': {}}
    ways = {'': (0, 0), ' forward': (80, 0), ' back': (-80, 0), ' up': (0, 80), ' down': (0, -80), ' up-forward': (56, 56), ' down-forward': (56, -56)}
    presses = {f'{label}{way}': (button, stick) for button, label, allowed in (
        ('X', 'jump', ('', ' forward', ' back')), ('B', 'special', ('', ' forward', ' up', ' down')),
        ('A', 'attack', ('', ' forward', ' back', ' up', ' down')), ('L', 'air dodge', ('', ' forward', ' up', ' up-forward', ' down-forward')))
        for way, stick in ways.items() if way in allowed}

    def follow(first, stick, base, span):
        ends = lab.ask(base, [(*first, *(lab.pad(stick=stick),) * ticks) for ticks in range(span)])
        return ends[ends.alive]

    def told(ends, x0, y0, settle=1):
        free = ends.can_act & (np.arange(len(ends)) >= settle)
        until = int(free.argmax()) if free.any() else len(ends) - 1
        during = slice(0, until + 1)
        return {'rises': round(float((ends.y[during] - y0).max()), 1), 'goes': round(float(ends.x[until] - x0), 1),
                'falls_to': round(float(ends.y[until] - y0), 1), 'ticks': int(ends.tick[until] - base.tick), 'acts_after': bool(free.any()),
                'action': names.get(int(ends.motion_id[min(1, len(ends) - 1)]), '?')}
    for name, (button, stick) in presses.items():
        pad = lab.pad((button,), stick, triggers=(140, 0) if button == 'L' else (0, 0))
        ends = follow([lab.put(x, y, 1, pad)], stick, base, 130)
        if len(ends) > 2:
            entry = told(ends, x, y)
            if button == 'X':
                top = int(ends.y.argmax())
                entry.update(rises=round(float(ends.y[top] - y), 1), goes=round(float(ends.x[top] - x), 1), ticks=top + 1, falls_to=None)
            out['air'][name] = entry
    falls = follow([lab.put(x, y, 1)], (80, 0), base, 60)
    out['fall_speed'], out['drift_speed'] = round(float(-falls.vy.min()), 2), round(float(falls.vx.max()), 2)
    fast = follow([lab.put(x, y, 1), *[neutral] * 25], (0, -80), base, 20)
    out['fast_fall_speed'] = round(float(-fast.vy.min()), 2) if len(fast) else None
    # The longest floor that has room over it.
    wide = [(x1 - x0, (x0 + x1) / 2, max(y0, y1), x0) for x0, x1, y0, y1, _ in floors(lab._ways.lines[0])]
    for width, middle, height, left in sorted(wide, reverse=True):
        try:
            stand = lab.place(left + min(12.0, width / 2), height + 3, 1, stand=True)
        except ValueError:
            continue
        squat = round(stand['jumpsquat'])
        out['jumpsquat'] = squat
        for name, held in (('short hop', 1), ('full hop', squat + 1)):
            ends = lab.ask(stand, [[lab.pad(('X',))] * held + [neutral] * ticks for ticks in range(1, 60)])
            out['ground'][name] = {'rises': round(float((ends.y - stand.y)[ends.alive].max()), 1)}
        dash = lab.ask(stand, [[lab.pad(stick=(80, 0))] * ticks for ticks in range(1, 40)])
        steady = dash[dash.alive & dash.standing]
        out['ground']['run'] = {'speed': round(float(np.diff(steady.x).max()), 2) if len(steady) > 2 else None, 'floor': round(width)}
        lab.free(stand)
        break
    lab.free(base)
    return out


def fighter_text(value):
    rows = [f'{value["fighter"]}: jumpsquat {value.get("jumpsquat")}, drifts {value["drift_speed"]} and falls {value["fall_speed"]} a tick, '
            f'{value["fast_fall_speed"]} fast', '; '.join(f'{name} {what}' for name, what in value['ground'].items()), '',
            'in the air, still, facing right: rises   goes  ends at  ticks  then']
    for name, one in value['air'].items():
        rows.append(f'  {name:<26} {one["rises"]:>10} {one["goes"]:>6} {"" if one["falls_to"] is None else one["falls_to"]:>8} {one["ticks"]:>6}  '
                    f'{"can act" if one["acts_after"] else "helpless, or still held"} ({one["action"]})')
    rows += ['', 'Each is one plain press with the stick held; mashing, steering and walls do more (climb_survey.py).']
    return '\n'.join(rows)
