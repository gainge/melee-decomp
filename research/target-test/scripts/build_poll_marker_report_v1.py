#!/usr/bin/env python3
"""Preserve repeatable consumed-poll mapping and its explicit marker projection."""
import argparse,json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_poll_marker_v1 import audit

def retained(r):
    return {k:([{x:y for x,y in p.items() if x!='event_range'} for p in r[k]] if k!='samples' else r[k]) for k in ('samples','damage_points','transport_points')}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args();require(not a.output.exists(),'Preserve prior report')
    names=['poll-marker-01','poll-marker-02'];runs=[audit(BASE/'local/gdb-r21'/n) for n in names]
    require(retained(runs[0][0])==retained(runs[1][0]),'Marker retained-field repeat differs')
    require([r['pause_ms'] for r,s in runs]==[0,100] and runs[0][0]['user_directory']!=runs[1][0]['user_directory'],'Fresh delayed repeat required')
    require(runs[0][1]['mapping']==runs[1][1]['mapping'],'Poll mapping repeat differs')
    out={'schema_version':1,'status':'bounded_consumed_poll_mapping_repeat_pass','runs':{},'evidence_sha256':{},'source_sha256':{},
        'retained_repeat_fields':['samples','damage_points','transport_points'],'repeat_exclusions':['event_range offsets; UTC and host metadata'],
        'explanation':{'tick107_poll':3944,'tick108_poll':3945,'tick126_poll':3981,'tick126_entry':41,'tick127_poll':3983,'tick127_entry':42,'claim':'The measured one-poll stride at107→108 explains the later failed linear2-polls/tick prediction. Original126 counterexample and recipe remain unchanged.'},
        'limits':['Marker identifies consumed source polls85..150, not every SI transaction or the host cursor. Hardware scheduling cause of the shorter stride is not directly measured.',
                  'Marker C-stick raw/conditioned bytes differ deliberately. Every retained gameplay/damage field matches the original candidate; unobserved state is outside this result.',
                  'Runtime AnalogMode0x300, Spec5 and origins are sampled, but not all serial modes or controller behavior.',
                  'The measured raw input per gameplay tick is the fixture contract. Original Lua timing and full successful route remain unqualified. No universal2:1 mapping.',
                  'Stable host checks pass with external GPU cache metadata changes and wildcard debugger listener. No prompt interaction or firewall changes.']}
    for name,(r,summary) in zip(names,runs):
        root=BASE/'local/gdb-r21'/name
        out['runs'][name]={'metadata':{k:v for k,v in r.items() if k not in ('samples','damage_points','transport_points')},'audit':summary,
            'command_windows':f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\\Users\\gaing\\Documents\\GitHub\\melee-decomp\\research\\target-test\\scripts\\run_gdb_poll_marker_v1.ps1" -Trial {name} -Connected -FixedRTC -CPUCore 1 -MovieName pichu-poll-marker-v1.dtm -Count 180 -PauseMs {r["pause_ms"]} -MaxSeconds 600 -StopWaitSeconds 120'}
        for f in [*root.glob('*.json'),*root.glob('*.jsonl'),*root.glob('*.dtm'),*root.glob('executed-*.ps1'),*root.joinpath('initial-config').glob('*')]:
            if f.is_file():out['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    for name in ['make_poll_marker_v1.py','run_gdb_poll_marker_v1.ps1','audit_poll_marker_v1.py','test_poll_marker_v1.py','build_poll_marker_report_v1.py']:
        f=BASE/'scripts'/name;out['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    for name in ['pichu-poll-marker-v1.dtm','pichu-poll-marker-v1.json']:
        f=BASE/'local/gdb-r21'/name;out['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    f=BASE/'experiments/poll-marker-contract-v1.json';out['evidence_sha256'][str(f.relative_to(BASE))]=digest(f);out['source_sha256']=json.loads(f.read_text())['source_sha256']
    for key,value in out['source_sha256'].items():require(digest(BASE.parents[1]/key)==value,'Pinned source changed')
    f=BASE/'experiments/reference-traces-v2.json';out['evidence_sha256'][str(f.relative_to(BASE))]=digest(f)
    for entry in json.loads(f.read_text())['reports']:
        f=BASE/entry['path'];require(digest(f)==entry['sha256'],'Prior report changed')
        for rel,value in json.loads(f.read_text())['evidence_sha256'].items():require(digest(BASE/rel)==value,'Prior evidence changed')
        out['evidence_sha256'][entry['path']]=digest(f)
    out['movie_command_wsl']='.venv/bin/python -B research/target-test/scripts/make_poll_marker_v1.py --base research/target-test/local/gdb-r21/pichu-route-candidate-v1.dtm --output research/target-test/local/gdb-r21/pichu-poll-marker-v1.dtm'
    a.output.write_text(json.dumps(out,indent=2)+'\n');print('Preserved marker mapping repeat:',a.output)
if __name__=='__main__':main()
