#!/usr/bin/env python3
"""Audit actual movie-delivered X edges, keeping poll/tick alignment unqualified."""
import argparse,json,struct
from pathlib import Path
from audit_gdb_inputs import BASE,audit,digest,require

def validate_edges(rows):
    previous=0;presses=holds=releases=0
    for row in rows:
        raw=bytes.fromhex(row['raw']);button=int.from_bytes(raw[:2],'big')
        require(button in (0,1024) and raw[2:11]==bytes(9),'Unexpected controller-0 raw input')
        for name in ('master','game'):
            held,last,pressed,repeat,released=struct.unpack_from('>5I',bytes.fromhex(row[name]))
            require((held,last,pressed,released)==(button,previous,button&~previous,previous&~button),'Wrong conditioned button/edge sequence')
        presses+=button==1024 and previous==0
        holds+=button==previous==1024
        releases+=button==0 and previous==1024
        previous=button
    require((presses,holds,releases)==(3,3,3),'Expected three observed press/hold/release cycles')
    return {'presses':presses,'holds':holds,'releases':releases}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path);a=p.parse_args()
    paths=[BASE/'local/gdb-r21'/x for x in ('movie-01','movie-02')]
    runs=[audit(x,expected_status='startup_movie_input_capture_pass',neutral=False) for x in paths]
    counts=[validate_edges(x['samples']) for x in runs]
    require(runs[0]['samples']==runs[1]['samples'],'Movie repeat/pause divergence')
    require(runs[0]['movie_sha256']==runs[1]['movie_sha256'],'Different movie inputs')
    files={str(f.relative_to(BASE)):digest(f) for x in paths for f in [x/'result.json',x/'rsp-events.json',x/'input.dtm',*x.joinpath('initial-config').glob('*')] if f.is_file()}
    report={'schema_version':1,'status':'bounded_movie_edge_capture_pass','scope':'Two original-DOL startup 12-tick traces, neutral/X input; no Target Test or complete input scheduling claim','observed_edges':counts,'all_sample_fields_equal':True,'pause_ms':[x['pause_ms'] for x in runs],'runs':runs,'evidence_sha256':files,'limitations':['Movie record index is not yet mapped uniquely to consumed gameplay ticks','Startup mode40 only, no fighter/action/completion validation','No axes, triggers or other button coverage','Synthetic header bounds are not timing measurements','No complete observer nonperturbation or native simulation claim']}
    if a.output:a.output.write_text(json.dumps(report,indent=2)+'\n')
    print('Audited two equal 12-tick traces: three press/hold/release cycles per run; no ignored state fields.')
if __name__=='__main__':main()
