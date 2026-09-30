"""Victim-array mutation semantics and the bounded Item allocation-lifetime ledger.

Verbatim extraction of the parts of the retired lifetime audit that the native
fighter-hit tests still call.
"""
from collections import Counter

from capture import require
from decode import pointer, unhex, word

OFFSETS = [start + 8 * i for start in (116, 212) for i in range(12)]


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
