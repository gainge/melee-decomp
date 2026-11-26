"""Bounded typed Target Test stage spawn and collision geometry."""
import hashlib
import math
from pathlib import Path
import struct

from prepare_assets import Archive
from definitions import COURSES
from virtual_stage import map_object

FOOTER = b'BTTSTG4\0'
SPAWN_FOOTER = b'BTTSPN1\0'
COURSE_FOOTER = b'BTTCOR1\0'
JOBJ_CLASSICAL_SCALE = 1 << 3


def convert_stage(root: Path, course='pichu-targets', *, integrated=False, virtual=None):
    """The course's stage package. With `virtual` (virtual_stage.Geometry) the
    geometry block carries that synthetic map instead of the course's own and a
    BTTVST2 trailer carries the map object replacing the course's (its joint
    tree, animation, target and flipper semantics and collision bindings), the
    hit records its lines answer and the positions object 0's spawn, camera and
    blast-zone joints must take; the course archive stays the host for
    everything else (object 0, the seven-joint object, the Mato article, the
    ground parameters, its stage callbacks). A virtual stage is training data
    only, never evidence."""
    if virtual is not None and not integrated:
        raise ValueError('virtual stages need the integrated course path')
    definition = COURSES[course]
    path = root / definition.archive
    data = path.read_bytes()
    archive = Archive(data)
    map_head = archive.public('map_head')
    mappings, mapping_count, objects, object_count = archive.read(map_head, 'IiIi')
    if (mapping_count != 2 or object_count != 3 or
            archive.pointer(map_head) != mappings or
            archive.pointer(map_head + 8) != objects):
        raise ValueError('unsupported course stage map head')
    root_offset = archive.pointer(objects)
    mapping = None
    for index in range(mapping_count):
        slot = mappings + 12 * index
        mapped_root = archive.pointer(slot)
        pairs = archive.pointer(slot + 4)
        count, = archive.read(slot + 8, 'i')
        if mapped_root == root_offset:
            mapping = [archive.read(pairs + 4 * i, '2h') for i in range(count)]
    if mapping is None or sum(semantic == 0 for _, semantic in mapping) != 1 or any(
            semantic in (1, 2, 3) for _, semantic in mapping):
        raise ValueError('unsupported course stage spawn mapping')

    # Ground_801C34AC traverses the loaded JObj tree in preorder. The
    # original Ground_801C2D24 then asks lb_8000B1CC for world position.
    # Under ancestors with identity rotation and unit scale, a joint's world
    # origin is exactly the sum of the chain's descriptor translations.
    # JOBJ_CLASSICAL_SCALE (GrTDr.dat) only selects whether HSD_JObjMakeMatrix
    # accumulates parent scale, which is unit along such a chain.
    rows = []
    def visit(offset, parent):
        if not offset:
            return
        if len(rows) >= 256 or any(row['offset'] == offset for row in rows):
            raise ValueError('cyclic or excessive stage joint tree')
        index = len(rows)
        class_name, flags = archive.read(offset, 'II')
        child = archive.pointer(offset + 8) if offset + 8 in archive.relocations else 0
        sibling = archive.pointer(offset + 12) if offset + 12 in archive.relocations else 0
        srt = archive.read(offset + 20, '9f')
        if class_name or not all(math.isfinite(value) for value in srt):
            raise ValueError('unsupported stage joint descriptor')
        rows.append({'offset': offset, 'parent': parent, 'flags': flags, 'srt': srt})
        visit(child, index)
        visit(sibling, parent)
    visit(root_offset, None)
    def world_position(semantic):
        indices = [index for index, slot in mapping if slot == semantic]
        if len(indices) != 1 or indices[0] >= len(rows):
            raise ValueError(f'missing or duplicate stage semantic slot {semantic}')
        position = [0.0, 0.0, 0.0]
        cursor = indices[0]
        chain = []
        while cursor is not None:
            row = rows[cursor]
            srt = row['srt']
            # The semantic joint's own rotation and scale apply after its
            # translation, so they leave its origin in place (GrTPe.dat's
            # spawn joint has scale 10); its ancestors' do not.
            own = cursor == indices[0]
            if (row['flags'] & ~JOBJ_CLASSICAL_SCALE or
                    (not own and (srt[:3] != (0.0, 0.0, 0.0) or srt[3:6] != (1.0, 1.0, 1.0)))):
                raise ValueError('stage semantic joint needs nonidentity world transform')
            position = [sum(pair) for pair in zip(position, srt[6:9])]
            chain.append(row['offset'])
            cursor = row['parent']
        return indices[0], position, chain
    spawn_index, spawn, chain = world_position(0)
    semantic_positions = {slot: world_position(slot)[1]
                          for slot in (148, 149, 150, 151, 152)}

    collision = archive.public('coll_data')
    vertices = archive.pointer(collision)
    vertex_count, = archive.read(collision + 4, 'i')
    lines = archive.pointer(collision + 8)
    line_count, = archive.read(collision + 12, 'i')
    joints = archive.pointer(collision + 36)
    joint_count, = archive.read(collision + 40, 'i')
    if (not 0 < vertex_count <= 4096 or not 0 < line_count <= 4096 or
            not 0 < joint_count <= 256):
        raise ValueError('course collision geometry counts changed')
    global_ranges = archive.read(collision + 16, '10h')
    floor_start, floor_count = global_ranges[:2]
    if floor_start < 0 or floor_count < 0 or floor_start + floor_count > line_count:
        raise ValueError('course floor range changed')
    if any(start < 0 or count < 0 or start + count > line_count
           for start, count in zip(global_ranges[::2], global_ranges[1::2])):
        raise ValueError('invalid stage global line range')
    if virtual is not None:
        # The whole geometry block, then the map-object trailer; the host's
        # camera and blast-zone points stand unless the stage overrides them.
        map_id, _ = map_object(archive)
        payload = bytearray(b'BTTSTG5\0' + virtual.geometry_block(semantic_positions) + virtual.trailer(map_id))
        vertex_count, line_count, joint_count = virtual.counts()
        floor_flags = virtual.floor_flags()
    else:
        payload = bytearray((b'BTTSTG5\0' if integrated else FOOTER) + struct.pack('<III3f', vertex_count,
                            line_count, joint_count, *spawn))
        for slot in (148, 149, 150, 151, 152):
            payload += struct.pack('<3f', *semantic_positions[slot])
        payload += struct.pack('<10h', *global_ranges)
        vertex_values = []
        for index in range(vertex_count):
            values = archive.read(vertices + 8 * index, '2f')
            if not all(math.isfinite(value) for value in values):
                raise ValueError('nonfinite collision vertex')
            payload += struct.pack('<2f', *values)
            vertex_values.append(values)
        floor_flags = []
        for index in range(line_count):
            values = archive.read(lines + 16 * index, '2H4h2H')
            if values[0] >= vertex_count or values[1] >= vertex_count or any(
                    link < -1 or link >= line_count for link in values[2:6]):
                raise ValueError('invalid collision line reference')
            # An integrated course runs the original mpLibLoad, which prunes
            # zero-length lines (mpPruneEmptyLines; GrTZd.dat has them); the
            # legacy stage runtime builds its lines without it.
            if not integrated and vertex_values[values[0]] == vertex_values[values[1]]:
                raise ValueError('stage line requires mpPruneEmptyLines')
            if index < floor_count:
                floor_flags.append(values[7])
            payload += struct.pack('<2H4h2H', *values)
        for index in range(joint_count):
            values = archive.read(joints + 40 * index, '10h4f2h')
            if not all(math.isfinite(value) for value in values[10:14]):
                raise ValueError('nonfinite collision joint bounds')
            for group in range(5):
                start, count = values[2 * group:2 * group + 2]
                if count < 0 or (count and (start < 0 or start + count > line_count)):
                    raise ValueError('collision joint line range outside geometry')
            start, count = values[14:16]
            if count < 0 or (count and (start < 0 or start + count > vertex_count)):
                raise ValueError('collision joint vertex range outside geometry')
            payload += struct.pack('<10h4f2h', *values)
    if not integrated:
        moving_slot = objects + 52 * 2
        bindings = archive.pointer(moving_slot + 32)
        binding_count, = archive.read(moving_slot + 36, 'i')
        moving_bindings = [archive.read(bindings + 6 * i, '3h')
                           for i in range(binding_count)]
        if moving_bindings != [(i, -1, i + 1) for i in range(10)]:
            raise ValueError('moving collision joint binding changed')
        payload += struct.pack('<I', binding_count)
        for binding in moving_bindings:
            payload += struct.pack('<3h', *binding)

        # Map object 2 owns the moving collision joints. Keep its complete joint
        # hierarchy and animation set 0 so initial collision vertices can use the
        # same pose that Ground_InitMapCollAndAnim starts from frame zero.
        moving_root = archive.pointer(moving_slot)
        animation_table = archive.pointer(moving_slot + 4)
        animation_root = archive.pointer(animation_table)
        animation_flag = archive.span(archive.pointer(moving_slot + 40), 1)[0]
        if animation_flag != 1:
            raise ValueError('moving stage animation loop flag changed')
        def pointer_or_zero(slot):
            return archive.pointer(slot) if slot in archive.relocations else 0
        def tree(root_offset, stride, child_slot, next_slot):
            offsets = []
            seen = set()
            def visit(offset):
                if not offset:
                    return 0xffffffff
                if offset in seen or len(offsets) >= 64:
                    raise ValueError('cyclic or excessive moving stage tree')
                seen.add(offset)
                index = len(offsets)
                offsets.append(None)
                child = visit(pointer_or_zero(offset + child_slot))
                sibling = visit(pointer_or_zero(offset + next_slot))
                offsets[index] = (offset, child, sibling)
                return index
            visit(root_offset)
            return offsets
        model_rows = tree(moving_root, 64, 8, 12)
        anim_rows = tree(animation_root, 20, 0, 4)
        if len(model_rows) != 21 or len(anim_rows) != len(model_rows) or any(
                model_rows[i][1:] != anim_rows[i][1:]
                for i in range(len(model_rows))):
            raise ValueError('moving stage joint/animation topology changed')
        payload += struct.pack('<I', len(model_rows))
        display_omitted = 0
        for offset, child, sibling in model_rows:
            class_name, flags = archive.read(offset, 'II')
            srt = archive.read(offset + 20, '9f')
            if (class_name or pointer_or_zero(offset + 56) or
                    pointer_or_zero(offset + 60) or
                    not all(math.isfinite(value) for value in srt) or
                    any(value == 0 for value in srt[3:6]) or
                    flags & (0x1000 | 0x4000 | 0x8000 | 0x20000 |
                             0x800000 | 0x1000000 | 0x2000000)):
                raise ValueError('unsupported moving stage JObj descriptor')
            display_omitted += bool(pointer_or_zero(offset + 16))
            payload += struct.pack('<III9f', flags, child, sibling, *srt)
        payload += struct.pack('<II', animation_flag, len(anim_rows))
        track_count = 0
        track_bytes = 0
        for offset, child, sibling in anim_rows:
            anim_flags, = archive.read(offset + 16, 'I')
            aobj = pointer_or_zero(offset + 8)
            robj = pointer_or_zero(offset + 12)
            if anim_flags or robj:
                raise ValueError('unsupported moving stage animation joint flags')
            tracks = []
            if aobj:
                aobj_flags, end_frame, _, obj_id = archive.read(aobj, 'IfII')
                fobj = pointer_or_zero(aobj + 8)
                if (aobj_flags or obj_id or end_frame != 799.0 or not fobj):
                    raise ValueError('unsupported moving stage AObj')
                while fobj:
                    if len(tracks) >= 8:
                        raise ValueError('excessive moving stage animation tracks')
                    length, start_frame = archive.read(fobj + 4, 'If')
                    channel, frac_value, frac_slope, dummy = archive.read(
                        fobj + 12, '4B')
                    stream = archive.span(archive.pointer(fobj + 16), length)
                    if (not 0 < length <= 512 or not math.isfinite(start_frame) or
                            dummy or channel not in (3, 5, 6, 7)):
                        raise ValueError('unsupported moving stage FObj')
                    tracks.append((channel, frac_value, frac_slope,
                                   length, start_frame, stream))
                    fobj = pointer_or_zero(fobj)
            else:
                aobj_flags = 0
                end_frame = 0.0
            payload += struct.pack('<IIIIIf', child, sibling, anim_flags,
                                   aobj_flags, len(tracks), end_frame)
            for channel, frac_value, frac_slope, length, start_frame, stream in tracks:
                payload += struct.pack('<IIIIf', channel, frac_value, frac_slope,
                                       length, start_frame) + stream
                track_count += 1
                track_bytes += length
    if len(chain) != 2:
        raise ValueError('course spawn ancestor chain changed')
    payload += SPAWN_FOOTER + struct.pack('<III', map_head, spawn_index,
                                           len(chain))
    for offset in reversed(chain):  # root, then semantic spawn child
        row = next(row for row in rows if row['offset'] == offset)
        payload += struct.pack('<II9f', offset, row['flags'], *row['srt'])
    # Preserve archive bytes/relocations for bounded host typing of all three
    # map models, semantic target bindings, animations and stage item identity.
    body_size, = struct.unpack_from('>I', data, 4)
    body = data[32:32 + body_size]
    relocations = sorted(archive.relocations)
    symbols = {entry['name'] for entry in archive.info['public_symbols']}
    has_particles = integrated and {'map_ptcl', 'map_texg'} <= symbols
    course_footer = (b'BTTCOR3\0' if has_particles else b'BTTCOR2\0') if integrated else COURSE_FOOTER
    payload += course_footer + struct.pack('<5I', map_head, body_size,
        len(relocations), archive.public('grGroundParam'),
        archive.public('itemdata'))
    if integrated:
        payload += struct.pack('<2I', archive.public('ALDYakuAll'), archive.public('yakumono_param'))
    if has_particles:
        payload += struct.pack('<2I', archive.public('map_ptcl'), archive.public('map_texg'))
    payload += struct.pack('<' + 'I' * len(relocations), *relocations) + body
    item_path = root / 'ItCo.usd'
    item_bytes = item_path.read_bytes()
    item_archive = Archive(item_bytes)
    item_body_size, = struct.unpack_from('>I', item_bytes, 4)
    # The legacy package carries the common fields, public table and table
    # identities; integrated courses also convert course item Articles
    # (definitions.COMMON_ITEMS), whose models and animations lie throughout
    # the archive, so they carry the whole body.
    item_prefix_size = item_body_size if integrated else 48144
    item_relocs = sorted(slot for slot in item_archive.relocations
                        if slot < item_prefix_size)
    payload += b'BTTITC1\0' + struct.pack('<4I', item_body_size,
        item_prefix_size, len(item_relocs), item_archive.public('itPublicData'))
    payload += struct.pack('<'+'I'*len(item_relocs), *item_relocs)
    payload += item_bytes[32:32+item_prefix_size]
    toy_bytes=(root/'TyDatai.usd').read_bytes()
    player_bytes=(root/'PdPm.dat').read_bytes()
    toy_archive=Archive(toy_bytes);player_archive=Archive(player_bytes)
    if toy_archive.size!=19144 or toy_archive.relocations or player_archive.size!=392 or player_archive.relocations!={388} or player_archive.pointer(388)!=0:
        raise ValueError('unsupported source Toy metadata/player common records')
    toy_symbols={'tyInitModelTbl':0,'tyInitModelDTbl':10584,
                 'tyModelSortTbl':10816,'tyExpDifferentTbl':10804,
                 'tyNoGetUsTbl':10800,'tyDisplayModelTbl':14344,
                 'tyDisplayModelUsTbl':19064}
    if any(toy_archive.public(name)!=offset for name,offset in toy_symbols.items()) or player_archive.public('plLoadCommonData')!=388:
        raise ValueError('unsupported startup auxiliary public root')
    payload += b'BTTINI1\0'+struct.pack('<2I',toy_archive.size,player_archive.size)
    payload += toy_bytes[32:32+toy_archive.size]+player_bytes[32:32+player_archive.size]
    metadata = {
        'item_common_asset': item_path.name,
        'startup_aux_assets':{name:hashlib.sha256(data).hexdigest() for name,data in [('TyDatai.usd',toy_bytes),('PdPm.dat',player_bytes)]},
        'item_common_asset_sha256': hashlib.sha256(item_bytes).hexdigest(),
        'item_common_prefix_bytes': item_prefix_size,
        'item_common_prefix_sha256': hashlib.sha256(item_bytes[32:32+item_prefix_size]).hexdigest(),
        'course': course, 'integrated_geometry_only': integrated,
        'virtual_stage': None if virtual is None else virtual.describe(),
        'asset': path.name, 'asset_sha256': hashlib.sha256(data).hexdigest(),
        'map_head_offset': map_head, 'map_object_zero_root': root_offset,
        'spawn_semantic_slot': 0, 'spawn_traversal_index': spawn_index,
        'spawn_joint_offset': rows[spawn_index]['offset'],
        'spawn_ancestor_offsets': chain, 'spawn_world_position': spawn,
        'spawn_chain_root_to_leaf': list(reversed(chain)),
        'camera_and_death_semantic_positions': semantic_positions,
        'collision_root_offset': collision,
        'collision_counts': {'vertices': vertex_count, 'lines': line_count,
                             'joints': joint_count, 'floor_lines': floor_count},
        'floor_material_flags': floor_flags,
        'moving_map': None if integrated else {'map_id': 2, 'joint_root_offset': moving_root,
                       'animation_root_offset': animation_root,
                       'collision_bindings': moving_bindings,
                       'joints': len(model_rows), 'tracks': track_count,
                       'track_bytes': track_bytes,
                       'display_references_omitted': display_omitted,
                       'animation_set': 0, 'animation_end_frame': 799.0,
                       'animation_loop_flag': animation_flag},
        'course_archive_body_sha256': hashlib.sha256(body).hexdigest(),
        'course_archive_body_bytes': body_size,
        'course_relocations': len(relocations),
        'typed_segment_sha256': hashlib.sha256(payload).hexdigest(),
    }
    return bytes(payload), metadata
