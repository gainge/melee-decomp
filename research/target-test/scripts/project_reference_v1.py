#!/usr/bin/env python3
"""Strict, partial pointer-neutral projection of the accepted R21 route records.

No address-shaped-value heuristic is used. Every leaf and byte range has an
explicit disposition. Excluded reference bytes remain in the hashed raw fixture.
This format is a comparison view, not a savestate or a complete collision oracle.
"""
import argparse
from functools import lru_cache
import hashlib
import json
import re
import subprocess
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require

REPO = BASE.parents[1]
SOURCE_COMMIT = '800752fd81d8d6765fc2dc48584e3ded7f353289'
SYMBOL_SHA256 = '09ad2ce91f6e797ee1af2047c3afff00e9f24ca62a46a525fac7c51f23a1e457'
SECTIONS = ('samples', 'geometry_points', 'damage_points', 'damage_geometry',
            'boundary_points', 'terminal_points', 'terminal_samples', 'export_points')
METADATA = '''status scope pause_ms connected_requested fixed_rtc advance_mode cpu_core
cpu_thread debugger_cli port initial_save_sha256 movie_sha256 dolphin_sha256 script_sha256
schema_version runner_version damage_event_ranges terminal_trigger input_first_difference
input_prediction_count prefix_event_end first_target_tick tick_limit stable_executable
user_directory working_directory temp_directory support_sha256 background_settings
autoupdate_track operator_prompt_policy launch_arguments tick_budget stop_condition
first_hud_tick first_timer_tick stop_wait_seconds started_utc control_sha256
route_control_sha256 recipe_sha256 alignment_recipe_sha256 process_id listener_before_connect
debugger_connection initial_stop initial_pc max_navigation_seconds scene_entries
target_test_entry course_setup capture_status outcome_hex stable_installation_unchanged
original_save_sha256_after finished_utc runtime_closed'''.split()
GAPS = {
    'process': 'Process node and scheduler topology not captured.',
    'unknown_gobj': 'GObj +0x34 is an unknown pointer, sometimes uninitialized.',
    'hit_joint': 'Fighter joint traversal/bone index binding not captured.',
    'hit_victim': 'Victim references may be stale; lifetime and validity not captured.',
    'hit_owner': 'Owner/flag union discriminator not established.',
    'unused_hurt_joint': 'Second hurt capsule is outside the retained count of one.',
    'register': 'Scratch r3 meaning is not established at this instruction.',
    'packet_range': 'Packet offsets are provenance, not gameplay state.',
}


def unhex(value, size=None):
    require(isinstance(value, str) and re.fullmatch(r'(?:[0-9a-fA-F]{2})*', value),
            'Invalid hexadecimal payload')
    data = bytes.fromhex(value)
    require(size is None or len(data) == size, f'Payload size: expected {size}, got {len(data)}')
    return data


def word(data, offset):
    return int.from_bytes(data[offset:offset + 4], 'big')


@lru_cache(maxsize=None)
def pinned_source(path):
    return subprocess.check_output(['git', 'show', SOURCE_COMMIT + ':' + path], cwd=REPO)


class Projection:
    def __init__(self, raw):
        require(set(raw) == set(SECTIONS) | set(METADATA),
                f'Top-level inventory mismatch: {set(raw) ^ (set(SECTIONS) | set(METADATA))}')
        self.raw = raw
        self.addresses = {}
        self.identities = {}
        self.inventory = {}
        self.references = []
        self.exclusions = []
        self.symbols = []
        self.symbol_cache = {}
        symbols = pinned_source('config/GALE01/symbols.txt')
        require(hashlib.sha256(symbols).hexdigest() == SYMBOL_SHA256, 'Pinned symbols changed')
        for line in symbols.decode().splitlines():
            m = re.match(r'(\S+) = (\.[\w.]+):0x([0-9A-Fa-f]+);.*size:0x([0-9A-Fa-f]+)', line)
            if m:
                name, section, address, size = m.groups()
                self.symbols.append((int(address, 16), int(size, 16), section, name))
        self.discover()

    def bind(self, address, identity):
        require(address != 0 and address % 4 == 0, f'Invalid identity anchor: {identity}')
        require(address not in self.addresses or self.addresses[address] == identity,
                f'Ambiguous address identity: {identity}')
        require(identity not in self.identities or self.identities[identity] == address,
                f'Identity reused/rebound: {identity}')
        self.addresses[address] = identity
        self.identities[identity] = address

    def discover(self):
        rows = self.raw['samples'] + [x['row'] for x in self.raw['terminal_samples']]
        require(rows and self.raw['geometry_points'], 'Missing identity anchors')
        for row in rows:
            g = row['gameplay']
            player = unhex(g['player'], 16)
            header = unhex(g['fighter_header'], 16)
            # This version deliberately supports the observed solo Pichu fixture.
            require(header[12] == 0 and word(header, 4) == 23 and player[12] <= 1,
                    'Unsupported player identity')
            prefix = f'player/0/entity/{player[12]}'
            self.bind(int(g['entity_address'], 16), prefix + '/slot')
            self.bind(int(g['gobj_pointer'], 16), prefix + '/gobj')
            self.bind(int(g['fighter_pointer'], 16), prefix + '/fighter')
            self.bind(word(unhex(g['gobj'], 56), 40), prefix + '/root_joint')
        first = self.raw['geometry_points'][0]
        slots = unhex(first['stage_target_slots'], 84)
        require(sum(word(slots, i) != 0 for i in range(0, 84, 4)) == 10,
                'Expected ten stage joint anchors')
        for i in range(0, 84, 4):
            if word(slots, i):
                self.bind(word(slots, i), f'stage/56/slot/{199 + i // 4}/joint')
        serials = {}
        items = [item for p in self.raw['geometry_points'] for item in p['items']]
        items += [p['item'] for p in self.raw['damage_geometry']]
        for item in items:
            head = unhex(item['item_header'], 88)
            kind, serial = word(head, 16), word(head, 28)
            if kind == 209:
                joint = int(item['target_joint'], 16)
                require(joint in self.addresses and self.addresses[joint].startswith('stage/56/slot/'),
                        'Unresolved target stage joint')
                identity = self.addresses[joint].removesuffix('/joint') + '/target'
            else:
                require('target_joint' not in item, 'Non-target has target binding')
                identity = f'item/kind/{kind}/creation_serial/{serial}'
            require(serial not in serials or serials[serial] == identity, 'Ambiguous item creation serial')
            serials[serial] = identity
            self.bind(int(item['gobj_pointer'], 16), identity + '/gobj')
            self.bind(int(item['item_pointer'], 16), identity + '/item')
            self.bind(word(unhex(item['gobj'], 56), 40), identity + '/root_joint')
        for p in self.raw['geometry_points']:
            self.bind(int(p['list_table_pointer'], 16), 'gobj/list_table')
        for row in self.raw['samples']:
            lib = unhex(row['pad_lib'], 52)
            require(lib[0] == 5, 'Unsupported queue capacity')
            for i in range(lib[0]):
                self.bind(word(lib, 8) + 48 * i, f'controller/queue/slot/{i}')
            self.bind(word(lib, 48), 'controller/rumble_pool')

    def note(self, path, disposition):
        pattern = '/'.join('*' if isinstance(x, int) else x for x in path)
        entry = self.inventory.setdefault(pattern, {'dispositions': [], 'occurrences': 0})
        if disposition not in entry['dispositions']:
            entry['dispositions'].append(disposition)
        entry['occurrences'] += 1

    def ref(self, value, path, offset=None, mode='dynamic'):
        address = int(value, 16)
        if address == 0:
            result = None
        elif mode == 'dynamic':
            require(address in self.addresses, f'Unresolved reference at {path}: {value}')
            result = {'id': self.addresses[address]}
        else:
            key = (mode, address)
            if key not in self.symbol_cache:
                self.symbol_cache[key] = [(start, section, name) for start, size, section, name in self.symbols
                                         if start <= address < start + size and
                                         ((section == '.text') == (mode == 'code'))]
            candidates = self.symbol_cache[key]
            require(len(candidates) == 1, f'Unresolved/ambiguous symbol at {path}: {value}')
            start, section, name = candidates[0]
            result = {'symbol': name, 'section': section, 'offset': address - start}
        self.references.append({'path': list(path), 'byte_offset': offset, 'mode': mode,
                                'raw': value.lower(), 'resolved': result})
        return result

    def blob(self, value, path, size, refs=None, gaps=None):
        data = unhex(value, size)
        refs, gaps = refs or {}, gaps or {}
        require(not set(refs) & set(gaps), 'Overlapping byte rules')
        special = sorted(set(refs) | set(gaps))
        require(all(0 <= x <= size - 4 for x in special) and
                all(a + 4 <= b for a, b in zip(special, special[1:])), 'Invalid byte rules')
        if not special:
            self.note(path, {'kind': 'bits', 'bytes': size})
            return data.hex()
        parts, cursor = [], 0
        for offset in special:
            if cursor < offset:
                parts.append({'offset': cursor, 'bits': data[cursor:offset].hex()})
            if offset in refs:
                parts.append({'offset': offset, 'reference': self.ref(data[offset:offset + 4].hex(), path, offset, refs[offset])})
            else:
                reason = gaps[offset]
                parts.append({'offset': offset, 'excluded': reason, 'bytes': 4})
                self.exclusions.append({'path': list(path), 'offset': offset, 'bytes': 4, 'reason': reason})
            cursor = offset + 4
        if cursor < size:
            parts.append({'offset': cursor, 'bits': data[cursor:].hex()})
        self.note(path, {'kind': 'segmented_bits', 'bytes': size,
                         'references': {str(k): v for k, v in refs.items()},
                         'excluded': {str(k): v for k, v in gaps.items()}})
        return parts

    def record(self, record, path, handlers):
        require(set(record) == set(handlers),
                f'Field inventory mismatch at {path}: {set(record) ^ set(handlers)}')
        return {key: handler(record[key], (*path, key)) for key, handler in handlers.items()}

    def bits(self, size):
        return lambda value, path: self.blob(value, path, size)

    def scalar(self, value, path):
        require(type(value) in (str, int, bool), f'Invalid scalar at {path}')
        self.note(path, {'kind': 'scalar', 'type': type(value).__name__})
        return value

    def pointer(self, mode='dynamic'):
        def project(value, path):
            unhex(value, 4)
            self.note(path, {'kind': 'reference', 'mode': mode})
            return self.ref(value, path, mode=mode)
        return project

    def exclude(self, reason):
        def project(value, path):
            self.note(path, {'kind': 'excluded', 'reason': reason})
            self.exclusions.append({'path': list(path), 'reason': reason})
            return {'excluded': reason}
        return project

    def match(self, value, path):
        return self.blob(value, path, 48, {28: 'data', 32: 'data'})

    def gobj(self, value, path):
        return self.blob(value, path, 56,
                         {8: 'dynamic', 12: 'dynamic', 16: 'dynamic', 20: 'dynamic',
                          28: 'code', 40: 'dynamic', 44: 'dynamic', 48: 'code'},
                         {24: 'process', 52: 'unknown_gobj'})

    def gameplay(self, value, path):
        require(unhex(value['gobj'], 56)[44:48].hex() == value['fighter_pointer'].lower() and
                unhex(value['fighter_header'], 16)[:4].hex() == value['gobj_pointer'].lower(),
                'Fighter backlink mismatch')
        return self.record(value, path, {
            'fighter': lambda v, p: self.record(v, p, {k: self.bits(n) for k, n in
                [('action', 4), ('velocity', 12), ('animation', 4), ('controller', 1), ('kind', 4), ('position', 12)]}),
            'fighter_pointer': self.pointer(), 'entity_address': self.pointer(),
            'player': self.bits(16),
            'control': lambda v, p: self.record(v, p, {'input': self.bits(80), 'flags': self.bits(16), 'input_callback': self.pointer('code')}),
            'gobj': self.gobj, 'gobj_pointer': self.pointer(),
            'fighter_header': lambda v, p: self.blob(v, p, 16, {0: 'dynamic'}),
            'targets': self.bits(4), 'match': self.match, 'stage': self.bits(4)})

    def row(self, value, path, completed=False):
        handlers = {k: self.bits(n) for k, n in [('master', 272), ('copy', 272), ('game', 272),
                    ('finish', 12), ('rng', 4), ('route', 6)]}
        handlers.update(scene_after=self.scalar, gameplay=self.gameplay)
        if not completed:
            handlers.update({k: self.bits(n) for k, n in [('before', 12), ('rng_before', 4), ('raw', 48), ('msr', 4)]})
            handlers.update(scene_before=self.scalar, repeat_reads_equal=self.scalar,
                selected_register=self.pointer(), selected_address=self.pointer(),
                pad_lib=lambda v, p: self.blob(v, p, 52, {8: 'dynamic', 48: 'dynamic'}),
                consumed_lib=lambda v, p: self.blob(v, p, 12, {8: 'dynamic'}))
            lib = unhex(value['pad_lib'], 52)
            require(int(value['selected_address'], 16) == word(lib, 8) + 48 * lib[1] ==
                    int(value['selected_register'], 16), 'Selected queue identity mismatch')
        return self.record(value, path, handlers)

    def item(self, value, path):
        head, obj = unhex(value['item_header'], 88), unhex(value['gobj'], 56)
        require(head[4:8].hex() == value['gobj_pointer'].lower() and
                obj[44:48].hex() == value['item_pointer'].lower(), 'Item backlink mismatch')
        # x0 has no identity anchor: accept the observed null only, never mask it.
        require(word(head, 0) == 0, 'Unresolved item x0 reference')
        handlers = {'item_pointer': self.pointer(), 'gobj_pointer': self.pointer(),
                    'gobj': self.gobj,
                    'item_header': lambda v, p: self.blob(v, p, 88, {0: 'dynamic', 4: 'dynamic'})}
        if word(head, 16) == 209:
            hurt = unhex(value['hurt_capsules'], 140)
            require(hurt[0] == 1, 'Unsupported hurt capsule count')
            require(word(hurt, 36) == word(obj, 40), 'Target hurt/root joint mismatch')
            handlers.update(target_joint=self.pointer(), hurt_capsules=lambda v, p:
                            self.blob(v, p, 140, {36: 'dynamic'}, {104: 'unused_hurt_joint'}))
        return self.record(value, path, handlers)

    def hit_capsules(self, value, path):
        gaps = {}
        for base in range(0, 1248, 312):
            gaps[base + 72] = 'hit_joint'
            gaps[base + 308] = 'hit_owner'
            for start in (116, 212):
                for i in range(12):
                    gaps[base + start + 8 * i] = 'hit_victim'
        return self.blob(value, path, 1248, gaps=gaps)

    def geometry(self, value, path):
        slots = unhex(value['stage_target_slots'], 84)
        require(slots == unhex(self.raw['geometry_points'][0]['stage_target_slots'], 84),
                'Stage slot bindings changed within run')
        seen = set()
        current, previous = int(value['list_head_pointer'], 16), 0
        for item in value['items']:
            address = int(item['gobj_pointer'], 16)
            obj = unhex(item['gobj'], 56)
            require(address == current and address not in seen and word(obj, 12) == previous,
                    'Item traversal discontinuity/cycle')
            seen.add(address)
            previous, current = address, word(obj, 8)
        require(current == 0, 'Incomplete item traversal')
        return self.record(value, path, {
            'fighter_hit_capsules': self.hit_capsules, 'fighter_ground_air': self.bits(4),
            'fighter_facing': self.bits(8), 'fighter_pointer': self.pointer(),
            'stage_target_slots': lambda v, p: self.blob(v, p, 84, {i: 'dynamic' for i in range(0, 84, 4)}),
            'items': lambda v, p: [self.item(x, (*p, i)) for i, x in enumerate(v)],
            'list_table_pointer': self.pointer(), 'list_head_pointer': self.pointer(),
            'tick': self.scalar, 'event_range': self.exclude('packet_range')})

    def point(self, value, path, kind):
        handlers = {k: self.bits(n) for k, n in [('route', 6), ('targets', 4), ('counters', 12)]}
        handlers.update(label=self.scalar, pc=self.pointer('code'), match=self.match,
                        event_range=self.exclude('packet_range'))
        if kind == 'damage':
            # r3 is the item GObj only on entry; after the decrement it is integer 1.
            handlers.update(stage_flags=self.bits(4), lr=self.pointer('code'),
                            r3=self.pointer() if value['label'] == 'damage_callback_entry' else self.bits(4))
        elif kind == 'terminal':
            handlers.update(stock_stats=self.bits(8), lr=self.pointer('code'),
                            r3=self.bits(4) if value['label'] == 'outcome_return_before_store' else self.exclude('register'))
        else:
            handlers.update(stock_stats=self.bits(8), pointer=self.pointer('data'), rng=self.bits(4),
                            master=self.bits(272), copy=self.bits(272), game=self.bits(272),
                            exit_info=self.bits(8840))
        return self.record(value, path, handlers)

    def run(self):
        handlers = {
            'samples': self.row, 'geometry_points': self.geometry,
            'damage_points': lambda v, p: self.point(v, p, 'damage'),
            'terminal_points': lambda v, p: self.point(v, p, 'terminal'),
            'export_points': lambda v, p: self.point(v, p, 'export'),
            'damage_geometry': lambda v, p: self.record(v, p, {'point_index': self.scalar,
                'item': self.item, 'event_range': self.exclude('packet_range')}),
            'boundary_points': lambda v, p: self.record(v, p, {'tick': self.scalar,
                'stage_flags': self.bits(4), 'stock_stats': self.bits(8), 'event_range': self.exclude('packet_range')}),
            'terminal_samples': lambda v, p: self.record(v, p, {'tick': self.scalar,
                'row': lambda x, q: self.row(x, q, completed=True), 'stock_stats': self.bits(8),
                'row_event_range': self.exclude('packet_range'), 'event_range': self.exclude('packet_range')})}
        records = {key: [handlers[key](v, (key, i)) for i, v in enumerate(self.raw[key])] for key in SECTIONS}
        return {'schema': 'r21-pointer-neutral-v1', 'coverage': 'partial_retained_comparison',
                'fixture': {k: self.raw[k] for k in ('dolphin_sha256', 'initial_save_sha256',
                    'movie_sha256', 'fixed_rtc', 'connected_requested', 'cpu_core', 'cpu_thread')} | {'source_commit': SOURCE_COMMIT},
                'records': records}


def project(raw):
    view = Projection(raw)
    return view.run(), view


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), 'Preserve existing projection')
    path = BASE / 'local/gdb-r21' / args.trial / 'result.json'
    projected, view = project(json.loads(path.read_text()))
    # Provenance is deliberately outside the comparable records.
    output = {'raw_sha256': digest(path), 'projection': projected,
              'inventory': view.inventory, 'exclusion_reasons': GAPS,
              'uncaptured': ['Full pad queue outside selected entry', 'Full mutable fighter/stage/item state',
                             'RNG draw order and seed-pointer identity', 'Scheduler and joint graph topology']}
    with args.output.open('x') as stream:
        json.dump(output, stream, indent=2)
        stream.write('\n')
    print(f'Projected {args.trial}: {len(view.references)} references, {len(view.inventory)} field patterns')


if __name__ == '__main__':
    main()
