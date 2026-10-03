"""Adapters for frozen calibrated Pichu evidence, behind one case interface.

The legacy decoders remain authoritative in Phase 1. Their extra geometry/event
assertions run alongside the typed core comparison, never replaced by it.
"""
from __future__ import annotations

import json
from pathlib import Path
import struct

import retained_route447 as success
import retained_failure as failure
from validation_contracts import validate
from validation_compare import compare

base, first = success.baseline, success.first
ROOT = success.ROOT
CASE_IDS = ('pichu-completion447', 'pichu-failure177')
ORIGIN_ID = 'pichu-calibrated-start-v1'
LIMITS = [
    'Calibrated seed and normalized game-pad transport; no CSS, raw movie polling or savestate-origin qualification.',
    'Completion core through447; movement through446; detailed geometry only tick1 and ticks85..180.',
    'Later contacts/inventory and particle inventories are not reference-qualified; matrix parity remains unverified.',
    'Failure core through177; stable178 is covered only by the separate legacy failure gate.',
]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def core_fields(core):
    result = {}
    for name, value in core.items():
        if name in ('position', 'velocity'):
            field = {'type': 'f32_bits_array', 'value': [value[i:i+8] for i in range(0, len(value), 8)]}
        elif name == 'animation':
            field = {'type': 'f32_bits', 'value': value}
        elif name == 'input80':
            field = {'type': 'bytes', 'value': value}
        else:
            kind = 'bool' if type(value) is bool else 'u32_array' if type(value) is list else 'u32'
            field = {'type': kind, 'value': value}
        result[name] = field
    return result


def core_trace(rows, native=False):
    return validate({'schema': 'btt.trace.v1', 'origin_id': ORIGIN_ID,
                     'phase': 'completed_scene_tick', 'coordinate': 'scene_tick',
                     'observations': [{'tick': i, 'fields': core_fields(
                         base.native_core(row) if native else base.reference_core(row))}
                         for i, row in enumerate(rows, 1)]})


def load_case(case_id):
    require(case_id in CASE_IDS, f'unknown retained case: {case_id}')
    if case_id == CASE_IDS[0]:
        refs, manifest, _, projectile = base.references()
        samples = {n: success.retained_samples(raw) for n, raw in refs.items()}
        _, records = success.controller(samples['projectile-hit-01'])
        horizon, outcome = 447, 6
    else:
        refs, manifest, _ = failure.references()
        samples = {n: raw['samples'] for n, raw in refs.items()}
        records, horizon, outcome, projectile = failure.RECORDS, 177, 4, None
        require(int(refs['terminal-trace-01']['terminal_samples'][-1]['stock_stats'][12:14], 16) == 0,
                'original177 stock changed')
    reference = core_trace(next(iter(samples.values())))
    document = {
        'schema': 'btt.case.v1', 'id': case_id,
        'origin': {'schema': 'btt.origin.v1', 'id': ORIGIN_ID,
                   'kind': 'calibrated_fixture', 'qualification': 'retained_fixture',
                   'setup': {'selection': 24, 'fighter': 23, 'stage': 56, 'costume': 0, 'port': 0},
                   'initialization': {'seed': success.SEED, 'seed_phase': 'before_scene_init',
                                      'recipe': None, 'clock': None},
                   'boundary': {'coordinate': 'scene_tick', 'tick': 0, 'phase': 'before_scene_init'},
                   'artifacts': [], 'limits': [LIMITS[0]]},
        'input': {'schema': 'btt.input.v1', 'representation': 'normalized_game_pad_f32',
                  'coordinate': 'scene_tick', 'sampling': 'changes', 'consumption': [],
                  'records': [{'index': t, 'port': p, 'buttons': b,
                               'axes': [struct.pack('>f', a).hex() for a in axes]}
                              for t, p, b, *axes in records]},
        'artifacts': [{'role': Path(m['path']).parent.name, **m} for m in manifest],
        'requirements': [{'field': name, 'type': field['type'], 'ticks': list(range(1, horizon+1))}
                         for name, field in reference['observations'][0]['fields'].items()],
        'endpoint': {'kind': 'terminal', 'tick': horizon, 'outcome': outcome}, 'limits': LIMITS,
    }
    validate(document)
    return {'document': document, 'reference': reference, 'references': refs,
            'samples': samples, 'records': records, 'projectile': projectile}


def legacy_comparisons(case, groups, stdout):
    refs, samples = case['references'], case['samples']
    if case['document']['id'] == CASE_IDS[1]:
        return {'failure_core': {n: base.compare_core(groups, r, 177) for n, r in samples.items()}}
    views, causal = success.reference_views(refs)
    callbacks = success.callback_views(refs)
    wanted = samples['projectile-hit-01']
    return {
        'success_core': {n: base.compare_core(groups, rows, 447) for n, rows in samples.items()},
        'success_geometry': {n: first.compare_geometry(groups, rows) for n, rows in views.items()},
        'success_events': {n: success.compare_events(groups, rows) for n, rows in causal.items()},
        'success_callbacks': {n: success.compare_callbacks(groups, rows) for n, rows in callbacks.items()},
        'success_movement': {n: success.compare_movement(groups, refs[n]) for n in ('movement-route-01', 'movement-route-02')},
        'success_earlier_projectile': {n: base.compare_interaction(groups[:150], refs[n], case['projectile']) for n in ('projectile-hit-01', 'projectile-hit-02')},
        'success_earlier_hitlag': {n: first.compare_hitlag(groups[:160], refs[n]) for n in ('movement-route-01', 'movement-route-02')},
        'success_route': {'retained': success.compare_route(groups, success.tag_transitions(stdout), wanted)},
        'success_terminal': {'retained': success.compare_terminal(groups, wanted)},
    }


def compare_case(case, stdout, requested_horizon, provenance=()):
    """Compare one full retained episode, including all legacy backend assertions.

    Executable exit/stderr/build checks remain the caller's responsibility.
    This in-memory API is deliberately not the Phase 4 streaming runner.
    """
    _, groups, _, errors = base.parse_stdout(stdout)
    wanted = next(iter(case['samples'].values()))
    envelope = {'schema': 'btt.result.v1', 'case_id': case['document']['id'],
                'status': 'protocol_failure', 'matched_prefix': 0,
                'first_failure': {'tick': 0, 'phase': 'completed_scene_tick', 'field': 'native_output',
                                  'expected': None, 'actual': None, 'detail': str(errors)},
                'provenance': list(provenance), 'limits': list(LIMITS)}
    if errors:
        return {'result': validate(envelope), 'comparisons': {}, 'terminal': None, 'parse_errors': errors}
    try:
        marker = marker_check(stdout, groups, wanted, requested_horizon)
        core = compare(case['document'], case['reference'], core_trace(groups, native=True), provenance)
        comparisons = legacy_comparisons(case, groups, stdout)
    except (KeyError, IndexError, TypeError, ValueError, struct.error) as error:
        envelope['first_failure']['detail'] = f'malformed or unsupported observation: {error}'
        return {'result': validate(envelope), 'comparisons': {}, 'terminal': None, 'parse_errors': []}
    divergences = [{'category': category, 'reference': name, **r['first_divergence']}
                   for category, rows in comparisons.items() for name, r in rows.items()
                   if r.get('first_divergence') is not None]
    if marker['first_divergence'] is not None:
        divergences.append({'category': 'terminal_marker', **marker['first_divergence']})
    if core['first_failure'] is not None:
        divergences.append({'category': 'typed_core', 'tick': core['first_failure']['tick']})
    divergences.sort(key=lambda d: d.get('tick', 0))
    if divergences and divergences[0]['category'] != 'typed_core':
        d = divergences[0]
        tick = d.get('tick') or 0
        core.update(status='protocol_failure' if d['category'] == 'terminal_marker' else 'gameplay_divergence',
                    matched_prefix=min(core['matched_prefix'], max(0, tick-1)),
                    first_failure={'tick': tick, 'phase': 'completed_scene_tick', 'field': d['category'],
                                   'expected': None, 'actual': None, 'detail': json.dumps(d, sort_keys=True)})
    return {'result': validate(core), 'comparisons': comparisons, 'terminal': marker,
            'parse_errors': errors}


def marker_check(stdout, groups, wanted, requested):
    errors=[]
    def check(ok,label):
        if not ok:errors.append(label)
    rows=[json.loads(line) for line in stdout.splitlines()]
    markers=[r for r in rows if r.get('course_terminal') is True]
    check(not any(r.get('failure_state') is True for r in rows),'old failure observer emitted in course mode')
    check(len(groups)==len(wanted),'actual completed tick count differs from retained episode')
    terminal=base.reference_core(wanted[-1])['outcome'] in (4,6)
    check(len(markers)==int(terminal),'terminal marker presence/count differs')
    if terminal and len(markers)==1:
        final=base.reference_core(wanted[-1]);m=markers[0]
        stock=0 if final['outcome']==4 else 1
        # Failure stock is also observed directly in paired terminal stock_stats;
        # success stock1 follows unchanged one-stock initialization/no stockloss.
        expected={'course_terminal':True,'completed_ticks':len(wanted),'outcome':final['outcome'],
                  'remaining_targets':final['targets'][1],'match_frames':final['match_frames'],
                  'timer_seconds':final['timer_seconds'],'timer_subframes':final['timer_subframes'],
                  'stock':stock,'rng_seed':final['rng'],
                  'stop_reason':'completed' if final['outcome']==6 else 'failed'}
        check(m==expected and all(type(m.get(k)) is type(v) for k,v in expected.items()),
              'terminal marker differs from original state/source stock contract')
        check(rows[-1]==m,'terminal marker is not the last row')
        check(len(rows)>=2 and 'landing_effect' in rows[-2],'marker does not follow final complete eight-row group')
        check('requested_horizon' not in m,'requested horizon leaked into stable terminal bytes')
    if not terminal:check(len(groups)==requested,'live bounded horizon did not complete requested ticks')
    return {'first_divergence':None if not errors else {'tick':len(groups)+1 if len(groups)<len(wanted) else len(wanted),'errors':errors},'markers':markers,'requested_horizon':requested,'actual_ticks':len(groups),'terminal':terminal}
