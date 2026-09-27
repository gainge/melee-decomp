#!/usr/bin/env python3
"""Inventory accepted route actions; candidates are not movement-matrix passes."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from audit_gdb_inputs import BASE, digest, require
from project_reference_v1 import pinned_source

SOURCES = ['src/melee/ft/ftmotionstates.c', 'src/melee/ft/types.h',
           'src/melee/ft/kinds/ftCommon/types.h',
           'src/melee/ft/kinds/ftCommon/ftCo_KneeBend.c',
           'src/melee/ft/kinds/ftCommon/ftCo_Jump.c',
           'src/melee/ft/kinds/ftCommon/ftCo_Pass.c',
           'src/melee/lb/types.h']


def inventory():
    index_path = BASE/'experiments/reference-traces-v20.json'
    index = json.loads(index_path.read_text())
    report_path = BASE/'experiments/partmaps-validation-v1.json'
    entry = next(e for e in index['reports'] if e['path'] == str(report_path.relative_to(BASE)))
    require(digest(report_path) == entry['sha256'], 'Accepted part-map report changed')
    report = json.loads(report_path.read_text())
    evidence = {str(index_path.relative_to(BASE)): digest(index_path),
                str(report_path.relative_to(BASE)): digest(report_path)}
    for name in ('result.json', 'rsp-events.json', 'input.dtm', 'executed-runner.ps1'):
        rel = 'local/gdb-r21/partmaps-01/'+name
        require(digest(BASE/rel) == report['evidence_sha256'][rel], 'Accepted route changed: '+rel)
        evidence[rel] = digest(BASE/rel)
    raw = json.loads((BASE/'local/gdb-r21/partmaps-01/result.json').read_text())
    require(raw['status'] == 'route_terminal_export_observed', 'Route did not finish')
    require([r['scene_after'] for r in raw['samples']] == list(range(1,447)), 'Route tick coverage')
    text = pinned_source(SOURCES[0]).decode()
    names = {int(i): name for name, i in re.findall(r'// ftCo_MS_(\w+) = (\d+)', text)}
    runs = []
    for row in raw['samples']:
        action = int(row['gameplay']['fighter']['action'],16)
        tick = row['scene_after']
        if runs and runs[-1]['action'] == action:
            runs[-1]['end'] = tick
        else:
            runs.append(dict(start=tick,end=tick,action=action,
                             common_name=names.get(action),first_consumed_raw=row['raw'][:12]))
    jumps = []
    for run in runs:
        if run['action'] != 24:
            continue
        start,end=run['start'],run['end']
        rows=raw['samples'][start-1:end+1]
        jumps.append(dict(kneebend_ticks=[start,end],
            consumed=[dict(tick=r['scene_after'],raw=r['raw'][:12],
                           action=int(r['gameplay']['fighter']['action'],16),
                           self_velocity=r['gameplay']['fighter']['velocity']) for r in rows],
            classification='candidate_only: capture action-scoped fp+2340 flag, jump multiplier and live vertical-velocity attributes'))
    observed={run['action'] for run in runs}
    required={'walk_slow':15,'walk_middle':16,'walk_fast':17,'turn':18,'dash':20,
              'run':21,'run_brake':23,'kneebend':24,'jump_forward':25,
              'jump_backward':26,'fall':29,'landing':42,'platform_pass':244}
    evidence[str(Path(__file__).resolve().relative_to(BASE))]=digest(Path(__file__))
    return dict(schema_version=1,status='movement_fixture_inventory_not_runtime_matrix_validation',
        source_commit='800752fd81d8d6765fc2dc48584e3ded7f353289',
        pinned_source_sha256={p:hashlib.sha256(pinned_source(p)).hexdigest() for p in SOURCES},
        fixture='partmaps-01',ticks=[1,446],action_runs=runs,jump_candidates=jumps,
        named_action_presence={name:dict(action=i,observed=i in observed) for name,i in required.items()},
        next_capture=dict(fixture='unchanged accepted full route',boundaries='completed ticks 1 through final target',
            fighter_ranges={'core':[0,272],'attributes':[272,388],'input_timers':[1560,116],
                'collision':[1776,416],'animation':[2196,28],'damage_jumps':[6184,348],
                'flags':[8728,68],'motion_variables':[9024,172]},
            joint_binding='Read the live 46-entry primary part table and bind all seven JObj ECB references through it; retain full referenced JObjs.',
            stage='Retain slots 199..219 and their nonnull stored JObjs at every boundary.',
            repeat='Strip all added reads to recover complete partmaps-01 packets and retained fields; require fresh 0/100 ms repeat.'),
        remaining=['Walking, Run/RunBrake and Pass do not occur in the accepted route; create separate changed-input fixtures.',
            'Turn/Dash/KneeBend/Jump/Landing action IDs locate candidates; they do not establish per-tick surface/ECB parity.',
            'JumpF/JumpB distinguish facing, not hop height. KneeBend fp+2340 is a short-hop flag; the union must be decoded only in the corresponding action.',
            'The first jump becomes an aerial special immediately; do not infer an observed Jump action at that completed boundary.',
            'Source permits platform drop only under its live platform/input/timer predicates. Absence of Pass in one movie is not proof the course forbids it.',
            'R21 remains in progress; complete movement, input, RNG, observer and reset gates remain.'],
        evidence_sha256=evidence)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    require(not args.output.exists(),'Preserve movement inventories')
    result=inventory()
    with args.output.open('x') as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(status=result['status'],action_runs=len(result['action_runs']),
                         jump_candidates=len(result['jump_candidates']),presence=result['named_action_presence']),indent=2))
