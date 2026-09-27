#!/usr/bin/env python3
"""Inventory existing Dash windows and source requirements for a future Run fixture."""
import argparse
import hashlib
import json
from pathlib import Path

from audit_gdb_inputs import BASE,digest,require
from project_reference_v1 import pinned_source
from movement_route_view_v1 import state


def prepare():
    index_path=BASE/'experiments/reference-traces-v21.json'
    report_path=BASE/'experiments/movement-route-validation-v1.json'
    index=json.loads(index_path.read_text())
    entry=next(e for e in index['reports'] if e['path']==str(report_path.relative_to(BASE)))
    require(digest(report_path)==entry['sha256'],'Accepted movement report changed')
    report=json.loads(report_path.read_text())
    evidence={str(p.relative_to(BASE)):digest(p) for p in (index_path,report_path)}
    for rel in ('local/gdb-r21/movement-route-01/result.json','scripts/movement_route_view_v1.py'):
        require(digest(BASE/rel)==report['evidence_sha256'][rel],'Run preparation evidence changed: '+rel)
        evidence[rel]=digest(BASE/rel)
    raw=json.loads((BASE/'local/gdb-r21/movement-route-01/result.json').read_text())
    values=[state(p,r) for p,r in zip(raw['movement_points'],raw['samples'])]
    require(len(values)==446 and [v['tick'] for v in values]==list(range(1,447)),'Run inventory route coverage')
    require(not any(v['fighter']['action'] in (21,23) for v in values),'Route Run/RunBrake absence changed')
    windows=[]
    for v in values:
        if v['fighter']['action']!=20:continue
        t=v['tick'];p=raw['movement_points'][t-1];f=v['fighter']
        if not windows or windows[-1]['end']!=t-1:windows.append(dict(start=t,end=t,states=[]))
        windows[-1]['end']=t
        windows[-1]['states'].append(dict(tick=t,position=f['position'],ground_velocity=f['ground_velocity'],
            ground_air=f['ground_air'],facing=f['facing'],floor=v['collision']['surfaces']['floor'],
            consumed_raw=raw['samples'][t-1]['raw'][:12],input_timers=f['input_timers'],
            motion_variables_raw=p['fighter_ranges']['motion_variables'],
            attributes={k:f['attributes'][k] for k in ('dash_initial_velocity','dash_accel_mul','dash_accel_base','dash_max_velocity','ground_friction','max_run_brake_frames')}))
    sources=['src/melee/ft/kinds/ftCommon/ftCo_Dash.c','src/melee/ft/kinds/ftCommon/ftCo_Run.c',
        'src/melee/ft/kinds/ftCommon/ftCo_RunBrake.c','src/melee/ft/kinds/ftCommon/types.h','src/melee/ft/types.h']
    text={s:pinned_source(s).decode() for s in sources}
    require('RETURN_IF(!fp->cmd_vars[0]);' in text[sources[0]] and 'RETURN_IF(fn_800CA5F0(gobj));' in text[sources[0]],'Dash Run gate source changed')
    require('fp->input.lstick[0].x * fp->facing_dir >=' in text[sources[1]],'Run signed input gate changed')
    require('lsx_abs < p_ftCommonData->x58_someLStickXThreshold' in text[sources[2]],'RunBrake input gate changed')
    evidence[str(Path(__file__).resolve().relative_to(BASE))]=digest(Path(__file__))
    return dict(schema_version=1,status='run_brake_source_and_route_preparation_not_runtime_pass',
        source_commit='800752fd81d8d6765fc2dc48584e3ded7f353289',
        pinned_source_sha256={s:hashlib.sha256(pinned_source(s)).hexdigest() for s in sources},
        existing_dash_windows=windows,observed_run=False,observed_run_brake=False,
        source_gates=[
            'Dash input checks absolute main-stick X against the live smash threshold and the horizontal tilt timer against the live smash window; opposite facing enters Smash Turn.',
            'The Dash IASA branch checks cmd_vars[0] before fn_800CA5F0 can enter Run. That function also requires signed stick X times facing at least live common-data +0x58.',
            'Run IASA respects its action-local timer and earlier interrupts before checking RunBrake. Neutral magnitude below common-data +0x58 is the RunBrake input condition.',
            'RunBrake resets command flags, initializes its action-local state and brake timer from the live attribute, and applies ground friction until animation/timer recovery.'],
        observation_gap=dict(fighter_command_variables=dict(offset=8704,length=16,hex_offset='0x2200',
            reason='Current movement ranges skip cmd_vars[0..3]. A source-qualified Dash-to-Run gate needs these values and their callback/command timing.'),
            live_common_thresholds=['+0x3C dash_smash_stick_threshold','+0x40 dash_smash_window','+0x58 Run/RunBrake stick threshold'],
            motion_union='Capture is raw-only for Dash/Run/RunBrake today. Add an action-scoped decoder, preserving all raw bytes and frozen earlier views.'),
        candidate_constraints=[
            'Preserve normal course entry and the neutral prefix. Use a changed-input fixture and first measure consumed input order, actual action transitions and survival.',
            'Choose direction and start position with enough supporting-floor distance for the complete Dash command window, at least one Run tick and RunBrake recovery. Do not infer runway from authored local coordinates alone.',
            'Require observed Dash20 -> Run21 -> RunBrake23 -> Wait14, grounded velocity and ECB/surface records throughout. Continued Dash or a fall does not satisfy RunBrake coverage.',
            'Require an independent observer Control, fresh delayed repeat, packet association checks and explicit negative controls before accepting the fixture.',
            'Platform Pass remains a separate live-floor/input/timer qualification. Existing moving-floor survival does not establish pass-through eligibility.'],
        evidence_sha256=evidence)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    require(not a.output.exists(),'Preserve Run preparation versions');r=prepare()
    with a.output.open('x') as f:json.dump(r,f,indent=2);f.write('\n')
    print(json.dumps(dict(status=r['status'],dash_windows=[dict(start=w['start'],end=w['end']) for w in r['existing_dash_windows']],observation_gap=r['observation_gap']),indent=2))
