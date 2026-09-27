"""Bounded Pichu map slices from the original PlCo.dat relocation graph."""
import hashlib

from audit_gdb_inputs import BASE, require
from inspect_fighter_data import Archive

ASSET = BASE/'local/extracted/files/PlCo.dat'
ASSET_SHA256 = '63841336337eb5a7366b06ccc60ea4bd37c3604ab56e19939d78b9aa9cdd234c'


def decode(data):
    archive = Archive(data)
    root = archive.public('ftLoadCommonData')
    table = archive.pointer(root+16)
    descriptor = archive.pointer(table+23*4)
    joint_map = archive.pointer(descriptor)
    part_map = archive.pointer(descriptor+4)
    count, = archive.read(descriptor+8, 'I')
    require(count == 46, 'Pichu part count differs')
    joint_to_part = archive.span(joint_map, count)
    # Source setup uses common indices through 0x35. Only this prefix is claimed.
    part_to_joint = archive.span(part_map, 54)
    require(all(p == 255 or p < 54 for p in joint_to_part), 'Joint map outside captured common prefix')
    require(all(j == 255 or j < count for j in part_to_joint), 'Common map outside Pichu parts')
    require(all(p == 255 or part_to_joint[p] == j for j, p in enumerate(joint_to_part)),
            'Joint/common map inverse differs')
    require(all(j == 255 or joint_to_part[j] == p for p, j in enumerate(part_to_joint)),
            'Common/joint map inverse differs')
    return {'asset': 'PlCo.dat', 'sha256': hashlib.sha256(data).hexdigest(),
            'public_symbol': 'ftLoadCommonData', 'root_offset': root, 'table_offset': table,
            'descriptor_offset': descriptor, 'joint_to_part_offset': joint_map,
            'part_to_joint_offset': part_map, 'parts_count': count, 'common_prefix_count': 54,
            'joint_to_part': joint_to_part.hex(), 'part_to_joint_prefix': part_to_joint.hex()}


def load_asset():
    data = ASSET.read_bytes()
    require(hashlib.sha256(data).hexdigest() == ASSET_SHA256, 'Original common asset differs')
    return decode(data)
