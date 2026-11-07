#!/usr/bin/env python3
"""The macro planner without the engine: the cost model's budget and tiers,
a small stage planned through all ten targets (a platform, a high ledge
past the jump budget's reach from the floor, a pit target, a moving one),
the DP against every order of a re-plan's last targets, re-planning from a
mid-route airborne state, an observed move becoming an edge, a target past
every reach left out, and a moving target's phase windows."""
import itertools
import json
import random
import time

import macro as M
import virtual_stage as V


def cost_cases():
    cost = M.PhysicalCost(M.FOX)
    budget = sum(h for h, _ in cost.tiers(True))
    assert abs(budget - (31.28 + 36.018 + 78.88)) < 1e-6, budget
    assert [k for _, k in cost.tiers(False)] == ['jump', 'special']
    assert cost.tiers(False, left=80.0) == [(78.88, 'special')]
    low, _ = cost.air(10, 20)
    high, left = cost.air(10, 100)
    assert 0 < low < high < M.INF and abs(left - (budget - 100)) < 1e-6
    assert cost.air(0, budget + 10)[0] == M.INF
    assert cost.air(0, budget + 10, walls=True)[0] < M.INF
    assert cost.air(400, 0)[0] == M.INF, 'a gap no airtime covers'
    assert cost.fall(50) < cost.fall(100)
    return {'budget': round(budget, 2), 'rise_20': round(low, 1), 'rise_100': round(high, 1)}


def stage():
    """A floor from -150 to 150 with a pit cut from its middle (-20..20),
    a platform 50 up on the left, a solid ledge 125 up on the right (above
    full hop and double jump together, so only the rising special reaches
    it), and targets on each, one in the pit and one sweeping."""
    builder = V._Builder(random.Random(0), V.Params())
    builder.block(-150, -10, -20, 0, ledge=False)
    builder.block(20, -10, 150, 0, ledge=False)
    builder.platform(-110, 50, -50)
    builder.block(90, 125, 140, 135, ledge=False)
    targets = [(-130, 12), (-90, 12), (-80, 70), (-60, 72), (0, -40),
               (70, 12), (120, 12), (115, 150), (0, 90), (-140, 100)]
    builder.sweep(8, targets[8], (60, 0), 600)
    return builder.geometry((-100, 15, 0), [(x, y, 0.0) for x, y in targets], [], 'macro')


def plan_cases(geometry):
    started = time.perf_counter()
    planner = M.MacroPlanner(geometry)
    built = time.perf_counter() - started
    assert planner.unreachable == [], planner.summary()
    assert planner.moving == [8], planner.moving
    plan = planner.plan()
    assert sorted(plan.order) == list(range(10)), plan.order
    ticks = [w.tick for w in plan.waypoints]
    assert min(ticks) == ticks[0] == M.ENTRY_TICKS and max(ticks) == plan.total, ticks
    assert abs(planner.evaluate_order(plan.order) - plan.total) < 1e-6, (planner.evaluate_order(plan.order), plan.total)
    # The DP's plan is no worse than any other order's evaluation.
    rng = random.Random(1)
    for _ in range(50):
        order = list(range(10))
        rng.shuffle(order)
        assert planner.evaluate_order(order) >= plan.total - 1e-6
    # The ledge's target needs a landing on the ledge or an airborne strike under it.
    ledge = next(w for w in plan.waypoints if w.target == 7)
    assert ledge.y > 100, ledge
    # Re-planning from a mid-route airborne state over the pit with every
    # target but three static ones broken: the DP matches the best of every
    # order of the three.
    mask = sum(1 << k for k in range(10) if k not in (0, 4, 7))
    replan = planner.replan(0.0, 30.0, mask, 400, grounded=False)
    left = [0, 4, 7]
    assert sorted(replan.plan.order) == left and replan.next_target == replan.plan.order[0]
    best = min(planner.evaluate_order(order, 0.0, 30.0, 400, grounded=False) for order in itertools.permutations(left))
    assert abs(best - replan.plan.total) < 1e-6, (best, replan.plan.total)
    target, finish = planner.next_target(0.0, 30.0, mask, 400, grounded=False)
    assert target == replan.next_target and abs(finish - replan.plan.total) < 1e-6, (finish, replan.plan.total)
    return planner, plan, {'build_seconds': round(built, 2), **planner.summary(), 'order': plan.order,
                           'total': round(plan.total, 1)}


def observed_cases(geometry, planner):
    """An observed move faster than the model's own price becomes an edge."""
    floor = M.LZ.zone_at(planner.zones, -100, 0)
    platform = M.LZ.zone_at(planner.zones, -80, 50)
    a, _ = planner.nearest_station(floor, -100)
    b, _ = planner.nearest_station(platform, -80)
    modelled = planner.dist[a][b]
    fast = M.MacroPlanner(geometry, pairwise_fill=False,
                          observed=[(floor, platform, 3, (planner.stations[a].x, 0.0), (planner.stations[b].x, 50.0))])
    assert fast.dist[a][b] <= 3 + 1e-6 < modelled, (fast.dist[a][b], modelled)
    return {'modelled': round(modelled, 1), 'observed': fast.dist[a][b]}


def unreachable_cases():
    builder = V._Builder(random.Random(0), V.Params())
    builder.block(-60, -10, 60, 0, ledge=False)
    targets = [(-50 + 11 * i, 20 if i else 300, 0.0) for i in range(10)]
    planner = M.MacroPlanner(builder.geometry((0, 15, 0), targets, [], 'high'), pairwise_fill=False)
    plan = planner.plan()
    assert plan.unreachable == [0] and sorted(plan.order) == list(range(1, 10)), (plan.unreachable, plan.order)
    return {'unreachable': plan.unreachable}


def window_cases():
    site = M.Site(0, 'air', 0, 0, window=(590, 10, 600))
    assert site.wait(595) == 0 and site.wait(605) == 0 and site.wait(20) == 570 and site.wait(1180) == 10
    assert abs(site.expected_wait - (600 - 21) ** 2 / 1200) < 1e-9
    return {'expected_wait': round(site.expected_wait, 1)}


def main():
    geometry = stage()
    report = {'cost': cost_cases()}
    planner, plan, report['plan'] = plan_cases(geometry)
    report['observed'] = observed_cases(geometry, planner)
    report['unreachable'] = unreachable_cases()
    report['windows'] = window_cases()
    print(json.dumps({'passed': True, **report}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
