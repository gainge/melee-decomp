#!/usr/bin/env python3
"""Audit poll provenance and marker effects without promoting movie polls to ticks."""
import argparse,copy,json,shutil,struct,tempfile
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_first_target_v1 import audit_capture
from audit_stable_host_v1 import audit_host
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from make_poll_marker_v1 import build,FIRST,COUNT


def remove_marker(row):
    out=copy.deepcopy(row)
    raw=bytearray.fromhex(out['raw']);raw[4:6]=bytes(2);out['raw']=raw.hex()
    for k in ('master','copy','game'):
        pad=bytearray.fromhex(out[k]);pad[26:28]=bytes(2);pad[40:48]=bytes(8);out[k]=pad.hex()
    return out


def decode(rows,movie):
    mapping=[]
    bits={2:0x100,4:0x200,8:0x400,16:0x800,32:0x10,1024:0x40,2048:0x20,1:0x1000}
    for tick,row in enumerate(rows,1):
        raw=bytes.fromhex(row['raw']);x,y=struct.unpack('2b',raw[4:6])
        if tick<85:
            require((x,y)==(0,0),'Marker changed prelude');continue
        require(1<=x<=15 and 1<=y<=10,'Missing or invalid poll tag')
        poll=FIRST+(y-1)*15+x-1;require(poll<FIRST+COUNT,'Tag outside prepared window')
        record=movie[256+8*poll:256+8*(poll+1)];flags=int.from_bytes(record[:2],'little')
        button=sum(out for flag,out in bits.items() if flags&flag)
        require(raw[:2]==button.to_bytes(2,'big') and list(struct.unpack('4b',raw[2:6]))==[a-128 for a in record[4:8]],'Tagged poll does not explain consumed input')
        mapping.append({'tick':tick,'movie_poll':poll,'source_entry_one_based':1+(poll-FIRST)//2,'raw':raw.hex()})
    require(all(a['movie_poll']<b['movie_poll'] for a,b in zip(mapping,mapping[1:])),'Nonmonotonic consumed poll tags')
    return mapping


def audit(path):
    r=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text());pairs(events)
    require(r['status']=='first_target_damage_observed' and r['runner_version']=='poll-marker-v1','Incomplete marker trial')
    host=audit_host(path,r);movie=(path/'input.dtm').read_bytes()
    original=BASE/'local/gdb-r21/pichu-route-candidate-v1.dtm';expected,recipe=build(original.read_bytes())
    require(movie==expected and digest(path/'input.dtm')==r['movie_sha256'],'Marker movie mismatch')
    recipe['movie_sha256']=r['movie_sha256']
    require(json.loads((path/'marker-recipe.json').read_text())==recipe and digest(path/'marker-recipe.json')==r['marker_recipe_sha256'],'Marker recipe changed')
    require(digest(path/'route-recipe.json')==r['recipe_sha256'],'Original route recipe changed')
    control_path=BASE/'local/gdb-r21/first-target-01/result.json';require(digest(control_path)==r['route_control_sha256'],'Accepted control changed')
    control=json.loads(control_path.read_text());rows=r['samples']
    require(len(rows)==len(control['samples'])==150,'Different first-hit horizon')
    require(first_difference([remove_marker(x) for x in rows],control['samples']) is None,'Marker changes fields beyond explicit C-stick payloads')
    excluded=[];serial=[]
    require(len(r['transport_points'])==len(rows),'Missing transport diagnostics')
    for tick,p in enumerate(r['transport_points'],1):
        require(p['tick']==tick,'Transport tick mismatch');lo,hi=p['event_range'];actual=pairs(events[lo:hi])
        require(actual==[('m804d5c40,8',p['serial_mode_spec']),('m804a89b0,30',p['origin'])],'Transport packet mismatch')
        require(p['serial_mode_spec']=='0000030000000005','Unexpected runtime AnalogMode/Spec')
        require(bytes.fromhex(p['origin'])[:12]==bytes(12),'Nonzero port0 origin; tag decoder requires neutral calibrated origin')
        excluded.append((lo,hi));serial.append({k:v for k,v in p.items() if k!='event_range'})
    a,b=r['damage_event_range'];excluded.append((a,b));excluded.sort()
    require(all(0<=lo<hi<=len(events) and lo%2==hi%2==0 for lo,hi in excluded),'Invalid packet ranges')
    require(all(x[1]<=y[0] for x,y in zip(excluded,excluded[1:])),'Overlapping packet ranges')
    keep=[];cursor=0
    for lo,hi in excluded:keep+=events[cursor:lo];cursor=hi
    keep+=events[cursor:]
    with tempfile.TemporaryDirectory(prefix='r21-marker-audit-') as temp:
        view=Path(temp);shutil.copyfile(path/'input.dtm',view/'input.dtm')
        (view/'result.json').write_text(json.dumps(dict(r,status=r['capture_status'])))
        (view/'rsp-events.json').write_text(json.dumps(keep));_,capture=audit_capture(view)
    points=r['damage_points'];require(len(points)==2,'Missing damage points')
    words={'802d85f4':'7c0802a6','802d8604':'38600001'}
    for p in points:
        lo,hi=p['event_range'];actual=pairs(events[lo:hi]);require(len(actual)==len(dict(actual)),'Duplicate point reads')
        expected={'p40':p['pc'],'m'+p['pc']+',4':words[p['pc']],'p3':p['r3'],'p43':p['lr'],'m80479d58,c':p['counters'],'m8049ed9a,4':p['targets'],'m8049e74c,4':p['stage_flags'],'m8046b6a0,30':p['match'],'m80479d30,6':p['route']}
        require(dict(actual)=={k:v.lower() for k,v in expected.items()},'Damage metadata/packet mismatch')
    retained=lambda ps:[{k:v for k,v in p.items() if k!='event_range'} for p in ps]
    require(retained(points)==retained(control['damage_points']) and r['first_target_tick']==150,'Marker affected first damage')
    mapping=decode(rows,movie)
    strides=[{'previous_tick':a['tick'],'tick':b['tick'],'previous_poll':a['movie_poll'],'poll':b['movie_poll'],'delta':b['movie_poll']-a['movie_poll']} for a,b in zip(mapping,mapping[1:])]
    return r,{'status':'bounded_marker_poll_mapping_and_gameplay_projection_pass','host':host,'mapping':mapping,'non_two_poll_strides':[x for x in strides if x['delta']!=2],
        'runtime_serial':serial,'all_gameplay_fields_equal_to_control':True,'all_other_fields_equal_after_explicit_marker_removal':True,
        'marker_byte_spans':{'raw':[[4,6]],'master_copy_game':[[26,28],[40,48]]},'first_target_tick':150,
        'scope':'Consumed tagged polls85..150 with unchanged retained gameplay/damage; not all hardware polls, unobserved state, or full route timing qualification.'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');a=p.parse_args();_,s=audit(BASE/'local/gdb-r21'/a.trial);print(json.dumps(s,indent=2))
if __name__=='__main__':main()
