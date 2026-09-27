#!/usr/bin/env python3
"""Audit complete item reads and exact recovery of the accepted phase stream."""
import argparse
import hashlib
import json
import struct
from audit_gdb_inputs import BASE, digest, require
from audit_gameplay_phases_v1 import Cursor, addr, COMMON
from audit_item_lifetimes_v1 import shifted, strip_ranges
from audit_stable_host_v1 import audit_host
from audit_null_audio_v1 import validate_audio_log
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from project_reference_v1 import pinned_source

FIELDS = (*COMMON, 'partmap_points', 'phase_points', 'phase_control_ranges', 'phase_ticks')


def exact(left, right, label):
    difference = first_difference(left, right)
    require(difference is None, label + ': ' + json.dumps(difference, sort_keys=True))


def binary():
    data = (BASE.parents[1]/'orig/GALE01/sys/main.dol').read_bytes()
    require(hashlib.sha1(data).hexdigest() == '08e0bf20134dfcb260699671004527b2d6bb1a45', 'Original DOL changed')
    sections = zip(struct.unpack('>18I', data[:72]), struct.unpack('>18I', data[72:144]), struct.unpack('>18I', data[144:216]))
    address = 0x80266fcc; offset, base, size = next(s for s in sections if s[1] <= address < s[1]+s[2])
    actual = data[offset+address-base:offset+address-base+40].hex()
    expected = '7c0802a63c60804a9001000438800fcc38a000049421fff093e1000c3be30be0387f000048113d59'
    require(actual == expected, 'Original item allocation initialization differs')
    gates={'802741a8':'88050dc8','802741ac':'80c50518','802741b0':'5400cfff','802741b4':'41820028','802741c0':'8085051c','802741d0':'9005051c','802741d8':'80c5051c','8027436c':'881f0dc8','80274370':'5400cfff','80274374':'4082000c','80274378':'93bf0518','8027437c':'48000008','80274380':'93bf051c'}
    sections=list(zip(struct.unpack('>18I',data[:72]),struct.unpack('>18I',data[72:144]),struct.unpack('>18I',data[144:216])))
    for pc,word in gates.items():
        address=int(pc,16);offset,base,size=next(s for s in sections if s[1]<=address<s[1]+s[2]);require(data[offset+address-base:offset+address-base+4].hex()==word,'Alternate owner gate instruction differs: '+pc)
    return dict(original_dol_sha1=hashlib.sha1(data).hexdigest(), allocation_function='80266fcc', allocation_instructions=actual, item_size=4044, alignment=4, allocator='804a0be0', allocator_init='8037ad48',alternate_owner_gate=dict(byte_offset=0xdc8,mask='80',storage_offset=0x51c,sites=gates), pinned_source_sha256={p: hashlib.sha256(pinned_source(p)).hexdigest() for p in ['src/melee/it/item.c', 'src/melee/it/it_2725.c', 'src/melee/it/types.h', 'src/melee/lb/types.h', 'src/melee/lb/forward.h', 'src/sysdolphin/baselib/jobj.h']})


def item_point(p, phase, stream):
    require(set(p) == {'tick', 'kind', 'priority', 'items', 'event_range'}, 'Item phase inventory differs')
    require((p['tick'], p['kind'], p['priority']) == (phase['tick'], phase['kind'], phase.get('priority', -1)), 'Item phase association differs')
    require(phase['state'] is not None, 'Items associated with an uncaptured phase')
    lo, hi = p['event_range']; start, end = phase['event_range']
    require(start <= lo <= hi == end-(0 if p['kind'] in ('after_pad', 'completed') else 16), 'Item reads not at phase-state tail')
    old = phase['state']['geometry']['items']; require(len(p['items']) == len(old), 'Item phase coverage differs')
    cursor = Cursor(stream, lo, hi)
    for item, original in zip(p['items'], old):
        require(set(item) == {'item_pointer', 'gobj_pointer', 'data', 'root_pointer', 'root_data'}, 'Full item inventory differs')
        require(item['item_pointer'] == original['item_pointer'] and item['gobj_pointer'] == original['gobj_pointer'], 'Full item identity/order differs')
        cursor.block(addr(item['item_pointer'], 4044), 4044, item['data'])
        require(item['root_pointer'] == original['gobj'][80:88], 'Item root does not match its GObj')
        cursor.mem(addr(item['root_pointer'], 136), 136, item['root_data'])
        require(item['data'][:176] == original['item_header'], 'Full item header overlap differs')
        if original['item_header'][32:40] == '000000d1':
            require(item['data'][5520:5800] == original['hurt_capsules'] and item['data'][7080:7088] == original['target_joint'], 'Full target hurt/joint overlap differs')
    cursor.done()
    return len(old)


def normalize(raw, events):
    stream = pairs(events); phases = [p for p in raw['phase_points'] if p['state'] is not None]
    require(len(raw['phase_item_points']) == len(phases), 'Missing/extra item phase records')
    counts = [item_point(p, phase, stream) for p, phase in zip(raw['phase_item_points'], phases)]
    ranges = [p['event_range'] for p in raw['phase_item_points']]
    require(all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:])), 'Item additions out of packet order')
    stripped = strip_ranges(events, ranges)
    fields = shifted({k: raw[k] for k in FIELDS}, ranges)
    return stripped, fields, dict(phases=len(phases), item_observations=sum(counts), added_pairs=(len(events)-len(stripped))//2, items_per_phase=counts)


def audit(path):
    raw = json.loads((path/'result.json').read_text()); events = json.loads((path/'rsp-events.json').read_text())
    require(raw['status'] == 'route_terminal_export_observed' and raw['runner_version'] == 'phase-items-v1', 'Incomplete phase-item route')
    require(digest(path/'executed-runner.ps1') == digest(BASE/'scripts/run_gdb_phase_items_v1.ps1'), 'Executed phase-item runner differs')
    host = audit_host(path, raw); validate_audio_log((path/'User/Logs/dolphin.log').read_text())
    oldpath = BASE/'local/gdb-r21/gameplay-phases-01'; accepted = json.loads((BASE/'experiments/gameplay-phases-validation-v1.json').read_text())
    for filename in ('result.json', 'rsp-events.json'):
        require(digest(oldpath/filename) == accepted['evidence_sha256'][str((oldpath/filename).relative_to(BASE))], 'Accepted phase control changed')
    old = json.loads((oldpath/'result.json').read_text())
    require(set(raw) == set(old)|{'phase_item_points'}, 'Unexpected item capture root fields')
    for key in ('cpu_core', 'cpu_thread', 'fixed_rtc', 'connected_requested', 'advance_mode', 'stable_executable', 'movie_sha256', 'recipe_sha256', 'alignment_recipe_sha256', 'binding_control_sha256', 'audio_backend_requested'):
        require(raw[key] == old[key], 'Item fixture differs: '+key)
    for name in ('Dolphin.ini', 'Logger.ini', 'GCPadNew.ini'):
        require((path/'initial-config'/name).read_text().replace(path.name, 'TRIAL') == (oldpath/'initial-config'/name).read_text().replace(oldpath.name, 'TRIAL'), 'Initial item config differs')
    for name, key in [('input.dtm', 'movie_sha256'), ('route-recipe.json', 'recipe_sha256'), ('alignment-recipe.json', 'alignment_recipe_sha256')]:
        require(digest(path/name) == raw[key], 'Archived item fixture differs')
    stripped, fields, summary = normalize(raw, events)
    exact(pairs(stripped), pairs(json.loads((oldpath/'rsp-events.json').read_text())), 'Entire accepted phase stream differs')
    exact(fields, {k: old[k] for k in FIELDS}, 'Old phase fields/packet associations differ')
    return raw, dict(status='item_payload_and_full_phase_control_pass', binary=binary(), host=host, observer=summary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('trial'); args = parser.parse_args()
    _, summary = audit(BASE/'local/gdb-r21'/args.trial); print(json.dumps(summary, indent=2))
