#!/usr/bin/env python3
"""Package a fighter's Wait, neutral common fields and bounded target stage data."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
from functools import lru_cache

from prepare_assets import Archive, convert
from definitions import FIGHTERS, FIGHTER_RUNTIME, LOADED_FIGHTERS, selected_course
import re
from prepare_fighter import convert_fighter
from prepare_skeleton import convert_skeleton
from prepare_stage import convert_stage
from build_setup import costume_strings

MAGIC = b'BTTJNT9\0'
FOOTER = b'BTTWAIT1'
MOTION_FOOTER = b'BTTMOT7\0'
SCRIPT_FOOTER = b'BTTSCPT1'
PART_FOOTER = b'BTTX8D1\0'
MAP_FOOTER = b'BTTMAP1\0'
SUB_FOOTER = b'BTTSUB1\0'
NEUTRAL_FOOTER = b'BTTNEU8\0'
ECB_FOOTER = b'BTTFCB1\0'
PLCO_FOOTER = b'BTTPCO1\0'
PLPC_FOOTER = b'BTTPCD1\0'
COSTUME_FOOTER = b'BTTPCM1\0'
MOTION_ARCHIVE_FOOTER = b'BTTMAJ1\0'
PART_ANIM_FOOTER = b'BTTPAN1\0'
# Optional: article slots whose model descriptor's joint word is an
# unrelocated -1 (the Ice Climbers' belay string). Only the archive's
# relocation table tells that from a corrupted pointer.
ARTICLE_MODEL_FOOTER = b'BTTAUM1\0'
# Optional, last: the sub-fighter's section (sub_fighter_section).
SUB_FIGHTER_FOOTER = b'BTTSFT1\0'
PART_ANIM_SLOTS = 5  # Fighter::x8B0
COSTUME_NO_MATANIM = 0xffffffff  # runtime_setup.h NATIVE_COSTUME_NO_MATANIM


def unrelocated_article_models(character, root_offset, slots):
    """Bit mask of article slots whose ItemModelDesc joint word is an
    unrelocated -1. Any other unrelocated nonzero word is unsupported."""
    mask = 0
    table = root_offset + 0x48
    if not slots or table not in character.relocations:
        return 0
    table = character.pointer(table)
    for slot in range(slots):
        if table + 4 * slot not in character.relocations:
            continue
        article = character.pointer(table + 4 * slot)
        if article + 16 not in character.relocations:
            continue
        model = character.pointer(article + 16)
        if model in character.relocations:
            continue
        value, = character.read(model, 'I')
        if value == 0xffffffff:
            mask |= 1 << slot
        elif value:
            raise ValueError('unsupported unrelocated article model joint word')
    return mask


def part_anim_counts(character, root_offset):
    """Animation count of each ftData x1C part-animation slot (0: no slot).

    The archive stores no counts: scripts index the table by slot and each
    slot's AnimJoint list by animation (ftAnim_ApplyPartAnim). Both the table
    (up to five slots; Pichu has two) and each list are the run of relocated
    words from their start up to the next word some other pointer or a public
    symbol targets, which is where the archive lays out the next record
    (Donkey Kong's last list abuts the ftData root).
    """
    counts = [0] * PART_ANIM_SLOTS
    if root_offset + 0x1C not in character.relocations:
        return counts
    table = character.pointer(root_offset + 0x1C)
    targets = {character.pointer(slot) for slot in character.relocations}
    targets |= {symbol['data_offset'] for symbol in character.info['public_symbols']}
    for slot in range(PART_ANIM_SLOTS):
        cell = table + 4 * slot
        if cell not in character.relocations or (slot and cell in targets):
            break
        anims = character.pointer(character.pointer(cell) + 8)
        count = 0

        def entry(index):
            word = anims + 4 * index
            # An unrelocated -1 word stands in an animation the archive omits
            # (Kirby's hand and mouth lists start with one); only item-hold
            # paths (ftKb_Init_OnItemPickup) select those, and the native
            # decodes them as null.
            return (word in character.relocations or
                    character.read(word, 'I')[0] == 0xffffffff) if word + 4 <= character.size else False
        while entry(count) and (not count or anims + 4 * count not in targets):
            count += 1
        if (not count or count > 16 or
                not any(anims + 4 * i in character.relocations for i in range(count))):
            raise ValueError('unsupported fighter part-animation list')
        counts[slot] = count
    return counts


@lru_cache(maxsize=None)
def _command_lengths():
    from build_commands import layout
    table, _, _ = layout()
    return {op: row['length'] for op, row in table.items()}


def wait_script_commands(character, offset):
    """A Wait main script as (opcode, words) commands, walked by the original
    command lengths (lbcommand.c, ftAction_803C0870) up to its end command.

    A command's data words can be zero (opcode 10's third word), so the first
    zero word is not the terminator. Relocated words must be subroutine
    targets, which keep their relocation identity.
    """
    lengths = _command_lengths()
    commands, cursor = [], offset
    for _ in range(64):
        opcode = character.read(cursor, 'I')[0] >> 26
        if opcode not in lengths or opcode in (6, 7):
            raise ValueError(f'unsupported Wait main command opcode {opcode}')
        count = lengths[opcode]
        words = character.read(cursor, f'{count}I')
        for index in range(count):
            relocated = cursor + 4 * index in character.relocations
            if relocated != (opcode == 5 and index == 1):
                raise ValueError('Wait command relocation layout changed')
        if opcode == 5 and words[1] != character.pointer(cursor + 4):
            raise ValueError('Wait subroutine relocation disagrees')
        commands.append((opcode, words))
        cursor += 4 * count
        if opcode == 0:
            if words[0]:
                raise ValueError('Wait main script is not terminated')
            return commands
    raise ValueError('unterminated Wait command script')


def convert_wait(root, fighter='pichu', *, integrated_stage=False, course=None, virtual_stage=None):
    definition = FIGHTERS[fighter]
    payload, metadata = convert_fighter(root, fighter)
    character = Archive((root / f'Pl{definition.code}.dat').read_bytes())
    root_offset = character.public('ftData' + definition.symbol)
    source = (Path(__file__).resolve().parents[3] / 'src/melee/ft/ftdata.c').read_text()
    count_table = source.split('ftData_Table_Unk0[Ft_Kind_Max] = {', 1)[1].split('};', 1)[0]
    motion_count = int(re.findall(r'\{ 0, (\d+) \}', count_table)[definition.kind])
    part_slot = root_offset + 8
    part_offset = character.pointer(part_slot)
    part_index, = character.read(part_offset + 0x10, 'B')
    if part_index >= metadata['part_count']:
        raise ValueError('fighter character part index outside costume skeleton')
    common = Archive((root / 'PlCo.dat').read_bytes())
    common_root = common.public('ftLoadCommonData')
    common_table = common.pointer(common_root + 16)
    part_table = common.pointer(common_table + definition.kind * 4)
    part_count, = common.read(part_table + 8, 'I')
    if part_count != metadata['part_count']:
        raise ValueError('fighter common part count disagrees with skeleton')
    joint_to_part_offset = common.pointer(part_table)
    part_to_joint_offset = common.pointer(part_table + 4)
    joint_to_part = common.span(joint_to_part_offset, part_count)
    part_to_joint = common.span(part_to_joint_offset, 0x36)
    if any(x != 0xff and x >= 0x36 for x in joint_to_part) or any(
            x != 0xff and x >= part_count for x in part_to_joint):
        raise ValueError('fighter common part map outside bounds')
    required_parts = {'TransN': 1, 'XRotN': 2, 'YRotN': 3,
                      'HipN': 4, 'TransN2_and_literal_0x35': 0x35}
    required_bones = {name: part_to_joint[index]
                      for name, index in required_parts.items()}
    if any(index == 0xff or index >= part_count
           for index in required_bones.values()):
        raise ValueError('fighter required gameplay bone is unmapped')
    reserved_parts_table = common.pointer(common_root + 20)
    reserved_slot = reserved_parts_table + definition.kind * 4
    reserved_value, = common.read(reserved_slot, 'I')
    # The native decodes the table from PlCo (scene_plco.c); the skeleton
    # converter has checked it against the costume tree.
    if (reserved_slot in common.relocations) != bool(metadata['reserved_parts']):
        raise ValueError('fighter reserved part branch changed')
    common_data = common.pointer(common_root)
    common_pointer_offsets = [common.pointer(common_root + 4 * index)
                              for index in range(23)]
    if common_pointer_offsets[0] != common_data or common.size > 0x40000:
        raise ValueError('unsupported PlCo common pointer table')
    if any(common_data <= relocation < common_data + 0x818
           for relocation in common.relocations):
        raise ValueError('common fighter scalar struct contains relocations')
    common.span(common_data, 0x818)
    magnify_timer, magnify_percent_limit, magnify_damage = common.read(
        common_data + 0x7ac, 'iii')
    if (magnify_timer <= 0 or magnify_percent_limit <= 0 or magnify_damage < 0):
        raise ValueError('unsupported common magnify fields')
    nudge_fields = common.read(common_data + 0x450, '5f')
    if any(value <= 0 for value in nudge_fields):
        raise ValueError('unsupported common nudge fields')
    input_fields = common.read(common_data, '7f')
    if any(value <= 0 for value in input_fields):
        raise ValueError('unsupported common input thresholds')
    input_x6fc, = common.read(common_data + 0x6fc, 'i')
    activity_fields = common.read(common_data + 0x7b8, '3f')
    if any(value <= 0 for value in activity_fields):
        raise ValueError('unsupported common activity thresholds')
    tap_jump_threshold, tap_jump_window = common.read(common_data + 0x70, 'fi')
    if tap_jump_threshold <= 0 or tap_jump_window <= 0:
        raise ValueError('unsupported common tap-jump values')
    dash_smash_threshold, dash_smash_window = common.read(common_data + 0x3c, 'fi')
    if dash_smash_threshold <= 0 or dash_smash_window <= 0:
        raise ValueError('unsupported common dash-smash values')
    vertical_smash_fields = common.read(common_data + 0xcc, '4f')
    if (vertical_smash_fields[0] <= 0 or vertical_smash_fields[1] <= 0 or
            vertical_smash_fields[2] >= 0 or vertical_smash_fields[3] <= 0):
        raise ValueError('unsupported common vertical-smash values')
    walk_threshold, = common.read(common_data + 0x24, 'f')
    turn_threshold, = common.read(common_data + 0x34, 'f')
    squat_threshold, = common.read(common_data + 0x90, 'f')
    escape_threshold, escape_window = common.read(common_data + 0x314, 'fi')
    if (walk_threshold <= 0 or turn_threshold >= 0 or squat_threshold <= 0 or
            escape_threshold >= 0 or escape_window <= 0):
        raise ValueError('unsupported common walk/turn/squat/escape thresholds')
    choices, table = [], None
    if root_offset + 0x24 in character.relocations:
        table = character.pointer(root_offset + 0x24)
        # Idle motions are consecutive from Wait1 (id 2); the native tables
        # hold WAIT_CHOICE_ROWS_MAX rows (skeleton.c).
        for index in range(16):
            anim_id, weight = character.read(table + index * 8, 'ii')
            choices.append((anim_id, weight))
            if anim_id == -1:
                break
            if anim_id != index + 2 or not 0 < weight <= 100:
                raise ValueError('unsupported fighter Wait choice')
        else:
            raise ValueError('Wait choice table has no bounded terminator')
        if len(choices) < 2 or choices[-1] != (-1, -1) or sum(weight for _, weight in choices[:-1]) != 100:
            raise ValueError('invalid fighter Wait choice weights')
    elif character.read(root_offset + 0x24, 'I') != (0,):
        raise ValueError('unrelocated fighter Wait choice slot is not null')
    # A null table (Pikachu) makes ftCo_8008A7A8 repeat the current Wait
    # motion, so Wait1 is the only idle motion.
    payload = MAGIC + payload[8:] + FOOTER + struct.pack('<I', len(choices))
    payload += b''.join(struct.pack('<ii', *choice) for choice in choices)
    idle_ids = tuple(anim_id for anim_id, _ in choices[:-1]) or (2,)
    motion_table = character.pointer(root_offset + 12)
    blend_table = character.pointer(root_offset + 16)
    script_offsets = {}
    for anim_id in idle_ids:
        script_offsets[anim_id] = character.pointer(motion_table + anim_id * 24 + 12)
    wait1_blend = character.span(blend_table + 2 * 2, 2)
    extra = bytearray(MOTION_FOOTER + struct.pack('<II', len(idle_ids) - 1,
                                                  int.from_bytes(wait1_blend, 'little')))
    motions = []
    for anim_id in idle_ids[1:]:
        motion, details = convert(root, fighter, anim_id)
        record = motion_table + anim_id * 24
        flags, = character.read(record + 16, 'I')
        blend = character.span(blend_table + anim_id * 2, 2)
        # The row's low bits are the kind; flags b3 and b4 (guest bits 28
        # and 27) select the motion's bone dynamics (ftCo_8009E7B4: b4
        # per-motion trees for Peach's idles, b3 none for Fox's Wait2),
        # applied from the scene's motion rows like every other motion.
        if (details['nodes'] != metadata['joint_count'] or
                details['tree_type'] != metadata['tree_type'] or details['tree_flags'] != 0 or
                flags & ~0x18000000 != definition.kind):
            raise ValueError('unsupported fighter Wait motion metadata')
        extra += struct.pack('<4I', anim_id, flags, int.from_bytes(blend, 'little'), len(motion))
        extra += motion
        motions.append({'id': anim_id, 'symbol': details['symbol'],
                        'duration': details['duration'], 'tracks': details['tracks'],
                        'flags': flags, 'blend': list(blend),
                        'package_sha256': details['package_sha256'],
                        'segment_sha256': details['segment_sha256']})
    scripts = []
    subroutine_offsets = set()
    extra += SCRIPT_FOOTER + struct.pack('<I', len(idle_ids))
    for anim_id in idle_ids:
        offset = script_offsets[anim_id]
        commands = wait_script_commands(character, offset)
        length = 4 * sum(len(words) for _, words in commands)
        if length < 4:
            raise ValueError('unsupported Wait command script layout')
        script = character.span(offset, length)
        for opcode, words in commands:
            # Subroutine calls are the only pointers the typed decoder maps;
            # any other command is copied raw. The scene runs every Wait row
            # through the generic decoder (scene_plco.c); the typed scripts
            # serve the standalone Wait probes, which reject other opcodes.
            if opcode == 5:
                if words[0] & 0x03ffffff:
                    raise ValueError('unsupported Wait subroutine opcode payload')
                subroutine_offsets.add(words[1])
        extra += struct.pack('<II', anim_id, length) + script
        scripts.append({'id': anim_id, 'source_offset': offset,
                        'length': length,
                        'sha256': hashlib.sha256(script).hexdigest()})
    extra += PART_FOOTER + struct.pack('<I', part_index)
    extra += MAP_FOOTER + struct.pack('<II', len(joint_to_part), len(part_to_joint))
    extra += joint_to_part + part_to_joint
    extra += SUB_FOOTER + struct.pack('<I', len(subroutine_offsets))
    subroutines = []
    # Captain Falcon's idles call no subroutine (no blink).
    if len(subroutine_offsets) > 16:
        raise ValueError('unsupported Wait subroutine count')
    for offset in sorted(subroutine_offsets):
        # A blink: texture (Pichu, Mario) or part (Falco, Yoshi) animation
        # commands separated by waits, ending in a return (Yoshi's waits
        # before it).
        for count in range(2, 33):
            if character.read(offset + 4 * (count - 1), 'I')[0] >> 26 == 6:
                break
        else:
            raise ValueError('unterminated Wait subroutine')
        subroutine = character.span(offset, 4 * count)
        words = struct.unpack(f'>{count}I', subroutine)
        opcodes = [word >> 26 for word in words]
        if (set(opcodes[:-1]) - {1, 40, 41} or opcodes[-1] != 6 or words[-1] & 0x03ffffff
                or opcodes[0] == 1):
            raise ValueError('unsupported Wait subroutine command sequence')
        extra += struct.pack('<II', offset, len(subroutine)) + subroutine
        subroutines.append({'source_offset': offset, 'length': len(subroutine),
                            'opcodes': [word >> 26 for word in words],
                            'sha256': hashlib.sha256(subroutine).hexdigest()})
    extra += NEUTRAL_FOOTER + struct.pack('<iii', magnify_timer,
                                           magnify_percent_limit, magnify_damage)
    extra += struct.pack('<5f', *nudge_fields)
    extra += struct.pack('<7fi', *input_fields, input_x6fc)
    extra += struct.pack('<3f', *activity_fields)
    extra += struct.pack('<fi', tap_jump_threshold, tap_jump_window)
    extra += struct.pack('<fi', dash_smash_threshold, dash_smash_window)
    extra += struct.pack('<4f', *vertical_smash_fields)
    extra += struct.pack('<4fi', walk_threshold, turn_threshold,
                         squat_threshold, escape_threshold, escape_window)
    stage_payload, stage_metadata = convert_stage(root, selected_course(fighter, course).name,
                                                  integrated=integrated_stage, virtual=virtual_stage)
    extra += stage_payload
    ecb_slot = root_offset + 0x44
    ecb_source = character.pointer(ecb_slot)
    ecb_fields = character.read(ecb_source, '6h4f')
    if (any(index < 0 or index >= metadata['part_count']
           for index in ecb_fields[:6]) or not all(
               math.isfinite(value) and value >= 0 for value in ecb_fields[6:])):
        raise ValueError('unsupported fighter ECB joint descriptor')
    extra += ECB_FOOTER + struct.pack('<6h4f', *ecb_fields)
    common_body = common.span(0, common.size)
    extra += PLCO_FOOTER + struct.pack('<II', common_root, common.size)
    extra += struct.pack('<23I', *common_pointer_offsets) + common_body
    sections, section_metadata = character_sections(root, fighter, metadata['joint_offsets'])
    extra += sections
    sub_fighter = FIGHTER_RUNTIME[fighter].sub_fighter
    if sub_fighter:
        sections, section_metadata['sub_fighter'] = sub_fighter_section(root, sub_fighter)
        extra += sections
    payload += extra + struct.pack('<I', len(extra))
    metadata = {**metadata,
                'scope': f'{definition.symbol} Wait motions/commands, neutral stage data, and '
                         f'source-backed PlCo/Pl{definition.code}/Pl{definition.code}Nr/Pl{definition.code}AJ archive bodies '
                         'for typed scene host loading',
                'wait_choices': {'source_offset': table, 'entries': choices},
                'wait_motions': motions,
                'wait1_blend': list(wait1_blend),
                'action_script_offsets': script_offsets,
                'action_scripts': scripts,
                'action_subroutines': subroutines,
                'common_magnify_fields': {
                    'source_offset': common_data + 0x7ac,
                    'timer': magnify_timer,
                    'percent_limit': magnify_percent_limit,
                    'damage': magnify_damage,
                },
                'common_nudge_fields': {'source_offset': common_data + 0x450,
                                        'values': nudge_fields},
                'common_input_fields': {'source_offset': common_data,
                                        'values': input_fields,
                                        'x6fc_source_offset': common_data + 0x6fc,
                                        'x6fc': input_x6fc},
                'common_activity_fields': {'source_offset': common_data + 0x7b8,
                                           'values': activity_fields},
                'common_tap_jump_fields': {'source_offset': common_data + 0x70,
                                           'threshold': tap_jump_threshold,
                                           'window': tap_jump_window},
                'common_dash_smash_fields': {'source_offset': common_data + 0x3c,
                                             'threshold': dash_smash_threshold,
                                             'window': dash_smash_window},
                'common_vertical_smash_fields': {'source_offset': common_data + 0xcc,
                                                 'values': vertical_smash_fields},
                'common_idle_movement_fields': {
                    'walk_source_offset': common_data + 0x24,
                    'walk_threshold': walk_threshold,
                    'turn_source_offset': common_data + 0x34,
                    'turn_threshold': turn_threshold,
                    'squat_source_offset': common_data + 0x90,
                    'squat_threshold': squat_threshold,
                    'escape_source_offset': common_data + 0x314,
                    'escape_threshold': escape_threshold,
                    'escape_window': escape_window,
                },
                'target_stage': stage_metadata,
                'fighter_ecb_source': {'pointer_slot': ecb_slot,
                                       'source_offset': ecb_source,
                                       'joint_indices': list(ecb_fields[:6]),
                                       'offset_and_ledge': list(ecb_fields[6:])},
                'common_pointer_table': {
                    'asset': 'PlCo.dat',
                    'asset_sha256': hashlib.sha256(common.data).hexdigest(),
                    'public_offset': common_root,
                    'target_offsets': common_pointer_offsets,
                    'scalar_struct_offset': common_data,
                    'scalar_struct_length': 0x818,
                    'body_sha256': hashlib.sha256(common_body).hexdigest(),
                    'body_length': common.size,
                    'host_scope': 'slot 0 fully typed 32-bit scalar fields; '
                                  'slots 1-22 asset-backed opaque data until used',
                },
                **section_metadata,
                'character_part_descriptor': {
                    'slot': part_slot, 'source_offset': part_offset,
                    'raw_value': 0, 'relocated': True,
                    'part_index_x10': part_index,
                    'needed_by': 'ftAnim_8006FB88 / ftData.x8.x10',
                },
                'common_part_map': {
                    'table_offset': part_table,
                    'joint_to_part_offset': joint_to_part_offset,
                    'part_to_joint_offset': part_to_joint_offset,
                    'joint_to_part_count': len(joint_to_part),
                    'part_to_joint_count': len(part_to_joint),
                    'joint_to_part_sha256': hashlib.sha256(joint_to_part).hexdigest(),
                    'part_to_joint_sha256': hashlib.sha256(part_to_joint).hexdigest(),
                    'required_bones': required_bones,
                    'reserved_part_slot': reserved_slot,
                    'reserved_part_slot_relocated': bool(metadata['reserved_parts']),
                    'reserved_part_slot_value': reserved_value,
                },
                'package_sha256': hashlib.sha256(payload).hexdigest()}
    return payload, metadata


def character_sections(root, fighter, joint_offsets):
    """A loaded fighter's ftData root table, archive body, part animations,
    default costume and motion archive sections, and their metadata.

    The selected fighter and its sub-fighter (FighterRuntime.sub_fighter) each
    carry these; scene_plco.c decodes them into that fighter's assets.
    `joint_offsets` are the costume skeleton's joint descriptors, from
    prepare_skeleton.convert_skeleton.
    """
    definition = LOADED_FIGHTERS[fighter]
    character = Archive((root / f'Pl{definition.code}.dat').read_bytes())
    root_offset = character.public('ftData' + definition.symbol)
    source = (Path(__file__).resolve().parents[3] / 'src/melee/ft/ftdata.c').read_text()
    count_table = source.split('ftData_Table_Unk0[Ft_Kind_Max] = {', 1)[1].split('};', 1)[0]
    motion_count = int(re.findall(r'\{ 0, (\d+) \}', count_table)[definition.kind])
    table = character.pointer(root_offset + 0x24) if root_offset + 0x24 in character.relocations else None
    extra = bytearray()
    character_targets = []
    character_relocations = 0
    for index in range(24):
        slot = root_offset + index * 4
        if slot in character.relocations:
            character_relocations |= 1 << index
            character_targets.append(character.pointer(slot))
        else:
            value, = character.read(slot, 'I')
            if value:
                raise ValueError('unsupported non-pointer fighter ftData root field')
            character_targets.append(0)
    # Slot 9 is the Wait choice table, null for some fighters (convert_wait);
    # slot 10 is the SquatWait choice table (Ness, Kirby, Jigglypuff), decoded
    # by scene_plco.c; slot 18 is the article table, null for a fighter
    # without articles.
    expected = (1 << 24) - 1
    if table is None:
        expected ^= 1 << 9
    if root_offset + 0x28 not in character.relocations:
        if character.read(root_offset + 0x28, 'I') != (0,):
            raise ValueError('unrelocated fighter SquatWait choice slot is not null')
        expected ^= 1 << 10
    else:
        squat = character.pointer(root_offset + 0x28)
        rows = []
        for index in range(16):
            anim_id, weight = character.read(squat + index * 8, 'ii')
            if anim_id == -1:
                break
            if not 0 <= anim_id < motion_count or not 0 < weight <= 100:
                raise ValueError('unsupported fighter SquatWait choice')
            rows.append(weight)
        else:
            raise ValueError('SquatWait choice table has no bounded terminator')
        if not rows or sum(rows) != 100:
            raise ValueError('invalid fighter SquatWait choice weights')
    if not FIGHTER_RUNTIME[fighter].article_slots:
        expected ^= 1 << 18
    if character_relocations != expected:
        raise ValueError('fighter ftData pointer relocation set changed')
    for index, length in ((0, 0x184), (16, 0x30), (20, 8)):
        character.span(character_targets[index], length)
    character_body = character.span(0, character.size)
    extra += PLPC_FOOTER + struct.pack('<III', root_offset, character.size,
                                      character_relocations)
    extra += struct.pack('<24I', *character_targets) + character_body
    unrelocated = unrelocated_article_models(character, root_offset, FIGHTER_RUNTIME[fighter].article_slots)
    if unrelocated:
        extra += ARTICLE_MODEL_FOOTER + struct.pack('<I', unrelocated)
    extra += PART_ANIM_FOOTER + struct.pack(f'<{PART_ANIM_SLOTS}I', *part_anim_counts(character, root_offset))
    costume_archive, joint_symbol, matanim_symbol = costume_strings(definition)
    costume = Archive((root / costume_archive).read_bytes())
    costume_joint = costume.public(joint_symbol)
    # A NULL matanim name (Captain Falcon) loads no material animation tree.
    if matanim_symbol is None:
        if any(s['name'].endswith('_matanim_joint') for s in costume.info['public_symbols']):
            raise ValueError('fighter costume matanim symbol unnamed by source')
        costume_matanim = COSTUME_NO_MATANIM
    else:
        costume_matanim = costume.public(matanim_symbol)
        for slot in (costume_matanim, costume_matanim + 8):
            costume.pointer(slot)
    costume_offsets = joint_offsets
    if costume_joint != costume_offsets[0] or costume.size > 0x100000:
        raise ValueError('fighter default costume roots or joint count changed')
    display_refs = [(index, costume.pointer(offset + 16))
                    for index, offset in enumerate(costume_offsets)
                    if offset + 16 in costume.relocations]
    costume_body = costume.span(0, costume.size)
    extra += COSTUME_FOOTER + struct.pack('<4I', costume_joint, costume_matanim,
                                         costume.size, len(costume_offsets))
    extra += struct.pack(f'<{len(costume_offsets)}I', *costume_offsets)
    extra += costume_body
    motion_archive = (root / f'Pl{definition.code}AJ.dat').read_bytes()
    motion_table = character.pointer(root_offset + 12)
    nonzero_motion_rows = 0
    for index in range(motion_count):
        record = motion_table + index * 24
        character.span(record, 24)
        symbol_offset, offset, length, script_offset, flags, loaded = character.read(
            record, '6I')
        if record in character.relocations:
            character.string(character.pointer(record))
        elif symbol_offset:
            raise ValueError('nonrelocated fighter motion symbol')
        # Unused rows (Falco's) carry flags but no symbol, motion or script;
        # scene_plco.c runs no commands for a null script.
        empty = not (record in character.relocations or symbol_offset or offset or length or script_offset)
        if loaded or (not empty and (record + 12 not in character.relocations or not script_offset)):
            raise ValueError('fighter motion script or loaded pointer changed')
        if not empty:
            character.pointer(record + 12)
        if length:
            if length > 0x8000 or offset + length > len(motion_archive):
                raise ValueError('fighter motion segment outside its AJ archive')
            nonzero_motion_rows += 1
    if not nonzero_motion_rows or len(motion_archive) > 8 * 1024 * 1024:
        raise ValueError('unsupported motion table/archive bounds')
    extra += MOTION_ARCHIVE_FOOTER + struct.pack('<I', len(motion_archive))
    extra += motion_archive
    return bytes(extra), {
        'character_archive_table': {
            'asset': f'Pl{definition.code}.dat',
            'asset_sha256': hashlib.sha256(character.data).hexdigest(),
            'public_symbol': f'ftData{definition.symbol}',
            'public_offset': root_offset,
            'relocation_mask': character_relocations,
            'target_offsets': character_targets,
            'body_sha256': hashlib.sha256(character_body).hexdigest(),
            'body_length': character.size,
            'typed_next_fields': ['x0 ftCo_DatAttrs',
                                  'x40 itPickup', 'x50 Vec2'],
        },
        'selected_costume_archive': {
            'costume_id': 0,
            'asset': costume_archive,
            'asset_sha256': hashlib.sha256(costume.data).hexdigest(),
            'joint_symbol': joint_symbol,
            'joint_root_offset': costume_joint,
            'matanim_symbol': matanim_symbol,
            'matanim_root_offset': None if matanim_symbol is None else costume_matanim,
            'joint_count': len(costume_offsets),
            'joint_offsets': costume_offsets,
            'body_sha256': hashlib.sha256(costume_body).hexdigest(),
            'body_length': costume.size,
            'host_scope': 'typed JObj descriptor tree and opaque '
                          'non-null material animation symbol',
            'source_display_refs': display_refs,
            'typed_display_refs': 0,
        },
        'character_motion_archive': {
            'asset': f'Pl{definition.code}AJ.dat',
            'asset_sha256': hashlib.sha256(motion_archive).hexdigest(),
            'body_length': len(motion_archive),
            'row_count': motion_count,
            'nonzero_figatree_rows': nonzero_motion_rows,
            'zero_figatree_rows': motion_count - nonzero_motion_rows,
            'source_table_offset': motion_table,
            'scope': 'raw AJ bytes; 320 typed host motion rows; '
                     'figatree x14 repair by original ftData_80085A14',
        }
    }


def sub_fighter_section(root, fighter):
    """A sub-fighter's kind, costume skeleton joint rows and character
    sections. Player_80031AD0 creates it from these after the selected fighter."""
    definition = LOADED_FIGHTERS[fighter]
    skeleton, metadata = convert_skeleton(root, fighter)
    count, = struct.unpack_from('<I', skeleton, 8)
    # convert_skeleton's rows: '<4I21f' each after the 24-byte header.
    rows = skeleton[24:24 + 100 * count]
    if len(rows) != 100 * count or count != metadata['joint_count']:
        raise ValueError('sub-fighter skeleton rows changed')
    common = Archive((root / 'PlCo.dat').read_bytes())
    part_table = common.pointer(common.pointer(common.public('ftLoadCommonData') + 16) + definition.kind * 4)
    if common.read(part_table + 8, 'I')[0] != metadata['part_count']:
        raise ValueError('sub-fighter common part count disagrees with skeleton')
    sections, section_metadata = character_sections(root, fighter, metadata['joint_offsets'])
    payload = SUB_FIGHTER_FOOTER + struct.pack('<II', definition.kind, count) + rows + sections
    return payload, {'fighter': fighter, 'kind': definition.kind, 'joint_count': count,
                     'part_count': metadata['part_count'], **section_metadata}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        payload, metadata = convert_wait(args.root)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(payload)
        args.output.with_suffix('.json').write_text(json.dumps(metadata, indent=2) + '\n')
    except (OSError, ValueError, struct.error) as error:
        parser.exit(2, f'Wait conversion failed: {error}\n')
    print(f"Wait choices: {metadata['wait_choices']['entries']}")


if __name__ == '__main__':
    main()
