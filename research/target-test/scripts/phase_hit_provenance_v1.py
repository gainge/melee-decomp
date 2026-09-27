"""Bind phase-local primary hitboxes to joints and observed victim insertions."""
from audit_gdb_inputs import require
from audit_item_lifetimes_v1 import OFFSETS, lifetime_ledger, mutation, victim_bytes
from gameplay_phase_view_v1 import cut, integer
from hit_flag_v1 import flag


def key(p):
    return p['tick'], p['kind'], p.get('priority', -1)


def track(raw):
    ledger = lifetime_ledger(raw)  # Full 154..180 epoch proves no allocations/reuse.
    identities = {r['item_pointer']: r for r in ledger['identities']}
    seed = next(g for g in raw['geometry_points'] if g['tick'] == 154)
    caps = [bytes.fromhex(seed['fighter_hit_capsules'])[312*i:312*(i+1)] for i in range(4)]
    slots = [[None]*24 for _ in range(4)]
    initialized = [all(int.from_bytes(c[o:o+4], 'big') == 0 for o in OFFSETS) for c in caps]
    phases = [p for p in raw['phase_points'] if p['state'] is not None and p['tick'] > 154]
    ordered = [(p['event_range'][0], 'event', p) for p in raw['lifecycle_points']]
    ordered += [(p['event_range'][0], 'phase', p) for p in phases]
    ordered.sort(key=lambda x: x[0]); result = {}
    for position, what, p in ordered:
        if what == 'phase':
            data = bytes.fromhex(p['state']['geometry']['fighter_hit_capsules']); rows = []
            for i in range(4):
                cap = data[312*i:312*(i+1)]
                require(victim_bytes(cap) == victim_bytes(caps[i]), 'Unobserved phase victim mutation')
                qualified = initialized[i] or int.from_bytes(cap[:4], 'big') != 0
                victims = []
                for j, off in enumerate(OFFSETS):
                    address = cap[off:off+4].hex(); origin = slots[i][j]
                    if not qualified:
                        victims.append(dict(array=j//12+1, entry=j%12, qualification='uninitialized_disabled')); continue
                    if address == '00000000':
                        require(origin is None, 'Null phase victim retains insertion identity')
                        victims.append(dict(array=j//12+1, entry=j%12, reference=None, timeout=int.from_bytes(cap[off+4:off+8], 'big'))); continue
                    require(origin is not None and origin['address'] == address and address in identities, 'Phase victim lacks insertion provenance')
                    rec = identities[address]; freed = rec['userdata_freed']
                    retired = freed is not None and raw['lifecycle_points'][freed]['event_range'][1] <= position
                    victims.append(dict(array=j//12+1, entry=j%12, reference=dict(id=f'item/kind/{rec["kind"]}/creation_serial/{rec["serial"]}', target_alias=rec['identity'], creation_serial=rec['serial'], lifetime='retired' if retired else 'live', insertion_event=origin['event'], copied_at=list(origin['copied_at'])), timeout=int.from_bytes(cap[off+4:off+8], 'big')))
                rows.append(victims); caps[i] = cap
            result[key(p)] = rows
            continue
        if p['hitbox_index'] is None: continue
        i = p['hitbox_index']; before = bytes.fromhex(p['capsule_before']); after = bytes.fromhex(p['capsule_after'])
        require(victim_bytes(before) == victim_bytes(caps[i]), 'Unobserved victim mutation before phase leaf')
        expected, _ = mutation(p['kind'], p['capsule_before'], p['registers']['4'], p['registers']['5'], p['copy_source'])
        require(expected == p['capsule_after'], 'Phase victim leaf semantics differ')
        if p['kind'].startswith('victims_insert_'):
            address = p['registers']['5']; rec = identities.get(address)
            require(rec is not None and p['registers']['4'] == '00000000', 'Phase insertion is not a proven item')
            freed = rec['userdata_freed']; require(freed is None or p['index'] < freed, 'Phase insertion follows item free')
            first = 0 if p['kind'].endswith('1') else 12
            for j in range(first, first+12):
                if after[OFFSETS[j]:OFFSETS[j]+4].hex() == address:
                    if slots[i][j] is None or slots[i][j]['address'] != address:
                        slots[i][j] = dict(address=address, event=p['index'], copied_at=[])
        elif p['kind'] == 'victims_copy':
            delta = int(p['registers']['3'], 16)-int(seed['fighter_pointer'], 16)-2324
            require(0 <= delta < 1248 and delta%312 == 0, 'Unknown phase victim copy source')
            source = delta//312
            require(victim_bytes(bytes.fromhex(p['copy_source'])) == victim_bytes(caps[source]), 'Phase victim copy source differs')
            slots[i] = [None if s is None else dict(address=s['address'], event=s['event'], copied_at=s['copied_at']+[p['index']]) for s in slots[source]]
            initialized[i] = initialized[source]
        elif p['kind'] == 'victims_clear': initialized[i] = True
        for j, off in enumerate(OFFSETS):
            if after[off:off+4] == b'\0'*4: slots[i][j] = None
        caps[i] = after
    require(len(result) == len(phases), 'Duplicate phase victim keys')
    return result


def view(raw):
    provenance = track(raw); output = []
    for p in raw['phase_points']:
        if p['state'] is None: continue
        s = p['state']; joints = {n['pointer']: f'player/0/entity/0/part/{n["part_index"]}' for n in s['joint_data']}
        data = s['geometry']['fighter_hit_capsules']; hits = []
        for i in range(4):
            c = cut(data, 312*i, 312); active = integer(c, 0) != 0
            row = dict(id=f'player/0/entity/0/hitbox/{i}', state=integer(c, 0))
            if active:
                require(cut(c, 72, 4) in joints, 'Unknown active phase hit joint')
                row.update(joint=joints[cut(c, 72, 4)], hit_id=integer(c, 4), count=integer(c, 8), damage=cut(c, 12, 4), offset=cut(c, 16, 12), scale=cut(c, 28, 4), angle=integer(c, 32, signed=True), parameters=cut(c, 36, 28), flags=cut(c, 64, 4), cursors=cut(c, 68, 2), stored_positions_and_distance=cut(c, 76, 40), hit_grabbed_victim_only=flag(cut(c, 308, 4)))
            if key(p) in provenance: row['victims'] = provenance[key(p)][i]
            else:
                require(not active, 'Active phase hitbox before proven victim window')
                row['victims_qualification'] = 'outside_observed_lifecycle_window'
            hits.append(row)
        output.append(dict(tick=p['tick'], kind=p['kind'], priority=p.get('priority', -1), hitboxes=hits))
    return output


LIMITS = ['Only the already audited no-allocation lifecycle epoch154..180 supplies victim provenance. Tick84 has disabled hitboxes and no promoted victim references.',
          'Insertion identity and phase-relative live/retired state are retained. This fixture proves no address reuse; active reuse collisions require the separate generation-aware experiment.',
          'Disabled hitbox payloads, uninitialized victim slots and the31 residual bits of the primary owner/flag union remain raw-only. The active primary bit uses the existing original-DOL proof; item/thrown owner variants are separate.',
          'Stored capsule positions are observed values, not proof of fresh joint evaluation or native collision reproduction.']
