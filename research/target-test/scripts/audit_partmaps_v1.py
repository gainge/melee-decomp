"""Audit every new read and exact recovery of the frozen invocation control."""
import hashlib
import json
import struct

from audit_gdb_inputs import BASE, digest, require
from audit_invocation_v1 import EXTRA as INV_EXTRA
from audit_item_lifetimes_v1 import EXTRA as LIFE_EXTRA, shifted, strip_ranges
from audit_joint_bindings_v1 import TICKS
from audit_null_audio_v1 import config, validate_audio_log
from audit_scheduler_v1 import EXTRA as SCHED_EXTRA
from audit_stable_host_v1 import audit_host
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from partmaps_asset_v1 import load_asset
from partmaps_model_v1 import check_point
from project_reference_v1 import SECTIONS, pinned_source


COMMON = (*SECTIONS, 'joint_points', *sorted(LIFE_EXTRA), *sorted(SCHED_EXTRA), *sorted(INV_EXTRA))


def point_packets(point, joint, stream, asset):
    out = check_point(point, joint, asset)
    requests = [('m'+format(int(point['fighter_pointer'], 16)+2220, 'x')+',4', point['anim_root_pointer']),
                ('m'+point['joint_to_part_pointer']+',2e', point['joint_to_part']),
                ('m'+point['part_to_joint_pointer']+',36', point['part_to_joint_prefix'])]
    requests += [('m'+format(int(n['pointer'], 16)+8, 'x')+',10', n['links_flags']) for n in point['nodes']]
    lo, hi = point['event_range']
    require(lo == joint['event_range'][1], 'Part-map reads do not follow old joint reads')
    require(lo % 2 == hi % 2 == 0 and hi-lo == len(requests)*2, 'Part-map read range differs')
    require(stream[lo//2:hi//2] == requests, 'Part-map packet/metadata mismatch')
    return out


def audit(path):
    raw = json.loads((path/'result.json').read_text())
    events = json.loads((path/'rsp-events.json').read_text())
    stream = pairs(events)
    require(raw['runner_version'] == 'partmaps-v1' and raw['status'] == 'route_terminal_export_observed',
            'Incomplete part-map route')
    require(digest(path/'executed-runner.ps1') == digest(BASE/'scripts/run_gdb_partmaps_v1.ps1'),
            'Executed part-map runner differs')
    host = audit_host(path, raw)
    parent = json.loads((BASE/'experiments/invocation-validation-v1.json').read_text())
    control_path = BASE/'local/gdb-r21/invocation-01'
    for name in ('result.json', 'rsp-events.json'):
        rel = str((control_path/name).relative_to(BASE))
        require(digest(control_path/name) == parent['evidence_sha256'][rel], 'Accepted invocation control changed')
    old = json.loads((control_path/'result.json').read_text())
    require(set(raw) == set(old) | {'partmap_points'}, 'New capture field inventory differs')
    for key in ('cpu_core', 'cpu_thread', 'fixed_rtc', 'connected_requested', 'advance_mode',
                'stable_executable', 'movie_sha256', 'recipe_sha256', 'alignment_recipe_sha256',
                'binding_control_sha256', 'audio_backend_requested'):
        require(raw[key] == old[key], 'Part-map fixture identity differs: '+key)
    for name in ('Dolphin.ini', 'Logger.ini', 'GCPadNew.ini'):
        require((path/'initial-config'/name).read_text().replace(path.name, 'TRIAL') ==
                (control_path/'initial-config'/name).read_text().replace(control_path.name, 'TRIAL'),
                'Initial part-map configuration differs')
    for name, key in [('input.dtm', 'movie_sha256'), ('route-recipe.json', 'recipe_sha256'),
                      ('alignment-recipe.json', 'alignment_recipe_sha256')]:
        require(digest(path/name) == raw[key], 'Part-map fixture file changed')
    final, previous = config(path/'User/Config/Dolphin.ini'), config(control_path/'User/Config/Dolphin.ini')
    for section, key in [('DSP', 'Backend'), ('DSP', 'DSPThread'), ('DSP', 'EnableJIT'), ('Core', 'DSPHLE')]:
        require(final.get(section, key, fallback=None) == previous.get(section, key, fallback=None), 'DSP setting differs')
    validate_audio_log((path/'User/Logs/dolphin.log').read_text())
    contract = json.loads((BASE/'experiments/partmaps-contract-v1.json').read_text())
    for rel, sha in contract['pinned_source_sha256'].items():
        require(hashlib.sha256(pinned_source(rel)).hexdigest() == sha, 'Pinned part-map source differs')
    dol = BASE.parents[1]/'orig/GALE01/sys/main.dol'
    binary = dol.read_bytes()
    require(hashlib.sha1(binary).hexdigest() == contract['original_dol_sha1'], 'Original DOL differs')
    sections = zip(struct.unpack('>18I', binary[:72]), struct.unpack('>18I', binary[72:144]),
                   struct.unpack('>18I', binary[144:216]))
    sections = list(sections)
    for pc, expected in contract['instructions'].items():
        address = int(pc, 16)
        require([binary[o+address-b:o+address-b+4].hex() for o, b, n in sections
                 if b <= address <= b+n-4] == [expected], 'Part-map initialization instruction differs')
    asset = load_asset()
    require(asset == contract['asset_slices'], 'Part-map asset contract differs')
    require([p['tick'] for p in raw['partmap_points']] == [p['tick'] for p in raw['joint_points']] == TICKS,
            'Part-map snapshot coverage differs')
    summaries = [point_packets(p, j, stream, asset) for p, j in zip(raw['partmap_points'], raw['joint_points'])]
    ranges = [p['event_range'] for p in raw['partmap_points']]
    stripped = strip_ranges(events, ranges)
    require(first_difference(pairs(json.loads((control_path/'rsp-events.json').read_text())), pairs(stripped)) is None,
            'Old invocation packet stream differs')
    require(first_difference({k: old[k] for k in COMMON}, shifted({k: raw[k] for k in COMMON}, ranges)) is None,
            'Old invocation fields/packet associations differ')
    before = json.loads((path/'firewall-before.json').read_text())
    after = json.loads((path/'firewall-after.json').read_text())
    require(all(before[k] == after[k] for k in ('profiles', 'rules', 'mutations_performed')), 'Firewall snapshot differs')
    return raw, {'status': 'bounded_partmaps_and_interpolation_read_audit_pass', 'host': host,
                 'snapshot_count': len(summaries), 'nodes_per_snapshot': 46,
                 'added_rsp_pairs': (len(events)-len(stripped))//2,
                 'old_rsp_difference': None, 'old_fields_difference': None,
                 'archive_bases': sorted({p['archive_base'] for p in summaries}),
                 'paired_ticks': len(raw['samples'])}
