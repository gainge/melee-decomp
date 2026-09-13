#!/usr/bin/env python3
"""Audit each suffix against its raw packets and an uninterrupted control."""
import argparse
import json
import shutil
import tempfile
from pathlib import Path
from audit_gdb_inputs import BASE, require
from audit_phase_alignment_v1 import audit as audit_phase
from audit_stable_probe import audit as audit_stable
from audit_transition_probe import audit as audit_transition, transitions, first_difference


def audit(path,control_path):
    result,summary=audit_phase(path)
    require(result['status']=='phase_suffix_observed','Incomplete replay trial')
    control,control_audit=audit_stable(control_path,action=True)
    require(result['movie_sha256']==control['movie_sha256'],'Different control movie')
    require(len(result['suffixes'])==3 and [s['label'] for s in result['suffixes']]==['initial','replay-1','replay-2'],'Missing replay arms')
    require(summary['checkpoint_all_retained_fields_equal'] and summary['exact_boundary_restored'],'Checkpoint restore failed')
    events=json.loads((path/'rsp-events.json').read_text())
    ranges=summary['capture_audit_projection']['raw_event_ranges_half_open']
    prelude=[e for a,b in ranges for e in events[a:b]]
    suffix_audits=[]
    for suffix in result['suffixes']:
        require(len(suffix['samples'])==40,'Incomplete forty-tick suffix')
        a,b=suffix['event_start'],suffix['event_end']
        require(0<a<b<=len(events) and a%2==b%2==0,'Invalid suffix packet range')
        rows=result['samples']+suffix['samples']
        found=transitions(rows)
        projected=dict(result,status='pichu_paired_input_capture_pass',samples=rows,tick_budget=140,
                       first_hud_tick=found['first_hud_tick'],first_timer_tick=found['first_timer_tick'])
        with tempfile.TemporaryDirectory(prefix='r21-suffix-audit-') as temp:
            view=Path(temp)
            (view/'result.json').write_text(json.dumps(projected))
            (view/'rsp-events.json').write_text(json.dumps(prelude+events[a:b]))
            shutil.copyfile(path/'input.dtm',view/'input.dtm')
            _,details=audit_transition(view,action=True)
        difference=first_difference(rows,control['samples'])
        require(difference is None,'Suffix/control divergence: '+str(difference))
        require(details['edges']=={'press_ticks':[126],'hold_ticks':list(range(127,136)),'release_ticks':[136]},'Unexpected post-save edge alignment')
        suffix_audits.append({'label':suffix['label'],'source_event_range_half_open':[a,b],
             'audit_view':'Actual prelude100 packet ranges plus this arm suffix40; raw files unchanged',
             'all_140_retained_samples_equal_to_uninterrupted_control':True,'first_difference':difference,
             'input_and_timer_audit':details})
    summary['suffixes']=suffix_audits
    summary['uninterrupted_control']={'trial':control_path.name,'audit':control_audit,'sample_count':140}
    summary['scope']='One post-save X edge and retained state over ticks101-140; not full snapshot closure or observer qualification'
    return result,summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial');parser.add_argument('control')
    args=parser.parse_args()
    _,summary=audit(BASE/'local/gdb-r21'/args.trial,BASE/'local/gdb-r21'/args.control)
    print(json.dumps(summary,indent=2))

if __name__=='__main__':main()
