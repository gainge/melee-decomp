#!/usr/bin/env python3
"""V6 adds the binary-proven flag bit of active primary fighter hitboxes."""
import argparse
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from hit_flag_v1 import flag, verify_binary
from project_reference_v1 import unhex, word
from project_reference_v5 import InvocationProjection, V5_GAPS

V6_GAPS = dict(V5_GAPS,
    inactive_primary_hit_flag='Disabled primary hitbox flag lacks active-use qualification; whole word remains raw-only.',
    primary_hit_flag_residual='Only word mask 80000000 is typed; the other 31 bits remain raw-only.')


class HitFlagProjection(InvocationProjection):
    def __init__(self, raw):
        self.flag_fields = []
        self._flag_note = None
        super().__init__(raw)

    def note(self, path, disposition):
        if self._flag_note is not None and path == self._flag_note[0]:
            active = self._flag_note[1]
            disposition = dict(disposition,
                               typed_bit_masks={str(o): '80000000' for o in active},
                               excluded_bit_masks={str(o): '7fffffff' for o in active})
        super().note(path, disposition)

    def blob(self, value, path, size, refs=None, gaps=None):
        offsets = [o for o, reason in (gaps or {}).items() if reason == 'hit_owner']
        if not offsets:
            return super().blob(value, path, size, refs, gaps)
        data = unhex(value, size)
        if size == 1248:
            require(path[0] == 'geometry_points' and path[-1] == 'fighter_hit_capsules' and
                    offsets == [308, 620, 932, 1244], 'Unknown full hitbox containing field')
        else:
            require(size == 312 and path[0] == 'lifecycle_points' and
                    path[-1] in ('capsule_before', 'capsule_after', 'copy_source') and offsets == [308],
                    'Unknown single hitbox containing field')
            p = self.lifecycle_raw['lifecycle_points'][path[1]]
            require(p['hitbox_index'] is not None, 'Unrelated capsule cannot use primary flag variant')
            if path[-1] == 'copy_source':
                fp = int(self.raw['samples'][153]['gameplay']['fighter_pointer'], 16)
                delta = int(p['registers']['3'], 16)-fp-2324
                require(0 <= delta < 1248 and delta % 312 == 0, 'Copy flag source is not primary fighter')
        active = [o for o in offsets if word(data, o-308) != 0]
        changed = dict(gaps)
        for o in offsets:
            changed[o] = 'primary_hit_flag_residual' if o in active else 'inactive_primary_hit_flag'
        start = len(self.exclusions)
        self._flag_note = (path, active)
        try:
            out = super().blob(value, path, size, refs, changed)
        finally:
            self._flag_note = None
        for segment in out:
            off = segment['offset']
            if off in active:
                segment.update(field='hit_grabbed_victim_only', value=flag(data[off:off+4].hex()),
                               included_mask='80000000', excluded_mask='7fffffff')
                self.flag_fields.append({'path': list(path), 'byte_offset': off,
                                         'value': segment['value'], 'raw_word': data[off:off+4].hex()})
        for exclusion in self.exclusions[start:]:
            if exclusion['offset'] in active:
                exclusion['excluded_mask'] = '7fffffff'
        return out

    def run(self):
        out = super().run()
        out['schema'] = 'r21-pointer-neutral-v6'
        return out


def project(raw):
    view = HitFlagProjection(raw)
    return view.run(), view


def as_v5(value):
    """Remove only the new flag disposition to recover the frozen V5 format."""
    if isinstance(value, list):
        return [as_v5(x) for x in value]
    if isinstance(value, dict):
        if value.get('excluded') in ('inactive_primary_hit_flag', 'primary_hit_flag_residual'):
            return {'offset': value['offset'], 'excluded': 'hit_owner', 'bytes': 4}
        return {k: ('r21-pointer-neutral-v5' if k == 'schema' else as_v5(v)) for k, v in value.items()}
    return value


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('trial');p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    verify_binary()
    path = BASE/'local/gdb-r21'/a.trial/'result.json'
    out, view = project(json.loads(path.read_text()))
    with a.output.open('x') as f:
        json.dump({'raw_sha256': digest(path), 'projection': out, 'inventory': view.inventory,
                   'flag_fields': view.flag_fields, 'exclusion_reasons': V6_GAPS}, f, indent=2)
        f.write('\n')


if __name__ == '__main__':
    main()
