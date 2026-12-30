#!/usr/bin/env python3
"""intercept: a target that moves is met where it will be. On an open floor a target runs at a unit a
tick past a fighter: a fighter ahead of it goes to meet it, one too slow to matter waits for it, and one
behind it chases it at its pace; a place it never comes near is
priced by the soonest it does; a shot's relative place meets it sooner than walking to it, when the
shot is fired early enough to arrive with it; two targets that pass each other are taken together where they
pass, and two that never do, never."""
import argparse
import math

import geometry as G
import intercept as I
import throw_survey as T


def main():
    floor = [(-200.0, 0.0, 200.0, 0.0, 1, 0, 1)]
    track = [{0: (-150.0 + tick, 20.0)} for tick in range(400)]
    field = G.Field(floor, {0: [place[0] for place in track]})
    guide = G.Guide([(0, field)])
    met = I.Intercept(guide, track, [0], 0, 399, 1, 2.0)
    # Ahead of it, 50 apart at tick 100: the two close at 3 a tick to within REACH, about 13 ticks.
    ahead = met.ticks(0, 0.0, 20.0, 100, 2.0)
    assert ahead is not None and abs(ahead - 13) <= 3, ahead
    # So slow it may as well stand: it waits until the target comes within REACH, about 38 ticks.
    waits = met.ticks(0, 0.0, 20.0, 100, 0.05)
    assert waits is not None and abs(waits - 38) <= 3, waits
    # Behind it by 40 at a pace of 2 a tick against its 1: it closes 1 a tick.
    behind = met.ticks(0, -90.0, 20.0, 100, 2.0)
    assert behind is not None and 25 <= behind <= 45, behind
    # Behind it at its own pace: never within the samples' reach any sooner than the walk to where it ends.
    slow = met.ticks(0, -90.0, 20.0, 100, 1.0)
    assert slow is None or slow > behind, (slow, behind)
    # Past the track's end there is nothing to meet.
    assert met.ticks(0, 0.0, 20.0, 450, 2.0) is None or not met.covers(0, 450)
    # 150 ahead of it, the two meet in about 46 ticks. A shot that breaks it from 60 ahead after 10 ticks
    # of flight is fired where the fighter can be 60 ahead of where the target will be 10 ticks on: 37.
    shot = I.Intercept(guide, track, [0], 0, 399, 1, 2.0, relative=[(60.0, 0.0, 10)])
    near, walk = shot.ticks(0, 100.0, 20.0, 100, 2.0), met.ticks(0, 100.0, 20.0, 100, 2.0)
    assert walk is not None and abs(walk - 46) <= 3, walk
    assert near is not None and abs(near - 37) <= 3, near
    # A break off a floor, good from one place at one time: from 190 at tick 110, 30 ticks to a break at 150. The walk
    # meets the target about 73 ticks on; past that time the place is worth no more than any other.
    bounce = I.Intercept(guide, track, [0], 0, 399, 1, 2.0, timed={0: [(150, 190.0, 20.0, 30)]})
    early, plain = bounce.ticks(0, 190.0, 20.0, 110, 2.0), met.ticks(0, 190.0, 20.0, 110, 2.0)
    assert abs(plain - 73) <= 4 and 28 <= early <= 42, (early, plain)
    assert bounce.ticks(0, 190.0, 20.0, 170, 2.0) == met.ticks(0, 190.0, 20.0, 170, 2.0), 'its time is past'
    # By its throws alone: from the one place at its time, and never by going to the target.
    alone = I.Intercept(guide, track, [0], 0, 399, 1, 2.0, timed={0: [(150, 190.0, 20.0, 30)]}, strikes=False)
    assert alone.ticks(0, 190.0, 20.0, 110, 2.0) == early and alone.ticks(0, 190.0, 20.0, 170, 2.0) is None
    # What a hand holds: its own item's throws, or with nothing in it any item's, later by coming by it.
    surveyed = {'ways': {13: (29, 'down', 3), 100: (29, 'down', 0)},
                'items': {13: {'relative': [(-20.0, 5.0, 30)], 'timed': {0: [(150, 190.0, 20.0, 30)]}},
                          100: {'relative': [(-20.0, 5.0, 24)], 'timed': {}}}}
    assert I.throws_of(surveyed, 13) == ([(-20.0, 5.0, 30)], {0: [(150, 190.0, 20.0, 30)]})
    empty, late = I.throws_of(surveyed, 0)
    assert I.merged(empty) == [(-20.0, 5.0, 53)] and late == {0: [(150, 190.0, 20.0, 59)]}
    assert I.throws_of(surveyed, 7) == ((), {}), 'an item no survey knows is thrown nowhere'
    assert I.moving(track, 0, 50) == [0] and I.moving([{0: (1.0, 1.0)}] * 10, 0, 9) == []
    # What a throw survey keeps of a target that stands still: the soonest break from each place, whatever it was thrown with,
    # and nothing of one that moves.
    rows = [(240, 8.0, 0.0, True, 1, 0.0, 'A', {0: 30, 1: 50}), (240, 8.4, 0.0, True, 1, 0.0, 'Z', {0: 24}), (240, 90.0, 0.0, True, 1, 0.0, 'A', {1: 9})]
    assert T.still(rows, {1}) == {0: [(8.4, 0.0, 24)]} and set(T.still(rows, set())[1]) == {(8.0, 0.0, 50), (90.0, 0.0, 9)}
    # On the ground a throw is pressed once the fighter has landed, however long the drop to the floor.
    pads = argparse.Namespace(neutral=lambda: 'rest')
    place, T.R.Place = T.R.Place, lambda origin, *rest: 'place'
    try:
        assert T.lead_in(pads, 0.0, 0.0, 1, 0.0, True, None, 'throw', 25)[1] == 25 and T.lead_in(pads, 0.0, 0.0, 1, 0.0, False, None, 'throw', 25)[1] == 1
    finally:
        T.R.Place = place
    # Two targets running at each other a unit a tick, meeting at x 0 at tick 150: within 24 of each other from
    # tick 138. A fighter 100 to the right at tick 100, at 2 a tick, is between them as they pass, about 47
    # ticks on; two that never pass are never taken together.
    crossing = [{0: (-150.0 + tick, 20.0), 1: (150.0 - tick, 20.0), 2: (-150.0 + tick, 120.0)} for tick in range(400)]
    lanes = G.Field(floor, {slot: [place[slot] for place in crossing] for slot in (0, 1, 2)})
    both = I.Intercept(G.Guide([(0, lanes)]), crossing, [0, 1, 2], 0, 399, 1, 2.0)
    together = both.joint(0, 1, 100.0, 20.0, 100, 2.0)
    assert together is not None and abs(together - 47) <= 3, together
    assert both.joint(1, 0, 100.0, 20.0, 100, 2.0) == together
    assert both.joint(0, 2, 100.0, 20.0, 100, 2.0) is None, 'apart the whole way'
    assert both.joint(0, 1, 100.0, 20.0, 170, 2.0) is None, 'past each other'
    print('{"passed": true}')


if __name__ == '__main__':
    main()
