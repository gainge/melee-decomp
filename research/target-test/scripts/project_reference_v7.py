"""V7 adds source/asset-bound part maps and observed interpolation joint graphs."""
from audit_gdb_inputs import require
from audit_joint_bindings_v1 import TICKS
from partmaps_asset_v1 import load_asset
from partmaps_model_v1 import check_point
from project_reference_v6 import HitFlagProjection, V6_GAPS

V7_GAPS = dict(V6_GAPS)


class PartMapProjection(HitFlagProjection):
    def __init__(self, raw):
        self.partmap_points = raw['partmap_points']
        self.asset = load_asset()
        self.interpolation_addresses = {}
        super().__init__({k: v for k, v in raw.items() if k != 'partmap_points'})

    def discover(self):
        super().discover()
        require([p['tick'] for p in self.partmap_points] == TICKS, 'Part-map projection coverage differs')
        for p, joint in zip(self.partmap_points, self.joint_points):
            check_point(p, joint, self.asset)
            for field, offset in [('joint_to_part_pointer', 'joint_to_part_offset'),
                                  ('part_to_joint_pointer', 'part_to_joint_offset')]:
                self.bind(int(p[field], 16), f'asset/{self.asset["sha256"]}/body/{self.asset[offset]:x}')
            for node in p['nodes']:
                identity = f'player/0/entity/0/part/{node["part_index"]}/interpolation_joint'
                address = int(node['pointer'], 16)
                self.bind(address, identity)
                self.interpolation_addresses[node['part_index']] = address

    def joint_record(self, value, path):
        size = value['parts_count']*16
        return self.record(value, path, {
            'tick': self.scalar, 'fighter_pointer': self.pointer(), 'root_pointer': self.pointer(),
            'table_pointer': self.pointer(), 'kind_table_pointer': self.pointer(),
            'descriptor': lambda v, p: self.blob(v, p, 12, refs={0: 'dynamic', 4: 'dynamic'}),
            'parts_pointer': self.pointer(), 'parts_count': self.scalar,
            'parts': lambda v, p: self.blob(v, p, size, refs={i+o: 'dynamic' for i in range(0, size, 16) for o in (0, 4)}),
            'nodes': lambda v, p: [self.record(n, (*p, i), {'part_index': self.scalar, 'pointer': self.pointer(),
                'links_flags': lambda x, q: self.blob(x, q, 16, refs={0: 'dynamic', 4: 'dynamic', 8: 'dynamic'})}) for i, n in enumerate(v)],
            'event_range': self.exclude('packet_range')})

    def partmap_record(self, value, path):
        return self.record(value, path, {
            'tick': self.scalar, 'fighter_pointer': self.pointer(), 'anim_root_pointer': self.pointer(),
            'joint_to_part_pointer': self.pointer(), 'part_to_joint_pointer': self.pointer(),
            'joint_to_part': self.bits(46), 'part_to_joint_prefix': self.bits(54),
            'nodes': lambda v, p: [self.record(n, (*p, i), {'part_index': self.scalar, 'pointer': self.pointer(),
                'links_flags': lambda x, q: self.blob(x, q, 16, refs={0: 'dynamic', 4: 'dynamic', 8: 'dynamic'})}) for i, n in enumerate(v)],
            'event_range': self.exclude('packet_range')})

    def run(self):
        out = super().run()
        out['schema'] = 'r21-pointer-neutral-v7'
        out['records']['partmap_points'] = [self.partmap_record(p, ('partmap_points', i)) for i, p in enumerate(self.partmap_points)]
        out['partmap_asset'] = self.asset
        return out


def project(raw):
    view = PartMapProjection(raw)
    return view.run(), view


def as_v6(value):
    import copy
    out = copy.deepcopy(value)
    out['schema'] = 'r21-pointer-neutral-v6'
    del out['records']['partmap_points'];del out['partmap_asset']
    for p in out['records']['joint_points']:
        p['descriptor'][:2] = [{'offset': i, 'excluded': 'part_mapping', 'bytes': 4} for i in (0, 4)]
        for segment in p['parts']:
            if segment['offset'] % 16 == 4:
                offset = segment['offset'];segment.clear()
                segment.update(offset=offset, excluded='interpolation_joint', bytes=4)
    return out
