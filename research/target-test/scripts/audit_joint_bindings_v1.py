#!/usr/bin/env python3
"""Audit new joint reads and exact preservation of the accepted route packets."""
import argparse
import hashlib
import json

from audit_css_probe import pointer
from audit_gdb_inputs import BASE, digest, require
from audit_null_audio_v1 import config, validate_audio_log, validate_config
from audit_stable_host_v1 import audit_host
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from build_route_aligned_report_v1 import retained
from project_reference_v1 import SECTIONS, pinned_source, unhex, word

TICKS = [1, *range(85, 181)]
CONTROL_HASH = '677374716af128af1b353afa47585067e36af281a5921c1d93e6bf677eabdc11'


def joint_point(point, row, geometry, events=None):
    """Validate part-table identity, ordered joint topology and active bindings."""
    expected_keys = {'tick', 'fighter_pointer', 'root_pointer', 'table_pointer',
                     'kind_table_pointer', 'descriptor', 'parts_pointer',
                     'parts_count', 'parts', 'nodes', 'event_range'}
    require(set(point) == expected_keys, 'Joint point field inventory mismatch')
    require(point['tick'] == row['scene_after'] == geometry['tick'], 'Joint boundary tick mismatch')
    require(point['fighter_pointer'] == row['gameplay']['fighter_pointer'] == geometry['fighter_pointer'],
            'Joint fighter identity mismatch')
    require(point['root_pointer'] == row['gameplay']['gobj'][80:88], 'Joint root/GObj mismatch')
    descriptor = unhex(point['descriptor'], 12)
    count = point['parts_count']
    require(type(count) is int and 1 <= count <= 140 and word(descriptor, 8) == count, 'Invalid joint count')
    parts = unhex(point['parts'], 16 * count)
    for key, size in [('table_pointer', 128), ('kind_table_pointer', 12),
                      ('parts_pointer', 16 * count), ('fighter_pointer', 9196)]:
        pointer(point[key], size)
    expected_nodes = [(i, parts[16 * i:16 * i + 4].hex()) for i in range(count)
                      if word(parts, 16 * i) != 0]
    nodes = point['nodes']
    require(all(set(n) == {'part_index', 'pointer', 'links_flags'} for n in nodes), 'Node field inventory mismatch')
    require([(n['part_index'], n['pointer']) for n in nodes] == expected_nodes, 'Part/node correspondence mismatch')
    node_map = {n['pointer']: n for n in nodes}
    require(len(node_map) == len(nodes), 'Duplicate main joint')
    require(point['root_pointer'] in node_map, 'Unresolved root joint')
    for n in nodes:
        pointer(n['pointer'], 136)
        links = unhex(n['links_flags'], 16)
        require(word(links, 12) & 4096 == 0, 'Instance joint traversal requires a new contract')
        for offset in (0, 4, 8):
            ref = links[offset:offset + 4].hex()
            require(ref == '00000000' or ref in node_map, 'Unresolved joint link')
    visited, traversal = set(), []

    def visit(address, parent):
        while address != '00000000':
            require(address not in visited, 'Joint traversal cycle/alias')
            visited.add(address)
            node = node_map[address]
            links = unhex(node['links_flags'], 16)
            require(links[4:8].hex() == parent, 'Joint parent backlink mismatch')
            traversal.append(node['part_index'])
            visit(links[8:12].hex(), address)
            address = links[:4].hex()

    root_links = unhex(node_map[point['root_pointer']]['links_flags'], 16)
    require(word(root_links, 0) == word(root_links, 4) == 0, 'Unexpected root sibling/parent')
    visit(point['root_pointer'], '00000000')
    require(traversal == [i for i, _ in expected_nodes], 'Part table differs from complete joint traversal')
    requests = [('m804d6544,4', point['table_pointer']),
                ('m' + format(int(point['table_pointer'], 16) + 23 * 4, 'x') + ',4', point['kind_table_pointer']),
                ('m' + point['kind_table_pointer'] + ',c', point['descriptor']),
                ('m' + format(int(point['fighter_pointer'], 16) + 1512, 'x') + ',4', point['parts_pointer']),
                ('m' + point['parts_pointer'] + ',' + format(16 * count, 'x'), point['parts'])]
    requests += [('m' + format(int(n['pointer'], 16) + 8, 'x') + ',10', n['links_flags']) for n in nodes]
    if events is not None:
        lo, hi = point['event_range']
        require(pairs(events[lo:hi]) == requests, 'Joint packet/metadata mismatch')
        require(lo == geometry['event_range'][1], 'Joint reads not immediately after completed geometry')
    capsules = unhex(geometry['fighter_hit_capsules'], 1248)
    bindings = []
    for index in range(4):
        capsule = capsules[312 * index:312 * (index + 1)]
        state = word(capsule, 0)
        require(state in (0, 1, 2, 3), 'Unsupported hit capsule state')
        if state:
            joint = capsule[72:76].hex()
            require(joint in node_map, 'Unresolved active hitbox joint')
            bindings.append({'tick': point['tick'], 'hitbox': index, 'state': state,
                             'part_index': node_map[joint]['part_index']})
    return {'parts_count': count, 'nonnull_main_joints': len(nodes), 'active_bindings': bindings}


def remove_read_ranges(events, points):
    ranges = [p['event_range'] for p in points]
    require(all(type(lo) is int and type(hi) is int and 0 <= lo < hi <= len(events) and
                lo % 2 == hi % 2 == 0 for lo, hi in ranges), 'Invalid joint read ranges')
    require(all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:])), 'Overlapping/reordered joint ranges')
    result, cursor = [], 0
    for lo, hi in ranges:
        require(all(q.startswith('m') for q, _ in pairs(events[lo:hi])), 'Non-read command in new range')
        result.extend(events[cursor:lo])
        cursor = hi
    result.extend(events[cursor:])
    return result


def audit(path):
    result = json.loads((path / 'result.json').read_text())
    events = json.loads((path / 'rsp-events.json').read_text())
    pairs(events)
    require(result['runner_version'] == 'joint-bindings-v1' and
            result['status'] == 'route_terminal_export_observed', 'Incomplete binding route')
    host = audit_host(path, result)
    require(digest(path / 'executed-runner.ps1') == digest(BASE / 'scripts/run_gdb_joint_bindings_v1.ps1'),
            'Executed binding runner differs from this version')
    control_path = BASE / 'local/gdb-r21/route-aligned-03'
    require(digest(control_path / 'result.json') == result['binding_control_sha256'] == CONTROL_HASH,
            'Accepted binding control changed')
    report = json.loads((BASE / 'experiments/route-aligned-validation-v1.json').read_text())
    require(digest(control_path / 'rsp-events.json') == report['evidence_sha256'][str((control_path / 'rsp-events.json').relative_to(BASE))],
            'Accepted packet stream changed')
    control = json.loads((control_path / 'result.json').read_text())
    require(first_difference(retained(control), retained(result)) is None, 'Retained route fields differ')
    require(len(result['samples']) == 446 and result['outcome_hex'] == control['outcome_hex'], 'Wrong route extent/outcome')
    for key in ('movie_sha256', 'recipe_sha256', 'alignment_recipe_sha256'):
        require(result[key] == control[key], 'Fixture identity differs: ' + key)
    for name, key in [('input.dtm', 'movie_sha256'), ('route-recipe.json', 'recipe_sha256'),
                      ('alignment-recipe.json', 'alignment_recipe_sha256')]:
        require(digest(path / name) == result[key], 'Local fixture changed: ' + name)
    validate_config(config(path / 'initial-config/Dolphin.ini'), config(control_path / 'initial-config/Dolphin.ini'),
                    path.name, control_path.name)
    require((path / 'initial-config/GCPadNew.ini').read_bytes() ==
            (control_path / 'initial-config/GCPadNew.ini').read_bytes(), 'Controller configuration changed')
    final = config(path / 'User/Config/Dolphin.ini')
    baseline_final = config(control_path / 'User/Config/Dolphin.ini')
    require(final.get('DSP', 'Backend') == result['audio_backend_requested'] == 'No Audio Output', 'Wrong silent backend')
    require(final.getboolean('Core', 'DSPHLE') == baseline_final.getboolean('Core', 'DSPHLE'), 'DSPHLE changed')
    for key in ('DSPThread', 'EnableJIT'):
        require(final.get('DSP', key, fallback=None) == baseline_final.get('DSP', key, fallback=None), 'DSP setting changed')
    validate_audio_log((path / 'User/Logs/dolphin.log').read_text())
    require([p['tick'] for p in result['joint_points']] == TICKS, 'Missing joint boundary coverage')
    summaries = [joint_point(point, result['samples'][point['tick'] - 1], geometry, events)
                 for point, geometry in zip(result['joint_points'], result['geometry_points'])]
    stripped = remove_read_ranges(events, result['joint_points'])
    baseline_events = json.loads((control_path / 'rsp-events.json').read_text())
    require(first_difference(pairs(baseline_events), pairs(stripped)) is None, 'Old packet stream differs after removing new reads')
    # Check every retained packet association after the insertion offsets are removed.
    ranges = [p['event_range'] for p in result['joint_points']]

    def shifted(value):
        if isinstance(value, dict):
            return {k: ([n - sum(hi - lo for lo, hi in ranges if hi <= n) for n in v]
                        if k in ('event_range', 'row_event_range') else shifted(v)) for k, v in value.items()}
        if isinstance(value, list):
            return [shifted(x) for x in value]
        return value

    require(first_difference({k: control[k] for k in SECTIONS}, shifted({k: result[k] for k in SECTIONS})) is None,
            'Retained packet range association differs')
    contract = json.loads((BASE / 'experiments/joint-bindings-contract-v1.json').read_text())
    for rel, sha in contract['pinned_source_sha256'].items():
        require(hashlib.sha256(pinned_source(rel)).hexdigest() == sha, 'Pinned joint source changed')
    return result, {'status': 'bounded_joint_bindings_full_route_audited', 'host': host,
                    'rows': 446, 'joint_snapshots': len(summaries),
                    'part_counts': sorted({x['parts_count'] for x in summaries}),
                    'main_joint_counts': sorted({x['nonnull_main_joints'] for x in summaries}),
                    'active_bindings': [b for x in summaries for b in x['active_bindings']],
                    'retained_field_difference': None, 'old_packet_stream_difference': None,
                    'new_memory_read_pairs': (len(events) - len(stripped)) // 2,
                    'outcome': 6, 'completed_outcome_tick': 447, 'exported_match_frame': 322,
                    'scope': 'Joint reads plus Null host output/logging are a combined intervention. Full original retained stream matches; this is not uninstrumented or full-state parity.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial')
    args = parser.parse_args()
    _, summary = audit(BASE / 'local/gdb-r21' / args.trial)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
