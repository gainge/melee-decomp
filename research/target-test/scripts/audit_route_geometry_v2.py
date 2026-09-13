#!/usr/bin/env python3
"""Audit additional geometry against packets and the immutable failed-route prefix."""
import argparse,json,shutil,struct,tempfile
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_route_extent_v1 import audit_capture
from audit_terminal_v1 import pairs
from audit_stable_host_v1 import audit_host
from audit_css_probe import pointer
from make_route_alignment_v1 import build as build_alignment
from audit_transition_probe import first_difference


def item_reads(item):
    gp=item['gobj_pointer'];ip=item['item_pointer'];pointer(gp,56);pointer(ip,4044)
    g=bytes.fromhex(item['gobj']);head=bytes.fromhex(item['item_header'])
    require(len(g)==56 and g[:3]==bytes.fromhex('000609') and g[7]==6,'Wrong item object kind')
    require(g[44:48].hex()==ip and head[4:8].hex()==gp,'Item pointer/backlink mismatch')
    requests=[('m'+gp+',38',item['gobj']),('m'+ip+',58',item['item_header'])]
    if int.from_bytes(head[16:20],'big')==209:
        requests += [('m'+format(int(ip,16)+3540,'x')+',4',item['target_joint']),('m'+format(int(ip,16)+2760,'x')+',8c',item['hurt_capsules'])]
    else:require('target_joint' not in item and 'hurt_capsules' not in item,'Non-target has target payload')
    return requests


def geometry(point,events):
    lo,hi=point['event_range'];actual=pairs(events[lo:hi]);table=point['list_table_pointer'];pointer(table,40)
    expected=[('m804d782c,4',table),('m'+format(int(table,16)+36,'x')+',4',point['list_head_pointer']),('m8049ec64,54',point['stage_target_slots'])]
    slots=bytes.fromhex(point['stage_target_slots']);require(len(slots)==84,'Incomplete target slots')
    slot_map={slots[i:i+4].hex():199+i//4 for i in range(0,84,4) if slots[i:i+4]!=bytes(4)}
    require(len(slot_map)==10,'Wrong target stage slot mapping')
    current=point['list_head_pointer'];previous='00000000';seen=set();targets=[]
    for item in point['items']:
        gp=item['gobj_pointer'];require(gp==current and gp not in seen,'Item traversal discontinuity/cycle');seen.add(gp)
        require(item['gobj'][24:32]==previous,'Item prev-link mismatch');expected+=item_reads(item)
        previous=gp;current=item['gobj'][16:24]
        if 'target_joint' in item:
            require(item['target_joint'] in slot_map,'Target joint not in stage slots')
            head=bytes.fromhex(item['item_header']);targets.append({'slot':slot_map[item['target_joint']],'gobj':gp,'item':item['item_pointer'],'position':list(struct.unpack('>3f',head[76:88])),'position_hex':head[76:88].hex()})
    require(current=='00000000' and len(seen)<=64,'Incomplete/oversized item traversal')
    fp=point['fighter_pointer'];pointer(fp,9196);f=int(fp,16)
    expected += [('m'+format(f+2324,'x')+',4e0',point['fighter_hit_capsules']),('m'+format(f+44,'x')+',8',point['fighter_facing']),('m'+format(f+224,'x')+',4',point['fighter_ground_air'])]
    require(actual==expected,'Geometry packet/metadata mismatch')
    return targets


def audit(path):
    r=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text());pairs(events)
    require(r['status'] in ('route_geometry_observed','route_geometry_input_prediction_mismatch') and r['runner_version']=='route-geometry-v2','Incomplete original geometry probe');host=audit_host(path,r)
    source=BASE/'local/gdb-r21/route-extent-01/result.json';require(digest(source)==r['route_control_sha256'],'Failed route control changed');control=json.loads(source.read_text())
    n=len(r['samples']);require(125<=n<=180 and r['samples'][:125]==control['samples'][:125],'Adjusted route changed first125')
    expected_movie,alignment=build_alignment((source.parent/'input.dtm').read_bytes());require((path/'input.dtm').read_bytes()==expected_movie and digest(path/'input.dtm')==r['movie_sha256']==alignment['movie_sha256'],'Adjusted movie changed')
    require(json.loads((path/'alignment-recipe.json').read_text())==alignment and digest(path/'alignment-recipe.json')==r['alignment_recipe_sha256'],'Alignment recipe changed')
    require(digest(path/'route-recipe.json')==r['recipe_sha256']==control['recipe_sha256'],'Recipe changed')
    for name in ('Dolphin.ini','GCPadNew.ini'):
        require((path/'initial-config'/name).read_text().replace(path.name,'route-extent-01')==(source.parent/'initial-config'/name).read_text(),'Settings differ beyond trial paths')
    contract=json.loads((BASE/'experiments/route-geometry-contract-v1.json').read_text())
    for key,value in contract['source_sha256'].items():require(digest(BASE.parents[1]/key)==value,'Geometry source changed')
    require([p['tick'] for p in r['geometry_points']]==[1,*range(85,n+1)],'Missing geometry window')
    snapshots=[];excluded=list(r['damage_event_ranges'])
    for p in r['geometry_points']:
        targets=geometry(p,events);tick=p['tick'];require(p['fighter_pointer']==r['samples'][tick-1]['gameplay']['fighter_pointer'],'Wrong fighter geometry object')
        require(len(targets)==int(r['samples'][tick-1]['gameplay']['targets'][4:],16),'Live item count differs from target counter')
        snapshots.append({'tick':tick,'targets':targets});excluded.append(p['event_range'])
    strip=lambda ps:[{k:v for k,v in p.items() if k!='event_range'} for p in ps]
    require(strip(r['boundary_points'][:125])==strip(control['boundary_points'][:125]),'Prelude boundary flags/stocks changed')
    require(len(r['boundary_points'])==n,'Missing boundaries')
    for p in r['boundary_points']:
        lo,hi=p['event_range'];require(pairs(events[lo:hi])==[('m8049e74c,4',p['stage_flags']),('m80453108,8',p['stock_stats'])],'Boundary packet mismatch');excluded.append(p['event_range'])
    hits=[];require(len(r['damage_geometry'])==len(r['damage_event_ranges'])==len(r['damage_points'])//2<=10,'Missing target identities')
    for p in r['damage_geometry']:
        lo,hi=p['event_range'];item=p['item'];require(pairs(events[lo:hi])==item_reads(item),'Damage geometry packet mismatch')
        point=r['damage_points'][p['point_index']];require(point['label']=='damage_callback_entry' and point['r3'].lower()==item['gobj_pointer'],'Damage object mismatch')
        tick=int(point['counters'][:8],16)+1;previous=next(x for x in snapshots if x['tick']==tick-1)
        target=next(x for x in previous['targets'] if x['gobj']==item['gobj_pointer']);hits.append({'observed_hit_order':len(hits)+1,'tick':tick,'slot':target['slot'],'gobj':item['gobj_pointer'],'position_at_callback':list(struct.unpack('>3f',bytes.fromhex(item['item_header'])[76:88]))})
    words={'802d85f4':'7c0802a6','802d8604':'38600001'}
    for p in r['damage_points']:
        lo,hi=p['event_range'];actual=pairs(events[lo:hi]);require(len(actual)==len(dict(actual)),'Duplicate damage point reads')
        expected={'p40':p['pc'],'m'+p['pc']+',4':words[p['pc']],'p3':p['r3'],'p43':p['lr'],'m80479d58,c':p['counters'],'m8049ed9a,4':p['targets'],'m8049e74c,4':p['stage_flags'],'m8046b6a0,30':p['match'],'m80479d30,6':p['route']}
        require(dict(actual)=={k:v.lower() for k,v in expected.items()},'Damage point packet mismatch')
    for i,(before,after) in enumerate(zip(r['damage_points'][::2],r['damage_points'][1::2])):
        require(before['targets']==f'000a{10-i:04x}' and after['targets']==f'000a{9-i:04x}','Incorrect target decrement')
        require(before['counters']==after['counters'] and before['match']==after['match'],'Damage changed scheduler/timer during synchronous call')
        require(len(set(struct.unpack('>3I',bytes.fromhex(before['counters']))))==1,'Wrong damage boundary')
    for tick,(row,p) in enumerate(zip(r['samples'],r['boundary_points']),1):
        remaining=10-sum(h['tick']<=tick for h in hits)
        require(p['tick']==tick and row['gameplay']['targets']==f'000a{remaining:04x}','Target counter not explained by callback events')
        require(bool(int(p['stage_flags'],16)&32)==(remaining==0),'Stage completion flag mismatch')
    recipe=json.loads((path/'route-recipe.json').read_text());bits={'A':256,'B':512,'X':1024,'Y':2048,'Z':16,'L':64,'R':32,'S':4096};mismatch=None
    for tick,row in enumerate(r['samples'][84:],85):
        entry=recipe['expanded_entries'][tick-85];button=sum(bits[x] for x in entry['buttons']);expected_raw=button.to_bytes(2,'big')+bytes((x-128)%256 for x in entry['axes'])
        if expected_raw.hex()!=row['raw'][:12]:
            mismatch={'tick':tick,'source_entry_one_based':tick-84,'expected_raw_prefix':expected_raw.hex(),'actual_raw_prefix':row['raw'][:12]};break
    require(r['input_prediction_count']==n-84 and r['input_first_difference']==mismatch,'Input prediction metadata mismatch')
    require((mismatch is None and n==180 and r['status']=='route_geometry_observed') or (mismatch is not None and mismatch['tick']==n and r['status']=='route_geometry_input_prediction_mismatch'),'Did not stop at first input mismatch')
    excluded.sort(key=lambda p:p[0]);end=r['prefix_event_end'];require(all(0<=lo<hi<=end and lo%2==hi%2==0 for lo,hi in excluded),'Invalid projection ranges');require(all(a[1]<=b[0] for a,b in zip(excluded,excluded[1:])),'Overlapping projection ranges')
    keep=[];cursor=0
    for lo,hi in excluded:keep+=events[cursor:lo];cursor=hi
    keep+=events[cursor:end]
    with tempfile.TemporaryDirectory(prefix='r21-geometry-audit-') as temp:
        view=Path(temp);shutil.copyfile(path/'input.dtm',view/'input.dtm');(view/'result.json').write_text(json.dumps(dict(r,status=r['capture_status'])));(view/'rsp-events.json').write_text(json.dumps(keep));_,capture=audit_capture(view)
    return r,{'status':'bounded_adjusted_geometry_and_input_contract_audited','host':host,'first125_shared_samples_equal':True,'rows':n,'input_prediction_first_difference':mismatch,'first_difference_from_failed_route':first_difference(r['samples'],control['samples'][:n]),'geometry_snapshots':snapshots,'hits':hits,'scope':'Stage slot identities are distinct from intended route order. Geometry is sampled at completed boundaries and damage entry; exact swept collision causality is not yet qualified.'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');a=p.parse_args();_,s=audit(BASE/'local/gdb-r21'/a.trial);print(json.dumps(s,indent=2))
if __name__=='__main__':main()
