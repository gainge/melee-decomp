#!/usr/bin/env python3
"""Bounded Captain Falcon common-attribute and Wait1 motion metadata probe.

Read original big-endian offsets without host-pointer relocation. Does not
execute animation bytecode, evaluate joints, or claim runtime equivalence.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import struct

from inspect_assets import parse_dat


class Archive:
    def __init__(self, data):
        self.data = data
        self.info = parse_dat(data)
        self.size = self.info['data_size']
        start = 32 + self.size
        self.relocations = {struct.unpack_from('>I', data, start + i * 4)[0]
                            for i in range(self.info['relocation_count'])}

    def span(self, offset, size):
        if offset < 0 or size < 0 or offset + size > self.size:
            raise ValueError('field outside archive body')
        return self.data[32 + offset:32 + offset + size]

    def read(self, offset, fmt):
        return struct.unpack('>' + fmt, self.span(offset, struct.calcsize('>' + fmt)))

    def pointer(self, slot):
        if slot not in self.relocations:
            raise ValueError('expected pointer slot absent from relocation table')
        value, = self.read(slot, 'I')
        self.span(value, 1)
        return value

    def string(self, offset):
        raw = self.span(offset, self.size - offset)
        end = raw.find(b'\0')
        if end < 0:
            raise ValueError('unterminated archive string')
        return raw[:end].decode('ascii')

    def public(self, name):
        matches = [s['data_offset'] for s in self.info['public_symbols'] if s['name'] == name]
        if len(matches) != 1:
            raise ValueError('expected one named public symbol')
        return matches[0]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inspect(root):
    core = (root / 'PlCa.dat').read_bytes()
    motion = (root / 'PlCaAJ.dat').read_bytes()
    arc = Archive(core)
    ft = arc.public('ftDataCaptain')
    attrs = arc.pointer(ft)
    table = arc.pointer(ft + 0xC)
    names = ['walk_accel_mul', 'walk_accel_base', 'walk_max_vel', 'slow_walk_max',
             'mid_walk_point', 'fast_walk_min', 'ground_friction',
             'dash_initial_velocity', 'dash_accel_mul', 'dash_accel_base',
             'dash_max_velocity', 'run_animation_scaling', 'max_run_brake_frames',
             'ground_max_horizontal_velocity', 'jump_startup_time',
             'jump_h_initial_velocity', 'jump_v_initial_velocity',
             'ground_to_air_jump_momentum_multiplier', 'jump_h_max_velocity',
             'hop_v_initial_velocity', 'air_jump_v_multiplier', 'air_jump_h_multiplier',
             'max_jumps', 'gravity', 'terminal_velocity', 'air_drift_stick_mul',
             'aerial_drift_base', 'air_drift_max', 'aerial_friction',
             'fast_fall_velocity', 'air_max_horizontal_velocity',
             'jab_2_input_window', 'jab_3_input_window', 'standing_turn_frames', 'weight']
    values = {}
    for i, name in enumerate(names):
        fmt = 'i' if name == 'max_jumps' else 'f'
        value, = arc.read(attrs + i * 4, fmt)
        if not math.isfinite(value):
            raise ValueError('nonfinite attribute')
        values[name] = {'offset':i * 4, 'type':'s32' if fmt == 'i' else 'f32', 'value':value}
    # ftCo_SM_Wait1_0 == 2. Record stride is Fighter_WaitAnimData (0x18).
    slot = table + 2 * 24
    symbol = arc.string(arc.pointer(slot))
    offset, size = arc.read(slot + 4, 'II')
    if size == 0 or size > 0x8000 or offset + size > len(motion):
        raise ValueError('motion segment outside container or loader limit')
    segment = motion[offset:offset + size]
    anim = Archive(segment)
    tree = anim.public(symbol)
    kind, flags, frames = anim.read(tree, 'IIf')
    if not math.isfinite(frames) or frames < 0:
        raise ValueError('invalid animation duration')
    nodes = anim.pointer(tree + 12)
    tracks = anim.pointer(tree + 16)
    counts = []
    for i in range(anim.size - nodes):
        count, = anim.read(nodes + i, 'b')
        if count == -1:
            break
        if count < 0:
            raise ValueError('negative node track count')
        counts.append(count)
    else:
        raise ValueError('missing node terminator')
    # Runtime enforces part indices below 0x8C (ftAnim_8006F4C8).
    if len(counts) > 0x8C:
        raise ValueError('node count exceeds fighter part bound')
    track_records = []
    for i in range(sum(counts)):
        entry = tracks + i * 12
        length, start, obj, value_fmt, slope_fmt = anim.read(entry, 'HHBBB')
        stream = anim.pointer(entry + 8)
        raw = anim.span(stream, length)
        track_records.append({'length':length, 'startframe':start, 'obj_type':obj,
                              'frac_value':value_fmt, 'frac_slope':slope_fmt,
                              'stream_sha256':digest(raw)})
    return {
        'schema_version':1, 'fighter':'Captain Falcon',
        'status':'asset_metadata_decoded_no_runtime_validation',
        'source_revision':'800752fd81d8d6765fc2dc48584e3ded7f353289',
        'files':{'PlCa.dat':{'size':len(core),'sha256':digest(core)},
                 'PlCaAJ.dat':{'size':len(motion),'sha256':digest(motion)}},
        'common_attributes':values,
        'motion':{'submotion_id':2,'symbol':symbol,'container_offset':offset,
                  'segment_size':size,'segment_sha256':digest(segment),
                  'type':kind,'flags':flags,'frames':frames,'node_count':len(counts),
                  'track_count':len(track_records),
                  'track_types':dict(sorted(Counter(t['obj_type'] for t in track_records).items())),
                  'track_metadata':track_records},
        'validation':['core and embedded DAT tables bounded',
                      'followed pointer slots present in relocation tables',
                      'symbol string terminated within body',
                      'segment bounded in container and <= runtime 0x8000 limit',
                      'node sentinel and track descriptors bounded',
                      'all track byte streams bounded and hashed',
                      'common scalar values and frame duration finite'],
        'limits':'One fighter and one motion only. Numeric attributes are raw archive values, not effective runtime values. Track metadata and stream hashes decoded; keyframe opcodes/interpolation and skeletal transforms not executed. No animation payload or coordinates exported.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path, help='extracted files directory')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    try:
        report = inspect(args.root)
    except (OSError, ValueError, struct.error) as exc:
        parser.exit(2, f'fighter probe failed: {exc}\n')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(f"Captain Falcon: {len(report['common_attributes'])} attributes; Wait1 "
          f"{report['motion']['frames']:g} frames, {report['motion']['node_count']} nodes, "
          f"{report['motion']['track_count']} tracks")


if __name__ == '__main__':
    main()
