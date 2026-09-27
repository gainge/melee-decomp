#!/usr/bin/env python3
"""Audit consumed controller boundaries and the added serial/origin observer."""
import argparse
import json

from audit_gdb_inputs import BASE, audit as audit_inputs, digest, require
from audit_item_lifetimes_v1 import shifted, strip_ranges
from audit_null_audio_v1 import validate_audio_log
from audit_stable_host_v1 import audit_host
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference, transitions
from conditioning_model_v1 import coverage, model
from make_conditioning_movie_v2 import build, cases
from pause_paired_v1 import paired_rows


def audit(path, control_path=None):
    raw = audit_inputs(path, expected_status='pichu_paired_input_capture_pass', neutral=False)
    require(raw['runner_version'] == 'conditioning-v3' and len(raw['samples']) == raw['tick_budget'] == 244,
            'Incomplete conditioning fixture')
    require(raw['observation'] in ('Control', 'Trace'), 'Unknown observer arm')
    require(raw['fixed_rtc'] and raw['connected_requested'] and raw['cpu_core'] == 1
            and raw['cpu_thread'] is False and raw['advance_mode'] == 'Continue', 'Wrong runtime settings')
    require(digest(path / 'executed-runner.ps1') == digest(BASE / 'scripts/run_gdb_conditioning_v3.ps1'),
            'Executed runner changed')
    host = audit_host(path, raw)
    expected, recipe = build((BASE / 'local/gdb-r21/pichu-calibration-v3.dtm').read_bytes())
    require((path / 'input.dtm').read_bytes() == expected and digest(path / 'input.dtm') == raw['movie_sha256'],
            'Conditioning movie differs')
    require(json.loads((path / 'conditioning-recipe.json').read_text()) == recipe and
            digest(path / 'conditioning-recipe.json') == raw['conditioning_recipe_sha256'], 'Recipe differs')
    neutral_path = BASE / 'local/gdb-r21/null-audio-01'
    neutral = json.loads((neutral_path / 'result.json').read_text())
    report = json.loads((BASE / 'experiments/null-audio-validation-v1.json').read_text())
    require(digest(neutral_path / 'result.json') == raw['neutral_control_sha256'] ==
            report['evidence_sha256']['local/gdb-r21/null-audio-01/result.json'], 'Neutral control changed')
    require(first_difference(raw['samples'][:84], neutral['samples'][:84]) is None, 'Neutral prefix differs')
    for name in ('Dolphin.ini', 'GCPadNew.ini', 'Logger.ini'):
        require((path / 'initial-config' / name).read_text().replace(path.name, 'TRIAL') ==
                (neutral_path / 'initial-config' / name).read_text().replace(neutral_path.name, 'TRIAL'),
                'Initial configuration differs')
    validate_audio_log((path / 'User/Logs/dolphin.log').read_text())
    events = json.loads((path / 'rsp-events.json').read_text())
    stream = pairs(events)
    added = []
    require(len(raw['transport_points']) == (244 if raw['observation'] == 'Trace' else 0),
            'Serial/origin capture coverage differs')
    for tick, point in enumerate(raw['transport_points'], 1):
        lo, hi = point['event_range']
        require(point['tick'] == tick and stream[lo // 2:hi // 2] ==
                [('m804d5c40,8', point['serial_mode_spec']), ('m804a89b0,30', point['origin'])],
                'Transport payload association differs')
        require(point['serial_mode_spec'] == '0000030000000005' and
                bytes.fromhex(point['origin'])[:12] == bytes(12), 'Unsupported serial mode/origin')
        added.append(point['event_range'])
    boundaries = []
    require(len(raw['boundary_points']) == 244, 'Missing stock/flag boundaries')
    for tick, point in enumerate(raw['boundary_points'], 1):
        lo, hi = point['event_range']
        require(point['tick'] == tick and stream[lo // 2:hi // 2] ==
                [('m80453108,8', point['stock_stats']), ('m8049e74c,4', point['stage_flags'])],
                'Boundary payload association differs')
        require(bytes.fromhex(point['stock_stats'])[6] > 0, 'Stock lost')
        boundaries.append(point['event_range'])
    stripped = strip_ranges(events, sorted(added + boundaries))
    paired_rows(raw, pairs(stripped))
    short_path = BASE / 'local/gdb-r21/conditioning-02'
    short = json.loads((short_path / 'result.json').read_text())
    require(digest(short_path / 'result.json') == raw['horizon_control_sha256'] and
            short['runner_version'] == 'conditioning-v2' and short['movie_sha256'] == raw['movie_sha256'],
            'Short-horizon control differs')
    require(first_difference(raw['samples'][:240], short['samples']) is None, 'Extended horizon changed old samples')
    shared_events = strip_ranges(events, added)
    old_end = shifted(raw['boundary_points'][239], added)['event_range'][1]
    require(pairs(shared_events[:old_end]) == pairs(json.loads((short_path / 'rsp-events.json').read_text())),
            'Extended horizon changed old complete packet prefix')

    found = transitions(raw['samples'])
    require(found['first_hud_tick'] == raw['first_hud_tick'] and
            found['first_timer_tick'] == raw['first_timer_tick'], 'Clock metadata differs')
    out = {'status': 'bounded_cardinal_hsd_conditioning_capture_pass', 'host': host,
           'prefix_ticks_equal': 84, 'transitions': found, 'coverage': coverage(raw['samples'], cases()),
           'model': model(raw['samples']), 'additional_observer_pairs': len(added) * 2}
    if raw['observation'] == 'Trace':
        require(control_path is not None, 'Trace requires audited Control')
        control = json.loads((control_path / 'result.json').read_text())
        require(control['runner_version'] == 'conditioning-v3' and control['observation'] == 'Control'
                and control['status'] == raw['status'] and control['movie_sha256'] == raw['movie_sha256']
                and raw['repeat_control_sha256'] == digest(control_path / 'result.json'), 'Wrong Control')
        require(first_difference(pairs(strip_ranges(events, added)),
                                 pairs(json.loads((control_path / 'rsp-events.json').read_text()))) is None,
                'Shared packet stream differs after exact observer removal')
        keys = ('samples', 'boundary_points')
        require(first_difference(shifted({k: raw[k] for k in keys}, added),
                                 {k: control[k] for k in keys}) is None, 'Shared fields/associations differ')
        out.update(shared_rsp_difference=None, shared_fields_difference=None)
    return raw, out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial')
    parser.add_argument('--control')
    args = parser.parse_args()
    _, out = audit(BASE / 'local/gdb-r21' / args.trial,
                   BASE / 'local/gdb-r21' / args.control if args.control else None)
    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    main()
