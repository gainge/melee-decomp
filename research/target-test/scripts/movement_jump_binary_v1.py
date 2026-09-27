"""Original instruction contract for the action-scoped short/full jump fields."""
import hashlib
import struct
from audit_gdb_inputs import BASE, require
from project_reference_v1 import pinned_source

# The caller reads the union only in KneeBend/Jump; offset alone gives no type.
WORDS={
    0x800cb128:'901f2344', 0x800cb12c:'38bf0110',0x800cb130:'d03f2348',
    0x800cb170:'801f2340',0x800cb178:'c03f2348',0x800cb17c:'2c000000',
    0x800cb184:'41820010',0x800cb188:'c005004c',0x800cb18c:'ec000072',
    0x800cb190:'4800000c',0x800cb194:'c0050040',0x800cb198:'ec000072',
    0x800cb19c:'d01f0084',
    0x800cb448:'80042344',0x800cb44c:'2c000000',0x800cb450:'40820010',
    0x800cb454:'38000001',0x800cb458:'90042344',0x800cb45c:'48000008',
    0x800cb460:'4bfb9951',
    0x800cb4f8:'90862344',0x800cb4fc:'38800018',0x800cb500:'90062340',
    0x800cb5a0:'8004065c',0x800cb5a4:'5400052b',0x800cb5a8:'40820010',
    0x800cb5ac:'80042344',0x800cb5b0:'2c000003',0x800cb5b4:'4182003c',
    0x800cb5f0:'38000001',0x800cb5f4:'90042340',
}


def binary():
    data=(BASE.parents[1]/'orig/GALE01/sys/main.dol').read_bytes()
    require(hashlib.sha1(data).hexdigest()=='08e0bf20134dfcb260699671004527b2d6bb1a45','Movement original DOL changed')
    sections=list(zip(struct.unpack('>18I',data[:72]),struct.unpack('>18I',data[72:144]),struct.unpack('>18I',data[144:216])))
    for pc,word in WORDS.items():
        offset,address,size=next(s for s in sections if s[1]<=pc and pc+4<=s[1]+s[2])
        require(data[offset+pc-address:offset+pc-address+4].hex()==word,'Movement jump instruction differs: '+hex(pc))
    sources=['src/melee/ft/ftmotionstates.c','src/melee/ft/types.h','src/melee/ft/kinds/ftCommon/types.h',
             'src/melee/ft/kinds/ftCommon/ftCo_KneeBend.c','src/melee/ft/kinds/ftCommon/ftCo_Jump.c']
    return dict(original_dol_sha1=hashlib.sha1(data).hexdigest(),words={f'{pc:08x}':w for pc,w in WORDS.items()},
        pinned_source_sha256={s:hashlib.sha256(pinned_source(s)).hexdigest() for s in sources},
        claims=['KneeBend input discriminator is fp+2344; button XY discriminator is 3. Releasing both X/Y sets fp+2340 to 1.',
                'Jump vertical velocity uses attribute fp+15c for nonzero fp+2340, otherwise fp+150; multiply by fp+2348 and store fp+84.',
                'Jump setup clears fp+2344; first physics sets it to 1 and skips the ordinary air physics call.',
                'These instructions bind field meanings. Captured flags, exact live attribute bits, action order and inputs must independently qualify each fixture.'])


if __name__=='__main__':
    import json
    print(json.dumps(binary(),indent=2))
