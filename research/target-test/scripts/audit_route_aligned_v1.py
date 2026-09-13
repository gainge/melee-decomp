#!/usr/bin/env python3
"""Audit a measured route extent, including unsuccessful candidate outcomes."""
import argparse,json,shutil,struct,tempfile
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require,audit as audit_inputs
from audit_css_probe import pointer
from audit_first_target_v1 import validate_route_pads
from audit_transition_probe import first_difference,transitions
from audit_terminal_v1 import pairs,matching_reads
from audit_completed_observer_v1 import audit_row
from audit_stable_host_v1 import audit_host
from audit_route_geometry_v1 import geometry,item_reads
from make_route_alignment_v1 import build as build_alignment

def validate_object(g):
    player = bytes.fromhex(g['player'])
    header = bytes.fromhex(g['fighter_header'])
    obj = bytes.fromhex(g['gobj'])
    require(len(player) == 16 and len(header) == 16 and len(obj) == 56, 'Object payload size')
    require(int.from_bytes(player[:4], 'big') == 2 and int.from_bytes(player[4:8], 'big') == 24 and player[12] <= 1, 'Pichu player identity')
    require(int(g['entity_address'], 16) == 0x80453130 + 4 * player[12], 'Wrong player entity slot')
    pointer(g['gobj_pointer'], 56)
    pointer(g['fighter_pointer'], 0x23EC)
    require(obj[:2] == b'\x00\x04' and obj[7] == 4, 'Wrong GObj classifier/userdata kind')
    require(obj[44:48].hex() == g['fighter_pointer'] and header[:4].hex() == g['gobj_pointer'], 'Wrong fighter/GObj linkage')
    require(int.from_bytes(header[4:8], 'big') == 23 and header[12] == 0 and g['fighter']['kind'] == '00000017' and g['fighter']['controller'] == '00', 'Wrong fighter kind/player/controller')
    require(g['stage'] == '00000038' and g['targets'].startswith('000a') and 0<=int(g['targets'][4:],16)<=10, 'Wrong course/targets')


def audit_capture(path):
    result = audit_inputs(path, expected_status='pichu_paired_input_capture_pass', neutral=False)
    require(result['schema_version'] == 2 and len(result['samples']) == result['tick_budget'], 'Incomplete bounded capture')
    require(result['fixed_rtc'] and result['connected_requested'] and result['cpu_core'] == 1 and result['cpu_thread'] is False and result['advance_mode'] == 'Continue', 'Unexpected transition configuration')
    require(digest(path / 'input.dtm') == result['movie_sha256'], 'Movie hash mismatch')
    events = json.loads((path / 'rsp-events.json').read_text())
    pairs = [(a['body'], b['body'].lower()) for a, b in zip(events[::2], events[1::2])]
    starts = [i for i, (q, v) in enumerate(pairs) if q == 'm801a4de8,4']
    rows = result['samples']
    for i, (start, row) in enumerate(zip(starts, rows)):
        values = {}
        for q, v in pairs[start:starts[i+1] if i+1 < len(starts) else len(pairs)]:
            values.setdefault(q, []).append(v)
        g = row['gameplay']
        validate_object(g)
        expected = [('804c20bc', 272, row['copy']), ('80453080', 16, g['player']),
                    ('8049e750', 4, g['stage']), ('8049ed9a', 4, g['targets']),
                    ('8046b6a0', 48, g['match']), (g['entity_address'], 4, g['gobj_pointer']),
                    (g['gobj_pointer'], 56, g['gobj']), (g['fighter_pointer'], 16, g['fighter_header'])]
        address = int(g['fighter_pointer'], 16)
        for offset, size, key in [(16, 4, 'action'), (176, 12, 'position'), (128, 12, 'velocity'), (2196, 4, 'animation'), (1562, 1, 'controller')]:
            expected.append((format(address + offset, 'x'), size, g['fighter'][key]))
        for offset, size, key in [(0x2218, 16, 'flags'), (0x620, 80, 'input'), (0x219c, 4, 'input_callback')]:
            require(len(bytes.fromhex(g['control'][key])) == size, 'Control payload size')
            expected.append((format(address + offset, 'x'), size, g['control'][key]))
        for address, size, value in expected:
            require(values.get('m' + address + ',' + format(size, 'x')) == [value], 'Paired payload mismatch: ' + address)
        require(row['route'] == '0f0f01010000', 'Not calibrated Target Test gameplay')
        require(struct.unpack('>3I', bytes.fromhex(row['before'])) == (i, i, i), 'Before counter discontinuity')
        require(struct.unpack('>3I', bytes.fromhex(row['finish'])) == (i+1, i, i+1), 'Finish counter discontinuity')
    edges = validate_route_pads(rows)
    found = transitions(rows)
    for key in ('first_hud_tick', 'first_timer_tick'):
        require(found[key] == result[key], 'Reported transition mismatch')
    return result, {'transitions': found, 'edges': edges}


def audit(path):
    r=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text());pairs(events)
    require(r['status'] in ('route_terminal_export_observed','route_horizon_observed','route_input_prediction_mismatch') and r['runner_version']=='route-aligned-v1','Incomplete route extent')
    host=audit_host(path,r);recipe=json.loads((path/'route-recipe.json').read_text())
    require(digest(path/'route-recipe.json')==r['recipe_sha256'] and digest(path/'input.dtm')==r['movie_sha256']=='d4bf9f0099daabd6253ac24a4188e2d84ceeb7401d9645dae500e21df1d17836','Candidate movie/recipe changed')
    control_path=BASE/'local/gdb-r21/route-aligned-01/result.json';require(digest(control_path)==r['route_control_sha256'],'Control changed')
    control=json.loads(control_path.read_text());rows=r['samples'];require(180<=len(rows)<=500 and rows[:180]==control['samples'],'Accepted aligned first180 changed')
    for name in ('Dolphin.ini','GCPadNew.ini'):
        require((path/'initial-config'/name).read_text().replace(path.name,'route-aligned-01')==(control_path.parent/'initial-config'/name).read_text(),'Settings differ beyond trial paths')
    contract=json.loads((BASE/'experiments/route-extent-contract-v1.json').read_text())
    for key,value in contract['source_sha256'].items():require(digest(BASE.parents[1]/key)==value,'Source contract changed')
    expected_movie,alignment=build_alignment((BASE/'local/gdb-r21/pichu-route-candidate-v1.dtm').read_bytes())
    require((path/'input.dtm').read_bytes()==expected_movie and json.loads((path/'alignment-recipe.json').read_text())==alignment and digest(path/'alignment-recipe.json')==r['alignment_recipe_sha256'],'Alignment recipe/movie mismatch')
    strip=lambda ps:[{k:v for k,v in p.items() if k!='event_range'} for p in ps]
    require(strip(r['geometry_points'])==strip(control['geometry_points']),'Delayed geometry prefix differs')
    require(strip(r['damage_geometry'][:3])==strip(control['damage_geometry']) and strip(r['damage_points'][:6])==strip(control['damage_points']),'Delayed first-three-target geometry differs')
    for p in r['geometry_points']:
        targets=geometry(p,events);require(p['fighter_pointer']==rows[p['tick']-1]['gameplay']['fighter_pointer'],'Wrong fighter geometry pointer')
        require(len(targets)==int(rows[p['tick']-1]['gameplay']['targets'][4:],16),'Live target count mismatch')
    slots=bytes.fromhex(r['geometry_points'][0]['stage_target_slots']);slot_map={slots[i:i+4].hex():199+i//4 for i in range(0,84,4) if slots[i:i+4]!=bytes(4)}
    require(len(r['damage_geometry'])==len(r['damage_event_ranges']),'Missing damage geometry')
    for p in r['damage_geometry']:
        lo,hi=p['event_range'];require(pairs(events[lo:hi])==item_reads(p['item']),'Damage geometry packet mismatch')
        require(p['item']['gobj_pointer']==r['damage_points'][p['point_index']]['r3'].lower() and p['item']['target_joint'] in slot_map,'Damage target identity mismatch')
    mismatch=None;bits={'A':256,'B':512,'X':1024,'Y':2048,'Z':16,'L':64,'R':32,'S':4096}
    for tick,row in enumerate(rows[84:],85):
        entry=recipe['expanded_entries'][tick-85] if tick-85<len(recipe['expanded_entries']) else {'buttons':'','axes':[128]*4}
        expected=sum(bits[x] for x in entry['buttons']).to_bytes(2,'big')+bytes((x-128)%256 for x in entry['axes'])
        if expected.hex()!=row['raw'][:12]:mismatch={'tick':tick,'source_entry_one_based':tick-84,'expected_raw_prefix':expected.hex(),'actual_raw_prefix':row['raw'][:12]};break
    require(r['input_prediction_count']==len(rows)-84 and r['input_first_difference']==mismatch,'Input prediction metadata mismatch')
    require((mismatch is None and r['status']!='route_input_prediction_mismatch') or (mismatch is not None and mismatch['tick']==len(rows) and r['status']=='route_input_prediction_mismatch'),'Did not stop at first input mismatch')
    excluded=list(r['damage_event_ranges']);damage=r['damage_points'];require(len(damage)==2*len(excluded)<=20,'Damage coverage mismatch')
    hits=[];words={'802d85f4':'7c0802a6','802d8604':'38600001'}
    for i,(before,after) in enumerate(zip(damage[::2],damage[1::2])):
        outer=r['damage_event_ranges'][i]
        for p in (before,after):
            lo,hi=p['event_range'];require(outer[0]<=lo<hi<=outer[1],'Damage range outside handler');actual=pairs(events[lo:hi]);require(len(actual)==len(dict(actual)),'Duplicate damage reads')
            expected={'p40':p['pc'],'m'+p['pc']+',4':words[p['pc']],'p3':p['r3'],'p43':p['lr'],'m80479d58,c':p['counters'],'m8049ed9a,4':p['targets'],'m8049e74c,4':p['stage_flags'],'m8046b6a0,30':p['match'],'m80479d30,6':p['route']}
            require(dict(actual)=={k:v.lower() for k,v in expected.items()},'Damage packet mismatch')
        require(before['label']=='damage_callback_entry' and after['label']=='after_counter_update','Damage stage order')
        require(before['targets']==f'000a{10-i:04x}' and after['targets']==f'000a{9-i:04x}','Damage did not decrement exactly one target')
        require(before['counters']==after['counters'] and before['match']==after['match'],'Counter update changed scene/timer state')
        counter=struct.unpack('>3I',bytes.fromhex(before['counters']));require(len(set(counter))==1,'Damage outside preincrement scheduler phase')
        tick=counter[0]+1
        require(1<=tick<=len(rows) and rows[tick-1]['gameplay']['targets'][4:]<=before['targets'][4:],'Damage outside retained capture')
        require(int(before['stage_flags'],16)&32==0 and bool(int(after['stage_flags'],16)&32)==(i==9),'Final target flag mismatch')
        hits.append({'target_number':i+1,'tick':tick,'remaining':9-i,'match_frame':int(after['match'][72:80],16),'before_stage_flags':before['stage_flags'],'after_stage_flags':after['stage_flags']})
    require(len(r['boundary_points'])==len(rows),'Missing boundary flags/stocks')
    for tick,(row,p) in enumerate(zip(rows,r['boundary_points']),1):
        lo,hi=p['event_range'];require(p['tick']==tick and pairs(events[lo:hi])==[('m8049e74c,4',p['stage_flags']),('m80453108,8',p['stock_stats'])],'Boundary packet mismatch');excluded.append((lo,hi))
        remaining=10-sum(h['tick']<=tick for h in hits)
        require(row['gameplay']['targets']==f'000a{remaining:04x}' and bool(int(p['stage_flags'],16)&32)==(remaining==0),'Target count/flag not explained by damage callbacks')
        require(row['gameplay']['match'][:2]=='00' and row['gameplay']['match'][16:18]=='00','Unexpected active prefix outcome')
    end=r['prefix_event_end'];require(end%2==0 and end<=len(events),'Invalid prefix extent')
    excluded += [p['event_range'] for p in r['geometry_points']]
    excluded.sort(key=lambda item:item[0]);require(all(0<=lo<hi<=end and lo%2==hi%2==0 for lo,hi in excluded),'Invalid excluded ranges');require(all(a[1]<=b[0] for a,b in zip(excluded,excluded[1:])),'Overlapping ranges')
    keep=[];cursor=0
    for lo,hi in excluded:keep+=events[cursor:lo];cursor=hi
    keep+=events[cursor:end]
    with tempfile.TemporaryDirectory(prefix='r21-extent-audit-') as temp:
        view=Path(temp);shutil.copyfile(path/'input.dtm',view/'input.dtm');(view/'result.json').write_text(json.dumps(dict(r,status=r['capture_status'])));(view/'rsp-events.json').write_text(json.dumps(keep));_,capture=audit_capture(view)
    require(r['first_target_tick']==hits[0]['tick']==150,'First-target metadata mismatch')
    summary={'status':'bounded_route_extent_audited','host':host,'rows':len(rows),'hits':hits,'remaining_targets':int(rows[-1]['gameplay']['targets'][4:],16),'first180_samples_and_geometry_equal_to_accepted':True,'input_prediction_first_difference':mismatch,'capture':capture}
    if r['status']=='route_input_prediction_mismatch':
        require(not r['terminal_points'] and not r['export_points'],'Advanced past input mismatch')
        summary['qualification']='input_contract_mismatch_preserved'
    elif r['status']=='route_horizon_observed':
        require(len(rows)==500 and r['terminal_trigger'] is None and not r['terminal_points'] and not r['export_points'],'Incomplete horizon')
        summary['qualification']='successful_completion_not_observed_within500'
    else:
        n=len(rows);trigger=r['terminal_trigger'];p=r['boundary_points'][-1];last=rows[-1]
        require(trigger==dict(tick=n,targets=last['gameplay']['targets'],stock_stats=p['stock_stats'],stage_flags=p['stage_flags']),'Terminal trigger metadata differs')
        require(all(x['stock_stats'][12:14]!='00' for x in r['boundary_points'][:-1]),'Passed earlier stock exhaustion')
        points=r['terminal_points'];require([p['label'] for p in points]==['before_outcome_poll','outcome_function_entry','outcome_return_before_store','after_outcome_phase_store','vs_exit_entry'],'Missing terminal stages')
        for p in points:
            lo,hi=p['event_range'];matching_reads(p,events[lo:hi],contract)
        before,entry,returned,after,exitpoint=points;outcome=int(r['outcome_hex'],16);require(outcome in (4,6) and int(returned['r3'],16)==outcome and returned['pc']==entry['lr'].lower(),'Outcome return mismatch')
        require(all(p['counters']==''.join(f'{n:08x}' for _ in range(3)) for p in points[:4]),'Outcome not on next processing tick')
        require(before['match'][:2]=='00' and returned['match'][16:18]=='00' and after['match'][:2]=='01' and int(after['match'][16:18],16)==outcome,'Outcome store boundary mismatch')
        timer=int(last['gameplay']['match'][72:80],16);require(all(int(p['match'][72:80],16)==timer for p in points),'Timer advanced through outcome/export')
        require(len(r['terminal_samples'])==1,'Missing completed outcome observation');c=r['terminal_samples'][0];lo,hi=c['row_event_range'];audit_row(c['row'],events[lo:hi],n+1)
        require(c['event_range']==[lo,hi+2] and pairs(events[hi:hi+2])==[('m80453108,8',c['stock_stats'])],'Terminal stock mismatch')
        require(int(c['row']['gameplay']['match'][16:18],16)==outcome and int(c['row']['gameplay']['match'][72:80],16)==timer,'Completed outcome mismatch')
        require([p['label'] for p in r['export_points']]==['after_result_generation','target_mode_exit'],'Missing export stages')
        for p in r['export_points']:
            lo,hi=p['event_range'];matching_reads(p,events[lo:hi],contract,export=True)
            require(int(p['exit_info'][32:34],16)==outcome and int(p['exit_info'][40:48],16)==timer and int(p['match'][72:80],16)==timer,'Export result differs from frozen match')
        require(len({p['pointer'] for p in r['export_points']})==1,'Export pointer changed')
        if outcome==6:require(len(hits)==10 and last['gameplay']['targets']=='000a0000' and int(trigger['stage_flags'],16)&32,'Success without final target')
        else:require(trigger['stock_stats'][12:14]=='00','Game-over without stock exhaustion')
        summary.update({'qualification':'successful_completion_observed' if outcome==6 else 'candidate_natural_failure_observed','terminal_trigger_tick':n,'outcome_tick':n+1,'outcome':outcome,'frozen_exported_match_frame':timer})
    for hit,p in zip(summary['hits'],r['damage_geometry']):
        hit['stage_slot']=slot_map[p['item']['target_joint']]
        hit['position_at_callback']=list(struct.unpack('>3f',bytes.fromhex(p['item']['item_header'])[76:88]))
    return r,summary

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');a=p.parse_args();_,s=audit(BASE/'local/gdb-r21'/a.trial);print(json.dumps(s,indent=2))
if __name__=='__main__':main()
