#!/usr/bin/env python3
"""Audit bounded item lifetimes, victim mutations and preservation of old packets."""
import argparse
from collections import Counter
import hashlib
import json
import struct

from audit_css_probe import pointer
from audit_gdb_inputs import BASE, digest, require
from audit_null_audio_v1 import config, validate_audio_log
from audit_stable_host_v1 import audit_host
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from project_reference_v1 import SECTIONS, pinned_source, unhex, word

CONTRACT = BASE / 'experiments/item-lifetimes-contract-v1.json'
EXTRA = {'lifecycle_points', 'lifecycle_control_ranges', 'lifecycle_boundaries', 'lifecycle_window'}
OFFSETS = [start + 8 * i for start in (116, 212) for i in range(12)]
REGISTERS = ('3', '4', '5', '1a', '1c', '1f', '43')
POINT_KEYS = set('index kind pc registers counters subject capsule_pointer hitbox_index capsule_before capsule_after copy_source resume_pc resume_word return_r3 after_counters event_range'.split())


def victim_bytes(capsule):
    return bytes(capsule[68:70]) + bytes(capsule[116:308])


def mutation(kind, before, r4, r5, source=None):
    """Pinned leaf-function semantics, including all twelve slots and full cursors."""
    data = bytearray(unhex(before, 312))
    def put(offset, value):
        data[offset:offset + 4] = value.to_bytes(4, 'big')
    result = None
    if kind == 'victims_clear':
        for off in OFFSETS:
            put(off, 0)
        data[68:70] = b'\0\0'
    elif kind == 'victims_copy':
        src = unhex(source, 312)
        data[68:70] = src[68:70]
        data[116:308] = src[116:308]
    elif kind in ('victims_insert_1', 'victims_insert_2'):
        group = 1 if kind.endswith('1') else 2
        start, cursor = (116, 68) if group == 1 else (212, 69)
        typ, victim = int(r4, 16), int(r5, 16)
        require(victim != 0, 'Null victim insertion unsupported')
        offsets = list(range(start, start + 96, 8))
        present = next((o for o in offsets if word(data, o) == victim), None)
        timed = typ in ({2, 4, 5, 7, 8} if group == 1 else {2, 5, 7, 8})
        timeout = (int.from_bytes(data[64:66], 'big') >> 4) & 255
        if present is not None:
            if timed:
                put(present + 4, timeout)
            result = 0
        else:
            empty = next((o for o in offsets if word(data, o) == 0), None)
            if empty is None:
                require(data[cursor] < 12, 'Invalid full-array replacement cursor')
            offset = empty if empty is not None else start + 8 * data[cursor]
            put(offset, victim)
            put(offset + 4, timeout if timed else 0)
            if empty is None:
                data[cursor] = (data[cursor] + 1) % 12
            result = 1
    elif kind == 'victims_remove_1':
        for off in range(116, 212, 8):
            if word(data, off) == int(r4, 16):
                put(off, 0)
    elif kind == 'victims_update':
        if word(data, 0):
            for off in OFFSETS:
                if word(data, off) and word(data, off + 4):
                    put(off + 4, word(data, off + 4) - 1)
                    if word(data, off + 4) == 0:
                        put(off, 0)
    else:
        raise ValueError('Unknown victim mutation: ' + kind)
    return data.hex(), result


def live_subject(subject):
    require(set(subject) == {'gobj_pointer', 'item_pointer', 'gobj', 'item_header'}, 'Live subject fields')
    obj, head = unhex(subject['gobj'], 56), unhex(subject['item_header'], 32)
    pointer(subject['gobj_pointer'], 56)
    pointer(subject['item_pointer'], 32)
    require(obj[:3] == bytes.fromhex('000609') and obj[7] == 6, 'Live subject classifier')
    require(obj[44:48].hex() == subject['item_pointer'] and head[4:8].hex() == subject['gobj_pointer'],
            'Live subject backlink')
    require(word(obj, 48) == 0x8026ae10, 'Unexpected item destructor')
    return word(head, 16), word(head, 28)


def point_packets(point, stream, sites, fighter, dol_word):
    require(set(point) == POINT_KEYS and set(point['registers']) == set(REGISTERS), 'Lifecycle point fields')
    pc, regs = point['pc'], point['registers']
    require(pc in sites and point['kind'] == sites[pc]['kind'], 'Unexpected lifecycle site/kind')
    site = sites[pc]
    lo, hi = point['event_range']
    q = [('c', None), ('p40', pc), ('p40', pc), ('m'+pc+',4', site['instruction'])]
    q += [('p'+reg, regs[reg]) for reg in REGISTERS]
    q.append(('m80479d58,c', point['counters']))
    sub = point['subject']
    kind = point['kind']
    def read_live():
        live_subject(sub)
        q.extend([('m'+sub['gobj_pointer']+',38', sub['gobj']), ('m'+sub['item_pointer']+',20', sub['item_header'])])
    if kind == 'item_identity_initialized':
        require(sub['gobj_pointer'] == regs['1a'] and sub['item_pointer'] == regs['1c'], 'Creation registers')
        read_live()
    elif kind == 'item_destroy_requested':
        require(sub['gobj_pointer'] == regs['3'], 'Destroy register')
        read_live()
    elif kind == 'item_userdata_free':
        require(regs['3'] == '804a0be0' and regs['4'] == sub['item_pointer'], 'Item allocator arguments')
        q.append(('m'+format(int(regs['4'], 16)+4, 'x')+',4', sub['gobj_pointer']))
        read_live()
    elif kind == 'gobj_unlinked_free':
        require(set(sub) == {'gobj_pointer', 'gobj'} and sub['gobj_pointer'] == regs['4'] and
                regs['3'] == '804ce38c', 'GObj allocator arguments')
        pointer(sub['gobj_pointer'], 56)
        unhex(sub['gobj'], 56)
        q.append(('m'+sub['gobj_pointer']+',38', sub['gobj']))
    else:
        require(sub is None, 'Unexpected collision subject')
        cap = regs['4'] if kind == 'victims_copy' else regs['3']
        delta = int(cap, 16) - int(fighter, 16) - 2324
        index = delta // 312 if 0 <= delta < 1248 and delta % 312 == 0 else None
        require(point['hitbox_index'] == index, 'Fighter capsule register association')
        require(point['capsule_pointer'] == (cap if index is not None else None), 'Capsule pointer association')
        if index is not None:
            q.append(('m'+cap+',138', point['capsule_before']))
            if kind == 'victims_copy':
                pointer(regs['3'], 312)
                q.append(('m'+regs['3']+',138', point['copy_source']))
            expected, returned = mutation(kind, point['capsule_before'], regs['4'], regs['5'], point['copy_source'])
            require(point['capsule_after'] == expected, 'Victim mutation differs from source semantics')
            if returned is not None:
                require(int(point['return_r3'], 16) == returned, 'Victim insertion return differs')
        else:
            require(point['capsule_before'] is point['capsule_after'] is point['copy_source'] is None,
                    'Payload for unrelated capsule')
    if kind!='victims_copy':require(point['copy_source'] is None,'Unread copy source payload')
    if not kind.startswith('victims_'):
        require(all(point[k] is None for k in ('capsule_pointer','hitbox_index','capsule_before','capsule_after','copy_source')),
                'Capsule fields on item event')
    resume = site['resume'] if site['mode'] == 'fixed' else regs['43']
    require(point['resume_pc'] == resume and point['resume_word'] == dol_word(int(resume, 16)), 'Resume instruction mismatch')
    require(resume not in sites, 'Resume aliases lifecycle breakpoint')
    q += [('m'+resume+',4', point['resume_word']), ('Z0,'+resume+',4', 'ok'), ('z0,'+pc+',4', 'ok'),
          ('c', None), ('p40', resume), ('m'+resume+',4', point['resume_word']), ('p3', point['return_r3']),
          ('m80479d58,c', point['after_counters'])]
    require(point['counters'] == point['after_counters'], 'Lifecycle crosses gameplay boundary')
    if point['capsule_pointer'] is not None:
        q.append(('m'+point['capsule_pointer']+',138', point['capsule_after']))
    q += [('z0,'+resume+',4', 'ok'), ('Z0,'+pc+',4', 'ok')]
    observed = stream[lo//2:hi//2]
    require(len(observed) == len(q) and all(a == command and (value is None or v == value)
            for (a,v),(command,value) in zip(observed,q)), 'Lifecycle packet/metadata mismatch')


def strip_ranges(events, ranges):
    require(all(type(lo) is int and type(hi) is int and 0 <= lo < hi <= len(events) and lo%2 == hi%2 == 0
                for lo,hi in ranges), 'Invalid lifecycle packet range')
    require(all(a[1] <= b[0] for a,b in zip(ranges,ranges[1:])), 'Overlapping/reordered lifecycle ranges')
    out, cursor = [], 0
    for lo,hi in ranges:
        out.extend(events[cursor:lo]); cursor=hi
    out.extend(events[cursor:])
    return out


def shifted(value, ranges):
    if isinstance(value, dict):
        return {k: ([n-sum(hi-lo for lo,hi in ranges if hi<=n) for n in v]
                    if k in ('event_range','row_event_range') else shifted(v,ranges)) for k,v in value.items()}
    if isinstance(value, list):
        return [shifted(x,ranges) for x in value]
    return value


def lifetime_ledger(raw):
    """Track one bounded allocation epoch; reject reuse rather than invent alias behavior."""
    require(raw['lifecycle_window'] == [154,180], 'Unsupported lifecycle window')
    geometries = {g['tick']:g for g in raw['geometry_points']}
    seed = geometries[154]
    bounds = raw['lifecycle_boundaries']
    require([p['tick'] for p in bounds] == list(range(154,181)), 'Lifecycle boundary coverage')
    points = raw['lifecycle_points']
    require([p['index'] for p in points] == list(range(len(points))), 'Lifecycle sequence gap')
    identities, by_gobj, serials = {}, {}, set()
    next_serial = int(bounds[0]['next_serial'],16)
    events_out, references, proven_references, initialized_boundaries = [], [], [], []
    cap_data = [unhex(seed['fighter_hit_capsules'],1248)[312*i:312*(i+1)] for i in range(4)]
    require(all(word(c,0)==0 for c in cap_data), 'Seed active victims require earlier provenance')
    # None = null or deliberately unproven disabled seed bytes; active nonnull must have provenance.
    slots = [[None]*24 for _ in range(4)]
    initialized = [all(word(c,off)==0 for off in OFFSETS) for c in cap_data]
    def add(subject, event_index, identity=None):
        kind, serial = live_subject(subject)
        address, obj = subject['item_pointer'], subject['gobj_pointer']
        require(address not in identities and obj not in by_gobj, 'Address reuse requires generation-aware alias semantics')
        require(serial not in serials, 'Reused item creation serial')
        serials.add(serial)
        record = {'identity': identity or f'item/kind/{kind}/creation_serial/{serial}', 'kind':kind,'serial':serial,
                  'item_pointer':address,'gobj_pointer':obj,'born':event_index,'destroy_requested':None,
                  'userdata_freed':None,'gobj_freed':None}
        identities[address]=record; by_gobj[obj]=record
        return record
    for item in seed['items']:
        short = {k:item[k] for k in ('gobj_pointer','item_pointer','gobj')}
        short['item_header']=item['item_header'][:64]
        target = None
        if 'target_joint' in item:
            slots_data=unhex(seed['stage_target_slots'],84)
            matches=[199+i//4 for i in range(0,84,4) if slots_data[i:i+4].hex()==item['target_joint']]
            require(len(matches)==1,'Ambiguous target seed binding')
            target=f'stage/56/slot/{matches[0]}/target'
        record=add(short,None,target)
        require(record['serial']<next_serial,'Seed serial beyond creation counter')
    def lookup(subject):
        kind,serial=live_subject(subject)
        rec=identities.get(subject['item_pointer'])
        require(rec is not None and rec['gobj_pointer']==subject['gobj_pointer'] and
                (rec['kind'],rec['serial'])==(kind,serial),'Unknown or rebound live item')
        require(rec['userdata_freed'] is None,'Read after item userdata free')
        return rec
    ordered = [(p['event_range'][0],'event',p) for p in points]
    ordered += [(geometries[t]['event_range'][0],'boundary',geometries[t]) for t in range(155,181)]
    ordered.sort(key=lambda p:p[0])
    for _,what,p in ordered:
        if what=='boundary':
            tick=p['tick']
            require(int(bounds[tick-154]['next_serial'],16)==next_serial,'Unobserved item creation/reset')
            actual_live={i['item_pointer'] for i in p['items']}
            expected_live={a for a,r in identities.items() if r['gobj_freed'] is None}
            require(actual_live==expected_live,'Item list differs from allocation lifetime ledger')
            for item in p['items']:
                short={k:item[k] for k in ('gobj_pointer','item_pointer','gobj')};short['item_header']=item['item_header'][:64]
                lookup(short)
            hit=unhex(p['fighter_hit_capsules'],1248)
            for i in range(4):
                cap=hit[312*i:312*(i+1)]
                require(victim_bytes(cap)==victim_bytes(cap_data[i]),'Unobserved victim mutation at completed boundary')
                if initialized[i]:initialized_boundaries.append({'tick':tick,'hitbox':i})
                if word(cap,0) or initialized[i]:
                    for slot,off in enumerate(OFFSETS):
                        address=cap[off:off+4].hex()
                        if word(cap,off):
                            require(slots[i][slot]==address and address in identities,'Active victim has no insertion provenance')
                            rec=identities[address]
                            reference={'tick':tick,'hitbox':i,'array':slot//12+1,'entry':slot%12,
                                'raw_pointer':address,'identity':rec['identity'],'kind':rec['kind'],'creation_serial':rec['serial'],
                                'lifetime':'retired' if rec['userdata_freed'] is not None else 'live',
                                'userdata_free_event':rec['userdata_freed'],'gobj_free_event':rec['gobj_freed']}
                            proven_references.append(reference)
                            if word(cap,0):references.append(reference)
                cap_data[i]=cap
            continue
        kind,index,sub=p['kind'],p['index'],p['subject']
        counters=unhex(p['counters'],12)
        require(154<=word(counters,0)<180 and word(counters,0)==word(counters,4)==word(counters,8),
                'Event outside bounded predecessor phase')
        out={'index':index,'kind':kind,'counters':p['counters'],'identity':None,'hitbox':p['hitbox_index']}
        if kind=='item_identity_initialized':
            rec=add(sub,index)
            require(rec['serial']==next_serial,'Creation serial sequence differs')
            next_serial+=1
            require(next_serial<2**32,'Creation serial wrap requires separate contract')
            out['identity']=rec['identity']
        elif kind in ('item_destroy_requested','item_userdata_free'):
            rec=lookup(sub)
            field='destroy_requested' if kind=='item_destroy_requested' else 'userdata_freed'
            require(rec[field] is None,'Duplicate lifetime event')
            rec[field]=index;out['identity']=rec['identity']
        elif kind=='gobj_unlinked_free':
            rec=by_gobj.get(sub['gobj_pointer'])
            obj=unhex(sub['gobj'],56)
            if rec is not None:
                require(rec['userdata_freed'] is not None and rec['gobj_freed'] is None,'GObj free order differs')
                require(obj[:3]==bytes.fromhex('000609') and obj[7]==255 and word(obj,44)==0,'GObj userdata not removed before free')
                rec['gobj_freed']=index;out['identity']=rec['identity']
            else:
                require(obj[:3]!=bytes.fromhex('000609'),'Unobserved item GObj lifetime')
        elif p['hitbox_index'] is not None:
            i=p['hitbox_index'];before=unhex(p['capsule_before'],312);after=unhex(p['capsule_after'],312)
            require(victim_bytes(before)==victim_bytes(cap_data[i]),'Unobserved victim mutation before leaf entry')
            expected,_=mutation(kind,p['capsule_before'],p['registers']['4'],p['registers']['5'],p['copy_source'])
            require(expected==p['capsule_after'],'Victim mutation differs from source semantics')
            if kind.startswith('victims_insert_'):
                victim=p['registers']['5'];rec=identities.get(victim)
                require(p['registers']['4']=='00000000' and rec is not None and rec['userdata_freed'] is None,
                        'Insertion victim lacks live item/type provenance')
                out['identity']=rec['identity']
                group=0 if kind.endswith('1') else 1
                for slot in range(group*12,(group+1)*12):
                    if after[OFFSETS[slot]:OFFSETS[slot]+4].hex()==victim:slots[i][slot]=victim
            elif kind=='victims_copy':
                delta=int(p['registers']['3'],16)-int(seed['fighter_pointer'],16)-2324
                require(0<=delta<1248 and delta%312==0,'Untyped copy source requires separate lifetime evidence')
                j=delta//312
                require(victim_bytes(unhex(p['copy_source'],312))==victim_bytes(cap_data[j]),'Copy source ledger mismatch')
                slots[i]=slots[j].copy();initialized[i]=initialized[j]
            elif kind=='victims_clear':initialized[i]=True
            for slot,off in enumerate(OFFSETS):
                if word(after,off)==0:slots[i][slot]=None
            cap_data[i]=after
        events_out.append(out)
    require(all(r['userdata_freed'] is None or r['gobj_freed'] is not None for r in identities.values()),
            'Unfinished item destruction at window end')
    return {'window':[154,180],'identities':list(identities.values()),'events':events_out,'active_victim_references':references,
            'proven_victim_references':proven_references,'initialized_hitboxes':initialized_boundaries,
            'event_kind_counts':dict(Counter(p['kind'] for p in points)),
            'fighter_mutation_counts':dict(Counter(p['kind'] for p in points if p['hitbox_index'] is not None)),
            'created':sum(r['born'] is not None for r in identities.values()),
            'freed':sum(r['userdata_freed'] is not None for r in identities.values()),'address_reuse_observed':False}


def audit(path):
    raw=json.loads((path/'result.json').read_text()); events=json.loads((path/'rsp-events.json').read_text());stream=pairs(events)
    require(raw['status']=='route_terminal_export_observed' and raw['runner_version']=='item-lifetimes-v1','Incomplete lifecycle route')
    host=audit_host(path,raw)
    require(digest(path/'executed-runner.ps1')==digest(BASE/'scripts/run_gdb_item_lifetimes_v1.ps1'),'Executed lifetime runner changed')
    baseline_path=BASE/'local/gdb-r21/joint-bindings-01'
    report=json.loads((BASE/'experiments/joint-bindings-validation-v1.json').read_text())
    for name in ('result.json','rsp-events.json'):
        require(digest(baseline_path/name)==report['evidence_sha256'][str((baseline_path/name).relative_to(BASE))],'Joint control changed')
    baseline=json.loads((baseline_path/'result.json').read_text())
    for key in ('movie_sha256','recipe_sha256','alignment_recipe_sha256','binding_control_sha256','audio_backend_requested'):
        require(raw[key]==baseline[key],'Fixture/config identity differs: '+key)
    for name,key in [('input.dtm','movie_sha256'),('route-recipe.json','recipe_sha256'),('alignment-recipe.json','alignment_recipe_sha256')]:
        require(digest(path/name)==raw[key],'Archived fixture changed')
    for name in ('Dolphin.ini','Logger.ini','GCPadNew.ini'):
        a=(path/'initial-config'/name).read_text().replace(path.name,'TRIAL')
        b=(baseline_path/'initial-config'/name).read_text().replace(baseline_path.name,'TRIAL')
        require(a==b,'Initial configuration differs: '+name)
    final,old=config(path/'User/Config/Dolphin.ini'),config(baseline_path/'User/Config/Dolphin.ini')
    for section,key in [('DSP','Backend'),('DSP','DSPThread'),('DSP','EnableJIT'),('Core','DSPHLE')]:
        require(final.get(section,key,fallback=None)==old.get(section,key,fallback=None),'Persisted DSP setting differs')
    validate_audio_log((path/'User/Logs/dolphin.log').read_text())
    contract=json.loads(CONTRACT.read_text());sites=contract['sites']
    for rel,sha in contract['pinned_source_sha256'].items():
        require(hashlib.sha256(pinned_source(rel)).hexdigest()==sha,'Pinned lifetime source differs')
    dol=(BASE.parents[1]/'orig/GALE01/sys/main.dol').read_bytes()
    require(hashlib.sha1(dol).hexdigest()==contract['original_dol_sha1'],'Original DOL changed')
    def dol_word(address):
        for off,addr,size in zip(struct.unpack('>18I',dol[:72]),struct.unpack('>18I',dol[72:144]),struct.unpack('>18I',dol[144:216])):
            if addr<=address<=addr+size-4:return dol[off+address-addr:off+address-addr+4].hex()
        raise ValueError('Unmapped instruction address')
    for pc,site in sites.items():require(dol_word(int(pc,16))==site['instruction'],'Site instruction differs')
    require([p['enabled'] for p in raw['lifecycle_control_ranges']]==[True,False],'Missing arm/disarm')
    ranges=[]
    for p in raw['lifecycle_control_ranges']:
        lo,hi=p['event_range'];opcode='Z' if p['enabled'] else 'z'
        require(stream[lo//2:hi//2]==[(opcode+'0,'+pc+',4','ok') for pc in sites],'Arm/disarm packet mismatch')
        ranges.append(p['event_range'])
    for p in raw['lifecycle_boundaries']:
        lo,hi=p['event_range']
        require(stream[lo//2:hi//2]==[('m804d6d10,4',p['next_serial'])],'Creation counter packet mismatch')
        ranges.append(p['event_range'])
        geo=next(g for g in raw['joint_points'] if g['tick']==p['tick'])
        require(lo==geo['event_range'][1],'Lifecycle boundary not after joint snapshot')
    armed=raw['lifecycle_control_ranges'][0]['event_range'][1]
    disarmed=raw['lifecycle_control_ranges'][1]['event_range'][0]
    require(armed==raw['lifecycle_boundaries'][0]['event_range'][1]+2*len(sites),'Wrong arm location')
    require(disarmed==raw['lifecycle_boundaries'][-1]['event_range'][1],'Wrong disarm location')
    fighter=raw['samples'][153]['gameplay']['fighter_pointer']
    for point in raw['lifecycle_points']:
        lo,hi=point['event_range'];require(armed<=lo<hi<=disarmed,'Lifecycle event while disarmed')
        point_packets(point,stream,sites,fighter,dol_word);ranges.append(point['event_range'])
    require([p['event_range'] for p in raw['lifecycle_points']]==sorted(p['event_range'] for p in raw['lifecycle_points']),
            'Lifecycle events reordered')
    ranges.sort();stripped=strip_ranges(events,ranges)
    require(first_difference(pairs(json.loads((baseline_path/'rsp-events.json').read_text())),pairs(stripped)) is None,
            'Original packet stream differs after removing audited lifecycle episodes')
    sections=(*SECTIONS,'joint_points')
    require(first_difference({k:baseline[k] for k in sections},shifted({k:raw[k] for k in sections},ranges)) is None,
            'Original field/packet association differs')
    ledger=lifetime_ledger(raw)
    return raw,{'status':'bounded_item_lifetimes_route_audited','host':host,'ledger':ledger,
                'old_packet_stream_difference':None,'old_retained_fields_difference':None,
                'added_rsp_pairs':(len(events)-len(stripped))//2,'paired_ticks':len(raw['samples']),
                'completed_outcome_tick':raw['terminal_samples'][-1]['row']['scene_after'],'exported_match_frame':322}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');args=p.parse_args()
    _,summary=audit(BASE/'local/gdb-r21'/args.trial);print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
