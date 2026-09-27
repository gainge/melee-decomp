"""Original-DOL binding for the fighter conversion boundaries and parameter loads."""
import hashlib
import struct
from audit_gdb_inputs import BASE,require
from project_reference_v1 import pinned_source

COMMIT='800752fd81d8d6765fc2dc48584e3ded7f353289'
WORDS={
    '8006ad34':'8803221f', '8006ad40':'40820acc', '8006ad44':'881f2224',
    '8006ad4c':'4082092c', '8006ad50':'881f221d', '8006ad58':'40820048',
    '8006ae60':'881f0618', '8006ae68':'3ba321cc', '8006ae74':'c0030020',
    '8006ae90':'800d9368', '8006ae9c':'48100581', '8006aea4':'40820030',
    '8006aed8':'d01f0638', '8006aedc':'d01f063c', '8006aef4':'c0230034',
    '8006aef8':'c0030030', '8006aefc':'fc000840', '8006af00':'40810008',
    '8006af24':'806daeb4', '8006af28':'c0030000', '8006af2c':'fc010040',
    '8006af30':'4c401382', '8006af3c':'d01f0620', '8006af58':'c0030004',
    '8006af6c':'d01f0624', '8006afd8':'c0030010', '8006afec':'d01f0650',
    '8006b028':'901f065c', '8006b074':'54600675', '8006b07c':'64608000',
    '8006b0a4':'901f065c', '8006b0dc':'881f2219', '8006b104':'901f0668',
    '8006b110':'901f066c', '8006b118':'907f0668', '8006b11c':'909f066c',
    '8006b120':'887f0676', '8016b104':'886324ca', '8016b108':'5463e7fe',
    '801a4610':'88630010',
}
SOURCES=['src/melee/ft/fighter.c','src/melee/ft/types.h','src/melee/ft/kinds/ftCommon/ftCo_0A01.c',
         'src/melee/gm/gmvs.c','src/melee/pl/player.c','src/melee/pl/player.h','src/melee/pl/forward.h',
         'src/sysdolphin/baselib/controller.c']

def verify():
    dol=(BASE.parents[1]/'orig/GALE01/sys/main.dol').read_bytes()
    require(hashlib.sha1(dol).hexdigest()=='08e0bf20134dfcb260699671004527b2d6bb1a45','Original DOL differs')
    sections=list(zip(struct.unpack('>18I',dol[:72]),struct.unpack('>18I',dol[72:144]),struct.unpack('>18I',dol[144:216])))
    for pc,word in WORDS.items():
        address=int(pc,16);offset,base,size=next(s for s in sections if s[1]<=address<s[1]+s[2])
        require(dol[offset+address-base:offset+address-base+4].hex()==word,'Original input instruction differs: '+pc)
    # Capstone 5 does not decode these fcmpo words; verify the architectural fields directly.
    w=int(WORDS['8006af2c'],16)
    require((w>>26,(w>>23)&7,(w>>16)&31,(w>>11)&31,(w>>1)&1023)==(63,0,1,0,32),'fcmpo CR0,f1,f0 operands differ')
    return dict(source_commit=COMMIT,pinned_source_sha256={p:hashlib.sha256(pinned_source(p)).hexdigest() for p in SOURCES},
                original_dol_sha1=hashlib.sha1(dol).hexdigest(),instructions=WORDS,
                phase_contract='8006ad34: r3 is fighter, r30 is GObj; before skip gates/history copy. 8006b120: r31 is fighter; all conversion and edge stores complete, before timer increments and action callbacks.',
                parameter_loads='r13 base804db6a0 minus0x514c => p_ftCommonData804d6554. Offsets0/4/16 are ordinary X/Y/analog dead zones; compare ordered and clear on <=. StaticPlayer+8 and primary flag establish non-CPU branch; Target Test is a single-player mode.')
