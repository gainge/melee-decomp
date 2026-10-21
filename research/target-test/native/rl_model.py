#!/usr/bin/env python3
"""Learned models for the route search: critics and their checkpoints.

A critic reads features.critic (a state toward one target) and predicts one
number, by kind (rl_offline.py): `target`, the search's best-found ticks to
break the target from the state, as log(1 + ticks), learned by hindsight over
archive trees; or `pick`, what expanding the state's cell realizes, the best
advantage among one round's proposals from it (Search.advantage), learned
from branch logs. Training uses torch; the search runs the critic through
`NumpyCritic`, a numpy forward pass of the exported weights on the CPU, so a
search with a checkpoint stays deterministic for its seed and never needs
torch or a GPU.

A checkpoint carries what makes a prediction meaningful: the feature schema
and names it was trained on, the input normalisation, the declared split's
hash (learn-split-v1.json) and the training data's identity and cost. A
search refuses a checkpoint whose feature schema or split differs from its
own.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import features as X

SCHEMA = 'btt.critic.v1'


def mlp(input_dim, hidden=(256, 256)):
    import torch.nn as nn
    layers, width = [], input_dim
    for size in hidden:
        layers += [nn.Linear(width, size), nn.SiLU()]
        width = size
    layers.append(nn.Linear(width, 1))
    return nn.Sequential(*layers)


OUTPUTS = {'target': 'log1p_ticks', 'pick': 'advantage'}


def save(path, model, meta, mean, std, kind='target'):
    """The checkpoint as JSON (weights as lists), so the search can read it
    with numpy alone and its SHA-256 pins it in the ledger."""
    layers = []
    for module in model:
        if hasattr(module, 'weight'):
            layers.append({'weight': module.weight.detach().cpu().tolist(), 'bias': module.bias.detach().cpu().tolist()})
    value = {'schema': SCHEMA, 'features': X.CRITIC_SCHEMA, 'names': list(X.CRITIC_NAMES),
             'mean': list(map(float, mean)), 'std': list(map(float, std)), 'layers': layers,
             'activation': 'silu', 'kind': kind, 'output': OUTPUTS[kind], **meta}
    Path(path).write_text(json.dumps(value) + '\n')
    return value


class NumpyCritic:
    """CPU inference for the search: ticks to break a target from a state."""

    def __init__(self, path, split_sha256=None):
        import numpy as np
        value = json.loads(Path(path).read_text())
        if value.get('schema') != SCHEMA or value.get('features') != X.CRITIC_SCHEMA or \
                value.get('names') != list(X.CRITIC_NAMES):
            raise ValueError(f'{path} is not a critic for feature schema {X.CRITIC_SCHEMA}')
        if split_sha256 is not None and value.get('split_sha256') != split_sha256:
            raise ValueError(f'{path} was trained under another split')
        self.np = np
        self.meta = value
        self.mean = np.asarray(value['mean'], dtype=np.float64)
        self.std = np.asarray(value['std'], dtype=np.float64)
        self.layers = [(np.asarray(l['weight'], dtype=np.float64), np.asarray(l['bias'], dtype=np.float64))
                       for l in value['layers']]

    @property
    def kind(self):
        return self.meta.get('kind', 'target')

    def ticks(self, rows):
        """Predicted ticks for a batch of feature rows (a target critic)."""
        return [math.expm1(max(0.0, v)) for v in self.predict(rows)]

    def predict(self, rows):
        """The raw output for a batch of feature rows (features.critic)."""
        np = self.np
        if not rows:
            return []
        h = (np.asarray(rows, dtype=np.float64) - self.mean) / self.std
        for i, (w, b) in enumerate(self.layers):
            h = h @ w.T + b
            if i < len(self.layers) - 1:
                h = h / (1.0 + np.exp(-h))          # SiLU
        return [float(v) for v in h[:, 0]]
