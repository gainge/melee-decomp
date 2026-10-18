"""Advantage-weighted proposal families for the archive search.

Every ordinary macro the search proposes (search.py Moves.program) is drawn
from one fixed distribution: an opening (none, a technique the state allows,
or a state-triggered move), a press and a stick direction. On a given fighter
and course only some of those combinations make headway from a given kind of
state, and nothing tells the search which. This module tags each proposal with
its family, measures the headway it realized against the guide, and resamples
families by a clipped exponential of their mean advantage, never to zero: the
advantage-weighted regression rule, applied online within one run to the
search's own branches rather than to a dataset. Nothing is authored per
fighter or course; the alphabet is the search's existing vocabulary, and
every weight starts neutral.

A family is (opening, press, direction class). Openings: `plain`, `tech:<class>`
for the technique classes techniques.py offers from the state (short-hop,
full-hop, wavedash, shield-drop, airdodge, wall-jump, fast-fall, double-jump),
and `trig:<kind>` for the server-timed moves (waveland, apex, wall-jump,
land). Direction classes are relative to the fighter's facing, so a family
transfers between facings. The state class is (airborne, touching a wall):
coarse, so the few thousand arms fill within a run.

The advantage of a proposal is, in units of one macro at the guide's travel
speed, how much nearer its best arrival came to the next target than the
guide expected: (estimate here) minus (ticks spent at speed plus the arrival's
estimate), the quantity Archive.learn_round compares. A proposal that broke
the target scores its ticks alone.
"""
import math

PRESSES = ('none', 'jump', 'attack', 'cstick', 'special', 'shield')
TRIGGERS = ('waveland', 'apex', 'apex-chain', 'wall-jump', 'land')
TECHNIQUE_CLASSES = ('short-hop', 'full-hop', 'wavedash', 'shield-drop', 'airdodge', 'wall-jump',
                     'fast-fall', 'double-jump')
DIRECTION_CLASSES = ('neutral', 'forward', 'up-forward', 'up', 'up-back', 'back',
                     'down-back', 'down', 'down-forward')


def technique_class(name):
    """The class of a technique name from techniques.py (`wavedash-down-left`
    is a wavedash), or None for one outside the alphabet."""
    for cls in TECHNIQUE_CLASSES:
        if name == cls or name.startswith(cls + '-'):
            return cls
    return None


def direction_class(stick, facing):
    """Which class a stick (x, y) falls in for a fighter facing `facing`."""
    x, y = stick
    if not x and not y:
        return 'neutral'
    angle = math.degrees(math.atan2(y, x * (1 if facing > 0 else -1))) % 360
    if angle > 330 or angle <= 30:
        return 'forward'
    if angle <= 75:
        return 'up-forward'
    if angle <= 105:
        return 'up'
    if angle <= 150:
        return 'up-back'
    if angle <= 210:
        return 'back'
    if angle <= 255:
        return 'down-back'
    if angle <= 285:
        return 'down'
    return 'down-forward'


def state_class(state):
    return (bool(state['ground_or_air']), bool(state['wall']))


def openings_for(state, technique_names):
    """The openings a state allows: plain, each technique class on offer, and
    every triggered move (the server decides whether its condition ever holds)."""
    classes = []
    for name in technique_names:
        cls = technique_class(name)
        if cls and cls not in classes:
            classes.append(cls)
    return ['plain'] + [f'tech:{c}' for c in classes] + [f'trig:{k}' for k in TRIGGERS]


class Bandit:
    """Mean advantage per (state class, family), decayed so a run's later
    rounds count more, and the clipped exponential weights that resample them."""

    def __init__(self, beta=0.5, w_max=8.0, floor=0.1, decay=0.98):
        self.beta, self.w_max, self.floor, self.decay = beta, w_max, floor, decay
        self.stats = {}             # (state class, family): [weighted sum, weighted count]
        self.observations = 0

    def observe(self, sclass, family, advantage):
        row = self.stats.setdefault((sclass, family), [0.0, 0.0])
        row[0] = row[0] * self.decay + advantage
        row[1] = row[1] * self.decay + 1.0
        self.observations += 1

    def mean(self, sclass, family):
        row = self.stats.get((sclass, family))
        return row[0] / row[1] if row and row[1] > 0 else None

    def weight(self, sclass, family):
        """Neutral until observed; then exp(mean advantage / beta), clipped
        above and floored below so no family is ever excluded."""
        mean = self.mean(sclass, family)
        if mean is None:
            return 1.0
        return min(self.w_max, max(self.floor, math.exp(mean / self.beta)))

    def choose(self, sclass, candidates, rng, count):
        """`count` families drawn with replacement by weight."""
        weights = [self.weight(sclass, c) for c in candidates]
        return rng.choices(candidates, weights, k=count)

    def summary(self, top=12):
        """The best and worst families by mean advantage with enough samples."""
        rows = [(sclass, family, row[0] / row[1], row[1]) for (sclass, family), row in self.stats.items()
                if row[1] >= 4]
        rows.sort(key=lambda r: r[2])
        fmt = lambda r: {'state': list(r[0]), 'family': list(r[1]), 'mean': round(r[2], 3), 'count': round(r[3], 1)}
        return {'observations': self.observations, 'arms': len(self.stats),
                'best': [fmt(r) for r in rows[-top:][::-1]], 'worst': [fmt(r) for r in rows[:top]]}

    def dump(self):
        return [{'state': list(sclass), 'family': list(family), 'sum': row[0], 'count': row[1]}
                for (sclass, family), row in self.stats.items()]
