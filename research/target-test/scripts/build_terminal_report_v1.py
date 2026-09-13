#!/usr/bin/env python3
"""Build immutable natural-failure and observation-control evidence."""
import argparse
import json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_terminal_v1 import compare,retained_exports
from audit_transition_probe import first_difference

def retained_trace(r):
    return {'samples':r['samples'],'terminal_samples':[{k:v for k,v in x.items() if k not in ('event_range','row_event_range')} for x in r['terminal_samples']],
        'terminal_points':[{k:v for k,v in x.items() if k!='event_range'} for x in r['terminal_points']],'export_points':retained_exports(r)}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);a=p.parse_args();require(not a.output.exists(),'Preserve existing report')
    names=['terminal-trace-01','terminal-endpoint-01','terminal-trace-02'];paths=[BASE/'local/gdb-r21'/n for n in names]
    runs,diffs=compare(paths);require(all(d is None for d in diffs),'Export divergence: '+str(diffs))
    require([(r['observation'],r['pause_ms']) for r,s in runs]==[('Trace',0),('Endpoint',0),('Trace',100)],'Unexpected comparison arms')
    diff=first_difference(retained_trace(runs[0][0]),retained_trace(runs[2][0]));require(diff is None,'Fresh delayed trace divergence: '+str(diff))
    require(len({r['user_directory'] for r,s in runs})==3 and len({r['script_sha256'] for r,s in runs})==1,'Fresh same-runner trials required')
    report={'schema_version':1,'status':'bounded_natural_failure_export_and_observer_control_pass','runs':{},'evidence_sha256':{},'accepted_evidence_preservation':{},
        'comparison':{'export_first_differences':diffs,'delayed_trace_first_difference':diff,'retained_fields_excluded':[],
            'metadata_excluded':'UTC/host diagnostics and raw packet offsets are not gameplay fields; every retained result byte, including padding, is compared.'},
        'measured_contract':{'dead_down_and_stock_exhaustion_completed_tick':176,'outcome_completed_tick':177,'outcome_poll_raw_counters':[176,176,176],
            'frozen_and_exported_match_frame':52,'first_timer_tick':125,'last_timer_increment_tick':176,'raw_scene_counters_at_export':[290,290,290],
            'interpretation':'The scene callback handles outcome before the processing tick counter increments. The exported result retains timer52 despite later scene/render progression; export counters are not the score.'},
        'limitations':['Natural game-over with ten targets remaining, not successful target completion.',
            'One pinned Pichu/CPUCore1/movie path; no cross-core/build or broad hitlag/pause/input coverage.',
            'Endpoint arm has no stops between course setup and VS exit, but still has debugger navigation and common endpoint reads. Not full uninstrumented equivalence.',
            'Source-linked original instructions and complete result records are verified; not full dynamic fighter/physics snapshot closure.',
            'Stable installation/default configuration/save checks pass; wildcard listener, existing Public Allow rules and external GPU cache metadata remain limitations. No firewall/prompt actions.']}
    for path,(r,s) in zip(paths,runs):
        report['runs'][path.name]={'metadata':{k:v for k,v in r.items() if k not in ('samples','terminal_samples','terminal_points','export_points')},'audit':s,
            'command_windows':f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\run_gdb_terminal_v1.ps1" -Trial {path.name} -Observation {r["observation"]} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-transition-x-v3.dtm -Count 160 -PauseMs {r["pause_ms"]} -MaxSeconds 600 -StopWaitSeconds 120'}
        for f in [*path.glob('*.json'),*path.glob('*.jsonl'),*path.glob('*.dtm'),*path.glob('executed-*.ps1'),*path.joinpath('initial-config').glob('*')]:
            if f.is_file():report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    for name in ['run_gdb_terminal_v1.ps1','audit_terminal_v1.py','test_terminal_v1.py','build_terminal_report_v1.py','audit_stable_host_v1.py','audit_completed_observer_v1.py']:
        report['evidence_sha256']['scripts/'+name]=digest(BASE/'scripts'/name)
    for f in [BASE/'experiments/terminal-contract-v1.json',BASE/'experiments/reference-traces.json']:
        report['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    index=json.loads((BASE/'experiments/reference-traces.json').read_text())
    for row in index['reports']:
        f=BASE/row['path'];require(digest(f)==row['sha256'],'Index identity mismatch')
        manifest=json.loads(f.read_text())['evidence_sha256'];require(all(digest(BASE/rel)==h for rel,h in manifest.items()),'Prior evidence changed: '+f.name)
        report['accepted_evidence_preservation'][f.name]={'entries_verified':len(manifest),'all_equal':True}
        report['evidence_sha256'][row['path']]=digest(f)
    a.output.write_text(json.dumps(report,indent=2)+'\n')
    print('Accepted natural-failure trace0/100ms and zero-interior endpoint, every retained export field equal; wrote',a.output)

if __name__=='__main__':main()
