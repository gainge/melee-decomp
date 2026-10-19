#!/usr/bin/env python3
"""Mined macros: a search's own successful branches, replayed as proposals.

The branch log (`search.py --log-branches`) records every ordinary proposal a
search executed with the cell it left, its program and its arrivals. Most of
those proposals were wasted; the few that made headway are, within a pairing
and the courses that share its geometry, the moves worth proposing again. This
module keeps those: a row whose realized advantage is in the top share of its
state class, a row whose arrivals broke a target, or a row that landed the
fighter on a surface it did not start on (a landing is how the search crosses
the course, and the archive's earliest-arrival rule hides most of them). Each
kept row becomes a segment: the program itself, conditions included, so a
replay adapts its timing to the new state as the original did; the state class
it left from (airborne, wall contact, jumps used, motion category); a coarse
signature of the geometry around the cell (sim.py's rays from the body,
quantized), so a segment is preferred where the surroundings look like where
it worked; and its provenance. Identical programs collapse to one segment.

In the search (`--mined`), a share of each pick's ordinary macro slots is
drawn from the segments of the cell's state class, preferring those whose
signature matches the cell's surroundings and falling back to the class
alone, or to the random generator when the library has nothing for the class.
Replays are tagged in the branch log (`mined`) and counted (`mined_branches`),
and are never credited to the families bandit: a segment is a fixed program,
not a family. The library is data the search produced; nothing in it is
authored per fighter or course, and the mining and replay are the same for
every pairing. Measured on the frozen benchmark before any default changes.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import random

SCHEMA = 'btt.mined-macros.v1'
# Rows kept per state class by advantage: the top share, counted among rows
# with a finite advantage.
QUANTILE = 0.9
# Segments kept per state class at most, highest advantage first; a library of
# tens of thousands of near-identical hops helps no more than a few thousand.
PER_CLASS = 4000
# The signature's rays and distance levels: 16 rays from sim.py, each
# quantized to near, mid or far (thirds of RAY_MAX), and one bit for any
# pass-through platform in range.
LEVELS = 3
# Share of a pick's ordinary macro slots drawn from the library.
SHARE = 0.25


# ---------------------------------------------------------------------------
# State classes and signatures

def class_of(air, wall, jumps_used, category):
    return (bool(air), bool(wall), int(jumps_used), str(category))


def class_of_state(state):
    """The class of a live state (search.py Cell.state)."""
    from search import category
    return class_of(state['ground_or_air'], state['wall'], state['jumps_used'], category(state['motion_id']))


def class_of_row(row):
    """The class of a branch-log row's cell."""
    return class_of(row['air'], row['wall'], row['jumps_used'], row['category'])


def class_key(cls):
    return '|'.join(str(int(v)) if isinstance(v, bool) else str(v) for v in cls)


def signature(lines, x, y):
    """The surroundings of a point as a short string: each ray's solid
    distance quantized to LEVELS, then one digit for any platform in range."""
    from sim import rays
    digits = []
    platform_seen = False
    for solid, platform in rays(lines, x, y):
        digits.append(str(min(LEVELS - 1, int(solid * LEVELS))))
        platform_seen |= platform < 1.0
    return ''.join(digits) + ('p' if platform_seen else '-')


def floor_below(lines, x, y, slack=2.0):
    """Index of the nearest enabled floor whose span covers x and whose height
    there is at or below y (within slack), or None: the surface a grounded
    state stands on, and for an airborne one the surface under it."""
    best = None
    for i, (x0, y0, x1, y1, kind, _, enabled) in enumerate(lines):
        if not enabled or kind != 1 or x1 == x0 or not min(x0, x1) - 1 <= x <= max(x0, x1) + 1:
            continue
        height = y0 + (y1 - y0) * (x - x0) / (x1 - x0)
        if height <= y + slack and (best is None or height > best[0]):
            best = (height, i)
    return None if best is None else best[1]


# ---------------------------------------------------------------------------
# Mining

def archive_for(log):
    """The archive dump written beside a branch log: `<puzzle>.archive.json`
    for a puzzle run's `<puzzle>.branches.jsonl.gz`, else `archive.json`."""
    log = Path(log)
    name = log.name
    if name.endswith('.branches.jsonl.gz'):
        candidate = log.with_name(name[:-len('.branches.jsonl.gz')] + '.archive.json')
        if candidate.is_file():
            return candidate
    candidate = log.with_name('archive.json')
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(f'no archive dump beside {log}')


def read_rows(log):
    with gzip.open(log, 'rt') as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def reasons(row, lines, free):
    """Why a row is worth keeping beyond its advantage: a break, or a landing on
    a surface other than the one under the cell. Arrivals carry no
    input-enabled flag, so a landing is a grounded, non-terminal arrival in
    free movement."""
    out = []
    if any(a['mask'] & ~row['mask'] for a in row['arrivals']):
        out.append('break')
    origin_floor = floor_below(lines, *row['position'])
    for a in row['arrivals']:
        if a['air'] or a['terminal'] or not free(a['motion']):
            continue
        floor = floor_below(lines, *a['position'])
        if floor is not None and floor != origin_floor:
            out.append('landing')
            break
    return out


def mine(logs, library_id, quantile=QUANTILE, per_class=PER_CLASS):
    """A library from branch logs: rows kept by advantage quantile within
    their state class, by a break or by a landing; identical programs merged
    (the first provenance kept, the reasons and best advantage pooled)."""
    from search import category
    free = lambda motion: category(motion) == 'free'
    segments, counts = {}, Counter()
    sources = []
    for log in logs:
        log = Path(log)
        archive = json.loads(archive_for(log).read_text())
        lines = archive['lines']
        origin = archive['origin']
        rows = list(read_rows(log))
        sources.append({'log': str(log), 'origin': origin, 'rows': len(rows)})
        by_class = defaultdict(list)
        for row in rows:
            if row['advantage'] is not None:
                by_class[class_of_row(row)].append(row['advantage'])
        threshold = {}
        for cls, values in by_class.items():
            values.sort()
            threshold[cls] = max(0.0, values[min(len(values) - 1, int(quantile * len(values)))])
        for row in rows:
            cls = class_of_row(row)
            why = reasons(row, lines, free)
            advantage = row['advantage']
            if advantage is not None and advantage > 0 and advantage >= threshold.get(cls, 0.0):
                why.append('advantage')
            if not why:
                continue
            steps = tuple((s['pad'], s['min'], s['max'], s['until'], s['param']) for s in row['program'])
            key = (cls, steps)
            found = segments.get(key)
            if found is None:
                segments[key] = {'class': list(cls), 'signature': signature(lines, *row['position']),
                                 'program': [dict(zip(('pad', 'min', 'max', 'until', 'param'), s)) for s in steps],
                                 'family': row.get('family'), 'why': sorted(set(why)),
                                 'advantage': advantage if advantage is not None else 0.0,
                                 'provenance': {'origin': origin, 'run': str(log.parent.name),
                                                'log': log.name, 'round': row['round'], 'tick': row['tick']},
                                 'seen': 1}
            else:
                found['seen'] += 1
                found['why'] = sorted(set(found['why']) | set(why))
                if advantage is not None and advantage > found['advantage']:
                    found['advantage'] = advantage
    kept = []
    for cls in {k[0] for k in segments}:
        rows = sorted((s for (c, _), s in segments.items() if c == cls),
                      key=lambda s: (-len(s['why']), -s['advantage']))
        kept += rows[:per_class]
        counts[class_key(cls)] = len(rows[:per_class])
    return {'schema': SCHEMA, 'id': library_id, 'quantile': quantile, 'per_class': per_class,
            'levels': LEVELS, 'sources': sources, 'counts': dict(sorted(counts.items())), 'segments': kept}


# ---------------------------------------------------------------------------
# Replay

class Library:
    """A loaded library indexed by state class and signature for the search."""

    def __init__(self, value):
        if value.get('schema') != SCHEMA:
            raise ValueError('unknown mined-macro library schema')
        self.id = value['id']
        self.segments = value['segments']
        self.by_class = defaultdict(list)
        self.by_signature = defaultdict(list)
        for index, segment in enumerate(self.segments):
            cls = class_of(*segment['class'])
            self.by_class[cls].append(index)
            self.by_signature[(cls, segment['signature'])].append(index)
        self._pads = {}

    @classmethod
    def load(cls, path):
        return cls(json.loads(Path(path).read_text()))

    @classmethod
    def resolve(cls, path, origin_id):
        """A library file, or a directory holding one per origin
        (`<origin id>.json`): per-origin libraries for a puzzle suite."""
        path = Path(path)
        if path.is_dir():
            path = path / f'{origin_id}.json'
        return cls.load(path)

    def pad(self, text):
        import route as R
        pad = self._pads.get(text)
        if pad is None:
            pad = self._pads[text] = R.Pad.from_hex(text)
        return pad

    def program(self, index, limit):
        import route as R
        steps = tuple(R.Step(self.pad(s['pad']), s['min'], s['max'], s['until'], s['param'])
                      for s in self.segments[index]['program'])
        return R.Program(steps, limit)

    def draw(self, state, lines, rng, count):
        """Up to `count` segment indices for the state: from the segments whose
        class and signature both match when there are any, else from the class;
        (indices, signature matched). Empty when the class is unknown."""
        if count <= 0:
            return [], False
        cls = class_of_state(state)
        pool = self.by_signature.get((cls, signature(lines, *state['position']))) if lines is not None else None
        matched = bool(pool)
        if not pool:
            pool = self.by_class.get(cls)
        if not pool:
            return [], False
        return [rng.choice(pool) for _ in range(count)], matched

    def describe(self):
        counts = Counter(class_key(class_of(*s['class'])) for s in self.segments)
        why = Counter(w for s in self.segments for w in s['why'])
        return {'id': self.id, 'segments': len(self.segments), 'classes': len(counts),
                'signatures': len(self.by_signature), 'why': dict(why), 'counts': dict(sorted(counts.items()))}


# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    mine_cmd = sub.add_parser('mine', help='branch logs to a library')
    mine_cmd.add_argument('logs', nargs='+', type=Path, help='branches.jsonl.gz files (their archive dumps lie beside them)')
    mine_cmd.add_argument('--output', type=Path, required=True)
    mine_cmd.add_argument('--id', help='library id (default: the output stem)')
    mine_cmd.add_argument('--quantile', type=float, default=QUANTILE)
    mine_cmd.add_argument('--per-class', type=int, default=PER_CLASS)
    show = sub.add_parser('show', help='library statistics')
    show.add_argument('library', type=Path)
    args = parser.parse_args()
    if args.command == 'mine':
        library = mine(args.logs, args.id or args.output.stem, args.quantile, args.per_class)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(library) + '\n')
        print(json.dumps(Library(library).describe()))
    else:
        print(json.dumps(Library.load(args.library).describe(), indent=1))


if __name__ == '__main__':
    main()
