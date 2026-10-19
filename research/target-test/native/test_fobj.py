#!/usr/bin/env python3
"""fobj.py reads every track of every course archive as the engine does and
writes streams the engine reads back: decoding each real stream and
re-encoding its keys in the stream's own formats reproduces the bytes (all
but one, whose original packing spends a redundant count byte), the
keys of Fox's moving target are the ones its course data holds, and synthetic
float tracks survive a round trip and sample where their points say."""
import argparse
import json
from pathlib import Path

import fobj as F
from definitions import COURSES
from prepare_assets import Archive

ROOT = Path(__file__).resolve().parents[3]


def course_tracks(archive):
    """(object, joint, set, channel, frac_value, frac_slope, start, bytes) for
    every track of a course archive."""
    map_head = archive.public('map_head')
    _, _, objects, _ = archive.read(map_head, 'IiIi')
    out = []
    for obj in range(3):
        row = objects + 52 * obj
        table = archive.pointer(row + 4) if row + 4 in archive.relocations else 0
        if not table:
            continue
        for set_index in range(4):
            if table + 4 * set_index not in archive.relocations:
                break
            joints = []

            def visit(offset):
                if not offset:
                    return
                joints.append(offset)
                visit(archive.pointer(offset) if offset in archive.relocations else 0)
                visit(archive.pointer(offset + 4) if offset + 4 in archive.relocations else 0)
            visit(archive.pointer(table + 4 * set_index))
            for joint, offset in enumerate(joints):
                aobj = archive.pointer(offset + 8) if offset + 8 in archive.relocations else 0
                if not aobj:
                    continue
                track = archive.pointer(aobj + 8) if aobj + 8 in archive.relocations else 0
                while track:
                    length, start = archive.read(track + 4, 'If')
                    channel, frac_value, frac_slope, _ = archive.read(track + 12, '4B')
                    data = bytes(archive.read(archive.pointer(track + 16), f'{length}B'))
                    out.append((obj, joint, set_index, channel, frac_value, frac_slope, start, data))
                    track = archive.pointer(track) if track in archive.relocations else 0
    return out


def real_streams(asset_root):
    report = {'courses': 0, 'tracks': 0, 'keys': 0, 'opcodes': {}, 'formats': {}}
    for name, course in COURSES.items():
        archive = Archive((asset_root / course.archive).read_bytes())
        report['courses'] += 1
        for obj, joint, set_index, channel, fv, fs, start, data in course_tracks(archive):
            keys = F.decode(data, fv, fs)
            again = F.encode(keys, fv, fs)
            assert F.decode(again, fv, fs) == keys, (name, obj, joint, set_index, F.CHANNELS[channel])
            # The original packer sometimes spends a continuation byte on a
            # count the header alone holds (Peach's course, one track); the
            # keys are the same.
            report['identical'] = report.get('identical', 0) + (again == data)
            report['tracks'] += 1
            report['keys'] += len(keys)
            for key in keys:
                report['opcodes'][key.op] = report['opcodes'].get(key.op, 0) + 1
            report['formats'][f'{fv:#x}'] = report['formats'].get(f'{fv:#x}', 0) + 1
    assert report['tracks'] > 300 and report['identical'] >= report['tracks'] - 1, report
    return report


def fox_target(asset_root):
    """Fox's target 199 (object 2, joint 1) moves in x from -20 to -55 and back
    over its 600-frame loop: a one-frame hold then two eased halves."""
    archive = Archive((asset_root / COURSES['fox-targets'].archive).read_bytes())
    tracks = {(o, j, c): (fv, fs, d) for o, j, s, c, fv, fs, _, d in course_tracks(archive) if s == 0}
    fv, fs, data = tracks[(2, 1, F.TRAX)]
    keys = F.decode(data, fv, fs)
    assert keys == [F.Key(F.CON, -20.0, None, 1), F.Key(F.SPL0, -20.0, None, 299),
                    F.Key(F.SPL0, -55.0, None, 300), F.Key(F.SPL0, -20.0, None, 0)], keys
    assert F.sample(keys, 0) == -20.0 and F.sample(keys, 1) == -20.0
    mid = F.sample(keys, 150.5)
    assert abs(mid - (-37.5)) < 1e-6, mid
    assert F.sample(keys, 300) == -55.0 and F.sample(keys, 600) == -20.0
    assert F.sample(keys, 750, end_frame=600) == F.sample(keys, 150)
    return {'keys': [k.to_json() for k in keys], 'mid': mid}


def synthetic():
    points = [(0, 10.0), (60, 40.25), (120, 10.0), (200, -3.5)]
    keys = F.linear_track(points)
    data = F.encode(keys)
    assert F.decode(data, F.FLOAT, F.FLOAT) == keys
    assert len(data) == 1 + 4 * (4 + 1), len(data)   # one pack header, four float keys with one-byte waits
    for frame, value in points:
        assert F.sample(keys, frame) == value, (frame, F.sample(keys, frame))
    assert F.sample(keys, 30) == 25.125 and F.sample(keys, 500) == -3.5 and F.sample(keys, 600, end_frame=200) == 10.0
    smooth = F.smooth_track(points)
    assert F.decode(F.encode(smooth), F.FLOAT, F.FLOAT) == smooth
    assert F.sample(smooth, 30) == 25.125 and 10 < F.sample(smooth, 15) < 25.125
    # Integer formats reject what they cannot hold exactly and pack long runs.
    assert F.representable(-20.0, F.S8 | 1) and not F.representable(0.3, F.S8 | 1) and not F.representable(100.0, F.S8 | 1)
    long = [F.Key(F.CON, float(i), None, 1) for i in range(300)]
    assert F.decode(F.encode(long, F.S16, F.FLOAT), F.S16, F.FLOAT) == long
    for bad in (b'\x07', b'\x01', b'\x01\x00\x00\x00', b'\x11\x00\x00\x00\x00\x80'):
        try:
            F.decode(bad, F.FLOAT, F.FLOAT)
        except ValueError:
            continue
        raise AssertionError(f'malformed stream accepted: {bad!r}')
    return {'bytes': len(data)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--executable', type=Path, help='unused; the gate passes it to every test')
    args = parser.parse_args()
    report = {'synthetic': synthetic()}
    if (args.asset_root / COURSES['fox-targets'].archive).is_file():
        report['real'] = real_streams(args.asset_root)
        report['fox_target'] = fox_target(args.asset_root)
    else:
        report['skipped'] = 'course archives missing'
    report['passed'] = True
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
