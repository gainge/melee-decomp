#!/usr/bin/env python3
"""Freeze phase-local hitbox provenance on the accepted full-route repeats."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_gameplay_phases_v1 import audit
from phase_hit_provenance_v1 import view,LIMITS
from phase_hit_controls_v1 import controls
from hit_flag_v1 import verify_binary


def prior():
    p=BASE/'experiments/reference-traces-v17.json';index=json.loads(p.read_text());evidence={str(p.relative_to(BASE)):digest(p)};count=0
    for entry in index['reports']:
        p=BASE/entry['path'];require(digest(p)==entry['sha256'],'Prior report changed: '+entry['path']);evidence[entry['path']]=entry['sha256']
        for rel,sha in json.loads(p.read_text()).get('evidence_sha256',{}).items():require(digest(BASE/rel)==sha,'Prior evidence changed: '+rel);count+=1
    require(count==index['evidence_map_entries_verified'],'Prior evidence count differs')
    return evidence,dict(reports=len(index['reports']),overlapping_evidence_entries=count)


def summary(value):
    refs=[s['reference'] for p in value for h in p['hitboxes'] for s in h.get('victims',[]) if s.get('reference')]
    return dict(phases=len(value),active_hitboxes=sum('joint' in h for p in value for h in p['hitboxes']),victim_references=len(refs),lifetime_counts=dict(Counter(r['lifetime'] for r in refs)),insertion_events=sorted({r['insertion_event'] for r in refs}),target_aliases=sorted({r['target_alias'] for r in refs}),partial_value_sha256=hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest())


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args();require(not args.output.exists(),'Preserve accepted reports')
    evidence,old=prior();names=['gameplay-phases-01','gameplay-phases-02'];runs=[audit(BASE/'local/gdb-r21'/name) for name in names];views=[view(raw) for raw,s in runs]
    require(views[0]==views[1],'Complete phase hit views differ');checked=controls(runs[0][0]);source=verify_binary()
    result=dict(schema_version=1,status='bounded_phase_hit_joint_flag_and_victim_provenance_repeat_pass',prior_corpus_verified=old,runs={name:summary(v) for name,v in zip(names,views)},original_binary_flag=source,complete_partial_view_difference=None,controls=checked,projection=views[0],limits=LIMITS+['No new guest observation was added for this projection. Its source captures retain the exact full phase-state streams and incremental observer controls qualified by the parent report.', 'R21 remains in progress; full item fields, broader fixture/input/RNG/observer/reset coverage and native fidelity remain separate requirements.'],next_bounded_step='Finish the in-flight full Item/root-joint capture and qualify its old-phase recovery and fresh delayed repeat; preserve timeout/rejection evidence. Then extend movement/projectile-hit coverage and other outstanding R21 gates.',evidence_sha256=evidence)
    for name in names:
        for file in ('result.json','rsp-events.json'):
            p=BASE/'local/gdb-r21'/name/file;evidence[str(p.relative_to(BASE))]=digest(p)
    for pattern in ('phase_hit_*_v1.py','build_phase_hit_report_v1.py','test_phase_hits_v1.py'):
        for p in (BASE/'scripts').glob(pattern):evidence[str(p.relative_to(BASE))]=digest(p)
    prior()
    with args.output.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(status=result['status'],summary=summary(views[0]),controls=checked),indent=2))


if __name__=='__main__':main()
