#!/usr/bin/env python3
"""Inspect course archive counts and semantic slots, without exporting coordinates.

Serialized layouts: melee/mp/types.h MapCollData, MapLine, MapJoint;
melee/gr/types.h UnkStageDat; ground.c Ground_801C34AC mapping entries.
This is bounded static decoding, not joint evaluation or runtime validation.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
from inspect_assets import parse_dat

REPO = Path(__file__).resolve().parents[3]

def inspect(data):
    archive = parse_dat(data)
    body = memoryview(data)[32:32 + archive['data_size']]
    roots = {x['name']: x['data_offset'] for x in archive['public_symbols']}
    def unpack(fmt, off):
        size = struct.calcsize('>' + fmt)
        if off < 0 or off + size > len(body):
            raise ValueError('structure outside DAT body')
        return struct.unpack_from('>' + fmt, body, off)
    def array(off, count, stride):
        if count < 0 or off < 0 or off + count * stride > len(body):
            raise ValueError('array outside DAT body')
        return range(count)
    if not {'map_head', 'coll_data'} <= roots.keys():
        raise ValueError('required course root missing')
    col = roots['coll_data']
    vertices, nv, lines, nl = unpack('IiIi', col)
    joints, nj = unpack('Ii', col + 36)
    for i in array(vertices, nv, 8):
        if not all(math.isfinite(x) for x in unpack('2f', vertices + 8 * i)):
            raise ValueError('non-finite collision vertex')
    for i in array(lines, nl, 16):
        v0, v1, *links = unpack('2H4h', lines + 16 * i)
        if v0 >= nv or v1 >= nv or any(x < -1 or x >= nl for x in links):
            raise ValueError('invalid collision line reference')
    names = ['floor', 'ceiling', 'right_wall', 'left_wall', 'dynamic']
    def ranges(off):
        result = {}
        for i, name in enumerate(names):
            start, count = unpack('2h', off + i * 4)
            if count < 0 or (count and (start < 0 or start + count > nl)):
                raise ValueError('invalid collision line range')
            result[name] = {'start': start, 'count': count}
        return result
    sections = ranges(col + 16)
    joint_sections = []
    for i in array(joints, nj, 40):
        off = joints + i * 40
        joint_sections.append(ranges(off))
        if not all(math.isfinite(x) for x in unpack('4f', off + 20)):
            raise ValueError('non-finite collision joint bounds')
        start, count = unpack('2h', off + 36)
        if count < 0 or (count and (start < 0 or start + count > nv)):
            raise ValueError('invalid collision joint vertex range')
    mapping, nm, objects, no = unpack('IiIi', roots['map_head'])
    semantic_slots = []
    for i in array(mapping, nm, 12):
        root, pairs, np = unpack('IIi', mapping + i * 12)
        unpack('I', root)
        for j in array(pairs, np, 4):
            traversal, semantic = unpack('2h', pairs + 4 * j)
            if traversal < 0 or semantic < 0 or semantic >= 0x104:
                raise ValueError('unexpected semantic joint mapping')
            semantic_slots.append(semantic)
    object_summary = []
    for i in array(objects, no, 52):
        root, anim, matanim, shapeanim = unpack('4I', objects + 52 * i)
        for off in [root, anim, matanim, shapeanim]:
            if off:
                unpack('I', off)
        object_summary.append({'map_id': i, 'joint_root_present': bool(root),
                               'joint_animation_table_present': bool(anim),
                               'material_animation_table_present': bool(matanim),
                               'shape_animation_table_present': bool(shapeanim)})
    slots = set(semantic_slots)
    return {'public_symbols': sorted(roots), 'relocation_count': archive['relocation_count'],
            'external_symbol_count': len(archive['external_symbols']),
            'collision': {'vertices': nv, 'lines': nl, 'joints': nj,
                          'line_sections': sections, 'joint_line_sections': joint_sections},
            'map_objects': object_summary, 'semantic_mapping_entries': nm,
            'semantic_mapping_pair_count': len(semantic_slots),
            'target_slots_present': sorted(slots.intersection(range(199, 220))),
            'flipper_slots_present': sorted(slots.intersection(range(252, 260))),
            'spawn_slots_present': sorted(slots.intersection(range(4))),
            'camera_death_slots_present': sorted(slots.intersection(range(148, 153))),
            'validation': 'bounds_finite_values_and_collision_references_checked',
            'limits': 'Semantic slots are declared mappings; tree resolution, live object creation, animation evaluation and collision refresh not executed.'}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    manifest = json.loads((REPO / 'research/target-test/manifests/courses.json').read_text())
    rows = []
    for course in manifest['courses']:
        path = args.root / 'files' / course['archive']
        row = {'archive': course['archive'], 'selected_character': course['selected_character'],
               'stage_id': course['stage_id'],
               'normal_css_selectable': course['normal_css_selectable'],
               'reachability': course['reachability']}
        try:
            data = path.read_bytes()
            row.update({'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data),
                        'inspection': inspect(data), 'status': 'decoded'})
        except (OSError, ValueError) as exc:
            row.update({'status': 'error', 'error': str(exc)})
        rows.append(row)
    report = {'schema_version': 1, 'source_revision': manifest['source_revision'],
              'evidence_status': 'actual_asset_static_decode_no_runtime_comparison',
              'layouts': ['src/melee/mp/types.h:MapCollData,MapLine,MapJoint',
                          'src/melee/gr/types.h:UnkStageDat,UnkStageDat_x8_t',
                          'src/melee/gr/ground.c:Ground_801C34AC'], 'courses': rows}
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    passed = sum(r['status'] == 'decoded' for r in rows)
    print(f'{passed}/26 course archives decoded; output: {args.output}')
    return 0 if passed == 26 else 1

if __name__ == '__main__':
    raise SystemExit(main())
