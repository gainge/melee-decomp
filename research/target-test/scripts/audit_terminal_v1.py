#!/usr/bin/env python3
"""Audit natural game-over separately from the frozen active-gameplay contract."""
import argparse
import json
import re
import shutil
import struct
import tempfile
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_stable_host_v1 import audit_host
from audit_transition_probe import audit as audit_prefix,first_difference
from audit_stable_probe import audit as audit_control
from audit_completed_observer_v1 import audit_row,projection


def load(path):return json.loads(path.read_text())
def pairs(events):
    require(len(events)%2==0,'Incomplete RSP stream')
    result=[]
    for a,b in zip(events[::2],events[1::2]):
        require(a['direction']=='send' and b['direction']=='receive','RSP direction/order')
        q,v=a['body'],b['body']
        require(q in ('?','c') or re.fullmatch(r'(p[0-9a-f]+|m[0-9a-f]+,[0-9a-f]+|[Zz]0,[0-9a-f]+,4)',q),'Unexpected guest command: '+q)
        if q=='c':require(v.startswith('T05'),'Unexpected continue stop')
        elif q.startswith(('Z','z')):require(v=='OK','Breakpoint request failed')
        elif q.startswith('m'):require(re.fullmatch('[0-9a-fA-F]{'+str(2*int(q.split(',')[1],16))+'}',v),'Memory reply length/format')
        elif q.startswith('p'):require(re.fullmatch('[0-9a-fA-F]{8}',v),'Register reply length/format')
        result.append((q,v.lower()))
    return result

def matching_reads(point,events,contract,export=False):
    actual_pairs=pairs(events);actual=dict(actual_pairs)
    require(len(actual)==len(actual_pairs),'Duplicate point reads')
    pc=point['pc']
    expected={'p40':pc,'m'+pc+',4':contract['instructions'][pc],
        'm80479d58,c':point['counters'],'m80479d30,6':point['route'],
        'm8046b6a0,30':point['match'],'m80453108,8':point['stock_stats'],'m8049ed9a,4':point['targets']}
    if not export:expected.update({'p3':point['r3'],'p43':point['lr']})
    else:
        pointer=int(point['pointer'],16)
        require(pointer%4==0 and 0x80000000<=pointer<pointer+8840<=0x81800000,'Export pointer bounds')
        require(len(bytes.fromhex(point['exit_info']))==8840,'Incomplete MatchExitInfo')
        for off in range(0,8840,1024):
            length=min(1024,8840-off)
            expected['m'+format(pointer+off,'x')+','+format(length,'x')]=point['exit_info'][off*2:(off+length)*2]
        for address,key in [('804c1fac','master'),('804c20bc','copy'),('804c21cc','game')]:expected['m'+address+',110']=point[key]
        rng=actual.get('m804d5f94,4','');require(len(rng)==8 and 0x80000000<=int(rng,16)<0x81800000,'RNG bounds')
        expected.update({'m804d5f94,4':rng,'m'+rng+',4':point['rng']})
    require(actual=={k.lower():v.lower() for k,v in expected.items()},'Point packet/metadata mismatch')


def audit(path):
    r=load(path/'result.json');events=load(path/'rsp-events.json')
    require(r['status']=='natural_game_over_export_observed' and r['runner_version']=='terminal-v1','Incomplete terminal experiment')
    stream=pairs(events)
    require(r['observation'] in ('Trace','Endpoint'),'Unexpected observation arm')
    control_path=BASE/'local/gdb-r21/stable-x-01';control,control_summary=audit_control(control_path,action=True)
    history_path=BASE/'local/gdb-r21/transition-x-02';history=load(history_path/'result.json')
    require(r['control_sha256']==digest(control_path/'result.json') and r['history_sha256']==digest(history_path/'result.json'),'Reference identity changed')
    require(digest(path/'input.dtm')==r['movie_sha256']==control['movie_sha256'],'Movie changed')
    require(r['cpu_core']==1 and r['cpu_thread'] is False and r['fixed_rtc'] and r['connected_requested'] and r['advance_mode']=='Continue','Fixture settings changed')
    require(r['stable_executable']==control['stable_executable'] and r['user_directory']!=control['user_directory'],'Fresh stable trial required')
    for name in ('Dolphin.ini','GCPadNew.ini'):
        require((path/'initial-config'/name).read_text().replace(path.name,control_path.name)==(control_path/'initial-config'/name).read_text(),'Settings differ beyond trial path')
    host=audit_host(path,r)
    require(digest(path/'terminal-contract.json')==r['contract_sha256']==digest(BASE/'experiments/terminal-contract-v1.json'),'Contract changed')
    contract=load(path/'terminal-contract.json')
    for source,h in contract['source_sha256'].items():require(digest(BASE.parents[1]/source)==h,'Source contract changed: '+source)
    prefix=None;measurements=None
    if r['observation']=='Trace':
        end=r['prefix_event_end'];require(end%2==0 and len(r['samples'])==160,'Incomplete prefix')
        with tempfile.TemporaryDirectory(prefix='r21-terminal-prefix-') as temp:
            view=Path(temp);(view/'result.json').write_text(json.dumps(dict(r,status=r['capture_status'])))
            (view/'rsp-events.json').write_text(json.dumps(events[:end]));shutil.copyfile(path/'input.dtm',view/'input.dtm')
            _,prefix=audit_prefix(view,action=True)
        require(first_difference(r['samples'],control['samples']) is None,'Accepted prefix difference')
        rows=r['terminal_samples'];require([x['tick'] for x in rows]==list(range(160,178)),'Missing terminal rows')
        for record in rows:
            a,b=record['row_event_range'];c,d=record['event_range']
            require(a==c and d==b+2,'Unexpected stock capture range')
            audit_row(record['row'],events[a:b],record['tick'])
            require(pairs(events[b:d])==[('m80453108,8',record['stock_stats'])],'Stock packet mismatch')
            require(first_difference(record['row'],projection(history['samples'][record['tick']-1])) is None,'Historical terminal common-field difference')
        stocks=[(x['tick'],int(x['stock_stats'][12:14],16)) for x in rows]
        death=next(x['tick'] for x in rows if x['row']['gameplay']['fighter']['action']=='00000000')
        exhaustion=next(t for t,s in stocks if s==0)
        outcome=next(x['tick'] for x in rows if x['row']['gameplay']['match'][16:18]!='00')
        timer=int(rows[-1]['row']['gameplay']['match'][72:80],16)
        require(death==exhaustion==176 and outcome==177,'Unexpected measured death/outcome alignment')
        require(int(rows[-2]['row']['gameplay']['match'][72:80],16)==timer,'Timer advanced on outcome tick')
        measurements={'first_retained_dead_down_tick':death,'stock_exhaustion_tick':exhaustion,'outcome_tick':outcome,'outcome_delay_from_death_ticks':outcome-death,'frozen_match_frame':timer,'first_timer_tick':r['first_timer_tick'],'first_hud_tick':r['first_hud_tick'],'stock_values':stocks}
        require([p['label'] for p in r['terminal_points']]==['before_outcome_poll','outcome_function_entry','outcome_return_before_store','after_outcome_phase_store','vs_exit_entry'],'Missing terminal points')
        points=r['terminal_points'];before,entry,returned,after=points[:4]
        require(before['match'][0:2]=='00' and before['match'][16:18]=='00' and before['stock_stats'][12:14]=='00','Outcome already handled before scene poll')
        require(returned['r3'].lower()=='00000004' and returned['pc']==entry['lr'].lower() and returned['match'][16:18]=='00','Outcome return/store boundary mismatch')
        require(after['match'][0:2]=='01' and after['match'][16:18]=='04','Outcome phase store missing')
        require(all(p['match'][72:80]==format(timer,'08x') for p in points),'Timer not frozen through VS exit')
    else:
        require(r['samples']==[] and r['terminal_samples']==[] and r['prefix_event_end'] is None,'Interior observations in endpoint arm')
        require([p['label'] for p in r['terminal_points']]==['vs_exit_entry'],'Unexpected endpoint stops')
        start=r['gameplay_event_start'];end=r['terminal_points'][0]['event_range'][0]
        require([q for q,v in pairs(events[start:end])]==['Z0,8016e9c8,4','z0,801b6428,4','c'],'Unexpected gameplay interior traffic')
    for point in r['terminal_points']:
        a,b=point['event_range'];matching_reads(point,events[a:b],contract)
    exports=r['export_points'];require([p['label'] for p in exports]==['after_result_generation','target_mode_exit'],'Missing result export stages')
    for point in exports:
        a,b=point['event_range'];matching_reads(point,events[a:b],contract,True)
        require(point['pointer']==r['terminal_points'][-1]['r3'].lower(),'Export object identity mismatch')
        raw=bytes.fromhex(point['exit_info']);timer=int(point['match'][72:80],16)
        require(raw[16]==4 and int.from_bytes(raw[20:24],'big')==timer,'Outcome/frame export mismatch')
        require(raw[12+0x58+8]==0 and point['targets']=='000a000a','Not natural failure with all targets remaining')
        if measurements:require(timer==measurements['frozen_match_frame'],'Export differs from measured freeze')
    require(exports[-1]['event_range'][1]==len(events),'Unexpected packets after accepted export')
    return r,{'status':'bounded_natural_failure_export_pass','arm':r['observation'],'host':host,'paired_prefix_audit':prefix,
        'prefix_all_fields_equal_to_control':r['observation']=='Trace','terminal_rows_common_fields_equal_to_historical_rejected_rows':r['observation']=='Trace',
        'measurements':measurements,'exported_match_frames':[int(p['exit_info'][40:48],16) for p in exports],
        'export_bytes_per_point':8840,'no_guest_memory_or_register_writes':True,'scope':'Natural game-over outcome and exported result, not successful target completion or full observer qualification'}


def retained_exports(result):return [{k:v for k,v in p.items() if k!='event_range'} for p in result['export_points']]

def compare(paths):
    runs=[audit(p) for p in paths]
    differences=[first_difference(retained_exports(runs[0][0]),retained_exports(r)) for r,s in runs[1:]]
    return runs,differences

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('trials',nargs='+');args=parser.parse_args()
    runs,differences=compare([BASE/'local/gdb-r21'/n for n in args.trials])
    print(json.dumps({'runs':{n:s for n,(r,s) in zip(args.trials,runs)},'all_retained_export_differences':differences},indent=2))
    if any(d is not None for d in differences):raise SystemExit(2)

if __name__=='__main__':main()
