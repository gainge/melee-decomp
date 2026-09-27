#!/usr/bin/env python3
"""Freeze selected phase evidence after packet, order, observer and repeat audits."""
import argparse
import copy
import json
from pathlib import Path
from audit_gdb_inputs import BASE, digest, require
from audit_gameplay_phases_v1 import audit, point, COMMON
from audit_terminal_v1 import pairs
from gameplay_phase_order_v1 import audit_order
from gameplay_phase_view_v1 import LIMITS, state_view, view
from project_reference_v7 import project

NAMES = ['gameplay-phases-01', 'gameplay-phases-02']
EXTRA = ('phase_points', 'phase_control_ranges', 'phase_ticks')


def prior():
    path = BASE/'experiments/reference-traces-v16.json'
    index = json.loads(path.read_text()); count = 0
    evidence = {str(path.relative_to(BASE)): digest(path)}
    for entry in index['reports']:
        path = BASE/entry['path']
        require(digest(path) == entry['sha256'], 'Prior report changed: '+entry['path'])
        evidence[entry['path']] = entry['sha256']
        for rel, sha in json.loads(path.read_text()).get('evidence_sha256', {}).items():
            require(digest(BASE/rel) == sha, 'Prior evidence changed: '+rel); count += 1
    require(count == index['evidence_map_entries_verified'], 'Prior evidence count differs')
    return evidence, dict(reports=len(index['reports']), overlapping_evidence_entries=count)


def runner_delta():
    first = (BASE/'scripts/run_gdb_gameplay_phases_v1.ps1').read_text()
    second = (BASE/'scripts/run_gdb_gameplay_phases_v2.ps1').read_text()
    expected = first.replace("$Trial = 'gameplay-phases-01'", "$Trial = 'gameplay-phases-02'", 1)
    expected = expected.replace("$result.runner_version='gameplay-phases-v1'", "$result.runner_version='gameplay-phases-v2'", 1)
    expected = expected.replace('[ValidateRange(30,900)][int]$MaxSeconds = 600', '[ValidateRange(30,1800)][int]$MaxSeconds = 1200', 1)
    require(second == expected, 'v2 changes more than trial/version/host timeout')
    return 'Only default trial, version label and host timeout default/range differ; capture logic is identical.'


def launcher(name, raw, evidence):
    path = BASE/'local/dolphin-launcher'/name
    request = json.loads((path/'request.json').read_text(encoding='utf-8-sig'))
    completion = json.loads((path/'completion.json').read_text(encoding='utf-8-sig'))
    require(request['probe'] == raw['runner_version'] and request['runner_sha256'] == raw['script_sha256'], 'Launcher runner differs')
    expected = dict(Trial=name, Count=500, Connected=True, FixedRTC=True, CPUCore=1, AdvanceMode='Continue', PauseMs=raw['pause_ms'], MovieName='pichu-route-aligned-v1.dtm', MaxSeconds=900 if name == NAMES[0] else 1200, StopWaitSeconds=120)
    require(request['parameters'] == expected and completion['exit_code'] == 0 and completion['error'] is None, 'Launcher parameters/completion differ')
    for filename, key in [('r21-launch.ps1', 'launcher_sha256'), ('r21_launcher_support.ps1', 'support_sha256'), ('r21-launch-probes.json', 'registry_sha256'), ('selected-runner.ps1', 'runner_sha256')]:
        require(digest(path/filename) == request[key], 'Launcher archive hash differs: '+filename)
    for p in path.iterdir():
        if p.is_file(): evidence[str(p.relative_to(BASE))] = digest(p)
    return dict(request=request, completion=completion)


def relocate_primary_joints(state):
    s = copy.deepcopy(state)
    mapping = {n['pointer']: format(int(n['pointer'], 16)+0x100000, '08x') for n in s['joint_data']}
    for n in s['joint_data']: n['pointer'] = mapping[n['pointer']]
    h = bytearray.fromhex(s['fighter_ranges']['hurt'])
    for i in range(h[2]): h[36+76*i:40+76*i] = bytes.fromhex(mapping[h[36+76*i:40+76*i].hex()])
    s['fighter_ranges']['hurt'] = h.hex()
    c = bytearray.fromhex(s['fighter_ranges']['collision'])
    for off in range(264, 292, 4): c[off:off+4] = bytes.fromhex(mapping[c[off:off+4].hex()])
    s['fighter_ranges']['collision'] = c.hex()
    return s


def controls(raw, stream):
    results = []
    def reject(label, fn):
        try: fn()
        except ValueError as e: results.append(dict(case=label, result='rejected', reason=str(e)))
        else: raise ValueError('Corruption escaped: '+label)
    first = next(p for p in raw['phase_points'] if p['state'] is not None)
    for label in ('collision_byte', 'stored_joint_matrix', 'rng_header', 'packet_association'):
        p = copy.deepcopy(first)
        if label == 'collision_byte':
            b = bytearray.fromhex(p['state']['fighter_ranges']['collision']); b[100] ^= 1
            p['state']['fighter_ranges']['collision'] = b.hex()
        elif label == 'stored_joint_matrix':
            b = bytearray.fromhex(p['state']['joint_data'][0]['data']); b[68] ^= 1
            p['state']['joint_data'][0]['data'] = b.hex()
        elif label == 'rng_header': p['rng'] = format(int(p['rng'], 16)^1, '08x')
        else: p['event_range'][0] += 2
        reject(label, lambda: point(p, stream))
    for label in ('missing_after_scene', 'missing_occupied_priority_state', 'reordered_priority', 'invented_dispatch_history'):
        changed = copy.deepcopy(raw)
        if label == 'missing_after_scene':
            changed['phase_points'].remove(next(p for p in changed['phase_points'] if p['kind'] == 'after_scene'))
        elif label == 'missing_occupied_priority_state':
            next(p for p in changed['phase_points'] if p['kind'] == 'priority_end' and p['state'] is not None)['state'] = None
        elif label == 'reordered_priority':
            next(p for p in changed['phase_points'] if p['kind'] == 'priority_begin')['priority'] += 1
        else: changed['phase_points'][0]['scene_dispatched'] = True
        reject(label, lambda: audit_order(changed))
    s = copy.deepcopy(first['state']); original = state_view(s)
    for label in ('unknown_hurt_joint', 'unqualified_ecb_variant', 'wrong_collision_owner'):
        changed = copy.deepcopy(s)
        key = 'hurt' if label == 'unknown_hurt_joint' else 'collision'
        b = bytearray.fromhex(changed['fighter_ranges'][key])
        off = {'unknown_hurt_joint': 36, 'unqualified_ecb_variant': 260, 'wrong_collision_owner': 0}[label]
        b[off:off+4] = bytes.fromhex('00000002' if label == 'unqualified_ecb_variant' else '80001000')
        changed['fighter_ranges'][key] = b.hex()
        reject(label, lambda: state_view(changed))
    relocated = relocate_primary_joints(s)
    require(state_view(relocated) == original and relocated != s, 'Synthetic primary-joint relocation changed values')
    results.append(dict(case='primary_joint_reference_relocation', result='partial_view_equal_raw_difference_preserved', scope='Synthetic primary-joint/hurt/ECB references only; not whole-guest relocation.'))
    b = bytearray.fromhex(s['joint_data'][0]['data']); b[68] ^= 1; s['joint_data'][0]['data'] = b.hex()
    require(state_view(s) != original, 'Changed stored matrix disappeared from partial view')
    results.append(dict(case='stored_matrix_value', result='partial_value_difference_preserved'))
    s = copy.deepcopy(first['state'])
    b = bytearray.fromhex(s['joint_data'][0]['data']); b[0] ^= 1; s['joint_data'][0]['data'] = b.hex()
    require(state_view(s) == original and s != first['state'], 'Excluded joint header raw difference lost')
    results.append(dict(case='excluded_joint_header', result='raw_difference_preserved_partial_view_equal'))
    s = copy.deepcopy(first['state']); mapping = {n['pointer']: format(int(n['pointer'], 16)+0x100000, '08x') for n in s['stage_joints']}
    for n in s['stage_joints']: n['pointer'] = mapping[n['pointer']]
    for item in s['geometry']['items']:
        if 'target_joint' in item: item['target_joint'] = mapping[item['target_joint']]
    require(state_view(s) == original and s != first['state'], 'Synthetic stage reference relocation changed values')
    results.append(dict(case='stage_reference_relocation', result='partial_view_equal_raw_difference_preserved', scope='Synthetic stage-slot and target references only; not whole-guest relocation.'))
    return results


def observations(raw):
    rows = []; previous = None
    for p in raw['phase_points']:
        if p['state'] is None: continue
        s = p['state']; v = state_view(s)
        prior = previous if previous and previous['tick'] == p['tick'] else None
        rows.append(dict(tick=p['tick'], phase=p['kind'], priority=p.get('priority', -1), targets=int(s['gameplay']['targets'][4:], 16), owners=len(s['scheduler']['objects']), processes=len(s['scheduler']['procs']), rng=p['rng'], changed_value_groups=[] if prior is None else [k for k in v if v[k] != prior['value'][k]], changed_fighter_ranges=[] if prior is None else [k for k in s['fighter_ranges'] if s['fighter_ranges'][k] != prior['ranges'][k]]))
        previous = dict(tick=p['tick'], value=v, ranges=s['fighter_ranges'])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--output', type=Path, required=True); args = parser.parse_args()
    require(not args.output.exists(), 'Preserve accepted reports')
    evidence, old = prior(); delta = runner_delta(); root = BASE/'local/gdb-r21'
    runs = [audit(root/name) for name in NAMES]
    require([r['pause_ms'] for r, s in runs] == [0, 100], 'Wrong delay arms')
    require(len({r['user_directory'] for r, s in runs}) == 2, 'Fresh user directories required')
    streams = [pairs(json.loads((root/name/'rsp-events.json').read_text())) for name in NAMES]
    require(streams[0] == streams[1], 'Complete phase streams differ')
    fields = (*COMMON, 'partmap_points', *EXTRA)
    for key in fields: require(runs[0][0][key] == runs[1][0][key], 'Retained phase fields differ: '+key)
    require(view(runs[0][0]) == view(runs[1][0]), 'Partial phase values differ')
    baseline = project(json.loads((root/'partmaps-01/result.json').read_text()))[0]
    for raw, summary in runs:
        require(project({k: v for k, v in raw.items() if k not in EXTRA})[0] == baseline, 'Prior V7 projection differs')
    checked = controls(runs[0][0], streams[0])
    launches = {name: launcher(name, raw, evidence) for name, (raw, summary) in zip(NAMES, runs)}
    report = dict(schema_version=1, status='bounded_gameplay_phase_state_order_observer_and_delayed_repeat_pass', prior_corpus_verified=old, runs={name: summary for name, (raw, summary) in zip(NAMES, runs)}, launches=launches, runner_version_delta=delta, control='partmaps-01', comparison_fields=list(fields), full_trace_rsp_difference=None, all_retained_trace_fields_difference=None, prior_v7_projection_difference=None, controls=checked, observations=observations(runs[0][0]), next_bounded_step='Bind remaining selected gameplay fields at these proven phases, starting with item damage/hitlag/owner fields and phase-local hitbox/victim references; expand the movement/projectile-hit matrix with the corrected two-jolt fixture. Preserve broader input, RNG, observer and state-closure requirements.', limits=LIMITS+['Only ticks84/155/156/157 on this primary-Pichu full-route fixture are qualified. Both optional callbacks dispatch; null/skipped dispatch branches have synthetic order tests only.', 'Removing the 52,716 fully audited added exchanges exactly recovers the accepted entire part-map stream and old fields. This establishes incremental observer agreement; shared observers and fully uninstrumented per-tick equivalence remain open.', 'RNG values localize changes to phase intervals, not individual draw order or consumers. Callback names and full raw bytes do not independently bind all references.', 'R21 remains in progress. Native animation, portable snapshots, subsystem removal and throughput are not established.'], evidence_sha256=evidence)
    for name in NAMES:
        trial = root/name
        for path in [*trial.glob('*.json'), *trial.glob('*.jsonl'), *trial.glob('*.dtm'), *trial.glob('executed-*.ps1'), *trial.joinpath('initial-config').glob('*'), trial/'User/Config/Dolphin.ini', trial/'User/Config/Logger.ini', trial/'User/Logs/dolphin.log']:
            if path.is_file(): evidence[str(path.relative_to(BASE))] = digest(path)
    for pattern in ('*gameplay_phases*v1.*', '*gameplay_phases*v2.*', 'gameplay_phase_*_v1.py'):
        for path in sorted((BASE/'scripts').glob(pattern)): evidence[str(path.relative_to(BASE))] = digest(path)
    prior()
    with args.output.open('x') as f: json.dump(report, f, indent=2); f.write('\n')
    print(json.dumps(dict(status=report['status'], runs=NAMES, phase_events=runs[0][1]['phase_events'], snapshots=runs[0][1]['snapshots'], added_pairs=runs[0][1]['added_pairs'], controls=checked), indent=2))


if __name__ == '__main__': main()
