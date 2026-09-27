#!/usr/bin/env python3
"""Audit fighter input conversion, actual matrix coverage and exact observer replacement."""
import argparse
import json
from itertools import groupby
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_terminal_v1 import pairs
from audit_stable_host_v1 import audit_host
from audit_null_audio_v1 import validate_audio_log
from audit_transition_probe import first_difference,transitions
from pause_paired_v1 import paired_rows
from conditioning_model_v1 import model as hsd_model,signature
from fighter_input_model_v1 import model
from fighter_input_binary_v1 import verify as verify_binary
from make_fighter_input_movie_v1 import build,cases,COUNT


def coverage(rows):
    planned=[k for k,_ in groupby(signature(e) for e in cases())]
    actual=[k for k,_ in groupby(r['raw'][:22] for r in rows[84:])]
    require(actual==planned,'Missing/reordered consumed fighter matrix cases')
    observed=[dict(label=e['label'],raw_port0=signature(e),ticks=[i for i,r in enumerate(rows,1) if i>=85 and r['raw'][:22]==signature(e)]) for e in cases()]
    require(all(e['ticks'] for e in observed),'Unconsumed fighter boundary')
    return dict(cases=observed,distinct_raw_cases=len(set(planned)),ordered_runs=len(planned),scope='Ordered consumed value runs; identical neutral labels do not identify unique movie polls.')


def normalize(raw,stream):
    points=raw['conversion_points'];replacements=[]
    require(len(points)==(COUNT-84 if raw['observation']=='Trace' else 0),'Conversion point coverage')
    for tick,p in enumerate(points,85):
        require(p['tick']==tick,'Conversion tick order')
        lo,hi=p['event_range'];require(lo%2==hi%2==0 and 0<=lo<hi<=2*len(stream),'Bad conversion packet range')
        fp=p['fighter_pointer'];go=p['gobj_pointer'];a=int(fp,16)
        require(0x80000000<=a<a+9196<=0x81800000 and a%4==0,'Fighter pointer bounds')
        require(p['after_fighter']==fp and p['fighter_header'][:8]==go and p['gobj'][88:96]==fp and p['fighter_header'][8:16]=='00000017','Conversion object identity')
        row=raw['samples'][tick-1]
        require(fp==row['gameplay']['fighter_pointer'] and go==row['gameplay']['gobj_pointer'] and p['game']==row['game'],'Conversion/paired identity or HSD input differs')
        expected=[]
        def add(q,v):expected.append((q,v.lower()))
        # Continue stop packets are checked by pairs; retained PC+instruction reads bind both interior stops.
        def move(old,new):
            add('Z0,'+new+',4','OK');add('z0,'+old+',4','OK');add('c',stream[lo//2+len(expected)][1])
        def mem(address,size,value):add('m'+address+','+format(size,'x'),value)
        move('801a4dec','8006ad34');add('p40','8006ad34');mem('8006ad34',4,'8803221f')
        add('p3',fp);add('p1e',go);mem(fp,16,p['fighter_header']);mem(go,56,p['gobj'])
        for off,size,key in [(0x618,4,'selector'),(0x620,80,'before_input'),(0x2218,20,'before_flags')]:mem(format(a+off,'x'),size,p[key])
        for addr,size,key in [('804c21cc',272,'game'),('804d6554',4,'common_pointer'),('804d4a08',4,'debug_level'),('80479d30',6,'route'),('8046db6a',1,'single_button'),('80479d68',1,'pause_flags'),('80453080',16,'player')]:mem(addr,size,p[key])
        cp=int(p['common_pointer'],16);require(0x80000000<=cp<cp+28<=0x81800000 and cp%4==0,'Common pointer bounds')
        mem(p['common_pointer'],28,p['common']);move('8006ad34','8006b120');add('p40','8006b120');mem('8006b120',4,'887f0676');add('p1f',fp)
        mem(format(a+0x620,'x'),80,p['after_input']);mem(format(a+0x2218,'x'),20,p['after_flags']);move('8006b120','801a4ff0')
        require(stream[lo//2:hi//2]==expected,'Conversion packet/payload association differs')
        replacements.append((lo//2,hi//2,[('Z0,801a4ff0,4','ok'),('z0,801a4dec,4','ok'),expected[-1]]))
    out=[];cursor=0;removed=[]
    for lo,hi,replacement in replacements:
        require(lo>=cursor,'Overlapping conversion blocks');out+=stream[cursor:lo]+replacement;cursor=hi;removed.append((2*lo,2*hi,2*len(replacement)))
    out+=stream[cursor:]
    return out,removed


def audit(path,control_path=None):
    binary=verify_binary()
    raw=json.loads((path/'result.json').read_text());require(raw['status']=='pichu_paired_input_capture_pass','Rejected fighter capture')
    require(raw['runner_version']=='fighter-input-v1' and len(raw['samples'])==raw['tick_budget']==COUNT,'Wrong fighter horizon/runner')
    require(raw['observation'] in ('Control','Trace') and not raw['transport_points'],'Wrong observer')
    require(raw['fixed_rtc'] and raw['connected_requested'] and raw['cpu_core']==1 and raw['cpu_thread'] is False and raw['advance_mode']=='Continue','Wrong runtime settings')
    require(digest(path/'executed-runner.ps1')==digest(BASE/'scripts/run_gdb_fighter_input_v1.ps1'),'Executed runner differs')
    host=audit_host(path,raw);validate_audio_log((path/'User/Logs/dolphin.log').read_text())
    data,recipe=build((BASE/'local/gdb-r21/pichu-calibration-v3.dtm').read_bytes())
    require((path/'input.dtm').read_bytes()==data and digest(path/'input.dtm')==raw['movie_sha256'],'Movie differs')
    require(json.loads((path/'fighter-input-recipe.json').read_text())==recipe and digest(path/'fighter-input-recipe.json')==raw['fighter_input_recipe_sha256'],'Recipe differs')
    neutral_path=BASE/'local/gdb-r21/null-audio-01';neutral=json.loads((neutral_path/'result.json').read_text())
    require(digest(neutral_path/'result.json')==raw['neutral_control_sha256'],'Neutral identity differs')
    require(raw['samples'][:84]==neutral['samples'][:84],'Neutral prefix differs')
    for name in ('Dolphin.ini','GCPadNew.ini','Logger.ini'):
        require((path/'initial-config'/name).read_text().replace(path.name,'TRIAL')==(neutral_path/'initial-config'/name).read_text().replace(neutral_path.name,'TRIAL'),'Initial config differs')
    stream=pairs(json.loads((path/'rsp-events.json').read_text()));normal,replacements=normalize(raw,stream)
    def shift(x):return x-sum(hi-lo-new for lo,hi,new in replacements if hi<=x)
    require(len(raw['boundary_points'])==COUNT,'Missing stock boundaries');bounds=[]
    for tick,p in enumerate(raw['boundary_points'],1):
        lo,hi=p['event_range'];require(p['tick']==tick and stream[lo//2:hi//2]==[('m80453108,8',p['stock_stats']),('m8049e74c,4',p['stage_flags'])],'Stock/phase association differs')
        require(bytes.fromhex(p['stock_stats'])[6]>0,'Stock lost');bounds.append((shift(lo)//2,shift(hi)//2))
    core=[];cursor=0
    for lo,hi in bounds:core+=normal[cursor:lo];cursor=hi
    core+=normal[cursor:];paired_rows(raw,core)
    found=transitions(raw['samples']);require(found['first_hud_tick']==raw['first_hud_tick'] and found['first_timer_tick']==raw['first_timer_tick'],'Clock metadata differs')
    summary=dict(status='bounded_fighter_input_capture_pass',binary=binary,host=host,coverage=coverage(raw['samples']),hsd=hsd_model(raw['samples']),transitions=found,conversion=model(raw['conversion_points']) if raw['observation']=='Trace' else None)
    if raw['observation']=='Trace':
        require(control_path is not None,'Control required');control=json.loads((control_path/'result.json').read_text())
        require(control['observation']=='Control' and control['runner_version']==raw['runner_version'] and control['status']==raw['status'] and digest(control_path/'result.json')==raw['repeat_control_sha256'],'Control identity differs')
        require(normal==pairs(json.loads((control_path/'rsp-events.json').read_text())),'Full normalized observer stream differs')
        require(raw['samples']==control['samples'],'Shared sample fields differ')
        changed=[p|{'event_range':[shift(v) for v in p['event_range']]} for p in raw['boundary_points']]
        require(changed==control['boundary_points'],'Shared stock associations differ')
        summary['observer']=dict(replaced_blocks=len(replacements),net_added_pairs=sum(hi-lo-n for lo,hi,n in replacements)//2,shared_stream_difference=None,shared_fields_difference=None)
    return raw,summary


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');p.add_argument('--control');a=p.parse_args()
    _,summary=audit(BASE/'local/gdb-r21'/a.trial,BASE/'local/gdb-r21'/a.control if a.control else None)
    print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
