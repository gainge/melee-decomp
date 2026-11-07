#!/usr/bin/env python3
"""Meso demonstrations: oracle moves and scripted climbs as action decisions.

A meso skill (rl_meso.py: stand on landing A, stand on landing B, fast) learns
from its own episodes, but the climbs it most needs are the ones random play
almost never finishes. This module supplies demonstrations a trainer can use
as a weak, decaying behaviour-cloning prior, from two sources:

- **Oracle moves.** For every training-split stage-suite stage with oracle
  archives, `landings.links` lists each zone change between a grounded cell
  and its nearest stored ancestor; per (A, B) pair the fastest links are
  tried in order. A move starts from the parent cell's pads on the stage
  itself (its own spawn), steps the child's extra pads tick by tick with the
  zone goal `sim.Goal.landing(B)` and ends on the first tick it stands on B,
  which may be well before the child cell. The truncated pads are decoded
  into the fewest decisions of the build's action space (`--actions`: v2,
  rl_env.ActionsV2, or v3, rl_env.ActionsV3) that reproduce them exactly
  (`Decoder`), and the decisions are replayed to the same landing, tick and
  state hash. Moves are dropped, and counted by reason, where the start is
  not on A, the goal is a moving zone, the replay never lands, or the space
  cannot express the pads (a stick outside its sticks, a button set or
  trigger it has no press for, or a button held across ticks that it has no
  hold for: v2 holds only the jump, v3 also the special and the shield).
- **Scripted climbs.** `rl_meso.ClimbScript` on `rl_meso.tasks_for` tasks of
  generated stages from the training seed range (offset `--script-first`,
  600000 by default, so no other dataset shares the stages), over a mix of
  presets; and, on each oracle stage, on the tasks whose pair the oracle made,
  which also gives the oracle-against-script comparison in the manifest.
  Only successes are kept. The script plays ActionsV2, whose indices are
  the same decisions in v3, so its rows are valid in either space.

Held-out suites (`heldout-*`, `evallog03-*` and any whose suite.json split is
not "training") are refused. Everything here is virtual-stage training data,
never evidence.

Output (`--output`, default local/search/meso/demos-01/ for v2 and demos-02/
for v3; a folder whose manifest declares another action schema is refused):
- `shard-NNNN.npz`, one per work unit, with N rows (one per decision):
    obs      float32 [N, D]  sim.observation toward the zone goal, at the
                             decision, time measured from the episode's start
    actions  int16   [N, 3]  (press, stick, wait) indices into the space's
                             presses, sticks and waits (rl_env.PRESSES,
                             STICKS and WAITS for v2; PRESSES_V3, STICKS_V3
                             and WAITS for v3)
    dt       float32 [N]     ticks the decision took
    weight   float32 [N]     1 / decisions in its episode, so every
                             demonstration weighs 1 whatever its length
    source   int8    [N]     0 oracle, 1 script
    episode  int32   [N]     index into the sidecar's episodes
    band     int8    [N]     rl_meso.BANDS index of the episode's rise
- `shard-NNNN.json`: {'schema', 'unit', 'rows', 'actions' (the action
  schema), 'episodes': [{'source',
  'where' (a script episode's 'generated' or 'oracle-stage'), 'stage',
  'start', 'goal' (zone ids), 'rise', 'run', 'band', 'ticks', 'oracle_ticks',
  'decisions', 'first'}]}; `ticks` are the episode's ticks to land,
  `oracle_ticks` the archive link's (an oracle move) or the oracle's landing
  on that pair (a script episode on an oracle stage), `first` its first row.
- `shard-NNNN.result.json`: the unit's specification and counts, written
  last; a build reuses every unit whose result matches its specification, so
  `--minutes` can stop a build early (the manifest lists the units left and
  `complete` is false) and the same command resumes it.
- `manifest.json`: shard paths and rows, episodes and rows per source,
  episodes per source and rise band, the oracle's counts (links, pairs,
  links tried, landed, decoded and verified, pairs kept and lost by band),
  drops by reason, script attempts and successes per band, the observation
  schema and names, the action schema and vocabularies, the split's sha256,
  origin, executable and arguments, and the oracle-against-script
  comparison. The comparison's starts differ: the oracle's is its archived
  cell anywhere on A, the script's the moved spawn over A's widest segment.

`shards(output)` lists a dataset's shard paths and `read_shard(path)` loads
one shard's arrays and sidecar.

    meso_demos.py build --suites local/search/stages/pieces-smoke-01 --script-stages 4
    meso_demos.py build --workers 6 --minutes 18  every training suite and the default script mix;
                                                  rerun until the manifest says complete
    meso_demos.py build --actions v3 --workers 6 --minutes 15   the same in ActionsV3, to demos-02/
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import gzip
import json
import multiprocessing
from pathlib import Path
import random
import time

import landings as LZ
import rl_env as E
import rl_meso as M
import route as R
import sim as S
import stage_suite as SS
import virtual_stage as V
from dtm_intake import ROOT, require

SCHEMA = 'btt.meso-demos.v1'
SHARD_SCHEMA = 'btt.meso-demo-shard.v1'
OUTPUT = ROOT / 'research/target-test/local/search/meso/demos-01'
OUTPUTS = {'v2': OUTPUT, 'v3': ROOT / 'research/target-test/local/search/meso/demos-02'}
SOURCES = ('oracle', 'script')
HELD_OUT_PREFIXES = ('heldout-', 'evallog03-')
SCRIPT_PRESETS = ('pieces', 'pieces-static', 'voids', 'default', 'static')
SCRIPT_FIRST = 600000        # offset into the training seed range
TRIES = 5                    # links tried per oracle pair, fastest first
POSITION_TOLERANCE = 1e-3    # archive positions are stored rounded


class Decoder:
    """Pads to the fewest decisions of an action space (rl_env.SPACES, ActionsV2
    by default) reproducing them exactly.

    Every decision's pads for a wait are the first `wait` pads of its
    longest wait (ActionsV2.pads, ActionsV3.pads), so one call per press
    finds every wait that matches at a position."""

    def __init__(self, origin, space=E.SPACES['v2']):
        self.space = space
        self.actions = space.actions(origin)
        self.longest = len(space.waits) - 1
        self.stick_of = {}           # pad record -> stick index, for every pad the space can emit
        sticks = set()
        for s in range(len(space.sticks)):
            for press in range(len(space.presses)):
                for pad in self.actions.pads(press, s, self.longest):
                    self.stick_of[pad.record] = s
            sticks.add(self.actions.pads(0, s, 0)[0].record[4:6])
        self.sticks = sticks

    def reason(self, pad):
        """Why a single pad is outside the space's vocabulary, or None."""
        if pad.record in self.stick_of:
            return None
        return 'stick' if pad.record[4:6] not in self.sticks else 'buttons'

    def decode(self, pads, previous=None):
        """(decisions, None) or (None, reason): decisions are (press, stick,
        wait) index triples; `previous` is the pad held before the first."""
        pads = tuple(pads)
        n = len(pads)
        for pad in pads:
            why = self.reason(pad)
            if why is not None:
                return None, why
        cost = [None] * (n + 1)
        choice = [None] * (n + 1)
        cost[n] = 0
        for i in range(n - 1, -1, -1):
            prev = pads[i - 1] if i else previous
            stick = self.stick_of[pads[i].record]
            best = None
            for press in range(len(self.space.presses)):
                out = self.actions.pads(press, stick, self.longest, prev)
                matched = 0
                while matched < len(out) and i + matched < n and out[matched] == pads[i + matched]:
                    matched += 1
                # Ties keep the earlier press and, within it, the longer wait.
                for w in range(len(self.space.waits) - 1, -1, -1):
                    wait = self.space.waits[w]
                    if wait <= matched and cost[i + wait] is not None and \
                            (best is None or cost[i + wait] + 1 < best[0]):
                        best = (cost[i + wait] + 1, (press, stick, w), wait)
            if best is not None:
                cost[i], choice[i] = best[0], (best[1], best[2])
        if cost[0] is None:
            return None, 'held'
        out, i = [], 0
        while i < n:
            decision, wait = choice[i]
            out.append(decision)
            i += wait
        return out, None

    def pads(self, decisions, previous=None):
        out = []
        for press, stick, wait in decisions:
            out += self.actions.pads(press, stick, wait, out[-1] if out else previous)
        return out


def unpack(text):
    return tuple(R.Pad.from_hex(text[i:i + 16]) for i in range(0, len(text), 16))


def band_of(rise):
    return next(i for i, (low, high) in enumerate(M.BANDS) if low <= rise < high)


def rise_run(goal, x, floor):
    """As rl_meso.tasks_for measures a task: the goal surface's point nearest
    a spawn SPAWN_LIFT above the floor, relative to the floor."""
    gx, gy = goal.nearest(x, floor + M.SPAWN_LIFT)
    return round(gy - floor, 2) + 0.0, round(abs(gx - x), 2)


def record(world, start, goal, decisions, decoder):
    """Replay decisions from a start toward a goal, observing before each,
    until they run out or the episode ends: (observations, dts, reached,
    ticks, final state)."""
    obs, dts = [], []
    with S.Sim(world, start, goal, observe=True) as sim:
        observation = sim.observe()
        for press, stick, wait in decisions:
            if sim.done:
                break
            obs.append(observation)
            before = sim.tick
            observation, _ = sim.step_pads(decoder.actions.pads(press, stick, wait, sim.pads[-1] if sim.pads else None))
            dts.append(sim.tick - before)
        return obs, dts, sim.reached, sim.tick - sim.episode_start, sim.state


def oracle_move(world, decoder, goal, start, segment):
    """One oracle move from a parked start: (episode fields, None) or (None,
    reason)."""
    with S.Sim(world, start, goal, observe=False) as sim:
        if sim.reached:
            return None, 'starts_on_goal'
        landed = None
        for i, pad in enumerate(segment):
            sim.step_pads((pad,))
            if sim.reached:
                landed = i + 1
                break
            if sim.done:
                return None, 'terminal'
        if landed is None:
            return None, 'no_landing'
        landing_hash = sim.state['hash']
    previous = start.pads[-1] if start.pads else None
    decisions, why = decoder.decode(segment[:landed], previous)
    if decisions is None:
        return None, why
    require(decoder.pads(decisions, previous) == list(segment[:landed]), 'decoded pads differ from the segment')
    obs, dts, reached, ticks, state = record(world, start, goal, decisions, decoder)
    if len(dts) != len(decisions) or not reached or ticks != landed or state['hash'] != landing_hash:
        return None, 'replay_mismatch'
    return {'ticks': landed, 'obs': obs, 'actions': decisions, 'dt': dts}, None


UNLANDED = ('start_mismatch', 'starts_on_goal', 'terminal', 'no_landing', 'native_stop')
UNDECODED = ('stick', 'buttons', 'held')


def oracle_stage(world, geometry, runs, decoder, counts, tries=TRIES):
    """Episodes of one stage's oracle moves, at most one per (A, B) pair.
    `runs` are cell lists (one per oracle archive, btt.archive-starts.v1);
    `counts` gathers links, pairs, links tried, landed, decoded and verified,
    pairs kept and lost (lost_band_K by the fastest link's rise) and a
    drop_REASON per link that failed."""
    zone_list = LZ.zones(geometry)
    kinds = {z['id']: z['kind'] for z in zone_list}
    candidates = {}
    for cells in runs:
        found, _ = LZ.links(zone_list, cells)
        counts['links'] += len(found)
        for p, i, a, b, ticks in found:
            if p is None or a is None:
                counts['links_without_parent_zone'] += 1
            elif kinds[a] == 'moving' or kinds[b] == 'moving':
                counts['links_moving_zone'] += 1
            else:
                candidates.setdefault((a, b), []).append((ticks, cells[p], cells[i]))
    episodes, starts = [], {}
    try:
        for (a, b), links in sorted(candidates.items()):
            counts['pairs'] += 1
            goal = S.Goal.landing(zone_list[b]['segments'])
            links.sort(key=lambda link: (link[0], link[2]['pads']))
            for oracle_ticks, parent, child in links[:tries]:
                require(child['pads'].startswith(parent['pads']), 'a link child does not extend its parent')
                counts['tried'] += 1
                start = starts.get(parent['pads'])
                if start is None:
                    start = starts[parent['pads']] = world.start(unpack(parent['pads']))
                x, y = start.state['position']
                if abs(x - parent['x']) > POSITION_TOLERANCE or abs(y - parent['y']) > POSITION_TOLERANCE or \
                        start.state['ground_or_air'] or LZ.zone_at(zone_list, x, y) != a:
                    fields, why = None, 'start_mismatch'
                else:
                    try:
                        fields, why = oracle_move(world, decoder, goal, start,
                                                  unpack(child['pads'][len(parent['pads']):]))
                    except R.RouteExecutionError:     # a native stop: the move is lost, the stage goes on
                        fields, why = None, 'native_stop'
                counts['landed'] += why not in UNLANDED
                counts['decoded'] += why not in UNLANDED + UNDECODED
                if fields is None:
                    counts[f'drop_{why}'] += 1
                    continue
                counts['verified'] += 1
                rise, run = rise_run(goal, x, y)
                episodes.append({'source': 'oracle', 'start': a, 'goal': b, 'rise': rise, 'run': run,
                                 'band': band_of(rise), 'oracle_ticks': oracle_ticks, **fields})
                counts['pairs_kept'] += 1
                break
            else:
                counts['pairs_lost'] += 1
                _, parent, _ = links[0]
                counts[f'lost_band_{band_of(rise_run(goal, parent["x"], parent["y"])[0])}'] += 1
    finally:
        for start in starts.values():
            start.close()
    return episodes


def script_episode(stages, task, script):
    """ClimbScript on a meso task as rl_meso.rollout runs it, observing before
    each decision: the episode's fields, or None when it fails."""
    world = stages.world(task)
    goal = stages.goal(task)
    obs, actions, dts = [], [], []
    pads_of = E.ActionsV2(world.world.origin).pads
    script.reset()
    with S.Sim(world.world, world.start(world.ready), goal, observe=True) as sim:
        observation = sim.observe()
        while not sim.done and sim.tick - sim.episode_start < M.HORIZON:
            press, stick, wait = script(sim.state, goal)
            obs.append(observation)
            actions.append((press, stick, wait))
            before = sim.tick
            observation, _ = sim.step_pads(pads_of(press, stick, wait, sim.pads[-1] if sim.pads else None))
            dts.append(sim.tick - before)
        if not sim.reached:
            return None
        return {'source': 'script', 'start': task.start, 'goal': task.goal, 'rise': task.rise, 'run': task.run,
                'band': task.band, 'oracle_ticks': task.oracle_ticks, 'ticks': sim.tick - sim.episode_start,
                'obs': obs, 'actions': actions, 'dt': dts}


def script_stage(stages, key, geometry, moves=None, only_oracle=False, counts=None):
    """(successful episodes, attempts by band, comparison rows) of ClimbScript
    on a stage's tasks; `moves` labels pairs with the oracle's ticks and
    `only_oracle` keeps to those pairs. A native stop fails its episode and
    counts as script_native_stop; a start the fighter never stands on skips
    its tasks, each counted as script_unready_start."""
    tasks = M.tasks_for(key, geometry, moves)
    if only_oracle:
        tasks = [t for t in tasks if t.oracle_ticks is not None]
    episodes, attempts, rows = [], Counter(), []
    try:
        for task in tasks:
            try:
                world = stages.world(task)
            except ValueError:
                if counts is not None:
                    counts['script_unready_start'] += 1
                continue
            try:
                episode = script_episode(stages, task, M.ClimbScript(world.world.attributes))
            except R.RouteExecutionError:
                episode = None
                if counts is not None:
                    counts['script_native_stop'] += 1
            attempts[task.band] += 1
            if episode is not None:
                episodes.append(episode)
            if task.oracle_ticks is not None:
                rows.append({'start': task.start, 'goal': task.goal, 'rise': task.rise, 'band': task.band,
                             'oracle_ticks': task.oracle_ticks,
                             'script_ticks': None if episode is None else episode['ticks']})
    finally:
        stages.close()
    return episodes, attempts, rows


def training_suites(paths):
    """Stage-suite folders checked for the training split."""
    out = []
    for path in paths:
        path = Path(path)
        suite = json.loads((path / 'suite.json').read_text())
        require(not path.name.startswith(HELD_OUT_PREFIXES) and suite.get('split') == 'training',
                f'{path} is not a training-split suite')
        out.append(path)
    return out


def default_suites():
    return [p.parent for p in sorted(SS.STAGES.glob('*/suite.json'))
            if not p.parent.name.startswith(HELD_OUT_PREFIXES)
            and json.loads(p.read_text()).get('split') == 'training']


def oracle_stages(suites):
    """Stage folders with at least one oracle archive."""
    return [stage for suite in suites for stage in sorted(p for p in suite.iterdir() if p.is_dir())
            if (stage / 'stage.json').is_file() and any(stage.glob('oracle-s*/starts.json.gz'))]


def read_runs(stage):
    runs = []
    for path in sorted(stage.glob('oracle-s*/starts.json.gz')):
        with gzip.open(path, 'rt') as source:
            value = json.load(source)
        require(value.get('schema') == 'btt.archive-starts.v1' and not value['prefix'],
                f'{path}: expected archive starts without a prefix')
        runs.append(value['cells'])
    return runs


def run_unit(unit):
    """One work unit in its own process: its episodes written as one shard,
    and its counts returned. Script attempts and successes are counted per
    (where, band), where is 'generated' or 'oracle-stage'."""
    from puzzles import find_origin
    origin = find_origin(unit['origin'])
    exe, assets = Path(unit['executable']), Path(unit['asset_root'])
    counts, attempts, rows, episodes = Counter(), Counter(), [], []
    started = time.perf_counter()
    space = E.space(unit.get('actions', 'v2'))
    if unit['kind'] == 'oracle':
        decoder = Decoder(origin, space)
        for folder in unit['stages']:
            folder = Path(folder)
            geometry = V.Geometry.from_json(json.loads((folder / 'stage.json').read_text()))
            name = SS.repo_path(folder)
            world = E.StageWorld(exe, assets, origin, geometry)
            try:
                found = oracle_stage(world.world, geometry, read_runs(folder), decoder, counts, unit['tries'])
            finally:
                world.close()
            counts['stages'] += 1
            episodes += [{'stage': name, **e} for e in found]
            if unit['compare']:
                stages = M.Stages(exe, assets, origin)
                key = stages.add(geometry)
                moves = {(e['start'], e['goal']): e['ticks'] for e in found}
                scripted, tried, compared = script_stage(stages, key, geometry, moves, True, counts)
                attempts.update({('oracle-stage', band): n for band, n in tried.items()})
                episodes += [{'stage': name, 'where': 'oracle-stage', **e} for e in scripted]
                rows += [{'stage': name, **row} for row in compared]
    else:
        for seed in unit['seeds']:
            geometry = V.generate(random.Random(seed), SS.PARAMS[unit['preset']], name=f'{unit["preset"]}-{seed}')
            stages = M.Stages(exe, assets, origin)
            key = stages.add(geometry)
            scripted, tried, _ = script_stage(stages, key, geometry, counts=counts)
            attempts.update({('generated', band): n for band, n in tried.items()})
            episodes += [{'stage': f'{unit["preset"]}:{seed}', 'where': 'generated', **e} for e in scripted]
    rows_written = write_shard(Path(unit['path']), unit['name'], episodes, space.schema)
    result = {'unit': unit, 'name': unit['name'], 'path': unit['path'], 'rows': rows_written, 'counts': dict(counts),
              'attempts': [[where, band, n] for (where, band), n in sorted(attempts.items())], 'comparison': rows,
              'episodes': [{k: e[k] for k in ('source', 'band', 'ticks')} | {'where': e.get('where'),
                                                                            'decisions': len(e['actions'])}
                           for e in episodes],
              'seconds': round(time.perf_counter() - started, 1)}
    # Written last: its presence marks the unit done, so a later build resumes past it.
    result_path(unit).write_text(json.dumps(result) + '\n')
    return result


def result_path(unit):
    return Path(unit['path']).with_suffix('.result.json')


def finished(unit):
    """A unit's result from an earlier build with the same specification, or None."""
    path = result_path(unit)
    if not path.is_file() or not Path(unit['path']).is_file():
        return None
    result = json.loads(path.read_text())
    return result if result.get('unit') == unit else None


def write_shard(path, name, episodes, action_schema=E.ACTION_SCHEMA):
    """The shard's arrays (.npz) and its sidecar (.json); returns its rows.
    `action_schema` is the space the episodes' action indices belong to."""
    import numpy as np
    width = len(S.OBSERVATION_NAMES)
    rows = sum(len(e['actions']) for e in episodes)
    obs = np.zeros((rows, width), dtype=np.float32)
    actions = np.zeros((rows, 3), dtype=np.int16)
    dt, weight = np.zeros(rows, dtype=np.float32), np.zeros(rows, dtype=np.float32)
    source, episode_index, band = np.zeros(rows, dtype=np.int8), np.zeros(rows, dtype=np.int32), np.zeros(rows, dtype=np.int8)
    meta, at = [], 0
    for index, e in enumerate(episodes):
        n = len(e['actions'])
        require(n and len(e['obs']) == n == len(e['dt']), 'an episode needs one observation and dt per decision')
        obs[at:at + n] = e['obs']
        actions[at:at + n] = e['actions']
        dt[at:at + n] = e['dt']
        weight[at:at + n] = 1.0 / n
        source[at:at + n] = SOURCES.index(e['source'])
        episode_index[at:at + n] = index
        band[at:at + n] = e['band']
        meta.append({k: e.get(k) for k in ('source', 'where', 'stage', 'start', 'goal', 'rise', 'run', 'band', 'ticks',
                                           'oracle_ticks')} | {'decisions': n, 'first': at})
        at += n
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, obs=obs, actions=actions, dt=dt, weight=weight, source=source, episode=episode_index,
                        band=band)
    path.with_suffix('.json').write_text(json.dumps({'schema': SHARD_SCHEMA, 'unit': name, 'rows': rows,
                                                     'actions': action_schema, 'episodes': meta}) + '\n')
    return rows


def read_shard(path):
    """(arrays, sidecar) of one shard."""
    import numpy as np
    with np.load(path) as data:
        arrays = {k: data[k] for k in data.files}
    return arrays, json.loads(Path(path).with_suffix('.json').read_text())


def shards(output):
    """A dataset's shard paths, from its manifest."""
    manifest = json.loads((Path(output) / 'manifest.json').read_text())
    require(manifest.get('schema') == SCHEMA, f'{output} is not a meso demonstration set')
    return [Path(output) / s['path'] for s in manifest['shards']]


def units(args, origin_id):
    """Work units: chunks of oracle stages, then chunks of generated seeds per preset."""
    common = {'origin': origin_id, 'executable': str(args.executable), 'asset_root': str(args.asset_root)}
    if args.actions != 'v2':
        # v2 units carry no key, so their specifications, and resumed v2 builds, stay as they were.
        common['actions'] = args.actions
    out = []
    stages = oracle_stages(training_suites(args.suites) if args.suites else default_suites())
    if args.oracle_stages is not None:
        stages = stages[:args.oracle_stages]
    for i in range(0, len(stages), args.chunk):
        out.append({'kind': 'oracle', 'stages': [str(s) for s in stages[i:i + args.chunk]], 'tries': args.tries,
                    'compare': args.compare, **common})
    low, high = SS.split_range('training')
    first = low + args.script_first
    require(first + len(args.script_presets) * args.script_stages <= high, 'script seeds leave the training range')
    for p, preset in enumerate(args.script_presets):
        seeds = [first + p * args.script_stages + k for k in range(args.script_stages)]
        for i in range(0, len(seeds), args.chunk):
            out.append({'kind': 'script', 'preset': preset, 'seeds': seeds[i:i + args.chunk], **common})
    for i, unit in enumerate(out):
        unit['name'] = f'shard-{i:04d}'
        unit['path'] = str(Path(args.output) / f'{unit["name"]}.npz')
    return out


def band_label(band):
    return f'{M.BANDS[band][0]:g}..{M.BANDS[band][1]:g}'


def summarise(results):
    """Counts per source and band, the oracle's counts and drops, script
    attempts and successes, and the comparison."""
    by_source = {name: {'episodes': 0, 'rows': 0} for name in SOURCES}
    by_band = {band_label(b): {name: 0 for name in SOURCES} for b in range(len(M.BANDS))}
    counts, comparison = Counter(), []
    script = {where: {band_label(b): {'attempts': 0, 'solved': 0} for b in range(len(M.BANDS))}
              for where in ('generated', 'oracle-stage')}
    for result in results:
        counts.update(result['counts'])
        comparison += result['comparison']
        for where, band, n in result['attempts']:
            script[where][band_label(band)]['attempts'] += n
        for e in result['episodes']:
            by_source[e['source']]['episodes'] += 1
            by_source[e['source']]['rows'] += e['decisions']
            by_band[band_label(e['band'])][e['source']] += 1
            if e['source'] == 'script':
                script[e['where']][band_label(e['band'])]['solved'] += 1
    bands = {band_label(b): {'pairs': 0, 'script_solved': 0, 'ratios': []} for b in range(len(M.BANDS))}
    for row in comparison:
        entry = bands[band_label(row['band'])]
        entry['pairs'] += 1
        if row['script_ticks'] is not None:
            entry['script_solved'] += 1
            entry['ratios'].append(row['script_ticks'] / row['oracle_ticks'])
    for entry in bands.values():
        ratios = sorted(entry.pop('ratios'))
        entry['script_over_oracle_ticks'] = {'median': round(ratios[len(ratios) // 2], 3), 'min': round(ratios[0], 3),
                                             'max': round(ratios[-1], 3)} if ratios else None
    drops = {k[len('drop_'):]: v for k, v in sorted(counts.items()) if k.startswith('drop_')}
    lost = {band_label(int(k[len('lost_band_'):])): v for k, v in sorted(counts.items()) if k.startswith('lost_band_')}
    oracle = {k: v for k, v in counts.items() if not k.startswith(('drop_', 'lost_band_', 'script_'))}
    script['failures'] = {k[len('script_'):]: v for k, v in sorted(counts.items()) if k.startswith('script_')}
    return {'by_source': by_source, 'by_band': by_band, 'oracle': oracle | {'pairs_lost_by_band': lost},
            'drops': drops, 'script': script, 'comparison': {'by_band': bands, 'rows': comparison}}


def build(args):
    from ledger import split_sha256
    import rl_policy as P
    from puzzles import find_origin
    origin = find_origin(args.origin)
    space = E.space(args.actions)
    if args.output is None:
        args.output = OUTPUTS[args.actions]
    output = Path(args.output)
    if (output / 'manifest.json').is_file():
        found = json.loads((output / 'manifest.json').read_text()).get('actions', {}).get('schema')
        require(found == space.schema, f'{output} holds {found} demonstrations, not {space.schema}')
    work = units(args, origin.id)
    started = time.perf_counter()
    results, failed = [], []
    pending = []
    for unit in work:
        done = None if args.fresh else finished(unit)
        (results.append(done) if done is not None else pending.append(unit))
    print(json.dumps({'units': len(work), 'resumed': len(results), 'pending': len(pending)}), flush=True)
    deadline = started + 60 * args.minutes if args.minutes else None
    context = multiprocessing.get_context('fork')
    with ProcessPoolExecutor(args.workers, mp_context=context) as pool:
        futures = {pool.submit(run_unit, unit): unit for unit in pending}
        for future in as_completed(futures):
            if deadline is not None and time.perf_counter() > deadline:
                for other in futures:       # units already running finish; the rest wait for a resumed build
                    other.cancel()
            if future.cancelled():
                continue
            try:
                result = future.result()
            except Exception as failure:      # one unit's failure loses its shard, not the dataset
                failed.append({'name': futures[future]['name'], 'error': f'{type(failure).__name__}: {failure}'[:300]})
                print(json.dumps(failed[-1]), flush=True)
                continue
            results.append(result)
            print(json.dumps({k: result[k] for k in ('name', 'rows', 'seconds')} | {'episodes': len(result['episodes'])}),
                  flush=True)
    done = {r['name'] for r in results} | {f['name'] for f in failed}
    incomplete = [unit['name'] for unit in work if unit['name'] not in done]
    results.sort(key=lambda r: r['name'])
    with R.RouteSession(args.executable, args.asset_root, origin) as session:
        executable_sha256 = session.executable_sha256
    manifest = {'schema': SCHEMA, 'split_sha256': split_sha256(), 'origin': origin.id,
                'executable_sha256': executable_sha256,
                'observation': {'schema': P.OBSERVATION_SCHEMA, 'names': list(S.OBSERVATION_NAMES)},
                'actions': space.describe(),
                'sources': list(SOURCES), 'bands': [list(b) for b in M.BANDS],
                'arguments': {'actions': args.actions,
                              'suites': [SS.repo_path(s) for s in args.suites] if args.suites else 'training',
                              'oracle_stages': args.oracle_stages, 'tries': args.tries, 'compare': args.compare,
                              'script_presets': list(args.script_presets), 'script_stages': args.script_stages,
                              'script_first': args.script_first, 'horizon': M.HORIZON},
                'shards': [{'path': Path(r['path']).name, 'rows': r['rows'], 'seconds': r['seconds']} for r in results],
                'rows': sum(r['rows'] for r in results), 'complete': not incomplete and not failed,
                'incomplete_units': incomplete, 'failed_units': failed, **summarise(results),
                'unit_seconds': round(sum(r['seconds'] for r in results), 1),
                'seconds': round(time.perf_counter() - started, 1), 'workers': args.workers,
                'note': 'virtual-stage training data, never evidence'}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n')
    print(json.dumps({k: manifest[k] for k in ('rows', 'complete', 'incomplete_units', 'failed_units', 'by_source',
                                               'by_band', 'oracle', 'drops', 'script', 'unit_seconds', 'seconds')}
                     | {'comparison': manifest['comparison']['by_band']}, indent=1))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('build', help='oracle moves and scripted climbs as demonstration shards')
    b.add_argument('--suites', type=Path, nargs='*', help='training stage-suite folders (default: every training suite)')
    b.add_argument('--oracle-stages', type=int, help='at most this many oracle stages, in suite order')
    b.add_argument('--tries', type=int, default=TRIES, help='links tried per oracle pair, fastest first')
    b.add_argument('--no-compare', dest='compare', action='store_false',
                   help='skip ClimbScript on the oracle pairs (and its demonstrations)')
    b.add_argument('--script-presets', nargs='+', choices=sorted(SS.PARAMS), default=list(SCRIPT_PRESETS))
    b.add_argument('--script-stages', type=int, default=8, help='generated stages per preset')
    b.add_argument('--script-first', type=int, default=SCRIPT_FIRST, help='offset into the training seed range')
    b.add_argument('--chunk', type=int, default=6, help='stages per work unit (one shard each)')
    b.add_argument('--workers', type=int, default=4, help='work units at once; each holds one engine session')
    b.add_argument('--origin', default='fox-fox-on-fox-cal-01')
    b.add_argument('--executable', type=Path, default=ROOT / 'build/learn-01/native-gate/scene-start-probe')
    b.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    b.add_argument('--actions', choices=sorted(E.SPACES), default='v2',
                   help='action space the oracle moves are decoded into (v3: rl_env.ActionsV3)')
    b.add_argument('--output', type=Path, help='default: demos-01/ for v2, demos-02/ for v3')
    b.add_argument('--fresh', action='store_true', help='rebuild units an earlier build already finished')
    b.add_argument('--minutes', type=float,
                   help='start no unit after this many minutes; the manifest lists the rest and a rerun resumes them')
    args = parser.parse_args()
    return build(args)


if __name__ == '__main__':
    raise SystemExit(main())
