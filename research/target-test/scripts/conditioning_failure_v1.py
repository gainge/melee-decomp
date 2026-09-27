"""Preserve the first matrix's jump/fall rejection without qualifying its horizon."""
import json

from audit_gdb_inputs import BASE, digest, require
from audit_item_lifetimes_v1 import strip_ranges
from audit_stable_host_v1 import audit_host
from audit_terminal_v1 import pairs
from conditioning_model_v1 import model
from make_conditioning_movie_v1 import build
from pause_paired_v1 import paired_rows


def audit_failure():
    path = BASE / 'local/gdb-r21/conditioning-01'
    raw = json.loads((path / 'result.json').read_text())
    events = json.loads((path / 'rsp-events.json').read_text())
    require(raw['status'] == 'rejected' and raw['error'] == 'Conditioning fixture lost stock'
            and len(raw['samples']) == 203 and raw['runner_version'] == 'conditioning-v1',
            'Original matrix rejection changed')
    host = audit_host(path, raw)
    require(digest(path / 'executed-runner.ps1') == digest(BASE / 'scripts/run_gdb_conditioning_v1.ps1'),
            'Rejected runner changed')
    expected, recipe = build((BASE / 'local/gdb-r21/pichu-calibration-v3.dtm').read_bytes())
    require((path / 'input.dtm').read_bytes() == expected and
            json.loads((path / 'conditioning-recipe.json').read_text()) == recipe, 'Rejected movie changed')
    require(len(raw['boundary_points']) == 203 and not raw['transport_points'], 'Rejection coverage changed')
    require(all(bytes.fromhex(p['stock_stats'])[6] > 0 for p in raw['boundary_points'][:-1]) and
            bytes.fromhex(raw['boundary_points'][-1]['stock_stats'])[6] == 0 and
            raw['samples'][-1]['gameplay']['fighter']['action'] == '00000000', 'Missing death/stock evidence')
    end = raw['boundary_points'][-1]['event_range'][1]
    stream = pairs(events[:end])
    require([(p['direction'], p['body'].lower()) for p in events[end:]] ==
            [('receive', raw['timeout_interrupt'].lower()), ('send', 'm80479d30,6'),
             ('receive', ''), ('receive', raw['failure_route'].lower())], 'Failure diagnostics changed')
    for tick, p in enumerate(raw['boundary_points'], 1):
        lo, hi = p['event_range']
        require(p['tick'] == tick and stream[lo // 2:hi // 2] ==
                [('m80453108,8', p['stock_stats']), ('m8049e74c,4', p['stage_flags'])],
                'Rejected boundary payload differs')
    # Only complete paired records precede the exception. Preserve all later
    # diagnostic packets in raw evidence; do not reinterpret them as gameplay.
    paired_rows(raw, pairs(strip_ranges(events[:end], [p['event_range'] for p in raw['boundary_points']])))
    checked = model(raw['samples'])
    require(all(not x for x in checked['repeat_events'].values()), 'Unexpected held-button repeat before death')
    return {'status': 'rejected_matrix_horizon_preserved', 'lost_stock_tick': 203,
            'paired_ticks_audited': 203, 'hsd_model_ticks': checked['rows'], 'host': host,
            'complete_paired_event_end': end, 'later_diagnostic_events': len(events) - end,
            'failure': 'Vertical-stick inputs launch Pichu off the moving platform; death precedes the held B repeat boundary. All cases are retained in the reordered v2 fixture.'}


def audit_short_horizon():
    from itertools import groupby
    from audit_gdb_inputs import audit as audit_inputs
    from conditioning_model_v1 import signature
    from make_conditioning_movie_v2 import build as build_v2, cases
    path = BASE / 'local/gdb-r21/conditioning-02'
    raw = audit_inputs(path, expected_status='pichu_paired_input_capture_pass', neutral=False)
    require(raw['runner_version'] == 'conditioning-v2' and len(raw['samples']) == 240,
            'Short matrix capture changed')
    host = audit_host(path, raw)
    require(digest(path / 'executed-runner.ps1') == digest(BASE / 'scripts/run_gdb_conditioning_v2.ps1'),
            'Short runner changed')
    expected, recipe = build_v2((BASE / 'local/gdb-r21/pichu-calibration-v3.dtm').read_bytes())
    require((path / 'input.dtm').read_bytes() == expected and
            json.loads((path / 'conditioning-recipe.json').read_text()) == recipe, 'Short movie changed')
    events = json.loads((path / 'rsp-events.json').read_text())
    stream = pairs(events)
    require(len(raw['boundary_points']) == 240 and not raw['transport_points'], 'Short boundaries differ')
    for tick, point in enumerate(raw['boundary_points'], 1):
        lo, hi = point['event_range']
        require(point['tick'] == tick and stream[lo // 2:hi // 2] ==
                [('m80453108,8', point['stock_stats']), ('m8049e74c,4', point['stage_flags'])]
                and bytes.fromhex(point['stock_stats'])[6] > 0, 'Short survival evidence differs')
    paired_rows(raw, pairs(strip_ranges(events, [p['event_range'] for p in raw['boundary_points']])))
    actual = [k for k, _ in groupby(s['raw'][:22] for s in raw['samples'][84:])]
    planned = [k for k, _ in groupby(signature(e) for e in cases() for _ in range(e['candidate_ticks']))]
    require(actual == planned[:-1] and planned[-1] == '00' * 11,
            'Short capture no longer explains exactly the missing final release')
    checked = model(raw['samples'])
    return {'status': 'incomplete_final_release_preserved', 'paired_ticks_audited': 240,
            'hsd_model_ticks': checked['rows'], 'host': host, 'consumed_runs': len(actual),
            'planned_runs': len(planned), 'repeat_events': checked['repeat_events'],
            'failure': 'The ordered movie is consumed through analogR255 at240; the final neutral release is absent. Delivery success is not full matrix qualification.'}
