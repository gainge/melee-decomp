#!/usr/bin/env python3
"""Verify the bounded original Pichu Target Test scene setup path."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from prepare_wait import convert_wait
from prepare_assets import Archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path,
                        default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    payload, metadata = convert_wait(args.asset_root)
    character_asset = Archive((args.asset_root / 'PlPc.dat').read_bytes())
    root_offset = character_asset.public('ftDataPichu')
    dynamics_offset = character_asset.pointer(root_offset + 0x2c)
    if (dynamics_offset != 0x26c0 or
            character_asset.span(dynamics_offset, 20) != bytes(20) or
            any(dynamics_offset + p in character_asset.relocations
                for p in (4, 12, 16))):
        parser.exit(1, 'Pichu source dynamic-bone record changed\n')
    ext_offset = character_asset.pointer(root_offset + 4)
    articles_offset = character_asset.pointer(root_offset + 0x48)
    article_offsets = [character_asset.pointer(articles_offset + i * 4)
                       for i in range(3)]
    if (ext_offset != 0x35b8 or articles_offset != 0x95f4 or
            article_offsets != [0x955c, 0x95a4, 0x95dc] or
            character_asset.read(ext_offset + 0x14, 'II') != (91, 92) or
            character_asset.read(ext_offset + 0xdc, 'I') != (82,) or
            any(ext_offset <= offset < ext_offset + 0xf8
                for offset in character_asset.relocations)):
        parser.exit(1, 'Pichu source OnLoad attrs or articles changed\n')
    item_common_path = args.asset_root / 'ItCo.usd'
    item_common_archive = Archive(item_common_path.read_bytes())
    item_root = item_common_archive.public('itPublicData')
    item_registry_offset = item_common_archive.pointer(item_root + 8)
    for index in (82 - 43, 91 - 43, 92 - 43):
        slot = item_registry_offset + index * 4
        if (item_common_archive.read(slot, 'I') != (0,) or
                slot in item_common_archive.relocations):
            parser.exit(1, 'Pichu ItCo registry source slot changed\n')
    ftdata_source = Path(__file__).resolve().parents[3] / 'src/melee/ft/ftdata.c'
    ftdata_text = ftdata_source.read_text()
    expected_callbacks = {
        'ftData_OnLoad': 'ftPc_Init_OnLoad',
        'ftData_OnDeath': 'ftPc_Init_OnDeath',
        'ftData_OnAbsorb': 'NULL',
        'ftData_OnUserDataRemove': 'NULL',
        'ftKindCalcIndiviParamTable': 'ftPc_Init_LoadSpecialAttrs',
    }
    for table, expected_entry in expected_callbacks.items():
        match = re.search(r'\b' + table +
                          r'\[Ft_Kind_Max\]\s*=\s*\{([^}]+)\}',
                          ftdata_text)
        entries = [entry.strip() for entry in match.group(1).split(',')
                   if entry.strip()] if match else []
        if len(entries) != 33 or entries[23] != expected_entry:
            parser.exit(1, f'Pichu {table} source mapping changed\n')
    aj_bytes = (args.asset_root / 'PlPcAJ.dat').read_bytes()
    motion_table = character_asset.pointer(root_offset + 12)
    startup_motions = []
    for msid in (0x23, 7, 8, 9, 0x25):
        row = motion_table + msid * 24
        symbol = character_asset.string(character_asset.pointer(row))
        offset, size = character_asset.read(row + 4, 'II')
        segment_bytes = aj_bytes[offset:offset + size]
        segment = Archive(segment_bytes)
        tree = segment.public(symbol)
        tree_type, flags, frames = segment.read(tree, 'IIf')
        if (tree_type, flags, frames) != (1, 0, 7.0 if msid == 0x25 else 30.0):
            parser.exit(1, f'Pichu startup motion {msid} header changed\n')
        segment.pointer(tree + 12)
        segment.pointer(tree + 16)
        startup_motions.append({
            'msid': msid, 'symbol': symbol, 'AJ_offset': offset,
            'segment_size': size, 'tree_offset': tree,
            'frames': frames,
            'segment_sha256': hashlib.sha256(segment_bytes).hexdigest(),
        })
    hurtbox_offset = character_asset.pointer(root_offset + 0x30)
    hurtbox_count = character_asset.read(hurtbox_offset, 'I')[0]
    hurtbox_records_offset = character_asset.pointer(hurtbox_offset + 4)
    if (hurtbox_offset != 0x26d4 or hurtbox_count != 14 or
            hurtbox_records_offset != 0x6fc0 or
            hurtbox_offset + 4 not in character_asset.relocations):
        parser.exit(1, 'Pichu source hurtbox descriptor changed\n')
    hurtbox_records = [character_asset.read(hurtbox_records_offset + i * 40,
                                             'III7f')
                       for i in range(hurtbox_count)]
    if any(row[0] >= 46 or row[1] > 2 or row[2] > 1 or row[-1] <= 0
           for row in hurtbox_records):
        parser.exit(1, 'Pichu source hurtbox record changed\n')
    ecb_offset = character_asset.pointer(root_offset + 0x44)
    ecb_record = character_asset.read(ecb_offset, '6H4f')
    if (root_offset + 0x44 not in character_asset.relocations or
            ecb_offset != 0x7268 or
            ecb_record != (20, 25, 9, 39, 33, 4, 0., 9., 6., 6.) or
            any(ecb_offset <= slot < ecb_offset + 28
                for slot in character_asset.relocations)):
        parser.exit(1, 'Pichu source ECB descriptor changed\n')
    thrown_offset = character_asset.pointer(root_offset + 0x34)
    points_offset = character_asset.pointer(root_offset + 0x38)
    thrown_record = character_asset.read(thrown_offset, 'If')
    point_records = [character_asset.read(points_offset + i * 20, 'I4f')
                     for i in range(2)]
    if (thrown_offset != 0x71f0 or points_offset != 0x71f8 or
            thrown_record != (4, 2.0) or
            root_offset + 0x34 not in character_asset.relocations or
            root_offset + 0x38 not in character_asset.relocations or
            any(thrown_offset <= p < points_offset + 40
                for p in character_asset.relocations) or
            [row[0] for row in point_records] != [16, 0] or
            [row[-1] for row in point_records] != [5.0, 4.0]):
        parser.exit(1, 'Pichu source thrown/point descriptor changed\n')
    fall_row = motion_table + 20 * 24
    fall_values = character_asset.read(fall_row, '6I')
    fall_blend_table = character_asset.pointer(root_offset + 0x10)
    fall_blend = character_asset.span(fall_blend_table + 20 * 2, 2)
    fall_segment = aj_bytes[fall_values[1]:fall_values[1] + fall_values[2]]
    if (fall_values != (792, 116192, 3342, 16228, 0x40000017, 0) or
            fall_blend != bytes(2)):
        parser.exit(1, 'Pichu source Fall row or blend changed\n')
    fall_archive = Archive(fall_segment)
    fall_symbol = character_asset.string(character_asset.pointer(fall_row))
    fall_tree = fall_archive.public(fall_symbol)
    fall_nodes_offset = fall_archive.pointer(fall_tree + 12)
    fall_tracks_offset = fall_archive.pointer(fall_tree + 16)
    fall_nodes = list(fall_archive.read(fall_nodes_offset, '46b'))
    fall_tracks = []
    for i in range(sum(fall_nodes)):
        offset = fall_tracks_offset + i * 12
        length, start, channel, value_format, slope_format = fall_archive.read(offset, 'HHBBB')
        stream_offset = fall_archive.pointer(offset + 8)
        stream = fall_archive.span(stream_offset, length)
        fall_tracks.append({'descriptor_offset': offset, 'length': length,
                            'start': start, 'channel': channel,
                            'value_format': value_format, 'slope_format': slope_format,
                            'stream_offset': stream_offset,
                            'stream_sha256': hashlib.sha256(stream).hexdigest()})
    fall_command_offset = character_asset.pointer(fall_row + 12)
    fall_command = character_asset.span(fall_command_offset, 4)
    if (fall_archive.read(fall_tree, 'IIf') != (1, 0, 8.) or
            fall_archive.read(fall_nodes_offset + 46, 'b') != (-1,) or
            min(fall_nodes) < 0 or sum(fall_nodes) != 113 or
            fall_command != bytes(4) or
            fall_command_offset in character_asset.relocations):
        parser.exit(1, 'Pichu source Fall graph or END command changed\n')
    with tempfile.TemporaryDirectory() as directory:
        package = Path(directory) / 'pichu-scene.bin'
        package.write_bytes(payload)
        command = [str(args.executable.resolve()), str(package), '1',
                   '--scene-start-probe']
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=20)
        camera_count_result = subprocess.run(
            command + ['--camera-pool-count=69'], capture_output=True,
            text=True, timeout=20)
        pose_index_result = subprocess.run(
            command + ['--spawn-pose-index=4'], capture_output=True,
            text=True, timeout=20)
        damaged = bytearray(payload)
        footer = damaged.find(b'BTTPCO1\0')
        if footer < 0 or damaged.find(b'BTTPCO1\0', footer + 1) >= 0:
            parser.exit(1, 'missing or repeated PlCo footer\n')
        damaged[footer + 16] ^= 1  # Corrupt slot 0 offset, retain source body.
        bad_package = Path(directory) / 'damaged-plco.bin'
        bad_package.write_bytes(damaged)
        bad_command = [str(args.executable.resolve()), str(bad_package), '1',
                       '--scene-start-probe']
        bad_result = subprocess.run(bad_command, capture_output=True, text=True,
                                    timeout=20)
        damaged_character = bytearray(payload)
        character_footer = damaged_character.find(b'BTTPCD1\0')
        if (character_footer < 0 or
                damaged_character.find(b'BTTPCD1\0', character_footer + 1) >= 0):
            parser.exit(1, 'missing or repeated PlPc footer\n')
        damaged_character[character_footer + 20] ^= 1  # Root x0 target.
        bad_character_package = Path(directory) / 'damaged-plpc.bin'
        bad_character_package.write_bytes(damaged_character)
        character_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_character_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_attrs = bytearray(payload)
        attrs_offset = metadata['character_archive_table']['target_offsets'][0]
        attrs_word = character_footer + 8 + 12 + 24 * 4 + attrs_offset + 0x18
        struct.pack_into('>f', damaged_attrs, attrs_word, -1.0)
        bad_attrs_package = Path(directory) / 'damaged-plpc-attrs.bin'
        bad_attrs_package.write_bytes(damaged_attrs)
        attrs_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_attrs_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_costume = bytearray(payload)
        costume_footer = damaged_costume.find(b'BTTPCM1\0')
        if (costume_footer < 0 or
                damaged_costume.find(b'BTTPCM1\0', costume_footer + 1) >= 0):
            parser.exit(1, 'missing or repeated PlPcNr footer\n')
        costume_root = metadata['selected_costume_archive']['joint_root_offset']
        costume_x = (costume_footer + 8 + 16 +
                     4 * metadata['selected_costume_archive']['joint_count'] +
                     costume_root + 44)
        original_x, = struct.unpack_from('>f', damaged_costume, costume_x)
        struct.pack_into('>f', damaged_costume, costume_x, original_x + 1.0)
        bad_costume_package = Path(directory) / 'damaged-plpcnr.bin'
        bad_costume_package.write_bytes(damaged_costume)
        costume_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_costume_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_display = bytearray(payload)
        costume_display = (costume_footer + 8 + 16 +
                           4 * metadata['selected_costume_archive']['joint_count'] +
                           costume_root + 16)
        struct.pack_into('>I', damaged_display, costume_display, 0)
        bad_display_package = Path(directory) / 'damaged-plpcnr-display.bin'
        bad_display_package.write_bytes(damaged_display)
        display_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_display_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_motion = bytearray(payload)
        motion_table = metadata['character_motion_archive']['source_table_offset']
        motion_offset_slot = (character_footer + 8 + 12 + 24 * 4 +
                              motion_table + 2 * 24 + 4)
        struct.pack_into('>I', damaged_motion, motion_offset_slot,
                         metadata['character_motion_archive']['body_length'])
        bad_motion_package = Path(directory) / 'damaged-plpc-motion-offset.bin'
        bad_motion_package.write_bytes(damaged_motion)
        motion_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_motion_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_part_map = bytearray(payload)
        map_footer = damaged_part_map.find(b'BTTMAP1\0')
        plco_footer = damaged_part_map.find(b'BTTPCO1\0')
        if map_footer < 0 or plco_footer < 0:
            parser.exit(1, 'missing Pichu part map or PlCo footer\n')
        part_53_in_footer = map_footer + 16 + 46 + 0x35
        part_53_in_archive = (plco_footer + 8 + 8 + 23 * 4 +
                              metadata['common_part_map']['part_to_joint_offset']
                              + 0x35)
        damaged_part_map[part_53_in_footer] = 0xff
        damaged_part_map[part_53_in_archive] = 0xff
        bad_part_map_package = Path(directory) / 'damaged-part-map.bin'
        bad_part_map_package.write_bytes(damaged_part_map)
        part_map_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_part_map_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_metal = bytearray(payload)
        metal_root = metadata['character_archive_table']['target_offsets'][23]
        metal_dobj_slot = character_footer + 8 + 12 + 24 * 4 + metal_root + 16
        struct.pack_into('>I', damaged_metal, metal_dobj_slot, 0)
        bad_metal_package = Path(directory) / 'damaged-metal.bin'
        bad_metal_package.write_bytes(damaged_metal)
        metal_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_metal_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_matanim = bytearray(payload)
        matanim_slot = (costume_footer + 8 + 16 +
                        4 * metadata['selected_costume_archive']['joint_count'] +
                        metadata['selected_costume_archive']['matanim_root_offset'])
        struct.pack_into('>I', damaged_matanim, matanim_slot, 0)
        bad_matanim_package = Path(directory) / 'damaged-matanim.bin'
        bad_matanim_package.write_bytes(damaged_matanim)
        matanim_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_matanim_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_vis = bytearray(payload)
        vis_table = struct.unpack_from('>I', payload,
            character_footer + 8 + 12 + 24 * 4 +
            metadata['character_archive_table']['target_offsets'][2] + 4)[0]
        vis_slot = character_footer + 8 + 12 + 24 * 4 + vis_table
        struct.pack_into('>I', damaged_vis, vis_slot,
                         metadata['character_archive_table']['body_length'])
        bad_vis_package = Path(directory) / 'damaged-visibility.bin'
        bad_vis_package.write_bytes(damaged_vis)
        vis_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_vis_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_dynamics = bytearray(payload)
        dynamics_slot = (character_footer + 8 + 12 + 24 * 4 +
                         metadata['character_archive_table']['target_offsets'][11])
        damaged_dynamics[dynamics_slot] = 1
        bad_dynamics_package = Path(directory) / 'damaged-dynamics.bin'
        bad_dynamics_package.write_bytes(damaged_dynamics)
        dynamics_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_dynamics_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_ext = bytearray(payload)
        ext_kind_slot = character_footer + 8 + 12 + 24 * 4 + ext_offset + 0xdc
        struct.pack_into('>I', damaged_ext, ext_kind_slot, 83)
        bad_ext_package = Path(directory) / 'damaged-pichu-ext.bin'
        bad_ext_package.write_bytes(damaged_ext)
        ext_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_ext_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_height = bytearray(payload)
        height_slot = character_footer + 8 + 12 + 24 * 4 + ext_offset + 0xe0
        struct.pack_into('>I', damaged_height, height_slot, 0x7fc00000)
        bad_height_package = Path(directory) / 'damaged-pichu-height.bin'
        bad_height_package.write_bytes(damaged_height)
        height_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_height_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_article = bytearray(payload)
        article_slot = character_footer + 8 + 12 + 24 * 4 + articles_offset
        struct.pack_into('>I', damaged_article, article_slot,
                         metadata['character_archive_table']['body_length'])
        bad_article_package = Path(directory) / 'damaged-pichu-article.bin'
        bad_article_package.write_bytes(damaged_article)
        article_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_article_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
        damaged_startup_motion = bytearray(payload)
        aj_footer = damaged_startup_motion.find(b'BTTMAJ1\0')
        if aj_footer < 0 or damaged_startup_motion.find(
                b'BTTMAJ1\0', aj_footer + 1) >= 0:
            parser.exit(1, 'missing or repeated PlPcAJ footer\n')
        first_motion = startup_motions[0]
        frames_slot = (aj_footer + 8 + 4 + first_motion['AJ_offset'] +
                       32 + first_motion['tree_offset'] + 8)
        struct.pack_into('>I', damaged_startup_motion, frames_slot, 0x7fc00000)
        bad_startup_motion_package = Path(directory) / 'damaged-startup-motion.bin'
        bad_startup_motion_package.write_bytes(damaged_startup_motion)
        startup_motion_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_startup_motion_package),
             '1', '--scene-start-probe'], capture_output=True, text=True,
            timeout=20)
        damaged_hurtbox = bytearray(payload)
        hurtbox_body = character_footer + 8 + 12 + 24 * 4
        struct.pack_into('>I', damaged_hurtbox,
                         hurtbox_body + hurtbox_records_offset, 46)
        bad_hurtbox_package = Path(directory) / 'damaged-hurtbox-bone.bin'
        bad_hurtbox_package.write_bytes(damaged_hurtbox)
        hurtbox_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_hurtbox_package),
             '1', '--scene-start-probe'], capture_output=True, text=True,
            timeout=20)
        ecb_corruption_results = []
        for label, delta, fmt, value in (
                ('bone', 0, '>H', 46),
                ('NaN-ledge', 16, '>I', 0x7fc00000),
                ('negative-ledge', 20, '>f', -6.)):
            damaged_ecb = bytearray(payload)
            struct.pack_into(fmt, damaged_ecb,
                             hurtbox_body + ecb_offset + delta, value)
            bad_ecb_package = Path(directory) / f'damaged-ecb-{label}.bin'
            bad_ecb_package.write_bytes(damaged_ecb)
            ecb_corruption_results.append((label, subprocess.run(
                [str(args.executable.resolve()), str(bad_ecb_package),
                 '1', '--scene-start-probe'], capture_output=True,
                text=True, timeout=20)))
        damaged_model_scale = bytearray(payload)
        struct.pack_into('>I', damaged_model_scale,
                         hurtbox_body + attrs_offset + 0x8c, 0x7f800000)
        bad_model_scale_package = Path(directory) / 'damaged-model-scale.bin'
        bad_model_scale_package.write_bytes(damaged_model_scale)
        model_scale_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_model_scale_package),
             '1', '--scene-start-probe'], capture_output=True, text=True,
            timeout=20)
        collision_corruption_results = []
        for label, offset, fmt, value, reason in (
                ('thrown-bone', thrown_offset, '>I', 46, 'thrown-hitbox bone or scale'),
                ('thrown-scale', thrown_offset + 4, '>f', -2., 'thrown-hitbox bone or scale'),
                ('thrown-NaN', thrown_offset + 4, '>I', 0x7fc00000, 'thrown-hitbox bone or scale'),
                ('point-bone', points_offset + 20, '>I', 46, 'collision-point bone or extent'),
                ('point-extent', points_offset + 16, '>f', -5., 'collision-point bone or extent'),
                ('point-NaN', points_offset + 4, '>I', 0x7fc00000, 'collision-point bone or extent')):
            damaged_collision = bytearray(payload)
            struct.pack_into(fmt, damaged_collision, hurtbox_body + offset, value)
            bad_collision_package = Path(directory) / f'damaged-{label}.bin'
            bad_collision_package.write_bytes(damaged_collision)
            collision_corruption_results.append((label, reason, subprocess.run(
                [str(args.executable.resolve()), str(bad_collision_package),
                 '1', '--scene-start-probe'], capture_output=True,
                text=True, timeout=20)))
        fall_corruption_results = []
        fall_body = aj_footer + 12 + fall_values[1] + 32
        relocation_count = struct.unpack_from('>I', fall_segment, 8)[0]
        relocation_words = struct.unpack_from(
            f'>{relocation_count}I', fall_segment, 32 + fall_archive.size)
        first_track_relocation = (fall_body + fall_archive.size +
                                  relocation_words.index(fall_tracks_offset + 8) * 4)
        for label, offset, fmt, value, reason in (
                ('node-pointer', fall_body + fall_tree + 12, '>I', fall_archive.size,
                 'Pichu AJ FigaTree header changed'),
                ('node-count', fall_body + fall_nodes_offset, '>B', 255,
                 'invalid Pichu Fall node graph count'),
                ('node-terminator', fall_body + fall_nodes_offset + 46, '>B', 0,
                 'invalid Pichu Fall node graph or track total'),
                ('track-length', fall_body + fall_tracks_offset, '>H', 0,
                 'invalid Pichu Fall track descriptor'),
                ('track-pointer', fall_body + fall_tracks_offset + 8, '>I', fall_archive.size,
                 'invalid Pichu Fall track descriptor'),
                ('track-relocation', first_track_relocation, '>I', fall_tracks_offset + 20,
                 'invalid Pichu Fall track descriptor'),
                ('track-format', fall_body + fall_tracks_offset + 5, '>B', 255,
                 'unsupported animation numeric format'),
                ('track-stream', fall_body + fall_tracks[0]['stream_offset'], '>B', 0,
                 'unsupported animation opcode'),
                ('command', hurtbox_body + fall_command_offset, '>I', 0x04000001,
                 'unsupported typed Pichu Fall command'),
                ('flags', hurtbox_body + fall_row + 16, '>I', 0x00000017,
                 'unsupported Pichu initial Fall flags or dynamics branch')):
            damaged_fall = bytearray(payload)
            struct.pack_into(fmt, damaged_fall, offset, value)
            bad_fall_package = Path(directory) / f'damaged-fall-{label}.bin'
            bad_fall_package.write_bytes(damaged_fall)
            fall_corruption_results.append((label, reason, subprocess.run(
                [str(args.executable.resolve()), str(bad_fall_package),
                 '1', '--scene-start-probe'], capture_output=True,
                text=True, timeout=20)))
        damaged_spawn = bytearray(payload)
        spawn_footer = damaged_spawn.find(b'BTTSPN1\0')
        if spawn_footer < 0 or damaged_spawn.find(b'BTTSPN1\0',
                                                   spawn_footer + 1) >= 0:
            parser.exit(1, 'missing or repeated GrTPc spawn footer\n')
        leaf_x_slot = spawn_footer + 20 + 44 + 32
        struct.pack_into('<f', damaged_spawn, leaf_x_slot,
                         metadata['target_stage']['spawn_world_position'][0] + 1.0)
        bad_spawn_package = Path(directory) / 'damaged-spawn.bin'
        bad_spawn_package.write_bytes(damaged_spawn)
        spawn_result = subprocess.run(
            [str(args.executable.resolve()), str(bad_spawn_package), '1',
             '--scene-start-probe'], capture_output=True, text=True, timeout=20)
    if result.returncode != 0 or result.stderr:
        parser.exit(1, f'unexpected scene boundary: exit {result.returncode}, '
                    f'stdout {result.stdout!r}, stderr {result.stderr!r}\n')
    try:
        emitted_spawn = json.loads(result.stdout)
    except (ValueError, TypeError):
        parser.exit(1, f'invalid emitted spawn state: {result.stdout!r}\n')
    model_scale = character_asset.read(attrs_offset + 0x8c, 'f')[0]
    progression = [emitted_spawn['rng_seed_before_CPU']]
    for _ in range(2):
        progression.append((progression[-1] * 214013 + 2531011) & 0xffffffff)
    if (emitted_spawn['checkpoint'] != 'initial-fall' or
            emitted_spawn['floor_index'] != -1 or
            emitted_spawn['ground_or_air'] != 1 or
            emitted_spawn['OnDeath_calls'] != 1 or progression[0] != 1 or
            emitted_spawn['rng_seed_after_CPU'] != progression[-1] or
            emitted_spawn['rng_seed_final'] != progression[-1] or
            emitted_spawn['self_velocity'] != [0, 0, 0] or
            any(abs(a - b) > 0.000001 for a, b in zip(
                emitted_spawn['position'],
                metadata['target_stage']['spawn_world_position'])) or
            emitted_spawn['model_scale'] != [model_scale] * 3 or
            emitted_spawn['initial_action_requested'] != 29 or
            emitted_spawn['motion_id'] != 29 or emitted_spawn['anim_id'] != 20 or
            emitted_spawn['anim_frame'] != 0 or emitted_spawn['anim_duration'] != 8 or
            emitted_spawn['Fall_transition_completed'] is not True or
            emitted_spawn['Fighter_Create_completed'] is not True or
            emitted_spawn['Fall_entry_completed'] is not True or
            emitted_spawn['command_END_executed'] is not True or
            emitted_spawn['command_timer'] != -1 or emitted_spawn['command_frame_count'] != 0 or
            emitted_spawn['action_callbacks_installed'] is not True or
            emitted_spawn['action_callbacks_executed'] is not False or
            emitted_spawn['Fall_nodes'] != 46 or emitted_spawn['Fall_tracks_bound'] != 113 or
            emitted_spawn['input_disabled'] is not True or emitted_spawn['player_state'] != 2 or
            any(abs(a-b) > 0.000001 for a,b in zip(
                emitted_spawn['node2_translation'], [0.609375, 7.3583984375, -1.0404052734375])) or
            emitted_spawn['thrown_bone'] != thrown_record[0] or
            emitted_spawn['thrown_scale'] != thrown_record[1] or
            emitted_spawn['thrown_state'] != 2 or
            len(emitted_spawn['collision_points']) != 2 or
            not all(math.isfinite(x) for point in
                    [emitted_spawn['thrown_position']] +
                    emitted_spawn['collision_points'] for x in point) or
            (emitted_spawn['cpu_floor_ray_hit'] and not
             0 <= emitted_spawn['cpu_floor_ray_index'] < 87) or
            not all(math.isfinite(x) for x in
                    emitted_spawn['cpu_floor_ray_position'])):
        parser.exit(1, f'emitted spawn state changed: {emitted_spawn!r}\n')
    for label, reason, bad_fall_result in fall_corruption_results:
        if (bad_fall_result.returncode != 2 or bad_fall_result.stdout or
                bad_fall_result.stderr != f'native: {reason}\n'):
            parser.exit(1, f'corrupt Fall {label} was not rejected: '
                        f'{bad_fall_result.returncode}, {bad_fall_result.stderr!r}\n')
    for label, reason, bad_collision_result in collision_corruption_results:
        if (bad_collision_result.returncode != 2 or bad_collision_result.stdout or
                bad_collision_result.stderr != f'native: invalid typed Pichu {reason}\n'):
            parser.exit(1, f'corrupt {label} was not rejected: '
                        f'{bad_collision_result.returncode}, '
                        f'{bad_collision_result.stderr!r}\n')
    if (model_scale_result.returncode != 2 or model_scale_result.stdout or
            model_scale_result.stderr !=
            'native: invalid typed PlPc fighter attributes\n'):
        parser.exit(1, f'infinite model scale was not rejected: '
                    f'{model_scale_result.returncode}, '
                    f'{model_scale_result.stderr!r}\n')
    for label, bad_ecb_result in ecb_corruption_results:
        reason = ('invalid typed Pichu ECB bone index' if label == 'bone'
                  else 'invalid typed Pichu ECB or ledge extent')
        if (bad_ecb_result.returncode != 2 or bad_ecb_result.stdout or
                bad_ecb_result.stderr != f'native: {reason}\n'):
            parser.exit(1, f'corrupt ECB {label} was not rejected: '
                        f'{bad_ecb_result.returncode}, '
                        f'{bad_ecb_result.stderr!r}\n')
    if (camera_count_result.returncode != 2 or camera_count_result.stdout or
            camera_count_result.stderr !=
            'native: Pichu camera subject pool count or init order changed\n'):
        parser.exit(1, f'invalid gmvs camera pool count was not rejected: '
                    f'{camera_count_result.returncode}, '
                    f'{camera_count_result.stderr!r}\n')
    if (pose_index_result.returncode != 2 or pose_index_result.stdout or
            pose_index_result.stderr !=
            'native: Pichu source player pose index or facing changed\n'):
        parser.exit(1, f'invalid player pose index was not rejected: '
                    f'{pose_index_result.returncode}, '
                    f'{pose_index_result.stderr!r}\n')
    if (height_result.returncode != 2 or height_result.stdout or
            height_result.stderr !=
            'native: invalid typed Pichu height attributes\n'):
        parser.exit(1, f'corrupt Pichu height attribute was not rejected: '
                    f'{height_result.returncode}, {height_result.stderr!r}\n')
    if (bad_result.returncode != 2 or bad_result.stdout or
            bad_result.stderr !=
            'native: PlCo common pointer slot disagrees with source body\n'):
        parser.exit(1, f'corrupt PlCo pointer was not rejected: '
                    f'{bad_result.returncode}, {bad_result.stderr!r}\n')
    if (character_result.returncode != 2 or character_result.stdout or
            character_result.stderr !=
            'native: PlPc fighter pointer slot disagrees with source body\n'):
        parser.exit(1, f'corrupt PlPc pointer was not rejected: '
                    f'{character_result.returncode}, '
                    f'{character_result.stderr!r}\n')
    if (attrs_result.returncode != 2 or attrs_result.stdout or
            attrs_result.stderr !=
            'native: invalid typed PlPc fighter attributes\n'):
        parser.exit(1, f'corrupt PlPc fighter attributes were not rejected: '
                    f'{attrs_result.returncode}, {attrs_result.stderr!r}\n')
    if (costume_result.returncode != 2 or costume_result.stdout or
            costume_result.stderr !=
            'native: Pichu costume joint transform disagrees with archive\n'):
        parser.exit(1, f'corrupt PlPcNr joint transform was not rejected: '
                    f'{costume_result.returncode}, '
                    f'{costume_result.stderr!r}\n')
    if (display_result.returncode != 2 or display_result.stdout or
            display_result.stderr !=
            'native: Pichu costume display-reference pattern changed\n'):
        parser.exit(1, f'corrupt PlPcNr display reference was not rejected: '
                    f'{display_result.returncode}, '
                    f'{display_result.stderr!r}\n')
    if (motion_result.returncode != 2 or motion_result.stdout or
            motion_result.stderr !=
            'native: Pichu figatree outside AJ archive\n'):
        parser.exit(1, f'corrupt PlPc figatree offset was not rejected: '
                    f'{motion_result.returncode}, {motion_result.stderr!r}\n')
    if (part_map_result.returncode != 2 or part_map_result.stdout or
            part_map_result.stderr !=
            'native: Pichu required gameplay bone is unmapped\n'):
        parser.exit(1, f'corrupt required Pichu part map was not rejected: '
                    f'{part_map_result.returncode}, '
                    f'{part_map_result.stderr!r}\n')
    if (metal_result.returncode != 2 or metal_result.stdout or
            metal_result.stderr !=
            'native: Pichu metal display-reference pattern changed\n'):
        parser.exit(1, f'corrupt metal overlay tree was not rejected: '
                    f'{metal_result.returncode}, {metal_result.stderr!r}\n')
    if (matanim_result.returncode != 2 or matanim_result.stdout or
            matanim_result.stderr !=
            'native: Pichu material animation topology changed\n'):
        parser.exit(1, f'corrupt material animation tree was not rejected: '
                    f'{matanim_result.returncode}, {matanim_result.stderr!r}\n')
    if (vis_result.returncode != 2 or vis_result.stdout or
            vis_result.stderr !=
            'native: Pichu visibility lookup outside PlPc\n'):
        parser.exit(1, f'corrupt visibility lookup was not rejected: '
                    f'{vis_result.returncode}, {vis_result.stderr!r}\n')
    if (dynamics_result.returncode != 2 or dynamics_result.stdout or
            dynamics_result.stderr !=
            'native: Pichu dynamics source record changed\n'):
        parser.exit(1, f'corrupt dynamics record was not rejected: '
                    f'{dynamics_result.returncode}, '
                    f'{dynamics_result.stderr!r}\n')
    if (ext_result.returncode != 2 or ext_result.stdout or
            ext_result.stderr !=
            'native: Pichu source article kinds changed\n'):
        parser.exit(1, f'corrupt Pichu ext attributes were not rejected: '
                    f'{ext_result.returncode}, {ext_result.stderr!r}\n')
    if (article_result.returncode != 2 or article_result.stdout or
            article_result.stderr !=
            'native: Pichu article pointer outside PlPc\n'):
        parser.exit(1, f'corrupt Pichu article pointer was not rejected: '
                    f'{article_result.returncode}, '
                    f'{article_result.stderr!r}\n')
    if (startup_motion_result.returncode != 2 or
            startup_motion_result.stdout or
            startup_motion_result.stderr !=
            'native: Pichu AJ FigaTree header changed\n'):
        parser.exit(1, f'corrupt startup FigaTree was not rejected: '
                    f'{startup_motion_result.returncode}, '
                    f'{startup_motion_result.stderr!r}\n')
    if (hurtbox_result.returncode != 2 or hurtbox_result.stdout or
            hurtbox_result.stderr !=
            'native: invalid typed Pichu hurtbox record\n'):
        parser.exit(1, f'corrupt Pichu hurtbox bone was not rejected: '
                    f'{hurtbox_result.returncode}, '
                    f'{hurtbox_result.stderr!r}\n')
    if (spawn_result.returncode != 2 or spawn_result.stdout or
            spawn_result.stderr !=
            'native: live Pichu spawn JObj disagrees with GrTPc source\n'):
        parser.exit(1, f'corrupt spawn JObj was not rejected: '
                    f'{spawn_result.returncode}, {spawn_result.stderr!r}\n')
    reset_executable = args.executable.parent / 'fighter-table-reset-test'
    reset_result = subprocess.run([str(reset_executable.resolve())],
                                  capture_output=True, text=True, timeout=20)
    if (reset_result.returncode != 0 or
            reset_result.stdout != 'fighter table reset ok\n' or
            reset_result.stderr):
        parser.exit(1, f'fighter table reset selftest failed: '
                    f'{reset_result.returncode}, {reset_result.stdout!r}, '
                    f'{reset_result.stderr!r}\n')
    root = Path(__file__).resolve().parents[3]
    sources = [
        'research/target-test/native/skeleton.c',
        'research/target-test/native/host.c',
        'research/target-test/native/host.h',
        'research/target-test/native/scene_plco.c',
        'research/target-test/native/skeleton_services.c',
        'research/target-test/native/build_skeleton.py',
        'research/target-test/native/test_scene.py',
        'research/target-test/native/prepare_wait.py',
        'research/target-test/native/prepare_skeleton.py',
        'research/target-test/native/prepare_fighter.py',
        'research/target-test/native/prepare_assets.py',
        'research/target-test/native/package.h',
        'research/target-test/native/prepare_stage.py',
        'src/melee/gm/gmmultiman.c', 'src/melee/gm/gmvs.c',
        'src/melee/gm/gm_1601.c', 'src/melee/gm/gm_1B03.c',
        'src/melee/pl/player.c', 'src/melee/pl/plstale.c',
        'src/melee/pl/plattack.c', 'src/melee/pl/plbonus.c',
        'src/melee/pl/pl_040D.c', 'src/melee/ft/fighter.c',
        'src/melee/ft/ftdata.c', 'src/melee/ft/ftchangeparam.c',
        'src/melee/ft/ftcommon.c', 'src/melee/ft/ft_0DF0.c',
        'src/melee/ft/ftchangeparam.h', 'src/melee/ft/ft_0881.c',
        'src/melee/ft/ft_0892.c', 'src/melee/ft/ft_081B.c',
        'src/melee/ft/ft_0819.c', 'src/melee/ft/types.h',
        'src/melee/mp/mpcoll.c', 'src/melee/mp/mpcoll.h',
        'src/melee/mp/mplib.c', 'src/melee/mp/mplib.h',
        'src/melee/mp/mpisland.c', 'src/melee/mp/mpisland.h',
        'src/melee/mp/types.h',
        'src/melee/ft/kinds/ftCommon/ftCo_Bury.c',
        'src/melee/ft/ftcoll.c',
        'src/melee/cm/camera.c',
        'src/melee/cm/camera.h', 'src/melee/cm/types.h',
        'src/melee/gr/inlines.h',
        'src/melee/lb/lbshadow.c', 'src/melee/lb/lbshadow.h',
        'src/melee/ft/ftcamera.c', 'src/melee/ft/ftlib.c',
        'src/melee/ft/ftcolanim.c', 'src/melee/ft/ft_0C8C.c',
        'src/melee/ft/ftcpuattack.c',
        'src/melee/ft/kinds/ftCommon/ftCo_0A01.c',
        'src/melee/lb/lbcollision.c', 'src/melee/lb/lb_013B.c',
        'src/sysdolphin/baselib/random.c',
        'src/melee/gr/grtpichu.c', 'src/melee/gr/grtpikachu.c',
        'src/melee/gr/grtclink.c', 'src/melee/gr/grbigblue.c',
        'src/melee/gr/grinishie1.c', 'src/melee/gr/grcorneria.c',
        'src/melee/gr/grvenom.c',
        'src/melee/ft/ft_07C1.c',
        'src/melee/ft/ft_07C6.c',
        'src/melee/ft/kinds/ftCommon/ftCo_Fall.c',
        'src/melee/ft/kinds/ftCommon/forward.h',
        'src/melee/ft/kinds/ftCommon/types.h',
        'src/melee/lb/types.h',
        'src/melee/lb/lbcommand.c', 'src/melee/lb/inlines.h',
        'src/melee/ft/ftaction.c',
        'src/sysdolphin/baselib/fobj.c', 'src/sysdolphin/baselib/fobj.h',
        'src/sysdolphin/baselib/aobj.c', 'src/sysdolphin/baselib/aobj.h',
        'src/melee/ft/ftmotionstates.c', 'src/melee/ft/ftmetal.c',
        'src/melee/ft/ftanim.c', 'src/melee/ft/ft_0C88.c',
        'src/melee/ft/ftdynamics.c',
        'src/melee/ft/kinds/ftCommon/ftCo_09F4.c',
        'src/melee/lb/lbspdisplay.c',
        'src/melee/lb/lbanim.c', 'src/melee/lb/lbanim.h',
        'src/sysdolphin/baselib/archive.h',
        'src/melee/ft/inlines.h',
        'src/melee/ft/kinds/ftPikachu/types.h',
        'src/melee/ft/kinds/ftPichu/types.h',
        'src/melee/it/it_26B1.c',
        'src/melee/it/it_3F14.c',
        'src/melee/it/iteffect.c',
        'src/melee/ef/efasync.c',
        'src/melee/gr/ground.c',
        'src/melee/ft/kinds/ftPichu/ftpichu.c',
        'src/melee/gr/stage.c', 'src/melee/lb/lb_00B0.c',
        'src/melee/lb/lbfile.c',
        'src/sysdolphin/baselib/gobjplink.c',
        'src/sysdolphin/baselib/gobjgxlink.c',
        'src/sysdolphin/baselib/gobjproc.c',
        'src/sysdolphin/baselib/jobj.c',
        'src/sysdolphin/baselib/dobj.c',
        'src/sysdolphin/baselib/id.c',
        'src/sysdolphin/baselib/class.c',
        'src/sysdolphin/baselib/displayfunc.c',
        'src/sysdolphin/baselib/gobjobject.c',
        'src/melee/ft/ftparts.c',
    ]
    sources.extend(sorted(str(path.relative_to(root)) for path in
                          (root / 'src/melee/ft/kinds').rglob('*.c')
                          if re.search(r'UnkCostumeStruct\s+'
                                       r'ft[A-Za-z0-9]+_CostumeList\[',
                                       path.read_text())))
    build_report = json.loads((args.executable.parent / 'build-report.json').read_text())
    if build_report['scene_probe_link']['returncode'] != 0:
        parser.exit(1, 'scene probe did not link\n')
    reference = root / 'research/target-test/experiments/pichu-initialization.json'
    first_sample = json.loads(reference.read_text())['runs']['navigation-05'][
        'result']['samples'][0]
    reference_position = struct.unpack('>3f', bytes.fromhex(
        first_sample['fighter']['position']))
    spawn = metadata['target_stage']['spawn_world_position']
    if (first_sample['fighter']['action'] != '0000001d' or
            reference_position[0] != spawn[0] or
            abs(reference_position[1] - (spawn[1] - 0.11)) > 0.002):
        parser.exit(1, 'retained Pichu first sample no longer matches spawn anchor\n')
    report = {
        'scope': 'Pichu Target Test rules/player setup into original fighter first initialization',
        'target_stage_external_id': 0x31,
        'target_stage_internal_id': 0x38,
        'scene_branch': 'six-slot path; only player 0 human',
        'original_executed': ['gm_SetupRulesDefaults', 'gm_SetupAllPlayerDefaults',
                              'gm_SetupHumanPlayer', 'fn_8016DCC0',
                              'Player_InitAllPlayers', 'fn_8016D8AC (six slots)',
                              'Player_80036DA4', 'Fighter_FirstInitialize_80067A84',
                              'Fighter_800679B0', 'Fighter_LoadCommonData',
                              'ft_8008549C', 'fn_8016DEEC',
                              'Stage_80224E64', 'Ground_801C2D24',
                              'lb_8000B1CC', 'Player_80032768',
                              'gm_80160854', 'fn_80160840',
                              'Player_80031AD0', 'Fighter_Create (entered)',
                              'ftData_8008572C',
                              'Fighter_UnkInitLoad_80068914 (entered)',
                              'Player_GetModelScale', 'Player_GetPadPort',
                              'Player_GetSubColor', 'Player_GetFlagsBit5',
                              'Player_GetFlagsBit6', 'Player_GetFlagsBit7',
                              'Player_GetMoreFlagsBit1',
                              'Player_GetMoreFlagsBit2',
                              'Player_GetMoreFlagsBit6',
                              'Player_GetFlagsAEBit0',
                              'Player_GetCostumeId', 'Player_GetTeam',
                              'ftCo_800D0FA0 (original copy body)',
                              'Fighter_UnkInitLoad_80068914 (completed)',
                              'Fighter_UnkInitLoad_80068914_Inner1',
                              'ftData_80085820',
                              'Fighter_UnkUpdateCostumeJoint_800686E4 '
                              '(entered)', 'HSD_JObjLoadJoint',
                              'ftParts_80073758',
                              'hsdChangeClass',
                              'HSD_GObjObject_80390A70',
                              'Fighter_UnkUpdateCostumeJoint_800686E4 '
                              '(completed)', 'ftData_80085B10',
                              'HSD_ObjAlloc (two 0x8000 allocations)',
                              'ftData_80085A14',
                              'ftParts_80074E58',
                              'ftParts_GetBoneIndex',
                              'ftParts_SetupParts',
                              'ftParts_80074194',
                              'ftAnim_80070308 (source body)',
                              'HSD_JObjAddAnimAll',
                              'HSD_JObjReqAnimAll',
                              'ftCo_800C884C (source body)',
                              'HSD_ObjAlloc (metal overlay pointer array)',
                              'Fighter_80068E64',
                              'ftParts_800749CC (source body)',
                              'ftParts_8007487C (source body)',
                              'ftParts_80074ACC (source body)',
                              'ftCo_8009CF84 (source body, zero-loop branch)',
                              'ftPc_Init_OnLoad (source body)',
                              'ftPk_Init_OnLoadForPichu (source body)',
                              'it_8026B3F8 (source body, three calls)',
                              'ftData_80085E50 (source body, five calls)',
                              'lbAnim_8001E8F8 (source body, five calls)',
                              'ftColl_8007B320 (source body)',
                              'Camera_80029020', 'Camera_80029044',
                              'Camera_80028F5C',
                              'HSD_GObj_SetupProc (fighter procedures)',
                              'Fighter_Spawn (entered)',
                              'Fighter_NewSpawn_80068E40',
                              'Player_LoadPlayerCoords',
                              'Player_GetFacingDirection',
                              'ftCommon_800804EC', 'Player_GetDamage',
                              'ftCo_800C88A0', 'ftCo_800DEEA8',
                              'Fighter_UnkInitReset_80067C98 (completed)',
                              'ftCo_800D105C (source body)',
                              'ftPc_Init_LoadSpecialAttrs (source body)',
                              'ftPk_Init_LoadSpecialAttrs (source body)',
                              'ftCo_800C09B4', 'ftCommon_8007E2FC',
                              'ft_80088A50 (source state writes; audio outputs sunk)',
                              'ft_800890BC', 'ft_800892D4',
                              'ft_80081B38', 'mpColl_80041EE4',
                              'mpColl_SetECBSource_JObj', 'mpColl_SetLedgeSnap',
                              'ft_80081938', 'ft_80082A68',
                              'mpColl_800471F8', 'mpCollPrev', 'mpColl_LoadECB',
                              'mpColl_LoadECB_JObj', 'mpColl_80042384',
                              'mpColl_80043754', 'mpColl_80046904',
                              'mpColl_80045B74_LeftWall',
                              'mpColl_80044E10_RightWall',
                              'mpColl_80044AD8_Ceiling',
                              'mpColl_80044628_Floor',
                              'mpCheckLeftWall', 'mpCheckRightWall',
                              'mpCheckCeiling', 'mpCheckFloor',
                              'mpCollEnd', 'ftCommon_8007D5D4',
                              'Fighter_UnkApplyTransformation_8006C0F0',
                              'Fighter_UpdateModelScale',
                              'ftCommon_GetModelScale',
                              'ftCo_800BFFAC', 'ftCo_800C0074',
                              'ftCo_800C8438', 'ftCo_800C89A0',
                              'ft_800C0098', 'lb_80014498',
                              'ftCo_800C8FC4', 'Player_GetMoreFlagsBit0',
                              'ftColl_8007AFF8', 'lbColl_80008428',
                              'ftColl_8007B0C0', 'ftPc_Init_OnDeath',
                              'ftParts_80074A4C (four calls)',
                              'Player_GetCpuType', 'Player_GetCpuLevel',
                              'ftCo_800A101C', 'ftCo_800A0FB0',
                              'ftCo_800A1B38', 'grBigBlue_801EF844',
                              'grInishie1_801FCAAC', 'grCorneria_801E2D90',
                              'grVenom_80206D10',
                              'HSD_Randf (two calls)', 'ftCo_800B9704',
                              'efAsync_QueueClear (empty original branch)',
                              'ft_8007C17C', 'lbColl_80008440', 'ft_8007C224',
                              'ft_8007C630', 'Fighter_Spawn (completed)',
                              'Player_GetFlagsBit3', 'ftCommon_8007D92C',
                              'ftCo_Fall_Enter (entered)', 'ftLib_GetKind',
                              'ftCo_Fall_inline',
                              'Fighter_ChangeMotionState (entered)',
                              'ftParts_80074A8C',
                              'ftCo_8009E7B4 (original zero-dynamics branch)',
                              'ftData_80085CD8 (source cache/copy/parse body)',
                              'ftData_80086060 (Pichu no-shared-cache branch)',
                              'ftAnim_8006EBE8', 'ftAnim_8006FA58',
                              'ftAnim_8006FE08', 'ftAnim_8006F4C8',
                              'lbAnim_8001E6D8', 'HSD_FObjAlloc', 'HSD_AObjAlloc',
                              'ftAnim_8006E9B4', 'ftAnim_8006E7B8',
                              'ftAction_80073240', 'Command_Execute', 'Command_00',
                              'Fighter_ChangeMotionState (completed)',
                              'ftCommon_ClampAirDrift', 'ftCommon_ClampSelfVelX',
                              'ftCo_Fall_Enter (completed)',
                              'ftLib_DisableInput', 'Fighter_ResetInputData_80068854',
                              'Fighter_Create (completed)',
                              'Player_80031AD0 (completed)',
                              'fn_8016E124', 'fn_8016E2BC (completed)'],
        'typed_host_adaptation_executed': 'ft_800852B0: reset named global '
                                          'fighter/costume/count tables with '
                                          'source-derived 33-kind storage and assertions',
        'table_reset_selftest': {'command': str(reset_executable.resolve()),
                                 'result': reset_result.stdout.strip(),
                                 'all_reset_fields_poisoned_before_call': True},
        'plco_host_boundary': {
            'ftLoadCommonData_pointer_count': 23,
            'all_targets_asset_backed': True,
            'slot_0': 'fully converted ftCommonData, 0x818 bytes; scalar words '
                      'swapped and GXColor byte arrays preserved',
            'slots_1_to_22': 'remaining slots preserve source identity; typed '
                             'Pichu part-map slot 4 and verified reserved '
                             'part slot 5 are consumed by original setup',
            'corrupt_pointer_slot_rejected': True,
            'source': metadata['common_pointer_table'],
        },
        'plpc_host_boundary': {
            'archive_loader': 'lbArchive_80017040 typed host adapter for '
                              'PlPc.dat / ftDataPichu, invoked by original '
                              'ftData_8008572C',
            'gFtDataList_Pichu_written_by_archive_adapter': True,
            'root_pointer_count': 24,
            'relocated_pointer_slots_asset_backed': True,
            'typed_fields_prepared': ['x0 ftCo_DatAttrs', 'x40 itPickup',
                                      'x50 Vec2', 'xC 320 motion rows',
                                      'ext_attr ftPikachuAttributes',
                                      'x44 ftData_x44_t ECB/ledge descriptor',
                                      'x34 ftData_x34 thrown hitbox',
                                      'x38 two ftData_x38 collision points'],
            'typed_fields_consumed_in_this_probe': ['x0 ftCo_DatAttrs',
                                                    'x40 itPickup', 'x50 Vec2',
                                                    'xC motion rows 35/7/8/9/37',
                                                    'x30 hurtbox descriptor',
                                                    'ext_attr ftPikachuAttributes',
                                                    'x44 ECB/ledge descriptor',
                                                    'x34 thrown hitbox',
                                                    'x38 collision points',
                                                    'xC motion row 20 and x10 blend row 20'],
            'original_player_getters_match_player_slots': True,
            'original_attribute_copies_match_typed_PlPc': True,
            'opaque_fields': 'source-backed offsets retain archive identity; '
                             'their records are not dereferenced in this probe',
            'corrupt_pointer_slot_rejected': True,
            'corrupt_ground_friction_rejected': True,
            'source': metadata['character_archive_table'],
        },
        'motion_archive_binding': {
            'source': metadata['character_motion_archive'],
            'file_loader': 'source-selected PlPcAJ.dat; bounded host '
                           'lbFile_800168A0 returns packaged raw bytes',
            'original_ftData_80085B10_completed': True,
            'original_ftData_80085A14_completed': True,
            'fighter_x59C_x5A0': 'two distinct original 0x8000-byte '
                               'HSD_ObjAlloc results',
            'fighter_x58C': 320,
            'figatree_x14_repaired': 267,
            'zero_length_x14_remain_null': 53,
            'all_nonzero_offsets_within_archive': True,
            'corrupt_figatree_offset_rejected': True,
            'figatree_content_scope': 'raw AJ segments retained; Wait graphs '
                                      'and initial Fall graph are typed; five '
                                      'startup-duration graphs remain header-only',
        },
        'startup_motion_lookup': {
            'motion_ids_in_original_call_order': [35, 7, 8, 9, 37],
            'source_segments': startup_motions,
            'original_ftData_80085E50_calls': 5,
            'original_lbAnim_8001E8F8_calls': 5,
            'stored_fighter_durations': [30, 30, 30, 30, 7],
            'typed_host_boundary': '64-bit Fighter_WaitAnimData rows and '
                                   'FigaTree headers preserve source values; '
                                   'original lookup copies each real AJ '
                                   'segment into the fighter allocation',
            'scope_limit': 'startup duration reads only; FigaTree node and '
                           'track graphs remain raw and cannot yet run '
                           'general animation',
            'corrupt_figatree_frames_rejected': True,
        },
        'initial_hurtbox_binding': {
            'source': 'PlPc.dat ftDataPichu.x30',
            'descriptor_offset': hurtbox_offset,
            'records_offset': hurtbox_records_offset,
            'count': hurtbox_count,
            'records': hurtbox_records,
            'bone_index_semantics': 'direct live JObj traversal index in '
                                    'fp->parts, not PlCo semantic part ID',
            'original_ftColl_8007B320_executed': True,
            'all_14_live_bones_bound': True,
            'all_capsule_state_offset_scale_and_grab_fields_match': True,
            'source_zero_dynamics_x166C': True,
            'corrupt_bone_index_rejected': True,
        },
        'camera_subject_allocation': {
            'original_gmvs_Camera_Init_count': 70,
            'pool_preinit': 'typed 70-subject free list from Camera_Init '
                            'pool segment; full game_camera transform and '
                            'render initialization not executed',
            'original_Camera_80029020_80029044_80028F5C_executed': True,
            'source_first_subject_returned_and_stored_in_x890': True,
            'free_and_active_list_after_one_allocation':
                'free head slot 1; active head/tail slot 0',
            'original_initialized_fields_checked':
                'state, zero positions/timer, extents and target extents',
            'invalid_69_subject_pool_rejected': True,
            'shadow_output_sink': 'lbShadow_8000ED54 render allocation and '
                                  'camera configuration omitted; source '
                                  'fighter-owned flags reset and shadow '
                                  'pointer null, with x890 assignment checked',
            'scope_limit': 'camera subject is valid for later fighter camera '
                           'state; camera render/update and full '
                           'Camera_Init not yet supported',
        },
        'original_spawn_reset': {
            'player_transformed_indices': [0, 1],
            'pose_index_read': 0,
            'pose_source': 'original Player_80032768 stored GrTPc semantic '
                           'spawn in both player poses',
            'facing': 1,
            'facing_source': 'original fn_8016DEEC six-slot path; no other '
                             'active player yields +1',
            'source_horizontal_offset': 'ftCommon_800804EC multiplies '
                                        'original InitLoad x40=0 by '
                                        'source player model scale',
            'original_reset_completed': True,
            'current_and_previous_position': spawn,
            'spawn_number': 1,
            'damage_matches_original_Player_GetDamage': True,
            'shield_matches_real_PlCo_startShieldHealth': True,
            'key_reset_fields_checked': 'facing copy, scale y=x, frame speed, '
                                       'pos delta, item/command/fall flags, '
                                       'walljump input timer and startup flag',
            'fault_injected_pose_index_4_rejected_before_original_array_read': True,
        },
        'spawn_attribute_modifiers': {
            'original_ftCo_800D105C_completed': True,
            'source_callback_table': 'ftdata.c ftKindCalcIndiviParamTable '
                                     'row 23 = ftPc_Init_LoadSpecialAttrs',
            'typed_table_scope': 'Pichu row only; other kinds unsupported',
            'nonnull_Pichu_dispatch_count': 1,
            'original_special_attribute_helpers_executed':
                ['ftPc_Init_LoadSpecialAttrs', 'ftPk_Init_LoadSpecialAttrs'],
            'copied_typed_records_checked': ['ftCo_DatAttrs 0x184',
                                            'itPickup', 'Vec2',
                                            'ftPikachuAttributes 0xf8'],
            'natural_startup_flags': {'scale_y': 1, 'bunny_item': None,
                                     'is_metal': False,
                                     'gravity_modifier_x2229_b1': False,
                                     'x2D0': None, 'x2222_b0': False},
            'unsupported_main_modifier_branches':
                'nonunit common-attribute scale, bunny item, metal, '
                'gravity modifier, x2D0 or x2222_b0 stop explicitly '
                'before their currently opaque data is used',
            'isolated_scale_2_callback_test': 'original callback copies all '
                                             '0xf8 bytes, scales only six '
                                             'height floats, and leaves '
                                             'scene fighter unchanged',
            'source_height_attributes': character_asset.read(ext_offset + 0xe0,
                                                             '6f'),
            'corrupt_height_NaN_rejected': True,
        },
        'post_attribute_resets': {
            'original_bury_reset': 'Gr_Kind_TPichu stored; timer 1 zero; '
                                  'natural default stage branch leaves timer 2',
            'original_velocity_reset_completed': True,
            'original_attack_ID_and_damage_state_resets_completed': True,
            'audio_output_boundary': 'source ft_80088A50 state writes run; '
                                     '14 exact stop-channel calls and two '
                                     'zero-handle releases are validated '
                                     'output sinks; no audio/RNG work ported',
            'scene_original_ECB_setup_executed': True,
        },
        'scene_ECB_setup': {
            'source': 'PlPc.dat ftDataPichu.x44 relocated descriptor',
            'descriptor_offset': ecb_offset,
            'source_bytes_hex': character_asset.span(ecb_offset, 28).hex(),
            'source_record_sha256': hashlib.sha256(
                character_asset.span(ecb_offset, 28)).hexdigest(),
            'bone_traversal_indices': list(ecb_record[:6]),
            'bone_index_semantics': 'direct live fp->parts traversal indices; '
                                    'not PlCo semantic part IDs',
            'unkC_and_ledge_snap_x_y_height': list(ecb_record[6:]),
            'typed_host_layout': 'six s16 fields and four float fields, '
                                 '28 bytes; no internal pointer relocations',
            'original_ft_80081B38_executed': True,
            'six_live_JObj_pointers_and_root_checked': True,
            'weight_matches_real_common_attributes': True,
            'source_scene_scale_y': 1,
            'original_source_extents_x128_x12C': [10, 10],
            'default_ECB_and_all_four_copies_checked': True,
            'initial_floor_wall_ceiling_indices': [-1, -1, -1, -1],
            'skip_ids_floor_normal_and_collision_flags_checked': True,
            'original_ft_80081938_rectangle_copy_checked': True,
            'bad_bone_46_NaN_and_negative_ledge_extent_rejected': True,
        },
        'spawn_floor_search': {
            'original_path': 'ft_80082A68 -> mpColl_800471F8 -> JObj ECB '
                             'load -> original substep and air collision '
                             'queries -> mpCollEnd',
            'source_search_y_offsets': [10, -10],
            'query_flags': 0,
            'real_GrTPc_geometry_used': True,
            'geometry_setup_limit': 'existing typed map pre-init, live '
                                    'frame-0 map animation/matrices and '
                                    'runtime collision arrays; full '
                                    'Stage_Init has not executed',
            'actual_query_hit': False,
            'actual_floor_index': -1,
            'actual_environment_flags': 0,
            'source_fighter_position_unchanged': spawn,
            'original_air_helper_executed': 'ftCommon_8007D5D4',
            'checked_air_state': {'ground_or_air': 'GA_Air',
                                  'jumps_used': 1, 'ecb_lock': 10,
                                  'ECB_locked': True},
            'unsupported_collision_branches': 'unexercised hit/squeeze/ledge '
                                              'dependencies retain explicit '
                                              'unresolved-service traps',
            'scope_limit': 'authentic spawn initialization search; Fall is '
                           'requested later, but no scene gameplay tick yet',
        },
        'spawn_camera_output_sink': {
            'source_call': 'ftCamera_80076064',
            'scope': 'GrTPc source spawn only; valid x890 subject and active '
                     'state retained; camera position/extents/facing outputs '
                     'omitted',
            'source_effect_audit': 'ftcamera.c call only writes CmSubject '
                                   'fields, with scale/zoom reads; no fighter '
                                   'state, allocation, scheduling or RNG '
                                   'writes; no subject references in '
                                   'grtpichu/grtpikachu/grtclink sources',
            'PlPc_x3C_and_stage_zoom_not_typed_or_read': True,
            'original_camera_call_executed': False,
        },
        'spawn_transformation_and_resets': {
            'original_transformation_and_model_scale_executed': True,
            'natural_scale_z': 1,
            'original_default_transformation_leaves_x44_matrix_unchanged': True,
            'root_scale': emitted_spawn['model_scale'],
            'root_scale_source': 'original ftCommon_GetModelScale: '
                                 'x34_scale.y * real co_attrs.model_scaling',
            'root_translation': emitted_spawn['position'],
            'actual_scaled_root_matrix_matches_SRT': True,
            'non_default_z_scale_branch': 'unsupported explicitly; no '
                                         'non-default matrix fidelity claim',
            'original_color_overlay_resets': 'three overlays: command/lookup '
                                            'pointers, priority and color '
                                            'flags cleared',
            'original_modifier_resets': 'natural no-metal/no-spycloak/'
                                        'no-player-modifier branches; state '
                                        'writes retained; other dependencies '
                                        'remain explicit traps',
            'original_hitboxes_disabled': 4,
            'original_hurtboxes_enabled_and_position_refresh_unlocked': 14,
            'infinite_source_model_scale_rejected': True,
        },
        'Pichu_spawn_OnDeath': {
            'source_mapping': 'ftData_OnDeath[23] = ftPc_Init_OnDeath',
            'original_callback_executed': True,
            'dispatch_count': emitted_spawn['OnDeath_calls'],
            'selected_costume': 0,
            'original_ftParts_80074A4C_calls': 4,
            'visibility_previous_indices': [0, -1, -1, -1],
            'visibility_current_indices': [-1, -1, -1, -1],
            'pending_visibility_update_flag': True,
            'display_calls_or_RNG_in_callback': False,
        },
        'spawn_CPU_initialization': {
            'original_ftCo_800A101C_completed': True,
            'CPU_kind_and_level_from_original_player_getters':
                [emitted_spawn['cpu_kind'], emitted_spawn['cpu_level']],
            'original_auxiliary_floor_ray_completed': True,
            'actual_ray_hit': emitted_spawn['cpu_floor_ray_hit'],
            'actual_ray_floor_index': emitted_spawn['cpu_floor_ray_index'],
            'actual_ray_position': emitted_spawn['cpu_floor_ray_position'],
            'ray_scope': 'CPU auxiliary floor target only; does not bind '
                         'fighter floor index or mark fighter grounded',
            'original_stage_floor_policies': 'BigBlue/Inishie1/Corneria/Venom '
                                            'source bodies take natural '
                                            'GrTPc false branches',
            'original_Randf_calls': 2,
            'exact_source_LCG_seed_progression': progression,
            'RNG_consumed_for_human_fighter': True,
            'original_random_timers_delay_command_reset_and_jump_height_checked': True,
            'original_effects_queue_clear': 'empty source branch completed; '
                                           'nonempty queue is unsupported',
        },
        'emitted_startup_state': emitted_spawn,
        'spawn_collision_descriptors': {
            'source': 'PlPc.dat ftDataPichu.x34/x38; relocated root pointers, '
                      'scalar records without internal relocations',
            'thrown_offset': thrown_offset,
            'thrown_record': thrown_record,
            'thrown_bytes': character_asset.span(thrown_offset, 8).hex(),
            'thrown_sha256': hashlib.sha256(character_asset.span(thrown_offset, 8)).hexdigest(),
            'collision_points_offset': points_offset,
            'collision_point_records': point_records,
            'collision_point_bytes': character_asset.span(points_offset, 40).hex(),
            'collision_point_sha256': hashlib.sha256(character_asset.span(points_offset, 40)).hexdigest(),
            'bone_semantics': 'direct live 46-part traversal indices',
            'original_thrown_init_reset_and_transform_completed': True,
            'original_two_collision_point_transforms_completed': True,
            'live_matrix_world_positions_and_original_zero_Z_checked': True,
            'current_previous_positions_equal': True,
            'bad_bones_negative_scales_extents_and_NaN_rejected': True,
        },
        'initial_action_selection': {
            'original_Fighter_Spawn_completed': True,
            'original_ftCommon_8007D92C_selected_Fall_for_GA_Air': True,
            'requested_action': 29,
            'selected_submotion': 20,
            'original_Fall_entry_post_transition_clamps_and_move_vars_executed': True,
            'transition_flags': 'Ft_MF_KeepFastFall',
            'motion_row_words': fall_values,
            'blend_bytes': fall_blend.hex(),
            'Fall_AJ_segment_sha256': hashlib.sha256(fall_segment).hexdigest(),
            'host_flag_conversion': 'exact BE 0x40000017 converted to host '
                                    'loop bit and FighterKind 23; other '
                                    'flag/blend branches fail explicitly',
            'original_zero_dynamics_body_completed': True,
            'original_transition_wrote_motion_and_anim_ids': True,
            'Fall_transition_completed': True,
            'action_callbacks_installed_from_original_MotionState_table': True,
            'action_callback_bodies_executed': False,
            'original_ftLib_DisableInput_and_ResetInput_completed': True,
            'original_Player_80031AD0_entity_assignment_and_state_2_observed': True,
            'original_six_slot_fn_8016E2BC_completed': True,
            'probe_return': 'success after bounded source scene/player/fighter '
                            'creation; separate component mode is not entered',
            'full_scene_gameplay_tick_completed': False,
        },
        'initial_Fall_graph': {
            'symbol': fall_symbol,
            'tree_offset': fall_tree,
            'nodes_offset': fall_nodes_offset,
            'node_counts': fall_nodes,
            'node_count': 46,
            'tracks_offset': fall_tracks_offset,
            'track_count': len(fall_tracks),
            'duration': 8,
            'source_tracks': fall_tracks,
            'typed_host_conversion': '20-byte BE FigaTree and 12-byte BE '
                                     'FigaTrack scalar/relocated pointer fields '
                                     'converted to native pointer widths; '
                                     'signed node bytes and encoded streams '
                                     'retained without swapping',
            'original_ftData_80085CD8_cache_branch': 'cache miss; original '
                                                   'memcpy to x59C, typed '
                                                   'HSD_ArchiveParse and '
                                                   'public lookup, x590/x5A4 '
                                                   'cache writes verified',
            'shared_cache_or_alternate_motion_branch': 'unsupported explicitly',
            'all_113_original_live_FObj_descriptors_match_typed_tracks': True,
            'AObj_source_loop_end_frame_and_rate_checked': True,
            'independent_node2_constant_translation_check': emitted_spawn['node2_translation'],
            'malformed_node_track_stream_and_flag_cases_rejected': True,
        },
        'initial_Fall_commands': {
            'source_offset': fall_command_offset,
            'raw_bytes': fall_command.hex(),
            'sha256': hashlib.sha256(fall_command).hexdigest(),
            'opcodes': [0],
            'typed_host_conversion': 'one 8-byte CmdUnion cell from real '
                                     '4-byte END word; other opcode rejected',
            'original_interpreter_executed_END': True,
            'command_pointer_after_execution': None,
            'command_timer_after_execution': emitted_spawn['command_timer'],
            'command_frame_count_after_execution': emitted_spawn['command_frame_count'],
            'malformed_command_rejected': True,
        },
        'fighter_parts_binding': {
            'source': metadata['common_part_map'],
            'typed_table': 'PlCo ftLoadCommonData slot 4, '
                           'Pichu row 23, 46 joints and 54 part IDs',
            'original_ftParts_80074E58_completed': True,
            'original_ftParts_GetBoneIndex_executed': True,
            'allocations': '140 native FighterBone records and '
                           '124 native HSD_DObj pointers',
            'required_part_to_joint': metadata['common_part_map'][
                'required_bones'],
            'required_indices_within_46_joint_costume_tree': True,
            'original_flags_checked': 'b3 on root and required bones; '
                                      'b4 on TransN and part 0x35; '
                                      'flagsC clear on all 46',
            'corrupt_required_part_rejected': True,
            'parts_joint_pointers_installed': True,
        },
        'live_parts_traversal': {
            'original_ftParts_SetupParts_completed': True,
            'original_ftParts_80074194_executed_for': 46,
            'bound_joint_count': 46,
            'all_joint_pointers_match_live_JObjs_and_source_ids': True,
            'all_tree_depths_and_JObj_derived_flags_checked': True,
            'typed_dobj_count': 0,
            'raw_costume_display_refs': metadata[
                'selected_costume_archive']['source_display_refs'],
            'display_omission': 'raw root DObj reference is omitted from '
                                'typed JObj tree; zero DObj count applies '
                                'only to this bounded host model',
            'display_source_scope': 'dobj_list.data reads in fighter code '
                                    'are Yoshi/Kirby branches; flags2_b6 '
                                    'feeds ftmetal; no fighter read of '
                                    'dobj_list.count found',
            'non_null_material_branch': 'explicit unsupported trap in '
                                        'source-extracted helper; never '
                                        'reached by typed costume tree',
            'corrupt_raw_display_reference_rejected': True,
        },
        'action_table_binding': {
            'common': 'full original ftData_MotionStateList initializer '
                      'from ftmotionstates.c',
            'character': 'full original ftPc_Init_MotionStateTable initializer '
                         'from ftpichu.c',
            'kind_mapping': 'source-checked Pichu entry in '
                            'ftData_CharacterStateTables',
            'common_wait_entry_14_anim_id': 2,
            'callback_invoked_in_this_probe': False,
            'unimplemented_callbacks': 'linked explicit failure traps; '
                                       'not reached during initialization',
            'fighter_fields_asserted': ['x2CC', 'x2D0', 'x18', 'x1C', 'x20',
                                        'x24', 'x28', 'activity_timer.trigger',
                                        'x594_s32', 'x21FC_flag.byte',
                                        'no_normal_motion'],
            'ftData_xC_x10': 'real relocated PlPc addresses retained as '
                             'opaque pointers; no endian-dependent '
                             'record dereference yet',
        },
        'selected_costume_load': {
            'costume_id': 0,
            'original_ftData_80085820_completed': True,
            'archive_request': 'PlPcNr.dat with two public outputs',
            'joint_symbol_output': 'typed 46-joint HSD_Joint descriptor tree',
            'matanim_symbol_output': 'typed source-backed 46-node '
                                      'HSD_MatAnimJoint topology',
            'costume_storage': 'original '
                               'CostumeListsForeachCharacter[Pichu][0] '
                               'joint, x4, archive fields populated',
            'original_HSD_JObjLoadJoint_executed': True,
            'runtime_JObj_count_checked': 46,
            'runtime_JObj_flags_rotation_scale_translation_topology_checked': True,
            'root_ftJObj_class_and_make_pmtx_checked': True,
            'original_ftParts_80073758_and_hsdChangeClass_executed': True,
            'original_HSD_GObjObject_80390A70_executed': True,
            'translated_joint_index': 2,
            'translated_joint_source_y': 4.599577903747559,
            'translated_joint_matrix_checked': True,
            'make_pmtx_exercised_with_identity_z_scale': True,
            'pre_Fighter_80068E64_host_scale_z': 0.0,
            'position_matrix_regular_branch': 'source-faithful '
                                              'MTXConcat; billboard branch '
                                              'fails explicitly',
            'source_joint_flags_topology_SRT_checked': True,
            'corrupt_source_transform_rejected': True,
            'PObj_class_sink': 'both default-class setters omit display '
                               'class selection; all typed costume DObj '
                               'references are absent',
            'source': metadata['selected_costume_archive'],
        },
        'animation_and_metal_setup': {
            'original_ftAnim_80070308_completed': True,
            'typed_material_animation_joints': 46,
            'material_animation_root_payload': 'PlPcNr offset 0x1c330; '
                                               'DObj is absent in typed tree',
            'joint_AObjs_after_request': 0,
            'joint_SRT_effect': 'none; original initializer passes NULL '
                                'JObj animation',
            'texture_count_and_costume_indices': [2, 2, 4],
            'texture_sink': 'ftAnim_80070200 count/index writes preserved; '
                            'DObj TObj enumeration and rate writes omitted '
                            'because typed display tree is absent',
            'original_ftCo_800C884C_completed': True,
            'original_ft_800C85B8_executed': False,
            'metal_allocation': 'original HSD_ObjAlloc, 32 native '
                                'HSD_DObj pointer slots',
            'metal_source_root': 'PlPc offset 0x37b30; 46 joint '
                                 'descriptors, one root DObj ref 0x2a860',
            'metal_ID_aliases_registered': 46,
            'metal_first_loop_host_adaptation': 'registers source PlPc '
                                                'descriptor keys with original '
                                                'HSD_IDInsertToTable; checks '
                                                'each live part mapping',
            'metal_display_sink': 'second ft_800C85B8 loop loads overlay '
                                  'DObjs/MObjs and writes display flags; '
                                  'omitted with x203C.count=0',
            'source_scope': 'Pichu fighter code does not read x203C or '
                            'flags2_b5; flags2_b6 is display setup; '
                            'Kirby display code reads x203C',
            'original_Fighter_80068E64_completed': True,
            'actual_startup_scale_z': 1.0,
            'RNG_and_scheduler_effect': 'none in either original initializer',
            'corrupt_matanim_and_metal_trees_rejected': True,
        },
        'visibility_setup': {
            'source': 'PlPc ftData.x8 visibility table at 0x7568',
            'source_models': 4,
            'source_costume_rows': 4,
            'typed_pointer_slots': 16,
            'shared_source_lookup_0x7548_preserved': True,
            'costume_0_source_lookup_offsets': [0x72f0, 0x732c,
                                                0x7548, None],
            'null_and_fallback_logic': 'original ftParts_8007487C executes '
                                       'source costume-0 rows; typed null '
                                       'slots and other costume rows are '
                                       'retained but fallback is unexercised',
            'original_ftParts_800749CC_completed': True,
            'original_ftParts_8007487C_completed': True,
            'original_ftParts_80074ACC_completed': True,
            'DObj_flag_sink': 'typed lookup groups and indices validated; '
                              'display flag writes omitted for absent DObjs; '
                              'cleared state transitions preserved',
            'fighter_model_num': 4,
            'fighter_model_previous_and_index': 'first four prev=-1, idx=-1',
            'fighter_cleared_bits': [False, False, False, True, True],
            'fighter_visibility_dirty_flag': False,
            'corrupt_lookup_pointer_rejected': True,
        },
        'dynamics_setup': {
            'source': 'relocated ftDataPichu.x2C at PlPc offset 0x26c0',
            'source_record_bytes': '00' * 20,
            'source_dynamicsNum': 0,
            'source_nested_pointer_slots': 'all zero and nonrelocated',
            'typed_host_ftDynamics': 'zero count, null nested tables; '
                                     'no substitute or forced count',
            'original_ftCo_8009CF84_completed': True,
            'dynamic_helpers_called': 0,
            'live_46_part_flags_and_joint_SRT_unchanged': True,
            'corrupt_record_rejected': True,
        },
        'post_dynamics_boundaries': {
            'lighting_sink': 'ftCo_8009F578 only creates one local LObj '
                             'and stores x588; all source x588 consumers '
                             'are lighting/teardown, with no RNG or '
                             'scheduler effect',
            'Pichu_OnLoad_source_mapping': 'ftData_OnLoad[23] = '
                                            'ftPc_Init_OnLoad in ftdata.c',
            'Pichu_OnLoad_host_mapping': 'checked adapter calls original '
                                          'source body; prior zero-filled '
                                          'scene table silently skipped '
                                          'gameplay walljump/attributes/'
                                          'item setup',
            'other_callback_table_audit': 'ftdata.c row 23 OnDeath is '
                                          'ftPc_Init_OnDeath and dispatches '
                                          'the checked original callback; '
                                          'OnAbsorb and OnUserDataRemove '
                                          'row 23 are source-null',
        },
        'Pichu_OnLoad': {
            'original_ftPc_Init_OnLoad_completed': True,
            'original_ftPk_Init_OnLoadForPichu_completed': True,
            'PUSH_ATTRS': 'all 0xf8 PlPc ext-attribute bytes converted '
                          'to native scalar words, copied by original '
                          'macro into original 0x424-byte fighter backup',
            'source_ext_attr_offset': ext_offset,
            'source_ext_attr_sha256': hashlib.sha256(
                character_asset.span(ext_offset, 0xf8)).hexdigest(),
            'source_article_table_offset': articles_offset,
            'source_article_offsets': article_offsets,
            'walljump_capability_set': True,
            'dat_attrs_backup_and_redirect_verified': True,
            'source_article_kinds': [82, 91, 92],
            'original_it_8026B3F8_calls': 3,
            'registered_article_identity_checked': True,
            'ItCo_source': 'ItCo.usd itPublicData.x8 registry; Pichu '
                           'target slots 39, 48, 49 are source-null',
            'ItCo_sha256': hashlib.sha256(
                item_common_path.read_bytes()).hexdigest(),
            'host_item_registry_scope': '50 native Article pointers; '
                                        'only three Pichu slots are '
                                        'verified/registered; other '
                                        'item startup remains pending',
            'corrupt_ext_kind_and_article_pointer_rejected': True,
        },
        'effect_bank_host_sink': 'efAsync_LoadSync(7) validated after '
                                 'source-derived ftData_UnkBytePerCharacter; '
                                 'original effect loader only installs '
                                 'particle data, with no gameplay, timing, '
                                 'scheduler, or RNG writes',
        'output_only_init_boundary': 'lighting GObj classifier 12, plink 3, '
                                     'proc priority 1 retained; callback and '
                                     'MObj/material writes omitted',
        'source_backed_host_setup': 'Target Test rule values from gm_801B6428; '
                                    'feedback-only rumble setup omitted',
        'stage_spawn_lookup': {
            'semantic_pair': [6, 0],
            'live_JObj_ancestor_offsets_root_to_leaf': metadata[
                'target_stage']['spawn_chain_root_to_leaf'],
            'host_preinit_binding': 'stage_info.x280[0] assigned from live '
                                    'typed JObj; Ground_801C34AC not executed',
            'resolved_world_position': spawn,
            'original_Stage_and_Ground_lookup_executed': True,
            'original_Player_80032768_copied_spawn_twice': True,
            'corrupt_JObj_translation_rejected': True,
            'reference_first_sample_position': reference_position,
            'reference_first_sample_action': 29,
            'reference_note': 'retained R21 sample is after one -0.11 fall '
                              'step; its y is not the spawn y',
            'reference_sha256': hashlib.sha256(reference.read_bytes()).hexdigest(),
        },
        'first_unsupported_service': None,
        'bounded_probe_complete': True,
        'next_gameplay_slice': 'original remaining scene/stage initialization '
                               'and registered fighter scheduler with Fall '
                               'callback bodies; no scene gameplay frame '
                               'has executed in this probe',
        'Fighter_Create_entered': True,
        'Fighter_Create_completed': True,
        'original_stage_initialization_executed': False,
        'component_stage_geometry_initialized': True,
        'spawn_resolved': True,
        'spawn_position_written_by_original_reset': True,
        'initial_action_and_floor_known_from_this_probe': True,
        'initial_action_position_floor_known_from_this_probe': True,
        'initial_action_request_position_and_spawn_floor_observed': True,
        'reference_initial_action': 'retained R21 evidence reports Fall (29), '
                                    'matching source startup action and '
                                    'native frame-0 pose; first gameplay frame '
                                    'has not executed',
        'scene_link_unresolved_symbols': len(build_report['scene_unresolved_symbols']),
        'package_sha256': metadata['package_sha256'],
        'target_stage': metadata['target_stage'],
        'command': ' '.join(command[0:1] + ['PACKAGE'] + command[2:]),
        'exit_code': result.returncode,
        'stderr': result.stderr.strip(),
        'source_sha256': {source: hashlib.sha256((root / source).read_bytes()).hexdigest()
                          for source in sources},
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
