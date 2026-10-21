#!/usr/bin/env python3
"""Landing zones and search moves without the engine: a slope joined to a
flat run is one zone, a pass-through platform and a separate block are
others, a grounded position finds its zone, and cells link to their nearest
stored ancestor by pad prefix so zone changes come out with their ticks."""
import json
import random

import landings as LZ
import virtual_stage as V


def zone_cases():
    builder = V._Builder(random.Random(0), V.Params())
    builder.sloped([(-100, 0), (-50, 0), (-20, 30), (40, 30), (40, -10), (-100, -10)], ledge=False)
    builder.block(80, 40, 120, 50, ledge=False)
    builder.platform(-80, 60, -40)
    targets = [(-90 + 20 * i, 100, 0.0) for i in range(10)]
    geometry = builder.geometry((-60, 8, 0), targets, [], 'zones')
    zone_list = LZ.zones(geometry)
    kinds = sorted(z['kind'] for z in zone_list)
    assert kinds == ['platform', 'solid', 'solid'], kinds
    ground = LZ.zone_at(zone_list, -35, 15)      # on the slope
    assert ground == LZ.zone_at(zone_list, -70, 0) == LZ.zone_at(zone_list, 30, 30) is not None
    assert LZ.zone_at(zone_list, 100, 50) not in (None, ground)
    assert LZ.zone_at(zone_list, 0, 15) is None
    return geometry, zone_list


def move_cases(geometry, zone_list):
    ground, block = LZ.zone_at(zone_list, -70, 0), LZ.zone_at(zone_list, 100, 50)
    cells = [{'x': -70, 'y': 0, 'tick': 10, 'pads': 'aa' * 10},
             {'x': 100, 'y': 50, 'tick': 90, 'pads': 'aa' * 10 + 'bb' * 80},
             {'x': -60, 'y': 0, 'tick': 200, 'pads': 'aa' * 10 + 'bb' * 80 + 'cc' * 110},
             {'x': 110, 'y': 50, 'tick': 50, 'pads': 'dd' * 50}]
    assert LZ.ancestry(cells) == [None, 0, 1, None]
    _, found, stood = LZ.moves(geometry, cells, spawn_zone=ground)
    assert found == {(ground, block): 50, (block, ground): 110}, found
    assert stood == {ground, block}
    return {'moves': len(found)}


def main():
    geometry, zone_list = zone_cases()
    print(json.dumps({'passed': True, 'zones': len(zone_list), **move_cases(geometry, zone_list)}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
