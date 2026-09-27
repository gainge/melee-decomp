"""Original-DOL evidence for the primary HitCapsule +0x134 flag bit."""
import hashlib
import json
import struct

from audit_gdb_inputs import BASE, require
from project_reference_v1 import pinned_source, unhex

CONTRACT = BASE/'experiments/hit-flag-contract-v1.json'


def flag(value):
    """Only called for the primary fighter hitbox containing-field variant."""
    return (unhex(value, 4)[0] >> 7) & 1


def rotate_fields(word):
    return {'opcode': word >> 26, 'source': (word >> 21) & 31,
            'destination': (word >> 16) & 31, 'shift': (word >> 11) & 31,
            'mask_begin': (word >> 6) & 31, 'mask_end': (word >> 1) & 31,
            'record': word & 1}


def verify_words(words):
    require(rotate_fields(int(words['80071574'], 16)) ==
            {'opcode': 20, 'source': 3, 'destination': 0, 'shift': 4,
             'mask_begin': 24, 'mask_end': 24, 'record': 0},
            'Flag writer rotate/insert operands differ')
    require(rotate_fields(int(words['80078ea4'], 16)) ==
            {'opcode': 21, 'source': 0, 'destination': 0, 'shift': 25,
             'mask_begin': 31, 'mask_end': 31, 'record': 1},
            'Flag reader rotate/mask operands differ')
    for pc, opcode, register, base, displacement in [
        ('8007156c', 34, 0, 30, 0x134), ('80071570', 34, 3, 3, 1),
        ('80071578', 38, 0, 30, 0x134), ('80078ea0', 34, 0, 23, 0x134),
        ('80071254', 32, 0, 31, 0x1198),
    ]:
        w = int(words[pc], 16)
        require((w >> 26, (w >> 21) & 31, (w >> 16) & 31, w & 0xffff) ==
                (opcode, register, base, displacement), 'Flag/owner memory operands differ')
    return {'byte_offset': 308, 'byte_mask': '80', 'word_mask': '80000000',
            'writer_preserved_byte_mask': '7f', 'read_value': '(byte >> 7) & 1',
            'variant': 'Fighter primary x914 hitbox; thrown-owner variant remains separate'}


def verify_binary():
    contract = json.loads(CONTRACT.read_text())
    for path, sha in contract['pinned_source_sha256'].items():
        require(hashlib.sha256(pinned_source(path)).hexdigest() == sha, 'Pinned hit-flag source differs')
    dol = (BASE.parents[1]/'orig/GALE01/sys/main.dol').read_bytes()
    require(hashlib.sha1(dol).hexdigest() == contract['original_dol_sha1'], 'Original DOL differs')
    sections = list(zip(struct.unpack('>18I', dol[:72]), struct.unpack('>18I', dol[72:144]),
                        struct.unpack('>18I', dol[144:216])))
    words = {}
    for pc, expected in contract['instructions'].items():
        address = int(pc, 16)
        matches = [dol[offset+address-base:offset+address-base+4].hex()
                   for offset, base, size in sections if base <= address <= base+size-4]
        require(matches == [expected['word']], 'Original instruction differs at '+pc)
        words[pc] = matches[0]
    return verify_words(words)
