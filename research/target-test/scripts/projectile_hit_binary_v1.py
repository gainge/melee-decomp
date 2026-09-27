#!/usr/bin/env python3
"""Pin damage-log caller/append instructions; this is not a runtime hit proof."""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from audit_gdb_inputs import BASE, digest, require
from project_reference_v1 import pinned_source


BLOCKS = {
    0x8026f9a0: '38000000 900db678 4e800020',
    0x8026f9ac: '7c0802a6 90010004 9421fff8 800db678 2800000f 40800034 '
                '3cc0804a 54082036 38060e70 7cc04214 90660000 90860004 '
                '90a60008 90e6000c 806db678 38030001 900db678 4800002c',
    0x802705c8: '1c790044 38e30acc 389c0000 38ba0000 38de0000 7cfe3a14 '
                '38600001 4bfff3c9',
    0x80270bb8: '801f0ca0 7c00ba14 901f0ca0 801f0ca4 7c170000 40810008 '
                '92ff0ca4 1c760044 38e30acc 389b0000 38b30000 38df0000 '
                '7cff3a14 38600002 4bffedbd',
}


def binary():
    data = (BASE.parents[1]/'orig/GALE01/sys/main.dol').read_bytes()
    require(hashlib.sha1(data).hexdigest() == '08e0bf20134dfcb260699671004527b2d6bb1a45', 'Original DOL changed')
    sections = list(zip(struct.unpack('>18I', data[:72]), struct.unpack('>18I', data[72:144]), struct.unpack('>18I', data[144:216])))
    words = {}
    for start, block in BLOCKS.items():
        for i, expected in enumerate(block.split()):
            pc = start+4*i
            offset, address, size = next(s for s in sections if s[1] <= pc and pc+4 <= s[1]+s[2])
            require(data[offset+pc-address:offset+pc-address+4].hex() == expected, 'Damage-log instruction differs: '+format(pc, '08x'))
            words[format(pc, '08x')] = expected
    calls = []
    for offset, address, size in sections[:7]:
        for i in range(0, size, 4):
            word = int.from_bytes(data[offset+i:offset+i+4], 'big')
            if word & 0xfc000003 != 0x48000001:
                continue
            displacement = word & 0x3fffffc
            if displacement & 0x2000000:
                displacement -= 0x4000000
            if (address+i+displacement) & 0xffffffff == 0x8026f9ac:
                calls.append(format(address+i, '08x'))
    require(calls == ['802705e4', '80270bf0'], 'Direct damage-log call inventory differs')
    return dict(original_dol_sha1=hashlib.sha1(data).hexdigest(), words=words,
                direct_relative_calls=calls,
                scope='Direct relative BL inventory only; indirect/unexecuted paths are not runtime-qualified.')


def preparation():
    parent = BASE/'experiments/projectile-hit-preparation-v1.json'
    old = json.loads(parent.read_text())
    for path, sha in old['pinned_source_sha256'].items():
        require(hashlib.sha256(pinned_source(path)).hexdigest() == sha, 'Prepared source changed: '+path)
    return dict(schema_version=2, status='prepared_binary_caller_contract_not_runtime_qualified',
                prior_preparation_sha256=digest(parent), binary=binary(),
                candidate_tick=150, fixture=old['fixture'],
                entry_contract=dict(pc='8026f9ac', required_lr='80270bf4',
                    registers={'3':'2 (item source)', '4':'attacker Item from r27',
                               '5':'HitCapsule from r19', '6':'victim Item from r31',
                               '7':'victim Item + 0xacc + 0x44 * r22'},
                    qualification='At this entry and verified caller, r6 is the victim argument. Independently bind r7 to its declared hurt array and r5 to the active attacker hit array. Reject any other caller for this fixture.'),
                append_contract=dict(pc='8026f9f0', counter='804d6d18', table='804a0e70', capacity=15, stride=16,
                    stores={'0':'entry r3','4':'entry r4','8':'entry r5','12':'entry r7'},
                    r6='Overwritten with table + 16 * old_count; do not read it as the victim after append.',
                    counter_transition='Require old_count in [0,14], new_count=old_count+1 and exact appended entry.'),
                damage_timing='Caller adds r23 to victim+0xca0 at80270bc0 before entering the helper. The entry snapshot is already after accumulation; do not label it pre-damage.',
                required_runtime_checks=old['required_checks']+[
                    'Retain entry LR and original caller instruction identity, r6 victim argument and r7 containing-array cross-check.',
                    'Bind pre-hit damage from an earlier observed boundary; the helper entry alone cannot provide it.',
                    'Preserve all matching and nonmatching damage-log events; do not select only the desired projectile record.'],
                limits=['No new Dolphin capture is performed by this script. The first target attacker remains a candidate.',
                        'The earlier preparation conservatively excluded r6. This caller-bound entry contract refines that exclusion; after-append r6 remains scratch.',
                        'No native collision, full state closure or R21 completion is claimed.'],
                evidence_sha256={str(parent.relative_to(BASE)):digest(parent),
                                 str(Path(__file__).resolve().relative_to(BASE)):digest(Path(__file__))})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = preparation()
    with args.output.open('x') as out:
        json.dump(result, out, indent=2)
        out.write('\n')
    print(json.dumps(dict(status=result['status'], verified_words=len(result['binary']['words']), calls=result['binary']['direct_relative_calls'])))
