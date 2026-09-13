#!/usr/bin/env python3
"""Audit successful-route export with no gameplay-interior debugger stops."""
import argparse,json
from audit_gdb_inputs import BASE,digest,require
from audit_stable_host_v1 import audit_host
from audit_terminal_v1 import pairs,matching_reads,retained_exports
from audit_transition_probe import first_difference


def audit(path):
    r=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text());pairs(events)
    require(r['status']=='successful_route_endpoint_export_observed' and r['runner_version']=='route-endpoint-v1','Incomplete endpoint control')
    control_path=BASE/'local/gdb-r21/route-aligned-02';control=json.loads((control_path/'result.json').read_text())
    require(r['control_sha256']==digest(control_path/'result.json'),'Control changed')
    require(digest(path/'input.dtm')==r['movie_sha256']==control['movie_sha256'],'Movie changed')
    require(r['cpu_core']==1 and r['cpu_thread'] is False and r['fixed_rtc'] and r['connected_requested'] and r['advance_mode']=='Continue','Settings changed')
    require(r['stable_executable']==control['stable_executable'] and r['user_directory']!=control['user_directory'],'Fresh stable trial required')
    for name in ('Dolphin.ini','GCPadNew.ini'):
        require((path/'initial-config'/name).read_text().replace(path.name,control_path.name)==(control_path/'initial-config'/name).read_text(),'Settings differ beyond trial path')
    host=audit_host(path,r)
    require(digest(path/'terminal-contract.json')==r['contract_sha256']==digest(BASE/'experiments/terminal-contract-v1.json'),'Contract changed')
    contract=json.loads((path/'terminal-contract.json').read_text())
    for source,h in contract['source_sha256'].items():require(digest(BASE.parents[1]/source)==h,'Source changed')
    require(r['observation']=='Endpoint' and r['tick_budget']==0 and not r['samples'] and not r['terminal_samples'] and r['prefix_event_end'] is None,'Unexpected interior observation')
    require([p['label'] for p in r['terminal_points']]==['vs_exit_entry'],'Unexpected endpoint stages')
    start=r['gameplay_event_start'];end=r['terminal_points'][0]['event_range'][0]
    require([q for q,v in pairs(events[start:end])]==['Z0,8016e9c8,4','z0,801b6428,4','c'],'Interior gameplay traffic')
    # Track every breakpoint transition: the sole breakpoint during gameplay must be VS exit.
    active=set()
    for q,v in pairs(events[:end]):
        if q.startswith('Z0,'):active.add(q.split(',')[1])
        elif q.startswith('z0,'):require(q.split(',')[1] in active,'Removing unknown breakpoint');active.remove(q.split(',')[1])
    require(active=={'8016e9c8'},'Unexpected active gameplay breakpoint')
    point=r['terminal_points'][0];lo,hi=point['event_range'];matching_reads(point,events[lo:hi],contract)
    expected={k:v for k,v in control['terminal_points'][-1].items() if k!='event_range'}
    require(first_difference({k:v for k,v in point.items() if k!='event_range'},expected) is None,'VS exit differs from full trace')
    exports=r['export_points'];require([p['label'] for p in exports]==['after_result_generation','target_mode_exit'],'Missing exports')
    for point in exports:
        lo,hi=point['event_range'];matching_reads(point,events[lo:hi],contract,True)
        raw=bytes.fromhex(point['exit_info']);require(raw[16]==6 and int.from_bytes(raw[20:24],'big')==int(point['match'][72:80],16)==322 and point['targets']=='000a0000','Not measured successful export')
        require(point['pointer']==r['terminal_points'][0]['r3'].lower(),'Export object changed')
    require(exports[-1]['event_range'][1]==len(events),'Unexpected post-export traffic')
    difference=first_difference(retained_exports(r),retained_exports(control));require(difference is None,'Export divergence: '+str(difference))
    return r,{'status':'bounded_successful_route_endpoint_control_pass','host':host,'export_first_difference':difference,'vs_exit_all_fields_equal':True,'export_bytes_per_point':8840,'exported_match_frame':322,'outcome':6,'no_gameplay_interior_stops':True,'no_guest_memory_or_register_writes':True}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');a=p.parse_args();r,s=audit(BASE/'local/gdb-r21'/a.trial);print(json.dumps(s,indent=2))
if __name__=='__main__':main()
