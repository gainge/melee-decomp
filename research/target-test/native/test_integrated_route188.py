#!/usr/bin/env python3
"""Verify the retained route through Turn, Dash, KneeBend and full JumpF at188.

Core and paired movement observations cover every tick through188. Detailed
Item/joint geometry is retained only at1,85..180; no later geometry is invented.
Candidate-only comparisons cannot establish a runtime pass.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

import test_integrated_fighter_hit171 as previous

first, baseline = previous.first, previous.baseline
ROOT, SEED, HORIZON = previous.ROOT, previous.SEED, 188
cut, integer, bits, require = previous.cut, previous.integer, previous.bits, previous.require
PREVIOUS_PIN = '8f36d086998072e43917cc96c8596c8b14e85e7825bdb2ded53383b1218ce50a'
GEOMETRY_TICKS = [1, *range(85, 181)]


def decoder_provenance():
    require(baseline.digest(Path(previous.__file__)) == PREVIOUS_PIN, 'sealed171 verifier changed')
    return {**previous.decoder_provenance(),
            str(Path(__file__).resolve().relative_to(ROOT)): baseline.digest(Path(__file__))}


def controller(samples):
    payload, records = previous.controller(samples)
    require(records[:14] == previous.controller(samples[:171])[1], 'sealed171 controller prefix changed')
    require(records[14:] == [(177, 0, 0, -1., 0., 0., 0., 0., 0.),
                            (185, 0, 2048, -1., 0., 0., 0., 0., 0.),
                            (188, 0, 0, 0., 0., 0., 0., 0., 0.)],
            'original route188 controller suffix changed')
    return payload, records


def reference_views(refs):
    views, causal = {}, {}
    movement = {p['tick']: p for p in refs['movement-route-01']['movement_points']}
    for name, raw in refs.items():
        ledger = first.lifetime_ledger(raw)
        causal[name] = [first.fighter_hit_evidence(raw, ledger), previous.later_hit_evidence(raw, ledger)]
        joints = {p['tick']: p for p in raw['joint_points']}
        points = [p for p in raw['geometry_points'] if p['tick'] <= HORIZON]
        require([p['tick'] for p in points] == GEOMETRY_TICKS, 'retained geometry coverage changed')
        insertions = {(integer(p['counters'], 0)+1, p['hitbox_index']): p
                      for p in raw['lifecycle_points'] if p['kind'] == 'victims_insert_1'
                      and integer(p['counters'], 0)+1 == 168}
        target_initialized, contact_initialized, rows = {}, [None]*4, []
        for point in points:
            tick = point['tick']
            identities = [first.item_identity(i) for i in point['items']]
            require(len(set(identities)) == len(identities), 'duplicate Item identity')
            targets, items = {}, {}
            for item in point['items']:
                identity = first.item_identity(item)
                if identity[0] == 209:
                    items[identity] = first.target_fields(item, target_initialized.setdefault(identity, [False]*2))
                    targets[first.stage_slots(point)[item['target_joint']]] = cut(item['item_header'], 76, 12)
                else:
                    header = item['item_header']
                    items[identity] = {'kind': identity[0], 'creation_serial': identity[1],
                                       'motion': integer(header, 36, signed=True), 'position': cut(header, 76, 12),
                                       'self_velocity': cut(header, 64, 12), 'facing': cut(header, 44), 'scale': cut(header, 56)}
            scale_y = struct.unpack('>3f', bytes.fromhex(cut(movement[tick]['fighter_ranges']['core'], 52, 12)))[1]
            hits, proof = previous.hit_fields(point, joints[tick], ledger, scale_y, contact_initialized, insertions)
            rows.append({'tick': tick, 'inventory': [list(i) for i in sorted(identities)],
                         'items': items, 'targets': targets, 'hits': hits,
                         'fighter_state': {'facing': point['fighter_facing'],
                                           'ground_air': integer(point['fighter_ground_air'], 0)},
                         'contact_qualification': proof})
        views[name] = rows
    require(all(v == views['projectile-hit-01'] for v in views.values()), 'four geometry views differ')
    require(all(v == causal['projectile-hit-01'] for v in causal.values()), 'four causal views differ')
    return views, causal


def compare_events(groups, evidence):
    expected, actual, missing = [v['event'] for v in evidence], [], []
    for tick in range(1, HORIZON+1):
        course = groups[tick-1][4] if tick <= len(groups) and len(groups[tick-1]) >= 5 else {}
        if 'fighter_collisions' not in course:
            missing.append(tick)
        for event in course.get('fighter_collisions', []):
            row = {'tick': tick, **event}
            if 'damage' in row:
                row['damage_float_bits'] = bits(row['damage'])
            for key in ('position', 'previous_position', 'hurt_coll_position', 'collision_distance'):
                if key in row:
                    row[key] = bits(row[key])
            actual.append({key: row.get(key, '<missing>') for key in expected[0]})
    diff = first.differences({'events': actual, 'unobserved_ticks': missing},
                             {'events': expected, 'unobserved_ticks': []})
    mismatch_ticks = missing[:]
    for index in range(max(len(expected), len(actual))):
        wanted = expected[index] if index < len(expected) else None
        observed = actual[index] if index < len(actual) else None
        if wanted != observed:
            mismatch_ticks.extend(row['tick'] for row in (wanted, observed) if row is not None)
    return {'reference_evidence': evidence, 'native_events': actual,
            'first_divergence': {'tick': min(mismatch_ticks), 'fields': diff} if diff else None}


def compare_movement(groups, raw):
    earlier = previous.compare_movement(groups[:171], raw)
    divergence, boundaries = earlier['first_divergence'], []
    points = raw['movement_points'][:HORIZON]
    require([p['tick'] for p in points] == list(range(1, HORIZON+1)), 'paired movement coverage changed')
    for point in points:
        tick, ranges = point['tick'], point['fighter_ranges']
        wanted = {'damage_percent': cut(ranges['damage_jumps'], 8),
                  'hitlag_frames': cut(ranges['damage_jumps'], 308), 'scale': cut(ranges['core'], 52, 12),
                  'l_cancel_timer': integer(ranges['input_timers'], 103, 1), 'anim_rate': cut(ranges['animation'], 8)}
        course = groups[tick-1][4] if tick <= len(groups) and len(groups[tick-1]) >= 5 else {}
        state = course.get('fighter_state', {})
        actual = {k: state[k] if k == 'l_cancel_timer' else bits(state[k]) for k in wanted if k in state}
        diff = first.differences(actual, wanted)
        if diff and divergence is None:
            divergence = {'tick': tick, 'fields': diff}
        if tick >= 170:
            boundaries.append({'tick': tick, **wanted})
    core = raw['movement_points'][187]['fighter_ranges']['core']
    require(integer(core, 16) == 25 and integer(core, 20) == 16 and cut(core, 132) == '40266666',
            'original188 JumpF action/animation/full jump velocity changed')
    return {'required_ticks': HORIZON, 'checked_field_count': HORIZON*5,
            'first_divergence': divergence, 'reference_boundaries': boundaries,
            'previous171_movement_proof': earlier,
            'reference_jump188': {'action': 25, 'submotion': 16, 'velocity_y': '40266666'}}


def compare_route(groups, diagnostics, samples):
    ticks = (177, 178, 185, 188)
    expected_actions = (18, 20, 24, 25)
    expected_submotions = (10, 12, 15, 16)
    require([baseline.reference_core(samples[t-1])['action'] for t in ticks] == list(expected_actions),
            'retained188 transition actions changed')
    changes = [r for r in diagnostics if 'motion_transition' in r][-4:]
    expected = {'actions': list(expected_actions), 'submotions': list(expected_submotions),
                'jump_velocity_y': '40266666'}
    actual = {'actions': [groups[t-1][0]['motion_id'] if t <= len(groups) else '<missing>' for t in ticks],
              'submotions': [r.get('submotion', '<missing>') for r in changes]}
    if len(groups) >= HORIZON:
        actual['jump_velocity_y'] = bits(groups[187][0]['self_velocity'][1])
    diff = first.differences(actual, expected)
    return {'reference_transition_ticks': list(ticks), 'expected': expected, 'native': actual,
            'first_divergence': {'tick': 188, 'fields': diff} if diff else None}


def reject_route(command, paths, payloads, asset_root, samples, directory):
    prefix = directory/'controller171.btt'
    prefix.write_bytes(previous.controller(samples[:171])[0])
    old = command[:]
    old[2:5] = ['171', '--integrated-fighter-hit171-probe', f'--controller-timeline={prefix}']
    # Graph16/JumpF is already qualified; retain old21 guards without inventing
    # new graph17/JumpB dependencies or redundant asset mutations.
    rejections = previous.reject_171_commands(old, paths, payloads, asset_root, samples, directory)
    beyond = command[:]
    beyond[2] = '189'
    result = subprocess.run(beyond, capture_output=True, text=True, timeout=60)
    rejections['route188_horizon189'] = {'exit_code': result.returncode, 'diagnostic': result.stderr.strip(),
                                        'rejected': result.returncode == 2 and
                                        'route188 probe supports at most 188 completed ticks' in result.stderr}
    return rejections


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-route188/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--candidate', type=Path, help='Diagnose WIP stdout; this cannot establish a runtime pass')
    parser.add_argument('--stderr', type=Path)
    parser.add_argument('--stdout', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    require(not args.report.exists(), 'refusing to overwrite188 report')
    require(not args.stdout or not args.stdout.exists(), 'refusing to overwrite188 stdout')
    decoder = decoder_provenance()
    refs, manifest, _, projectile = baseline.references()
    samples = refs['projectile-hit-01']['samples'][:HORIZON]
    require(all(r['samples'][:HORIZON] == samples for r in refs.values()), 'four strict188 prefixes differ')
    timeline, records = controller(samples)
    views, causal = reference_views(refs)
    flag_proof, selection_proof = first.verify_binary(), previous.selection_binary_proof()
    assets, packages, provenance, rejections = {}, {}, None, {}
    if args.candidate:
        stdout = args.candidate.read_text()
        stderr, exit_code = args.stderr.read_text() if args.stderr else '', None
    else:
        if not args.asset_root:
            parser.error('--asset-root is required for runtime verification')
        provenance = baseline.source_provenance(args.executable.resolve())
        provenance['verifier_sha256'] = baseline.digest(Path(__file__))
        with tempfile.TemporaryDirectory(prefix='btt-route188-') as directory:
            directory = Path(directory)
            paths = [directory/name for name in ('startup.btt', 'status.btt', 'effect.btt')]
            payloads = (first.convert_wait(args.asset_root)[0], first.convert_status(args.asset_root)[0],
                        first.convert_effect(args.asset_root, target=True)[0])
            for path, payload in zip(paths, payloads):
                path.write_bytes(payload)
                packages[path.name] = hashlib.sha256(payload).hexdigest()
            pad = directory/'controller.btt'
            pad.write_bytes(timeline)
            command = [str(args.executable.resolve()), str(paths[0]), str(HORIZON), '--integrated-route188-probe',
                       f'--controller-timeline={pad}', f'--status-package={paths[1]}',
                       f'--effect-package={paths[2]}', f'--seed={SEED}']
            try:
                child = subprocess.run(command, capture_output=True, text=True, timeout=60)
                stdout, stderr, exit_code = child.stdout, child.stderr, child.returncode
            except subprocess.TimeoutExpired as error:
                decode = lambda value: value.decode(errors='replace') if isinstance(value, bytes) else value or ''
                stdout, stderr, exit_code = decode(error.stdout), decode(error.stderr)+'\nruntime timeout after60 seconds', None
            if exit_code == 0 and not stderr:
                rejections = reject_route(command, paths, payloads, args.asset_root, samples, directory)
        assets = {name: baseline.digest(args.asset_root/name) for name in
                  ('GrTPc.dat', 'ItCo.usd', 'TyDatai.usd', 'PdPm.dat', 'PlCo.dat', 'PlPc.dat',
                   'PlPcNr.dat', 'PlPcAJ.dat', 'IfAll.usd', 'EfCoData.dat', 'EfPkData.dat')}
    if args.stdout:
        args.stdout.parent.mkdir(parents=True, exist_ok=True)
        args.stdout.write_text(stdout)
    startup, groups, diagnostics, errors = baseline.parse_stdout(stdout)
    core = {n: baseline.compare_core(groups, r['samples'], HORIZON) for n, r in refs.items()}
    geometry = {n: first.compare_geometry(groups, rows) for n, rows in views.items()}
    events = {n: compare_events(groups, evidence) for n, evidence in causal.items()}
    movement = {n: compare_movement(groups, refs[n]) for n in ('movement-route-01', 'movement-route-02')}
    earlier = {n: baseline.compare_interaction(groups[:150], refs[n], projectile)
               for n in ('projectile-hit-01', 'projectile-hit-02')}
    earlier_hitlag = {n: first.compare_hitlag(groups[:160], refs[n]) for n in ('movement-route-01', 'movement-route-02')}
    route = compare_route(groups, diagnostics, samples)
    stage = next((r['stage_internal'] for r in startup if 'integrated_course_ready' in r), None)
    stage_diff = first.differences({'stage': stage}, {'stage': int(samples[0]['gameplay']['stage'], 16)})
    comparisons = [*core.values(), *geometry.values(), *events.values(), *movement.values(),
                   *earlier.values(), *earlier_hitlag.values(), route]
    divergences = [r['first_divergence'] for r in comparisons if r['first_divergence'] is not None]
    matched = len(groups) == HORIZON and not errors and not divergences and not stage_diff
    passed = (matched and exit_code == 0 and not stderr and provenance is not None and
              not provenance['stale_sources'] and provenance['link_exit_code'] == 0 and
              len(rejections) == 22 and all(r['rejected'] for r in rejections.values()))
    report = {
        'schema': 'native-route188-validation-v1', 'checkpoint': 'original retained route through full JumpF188',
        'passed': passed, 'status': 'passed' if passed else 'diagnostic_complete' if args.candidate and matched else 'incomplete_or_diverged',
        'required_ticks': HORIZON, 'calibrated_initial_seed': SEED,
        'reference_first_projectile_target_tick': 150, 'reference_fighter_target_ticks': [157, 168],
        'controller_records': records, 'controller_sha256': hashlib.sha256(timeline).hexdigest(),
        'runtime': {'executable': str(args.executable) if not args.candidate else None,
                    'candidate': str(args.candidate) if args.candidate else None, 'exit_code': exit_code,
                    'stderr': stderr, 'stdout_sha256': hashlib.sha256(stdout.encode()).hexdigest(),
                    'completed_tick_groups': sum(len(g) == len(baseline.GROUP_KEYS) for g in groups),
                    'available_tick_states': len(groups), 'parse_errors': errors},
        'first_divergence': min(divergences, key=lambda r: r['tick']) if divergences else None,
        'reference_comparisons': core, 'geometry_comparisons': geometry,
        'fighter_collision_comparisons': events, 'movement_comparisons': movement,
        'first_target_regressions': earlier, 'first_hitlag_regressions': earlier_hitlag,
        'route_transition_comparison': route, 'stage_comparison': stage_diff,
        'references': manifest, 'build': provenance, 'assets': assets, 'packages': packages,
        'decoder_sha256': decoder, 'primary_flag_original_dol_proof': flag_proof,
        'decoder_evidence': {'original_dol_sha1': selection_proof['original_dol_sha1'],
                             'selected_capsule_original_dol_proof': selection_proof},
        'semantic_source_sha256': {name: baseline.digest(ROOT/name) for name in
                                  ('src/melee/ft/ftaction.c', 'src/melee/ft/ftcoll.c', 'src/melee/ft/ftcommon.c',
                                   'src/melee/ft/ftanim.c', 'src/melee/ft/fighter.c',
                                   'src/melee/ft/kinds/ftCommon/ftCo_Jump.c', 'src/melee/ft/kinds/ftCommon/ftCo_KneeBend.c',
                                   'src/melee/ft/kinds/ftCommon/ftCo_LandingAir.c',
                                   'src/melee/it/itcoll.c', 'src/melee/it/item.c', 'src/melee/lb/lbcollision.c')},
        'source_contracts': {
            'damage_append': 'Selected157 hit0 and168 hit1 are source/DOL-linked to native F9AC from pre-grouped-insertion geometry; no direct guest F9AC selected-pointer snapshot.',
            'jump188_schedule': 'Original Fighter procAnim priority1 precedes procInput priority3. KneeBend Anim selects JumpF/sets full jump using187 held Y/left;188 release is conditioned afterward. First Jump Phys skips gravity via original jump.x4.',
            'jump188': {'motion': 25, 'submotion': 16, 'full_velocity_y_bits': '40266666',
                        'original_functions': ['ftCo_Jump_Enter', 'ftCo_800CB110', 'ftCo_Jump_Phys']},
        },
        'corruption_rejections': rejections,
        'transitions': [r for r in diagnostics if 'motion_transition' in r],
        'boundary_states': {str(t): groups[t-1][0] for t in (150, 157, 168, 170, 171, 177, 178, 180, 185, 186, 187, 188) if t <= len(groups)},
        'last_available_state': groups[-1][0] if groups else None,
        'command': f'{args.executable} STARTUP 188 --integrated-route188-probe --controller-timeline=CONTROLLER --status-package=STATUS --effect-package=EFFECT --seed={SEED}',
        'limits': [
            'All four core references compare every tick1..188 with float bits, input80, counters0/8, live target counts, timing and shared RNG; display counter4 is excluded.',
            'Detailed generic geometry is retained at97 boundaries1,85..180 only. Item/joint/capsule geometry181..188 is unobserved; no fabricated qualification or new capture.',
            'Both paired movement refs compare all188 damage, hitlag, scale, animation rate and L-cancel timer values. Original two hitlag intervals/landing and606 first-projectile fields per paired reference remain strict.',
            'Active initialized capsule flags/scalars/vectors/contacts and all24 victim slots use the sealed171 decoder/source contract. Inactive/padding and NULL timer words remain uninitialized.',
            'Full JumpF188 is action25/submotion16. Original procAnim reads187 held inputs before188 procInput conditions release; no earlier state, velocity or RNG is injected.',
            'Existing JumpF16 assets are reused. Old21 corruption cases preserve171 mode/timeline and caps; new189 limit guard is mandatory.',
            'Cold replay/search qualifications retain their separate140/150 bounds. No whole-course, alternate-route, general-item, CPU, rumble, pause, audio/display fidelity or engine-only performance claim.'],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status': report['status'], 'completed_ticks': report['runtime']['completed_tick_groups'],
                      'first_divergence': report['first_divergence'], 'exit_code': exit_code,
                      'passed': passed, 'report': str(args.report)}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
