#!/usr/bin/env python3
"""shot_survey: a course swept by blocks breaks what it breaks fired from every place of it, whether the places lie
together in one block or go on across many, and is not fired from where nothing near breaks anything."""
import geometry as G
import shot_survey as SS


def main():
    field = G.Field([(-300.0, 0.0, 300.0, 0.0, 1, 0, 1)], {0: [(0.0, 400.0)]})
    moves = [(0.0, 0.0, 0.0, 0.0), (1.0, 0.0, 6.0, -3.0)]
    dense = SS.placings([place for places in SS.blocks(field, SS.F.SHOT).values() for place in places], moves)
    # A shot from the left of one target, and one that goes on along the floor to another: a strip hundreds of units long.
    near = lambda x, y, facing: facing == 1 and abs(x - 100.0) < 17 and abs(y - 200.0) < 17
    along = lambda x, y, facing: facing == -1 and -250.0 < x < 150.0 and 0.0 < y < 9.0
    counted = []

    def fired(arena, base, origin, places, *rest):
        counted.extend(places)
        return [(x, y) if near(x, y, facing) or along(x, y, facing) else None for x, y, facing, *_ in places]

    fired, SS.fired = SS.fired, fired
    try:
        everywhere = dict(zip(dense, SS.fired(None, None, None, dense)))
        counted.clear()
        swept = SS.swept(None, None, None, field, moves, 0, SS.F.SHOT)
    finally:
        SS.fired = fired
    broke = lambda shots: {placing: shot for placing, shot in shots.items() if shot is not None}
    assert broke(everywhere) and broke(swept) == broke(everywhere), 'a sweep misses places that break something'
    assert len(counted) == len(set(counted)) == len(swept), 'a placing is fired twice'
    assert len(swept) < len(everywhere) / 3, (len(swept), len(everywhere), 'a sweep fires from all over the course')
    print('shot_survey: ok')


if __name__ == '__main__':
    main()
