#!/usr/bin/env python3
"""Compare every retained checkpoint/sample across fresh 0/100ms replay boots."""
import argparse
import json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_phase_suffix_v1 import audit as audit_replay
from audit_transition_probe import first_difference


def retained(result):
    return {'samples':result['samples'],'checkpoint_before':result['checkpoint_before'],
            'restore_checkpoints':result['restore_checkpoints'],
            'suffixes':[{'label':s['label'],'samples':s['samples']} for s in result['suffixes']]}


def compare(first,second,control):
    a,aa=audit_replay(first,control);b,ba=audit_replay(second,control)
    require((a['pause_ms'],b['pause_ms'])==(0,100),'Expected0/100ms arms')
    require(a['script_sha256']==b['script_sha256'] and a['stable_executable']==b['stable_executable'],'Runner or installation changed')
    require(a['user_directory']!=b['user_directory'],'Reused user directory')
    difference=first_difference(retained(a),retained(b))
    minimal=None
    if difference and isinstance(difference.get('left'),str):
        try:
            left=bytes.fromhex(difference['left']);right=bytes.fromhex(difference['right'])
            offset=next(i for i,(x,y) in enumerate(zip(left,right)) if x!=y)
            minimal={'byte_offset':offset,'left_byte':left[offset],'right_byte':right[offset]}
        except (ValueError,StopIteration,KeyError):pass
    return {'schema_version':1,'status':'fresh_delayed_replay_pass' if difference is None else 'rejected',
        'scope':'Checkpoint100, full retained checkpoints and three suffix40 arrays across fresh0/100ms boots',
        'runs':{first.name:{'audit':aa,'metadata':{k:v for k,v in a.items() if k not in ('samples','suffixes')}},
                second.name:{'audit':ba,'metadata':{k:v for k,v in b.items() if k not in ('samples','suffixes')}}},
        'first_difference':difference,'minimal_byte_difference':minimal,'sample_or_checkpoint_fields_excluded':[],
        'evidence_sha256':{str(f.relative_to(BASE)):digest(f) for root in (first,second) for f in [*root.glob('*.json'),*root.glob('*.jsonl'),*root.glob('*.dtm'),*root.glob('executed-*.ps1'),*root.joinpath('initial-config').glob('*'),*root.joinpath('User/StateSaves').glob('*')] if f.is_file()}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('first');parser.add_argument('second');parser.add_argument('control')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.output:require(not args.output.exists(),'Preserve existing report')
    report=compare(*(BASE/'local/gdb-r21'/x for x in (args.first,args.second,args.control)))
    if args.output:
        for name in ('audit_replay_delay_v1.py','audit_phase_suffix_v1.py','audit_phase_alignment_v1.py'):
            report['evidence_sha256']['scripts/'+name]=digest(BASE/'scripts'/name)
        args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(report['status'],'first difference:',report['first_difference'])
    if report['status']=='rejected':raise SystemExit(2)

if __name__=='__main__':main()
