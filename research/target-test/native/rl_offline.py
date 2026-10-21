#!/usr/bin/env python3
"""Offline critic: hindsight ticks-to-target from archive trees.

Every logged search leaves its archive tree (Search.dump_tree): each cell's
state, its parent, the ticks between them, the guide's prior to every
unbroken target and the lines and target track the search priced by. A cell
A whose descendant D broke target k as the next break after A (no other
target broken between them) shows that k can be broken from A within
D.tick - A.tick ticks; the least such over A's descendants is the search's
best-found cost from A to k, an upper bound on the true one. `build` turns
trees into (features, slot, label) rows with features.critic, `train` fits
the critic (rl_model.py) to log(1 + label) with an expectile loss, and
`evaluate` ranks held-out stages' cells by the critic and by the guide's
prior and compares each ranking to the labels (Spearman within a stage, then
averaged over stages: the search compares cells within one run).

Rows exist only where the search found a break, so the labels describe what
the search can reach, not what is reachable; the critic learns the search's
own cost, which is what selection and pricing want. Everything here is
virtual-stage training data unless a manifest says otherwise.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import time

import features as X
from dtm_intake import ROOT, require

CALIBRATION = ROOT / 'research/target-test/local/search/sim/calibration'


def attributes_for(origin, executable_sha256):
    """The origin's measured attribute vector and jump count from the
    calibration cache, measured on the real course (sim.py --origin)."""
    from sim import Attributes, CALIBRATION_SCHEMA
    path = CALIBRATION / f'{origin}-{executable_sha256[:12]}.json'
    require(path.is_file(), f'no calibration {path.name}: run sim.py --origin {origin} on the real course first')
    value = json.loads(path.read_text())
    require(value.get('schema') == CALIBRATION_SCHEMA, f'{path} has an older calibration schema')
    attributes = Attributes(**value['attributes'])
    return attributes.vector(), attributes.jumps_max or 0


def labels(cells):
    """Per cell id, the least ticks to each target k over descendants whose
    first break after the cell is k."""
    by_id = {c['id']: c for c in cells}
    best = {c['id']: [math.inf] * 10 for c in cells}
    # Ids follow creation order, so every child comes after its parent.
    for c in sorted(cells, key=lambda c: -c['id']):
        parent = by_id.get(c['parent'])
        if parent is None:
            continue
        gained = c['mask'] & ~parent['mask']
        dt = c['tick'] - parent['tick']
        row, up = best[c['id']], best[parent['id']]
        if gained == 0:
            for k in range(10):
                if row[k] + dt < up[k]:
                    up[k] = row[k] + dt
        elif gained & (gained - 1) == 0:
            k = gained.bit_length() - 1
            if dt < up[k]:
                up[k] = dt
    return best


def stage_rows(tree, attributes, jumps_max, rng, cap):
    """(features, slot, label, prior, cell id) for one tree's labelled pairs."""
    best = labels(tree['cells'])
    samples = [(tick, X.LineIndex(lines)) for tick, lines in tree['samples']]
    track = tree['track']
    pairs = []
    for c in tree['cells']:
        priors = c.get('priors')
        if c['terminal'] or priors is None:
            continue
        for k in range(10):
            if priors[k] is not None and math.isfinite(best[c['id']][k]) and best[c['id']][k] > 0:
                pairs.append((c, k))
    if len(pairs) > cap:
        pairs = rng.sample(pairs, cap)
    rows = []
    for c, k in pairs:
        state = c['state']
        tick = state['tick']
        index = next((ix for start, ix in reversed(samples) if start <= tick), samples[0][1]) if samples else X.LineIndex(())
        target = track[min(tick, len(track)) - 1][str(k)]
        remaining = 10 - bin(state['broken_targets']).count('1')
        rows.append((X.critic(state, c['kind'], c['actionable'], target, c['priors'][k], index, attributes,
                              jumps_max, remaining), k, best[c['id']][k], c['priors'][k], c['id']))
    return rows


def row_state(row):
    """A branch-log row's cell as the state dict features read."""
    return {'tick': row['tick'], 'position': row['position'], 'velocity': row['velocity'], 'facing': row['facing'],
            'ground_or_air': row['air'], 'on_platform': row['on_platform'], 'jumps_used': row['jumps_used'],
            'can_wall_jump': row['can_wall_jump'], 'wall': row['wall'], 'wall_jumps_used': row['wall_jumps_used'],
            'input_disabled': row['input_disabled'], 'allow_interrupt': row['allow_interrupt'],
            'anim_frame': row['anim_frame'], 'jumpsquat': row['jumpsquat'], 'percent': row['percent'],
            'broken_targets': row['mask']}


def pick_rows(log_path, tree, attributes, jumps_max, rng, cap):
    """(features, slot, label, prior, expansion id) per expansion of a cell: the
    best realized advantage among the proposals one round drew from it, with
    the cell's next target and the guide's prior to it."""
    from search import FREE
    groups = {}
    with gzip.open(log_path, 'rt') as source:
        for line in source:
            row = json.loads(line)
            if row.get('slot') is None or row.get('prior') is None or row.get('cell') is None:
                continue
            key = (row['round'], row['cell'])
            group = groups.get(key)
            if group is None:
                groups[key] = group = {'row': row, 'best': -math.inf, 'count': 0}
            group['count'] += 1
            if row['advantage'] is not None and row['advantage'] > group['best']:
                group['best'] = row['advantage']
    keys = [k for k, g in groups.items() if math.isfinite(g['best'])]
    if len(keys) > cap:
        keys = rng.sample(keys, cap)
    samples = [(tick, X.LineIndex(lines)) for tick, lines in tree['samples']]
    track = tree['track']
    out = []
    for n, key in enumerate(sorted(keys)):
        group = groups[key]
        row = group['row']
        state = row_state(row)
        tick, slot = row['tick'], row['slot']
        index = next((ix for start, ix in reversed(samples) if start <= tick), samples[0][1]) if samples else X.LineIndex(())
        target = track[min(tick, len(track)) - 1][str(slot)]
        actionable = not row['input_disabled'] and (row['motion'] in FREE or bool(row['allow_interrupt']))
        kind = X.kind_of(row['category'], row['allow_interrupt'])
        remaining = 10 - bin(row['mask']).count('1')
        out.append((X.critic(state, kind, actionable, target, row['prior'], index, attributes, jumps_max, remaining),
                    slot, group['best'], row['prior'], key[0] * 1_000_000 + key[1]))
    return out


def stage_trees(folders):
    """Every tree under stage-suite folders: <suite>/<seed>/<run>/tree.json.gz."""
    for folder in folders:
        for path in sorted(Path(folder).glob('*/*/tree.json.gz')):
            yield path


def build(args):
    import numpy as np
    rng = random.Random(args.seed)
    X_rows, slots, label, prior, stage, cell = [], [], [], [], [], []
    stages, attributes_cache = [], {}
    started = time.perf_counter()
    for path in stage_trees(args.stages):
        report = json.loads((path.parent / 'report.json').read_text())
        key = (report['origin'], report['executable_sha256'])
        if key not in attributes_cache:
            attributes_cache[key] = attributes_for(*key)
        attributes, jumps_max = attributes_cache[key]
        with gzip.open(path, 'rt') as source:
            tree = json.load(source)
        require(tree.get('schema') == 'btt.archive-tree.v2', f'{path} is not a v2 archive tree')
        if args.kind == 'pick':
            log = path.parent / 'branches.jsonl.gz'
            require(log.is_file(), f'{log} missing: pick rows need the branch log')
            rows = pick_rows(log, tree, attributes, jumps_max, rng, args.cap)
        else:
            rows = stage_rows(tree, attributes, jumps_max, rng, args.cap)
        index = len(stages)
        stages.append({'path': str(path), 'origin': report['origin'], 'rows': len(rows),
                       'completed': report.get('best_tick') is not None})
        for features, k, y, p, c in rows:
            X_rows.append(features)
            slots.append(k)
            label.append(y)
            prior.append(p)
            stage.append(index)
            cell.append(c)
        print(json.dumps({'tree': str(path), 'rows': len(rows)}), flush=True)
    require(X_rows, 'no labelled rows')
    np.savez_compressed(args.output, x=np.asarray(X_rows, dtype=np.float32), slot=np.asarray(slots, dtype=np.int8),
                        label=np.asarray(label, dtype=np.float32), prior=np.asarray(prior, dtype=np.float32),
                        stage=np.asarray(stage, dtype=np.int32), cell=np.asarray(cell, dtype=np.int64))
    meta = {'schema': 'btt.critic-data.v1', 'kind': args.kind, 'features': X.CRITIC_SCHEMA,
            'names': list(X.CRITIC_NAMES),
            'stages': stages, 'rows': len(X_rows), 'cap': args.cap, 'seed': args.seed,
            'sources': [str(s) for s in args.stages], 'seconds': round(time.perf_counter() - started, 1)}
    Path(str(args.output) + '.json').write_text(json.dumps(meta, indent=1) + '\n')
    print(json.dumps({k: meta[k] for k in ('rows', 'seconds')} | {'stages': len(stages)}))


def load(path):
    import numpy as np
    data = dict(np.load(path))
    meta = json.loads(Path(str(path) + '.json').read_text())
    require(meta['features'] == X.CRITIC_SCHEMA and meta['names'] == list(X.CRITIC_NAMES),
            f'{path} was built for another feature schema')
    return data, meta


def spearman(a, b):
    """Spearman rank correlation with average ranks for ties."""
    import numpy as np

    def ranks(v):
        order = np.argsort(v, kind='stable')
        r = np.empty(len(v), dtype=np.float64)
        sorted_v = np.asarray(v)[order]
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and sorted_v[j + 1] == sorted_v[i]:
                j += 1
            r[order[i:j + 1]] = (i + j) / 2
            i = j + 1
        return r
    if len(a) < 3:
        return None
    ra, rb = ranks(a), ranks(b)
    if ra.std() == 0 or rb.std() == 0:
        return None
    return float(np.corrcoef(ra, rb)[0, 1])


def per_stage(stage, label, scores):
    import numpy as np
    values = []
    for s in np.unique(stage):
        mask = stage == s
        value = spearman(scores[mask], label[mask])
        if value is not None:
            values.append(value)
    return float(np.mean(values)) if values else None, len(values)


def train(args):
    import numpy as np
    import torch
    import rl_model as M
    from ledger import split_sha256
    data, meta = load(args.data)
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    stages = np.unique(data['stage'])
    held = set(rng.choice(stages, size=max(1, int(len(stages) * args.val_fraction)), replace=False).tolist())
    val = np.isin(data['stage'], list(held))
    require((~val).sum() > 0 and val.sum() > 0, 'training needs stages on both sides of the validation split')
    kind = meta.get('kind', 'target')
    x = data['x']
    y = np.log1p(data['label']) if kind == 'target' else np.clip(data['label'], -args.clip, args.clip)
    mean, std = x[~val].mean(axis=0), np.maximum(x[~val].std(axis=0), 1e-3)
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    xt = torch.tensor((x - mean) / std, dtype=torch.float32, device=device)
    yt = torch.tensor(y, dtype=torch.float32, device=device)
    train_idx = torch.tensor(np.flatnonzero(~val), device=device)
    model = M.mlp(x.shape[1], tuple(args.hidden)).to(device)
    optim = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    started = time.perf_counter()
    steps = 0
    for epoch in range(args.epochs):
        perm = train_idx[torch.randperm(len(train_idx), device=device)]
        model.train()
        for i in range(0, len(perm), args.batch):
            batch = perm[i:i + args.batch]
            diff = yt[batch] - model(xt[batch]).squeeze(1)
            weight = torch.where(diff > 0, args.expectile, 1 - args.expectile)
            loss = (weight * diff * diff).mean()
            optim.zero_grad()
            loss.backward()
            optim.step()
            steps += 1
        model.eval()
        with torch.no_grad():
            pred = model(xt).squeeze(1).cpu().numpy()
        report = {'epoch': epoch, 'train_mse': float(((pred[~val] - y[~val]) ** 2).mean()),
                  'val_mse': float(((pred[val] - y[val]) ** 2).mean())}
        print(json.dumps(report), flush=True)
    # A pick critic predicts a gain (higher is better): rank its negation
    # against the labels' negation, so every Spearman reads 'agrees with the
    # labels' and the prior's sign stays the same (nearer is better).
    sign = 1 if kind == 'target' else -1
    critic_rho, n = per_stage(data['stage'][val], sign * data['label'][val], sign * pred[val])
    prior_rho, _ = per_stage(data['stage'][val], sign * data['label'][val], data['prior'][val])
    result = {'kind': kind, 'val_stages': n, 'critic_spearman': critic_rho, 'prior_spearman': prior_rho,
              'val_mse': report['val_mse'], 'steps': steps, 'seconds': round(time.perf_counter() - started, 1)}
    model.cpu()
    M.save(args.output, model, {'split_sha256': split_sha256(), 'data': str(args.data),
                                'data_sha256': hashlib.sha256(Path(args.data).read_bytes()).hexdigest(),
                                'rows': int(len(x)), 'train_rows': int((~val).sum()), 'hidden': list(args.hidden),
                                'epochs': args.epochs, 'expectile': args.expectile, 'seed': args.seed,
                                'origins': sorted({s['origin'] for s in meta['stages']}),
                                'validation': result,
                                'training_cost': {'seconds': result['seconds'], 'device': device,
                                                  'data_stages': len(meta['stages'])}}, mean, std, kind)
    print(json.dumps(result))


def evaluate(args):
    import numpy as np
    import rl_model as M
    data, meta = load(args.data)
    critic = M.NumpyCritic(args.checkpoint)
    kind = meta.get('kind', 'target')
    require(critic.kind == kind, f'a {critic.kind} critic cannot be evaluated on {kind} rows')
    raw = np.asarray(critic.predict(data['x'].tolist()))
    pred = np.expm1(np.maximum(raw, 0)) if kind == 'target' else raw
    sign = 1 if kind == 'target' else -1
    critic_rho, n = per_stage(data['stage'], sign * data['label'], sign * pred)
    prior_rho, _ = per_stage(data['stage'], sign * data['label'], data['prior'])
    # Which target a cell should go for: the slot whose label is least,
    # against the slot each ranking picks, over cells with two or more
    # labelled slots.
    agree = {'critic': 0, 'prior': 0, 'cells': 0}
    groups = {}
    for i, (s, c) in enumerate(zip(data['stage'], data['cell'])):
        groups.setdefault((int(s), int(c)), []).append(i)
    for rows in groups.values() if kind == 'target' else ():
        if len(rows) < 2:
            continue
        best = min(rows, key=lambda i: data['label'][i])
        agree['cells'] += 1
        agree['critic'] += min(rows, key=lambda i: pred[i]) == best
        agree['prior'] += min(rows, key=lambda i: data['prior'][i]) == best
    result = {'stages': n, 'rows': int(len(pred)), 'critic_spearman': critic_rho, 'prior_spearman': prior_rho,
              'gain': None if critic_rho is None or prior_rho is None else critic_rho - prior_rho,
              'next_target_agreement': {k: (v / agree['cells'] if k != 'cells' and agree['cells'] else v)
                                        for k, v in agree.items()},
              # Pick labels are signed advantages, so only target labels take a log scale.
              'error': ({'log_mae': float(np.abs(np.log1p(pred) - np.log1p(data['label'])).mean())} if kind == 'target'
                        else {'mae': float(np.abs(pred - data['label']).mean())})}
    print(json.dumps(result, indent=1))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('build', help='labelled feature rows from stage-suite archive trees')
    b.add_argument('--stages', type=Path, action='append', required=True, help='stage-suite folder')
    b.add_argument('--output', type=Path, required=True, help='.npz (a .json sidecar is written beside it)')
    b.add_argument('--kind', choices=('target', 'pick'), default='target',
                   help='target: hindsight ticks to each target from tree cells; pick: best advantage per expansion from the branch log')
    b.add_argument('--cap', type=int, default=20000, help='rows kept per tree')
    b.add_argument('--seed', type=int, default=0)
    t = sub.add_parser('train', help='fit the critic')
    t.add_argument('--data', type=Path, required=True)
    t.add_argument('--output', type=Path, required=True)
    t.add_argument('--hidden', type=int, nargs='+', default=[256, 256])
    t.add_argument('--epochs', type=int, default=20)
    t.add_argument('--batch', type=int, default=4096)
    t.add_argument('--lr', type=float, default=1e-3)
    t.add_argument('--expectile', type=float, default=0.5,
                   help='0.5 fits the mean of log ticks; below it leans optimistic (the cheaper routes)')
    t.add_argument('--val-fraction', type=float, default=0.1)
    t.add_argument('--clip', type=float, default=2.0, help='pick labels are clipped to this magnitude')
    t.add_argument('--seed', type=int, default=0)
    e = sub.add_parser('evaluate', help='rank held-out rows by critic and by prior')
    e.add_argument('--data', type=Path, required=True)
    e.add_argument('--checkpoint', type=Path, required=True)
    args = parser.parse_args()
    {'build': build, 'train': train, 'evaluate': evaluate}[args.command](args)


if __name__ == '__main__':
    main()
