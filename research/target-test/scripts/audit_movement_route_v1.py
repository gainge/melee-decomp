#!/usr/bin/env python3
"""Audit every movement read against packets and recover the complete route control."""
import argparse
import difflib
import hashlib
import json

from audit_gdb_inputs import BASE, digest, require
from audit_gameplay_phases_v1 import Cursor, addr
from audit_item_lifetimes_v1 import shifted, strip_ranges
from audit_partmaps_v1 import COMMON
from audit_phase_items_v1 import exact
from audit_stable_host_v1 import audit_host
from audit_null_audio_v1 import validate_audio_log
from audit_terminal_v1 import pairs
from gameplay_phase_view_v1 import cut, integer
from project_reference_v1 import pinned_source
from movement_jump_binary_v1 import binary

FIELDS=(*COMMON,'partmap_points')
RANGES={'core':(0,272),'attributes':(272,388),'input_timers':(1560,116),
        'collision':(1776,416),'animation':(2196,28),'damage_jumps':(6184,348),
        'flags':(8728,68),'motion_variables':(9024,172)}


def runner_delta():
    parent=BASE/'scripts/run_gdb_partmaps_v1.ps1'
    runner=BASE/'scripts/run_gdb_movement_route_v1.ps1'
    report=json.loads((BASE/'experiments/partmaps-validation-v1.json').read_text())
    require(digest(parent)==report['evidence_sha256'][str(parent.relative_to(BASE))],'Movement parent runner changed')
    a=parent.read_text().splitlines();b=runner.read_text().splitlines()
    changes=[v for v in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes() if v[0]!='equal']
    require([(t,i,j) for t,i,j,k,l in changes]==[('replace',0,1),('replace',95,96),('insert',468,468),('insert',744,744)],'Movement parent delta differs')
    require(b[0]==a[0].replace("'partmaps-01'","'movement-route-01'").replace('[ValidateRange(30,900)][int]$MaxSeconds = 600','[ValidateRange(30,1800)][int]$MaxSeconds = 1800'),'Movement parameters differ')
    return dict(parent_sha256=digest(parent),runner_sha256=digest(runner),changed_regions=changes,
                scope='Only parameters, version/new-array initialization, one new read-only function and its completed-boundary call differ.')


def point(p,row,boundary,stream):
    require(set(p)=={'tick','fighter_pointer','fighter_ranges','ecb_joints','stage_joints','parts','stage_slots','event_range'},'Movement point inventory')
    require(p['tick']==row['scene_after']==boundary['tick'] and p['event_range'][0]==boundary['event_range'][1],'Movement boundary placement')
    g=row['gameplay'];fp=addr(p['fighter_pointer'],9196)
    require(p['fighter_pointer']==g['fighter_pointer'],'Movement fighter identity')
    c=Cursor(stream,*p['event_range']);r=p['fighter_ranges']
    require(set(r)==set(RANGES),'Movement fighter range inventory')
    for name,(offset,size) in RANGES.items():c.block(fp+offset,size,r[name])
    require(r['core'][:32]==g['fighter_header'],'Movement fighter header overlap')
    for off,n,key in [(16,4,'action'),(176,12,'position'),(128,12,'velocity')]:
        exact(cut(r['core'],off,n),g['fighter'][key],'Movement old '+key+' overlap')
    exact(cut(r['animation'],0,4),g['fighter']['animation'],'Movement animation overlap')
    exact(cut(r['input_timers'],8,80),g['control']['input'],'Movement input overlap')
    exact(cut(r['flags'],0,16),g['control']['flags'],'Movement flags overlap')
    require(cut(r['core'],0,4)==g['gobj_pointer'] and integer(r['core'],4)==23 and integer(r['input_timers'],2,1)==0,'Movement primary owner/kind/controller')
    j=p['parts'];require(set(j)=={'table_pointer','kind_table_pointer','descriptor','parts_pointer','records'},'Movement part inventory')
    c.mem('804d6544',4,j['table_pointer']);c.mem(addr(j['table_pointer'],128)+92,4,j['kind_table_pointer'])
    c.mem(addr(j['kind_table_pointer'],12),12,j['descriptor']);require(integer(j['descriptor'],8)==46,'Movement part count')
    c.mem(fp+1512,4,j['parts_pointer']);c.mem(addr(j['parts_pointer'],736),736,j['records'])
    main={cut(j['records'],16*i,4):i for i in range(46)}
    require(len(main)==46 and '00000000' not in main,'Movement primary parts ambiguous')
    coll=r['collision'];require(cut(coll,0,4)==g['gobj_pointer'],'Movement collision owner')
    kind=integer(coll,260);require(kind in (0,1,2),'Unknown movement ECB kind')
    require(len(p['ecb_joints'])==(7 if kind==1 else 0),'Movement ECB reference coverage')
    for i,n in enumerate(p['ecb_joints']):
        require(set(n)=={'source_index','part_index','pointer','data'},'Movement ECB joint inventory')
        jp=cut(coll,264+4*i,4)
        require(n['source_index']==i and n['pointer']==jp and jp in main and n['part_index']==main[jp],'Movement ECB part binding')
        c.mem(addr(jp,136),136,n['data'])
    c.mem('8049ec64',84,p['stage_slots'])
    slots=[(199+i,cut(p['stage_slots'],4*i,4)) for i in range(21) if integer(p['stage_slots'],4*i)]
    require([(n['slot'],n['pointer']) for n in p['stage_joints']]==slots,'Movement stage slot coverage')
    require(len({jp for slot,jp in slots})==len(slots),'Movement stage aliases')
    for n in p['stage_joints']:
        require(set(n)=={'slot','pointer','data'},'Movement stage joint inventory')
        c.mem(addr(n['pointer'],136),136,n['data'])
    all_nodes=p['ecb_joints']+p['stage_joints'];seen={}
    for n in all_nodes:
        if n['pointer'] in seen:exact(n['data'],seen[n['pointer']],'Movement duplicate joint read differs')
        seen[n['pointer']]=n['data']
    c.done()


def normalize(raw,events):
    require(len(raw['movement_points'])==len(raw['samples'])==446,'Movement complete tick coverage')
    require([p['tick'] for p in raw['movement_points']]==list(range(1,447)),'Movement tick order')
    stream=pairs(events);ranges=[]
    for p,row,boundary in zip(raw['movement_points'],raw['samples'],raw['boundary_points']):
        point(p,row,boundary,stream);ranges.append(p['event_range'])
    require(len(raw['boundary_points'])==446,'Movement old boundary count')
    require(all(a[1]<=b[0] for a,b in zip(ranges,ranges[1:])),'Movement ranges overlap')
    return strip_ranges(events,ranges),shifted({k:raw[k] for k in FIELDS},ranges),dict(
        ticks=len(ranges),added_pairs=sum((hi-lo)//2 for lo,hi in ranges),
        ecb_joint_reads=sum(len(p['ecb_joints']) for p in raw['movement_points']),
        stage_joint_reads=sum(len(p['stage_joints']) for p in raw['movement_points']))


def audit(path):
    raw=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text())
    require(raw['status']=='route_terminal_export_observed' and raw['runner_version']=='movement-route-v1','Incomplete movement route')
    require(digest(path/'executed-runner.ps1')==raw['script_sha256']==digest(BASE/'scripts/run_gdb_movement_route_v1.ps1'),'Executed movement runner changed')
    host=audit_host(path,raw);validate_audio_log((path/'User/Logs/dolphin.log').read_text())
    parent=BASE/'local/gdb-r21/partmaps-01';report=json.loads((BASE/'experiments/partmaps-validation-v1.json').read_text())
    for name in ('result.json','rsp-events.json'):
        require(digest(parent/name)==report['evidence_sha256'][str((parent/name).relative_to(BASE))],'Accepted movement control changed')
    old=json.loads((parent/'result.json').read_text());require(set(raw)==set(old)|{'movement_points'},'Movement root inventory')
    for key in ('cpu_core','cpu_thread','fixed_rtc','connected_requested','advance_mode','stable_executable','movie_sha256','recipe_sha256','alignment_recipe_sha256','binding_control_sha256','audio_backend_requested'):
        require(raw[key]==old[key],'Movement fixture changed: '+key)
    for name in ('Dolphin.ini','Logger.ini','GCPadNew.ini'):
        exact((path/'initial-config'/name).read_text().replace(path.name,'TRIAL'),(parent/'initial-config'/name).read_text().replace(parent.name,'TRIAL'),'Movement config differs')
    for name,key in [('input.dtm','movie_sha256'),('route-recipe.json','recipe_sha256'),('alignment-recipe.json','alignment_recipe_sha256')]:
        require(digest(path/name)==raw[key],'Archived movement fixture changed')
    stripped,fields,summary=normalize(raw,events)
    exact(pairs(stripped),pairs(json.loads((parent/'rsp-events.json').read_text())),'Complete movement control packets differ')
    exact(fields,{k:old[k] for k in FIELDS},'Complete movement control fields differ')
    sources=['src/melee/ft/types.h','src/melee/ft/kinds/ftCommon/types.h','src/melee/lb/types.h','src/melee/lb/forward.h','src/sysdolphin/baselib/jobj.h']
    return raw,dict(status='movement_route_packet_and_complete_control_pass',observer=summary,host=host,
                    runner_delta=runner_delta(),jump_binary=binary(),pinned_source_sha256={s:hashlib.sha256(pinned_source(s)).hexdigest() for s in sources})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('trial');args=parser.parse_args()
    _,summary=audit(BASE/'local/gdb-r21'/args.trial);print(json.dumps(summary,indent=2))
