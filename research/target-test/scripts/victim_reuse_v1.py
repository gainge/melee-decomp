"""Bounded victim provenance plus address equality across observed item reuse.

The allocation ledger establishes lifetimes. This companion replays primary
fighter victim writes, preserving the original insertion when an address is
already present. Address classes encode pointer equality independently of IDs.
"""
from collections import Counter

from allocation_ledger_v1 import ledger
from audit_gdb_inputs import require
from audit_item_lifetimes_v1 import OFFSETS, mutation, victim_bytes
from project_reference_v1 import unhex, word


class RememberedSlots:
    def __init__(self, capsules):
        self.data = [unhex(c, 312) for c in capsules]
        require(len(self.data) == 4, 'Expected four primary hitboxes')
        require(all(word(c, 0) == 0 for c in self.data),
                'Active seed needs earlier victim provenance')
        self.origins = [[None] * 24 for _ in range(4)]
        self.initialized = [all(word(c, off) == 0 for off in OFFSETS)
                            for c in self.data]

    def observe(self, hitbox, capsule):
        data = unhex(capsule, 312)
        require(victim_bytes(data) == victim_bytes(self.data[hitbox]),
                'Unobserved victim mutation')
        self.data[hitbox] = data
        return data

    def apply(self, p, live_items, source_hitbox=None):
        i, kind = p['hitbox_index'], p['kind']
        before = self.observe(i, p['capsule_before'])
        expected, returned = mutation(kind, p['capsule_before'],
                                      p['registers']['4'], p['registers']['5'],
                                      p['copy_source'])
        require(expected == p['capsule_after'], 'Victim write differs from source')
        after = unhex(expected, 312)
        if kind.startswith('victims_insert_'):
            address = p['registers']['5']
            require(p['registers']['4'] == '00000000' and address in live_items,
                    'Insertion lacks live item/type provenance')
            require(int(p['return_r3'], 16) == returned, 'Insertion return differs')
            require(self.initialized[i], 'Insertion into unproven seed array')
            group = range(0, 12) if kind.endswith('1') else range(12, 24)
            matches = [s for s in group if after[OFFSETS[s]:OFFSETS[s]+4].hex() == address]
            require(len(matches) == 1, 'Ambiguous inserted victim slot')
            slot = matches[0]
            if returned:
                self.origins[i][slot] = {'id': live_items[address],
                                        'insert_event': p['index']}
            else:
                # Equal address: the leaf returns without rewriting the victim.
                # A new allocation at that address must not replace provenance.
                require(self.origins[i][slot] is not None,
                        'Existing victim has no original insertion')
        elif kind == 'victims_copy':
            require(source_hitbox is not None, 'Copy source lacks fighter provenance')
            source = self.observe(source_hitbox, p['copy_source'])
            require(victim_bytes(source) == victim_bytes(after), 'Copy differs')
            self.origins[i] = self.origins[source_hitbox].copy()
            self.initialized[i] = self.initialized[source_hitbox]
        elif kind == 'victims_clear':
            self.initialized[i] = True
        for slot, off in enumerate(OFFSETS):
            if word(after, off) == 0:
                self.origins[i][slot] = None
            elif not kind.startswith('victims_insert_') and kind != 'victims_copy':
                require(after[off:off+4] == before[off:off+4],
                        'Unmodeled nonnull victim write')
        self.data[i] = after
        return returned


def project(raw):
    allocation, life = ledger(raw)
    geometry = {p['tick']: p for p in raw['geometry_points'] if p['tick'] >= 154}
    require(sorted(geometry) == list(range(154, 241)), 'Victim boundary coverage')
    seed = geometry[154]
    fighter = int(seed['fighter_pointer'], 16)
    data = unhex(seed['fighter_hit_capsules'], 1248)
    state = RememberedSlots([data[i*312:(i+1)*312].hex() for i in range(4)])
    histories = {a: records for (kind, a), records in life.history.items() if kind == 'item'}
    address_class = {a: 'item-address/' + records[0]['id'] for a, records in histories.items()}
    id_address = {r['id']: a for a, records in histories.items() for r in records}
    classes = sorted([{'id': address_class[a], 'generations': [r['id'] for r in records]}
                      for a, records in histories.items()], key=lambda r: r['id'])
    live = {a: records[0]['id'] for a, records in histories.items()
            if records[0]['origin'] == 'seed'}
    births = {r['origin']: r for r in allocation['generations'] if r['kind'] == 'item'}
    references, boundaries, events, locations = [], [], [], set()

    def ref_location(path, off, address):
        require(address in address_class, 'Victim address lacks allocation history')
        locations.add((tuple(path), off))

    def capsule_locations(path, capsule, origins, initialized):
        if not initialized:
            return
        d = unhex(capsule, 312)
        for slot, off in enumerate(OFFSETS):
            if word(d, off):
                origin = origins[slot]
                require(origin is not None and id_address[origin['id']] == d[off:off+4].hex(),
                        'Victim bytes differ from original insertion')
                ref_location(path, off, d[off:off+4].hex())

    def snapshot(p):
        require(int(p['fighter_pointer'], 16) == fighter, 'Primary fighter changed')
        d = unhex(p['fighter_hit_capsules'], 1248)
        out = {'tick': p['tick'], 'hitboxes': []}
        for i in range(4):
            cap = state.observe(i, d[i*312:(i+1)*312].hex())
            qualified = state.initialized[i]
            require(not word(cap, 0) or qualified, 'Active victim array lacks provenance')
            row = {'hitbox': i, 'active_bits': cap[:4].hex(), 'qualified': qualified}
            if qualified:
                row.update(cursors=cap[68:70].hex(), slots=[])
                for slot, off in enumerate(OFFSETS):
                    entry = {'timeout_bits': cap[off+4:off+8].hex(), 'reference': None}
                    address = cap[off:off+4].hex()
                    if word(cap, off):
                        origin = state.origins[i][slot]
                        require(origin is not None and id_address[origin['id']] == address,
                                'Victim bytes differ from original insertion')
                        current = live.get(address)
                        reference = dict(origin, address_class=address_class[address],
                                         lifetime='live' if current == origin['id'] else 'retired',
                                         current_item=current,
                                         aliases_new_generation=current is not None and current != origin['id'])
                        entry['reference'] = reference
                        references.append(dict(reference, tick=p['tick'], hitbox=i,
                                               array=slot//12+1, entry=slot%12,
                                               active=word(cap, 0) != 0))
                        j = next(j for j, q in enumerate(raw['geometry_points']) if q is p)
                        ref_location(['geometry_points', j, 'fighter_hit_capsules'], i*312+off, address)
                    row['slots'].append(entry)
            else:
                row['exclusion'] = 'Disabled seed victim bytes have no write provenance'
            out['hitboxes'].append(row)
        out['live_items'] = sorted([{'id': identity, 'address_class': address_class[a]}
                                    for a, identity in live.items()], key=lambda r: r['id'])
        boundaries.append(out)

    snapshot(seed)
    timeline = [(p['event_range'][0], 'event', p) for p in raw['lifecycle_points']]
    timeline += [(p['event_range'][0], 'boundary', p) for t, p in geometry.items() if t > 154]
    timeline.sort(key=lambda row: row[0])
    for _, what, p in timeline:
        if what == 'boundary':
            snapshot(p)
            continue
        index, kind = p['index'], p['kind']
        counters = unhex(p['counters'], 12)
        tick = word(counters, 0) + 1
        require(155 <= tick <= 240 and word(counters, 0) == word(counters, 4) == word(counters, 8),
                'Victim event outside allocation window')
        if kind == 'item_identity_initialized':
            address = p['subject']['item_pointer']
            record = births['lifecycle/' + str(index)]
            require(address not in live and id_address[record['id']] == address, 'Item birth replay differs')
            live[address] = record['id']
        elif kind == 'item_userdata_free':
            address = p['subject']['item_pointer']
            require(address in live, 'Item retirement replay differs')
            del live[address]
        elif kind.startswith('victims_') and p['hitbox_index'] is not None:
            i = p['hitbox_index']
            require(0 <= i < 4, 'Invalid primary hitbox index')
            cap_address = f'{fighter+2324+312*i:08x}'
            require(p['capsule_pointer'] == cap_address and
                    p['registers']['4' if kind == 'victims_copy' else '3'] == cap_address,
                    'Victim destination differs from fighter hitbox')
            path = ['lifecycle_points', index]
            capsule_locations(path+['capsule_before'], p['capsule_before'],
                              state.origins[i], state.initialized[i])
            source = None
            if kind == 'victims_copy':
                delta = int(p['registers']['3'], 16) - fighter - 2324
                require(0 <= delta < 1248 and delta % 312 == 0, 'Untyped victim copy source')
                source = delta // 312
                capsule_locations(path+['copy_source'], p['copy_source'],
                                  state.origins[source], state.initialized[source])
            out = {'event': index, 'tick': tick, 'kind': kind, 'hitbox': i}
            if kind.startswith('victims_insert_'):
                address = p['registers']['5']
                require(address in live, 'Insertion references retired or unknown item')
                ref_location(path+['registers', '5'], 0, address)
                out.update(argument_item=live[address], address_class=address_class[address])
            elif kind == 'victims_remove_1':
                address = p['registers']['4']
                ref_location(path+['registers', '4'], 0, address)
                out.update(argument_item=live.get(address), address_class=address_class[address])
            returned = state.apply(p, live, source)
            if returned is not None:
                out['returned'] = returned
            if source is not None:
                out['source_hitbox'] = source
            capsule_locations(path+['capsule_after'], p['capsule_after'],
                              state.origins[i], state.initialized[i])
            events.append(out)
    return {'schema': 'r21-victim-reuse-v1', 'window': [154, 240],
            'address_classes': classes, 'boundaries': boundaries, 'events': events,
            'references': references,
            'counts': {'references': len(references),
                       'active': sum(r['active'] for r in references),
                       'retired': sum(r['lifetime'] == 'retired' for r in references),
                       'aliases_new_generation': sum(r['aliases_new_generation'] for r in references),
                       'mutations': dict(Counter(e['kind'] for e in events))}}, life, locations
