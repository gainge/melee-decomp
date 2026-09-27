#!/usr/bin/env python3
"""V2 adds observed primary fighter-joint identities; other V1 gaps remain."""
import argparse
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_joint_bindings_v1 import TICKS, joint_point
from project_reference_v1 import GAPS, Projection, unhex, word

EXTRA = {'joint_points', 'audio_backend_requested', 'binding_control_sha256'}
V2_GAPS = dict(GAPS, inactive_hit_joint='Disabled hitbox joint can be stale or uninitialized; not promoted to a live binding.',
               interpolation_joint='Interpolation joint pointer retained raw; its graph is not captured.',
               part_mapping='Asset part mapping content/binding not captured.')


class JointProjection(Projection):
    def __init__(self, raw):
        require(EXTRA <= set(raw), 'Missing joint projection fields')
        self.joint_points = raw['joint_points']
        super().__init__({k: v for k, v in raw.items() if k not in EXTRA})

    def discover(self):
        super().discover()
        require([p['tick'] for p in self.joint_points] == TICKS, 'Missing joint projection coverage')
        require(len(self.raw['geometry_points']) == len(self.joint_points), 'Geometry/joint coverage differs')
        for point, geometry in zip(self.joint_points, self.raw['geometry_points']):
            joint_point(point, self.raw['samples'][point['tick'] - 1], geometry)
            self.bind(int(point['table_pointer'], 16), 'fighter/parts_table')
            self.bind(int(point['kind_table_pointer'], 16), 'fighter/kind/23/parts_descriptor')
            self.bind(int(point['parts_pointer'], 16), 'player/0/entity/0/parts')
            for node in point['nodes']:
                identity = ('player/0/entity/0/root_joint' if node['pointer'] == point['root_pointer'] else
                            f'player/0/entity/0/part/{node["part_index"]}/joint')
                self.bind(int(node['pointer'], 16), identity)

    def hit_capsules(self, value, path):
        data = unhex(value, 1248)
        refs, gaps = {}, {}
        for base in range(0, 1248, 312):
            if word(data, base) != 0:
                refs[base + 72] = 'dynamic'
            else:
                gaps[base + 72] = 'inactive_hit_joint'
            gaps[base + 308] = 'hit_owner'
            for start in (116, 212):
                for i in range(12):
                    gaps[base + start + 8 * i] = 'hit_victim'
        return self.blob(value, path, 1248, refs=refs, gaps=gaps)

    def joint_record(self, value, path):
        size = value['parts_count'] * 16
        return self.record(value, path, {
            'tick': self.scalar, 'fighter_pointer': self.pointer(), 'root_pointer': self.pointer(),
            'table_pointer': self.pointer(), 'kind_table_pointer': self.pointer(),
            'descriptor': lambda v, p: self.blob(v, p, 12, gaps={0: 'part_mapping', 4: 'part_mapping'}),
            'parts_pointer': self.pointer(), 'parts_count': self.scalar,
            'parts': lambda v, p: self.blob(v, p, size, refs={i: 'dynamic' for i in range(0, size, 16)},
                                           gaps={i + 4: 'interpolation_joint' for i in range(0, size, 16)}),
            'nodes': lambda v, p: [self.record(node, (*p, i), {'part_index': self.scalar, 'pointer': self.pointer(),
                'links_flags': lambda x, q: self.blob(x, q, 16, refs={0: 'dynamic', 4: 'dynamic', 8: 'dynamic'})})
                                  for i, node in enumerate(v)],
            'event_range': self.exclude('packet_range')})

    def run(self):
        result = super().run()
        result['schema'] = 'r21-pointer-neutral-v2'
        result['records']['joint_points'] = [self.joint_record(p, ('joint_points', i)) for i, p in enumerate(self.joint_points)]
        return result


def project(raw):
    view = JointProjection(raw)
    return view.run(), view


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    path = BASE / 'local/gdb-r21' / args.trial / 'result.json'
    result, view = project(json.loads(path.read_text()))
    with args.output.open('x') as stream:
        json.dump({'raw_sha256': digest(path), 'projection': result, 'inventory': view.inventory,
                   'exclusion_reasons': V2_GAPS}, stream, indent=2)
        stream.write('\n')
    print('Preserved V2 partial projection with primary joint bindings')


if __name__ == '__main__':
    main()
