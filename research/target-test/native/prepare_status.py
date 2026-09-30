"""Retain IfAll startup JObj animation timing; display descriptors stay absent."""
import hashlib
import math
import struct
from prepare_assets import Archive


def convert_status(root, failure=False):
    data = (root / 'IfAll.usd').read_bytes()
    archive = Archive(data)
    public = archive.public('ScInfCnt_scene_models')
    if public != 725668:
        raise ValueError('unsupported startup status public root')
    def ptr(slot):
        value, = archive.read(slot, 'I')
        if slot in archive.relocations:
            return archive.pointer(slot)
        if value:
            raise ValueError('unrelocated status pointer')
        return None
    def tree(offset, child, sibling):
        rows, seen = [], set()
        def visit(offset):
            if offset is None:
                return 0xffffffff
            if offset in seen or len(rows) >= 16:
                raise ValueError('cyclic or excessive status tree')
            seen.add(offset)
            index = len(rows)
            rows.append(None)
            c, n = visit(ptr(offset + child)), visit(ptr(offset + sibling))
            rows[index] = (offset, c, n)
            return index
        visit(offset)
        return rows
    entries = [(3, 4, 85.), (4, 2, 40.)]
    if failure:
        entries.append((6, 3, 45.))
    payload = bytearray(b'BTTSTA1\0' + struct.pack('<I', len(entries)))
    evidence = []
    for index, expected_count, expected_end in entries:
        descriptor = ptr(public + 4 * index)
        model = tree(ptr(descriptor), 8, 12)
        anim_table = ptr(descriptor + 4)
        anim = tree(ptr(anim_table), 0, 4)
        if index == 6 and (descriptor != 625684 or anim_table != 625668 or
                [row[0] for row in model] != [561384, 561448, 561512] or
                [row[0] for row in anim] != [625380, 625400, 625420]):
            raise ValueError('failure status graph identity changed')
        if len(model) != expected_count or len(anim) != expected_count or any(
                m[1:] != a[1:] for m, a in zip(model, anim)):
            raise ValueError('startup status model/animation topology mismatch')
        payload += struct.pack('<II', index, len(model))
        omitted = 0
        for offset, child, next_ in model:
            name, flags = archive.read(offset, 'II')
            srt = archive.read(offset + 20, '9f')
            if name or ptr(offset + 56) is not None or ptr(offset + 60) is not None or flags & (0x1000 | 0x4000) or not all(math.isfinite(x) for x in srt) or any(x == 0 for x in srt[3:6]):
                raise ValueError('unsupported startup status JObj descriptor')
            omitted += ptr(offset + 16) is not None
            payload += struct.pack('<III9f', flags, child, next_, *srt)
        count = 0
        for offset, child, next_ in anim:
            flags, = archive.read(offset + 16, 'I')
            if flags != 1 or ptr(offset + 12) is not None:
                raise ValueError('unsupported startup status animation flags/RObj')
            a = ptr(offset + 8)
            tracks = []
            a_flags, end = 0, 0.
            if a is not None:
                a_flags, end, _, objid = archive.read(a, 'IfII')
                if a_flags or end != expected_end or objid:
                    raise ValueError('unsupported startup status AObj')
                f, seen = ptr(a + 8), set()
                while f is not None:
                    if f in seen or len(tracks) >= 16:
                        raise ValueError('cyclic or excessive status tracks')
                    seen.add(f)
                    length, start = archive.read(f + 4, 'If')
                    channel, value, slope, dummy = archive.read(f + 12, '4B')
                    if index == 6 and (f, channel, length) not in (
                            (625272, 5, 5), (625292, 6, 31), (625344, 5, 13)):
                        raise ValueError('failure status timing track identity changed')
                    if not 0 < length <= 4096 or not math.isfinite(start) or start < 0 or dummy or not 1 <= channel <= 10:
                        raise ValueError('unsupported startup status FObj')
                    stream = archive.span(ptr(f + 16), length)
                    tracks.append((channel, value, slope, length, start, stream))
                    f = ptr(f)
            payload += struct.pack('<IIIIIf', child, next_, flags, a_flags, len(tracks), end)
            for channel, value, slope, length, start, stream in tracks:
                payload += struct.pack('<IIIIf', channel, value, slope, length, start) + stream
            count += len(tracks)
        if count != (1 if index == 3 else 3):
            raise ValueError('startup status timing track count changed')
        evidence.append({'entry': index, 'descriptor': descriptor, 'joints': len(model), 'tracks': count, 'end_frame': expected_end, 'display_references_omitted': omitted})
    return bytes(payload), {'asset': 'IfAll.usd', 'sha256': hashlib.sha256(data).hexdigest(), 'public': public, 'models': evidence, 'package_sha256': hashlib.sha256(payload).hexdigest()}
