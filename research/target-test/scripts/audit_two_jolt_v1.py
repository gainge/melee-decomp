#!/usr/bin/env python3
"""Audit the standing two-jolt fixture and added allocation observer parity."""
import argparse
import hashlib
import json
import struct

from audit_gdb_inputs import BASE,digest,require
from audit_invocation_v1 import event_packets as invocation_packets
from audit_item_lifetimes_v1 import point_packets,shifted,strip_ranges
from audit_joint_bindings_v1 import joint_point
from audit_null_audio_v1 import config,validate_audio_log
from audit_route_geometry_v1 import geometry,item_reads
from audit_scheduler_v1 import event_packets as scheduler_packets,graph_packets
from audit_stable_host_v1 import audit_host
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from make_two_jolt_movie_v1 import build
from pause_paired_v1 import paired_rows
from project_reference_v1 import SECTIONS,pinned_source

SHARED=(*SECTIONS,'joint_points','lifecycle_points','lifecycle_boundaries','lifecycle_control_ranges','lifecycle_window',
        'scheduler_points','scheduler_events','scheduler_control_ranges')


def common(path):
    raw=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text());stream=pairs(events)
    require(raw['runner_version']=='two-jolt-v1' and raw['status']=='two_jolt_horizon_observed' and len(raw['samples'])==300,'Incomplete allocation horizon')
    require(raw['observation'] in ('Control','Trace') and raw['terminal_trigger'] is None and not raw['terminal_points'] and not raw['export_points'],'Unexpected allocation arm/outcome')
    require(digest(path/'executed-runner.ps1')==digest(BASE/'scripts/run_gdb_two_jolt_v1.ps1'),'Allocation runner changed');host=audit_host(path,raw)
    oldpath=BASE/'local/gdb-r21/invocation-01';old=json.loads((oldpath/'result.json').read_text())
    oldreport=json.loads((BASE/'experiments/invocation-validation-v1.json').read_text())
    for name in ('result.json','rsp-events.json'):require(digest(oldpath/name)==oldreport['evidence_sha256'][str((oldpath/name).relative_to(BASE))],'Invocation control changed')
    require(first_difference(raw['samples'][:176],old['samples'][:176]) is None,'Unchanged allocation prefix differs')
    cut=raw['scheduler_control_ranges'][0]['event_range'][1];oldcut=old['invocation_control_ranges'][0]['event_range'][0]
    require(stream[:cut//2]==pairs(json.loads((oldpath/'rsp-events.json').read_text())[:oldcut]),'Original pre-intervention packet prefix differs')
    expected,recipe=build((BASE/'local/gdb-r21/pichu-route-aligned-v1.dtm').read_bytes())
    require((path/'input.dtm').read_bytes()==expected and digest(path/'input.dtm')==raw['movie_sha256'],'Allocation movie changed')
    require(json.loads((path/'two-jolt-recipe.json').read_text())==recipe and digest(path/'two-jolt-recipe.json')==raw['two_jolt_recipe_sha256'],'Allocation recipe changed')
    for key in ('cpu_core','cpu_thread','fixed_rtc','connected_requested','advance_mode','stable_executable','recipe_sha256','alignment_recipe_sha256','binding_control_sha256','audio_backend_requested'):
        require(raw[key]==old[key],'Allocation fixture/settings differs')
    for name,key in [('route-recipe.json','recipe_sha256'),('alignment-recipe.json','alignment_recipe_sha256')]:require(digest(path/name)==raw[key],'Copied recipe differs')
    for name in ('Dolphin.ini','Logger.ini','GCPadNew.ini'):
        require((path/'initial-config'/name).read_text().replace(path.name,'TRIAL')==(oldpath/'initial-config'/name).read_text().replace(oldpath.name,'TRIAL'),'Initial settings differ')
    final,prev=config(path/'User/Config/Dolphin.ini'),config(oldpath/'User/Config/Dolphin.ini')
    for section,key in [('DSP','Backend'),('DSP','DSPThread'),('DSP','EnableJIT'),('Core','DSPHLE')]:require(final.get(section,key,fallback=None)==prev.get(section,key,fallback=None),'DSP settings differ')
    validate_audio_log((path/'User/Logs/dolphin.log').read_text())
    contract=json.loads((BASE/'experiments/allocation-contract-v1.json').read_text())
    for rel,h in contract['pinned_source_sha256'].items():require(hashlib.sha256(pinned_source(rel)).hexdigest()==h,'Pinned allocation source differs')
    dol=(BASE.parents[1]/'orig/GALE01/sys/main.dol').read_bytes();require(hashlib.sha1(dol).hexdigest()==contract['original_dol_sha1'],'Original DOL differs')
    def dol_word(value):
        addr=int(value,16) if isinstance(value,str) else value;found=[]
        for off,base,size in zip(struct.unpack('>18I',dol[:72]),struct.unpack('>18I',dol[72:144]),struct.unpack('>18I',dol[144:216])):
            if base<=addr<=base+size-4:found.append(dol[off+addr-base:off+addr-base+4].hex())
        require(len(found)==1,'Unmapped instruction');return found[0]
    life_sites=json.loads((BASE/'experiments/item-lifetimes-contract-v1.json').read_text())['sites']
    sched_sites=json.loads((BASE/'experiments/scheduler-contract-v1.json').read_text())['sites']
    call_sites=json.loads((BASE/'experiments/invocation-contract-v1.json').read_text())['sites']
    for site_set in (life_sites,sched_sites,call_sites):
        for pc,s in site_set.items():
            require(dol_word(pc)==s['instruction'],'Stop instruction differs')
            if s.get('resume_instruction'):require(dol_word(s['resume'])==s['resume_instruction'],'Resume instruction differs')
    ranges=[];rows=raw['samples'];geos={p['tick']:p for p in raw['geometry_points']}
    require(list(geos)==[1,*range(85,301)],'Allocation geometry coverage')
    for p in raw['geometry_points']:geometry(p,events);ranges.append(p['event_range'])
    require(len(raw['joint_points'])==len(geos),'Allocation joint coverage')
    for p in raw['joint_points']:joint_point(p,rows[p['tick']-1],geos[p['tick']],events);ranges.append(p['event_range'])
    for p in raw['lifecycle_points']:point_packets(p,stream,life_sites,rows[153]['gameplay']['fighter_pointer'],dol_word);ranges.append(p['event_range'])
    require(raw['lifecycle_window']==[154,300] and [p['tick'] for p in raw['lifecycle_boundaries']]==list(range(154,301)),'Allocation lifecycle coverage')
    for p in raw['lifecycle_boundaries']:
        lo,hi=p['event_range'];require(stream[lo//2:hi//2]==[('m804d6d10,4',p['next_serial'])],'Serial boundary packets differ');ranges.append(p['event_range'])
    require([p['enabled'] for p in raw['lifecycle_control_ranges']]==[True,False],'Lifecycle control coverage')
    for p in raw['lifecycle_control_ranges']:
        lo,hi=p['event_range'];op='Z' if p['enabled'] else 'z';require(stream[lo//2:hi//2]==[(op+'0,'+pc+',4','ok') for pc in life_sites],'Lifecycle control packets differ');ranges.append(p['event_range'])
    for p in raw['scheduler_points']:graph_packets(p,stream);ranges.append(p['event_range'])
    for p in raw['scheduler_events']:scheduler_packets(p,stream,sched_sites);ranges.append(p['event_range'])
    for p in raw['scheduler_control_ranges']:
        lo,hi=p['event_range'];op='Z' if p['enabled'] else 'z';require(p['phase'] in ('gameplay','expansion') and stream[lo//2:hi//2]==[(op+'0,'+pc+',4','ok') for pc in sched_sites],'Scheduler control differs');ranges.append(p['event_range'])
    for p in raw['invocation_events']:invocation_packets(p,stream,call_sites);ranges.append(p['event_range'])
    for p in raw['invocation_control_ranges']:
        lo,hi=p['event_range'];op='Z' if p['enabled'] else 'z';require(stream[lo//2:hi//2]==[(op+'0,'+pc+',4','ok') for pc in call_sites],'Invocation controls differ');ranges.append(p['event_range'])
    for p in raw['boundary_points']:
        lo,hi=p['event_range'];require(stream[lo//2:hi//2]==[('m8049e74c,4',p['stage_flags']),('m80453108,8',p['stock_stats'])],'Boundary packets differ');ranges.append(p['event_range'])
    require(len(raw['damage_points'])==2*len(raw['damage_event_ranges']),'Damage event coverage')
    for p in raw['damage_points']:
        lo,hi=p['event_range'];req=[('p40',p['pc']),('m'+p['pc']+',4',dol_word(p['pc'])),('p3',p['r3'].lower()),('p43',p['lr'].lower()),
            ('m80479d58,c',p['counters']),('m8049ed9a,4',p['targets']),('m8049e74c,4',p['stage_flags']),('m8046b6a0,30',p['match']),('m80479d30,6',p['route'])]
        require(stream[lo//2:hi//2]==req,'Damage payload association differs')
    for p in raw['damage_geometry']:
        lo,hi=p['event_range'];require(stream[lo//2:hi//2]==item_reads(p['item']),'Damage geometry differs')
    ranges+=raw['damage_event_ranges'];ranges.sort();paired_rows(raw,pairs(strip_ranges(events,ranges)))
    recipe=json.loads((path/'route-recipe.json').read_text());bits={'A':256,'B':512,'X':1024,'Y':2048,'Z':16,'L':64,'R':32,'S':4096}
    for tick,r in enumerate(rows[84:],85):
        e=recipe['expanded_entries'][tick-85] if tick<=176 else {'buttons':'B' if tick in (178,238) else '', 'axes':[128]*4};button=sum(bits[x] for x in e['buttons'])
        require(r['raw'][:12]==(button.to_bytes(2,'big')+bytes((a-128)%256 for a in e['axes'])).hex(),'Allocation consumed input differs from candidate')
    require(raw['input_first_difference'] is None and raw['input_prediction_count']==216,'Input prediction metadata differs')
    require(not raw['invocation_events'] and not raw['invocation_control_ranges'],'Allocation fixture unexpectedly traces invocation')
    expected_controls=[('gameplay',True),('gameplay',False)]+([('expansion',True),('expansion',False)] if raw['observation']=='Trace' else [])
    require([(p['phase'],p['enabled']) for p in raw['scheduler_control_ranges']]==expected_controls,'Allocation observation controls differ')
    require([p['tick'] for p in raw['scheduler_points']]==[154,157,168,176,180,200,220,240,260,280,300],'Allocation graph coverage')
    for p in raw['scheduler_events']:
        controls=raw['scheduler_control_ranges'];pred=int(p['counters'][:8],16)
        pair=controls[:2] if pred<180 else controls[2:]
        require(len(pair)==2 and pair[0]['event_range'][1]<=p['event_range'][0]<p['event_range'][1]<=pair[1]['event_range'][0],'Scheduler event outside armed window')
    from two_jolt_timeline_v1 import timeline
    sequence=timeline(raw)
    return raw,events,{'status':'bounded_two_jolt_common_audit_pass','host':host,'sequence':sequence,'prefix_ticks_equal':176,'prefix_rsp_pairs_equal':cut//2,
        'created_item_events':sum(p['kind']=='item_identity_initialized' for p in raw['lifecycle_points'])}


def audit(path,control_path=None):
    raw,events,out=common(path)
    if raw['observation']=='Trace':
        require(control_path is not None,'Trace needs the independent Control');control=json.loads((control_path/'result.json').read_text())
        require(control['observation']=='Control' and control['status']=='two_jolt_horizon_observed' and raw['repeat_control_sha256']==digest(control_path/'result.json'),'Wrong allocation control')
        added_events=[p for p in raw['scheduler_events'] if int(p['counters'][:8],16)>=180]
        added_controls=[p for p in raw['scheduler_control_ranges'] if p['phase']=='expansion']
        ranges=sorted(p['event_range'] for p in added_events+added_controls);stripped=strip_ranges(events,ranges)
        require(first_difference(pairs(json.loads((control_path/'rsp-events.json').read_text())),pairs(stripped)) is None,'Shared allocation stream differs after scheduler stripping')
        shared={k:raw[k] for k in SHARED}
        shared['scheduler_events']=[p for p in raw['scheduler_events'] if int(p['counters'][:8],16)<180]
        shared['scheduler_control_ranges']=[p for p in raw['scheduler_control_ranges'] if p['phase']=='gameplay']
        require(first_difference({k:control[k] for k in SHARED},shifted(shared,ranges)) is None,'Shared allocation fields/packet association differ')
        out.update(added_rsp_pairs=(len(events)-len(stripped))//2,shared_rsp_difference=None,shared_fields_difference=None)
    return raw,out


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');p.add_argument('--control');a=p.parse_args()
    _,out=audit(BASE/'local/gdb-r21'/a.trial,BASE/'local/gdb-r21'/a.control if a.control else None)
    print(json.dumps({k:v for k,v in out.items() if k not in ('host','invocation')},indent=2))


if __name__=='__main__':main()
