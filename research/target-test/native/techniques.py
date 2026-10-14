"""Movement techniques as pad sequences, for any fighter.

Timing comes from the fighter's own state, never from a table of characters:
the route server reports `jumpsquat` (the fighter's jump_startup_time), and a jump
pressed on a tick leaves the ground exactly that many ticks later for every
registered fighter (ftCo_KneeBend_Anim jumps once the squat's frame reaches it).
Releasing the jump button during the squat makes it a short hop
(ftCo_KneeBend_Check_ShortHop); holding it through makes a full hop; an air dodge
on the first airborne tick lands at once (a wavedash). Shield drop is shield one
tick, then shield with the stick inside the drop window (SHIELD_DROP), offered on
platforms only (the server's `on_platform`). A wall jump is the stick smashed away
from a wall the airborne fighter touches (the server's `wall`), after drifting
into it if it is not already, for fighters that can (`can_wall_jump`). test_techniques checks all of this
for every fighter with a qualified case.

Stick directions are a fixed vocabulary rather than arbitrary angles: the
cardinals, the diagonals, and shallow angles 10, 20 and 30 degrees off horizontal
to each side, up and down (wavedash and drift angles live there).
"""
import math

FULL = 80


def _stick(degrees):
    return (round(FULL * math.cos(math.radians(degrees))), round(FULL * math.sin(math.radians(degrees))))


CARDINALS = {'right': 0, 'up': 90, 'left': 180, 'down': 270}
DIAGONALS = {'up-right': 45, 'up-left': 135, 'down-left': 225, 'down-right': 315}
SHALLOW = {name: degrees for angle in (10, 20, 30) for name, degrees in (
    (f'right-down{angle}', -angle), (f'right-up{angle}', angle),
    (f'left-down{angle}', 180 + angle), (f'left-up{angle}', 180 - angle))}
STICKS = {'neutral': (0, 0), **{name: _stick(d) for table in (CARDINALS, DIAGONALS, SHALLOW)
                                for name, d in table.items()}}
# Directions a wavedash or waveland lands along: straight down, the low
# diagonals and every shallow downward angle.
LANDING = ['down', 'down-left', 'down-right'] + [name for name in SHALLOW if '-down' in name]
DRIFT = ['neutral', 'left', 'right']
# Shield drop (ftCo_8009A080, from shield on a platform): the stick freshly at or
# below -x464 (0.66) down, but above the spot dodge's x314 (-0.70) and inside the
# roll's x31C (0.70) sideways, since the shield checks those first. On the 80
# scale that is y -53..-55 with |x| up to 55; x carries drift into the fall.
SHIELD_DROP = {'shield-drop': (0, -54), 'shield-drop-left': (-30, -54), 'shield-drop-right': (30, -54)}


class Techniques:
    """Technique pads for one origin's controller; pads are built once."""

    def __init__(self, origin):
        self.origin = origin
        self._pads = {}

    def pad(self, buttons=(), stick='neutral'):
        key = (buttons, stick)
        if key not in self._pads:
            triggers = (140, 0) if 'L' in buttons else (0, 0)
            self._pads[key] = self.origin.pad(buttons, {**STICKS, **SHIELD_DROP}[stick], triggers=triggers)
        return self._pads[key]

    def for_state(self, state):
        """(name, pads) for each technique that can start from this state."""
        squat = round(state['jumpsquat'])
        out = []
        if state['ground_or_air'] == 0:
            for drift in DRIFT:
                hold = self.pad(stick=drift)
                out.append((f'short-hop-{drift}', (self.pad(('X',), drift),) + (hold,) * squat))
                out.append((f'full-hop-{drift}', (self.pad(('X',), drift),) * (squat + 1)))
            if state['on_platform']:
                # The drop needs the shield up first: the same tick drops nothing.
                for name in SHIELD_DROP:
                    out.append((name, (self.pad(('L',)), self.pad(('L',), name))))
            for angle in LANDING:
                out.append((f'wavedash-{angle}', (self.pad(('X',)),) + (self.pad(),) * (squat - 1) +
                            (self.pad(('L',), angle),)))
        else:
            # Every direction: down ones waveland, shallow up ones climb.
            for angle in STICKS:
                out.append((f'airdodge-{angle}', (self.pad(('L',), angle),)))
            if state['wall'] and state['can_wall_jump']:
                # Wall jump (ftwalljump.c): moving into the wall, then the stick
                # smashed away from it. `wall` is the game's side: the wall lies
                # toward +x for +1. A fighter already drifting in needs only the
                # flick; one that is not drifts in first.
                toward = 'right' if state['wall'] > 0 else 'left'
                away = 'left' if state['wall'] > 0 else 'right'
                for flick in (away, f'{away}-up20', f'{away}-up30'):
                    out.append((f'wall-jump-{flick}', (self.pad(stick=flick),)))
                    out.append((f'wall-jump-in-{flick}', (self.pad(stick=toward), self.pad(stick=flick))))
            out.append(('fast-fall', (self.pad(), self.pad(stick='down'))))
            for drift in DRIFT:
                out.append((f'double-jump-{drift}', (self.pad(('X',), drift),)))
        return out
