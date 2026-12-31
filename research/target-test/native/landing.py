"""Whether a fighter in the air still has somewhere to come down.

How far a way is (ways.py) says nothing of whether the fighter can come back from it, and on a
course of gaps a search led by distance alone follows its nearest target off the edge. What a
fighter can still do is measured in the open over the course, once for each fighter: how far to
the side it gets for every height it ends above or below where it was, by drifting, its jumps and
its specials, and what is left of that part way through a special that leaves it helpless.

Walls, ceilings, ledges and jumps off walls are not in it, nor any way to steer a special but the
plain ones. It orders what to try; the engine says what is so.
"""
import json

import numpy as np

import route as R
from ways import cached

STEP = 4.0                       # units of height to a column
HIGH, LOW = 200.0, -400.0        # above and below where it was
COLUMNS = int((HIGH - LOW) / STEP)
CLEAR = 150.0                    # over the course's highest line, where falls are measured
TICKS = 170
FRAMES = 8                       # ticks of a special's animation told apart
SPECIAL = 1 << 20                # row keys from here on are a motion and a part of its animation
FALL_SPECIAL = range(35, 38)
HELD = 8                         # ticks a fighter in the middle of something goes on falling before it acts, where that is not measured
HOLDS = 1 << 21                  # row keys from here on are a motion: the frame of it from which the fighter acts again
VERSION = 5


def high_place(lab):
    """Somewhere with nothing near it, to measure in."""
    lines = lab.lines(130)
    across = [x for line in lines for x in (line[0], line[2])]
    return (min(across) + max(across)) / 2, max(max(line[1], line[3]) for line in lines) + CLEAR


def programs(lab, jumps):
    """(jumps pressed, pads after the first, where a special or a dodge was pressed or None)."""
    pad, out = lab.pad, []
    for side in (80, -80):
        drift = pad(stick=(side, 0))
        slant = 56 if side > 0 else -56
        last = [(('B',), (0, 80), (side, 0)), (('B',), (0, 80), (slant, 56)), (('B',), (0, 80), (0, 80)), (('B',), (side, 0), (side, 0)),
                (('L',), (slant, 56), (side, 0)), (('L',), (side, 0), (side, 0))]
        for count in range(jumps + 1):
            # A fighter of many jumps takes longer over each, and a press before it is done is lost.
            rise = ([pad(('X',), (side, 0))] * 5 + [drift] * (21 if jumps == 1 else 30)) * count
            out.append((count, rise + [drift] * TICKS, None))
            for buttons, stick, after in last:
                for wait in (0, 16) if count == 0 else (-14, 0, 12):
                    before = (rise + [drift] * max(wait, 0))[:len(rise) + wait]
                    press = pad(buttons, stick, triggers=(140, 0) if buttons == ('L',) else (0, 0))
                    out.append((count, before + [press] + [pad(stick=after)] * TICKS, len(before)))
    return out


def measure(lab):
    """{row key: how far to the side by height}, and the fighter's jumps and gravity."""
    x, y = high_place(lab)
    base = [lab.neutral] * 129
    rows = {}

    def fold(key, across, up, falling):
        """A trajectory, from a moment of it on, into a row."""
        row = rows.setdefault(key, np.full(COLUMNS, -np.inf))
        column = np.ceil((HIGH - up[falling]) / STEP).astype(int)
        inside = (column >= 0) & (column < COLUMNS)
        np.maximum.at(row, column[inside], np.abs(across[falling][inside]))

    with R.RouteServer(lab.session) as server, server.keep(base) as start:
        def fly(pads):
            out = []
            with start.keep(()) as walker:
                for pad in pads:
                    state = walker.step((pad,), binary=True)
                    if state['terminal'] or state['ground_or_air'] == 0:
                        break
                    out.append(state)
            return out
        first, holds = lab.put(x, y, 1), {}
        mashed = fly([first, *([lab.pad(('X',))] * 3 + [lab.neutral] * 27) * 7])
        begun = mashed[0]['jumps_used']
        jumps = max(state['jumps_used'] for state in mashed) - begun
        still = fly([first] + [lab.neutral] * 6)
        gravity = max(0.02, still[2]['velocity'][1] - still[3]['velocity'][1])
        speed = -min(state['velocity'][1] for state in fly([first] + [lab.neutral] * 90))
        for button in 'AB':
            for stick in ((0, 0), (80, 0), (-80, 0), (0, 80), (0, -80)):
                try:
                    seen = fly([first, lab.pad((button,), stick)] + [lab.neutral] * 120)[1:]
                except R.RouteExecutionError:
                    continue        # a special the engine does not play (Zelda's and Sheik's change)
                free = next((index for index, state in enumerate(seen) if index > 2 and lab.acts(state)), None)
                for index, state in enumerate(seen[:free]) if free is not None else ():
                    if not lab.acts(state):
                        motion = state['motion_id']
                        holds[motion] = max(holds.get(motion, 0), state['anim_frame'] + free - index)
        for count, pads, pressed in programs(lab, jumps):
            seen = fly([first] + pads)
            place = np.array([state['position'] for state in seen])
            falling = np.array([state['velocity'][1] <= 0 for state in seen])
            for left in range(count, jumps + 1):
                fold(left, place[:, 0] - x, place[:, 1] - y, falling)
            if pressed is None or pressed + 2 >= len(seen):
                continue
            after = seen[pressed + 1:]
            if any(lab.acts(state) for state in after[2:]):
                continue                  # not helpless after it: no worse off than its jumps say
            for index, state in enumerate(after, pressed + 1):
                fold(part(state['motion_id'], state['anim_frame']), place[index:, 0] - place[index, 0],
                     place[index:, 1] - place[index, 1], falling[index:])
        with server.keep([lab.neutral] * lab.begin.tick) as ground:
            hop = max(ground.step((lab.pad(('X',)),), binary=True)['position'][1] for _ in range(40)) - lab.begin.y
    return rows, begun, jumps, gravity, max(hop, 1.0), speed, holds


def part(motion, frame):
    motion, frame = np.asarray(motion), np.asarray(frame)
    helpless = (motion >= FALL_SPECIAL.start) & (motion < FALL_SPECIAL.stop)
    return SPECIAL + np.where(helpless, FALL_SPECIAL.start * 64, motion * 64 + np.clip(frame // FRAMES, 0, 63).astype(int))


def filled(row):
    """Coming down further never means getting less far, and past what was measured it goes on as it went."""
    row = np.maximum.accumulate(row)
    known = np.flatnonzero(np.isfinite(row) & (row > np.concatenate([[-np.inf], row[:-1]])))
    if len(known) < 2:
        return row
    last = known[-1]
    before = max(known[0], last - 8)
    slope = (row[last] - row[before]) / max(1, last - before)
    row[last:] = row[last] + slope * np.arange(COLUMNS - last)
    return row


class Landing:
    def __init__(self, lab, folder):
        import see
        name = f'landing-{VERSION}-{see.fighter_name(lab)}-{lab.session.executable_sha256[:12]}'.replace(' ', '-').replace('/', '-')

        def make():
            rows, begun, jumps, gravity, hop, speed, holds = measure(lab)
            keys = sorted(rows)
            return np.vstack([np.concatenate([[key], filled(rows[key])]) for key in keys] +
                             [np.concatenate([[HOLDS + motion, frame], np.zeros(COLUMNS - 1)]) for motion, frame in sorted(holds.items())] +
                             [np.concatenate([[-1, begun, jumps, gravity, hop, speed], np.zeros(COLUMNS - 5)])])
        table = cached(folder, name, make)
        self.begun, self.jumps, self.gravity = int(table[-1, 1]), int(table[-1, 2]), float(table[-1, 3])
        self.hop, self.speed = float(table[-1, 4]), float(table[-1, 5])
        held = table[:, 0] >= HOLDS
        self.free = np.full(1024, -1.0)         # by motion, the frame from which the fighter acts again
        self.free[table[held, 0].astype(int) - HOLDS] = table[held, 1]
        table = table[~held]
        self.keys, self.across = table[:-1, 0].astype(int), table[:-1, 1:]
        first = np.isfinite(self.across).argmax(1)
        self.tops = HIGH - first * STEP
        self.across = np.where(np.isfinite(self.across), self.across, 0.0)
        self.lab = lab
        # From a floor: a full jump, and then all it has in the air.
        self.whole = self.hop + float(self.tops[np.searchsorted(self.keys, self.jumps)])

    def _row(self, motion, frame, jumps_used):
        """Each state's row, and whether it is one of the end of a special that spends all."""
        key = part(motion, frame)
        row = np.minimum(np.searchsorted(self.keys, key), len(self.keys) - 1)
        spent = self.keys[row] == key
        left = np.clip(self.jumps - (jumps_used.astype(int) - self.begun), 0, self.jumps)
        return np.where(spent, row, np.searchsorted(self.keys, left)), spent

    def climb(self, vy, motion, frame, jumps_used, standing):
        """How far above where it is each state can still get."""
        row, spent = self._row(motion, frame, jumps_used)
        rise = self.tops[row] + np.where(~spent & (vy > 0), vy * vy / (2 * self.gravity), 0.0)
        # A special still under way carries it level at the least, and what only falls does not.
        under_way = spent & ~((motion >= FALL_SPECIAL.start) & (motion < FALL_SPECIAL.stop))
        return np.where(standing, self.whole, np.clip(rise, np.where(under_way, STEP, 0.0), self.whole))

    def short(self, x, y, vy, motion, frame, jumps_used, acts, standing, tick):
        """How many units short of any floor the fighter comes down from each state: 0 where it can land."""
        row, spent = self._row(motion, frame, jumps_used)
        # It rises on, or falls on for as long as it is held: an attack begun over a pit is long, and has been the end of many.
        free = self.free[np.clip(motion, 0, len(self.free) - 1)]
        held = np.where(acts, 0.0, np.where(free >= 0, np.maximum(0.0, free - frame), HELD))
        vy = vy.astype(float)
        # Falling already faster than a fall comes to by itself, it keeps that.
        most = np.maximum(self.speed, -vy)
        slowing = np.minimum(held, (vy + most) / self.gravity)
        fallen = vy * slowing - self.gravity * slowing * slowing / 2 - most * (held - slowing)
        on = np.where((vy > 0) & (held <= vy / self.gravity), vy * vy / (2 * self.gravity), fallen)
        y = y + np.where(spent, 0.0, on)
        out = np.zeros(len(x))
        when = self.lab._ways.floor_sample(tick)
        for sample in np.unique(when).tolist():
            these = np.flatnonzero((when == sample) & ~standing)
            floors = self.lab._ways.floors(sample)
            if not len(these) or not len(floors):
                out[these] = 0 if len(floors) else 1e3
                continue
            left_, right, height, solid = floors.T[:, None, :]
            px, py, top, which = x[these, None], y[these, None], self.tops[row[these], None], row[these, None]
            # What was measured is told to a step of height, and a floor's edge holds a fighter a little way off it.
            up = height - py - 1.5 * STEP
            gap = np.maximum(0, np.maximum(left_ - px, px - right) - 2.0)
            # Under solid ground the way up is round its end.
            under = (solid > 0) & (up > 0) & (gap == 0)
            gap = np.where(under, np.minimum(px - left_, right - px), gap)
            column = np.clip(np.ceil((HIGH - np.minimum(up, top)) / STEP).astype(int), 0, COLUMNS - 1)
            out[these] = (np.maximum(0, gap - self.across[which, column]) + 2 * np.maximum(0, up - top)).min(1)
        return out
