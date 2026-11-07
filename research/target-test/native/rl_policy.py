#!/usr/bin/env python3
"""A trained navigator (rl_train.py) as a proposal source inside the search.

The search hands the policy cells it selected and the target each is after;
the policy plays closed-loop from each cell's own snapshot for at most a
decision budget of ticks, stopping at the break, a terminal state or the
budget, and the pads it held come back as ordinary proposals, which the
search replays like any other macro so its pools, archive, branch log and
native-stop handling see them unchanged. Observations are built exactly as
rl_env's episodes build them (sim.observation over the search's own target
track and guide, with the attributes measured on the real course), and an
episode starts at the cell, as a training episode starts at its start.

Inference is a numpy forward pass of exported weights on the CPU, and each
rollout samples its actions from its own random stream drawn from the
search's, so a search with a policy is deterministic for its seed and never
needs torch. A checkpoint carries the observation and action schemas, the
declared split and its task kind, and is refused if any differs; a policy
plays in the action space it was trained in (rl_env.ActionsV2 or ActionsV3,
by its schema). What a policy finds is a proposal, never evidence: routes
stay predictions until a capture matches.

`Proposer` plays a target navigator (rl_train.py, task kind 'target') toward
each cell's next target; `MesoProposer` plays the meso skill (rl_meso_train.py,
task kind 'meso') toward a landing zone the search picks for the cell
(macro.MacroPlanner.next_landing), stopping on standing on it.

    rl_policy.py export --policy RUN/policy.pt --output RUN/policy.json
"""
from __future__ import annotations

import argparse
from collections import OrderedDict
import hashlib
import json
import os
from pathlib import Path
import random

import route as R
import rl_env as E
import sim as S
from dtm_intake import require

SCHEMA = 'btt.policy-numpy.v1'
OBSERVATION_SCHEMA = 'btt.sim-observation.v1'
CONCURRENCY = 60          # live rollout forks at once: each is a snapshot process


def export(policy, output):
    """policy.pt (rl_train.save) as JSON weights the search reads with numpy."""
    import torch
    value = torch.load(policy, map_location='cpu', weights_only=False)
    require(value.get('schema') == 'btt.policy.v1', f'{policy} is not a rl_train policy')
    state = value['state_dict']
    linear = lambda name: {'weight': state[f'{name}.weight'].tolist(), 'bias': state[f'{name}.bias'].tolist()}
    trunk = [linear(f'trunk.{2 * i}') for i in range(len(value['hidden']))]
    evals = [h['eval'] for h in value['history'] if 'eval' in h]
    out = {'schema': SCHEMA, 'observation': value['observation'], 'observation_names': value['observation_names'],
           'actions': value['actions'], 'sizes': value['sizes'], 'activation': 'tanh', 'trunk': trunk,
           'heads': [linear(f'heads.{k}') for k in range(len(value['sizes']))], 'value': linear('value'),
           'split_sha256': value['split_sha256'], 'origin': value['origin'],
           'executable_sha256': value['executable_sha256'], 'train': value['train'],
           'source_sha256': hashlib.sha256(Path(policy).read_bytes()).hexdigest(),
           'decisions': value['history'][-1]['decisions'] if value['history'] else 0,
           'last_eval': evals[-1] if evals else None, 'task_kind': value.get('task_kind', 'target')}
    Path(output).write_text(json.dumps(out) + '\n')
    return out


def _numpy():
    """numpy, with its BLAS held to one thread when this is its first import:
    the search's own worker threads already fill the cores, and a forward
    pass this small gains nothing from more."""
    import sys
    if 'numpy' not in sys.modules:
        for name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
            os.environ.setdefault(name, '1')
    import numpy
    return numpy


class NumpyPolicy:
    """CPU inference: factorized (press, stick, wait) action logits."""

    def __init__(self, path, split_sha256=None, task_kind=None):
        np = _numpy()
        value = json.loads(Path(path).read_text())
        require(value.get('schema') == SCHEMA, f'{path} is not an exported policy (rl_policy.py export)')
        # Exports from before task kinds were recorded are target navigators.
        require(task_kind is None or value.get('task_kind', 'target') == task_kind,
                f"{path} is a {value.get('task_kind', 'target')} policy, not a {task_kind} one")
        require(value['observation'] == OBSERVATION_SCHEMA and value['observation_names'] == list(S.OBSERVATION_NAMES),
                f'{path} was trained on another observation')
        try:
            self.space = E.space(value['actions'])
        except ValueError:
            self.space = None
        require(self.space is not None and value['sizes'] == list(self.space.sizes), f'{path} uses another action set')
        require(split_sha256 is None or value['split_sha256'] == split_sha256, f'{path} was trained under another split')
        self.np, self.meta = np, value
        load = lambda l: (np.asarray(l['weight'], dtype=np.float64), np.asarray(l['bias'], dtype=np.float64))
        self.trunk = [load(l) for l in value['trunk']]
        self.heads = [load(l) for l in value['heads']]

    def logits(self, rows):
        h = self.np.asarray(rows, dtype=self.np.float64)
        for w, b in self.trunk:
            h = self.np.tanh(h @ w.T + b)
        return [h @ w.T + b for w, b in self.heads]

    def act(self, rows, rngs, temperature=1.0):
        """One (press, stick, wait) index triple per row; each row samples
        from its own `rngs` entry, and a zero temperature takes the argmax."""
        heads = self.logits(rows)
        out = []
        for i, rng in enumerate(rngs):
            triple = []
            for logits in heads:
                row = logits[i]
                if temperature <= 0:
                    triple.append(int(row.argmax()))
                    continue
                weights = self.np.exp((row - row.max()) / temperature)
                pick, total = rng.random() * float(weights.sum()), 0.0
                choice = len(weights) - 1
                for k, w in enumerate(weights):
                    total += float(w)
                    if pick < total:
                        choice = k
                        break
                triple.append(choice)
            out.append(tuple(triple))
        return out


class SearchWorld(S.World):
    """sim.World over a running search's server, root, target track and guide,
    so the policy observes the search's cells without a second neutral run."""

    def __init__(self, search, attributes):
        self.search = search
        self.session, self.origin = search.session, search.session.origin
        self.server, self.prefix, self.root = None, search.prefix, search.root
        self.track, self.lines = search.archive.track, search.root.geometry()
        self.guide = search.archive.guide
        self.actions = S.Actions(self.origin)
        self._fields, self._buckets = OrderedDict(), {}
        self.binary = search.root.supports_binary_step()
        self.attributes = attributes

    def refresh(self):
        """The search may rebuild its guide (a new envelope); caches follow it."""
        if self.guide is not self.search.archive.guide:
            self.guide, self._fields, self._buckets = self.search.archive.guide, OrderedDict(), {}

    def close(self):
        pass


class Proposer:
    """The policy's proposals for a round: closed-loop rollouts from cells.
    `task_kind` is the checkpoint kind it plays and `name` prefixes its stats
    (the search's report and branch-log tag)."""

    task_kind, name = 'target', 'policy'

    def __init__(self, search, path, limit=240, temperature=1.0):
        from ledger import split_sha256
        self.policy = NumpyPolicy(path, split_sha256(), self.task_kind)
        self.world = SearchWorld(search, E.load_attributes(search.session.origin.id, search.session.executable_sha256))
        self.actions = self.policy.space.actions(search.session.origin)
        self.limit, self.temperature = limit, temperature
        self.stats = {f'{self.name}_{k}': 0 for k in ('rollouts', 'decisions', 'ticks', 'reached', 'stops')}

    def rollouts(self, requests, rng):
        """Pads per request (cell pads, the cell's snapshot, its state, goal,
        tick limit), in order; each rollout forks the snapshot. A goal is a
        target slot or a sim.Goal.
        Each rollout draws its own stream from `rng` up front, so results do
        not depend on how requests are chunked or interleaved."""
        self.world.refresh()
        streams = [random.Random(rng.randrange(1 << 63)) for _ in requests]
        out = []
        for first in range(0, len(requests), CONCURRENCY):
            chunk = requests[first:first + CONCURRENCY]
            out += self._run(chunk, streams[first:first + CONCURRENCY])
        return out

    def _run(self, chunk, streams):
        sims, limits, pads = [], [], []
        try:
            for cell_pads, snapshot, state, goal, limit in chunk:
                goal = goal if isinstance(goal, S.Goal) else S.Goal.target(goal)
                sims.append(S.Sim(self.world, S.Start(tuple(cell_pads), snapshot, state), goal))
                limits.append(min(limit, self.limit))
                pads.append([])
            active = [i for i, sim in enumerate(sims) if not sim.done and limits[i] > 0]
            while active:
                acts = self.policy.act([sims[i].observe() for i in active], [streams[i] for i in active],
                                       self.temperature)
                sent = []
                for i, act in zip(active, acts):
                    sim = sims[i]
                    previous = sim.pads[-1] if sim.pads else None
                    step = self.actions.pads(*act, previous)[:limits[i] - len(pads[i])]
                    sim.snap.send_step(step, self.world.binary)
                    sent.append((i, step))
                still = []
                for i, step in sent:
                    sim = sims[i]
                    self.stats[f'{self.name}_decisions'] += 1
                    pads[i] += step
                    try:
                        state = sim.snap.receive_step()
                    except R.RouteExecutionError:
                        # The replay reproduces the stop, and the search
                        # records it as it records any proposal's.
                        self.stats[f'{self.name}_stops'] += 1
                        continue
                    sim._advance(state, step)
                    if sim.reached:
                        self.stats[f'{self.name}_reached'] += 1
                    elif not sim.done and len(pads[i]) < limits[i]:
                        still.append(i)
                active = still
        finally:
            for sim in sims:
                sim.close()
        self.stats[f'{self.name}_rollouts'] += len(chunk)
        self.stats[f'{self.name}_ticks'] += sum(map(len, pads))
        return [tuple(p) for p in pads]


class MesoProposer(Proposer):
    """The meso skill's proposals: rollouts toward a landing zone of the
    search's macro planner, each ending on standing on it (sim.reached), at
    its tick limit or in a terminal state. The skill was trained from
    standing starts over `rl_meso.HORIZON` ticks, the default limit."""

    task_kind, name = 'meso', 'meso'

    def __init__(self, search, path, planner, limit=None, temperature=1.0):
        if limit is None:
            from rl_meso import HORIZON as limit
        super().__init__(search, path, limit, temperature)
        self.planner, self._goals, self._cells = planner, {}, {}
        self.stats.update(meso_goals=0, meso_strike_next=0, meso_moving=0)

    def landing(self, key, x, y, mask, tick, grounded, target=None):
        """(zone, sim.Goal) of the landing a picked cell crosses to first on
        the plan to its next break (`target`, else the plan's own), or None.
        None when the plan reaches that break without landing first: what is
        left is the strike itself, which the strike macros, the approach
        pool and the target navigator serve, and a landing past the break
        would skip it. None too when the next landing moves, as the goal's
        segments are where it starts the run. Memoised per cell (`key`)."""
        if key not in self._cells:
            zone, _ = self.planner.next_landing(x, y, mask, tick, grounded, target)
            self._cells[key] = zone
        zone = self._cells[key]
        if zone is None:
            self.stats['meso_strike_next'] += 1
            return None
        if self.planner.zones[zone]['kind'] == 'moving':
            self.stats['meso_moving'] += 1
            return None
        self.stats['meso_goals'] += 1
        goal = self._goals.get(zone)
        if goal is None:
            goal = self._goals[zone] = S.Goal.landing(self.planner.zones[zone]['segments'])
        return zone, goal


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('export', help='policy.pt as numpy-readable JSON')
    p.add_argument('--policy', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'export':
        value = export(args.policy, args.output)
        print(json.dumps({'output': str(args.output), 'decisions': value['decisions'], 'last_eval': value['last_eval'],
                          'source_sha256': value['source_sha256']}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
