#!/usr/bin/env python3
"""Virtual stages: synthetic collision geometry, moving platforms, moving
targets, hazards and flippers run by the real engine.

A general movement model has to learn geometry rather than one course, which
needs a training distribution of stages the 25 real courses cannot supply. A
virtual stage is a collision map (vertices and linked, flagged lines in one or
more collision joints), a synthetic map object (a joint tree with animation
set 0, the target and flipper semantics, collision bindings) and a hazard
table, serialized into the same `BTTSTG5` geometry block `prepare_stage.py`
writes for a real course plus a `BTTVST2` trailer. The pairing's course
archive stays the host for everything else: its object 0 (whose spawn,
camera and blast-zone joints the trailer repositions), its seven-joint object,
the Mato article, the GroundParam camera and blast zones and its stage
callbacks. Fighter physics, item physics and target breaking are the original
engine on the original data; only the map is invented. Virtual stages are
training data only: nothing run on one is captured in Dolphin or registered
as a floor.

How the engine moves and hurts, all original code the native runs: a
collision joint bound to a model joint has its vertices recomputed every
frame from the joint's world matrix (`mpLib_80055E9C`), so a bound joint's
vertices are stored in the joint's local frame and a translation track on the
joint moves the platform; a hidden joint disables its lines, so a visibility
(`NODE`) track makes a platform appear and disappear; a target is the Mato
item parented to its semantic joint and follows it; the course's touch-line
callback answers a hit record per line, which `ftCo_800C0B20` applies when
the fighter touches the line. Translation only: rotating or scaling platforms
would need the dynamic line group and are out of scope.

Conventions, read from the real courses: `hi_flags` is the line kind (1 floor,
2 ceiling, 4 right wall, 8 left wall); `lo_flags` carries the material in its
low bits, 0x100 for a pass-through platform and 0x200 for a floor whose ends
can be grabbed. Lines run clockwise around the solid they bound (floors left to
right, right walls top to bottom, ceilings right to left, left walls bottom to
top), so a vertex shared by two lines links them (`prev_id0` at `v0`,
`next_id0` at `v1`); platforms stand alone. Lines are packaged by kind, then
by collision joint, and vertices by collision joint, as the archives order
them; a joint's bounds enclose its vertices.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
import json
import math
from pathlib import Path
import random
import struct

import fobj as F
from definitions import COURSES, setup_for
from prepare_assets import Archive

FLOOR, CEILING, RIGHT_WALL, LEFT_WALL = 1, 2, 4, 8
GROUPS = (FLOOR, CEILING, RIGHT_WALL, LEFT_WALL)   # MapLineGroup order; the fifth group (dynamic) stays empty
PLATFORM, LEDGE = 0x100, 0x200
MATERIAL_MASK = 0xFF
TRAILER = b'BTTVST2\0'
SPAWN_SLOT, TARGET_SLOTS, EXTRA_SLOTS = 0, tuple(range(199, 209)), (148, 149, 150, 151, 152)
FLIPPER_SLOTS = tuple(range(252, 260))
MAX_VERTICES, MAX_LINES, MAX_JOINTS = 4096, 4096, 256
MAX_HITS = 8               # course.c's hit record capacity (YAKU_HIT_COUNT)
MAX_PAIRS = 21             # course.c's semantic pairs per mapping
BOUND_PAD = 8.0            # the real courses pad a joint's bounds by eight units around its vertices
TAN60 = 1.7320508368950045


def line_kind(a, b):
    """The kind of a clockwise solid's edge from a to b, by the rule the engine
    walks and Geometry.validate checks: floors and ceilings up to 60 degrees
    from horizontal (left to right on top, right to left underneath), walls
    beyond."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx > 0 and abs(dy) < TAN60 * dx:
        return FLOOR
    if dx < 0 and abs(dy) < -TAN60 * dx:
        return CEILING
    return RIGHT_WALL if dy < 0 else LEFT_WALL
# Descriptor flags under which HSD_JObjMakeMatrix composes a joint's world
# matrix from something other than its parent's and its own SRT (billboards,
# quaternions, user and independent matrices) or that point at data a trailer
# does not carry (instances, particles, splines); the rest are render flags
# (lighting, the root bits) or classical scaling, unit along the chains used
# here.
JOBJ_HIDDEN = 1 << 4
JOBJ_TRANSFORM_FLAGS = 0x200 | 0x400 | 0x800 | 0x2000 | (1 << 17) | (1 << 23) | (1 << 24) | (1 << 25)
JOBJ_UNSUPPORTED = (1 << 12) | (1 << 5) | (1 << 14)
TRANSLATION_CHANNELS = {F.TRAX: 0, F.TRAY: 1, F.TRAZ: 2}
VISIBILITY_CHANNELS = (F.NODE, F.BRANCH)
MATO, FLIPPER = 209, 20    # It_Kind_Mato and It_Kind_Flipper, the kinds the server's item report names

# Hit records (lbColl_80008D30_arg1): state, damage, knockback angle, unkC,
# unk10, unk14, element, sfx severity, sfx kind. Fox's burners are fire
# (element 2) at 10 damage, knocking away from the surface by its kind.
HIT_FIELDS = 9
FIRE = 2
BURNER_ANGLE = {FLOOR: 90, CEILING: 270, RIGHT_WALL: 0, LEFT_WALL: 180}


def fire_record(kind, damage=10):
    """A Fox-style burner record for lines of `kind`."""
    return (1, damage, BURNER_ANGLE[kind], 100, 150, 0, FIRE, 1, 7)


# Which collision joint's lines each course's touch-line callback answers
# with which hit record, by line kind (src/melee/gr/grt*.c; Mewtwo's struct
# declares its record fields out of offset order). Courses absent here answer
# no line.
HAZARD_LINES = {
    'fox-targets': {1: {FLOOR: 0, CEILING: 1, RIGHT_WALL: 2, LEFT_WALL: 3}},
    'falco-targets': {0: {FLOOR: 0, CEILING: 1, RIGHT_WALL: 2, LEFT_WALL: 3}},
    'ganondorf-targets': {0: {CEILING: 0, RIGHT_WALL: 1, LEFT_WALL: 2}},
    'mewtwo-targets': {0: {FLOOR: 0, CEILING: 1, LEFT_WALL: 2, RIGHT_WALL: 3},
                       1: {FLOOR: 4, CEILING: 5, LEFT_WALL: 6, RIGHT_WALL: 7}},
    'jigglypuff-targets': {0: {k: 0 for k in GROUPS}, 1: {k: 0 for k in GROUPS}},
}


@dataclass(frozen=True)
class Line:
    v0: int
    v1: int
    kind: int
    lo_flags: int = 0
    joint: int = 0        # collision joint
    hazard: int = -1      # hit record index, -1 for none
    # (prev0, next0, prev1, next1) in package order when the archive's links
    # are not the shared-vertex convention (a real course's secondary links
    # across joints, or Peach's linked platforms); computed when None.
    links: tuple = None

    @property
    def platform(self):
        return bool(self.lo_flags & PLATFORM)

    def to_json(self):
        return [self.v0, self.v1, self.kind, self.lo_flags, self.joint, self.hazard,
                None if self.links is None else list(self.links)]

    @classmethod
    def from_json(cls, row):
        row = list(row) + [None] * (7 - len(row))
        return cls(*row[:6], None if row[6] is None else tuple(row[6]))


@dataclass(frozen=True)
class Track:
    """One animation track of a joint: a channel (fobj.TRAX and so on), its
    keys (or the raw stream of a real course), the value and slope formats and
    the start frame (the FObj's time offset: its time on AObj frame f is
    f + start)."""
    channel: int
    keys: tuple = None
    stream: bytes = None
    frac_value: int = F.FLOAT
    frac_slope: int = F.FLOAT
    start: float = 0.0

    def __post_init__(self):
        if (self.keys is None) == (self.stream is None):
            raise ValueError('a track carries keys or a stream')
        if self.channel not in F.CHANNELS:
            raise ValueError(f'unsupported track channel {self.channel}')
        if self.keys is not None:
            object.__setattr__(self, 'keys', tuple(self.keys))
            object.__setattr__(self, 'stream', F.encode(self.keys, self.frac_value, self.frac_slope))
        if not 0 < len(self.stream) <= F.MAX_LENGTH or not math.isfinite(self.start):
            raise ValueError('track stream outside the loader bound')

    def decoded(self):
        return list(self.keys) if self.keys is not None else F.decode(self.stream, self.frac_value, self.frac_slope)

    def value(self, frame):
        """The channel's value on AObj frame `frame` (the caller applies the
        object's loop)."""
        return F.sample(self.decoded(), frame + self.start)

    def to_json(self):
        return {'channel': self.channel, 'keys': None if self.keys is None else [k.to_json() for k in self.keys],
                'stream': None if self.keys is not None else self.stream.hex(),
                'frac_value': self.frac_value, 'frac_slope': self.frac_slope, 'start': self.start}

    @classmethod
    def from_json(cls, data):
        keys = data.get('keys')
        return cls(data['channel'], None if keys is None else [F.Key.from_json(k) for k in keys],
                   bytes.fromhex(data['stream']) if keys is None else None,
                   data.get('frac_value', F.FLOAT), data.get('frac_slope', F.FLOAT), data.get('start', 0.0))


@dataclass(frozen=True)
class Joint:
    """A joint of the map object's tree in preorder: its parent index (-1 for
    the root), descriptor transform and flags, animation joint flags and the
    tracks of animation set 0."""
    parent: int
    position: tuple = (0.0, 0.0, 0.0)
    rotation: tuple = (0.0, 0.0, 0.0)
    scale: tuple = (1.0, 1.0, 1.0)
    flags: int = 0
    anim_flags: int = 0
    tracks: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, 'position', _point(self.position))
        object.__setattr__(self, 'rotation', _point(self.rotation))
        object.__setattr__(self, 'scale', _point(self.scale))
        object.__setattr__(self, 'tracks', tuple(self.tracks))
        if self.flags & JOBJ_UNSUPPORTED or any(s == 0 for s in self.scale):
            raise ValueError('unsupported virtual joint descriptor')
        channels = [t.channel for t in self.tracks]
        if len(set(channels)) != len(channels):
            raise ValueError('a joint carries at most one track per channel')

    @property
    def identity(self):
        return self.rotation == (0.0, 0.0, 0.0) and self.scale == (1.0, 1.0, 1.0)

    def track(self, channel):
        return next((t for t in self.tracks if t.channel == channel), None)

    def translation(self, frame):
        """The joint's own translation on `frame`: its tracks' values where it
        has them, its descriptor elsewhere."""
        out = list(self.position)
        for channel, axis in TRANSLATION_CHANNELS.items():
            track = self.track(channel)
            if track is not None:
                out[axis] = track.value(frame)
        return tuple(out)

    def hidden(self, frame):
        """Whether a visibility track hides the joint on `frame` (JObjUpdateFunc:
        a value above one half shows it)."""
        for channel in VISIBILITY_CHANNELS:
            track = self.track(channel)
            if track is not None:
                return not track.value(frame) > 0.5
        return bool(self.flags & JOBJ_HIDDEN)

    def to_json(self):
        return {'parent': self.parent, 'position': list(self.position), 'rotation': list(self.rotation),
                'scale': list(self.scale), 'flags': self.flags, 'anim_flags': self.anim_flags,
                'tracks': [t.to_json() for t in self.tracks]}

    @classmethod
    def from_json(cls, data):
        return cls(data['parent'], data['position'], data.get('rotation', (0, 0, 0)), data.get('scale', (1, 1, 1)),
                   data.get('flags', 0), data.get('anim_flags', 0), [Track.from_json(t) for t in data.get('tracks', ())])


@dataclass
class Geometry:
    """A virtual map: vertices (each in its collision joint's frame), lines,
    the spawn, the map object's joint tree with its semantic pairs and
    collision bindings, hit records, and optional overrides for the host's
    camera and blast-zone points. Built from ten target points (and flipper
    points) when no tree is given: one joint per target under the root."""
    vertices: list
    lines: list
    spawn: tuple
    targets: list = None
    semantic: dict = field(default_factory=dict)
    name: str = 'virtual'
    # Real courses carry zero-length lines the original load prunes
    # (mpPruneEmptyLines; Zelda's course); generated stages never need them.
    empty_lines_ok: bool = False
    joints: list = None
    pairs: dict = None             # semantic slot -> joint index (199..208, 252..259)
    bindings: dict = field(default_factory=dict)   # collision joint -> model joint
    hazards: list = field(default_factory=list)    # hit records
    vertex_joints: list = None     # collision joint of each vertex
    joint_bounds: list = None      # (left, bottom, right, top) per collision joint; computed when None
    end_frame: float = 600.0
    flippers: list = field(default_factory=list)   # flipper points when the tree is built here
    # What generated it, for analysis only: each stage element placed, with
    # its knobs, transform, sockets and the targets it seats.
    pieces: list = field(default_factory=list)

    def __post_init__(self):
        self.vertices = [(float(x), float(y)) for x, y in self.vertices]
        self.spawn = _point(self.spawn)
        self.semantic = {int(k): _point(v) for k, v in self.semantic.items()}
        self.bindings = {int(k): int(v) for k, v in self.bindings.items()}
        self.hazards = [tuple(int(v) for v in h) for h in self.hazards]
        if self.vertex_joints is None:
            self.vertex_joints = [0] * len(self.vertices)
        self.vertex_joints = [int(j) for j in self.vertex_joints]
        if self.joints is None:
            if self.targets is None or self.pairs is not None:
                raise ValueError('a virtual stage names ten targets or a joint tree with semantic pairs')
            targets = [_point(t) for t in self.targets]
            flippers = [_point(f) for f in self.flippers]
            self.joints = [Joint(-1)] + [Joint(0, p) for p in targets + flippers]
            self.pairs = {slot: 1 + i for i, slot in enumerate(TARGET_SLOTS[:len(targets)])}
            self.pairs.update({slot: 1 + len(targets) + i for i, slot in enumerate(FLIPPER_SLOTS[:len(flippers)])})
        elif self.pairs is None:
            raise ValueError('a joint tree needs semantic pairs')
        self.pairs = {int(k): int(v) for k, v in self.pairs.items()}
        self.validate()
        self.targets = [self.world(self.pairs[slot], 0.0, strict=False) for slot in TARGET_SLOTS]
        self.flippers = [self.world(self.pairs[slot], 0.0, strict=False) for slot in FLIPPER_SLOTS if slot in self.pairs]

    # -- validation ---------------------------------------------------------

    def validate(self):
        if not 0 < len(self.vertices) <= MAX_VERTICES or not 0 < len(self.lines) <= MAX_LINES:
            raise ValueError('virtual stage geometry outside engine capacity')
        if len(self.vertex_joints) != len(self.vertices):
            raise ValueError('every virtual vertex names its collision joint')
        if any(slot not in EXTRA_SLOTS for slot in self.semantic):
            raise ValueError('virtual stage overrides only camera and blast-zone semantics')
        if not all(math.isfinite(c) for v in self.vertices for c in v):
            raise ValueError('nonfinite virtual vertex')
        joint_count = self.joint_count()
        if any(j < 0 or j >= joint_count for j in self.vertex_joints) or joint_count > MAX_JOINTS:
            raise ValueError('virtual vertex outside the collision joints')
        if any(a > b for a, b in zip(self.vertex_joints, self.vertex_joints[1:])):
            raise ValueError('virtual vertices must be grouped by collision joint in order')
        if self.joint_bounds is not None and len(self.joint_bounds) != joint_count:
            raise ValueError('virtual joint bounds count disagrees with the joints')
        if self.joint_bounds is not None:
            # The package loader refuses a joint whose bounds miss one of its
            # own vertices (skeleton.c), comparing single-precision values.
            for (x, y), j in zip(self.vertices, self.vertex_joints):
                left, bottom, right, top = (_f32(v) for v in self.joint_bounds[j])
                if not (left <= _f32(x) <= right and bottom <= _f32(y) <= top):
                    raise ValueError(f'virtual joint {j} bounds exclude a vertex')
        for i, line in enumerate(self.lines):
            if line.kind not in GROUPS or line.lo_flags & ~(MATERIAL_MASK | PLATFORM | LEDGE):
                raise ValueError(f'unsupported virtual line flags on line {i}')
            if not (0 <= line.v0 < len(self.vertices) and 0 <= line.v1 < len(self.vertices)):
                raise ValueError(f'virtual line {i} references a missing vertex')
            if self.vertex_joints[line.v0] != line.joint or self.vertex_joints[line.v1] != line.joint:
                raise ValueError(f'virtual line {i} spans collision joints')
            if not -1 <= line.hazard < len(self.hazards):
                raise ValueError(f'virtual line {i} names a missing hit record')
            if line.links is not None and (len(line.links) != 4 or any(not -1 <= l < len(self.lines) for l in line.links)):
                raise ValueError(f'virtual line {i} links outside the lines')
            (x0, y0), (x1, y1) = self.vertices[line.v0], self.vertices[line.v1]
            dx, dy = x1 - x0, y1 - y0
            if dx == 0 and dy == 0:
                if self.empty_lines_ok:
                    continue
                raise ValueError(f'virtual line {i} has zero length')
            # The kind a line's direction implies (mpJointUpdateDynamics'
            # classification); a mismatch means the solid lies on the wrong side.
            if line.kind == FLOOR and not (dx > 0 and abs(dy) < TAN60 * dx):
                raise ValueError(f'virtual floor {i} does not run left to right')
            if line.kind == CEILING and not (dx < 0 and abs(dy) < -TAN60 * dx):
                raise ValueError(f'virtual ceiling {i} does not run right to left')
            if line.kind == RIGHT_WALL and not dy < 0:
                raise ValueError(f'virtual right wall {i} does not run downward')
            if line.kind == LEFT_WALL and not dy > 0:
                raise ValueError(f'virtual left wall {i} does not run upward')
            if line.platform and line.kind != FLOOR:
                raise ValueError(f'virtual platform {i} is not a floor')
        outgoing, incoming = {}, {}
        for i, line in enumerate(self.lines):
            if line.platform:
                continue
            if line.v0 in outgoing or line.v1 in incoming:
                raise ValueError(f'virtual vertex shared by more than two lines at line {i}')
            outgoing[line.v0] = i
            incoming[line.v1] = i
        if len(self.hazards) > MAX_HITS or any(len(h) != HIT_FIELDS for h in self.hazards):
            raise ValueError('virtual hit records outside the loader capacity')
        for hit in self.hazards:
            if hit[1] > 999 or not 0 <= hit[2] <= 361:
                raise ValueError('invalid virtual hit record')
        # The joint tree: a preorder (each parent is the previous joint or one
        # of its ancestors) of at most the loader's table.
        if not 0 < len(self.joints) <= MAX_JOINTS or self.joints[0].parent != -1:
            raise ValueError('virtual joint tree needs one root within the loader bound')
        for i, joint in enumerate(self.joints[1:], 1):
            if joint.parent not in self.chain(i - 1):
                raise ValueError(f'virtual joint {i} breaks preorder')
        if any(j.tracks for j in self.joints) and not 0 < self.end_frame <= 10000:
            raise ValueError('virtual animation end frame outside the loader bound')
        if len(self.pairs) > MAX_PAIRS or any(slot not in TARGET_SLOTS + FLIPPER_SLOTS for slot in self.pairs):
            raise ValueError('virtual semantic pairs name only targets and flippers')
        if any(slot not in self.pairs for slot in TARGET_SLOTS):
            raise ValueError('a virtual stage places exactly ten targets')
        if any(not 0 <= j < len(self.joints) for j in self.pairs.values()) or len(set(self.pairs.values())) != len(self.pairs):
            raise ValueError('virtual semantic pair outside the tree or shared')
        if len(set(self.pairs[s] for s in FLIPPER_SLOTS if s in self.pairs)) != sum(s in self.pairs for s in FLIPPER_SLOTS):
            raise ValueError('virtual flippers share a joint')
        if any(not 0 <= c < joint_count or not 0 < j < len(self.joints) for c, j in self.bindings.items()):
            raise ValueError('virtual collision binding outside the joints')
        if len(set(self.bindings.values())) != len(self.bindings):
            raise ValueError('virtual model joint bound to several collision joints')
        # mpLib_800552B0 descends the live tree past joints flagged as instances
        # only; the root cannot be bound (the walk starts at its child).

    def chain(self, index):
        """The joint and its ancestors, nearest first."""
        out = []
        while index >= 0:
            out.append(index)
            index = self.joints[index].parent
        return out

    def joint_count(self):
        return max([0] + self.vertex_joints + [line.joint for line in self.lines] + list(self.bindings)) + 1

    # -- frames -------------------------------------------------------------

    def frame(self, frame):
        """The object's AObj frame for a play frame: the loop restarts on the
        end frame (grAnime_801C752C sets the loop flag on every AObj; an
        80-frame loop shows frame 0 again on tick 80)."""
        if self.end_frame > 0 and frame >= self.end_frame:
            frame = math.fmod(frame, self.end_frame)
        return frame

    def world(self, index, frame=0.0, strict=True):
        """A joint's world origin on `frame`: the chain's summed translations.
        Exact only under ancestors with identity rotation and unit scale; with
        `strict` other chains raise, otherwise their rotation and scale are
        ignored (a real course's tree, whose positions the engine supplies)."""
        frame = self.frame(frame)
        position = [0.0, 0.0, 0.0]
        for cursor in self.chain(index):
            joint = self.joints[cursor]
            if strict and cursor != index and (not joint.identity or joint.flags & JOBJ_TRANSFORM_FLAGS):
                raise ValueError('virtual joint under a transforming ancestor')
            position = [a + b for a, b in zip(position, joint.translation(frame))]
        return tuple(position)

    def animated(self, index):
        """Whether any joint on the chain carries a translation track."""
        return any(self.joints[c].track(ch) is not None for c in self.chain(index) for ch in TRANSLATION_CHANNELS)

    def hidden(self, index, frame=0.0):
        frame = self.frame(frame)
        return any(self.joints[c].hidden(frame) for c in self.chain(index))

    # -- packaging ----------------------------------------------------------

    def ordered(self):
        """Lines in package order: grouped by kind, then by collision joint,
        stable within, with the original index of each."""
        return [(i, line) for kind in GROUPS for joint in range(self.joint_count())
                for i, line in enumerate(self.lines) if line.kind == kind and line.joint == joint]

    def ranges(self):
        starts, out = 0, []
        for kind in GROUPS:
            count = sum(line.kind == kind for line in self.lines)
            out.append((starts, count))
            starts += count
        out.append((0, 0))
        return out

    def joint_ranges(self, joint):
        """A collision joint's (start, count) per group in package order; a
        joint without lines of a kind gets (0, 0) as the archives store it."""
        order = self.ordered()
        out = []
        for kind in GROUPS:
            indices = [n for n, (_, line) in enumerate(order) if line.kind == kind and line.joint == joint]
            out.append((indices[0], len(indices)) if indices else (0, 0))
        out.append((0, 0))
        return out

    def vertex_range(self, joint):
        indices = [i for i, j in enumerate(self.vertex_joints) if j == joint]
        return (indices[0], len(indices)) if indices else (0, 0)

    def records(self):
        """The MapLine records (v0, v1, prev0, next0, prev1, next1, hi, lo) in
        package order, linked through shared vertices."""
        order = self.ordered()
        position = {original: new for new, (original, _) in enumerate(order)}
        outgoing = {line.v0: position[i] for i, line in enumerate(self.lines) if not line.platform}
        incoming = {line.v1: position[i] for i, line in enumerate(self.lines) if not line.platform}
        rows = []
        for _, line in order:
            prev0 = next0 = -1
            if not line.platform:
                prev0, next0 = incoming.get(line.v0, -1), outgoing.get(line.v1, -1)
            links = (prev0, next0, -1, -1) if line.links is None else line.links
            rows.append((line.v0, line.v1, *links, line.kind, line.lo_flags))
        return rows

    def bounds(self, joint=None):
        if self.joint_bounds is not None and joint is not None:
            return tuple(self.joint_bounds[joint])
        points = [v for v, j in zip(self.vertices, self.vertex_joints) if joint is None or j == joint]
        xs, ys = [v[0] for v in points], [v[1] for v in points]
        return min(xs) - BOUND_PAD, min(ys) - BOUND_PAD, max(xs) + BOUND_PAD, max(ys) + BOUND_PAD

    def counts(self):
        return len(self.vertices), len(self.lines), self.joint_count()

    def floor_flags(self):
        return [line.lo_flags for _, line in self.ordered() if line.kind == FLOOR]

    def geometry_block(self, host_semantic):
        """Everything after the BTTSTG5 tag: counts, spawn, the five camera and
        blast-zone points (the host's unless overridden), global ranges,
        vertices, lines and the collision joints."""
        ranges = self.ranges()
        out = bytearray(struct.pack('<III3f', *self.counts(), *self.spawn))
        for slot in EXTRA_SLOTS:
            out += struct.pack('<3f', *self.semantic.get(slot, host_semantic[slot]))
        out += struct.pack('<10h', *(v for r in ranges for v in r))
        for x, y in self.vertices:
            out += struct.pack('<2f', x, y)
        for row in self.records():
            out += struct.pack('<2H4h2H', *row)
        for joint in range(self.joint_count()):
            out += struct.pack('<10h4f2h', *(v for r in self.joint_ranges(joint) for v in r), *self.bounds(joint),
                               *self.vertex_range(joint))
        return bytes(out)

    def trailer(self, object_id):
        """The BTTVST2 trailer: the map object replacing the host's `object_id`
        (tree, tracks, semantic pairs, bindings), the hit records with one
        index per packaged line, and the object-0 overrides (spawn, camera and
        blast-zone slots)."""
        body = bytearray(struct.pack('<II', object_id, len(self.joints)))
        for joint in self.joints:
            body += struct.pack('<iII9f', joint.parent, joint.flags, joint.anim_flags,
                                *joint.rotation, *joint.scale, *joint.position)
        tracks = [(i, t) for i, joint in enumerate(self.joints) for t in joint.tracks]
        body += struct.pack('<fI', self.end_frame, len(tracks))
        for index, track in tracks:
            body += struct.pack('<I4BfI', index, track.channel, track.frac_value, track.frac_slope, 0,
                                track.start, len(track.stream)) + track.stream
        body += struct.pack('<I', len(self.pairs))
        for slot in sorted(self.pairs):
            body += struct.pack('<2H', self.pairs[slot], slot)
        body += struct.pack('<I', len(self.bindings))
        for collision in sorted(self.bindings):
            body += struct.pack('<2H', collision, self.bindings[collision])
        body += struct.pack('<I', len(self.hazards))
        for hit in self.hazards:
            body += struct.pack('<9i', *hit)
        order = self.ordered()
        body += struct.pack('<I', len(order)) + bytes((line.hazard & 0xFF) for _, line in order)
        overrides = [(SPAWN_SLOT, self.spawn)] + sorted(self.semantic.items())
        body += struct.pack('<I', len(overrides))
        for slot, point in overrides:
            body += struct.pack('<I3f', slot, *point)
        return TRAILER + struct.pack('<I', len(body)) + bytes(body)

    # -- expectations --------------------------------------------------------

    def joint_offset(self, collision, frame=0.0):
        """Where a collision joint's local frame sits on `frame`: its bound
        model joint's world origin, or nothing for an unbound joint."""
        model = self.bindings.get(collision)
        return (0.0, 0.0) if model is None else self.world(model, frame)[:2]

    def expected_lines(self, frame=0.0):
        """What the route server's geometry command should report on `frame`:
        (x0, y0, x1, y1, kind, platform, enabled) per line in package order,
        bound joints' lines moved with their model joints and hidden ones
        disabled."""
        out = []
        for _, line in self.ordered():
            ox, oy = self.joint_offset(line.joint, frame)
            (x0, y0), (x1, y1) = self.vertices[line.v0], self.vertices[line.v1]
            model = self.bindings.get(line.joint)
            enabled = 0 if model is not None and self.hidden(model, frame) else 1
            out.append((x0 + ox, y0 + oy, x1 + ox, y1 + oy, line.kind, int(line.platform), enabled))
        return out

    def floors(self, frame=0.0):
        """Floor segments ((x0, y0), (x1, y1), platform) in package order."""
        return [((x0, y0), (x1, y1), bool(platform)) for x0, y0, x1, y1, kind, platform, _ in
                self.expected_lines(frame) if kind == FLOOR]

    def target_positions(self, frame=0.0):
        return [self.world(self.pairs[slot], frame)[:2] for slot in TARGET_SLOTS]

    def describe(self):
        return {'name': self.name, 'vertices': len(self.vertices), 'lines': len(self.lines),
                'collision_joints': self.joint_count(), 'joints': len(self.joints),
                'tracks': sum(len(j.tracks) for j in self.joints), 'bindings': len(self.bindings),
                'hazards': len(self.hazards), 'hazard_lines': sum(l.hazard >= 0 for l in self.lines),
                'flippers': len(self.flippers), 'spawn': list(self.spawn),
                'targets': [list(t) for t in self.targets],
                'semantic_overrides': {str(k): list(v) for k, v in self.semantic.items()}}

    def to_json(self):
        return {'name': self.name, 'vertices': [list(v) for v in self.vertices],
                'lines': [l.to_json() for l in self.lines], 'spawn': list(self.spawn),
                'semantic': {str(k): list(v) for k, v in self.semantic.items()},
                'empty_lines_ok': self.empty_lines_ok, 'joints': [j.to_json() for j in self.joints],
                'pairs': {str(k): v for k, v in self.pairs.items()},
                'bindings': {str(k): v for k, v in self.bindings.items()},
                'hazards': [list(h) for h in self.hazards], 'vertex_joints': self.vertex_joints,
                'joint_bounds': None if self.joint_bounds is None else [list(b) for b in self.joint_bounds],
                'end_frame': self.end_frame, **({'pieces': self.pieces} if self.pieces else {})}

    @classmethod
    def from_json(cls, data):
        return cls(data['vertices'], [Line.from_json(row) for row in data['lines']], data['spawn'], None,
                   {int(k): v for k, v in data.get('semantic', {}).items()}, data.get('name', 'virtual'),
                   data.get('empty_lines_ok', False), [Joint.from_json(j) for j in data['joints']],
                   {int(k): v for k, v in data['pairs'].items()}, {int(k): v for k, v in data.get('bindings', {}).items()},
                   data.get('hazards', []), data.get('vertex_joints'), data.get('joint_bounds'),
                   data.get('end_frame', 600.0), pieces=data.get('pieces', []))


def _point(value):
    x, y, *z = value
    point = (float(x), float(y), float(z[0]) if z else 0.0)
    if not all(math.isfinite(c) for c in point):
        raise ValueError('nonfinite virtual stage point')
    return point


# ---------------------------------------------------------------------------
# Real courses as virtual stages (the round trip)

def _ptr(archive, slot):
    return archive.pointer(slot) if slot in archive.relocations else 0


def map_object(archive):
    """The map object's id (the object whose semantic mapping holds the first
    target slot) and that mapping's (joint, slot) pairs."""
    map_head = archive.public('map_head')
    mappings, mapping_count, objects, object_count = archive.read(map_head, 'IiIi')
    roots = [archive.pointer(objects + 52 * i) for i in range(object_count)]
    for m in range(mapping_count):
        slot = mappings + 12 * m
        pairs, count = archive.pointer(slot + 4), archive.read(slot + 8, 'i')[0]
        rows = [archive.read(pairs + 4 * j, '2h') for j in range(count)]
        if any(semantic == TARGET_SLOTS[0] for _, semantic in rows):
            return roots.index(archive.pointer(slot)), rows
    raise ValueError('course without a target mapping')


def host_semantics(archive):
    """World position of each of object 0's semantic joints (the spawn, camera
    and blast-zone points) by slot, with the ancestor-identity reasoning
    prepare_stage.py applies: a joint's world origin is the sum of its chain's
    translations only when every ancestor has identity rotation and unit
    scale."""
    map_head = archive.public('map_head')
    mappings, mapping_count, objects, _ = archive.read(map_head, 'IiIi')
    root = archive.pointer(objects)
    out = {}
    for m in range(mapping_count):
        slot = mappings + 12 * m
        if archive.pointer(slot) != root:
            continue
        pairs = archive.pointer(slot + 4)
        count, = archive.read(slot + 8, 'i')
        rows = read_tree(archive, root)
        for j in range(count):
            index, semantic = archive.read(pairs + 4 * j, '2h')
            position, cursor = [0.0, 0.0, 0.0], index
            while cursor is not None:
                _, parent, flags, srt = rows[cursor]
                own = cursor == index
                if flags & (JOBJ_TRANSFORM_FLAGS | JOBJ_UNSUPPORTED) or (
                        not own and (srt[:3] != (0.0, 0.0, 0.0) or srt[3:6] != (1.0, 1.0, 1.0))):
                    raise ValueError('stage semantic joint needs nonidentity world transform')
                position = [a + b for a, b in zip(position, srt[6:9])]
                cursor = parent
            if semantic in out:
                raise ValueError(f'duplicate stage semantic slot {semantic}')
            out[semantic] = tuple(position)
    return out


def read_tree(archive, root):
    """(offset, parent, flags, srt) per joint of a model tree in preorder."""
    rows = []

    def visit(offset, parent):
        if not offset:
            return
        if len(rows) >= MAX_JOINTS or any(row[0] == offset for row in rows):
            raise ValueError('cyclic or excessive stage joint tree')
        index = len(rows)
        class_name, flags = archive.read(offset, 'II')
        srt = archive.read(offset + 20, '9f')
        if class_name or not all(math.isfinite(v) for v in srt):
            raise ValueError('unsupported stage joint descriptor')
        rows.append((offset, parent, flags, srt))
        visit(_ptr(archive, offset + 8), index)
        visit(_ptr(archive, offset + 12), parent)
    visit(root, None)
    return rows


def read_tracks(archive, object_row):
    """Animation set 0 of a map object: (anim flags, tracks) per joint in
    preorder and the end frame; the joints' AObjs must share the end frame and
    carry no flags, no object reference and no RObj animation, which is what
    the trailer can express."""
    table = _ptr(archive, object_row + 4)
    if not table:
        return None, None
    offsets = []

    def visit(offset):
        if not offset:
            return
        offsets.append(offset)
        visit(_ptr(archive, offset))
        visit(_ptr(archive, offset + 4))
    visit(archive.pointer(table))
    end_frame, out = None, []
    for offset in offsets:
        anim_flags, = archive.read(offset + 16, 'I')
        if _ptr(archive, offset + 12):
            raise ValueError('course RObj animation is not representable')
        aobj, tracks = _ptr(archive, offset + 8), []
        if aobj:
            flags, end, _, reference = archive.read(aobj, 'IfII')
            if flags or reference or (end_frame is not None and end != end_frame):
                raise ValueError('course AObj flags, object reference or end frame not representable')
            end_frame = end
            track = _ptr(archive, aobj + 8)
            while track:
                length, start = archive.read(track + 4, 'If')
                channel, frac_value, frac_slope, _ = archive.read(track + 12, '4B')
                tracks.append(Track(channel, None, archive.span(archive.pointer(track + 16), length),
                                    frac_value, frac_slope, start))
                track = _ptr(archive, track)
        out.append((anim_flags, tracks))
    return out, end_frame


def from_course(root, course):
    """A real course's own map as a virtual stage: its collision map in the
    archive's vertex and line order, its map object's tree, raw tracks,
    semantic pairs and collision bindings, and the lines its touch-line
    callback answers with a hit record. Its package must load as the course
    does."""
    definition = COURSES[course]
    archive = Archive((root / definition.archive).read_bytes())
    map_head = archive.public('map_head')
    _, _, objects, _ = archive.read(map_head, 'IiIi')
    object_id, pairs = map_object(archive)
    row = objects + 52 * object_id
    collision = archive.public('coll_data')
    vertices, lines, joints = archive.pointer(collision), archive.pointer(collision + 8), archive.pointer(collision + 36)
    vertex_count, line_count, joint_count = (archive.read(collision + o, 'i')[0] for o in (4, 12, 40))
    points = [archive.read(vertices + 8 * i, '2f') for i in range(vertex_count)]
    rows = [archive.read(lines + 16 * i, '2H4h2H') for i in range(line_count)]
    joint_rows = [archive.read(joints + 40 * i, '10h4f2h') for i in range(joint_count)]
    vertex_joints = [None] * vertex_count
    line_joints = [None] * line_count
    for j, values in enumerate(joint_rows):
        for group in range(5):
            start, count = values[2 * group:2 * group + 2]
            for i in range(start, start + count):
                if line_joints[i] is not None:
                    raise ValueError(f'{course} collision joints share a line')
                line_joints[i] = j
        start, count = values[14:16]
        for i in range(start, start + count):
            if vertex_joints[i] is not None:
                raise ValueError(f'{course} collision joints share a vertex')
            vertex_joints[i] = j
    if None in vertex_joints or None in line_joints:
        raise ValueError(f'{course} leaves a vertex or line outside every collision joint')
    hazards, hazard_lines = [], {}
    yaku = archive.public('yakumono_param')
    for joint, by_kind in HAZARD_LINES.get(course, {}).items():
        for kind, record in by_kind.items():
            hazard_lines[joint, kind] = record
    if hazard_lines:
        count = max(hazard_lines.values()) + 1
        hazards = [archive.read(archive.pointer(yaku + 4 * k), '9i') for k in range(count)]
    geometry_lines = [Line(r[0], r[1], r[6], r[7], line_joints[i], hazard_lines.get((line_joints[i], r[6]), -1), r[2:6])
                      for i, r in enumerate(rows)]
    bindings = {}
    binding_list, binding_count = _ptr(archive, row + 32), archive.read(row + 36, 'i')[0]
    for k in range(binding_count):
        collision_joint, map_id, model_joint = archive.read(binding_list + 6 * k, '3h')
        if map_id != -1:
            raise ValueError(f'{course} binds a collision joint across map objects')
        bindings[collision_joint] = model_joint
    tree = read_tree(archive, archive.pointer(row))
    animation, end_frame = read_tracks(archive, row)
    if animation is not None and len(animation) != len(tree):
        raise ValueError(f'{course} animation topology differs from its model tree')
    model_joints = [Joint(-1 if parent is None else parent, srt[6:9], srt[:3], srt[3:6], flags,
                          animation[i][0] if animation else 0, animation[i][1] if animation else ())
                    for i, (_, parent, flags, srt) in enumerate(tree)]
    semantics = host_semantics(archive)
    geometry = Geometry(points, geometry_lines, semantics[SPAWN_SLOT], None, name=course, empty_lines_ok=True,
                        joints=model_joints, pairs={slot: index for index, slot in pairs}, bindings=bindings,
                        hazards=hazards, vertex_joints=vertex_joints,
                        joint_bounds=[values[10:14] for values in joint_rows],
                        end_frame=end_frame if end_frame is not None else 600.0)
    if geometry.records() != rows or any(geometry.joint_ranges(j)[:4] != [tuple(v[2 * g:2 * g + 2]) for g in range(4)]
                                         or geometry.vertex_range(j) != tuple(v[14:16]) for j, v in enumerate(joint_rows)):
        raise ValueError(f'{course} line links, order or joint partition are not the packaged convention')
    return geometry


# ---------------------------------------------------------------------------
# Jittered real courses


def course_frame(root, course):
    """A real course's camera and blast-zone points (slots 148 to 152), so a
    jittered copy carries its own frame whichever course hosts it."""
    archive = Archive((root / COURSES[course].archive).read_bytes())
    semantics = host_semantics(archive)
    return {slot: semantics[slot] for slot in EXTRA_SLOTS}


@dataclass(frozen=True)
class JitterParams:
    """Invariant-preserving perturbations of a real course: a per-axis scale
    about the spawn, a shift of each static solid component, a shift of each
    static target and a slide of the spawn along its floor. Every bound is a
    maximum; zero switches the perturbation off."""
    scale: tuple = (0.9, 1.1)
    shift: float = 8.0
    target_shift: float = 10.0
    spawn_slide: float = 20.0
    target_clearance: float = 8.0     # a moved target keeps this far from every line (or its original distance)
    target_spacing: float = 24.0      # and from every other target, 8 apart in x, as generate() places them
    gap_keep: float = 0.5             # a moved component keeps this share of its original gap to the rest


# Jitter versions by name: a seed's jitter is only reproducible within one.
# v2 widens every bound (scale, component and target shifts, spawn slide)
# for more variety around the seen courses.
JITTERS = {'v1': JitterParams(),
           'v2': JitterParams(scale=(0.85, 1.2), shift=16.0, target_shift=24.0, spawn_slide=40.0)}


def _grain(value):
    """A scaled coordinate on a 1/64 grain: sums along a joint chain then stay
    exact in the engine's single precision, so a jittered stage loads exactly
    as written (the generator's quarter grain does the same)."""
    return round(value * 64) / 64


def _f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def _segment_distance(a, b, c, d):
    """Distance between segments ab and cd (zero when they cross)."""
    def cross(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
    d1, d2, d3, d4 = cross(c, d, a), cross(c, d, b), cross(a, b, c), cross(a, b, d)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 and d2 and d3 and d4:
        return 0.0
    return min(_point_segment(a, c, d), _point_segment(b, c, d), _point_segment(c, a, b), _point_segment(d, a, b))


def _point_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    t = 0.0 if length == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _disk(rng, radius):
    if radius <= 0:
        return 0.0, 0.0
    r, theta = radius * math.sqrt(rng.random()), rng.uniform(0, 2 * math.pi)
    return r * math.cos(theta), r * math.sin(theta)


def _scaled_track(track, factor, offset):
    """A translation track with every value v as offset + factor * v (and
    slopes times factor), re-encoded in floats; the identity keeps the stream."""
    if factor == 1 and offset == 0:
        return track
    keys = [F.Key(k.op, None if k.value is None else _grain(offset + factor * k.value),
                  None if k.slope is None else factor * k.slope, k.wait) for k in track.decoded()]
    return Track(track.channel, keys, None, F.FLOAT, F.FLOAT, track.start)


def _scaled_joint(joint, factors, pivot):
    """A joint with its translation (descriptor and tracks) scaled: about the
    pivot for the root, linearly below it."""
    offsets = [p - f * p for p, f in zip(pivot, factors)] if joint.parent == -1 else [0.0, 0.0, 0.0]
    # A unit factor passes the value through, so an identity jitter keeps
    # every bit (a sum would turn -0.0 into 0.0).
    position = tuple(v if f == 1 else _grain(o + f * v) for o, f, v in zip(offsets, factors, joint.position))
    tracks = tuple(_scaled_track(t, factors[TRANSLATION_CHANNELS[t.channel]], offsets[TRANSLATION_CHANNELS[t.channel]])
                   if t.channel in TRANSLATION_CHANNELS else t for t in joint.tracks)
    return replace(joint, position=position, tracks=tracks)


def _components(geometry):
    """Static solid components: lines of unbound collision joints connected
    through shared vertices or explicit links; a component linked into a
    bound joint is left out (it moves with its partner)."""
    static = {i for i, line in enumerate(geometry.lines) if line.joint not in geometry.bindings}
    parent = {i: i for i in static}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    by_vertex, pinned = {}, set()
    order = [i for i, _ in geometry.ordered()]
    for i in static:
        line = geometry.lines[i]
        for v in (line.v0, line.v1):
            if v in by_vertex:
                parent[find(i)] = find(by_vertex[v])
            by_vertex[v] = i
        for link in (line.links or ()):
            if link < 0:
                continue
            other = order[link]
            if other in static:
                parent[find(i)] = find(other)
            else:
                pinned.add(i)
    groups = {}
    for i in static:
        groups.setdefault(find(i), set()).add(i)
    return [g for g in groups.values() if not any(find(i) in {find(p) for p in pinned} for i in g)]


def jitter(geometry, rng, params=JitterParams(), frame=None, name=None):
    """A perturbed copy of a stage (a real course through from_course, its
    `frame` from course_frame): raises ValueError when a draw breaks an
    invariant, so callers retry with the next draw."""
    rng = random.Random(rng) if not isinstance(rng, random.Random) else rng
    pivot = geometry.spawn
    strict = True
    for index in list(geometry.bindings.values()) + [geometry.pairs[s] for s in TARGET_SLOTS]:
        try:
            geometry.world(index, 0.0, strict=True)
        except ValueError:
            strict = False
    sx, sy = rng.uniform(*params.scale), rng.uniform(*params.scale)
    if not strict:
        # Under rotating or scaling ancestors only a uniform scale commutes
        # with the tree's transforms.
        sx = sy = math.sqrt(sx * sy)
    factors = (sx, sy, 1.0)
    affine = lambda p: tuple(v if f == 1 else _grain(c + f * (v - c)) for c, f, v in zip(pivot, factors, p))
    linear = lambda p: tuple(v if f == 1 else _grain(f * v) for f, v in zip(factors, p))
    vertices = [affine((x, y, 0.0))[:2] if j not in geometry.bindings else linear((x, y))
                for (x, y), j in zip(geometry.vertices, geometry.vertex_joints)]
    joints = [_scaled_joint(j, factors, pivot) for j in geometry.joints]
    bounds = None
    if geometry.joint_bounds is not None:
        bounds = []
        for joint, (left, bottom, right, top) in enumerate(geometry.joint_bounds):
            if joint in geometry.bindings:
                (a, b), (c, d) = linear((left, bottom)), linear((right, top))
            else:
                (a, b), (c, d) = affine((left, bottom, 0))[:2], affine((right, top, 0))[:2]
            bounds.append((min(a, c), min(b, d), max(a, c), max(b, d)))
    semantic = {slot: affine(point) for slot, point in (frame or geometry.semantic).items()}
    scaled = replace(geometry, vertices=vertices, joints=joints, joint_bounds=bounds, semantic=semantic,
                     targets=None, flippers=[])

    # Static components shift apart from each other by at most `shift`,
    # keeping a share of each original gap; the spawn's floor stays put.
    lines = scaled.lines
    segment = lambda i, verts: (verts[lines[i].v0], verts[lines[i].v1])
    targets = [scaled.world(scaled.pairs[s], 0.0, strict=False)[:2] for s in TARGET_SLOTS]
    components = _components(scaled)
    spawn_floor = None
    for i, line in enumerate(lines):
        (x0, y0), (x1, y1) = segment(i, vertices)
        if line.kind == FLOOR and line.joint not in scaled.bindings and min(x0, x1) <= pivot[0] <= max(x0, x1):
            y = y0 + (y1 - y0) * (pivot[0] - x0) / (x1 - x0)
            if y <= pivot[1] + 1 and (spawn_floor is None or y > spawn_floor[1]):
                spawn_floor = (i, y)
    for component in components:
        if params.shift <= 0 or (spawn_floor is not None and spawn_floor[0] in component):
            continue
        dx, dy = (_grain(d) for d in _disk(rng, params.shift))
        moved = {v for i in component for v in (lines[i].v0, lines[i].v1)}
        trial = [(_f32(x + dx), _f32(y + dy)) if v in moved else (x, y) for v, (x, y) in enumerate(vertices)]
        others = [i for i in range(len(lines)) if i not in component and lines[i].joint not in scaled.bindings]
        gap_before = min((_segment_distance(*segment(i, vertices), *segment(k, vertices))
                          for i in component for k in others), default=math.inf)
        gap_after = min((_segment_distance(*segment(i, trial), *segment(k, trial))
                         for i in component for k in others), default=math.inf)
        near_before = min((_point_segment(t, *segment(i, vertices)) for t in targets for i in component), default=math.inf)
        near_after = min((_point_segment(t, *segment(i, trial)) for t in targets for i in component), default=math.inf)
        if gap_after >= params.gap_keep * gap_before and gap_after > 0 and \
                near_after >= min(near_before, params.target_clearance):
            vertices = trial
    # A shifted component may leave its joint's bounds; the course's own
    # margins stay where it does not.
    if bounds is not None:
        bounds = [list(b) for b in bounds]
        for (x, y), j in zip(vertices, scaled.vertex_joints):
            if j not in scaled.bindings:
                b = bounds[j]
                b[0], b[1], b[2], b[3] = min(b[0], x), min(b[1], y), max(b[2], x), max(b[3], y)
        bounds = [tuple(b) for b in bounds]
    all_segments = [segment(i, vertices) for i, line in enumerate(lines) if line.joint not in scaled.bindings]
    moving_segments = [(tuple(a), tuple(b)) for a, b in
                       ((l[:2], l[2:4]) for l, line in zip(replace(scaled, vertices=vertices, joint_bounds=bounds).expected_lines(0),
                                                           (line for _, line in scaled.ordered()))
                        if line.joint in scaled.bindings)]

    # Static targets move by at most `target_shift` without crossing a line or
    # crowding a line or another target more than the course already does.
    joints = list(scaled.joints)
    for k, slot in enumerate(TARGET_SLOTS):
        index = scaled.pairs[slot]
        if params.target_shift <= 0 or scaled.animated(index):
            continue
        try:
            here = replace(scaled, joints=joints).world(index, 0.0, strict=True)[:2]
        except ValueError:
            continue
        dx, dy = (_grain(d) for d in _disk(rng, params.target_shift))
        new = (here[0] + dx, here[1] + dy)
        segments_all = all_segments + moving_segments
        if any(_segment_distance(here, new, a, b) == 0 for a, b in segments_all):
            continue
        clear_before = min((_point_segment(here, a, b) for a, b in segments_all), default=math.inf)
        clear_after = min((_point_segment(new, a, b) for a, b in segments_all), default=math.inf)
        if clear_after < min(clear_before, params.target_clearance):
            continue
        others = [t for j, t in enumerate(targets) if j != k]
        spacing_before = min((math.hypot(here[0] - t[0], here[1] - t[1]) for t in others), default=math.inf)
        spacing_after = min((math.hypot(new[0] - t[0], new[1] - t[1]) for t in others), default=math.inf)
        x_before = min((abs(here[0] - t[0]) for t in others), default=math.inf)
        x_after = min((abs(new[0] - t[0]) for t in others), default=math.inf)
        if spacing_after < min(spacing_before, params.target_spacing) or x_after < min(x_before, 8.0):
            continue
        joint = joints[index]
        joints[index] = replace(joint, position=(_f32(joint.position[0] + dx), _f32(joint.position[1] + dy),
                                                 joint.position[2]))
        targets[k] = new

    # The spawn slides along the floor under it, at its height above it.
    spawn = pivot
    if spawn_floor is not None and params.spawn_slide > 0:
        (x0, y0), (x1, y1) = segment(spawn_floor[0], vertices)
        lift = pivot[1] - (y0 + (y1 - y0) * (pivot[0] - x0) / (x1 - x0))
        low, high = max(min(x0, x1) + 10, pivot[0] - params.spawn_slide), min(max(x0, x1) - 10, pivot[0] + params.spawn_slide)
        if low < high:
            x = _grain(rng.uniform(low, high))
            spawn = (x, _f32(y0 + (y1 - y0) * (x - x0) / (x1 - x0) + lift), pivot[2])
    return replace(scaled, vertices=vertices, joints=joints, spawn=spawn, joint_bounds=bounds,
                   name=name or f'{geometry.name}-jitter')


# ---------------------------------------------------------------------------
# Generation

@dataclass(frozen=True)
class Params:
    """Scales from the real courses: spans of 220 to 340 units, floating blocks
    20 to 80 wide and 10 to 40 tall, pits 25 to 50 wide and 40 to 90 deep,
    platforms 20 to 50 wide; everything inside the host's blast zone (Fox's
    course: x in [-215, 220], y in [-224, 220]). Moving platforms travel
    between two points over a period of 120 to 600 frames (Young Link's
    course cycles in 200, Fox's targets in 600), moving targets sweep an eased
    loop like Fox's, hazard blocks carry Fox's burner records on their faces,
    appearing platforms are visible for half their period, moving blocks are
    solids that travel as moving platforms do (burning with
    `moving_block_hazard` probability, as Luigi's and Mewtwo's moving hazards
    do), and a flipper is a free point. Targets keep `target_headroom` units
    free above them. Hills are trapezoid bumps on the ground and sloped blocks are
    floating wedges, domes, solids with a sloped underside, and slanted
    parallelograms; their slopes draw from `slope_angles`, and a slope steeper
    than 60 degrees is a wall, as the engine classifies it.

    Voids: open pits are bottomless gaps that split the ground into islands,
    `no_ground` is the chance a stage keeps only a small spawn island, and
    `free_targets` is the share of targets drawn anywhere in free space
    (down to 90 below the ground) rather than above a surface; on the seen
    courses 39% of targets have no floor beneath them. `hug_targets` is the
    share seated 8 to 16 off a wall or ceiling face, exempt from the
    headroom rule: 39% of seen targets have a solid within 15 to the side
    and 25% one within 20 above (stage_stats.py). Pieces are elements
    from `stage_elements` placed whole, mirrored and turned (`element_turns`
    weighs upright, quarter turns and any angle), whose sockets supply the
    first targets and, with `element_spawn` probability, the spawn;
    `element_free` is the share of stages left without pieces. Each feature's
    count range switches it off at (0, 0)."""
    width: tuple = (220.0, 300.0)
    height: tuple = (200.0, 280.0)
    blocks: tuple = (3, 8)
    platforms: tuple = (0, 4)
    pits: tuple = (0, 2)
    ledge_probability: float = 0.3
    clearance: float = 28.0        # free space kept between solids: a fighter fits through
    target_height: tuple = (8.0, 45.0)
    easy: bool = False
    easy_reach: float = 80.0      # easy targets stay within this of the spawn in x
    moving_platforms: tuple = (0, 2)
    moving_targets: tuple = (0, 3)
    hazard_blocks: tuple = (0, 1)
    appearing_platforms: tuple = (0, 1)
    flippers: tuple = (0, 1)
    moving_blocks: tuple = (0, 1)
    moving_block_hazard: float = 0.75
    target_headroom: float = 20.0
    period: tuple = (120, 600)
    travel: tuple = (20.0, 60.0)   # a moving platform's or target's sweep
    hills: tuple = (0, 0)
    sloped_blocks: tuple = (0, 0)
    # Slope angles in degrees as (weight, low, high) bands, after the seen
    # courses' 72 sloped lines (median 45, quartiles 27 and 56): shallow ramps,
    # mid slopes, steep floors near the engine's 60-degree limit, and walls.
    slope_angles: tuple = ((0.3, 6.0, 25.0), (0.3, 25.0, 45.0), (0.25, 45.0, 59.0), (0.15, 62.0, 75.0))
    open_pits: tuple = (0, 0)
    open_pit_width: tuple = (25.0, 100.0)
    no_ground: float = 0.0
    free_targets: float = 0.0
    hug_targets: float = 0.0
    # A flipper this close to the spawn bumps the idle fighter off its floor
    # before it can act (dataset 04: stage pieces 7067 died at tick 86).
    flipper_spawn_clearance: float = 0.0
    elements: tuple = (0, 0)
    element_free: float = 0.3
    element_names: tuple = ()      # the elements to draw from; empty for all
    element_turns: tuple = (0.5, 0.3, 0.2)
    element_spawn: float = 0.5

    def static(self):
        """The same distribution without moving geometry, moving targets,
        hazards or flippers."""
        return replace(self, moving_platforms=(0, 0), moving_targets=(0, 0), hazard_blocks=(0, 0),
                       appearing_platforms=(0, 0), flippers=(0, 0), moving_blocks=(0, 0))


STATIC = Params().static()
# The default distribution with slopes, and its static counterpart.
SLOPED = replace(Params(), hills=(0, 2), sloped_blocks=(1, 4))
SLOPED_STATIC = SLOPED.static()
# Toward the seen courses' target statistics (stage_stats.py): one to three
# bottomless gaps, ground-free stages in two of five, 35% of targets in free
# space over the voids and 40% seated off a wall or ceiling face, and fewer
# slopes than SLOPED (whose share of sloped lines is twice the seen 6%).
VOIDS = replace(SLOPED, open_pits=(1, 3), open_pit_width=(30.0, 120.0), no_ground=0.4, free_targets=0.35,
                hug_targets=0.4, sloped_blocks=(0, 3), hills=(0, 1))
VOIDS_STATIC = VOIDS.static()
# Voids plus up to three pieces from stage_elements on a wider stage (pieces
# run 30 to 250 units across); the floating blocks fill in around them.
PIECES = replace(VOIDS, width=(260.0, 380.0), blocks=(1, 6), elements=(1, 3))
PIECES_STATIC = PIECES.static()
# The same distributions with flippers kept 40 from the spawn. VOIDS and
# PIECES stay as dataset 04 generated them (10 of its 165 stages put a
# flipper nearer, one close enough to kill the idle fighter), so their seeds
# still reproduce its stages.
VOIDS2 = replace(VOIDS, flipper_spawn_clearance=40.0)
VOIDS2_STATIC = VOIDS2.static()
PIECES2 = replace(PIECES, flipper_spawn_clearance=40.0)
PIECES2_STATIC = PIECES2.static()
# Easy targets sit within `easy_reach` of the spawn above its floor; ten of
# them 24 units apart and 8 in x need this much room for the rejection
# sampler to place them on most seeds.
EASY = Params(width=(200.0, 240.0), height=(120.0, 160.0), blocks=(0, 0), platforms=(1, 2), pits=(0, 0),
              ledge_probability=0.0, target_height=(8.0, 60.0), easy=True, easy_reach=100.0).static()
# An easy stage whose one platform moves and two targets sweep: the search
# must follow geometry.
EASY_MOVING = Params(width=(200.0, 240.0), height=(120.0, 160.0), blocks=(0, 0), platforms=(0, 0), pits=(0, 0),
                     ledge_probability=0.0, target_height=(8.0, 60.0), easy=True, easy_reach=100.0, moving_platforms=(1, 1),
                     moving_targets=(2, 2), hazard_blocks=(0, 0), appearing_platforms=(0, 0), flippers=(0, 0),
                     moving_blocks=(0, 0), period=(180, 240), travel=(20.0, 30.0))
# Generated stages carry Fox's camera and blast-zone points (slots 148 to
# 152: the camera origin, the camera bounds' corners, the blast zone's
# corners, read by Ground_801C3A64 and Ground_801C3BB4), which the parameter
# ranges above were sized inside. Without them a stage would take its host
# course's frame, so the same stage would kill at different heights on
# different hosts (Ganondorf's course: bottom -75; Yoshi's: -200).
FRAME = {148: (0.0, 0.0, 0.0), 149: (-172.0, 175.0, 0.0), 150: (170.0, -180.0, 0.0),
         151: (-215.0, 220.0, 0.0), 152: (220.0, -223.90402221679688, 0.0)}


def generate(rng, params=Params(), name=None):
    """A random plausible course: a ground surface with pits, floating solid
    blocks (some burning), pass-through platforms (some moving, some
    appearing), ten targets above surfaces (some sweeping), flippers in free
    space and a spawn above the ground. Deterministic for the rng's state."""
    rng = random.Random(rng) if not isinstance(rng, random.Random) else rng
    width = _unit(rng.uniform(*params.width))
    height = _unit(rng.uniform(*params.height))
    half_w, bottom, top = width / 2, -height / 2, height / 2
    ground_y = _unit(bottom + 30)
    builder = _Builder(rng, params)
    # The ground: one clockwise loop of floors and pit walls around a solid
    # slab, closed by its right end wall, its underside and its left end wall.
    pit_count = rng.randint(*params.pits)
    cuts = []
    cursor = -half_w + 40
    for _ in range(pit_count):
        pit_w = _unit(rng.uniform(25, 50))
        start = _unit(rng.uniform(cursor, max(cursor, half_w - 40 - pit_w)))
        if start + pit_w > half_w - 40:
            break
        cuts.append((start, start + pit_w, _unit(rng.uniform(40, 90))))
        cursor = start + pit_w + 40
    slab_bottom = ground_y - 20 - max([c[2] for c in cuts], default=0)
    # Hills sit on the ground between the pits, at least 20 from either.
    hills = []
    if params.hills != (0, 0):
        spans = list(zip([-half_w] + [c[1] for c in cuts], [c[0] for c in cuts] + [half_w]))
        for _ in range(rng.randint(*params.hills)):
            for _attempt in range(20):
                outline = _hill(rng, params, ground_y)
                width = outline[-1][0]
                lo, hi = rng.choice(spans)
                if hi - lo < width + 40:
                    continue
                x = _unit(rng.uniform(lo + 20, hi - 20 - width))
                if any(x < h[-1][0] + 20 and x + width > h[0][0] - 20 for h in hills):
                    continue
                hills.append([(x + px, py) for px, py in outline])
                break
    features = sorted([(c[0], [(c[0], ground_y), (c[0], ground_y - c[2]), (c[1], ground_y - c[2]), (c[1], ground_y)], c)
                       for c in cuts] + [(h[0][0], h, None) for h in hills])
    ground_floors = []
    islands = _islands(rng, params, half_w, [(p[0][0], p[-1][0]) for _, p, _ in features])
    ends = [-half_w] + [v for lo, hi, _, _ in islands for v in (lo, hi)] + [half_w]
    voids = [(lo, hi) for lo, hi in zip(ends[::2], ends[1::2]) if hi - lo > 10]
    for lo, hi, ledges, bare in islands:
        surface = [(lo, ground_y)]
        for _, points, cut in features:
            if not bare and lo <= points[0][0] and points[-1][0] <= hi:
                surface += points
                if cut:
                    builder.holes.append((cut[0], ground_y - cut[2], cut[1], ground_y))
                else:
                    builder.shapes.append(points)
        surface.append((hi, ground_y))
        first = len(builder.lines)
        under = ground_y - 20 if bare else slab_bottom
        builder.loop(surface + [(hi, under), (lo, under)], ledge=False)
        # An island's end over a void may be a ledge; its end floor carries the flag.
        for k in range(first, len(builder.lines)):
            line = builder.lines[k]
            a, b = builder.vertices[line.v0], builder.vertices[line.v1]
            if line.kind == FLOOR and ((a == (lo, ground_y) and ledges[0]) or (b == (hi, ground_y) and ledges[1])):
                builder.lines[k] = replace(line, lo_flags=line.lo_flags | LEDGE)
        builder.solids.append((lo, under, hi, ground_y))
        ground_floors += [(a, b) for a, b in zip(surface, surface[1:]) if a[1] == b[1] == ground_y and b[0] > a[0]]
    # Pieces first, largest features before the primitives that fill around them.
    pieces = []
    if params.elements != (0, 0):
        import stage_elements
        pieces = stage_elements.place(builder, rng, params, (-half_w + 10, ground_y + params.clearance, half_w - 10, top - 30))
    # Floating blocks; the hazard blocks burn on every face.
    hazard_blocks = rng.randint(*params.hazard_blocks)
    for n in range(rng.randint(*params.blocks) + hazard_blocks):
        for _attempt in range(40):
            w, h = _unit(rng.uniform(20, 80)), _unit(rng.uniform(10, 40))
            x = _unit(rng.uniform(-half_w + 10, half_w - 10 - w))
            y = _unit(rng.uniform(ground_y + params.clearance, top - 30 - h))
            if builder.free(x, y, x + w, y + h):
                builder.block(x, y, x + w, y + h, ledge=rng.random() < params.ledge_probability,
                              hazard=n < hazard_blocks)
                break
    if params.sloped_blocks != (0, 0):
        for _ in range(rng.randint(*params.sloped_blocks)):
            for _attempt in range(40):
                outline = _sloped_block(rng, params)
                w = max(px for px, _ in outline)
                h = max(py for _, py in outline)
                x = _unit(rng.uniform(-half_w + 10, half_w - 10 - w))
                y = _unit(rng.uniform(ground_y + params.clearance, top - 30 - h))
                points = [(x + px, y + py) for px, py in outline]
                if builder.free(x, y, x + w, y + h):
                    builder.sloped(points, ledge=rng.random() < params.ledge_probability)
                    break
    # Moving blocks claim their swept boxes before the platforms take the
    # room, but their vertices (their own collision joints) are written after
    # the static joint's, as the package groups vertices by joint.
    pending_blocks = []
    for _ in range(rng.randint(*params.moving_blocks)):
        hazard = rng.random() < params.moving_block_hazard
        for _attempt in range(80):
            # The travel is drawn first, so the swept box is drawn inside the
            # stage rather than rejected at its edges.
            w, h = _unit(rng.uniform(20, 40)), _unit(rng.uniform(10, 20))
            dx, dy = (_unit(rng.uniform(*params.travel)), 0.0) if rng.random() < 0.5 else (0.0, _unit(rng.uniform(*params.travel)))
            if rng.random() < 0.5:
                dx, dy = -dx, -dy
            low_x, high_x = -half_w + 10 - min(dx, 0), half_w - 10 - w - max(dx, 0)
            low_y, high_y = ground_y + params.clearance - min(dy, 0), top - 30 - h - max(dy, 0)
            if low_x > high_x or low_y > high_y:
                continue
            x, y = _unit(rng.uniform(low_x, high_x)), _unit(rng.uniform(low_y, high_y))
            x0, x1 = min(x, x + dx), max(x + w, x + w + dx)
            y0, y1 = min(y, y + dy), max(y + h, y + h + dy)
            if builder.free(x0, y0, x1, y1):
                builder.solids.append((x0, y0, x1, y1))
                pending_blocks.append((x, y, x + w, y + h, (dx, dy), rng.randint(*params.period), hazard))
                break
    # Pass-through platforms, static ones first: a moving or appearing
    # platform is its own collision joint and its vertices come after the
    # static joint's.
    for _ in range(rng.randint(*params.platforms)):
        for _attempt in range(40):
            w = _unit(rng.uniform(20, 50))
            x = _unit(rng.uniform(-half_w + 10, half_w - 10 - w))
            y = _unit(rng.uniform(ground_y + params.clearance, top - 30))
            if builder.free(x, y - 2, x + w, y + 2):
                builder.platform(x, y, x + w)
                break
    for _ in range(rng.randint(*params.moving_platforms)):
        for _attempt in range(40):
            w = _unit(rng.uniform(20, 50))
            x = _unit(rng.uniform(-half_w + 10, half_w - 10 - w))
            y = _unit(rng.uniform(ground_y + params.clearance, top - 30))
            dx, dy = (_unit(rng.uniform(*params.travel)), 0.0) if rng.random() < 0.5 else (0.0, _unit(rng.uniform(*params.travel)))
            if rng.random() < 0.5:
                dx, dy = -dx, -dy
            x0, x1 = min(x, x + dx), max(x + w, x + w + dx)
            y0, y1 = min(y, y + dy), max(y, y + dy)
            if -half_w + 10 <= x0 and x1 <= half_w - 10 and ground_y + params.clearance <= y0 and y1 <= top - 30 \
                    and builder.free(x0, y0 - 2, x1, y1 + 2):
                builder.moving_platform(x, y, x + w, (dx, dy), rng.randint(*params.period))
                break
    for _ in range(rng.randint(*params.appearing_platforms)):
        for _attempt in range(40):
            w = _unit(rng.uniform(20, 50))
            x = _unit(rng.uniform(-half_w + 10, half_w - 10 - w))
            y = _unit(rng.uniform(ground_y + params.clearance, top - 30))
            if builder.free(x, y - 2, x + w, y + 2):
                builder.appearing_platform(x, y, x + w, rng.randint(*params.period))
                break
    for block in pending_blocks:
        builder.moving_block(*block)
    # Spawn above the widest ground segment, as the real courses place it a few
    # units above a floor.
    spawns = [(piece, socket) for piece in pieces for socket in piece['sockets'] if socket['kind'] == 'spawn']
    if spawns and rng.random() < params.element_spawn:
        piece, socket = rng.choice(spawns)
        piece['spawn'] = True
        spawn = (socket['pos'][0], socket['pos'][1], 0.0)
    else:
        (ax, ay), (bx, _) = max(ground_floors, key=lambda f: f[1][0] - f[0][0])
        spawn = (_unit(rng.uniform(ax + 15, bx - 15)), ay + 15.0, 0.0)
    # Targets above surfaces, apart from each other and outside every solid;
    # the sweeping ones keep their whole sweep free.
    targets, flippers = [], []
    surfaces = [f for f in ground_floors + builder.surfaces if f[1][0] - f[0][0] >= 12]
    if params.easy:
        surfaces = [f for f in ground_floors if f[0][0] <= spawn[0] <= f[1][0]]
    # Pieces' target sockets come first: the piece exists to seat them, and
    # they keep only the spacing rule (a pocket's target sits closer to its
    # ceiling than `target_headroom`).
    for piece in pieces:
        piece['targets'] = []
        for socket in piece['sockets']:
            x, y = socket['pos']
            if socket['kind'] != 'target' or len(targets) == 10 or y > top - 10 or \
                    any(math.hypot(x - tx, y - ty) < 24 or abs(x - tx) < 8 for tx, ty, _ in targets):
                continue
            targets.append((x, y, 0.0))
            piece['targets'].append(len(targets) - 1)
    fixed = len(targets)
    moving_targets = rng.randint(*params.moving_targets)
    flipper_count = rng.randint(*params.flippers)
    for _attempt in range(4000):
        if len(targets) == 10 + flipper_count:
            break
        mode = rng.random() if params.free_targets or params.hug_targets else 1.0
        hugging = False
        if mode < params.free_targets:
            # In free space over the ground's voids when it has any (a
            # floating block may still lie beneath), anywhere otherwise.
            if voids:
                lo, hi = rng.choice(voids)
                x = _unit(rng.uniform(max(lo + 5, -half_w + 10), min(hi - 5, half_w - 10)))
            else:
                x = _unit(rng.uniform(-half_w + 10, half_w - 10))
            y = _unit(rng.uniform(max(ground_y - 90, -180.0), top - 30))
        elif mode < params.free_targets + params.hug_targets:
            # Off a static wall or ceiling face, along its outward normal
            # (the solid is on each edge's right).
            faces = [l for l in builder.lines if l.kind != FLOOR and not l.joint and not l.platform and l.hazard < 0]
            face = rng.choice(faces)
            (ax, ay), (bx, by) = builder.vertices[face.v0], builder.vertices[face.v1]
            length = math.hypot(bx - ax, by - ay)
            t, d = rng.uniform(0.1, 0.9), rng.uniform(8, 16)
            x = _unit(ax + (bx - ax) * t - (by - ay) / length * d)
            y = _unit(ay + (by - ay) * t + (bx - ax) / length * d)
            if not -half_w + 10 <= x <= half_w - 10 or y < max(ground_y - 90, -180.0):
                continue
            hugging = True
        else:
            (ax, ay), (bx, by) = rng.choice(surfaces)
            x = _unit(rng.uniform(ax + 5, bx - 5))
            y = _unit(ay + (by - ay) * (x - ax) / (bx - ax) + rng.uniform(*params.target_height))
        # An easy band too narrow for ten targets widens as attempts run out,
        # rather than failing the seed.
        if params.easy and abs(x - spawn[0]) > params.easy_reach * (1 + 0.5 * (_attempt // 1000)):
            continue
        sweep = (0.0, 0.0)
        if len(targets) - fixed < moving_targets:
            sweep = (_unit(rng.uniform(*params.travel)), 0.0) if rng.random() < 0.5 else (0.0, _unit(rng.uniform(*params.travel)))
            if rng.random() < 0.5:
                sweep = (-sweep[0], -sweep[1])
        x0, x1, y0, y1 = min(x, x + sweep[0]), max(x, x + sweep[0]), min(y, y + sweep[1]), max(y, y + sweep[1])
        margin = 6 if len(targets) < 10 else 10
        if y1 > top - 10 or not builder.free(x0 - margin, y0 - margin, x1 + margin, y1 + margin, margin=0):
            continue
        if not hugging and not builder.free(x0 - margin, y1, x1 + margin, y1 + params.target_headroom, margin=0):
            continue
        # Targets spawn grounded on the floor below their joints and push each
        # other apart there when they stand within a few units in x, which
        # offsets them once they rise to their joints; the real courses keep
        # targets apart in x unless they rest on different floors.
        if any(math.hypot(x - tx, y - ty) < 24 or math.hypot(x + sweep[0] - tx, y + sweep[1] - ty) < 24
               or abs(x - tx) < 8 or abs(x + sweep[0] - tx) < 8 for tx, ty, _ in targets):
            continue
        if any(math.hypot(x - fx, y - fy) < 20 for fx, fy, _ in flippers):
            continue
        if len(targets) >= 10 and math.hypot(x - spawn[0], y - spawn[1]) < params.flipper_spawn_clearance:
            continue
        if len(targets) < 10:
            targets.append((x, y, 0.0))
            if sweep != (0.0, 0.0):
                builder.sweep(len(targets) - 1, (x, y), sweep, rng.randint(*params.period))
        else:
            flippers.append((x, y, 0.0))
            targets.append((x, y, 0.0))
    if len(targets) != 10 + flipper_count:
        raise ValueError('could not place ten targets; loosen the parameters')
    geometry = builder.geometry(spawn, targets[:10], flippers, name or f'generated-{width:g}x{height:g}')
    geometry.pieces = pieces
    return geometry


def _unit(value):
    """Real courses use coordinates at a quarter-unit grain."""
    return round(value * 4) / 4


def _islands(rng, params, half_w, taken):
    """The ground's spans as (left, right, (left ledge, right ledge), bare):
    the whole width; or cut by bottomless gaps, kept 20 from pits and hills
    (`taken`) and 30 from each other and the stage's ends; or, with
    `no_ground` probability, one small bare spawn island. Ends over a void
    are ledges with `ledge_probability`."""
    if not params.no_ground and params.open_pits == (0, 0):
        return [(-half_w, half_w, (False, False), False)]
    ledge = lambda: rng.random() < params.ledge_probability
    if rng.random() < params.no_ground:
        w = _unit(rng.uniform(40, 90))
        x = _unit(rng.uniform(-half_w + 10, half_w - 10 - w))
        return [(x, x + w, (ledge(), ledge()), True)]
    gaps = []
    for _ in range(rng.randint(*params.open_pits)):
        for _attempt in range(20):
            w = _unit(rng.uniform(*params.open_pit_width))
            x = _unit(rng.uniform(-half_w + 30, half_w - 30 - w))
            if all(x + w + 20 <= a or x >= b + 20 for a, b in taken) and \
                    all(x + w + 30 <= a or x >= b + 30 for a, b in gaps):
                gaps.append((x, x + w))
                break
    ends = [-half_w] + [v for gap in sorted(gaps) for v in gap] + [half_w]
    return [(lo, hi, (ledge(), ledge()), False) for lo, hi in zip(ends[::2], ends[1::2])]


def _slope(rng, params, floor=False):
    """A slope angle in degrees from `slope_angles`; `floor` keeps to the bands
    the engine walks (under 60 degrees)."""
    bands = [b for b in params.slope_angles if not floor or b[2] < 60]
    pick = rng.random() * sum(b[0] for b in bands)
    for weight, low, high in bands:
        pick -= weight
        if pick <= 0:
            break
    return rng.uniform(low, high)


def _run(height, angle):
    """The horizontal run of a slope rising `height` at `angle` degrees, on the
    quarter-unit grain and never steeper than the angle asks."""
    return max(0.25, math.ceil(height / math.tan(math.radians(angle)) * 4) / 4)


def _hill(rng, params, ground_y):
    """A trapezoid bump's surface from x 0: up a slope, a flat top, down another."""
    height = _unit(rng.uniform(8, 40))
    up, down = _run(height, _slope(rng, params, floor=True)), _run(height, _slope(rng, params, floor=True))
    top = _unit(rng.uniform(10, 60))
    return [(0.0, ground_y), (up, ground_y + height), (up + top, ground_y + height), (up + top + down, ground_y)]


def _sloped_block(rng, params):
    """A clockwise solid with sloped faces, its lower left at the origin: a
    wedge (a sloped top), a dome (two slopes and a flat top), an overhang (a
    sloped underside) or a slant (a parallelogram whose sides lean). Mirrored
    half the time."""
    shape = rng.choice(('wedge', 'dome', 'overhang', 'slant'))
    t = _unit(rng.uniform(8, 20))
    if shape == 'wedge':
        rise = _unit(rng.uniform(10, 45))
        w = _run(rise, _slope(rng, params, floor=True))
        points = [(0.0, t), (w, t + rise), (w, 0.0), (0.0, 0.0)]
    elif shape == 'dome':
        rise = _unit(rng.uniform(8, 35))
        up, down = _run(rise, _slope(rng, params, floor=True)), _run(rise, _slope(rng, params, floor=True))
        top = _unit(rng.uniform(10, 40))
        w = up + top + down
        points = [(0.0, t), (up, t + rise), (up + top, t + rise), (w, t), (w, 0.0), (0.0, 0.0)]
    elif shape == 'overhang':
        drop = _unit(rng.uniform(10, 40))
        w = _run(drop, _slope(rng, params, floor=True))
        points = [(0.0, t + drop), (w, t + drop), (w, drop), (0.0, 0.0)]
    else:
        h = _unit(rng.uniform(20, 70))
        lean = _run(h, _slope(rng, params))
        w = _unit(rng.uniform(10, 30))
        points = [(lean, h), (lean + w, h), (w, 0.0), (0.0, 0.0)]
    if rng.random() < 0.5:
        right = max(px for px, _ in points)
        points = [(right - px, py) for px, py in reversed(points)]
    return points


def _rect_meets_polygon(x0, y0, x1, y1, polygon):
    """Whether a box overlaps a polygon's interior or edges."""
    def inside(px, py):
        hit = False
        for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
            if (ay > py) != (by > py) and px < ax + (py - ay) * (bx - ax) / (by - ay):
                hit = not hit
        return hit
    if any(x0 <= px <= x1 and y0 <= py <= y1 for px, py in polygon):
        return True
    if any(inside(px, py) for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))):
        return True
    box = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return any(_segment_distance(a, b, c, d) == 0
               for a, b in zip(polygon, polygon[1:] + polygon[:1]) for c, d in zip(box, box[1:] + box[:1]))


class _Builder:
    def __init__(self, rng, params):
        self.rng, self.params = rng, params
        self.vertices, self.vertex_joints, self.lines = [], [], []
        self.solids, self.holes, self.surfaces = [], [], []
        self.shapes = []              # solids that are not boxes, as polygons
        self.hazards = []
        self.hazard_index = {}
        # Model joints beyond the root and the target joints: platforms and
        # their collision bindings, built once the targets are known.
        self.platform_joints = []     # (position, tracks, collision joint)
        self.target_tracks = {}
        self.collision_joints = 1

    def vertex(self, x, y, joint=0):
        self.vertices.append((x, y))
        self.vertex_joints.append(joint)
        return len(self.vertices) - 1

    def free(self, x0, y0, x1, y1, margin=None):
        margin = self.params.clearance if margin is None else margin
        for sx0, sy0, sx1, sy1 in self.solids:
            if x0 - margin < sx1 and x1 + margin > sx0 and y0 - margin < sy1 and y1 + margin > sy0:
                # The ground slab is solid except inside its pits.
                if not any(hx0 <= x0 and x1 <= hx1 and hy0 <= y0 and y1 <= hy1
                           for hx0, hy0, hx1, hy1 in self.holes):
                    return False
        return not any(_rect_meets_polygon(x0 - margin, y0 - margin, x1 + margin, y1 + margin, shape)
                       for shape in self.shapes)

    def record(self, kind):
        if kind not in self.hazard_index:
            self.hazard_index[kind] = len(self.hazards)
            self.hazards.append(fire_record(kind))
        return self.hazard_index[kind]

    def loop(self, points, ledge, hazard=False, joint=0, offset=(0.0, 0.0), surface=True):
        """A clockwise polygon around a solid: each edge's kind follows its
        direction (`line_kind`). With a collision joint, its vertices are in
        that joint's frame, at `offset` from the polygon's world position."""
        ids = [self.vertex(x - offset[0], y - offset[1], joint) for x, y in points]
        for i in range(len(points)):
            a, b = ids[i], ids[(i + 1) % len(points)]
            (x0, y0), (x1, y1) = points[i], points[(i + 1) % len(points)]
            kind = line_kind((x0, y0), (x1, y1))
            self.lines.append(Line(a, b, kind, LEDGE if (ledge and kind == FLOOR) else 0, joint,
                                   self.record(kind) if hazard else -1))
            if kind == FLOOR and not hazard and surface:
                self.surfaces.append(((x0, y0), (x1, y1)))

    def block(self, x0, y0, x1, y1, ledge, hazard=False):
        self.loop([(x0, y1), (x1, y1), (x1, y0), (x0, y0)], ledge, hazard)
        self.solids.append((x0, y0, x1, y1))

    def sloped(self, points, ledge, hazard=False):
        """A clockwise solid of any shape, claimed as a polygon."""
        self.loop(points, ledge, hazard)
        self.shapes.append(list(points))

    def platform(self, x0, y, x1, joint=0, offset=(0.0, 0.0), surface=True):
        """A pass-through platform; with a collision joint, its vertices are in
        that joint's frame, at `offset` from the platform's world position."""
        a, b = self.vertex(x0 - offset[0], y - offset[1], joint), self.vertex(x1 - offset[0], y - offset[1], joint)
        self.lines.append(Line(a, b, FLOOR, PLATFORM, joint))
        if surface:
            self.surfaces.append(((x0, y), (x1, y)))
        self.solids.append((x0, y - 1, x1, y + 1))

    def moving_platform(self, x0, y, x1, travel, period):
        """A platform on its own collision joint bound to a model joint that
        travels to `travel` and back over `period` frames; the joint's origin
        is the platform's left end, so its vertices are local."""
        joint = self.collision_joints
        self.collision_joints += 1
        half = period // 2
        tracks = [Track(F.TRAX, F.linear_track([(0, x0), (half, x0 + travel[0]), (period, x0)])),
                  Track(F.TRAY, F.linear_track([(0, y), (half, y + travel[1]), (period, y)]))]
        self.platform_joints.append(((x0, y, 0.0), tracks, joint))
        self.platform(x0, y, x1, joint, (x0, y), surface=False)
        self.solids.append((min(x0, x0 + travel[0]), min(y, y + travel[1]) - 1,
                            max(x1, x1 + travel[0]), max(y, y + travel[1]) + 1))

    def moving_block(self, x0, y0, x1, y1, travel, period, hazard):
        """A solid on its own collision joint, travelling as a moving platform
        does; the joint's origin is the block's lower left corner. The caller
        has already claimed its swept box among the solids."""
        joint = self.collision_joints
        self.collision_joints += 1
        half = period // 2
        tracks = [Track(F.TRAX, F.linear_track([(0, x0), (half, x0 + travel[0]), (period, x0)])),
                  Track(F.TRAY, F.linear_track([(0, y0), (half, y0 + travel[1]), (period, y0)]))]
        self.platform_joints.append(((x0, y0, 0.0), tracks, joint))
        self.loop([(x0, y1), (x1, y1), (x1, y0), (x0, y0)], False, hazard, joint, (x0, y0), surface=False)

    def appearing_platform(self, x0, y, x1, period):
        """A platform visible for the first half of its period: a NODE track
        hides its joint, and the bound collision joint's lines with it."""
        joint = self.collision_joints
        self.collision_joints += 1
        half = period // 2
        tracks = [Track(F.NODE, [F.Key(F.CON, 1.0, None, half), F.Key(F.CON, 0.0, None, period - half)])]
        self.platform_joints.append(((x0, y, 0.0), tracks, joint))
        self.platform(x0, y, x1, joint, (x0, y), surface=False)

    def sweep(self, target, position, travel, period):
        """A target's eased loop from its position out by `travel` and back."""
        x, y = position
        half = period // 2
        tracks = []
        if travel[0]:
            tracks.append(Track(F.TRAX, F.smooth_track([(0, x), (half, x + travel[0]), (period, x)])))
        if travel[1]:
            tracks.append(Track(F.TRAY, F.smooth_track([(0, y), (half, y + travel[1]), (period, y)])))
        self.target_tracks[target] = tracks

    def geometry(self, spawn, targets, flippers, name):
        """The map object: a root, one joint per target (with its sweep), one
        per flipper and one per moving or appearing platform, all under the
        root; the platforms' collision joints bound to theirs."""
        joints = [Joint(-1)]
        pairs = {}
        for i, point in enumerate(targets):
            pairs[TARGET_SLOTS[i]] = len(joints)
            joints.append(Joint(0, point, tracks=self.target_tracks.get(i, ())))
        for i, point in enumerate(flippers):
            pairs[FLIPPER_SLOTS[i]] = len(joints)
            joints.append(Joint(0, point))
        bindings = {}
        for position, tracks, collision in self.platform_joints:
            bindings[collision] = len(joints)
            joints.append(Joint(0, position, tracks=tracks))
        # Every track is a full loop, so the object's end frame is the longest
        # period; shorter loops hold their last value until the object restarts.
        end_frame = float(max([sum(t.wait for t in track.decoded() if t.wait) for j in joints for track in j.tracks] or [600]))
        return Geometry(self.vertices, self.lines, spawn, None, semantic=FRAME, name=name, joints=joints, pairs=pairs,
                        bindings=bindings, hazards=self.hazards, vertex_joints=self.vertex_joints,
                        end_frame=end_frame)


# ---------------------------------------------------------------------------
# Running one

def open_session(executable, asset_root, origin, geometry, seed=None):
    """A RouteSession whose runs play on `geometry` with the origin's pairing as
    host; its runs are native-only training data."""
    import route as R
    return R.RouteSession(executable, asset_root, origin, seed=seed, virtual_stage=geometry)


def live_report(server):
    """The loaded map, target and flipper items as the live server sees them."""
    items = server.items()
    return {'tick': server.tick, 'position': server.state['position'], 'percent': server.state['percent'],
            'lines': server.geometry(),
            'targets': sorted((item[2], item[3]) for item in items if item[0] == MATO),
            'flippers': sorted((item[2], item[3]) for item in items if item[0] == FLIPPER)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--fighter', default='fox', help='the origin pairing (its course hosts the stage)')
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--seed', type=int, help='generate a stage from this seed')
    source.add_argument('--course', help='a real course as a virtual stage (round trip)')
    source.add_argument('--stage', type=Path, help='a stage JSON written by --write')
    parser.add_argument('--easy', action='store_true', help='generate with the easy parameters')
    parser.add_argument('--static', action='store_true', help='generate without moving geometry, hazards or flippers')
    parser.add_argument('--write', type=Path, help='write the stage as JSON')
    parser.add_argument('--ticks', type=int, default=0, help='neutral ticks to step before reporting')
    args = parser.parse_args()
    import route as R
    origin = R.origin_for(setup_for(args.fighter))
    if args.course:
        geometry = from_course(args.asset_root, args.course)
    elif args.stage:
        geometry = Geometry.from_json(json.loads(args.stage.read_text()))
    else:
        geometry = generate(random.Random(args.seed or 0), EASY if args.easy else STATIC if args.static else Params())
    if args.write:
        args.write.write_text(json.dumps(geometry.to_json(), indent=1) + '\n')
    with open_session(args.executable, args.asset_root, origin, geometry) as session, R.RouteServer(session) as server:
        if args.ticks:
            server.step((origin.neutral(),) * args.ticks)
        report = live_report(server)
    report['expected_lines'] = geometry.expected_lines(args.ticks)
    report['spec_targets'] = sorted(geometry.target_positions(args.ticks))
    report['spec_spawn'] = list(geometry.spawn)
    report['stage'] = geometry.describe()
    print(json.dumps(report))


if __name__ == '__main__':
    main()
