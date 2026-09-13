#!/usr/bin/env python3
"""Audit a completed-only observer, retaining the first common-field divergence."""
import argparse
import json
import re
from pathlib import Path
from audit_gdb_inputs import BASE, digest, require
from audit_transition_probe import first_difference, transitions
from audit_stable_probe import audit as audit_control
from audit_stable_host_v1 import audit_host

FIELDS=('scene_after','finish','route','master','copy','game','rng','gameplay')

def projection(row):
    return {k:row[k] for k in FIELDS}

def audit_row(row, events, tick):
    require(set(row)==set(FIELDS), 'Unexpected observer fields')
    require(len(events)%2==0, 'Incomplete row packets')
    pairs=[(a['body'].lower(),b['body'].lower()) for a,b in zip(events[::2],events[1::2])]
    actual=dict(pairs)
    require(len(actual)==len(pairs), 'Duplicate row reads')
    expected={'p40':'801a4ff0','m801a4ff0,4':'481d924d','m80479d58,c':row['finish'],
        'm80479d30,6':row['route'],'m804c1fac,110':row['master'],
        'm804c20bc,110':row['copy'],'m804c21cc,110':row['game']}
    pointer=actual.get('m804d5f94,4','')
    require(len(pointer)==8 and 0x80000000<=int(pointer,16)<0x81800000, 'RNG pointer bounds')
    expected.update({'m804d5f94,4':pointer,'m'+pointer+',4':row['rng']})
    g=row['gameplay'];fighter=int(g['fighter_pointer'],16)
    require(0x80000000<=fighter<fighter+9196<=0x81800000 and fighter%4==0, 'Fighter bounds')
    require(g['fighter_pointer']==g['gobj'][88:96] and g['fighter']['kind']==g['fighter_header'][8:16], 'Derived fighter mismatch')
    transformed=int(g['player'][24:26],16)
    require(transformed in (0,1) and g['entity_address']==format(2152018224+4*transformed,'x'), 'Entity address mismatch')
    for addr,length,key in [('80453080',16,'player'),('8049e750',4,'stage'),('8049ed9a',4,'targets'),
            ('8046b6a0',48,'match'),(g['entity_address'],4,'gobj_pointer'),(g['gobj_pointer'],56,'gobj'),(g['fighter_pointer'],16,'fighter_header')]:
        expected['m'+addr+','+format(length,'x')]=g[key]
    for off,length,key in [(16,4,'action'),(176,12,'position'),(128,12,'velocity'),(2196,4,'animation'),(1562,1,'controller')]:
        expected['m'+format(fighter+off,'x')+','+format(length,'x')]=g['fighter'][key]
    for off,length,key in [(0x2218,16,'flags'),(0x620,80,'input'),(0x219c,4,'input_callback')]:
        expected['m'+format(fighter+off,'x')+','+format(length,'x')]=g['control'][key]
    require(actual=={k.lower():v.lower() for k,v in expected.items()}, 'Row packet/metadata mismatch')
    for request,reply in pairs:
        if request.startswith('m'):
            length=int(request.split(',')[1],16)
            require(re.fullmatch('[0-9a-f]{'+str(length*2)+'}',reply) is not None,'Malformed memory reply')
    require(row['scene_after']==tick and row['finish']==''.join(format(n,'08x') for n in (tick,tick-1,tick)), 'Completed counter discontinuity')

def audit(path, control_path):
    result=json.loads((path/'result.json').read_text())
    control,control_audit=audit_control(control_path,action=True)
    require(result['runner_version']=='completed-observer-v1' and result['schema_version']==3, 'Wrong observer schema')
    require(result['control_sha256']==digest(control_path/'result.json'), 'Control identity changed')
    require(result['movie_sha256']==control['movie_sha256']==digest(path/'input.dtm'), 'Movie mismatch')
    require(result['stable_executable']==control['stable_executable'] and result['user_directory']!=control['user_directory'], 'Fresh stable trial required')
    require(result['cpu_core']==1 and result['cpu_thread'] is False and result['fixed_rtc'] and result['connected_requested'] and result['pause_ms']==0 and result['advance_mode']=='Continue', 'Observer settings differ')
    for cfg in ('Dolphin.ini','GCPadNew.ini'):
        actual=(path/'initial-config'/cfg).read_text().replace(path.name,control_path.name)
        require(actual==(control_path/'initial-config'/cfg).read_text(),'Initial configuration differs beyond isolated trial path')
    host=audit_host(path,result)
    events=json.loads((path/'rsp-events.json').read_text())
    rows=result['samples'];ranges=result['sample_event_ranges']
    require(len(rows)==len(ranges) and 0<len(rows)<=140, 'Missing observer rows')
    capture_end=ranges[-1][1]
    stream=events[:capture_end]
    require(len(stream)%2==0,'Incomplete capture stream')
    for a,b in zip(stream[::2],stream[1::2]):
        require(a['direction']=='send' and b['direction']=='receive','RSP order')
        q=a['body'];reply=b['body']
        require(q in ('?','c','p40') or re.fullmatch(r'[mZz][0-9a-fA-F,]+',q) is not None,'Unexpected guest command: '+q)
        if q.startswith(('Z','z')):require(reply=='OK','Breakpoint rejected')
        if q=='c':require(reply.startswith('T05'),'Unexpected continue stop')
        if q=='?':require(reply==result['initial_stop'] and reply.startswith('T0f'),'Unexpected initial attached stop')
    start=result['gameplay_event_start']
    require(start%2==0 and 0<start<ranges[0][0], 'Invalid gameplay event start')
    require([e['body'] for e in events[start:ranges[0][0]:2]]==['Z0,801a4ff0,4','z0,801b6428,4','c'],'Unexpected gameplay setup')
    differences=[]
    for i,(row,bounds) in enumerate(zip(rows,ranges)):
        a,b=bounds
        require(a%2==b%2==0 and start<a<b<=len(events), 'Invalid row range')
        if i:
            require(a==ranges[i-1][1]+2 and events[a-2]['body']=='c', 'Unexpected between-tick observer work')
        audit_row(row,events[a:b],i+1)
        diff=first_difference(projection(control['samples'][i]),row)
        if diff: differences.append({'tick':i+1,**diff,'raw_event_range_half_open':bounds})
    first=differences[0] if differences else None
    if first:
        require(len(differences)==1 and first['tick']==len(rows), 'Runner continued after divergence')
        require(result['status']=='rejected' and result['stop_condition']=='observer_difference','Missing divergence stop')
        observed=result['first_difference']
        require(observed['tick']==first['tick'] and observed['field']==first['field'].lstrip('.') and observed['expected']==first['left'] and observed['actual']==first['right'], 'Runner/auditor difference mismatch')
        require(not any(e['direction']=='send' and e['body'] in ('c','s') for e in events[capture_end:]), 'Guest advanced after divergence')
    else:
        require(result['status']=='completed_observer_pass' and len(rows)==140 and capture_end==len(events), 'Incomplete successful observer')
        found=transitions(rows)
        require(result['first_hud_tick']==found['first_hud_tick']==124 and result['first_timer_tick']==found['first_timer_tick']==125, 'Timer metadata mismatch')
    return result,{'status':'common_fields_equal' if first is None else 'observer_difference',
        'rows_audited':len(rows),'fields_compared':list(FIELDS),'first_difference':first,
        'raw_capture_event_range_half_open':[0,capture_end], 'diagnostic_event_range_half_open':[capture_end,len(events)],
        'host':host,'control_audit':control_audit,
        'scope':'One vs five gameplay breakpoint sites per tick; all shared fields compared, no raw paired fields synthesized; neither arm is uninstrumented.'}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial');parser.add_argument('control')
    args=parser.parse_args()
    _,summary=audit(BASE/'local/gdb-r21'/args.trial,BASE/'local/gdb-r21'/args.control)
    print(json.dumps(summary,indent=2))

if __name__=='__main__':main()
