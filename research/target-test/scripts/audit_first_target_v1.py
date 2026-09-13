#!/usr/bin/env python3
"""Audit first-target damage and bounded route input without qualifying full replay."""
import argparse
import json
import math
import shutil
import struct
import tempfile
from pathlib import Path
from audit_gdb_inputs import BASE,audit as audit_inputs,digest,require
from audit_css_probe import pointer
from audit_transition_probe import first_difference,transitions,audit as audit_neutral
from audit_stable_host_v1 import audit_host
from audit_terminal_v1 import pairs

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
    require(g['stage'] == '00000038' and g['targets'] in ('000a000a','000a0009'), 'Wrong course/targets')


def validate_route_pads(rows):
    previous=0x1000;counts={k:None for k in ('master','copy','game')};observed=[]
    for tick,row in enumerate(rows,1):
        raw=bytes.fromhex(row['raw']);lib=bytes.fromhex(row['pad_lib'])
        button=int.from_bytes(raw[:2],'big');axes=list(struct.unpack('4b',raw[2:6]))
        # The guest SDK default AnalogMode0x300 discards analog A/B; audit the consumed PAD layer, not Dolphin's pre-SI structure.
        analogs=bytes(4)
        require(raw[6:10]==analogs and raw[10]==0,'Unexpected movie trigger/analog/error input')
        require(lib[20:22]==bytes([0,30]) and lib[24:28]==bytes(4) and lib[28:32]==bytes([0,1,80,0]) and lib[38]==80,'Unsupported clamp/ADC configuration')
        # This route prefix stays within radius80; do not approximate sqrtf clamping.
        for x,y in (axes[:2],axes[2:]):require(x*x+y*y<=80*80,'Route reaches unqualified circular clamp')
        conditioned=button
        for (x,y),bits in zip((axes[:2],axes[2:]),((0x10000,0x20000,0x40000,0x80000),(0x100000,0x200000,0x400000,0x800000))):
            if x*x+y*y<30*30:continue
            # Supported vectors are strictly within cardinal sectors, never diagonal ties.
            require(abs(x)!=abs(y),'Unqualified ADC diagonal boundary')
            conditioned|=bits[2 if x<0 else 3] if abs(x)>abs(y) else bits[1 if y<0 else 0]
        start,interval=struct.unpack_from('>2I',lib,12)
        for name in counts:
            data=bytes.fromhex(row[name]);require(len(data)==272 and data[65]==0,'Pad size/error')
            held,last,pressed,repeat,released,count=struct.unpack_from('>6I',data)
            require((held,last,pressed,released)==(conditioned,previous,conditioned&~previous,previous&~conditioned),'Conditioned button/history mismatch')
            if conditioned!=previous:expected_repeat,expected_count=conditioned&~previous,start
            else:
                require(counts[name] is not None,'Missing repeat prior')
                expected_count=(counts[name]-1)&0xffffffff;expected_repeat=0
                if expected_count==0:expected_repeat,expected_count=conditioned,interval
            require((repeat,count)==(expected_repeat,expected_count),'Repeat-state mismatch');counts[name]=count
            require(data[24:28]==raw[2:6] and data[28:32]==analogs,'Clamped axis/analog bytes mismatch')
            require(data[32:48]==b''.join(struct.pack('>f',a/80) for a in axes) and data[48:64]==bytes(8)+struct.pack('>2f',analogs[2]/255,analogs[3]/255),'Normalized pad axes mismatch')
        previous=conditioned
        observed.append({'tick':tick,'raw_buttons':button,'raw_axes':axes,'conditioned_buttons':conditioned})
    return observed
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
    r=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text())
    require(r['status']=='first_target_damage_observed' and r['runner_version']=='first-target-v1','Incomplete first-target probe')
    pairs(events)
    host=audit_host(path,r);recipe=json.loads((path/'route-recipe.json').read_text())
    require(digest(path/'route-recipe.json')==r['recipe_sha256'] and digest(path/'input.dtm')==r['movie_sha256']==recipe['movie_sha256'],'Recipe/movie identity mismatch')
    a,b=r['damage_event_range'];require(a%2==b%2==0 and 0<a<b<len(events),'Invalid damage packet range')
    with tempfile.TemporaryDirectory(prefix='r21-target-audit-') as temp:
        view=Path(temp);shutil.copyfile(path/'input.dtm',view/'input.dtm')
        projected=dict(r,status=r['capture_status']);(view/'result.json').write_text(json.dumps(projected))
        (view/'rsp-events.json').write_text(json.dumps(events[:a]+events[b:]));_,capture=audit_capture(view)
        prelude=dict(projected,samples=r['samples'][:84],tick_budget=84,first_hud_tick=None,first_timer_tick=None)
        (view/'result.json').write_text(json.dumps(prelude));(view/'rsp-events.json').write_text(json.dumps(events[:r['prefix_event_end']]))
        _,prefix=audit_neutral(view,action=False)
    control=BASE/'local/gdb-r21/stable-neutral-01/result.json'
    require(digest(control)==r['control_sha256'],'Neutral control identity mismatch')
    require(first_difference(r['samples'][:84],json.loads(control.read_text())['samples'][:84]) is None,'Neutral prefix changed')
    points=r['damage_points'];require([p['label'] for p in points]==['damage_callback_entry','after_counter_update'],'Missing damage stages')
    words={'802d85f4':'7c0802a6','802d8604':'38600001'}
    for p in points:
        lo,hi=p['event_range'];actual=pairs(events[lo:hi]);require(len(actual)==len(dict(actual)),'Repeated damage point reads')
        expected={'p40':p['pc'],'m'+p['pc']+',4':words[p['pc']],'p3':p['r3'],'p43':p['lr'],'m80479d58,c':p['counters'],'m8049ed9a,4':p['targets'],'m8049e74c,4':p['stage_flags'],'m8046b6a0,30':p['match'],'m80479d30,6':p['route']}
        require(dict(actual)=={k:v.lower() for k,v in expected.items()},'Damage packet/metadata mismatch')
    before,after=points;require(before['targets']=='000a000a' and after['targets']=='000a0009','Not first target decrement')
    require(before['counters']==after['counters'] and before['match']==after['match'],'Damage changed phase/timer during synchronous counter call')
    tick=r['first_target_tick'];require(tick==len(r['samples']) and r['samples'][-1]['gameplay']['targets']=='000a0009','Incomplete first-hit boundary')
    require(all(x['gameplay']['targets']=='000a000a' for x in r['samples'][:-1]),'Earlier target change')
    require(struct.unpack('>3I',bytes.fromhex(before['counters']))==(tick-1,)*3,'Damage callback not in first-hit scheduler tick')
    require(int(after['stage_flags'],16)&0x20==0 and r['samples'][-1]['gameplay']['match'][16:18]=='00','First hit was incorrectly classified as completion')
    # Compare the candidate per-entry prediction explicitly; a drift is reported, not silently corrected.
    button_bits={'A':0x100,'B':0x200,'X':0x400,'Y':0x800,'Z':0x10,'L':0x40,'R':0x20,'S':0x1000}
    prediction=[]
    for i,entry in enumerate(recipe['expanded_entries'][:max(0,tick-84)],85):
        prediction.append({'tick':i,'raw_buttons':sum(button_bits[k] for k in entry['buttons']),'raw_axes':[x-128 for x in entry['axes']]})
    actual=[{k:x[k] for k in ('tick','raw_buttons','raw_axes')} for x in capture['edges'][84:]]
    return r,{'status':'bounded_first_target_damage_pass','host':host,'neutral_prefix_audit':prefix,'capture_packet_ranges':[[0,a],[b,len(events)]],
        'first_target_completed_tick':tick,'damage_raw_counters':list(struct.unpack('>3I',bytes.fromhex(before['counters']))),'remaining_targets_before_after':[10,9],
        'candidate_entry_prediction_first_difference':first_difference(prediction,actual),'observed_inputs':capture['edges'],
        'scope':'First target damage and paired packet fields, repeated samples as an oracle; not full-clear or general analog/fighter input qualification.'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');a=p.parse_args();_,s=audit(BASE/'local/gdb-r21'/a.trial);print(json.dumps(s,indent=2))
if __name__=='__main__':main()
