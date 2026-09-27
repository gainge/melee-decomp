"""Pinned human Target Test conversion through 8006b120, before input timers/callbacks."""
import hashlib
import struct
from audit_gdb_inputs import require
from inspect_fighter_data import Archive
from partmaps_asset_v1 import ASSET, ASSET_SHA256


def asset_parameters():
    data=ASSET.read_bytes()
    require(hashlib.sha256(data).hexdigest()==ASSET_SHA256,'Common asset identity differs')
    a=Archive(data);root=a.public('ftLoadCommonData');offset=a.pointer(root)
    return dict(asset_sha256=ASSET_SHA256,root_offset=root,parameters_offset=offset,
                common=a.span(offset,28).hex())


def convert(point):
    before=bytes.fromhex(point['before_input']); flags=bytearray.fromhex(point['before_flags'])
    game=bytes.fromhex(point['game']);common=bytes.fromhex(point['common'])
    require(len(before)==80 and len(flags)==20 and len(game)==272 and len(common)==28,'Conversion payload length')
    require(not flags[7]&0x18 and not flags[12]&0x20, 'Unsupported subfighter or conversion skip gate')
    require(bytes.fromhex(point['player'])[8:12]==bytes(4), 'CPU/nonhuman conversion unqualified')
    require(point['selector'][:2]=='00' and point['route']=='0f0f01010000','Wrong controller or mode gate')
    require(int(point['single_button'],16)&0x10==0,'Single-button mode unqualified')
    # This model intentionally rejects untested digital override/accumulation paths.
    require(not flags[1]&4,'Hitlag edge accumulation unqualified')
    button=int.from_bytes(game[:4],'big')
    require(not button&0x70,'Digital L/R/Z override unqualified')
    out=bytearray(before)
    index=0 if flags[5]&0x10 else 2
    for base,stride in ((0,8),(24,8),(48,4),(60,4)):
        out[base+stride:base+2*stride]=before[base+index*stride:base+(index+1)*stride]
    flags[5]|=0x10
    dzx,dzy,_,_,dzt,_,_=struct.unpack('>7f',common)
    gx,gy=struct.unpack_from('>2f',game,32)
    out[0:8]=struct.pack('>2f',gx if abs(gx)>dzx else 0,gy if abs(gy)>dzy else 0)
    # Target Test is always a single-player mode, regardless of DbLevel.
    out[24:32]=bytes(8)
    l,r=struct.unpack_from('>2f',game,48);trigger=max(l,r)
    if trigger<=dzt:trigger=0
    out[48:52]=struct.pack('>f',trigger)
    if trigger:button|=0x80000000
    previous=int.from_bytes(out[64:68],'big')
    out[60:64]=button.to_bytes(4,'big')
    out[72:76]=(button&~previous).to_bytes(4,'big')
    out[76:80]=(previous&~button).to_bytes(4,'big')
    return out.hex(),flags.hex()


def model(points):
    asset=asset_parameters();histories={};outputs=[]
    for p in points:
        require(p['common']==asset['common'],'Live common parameter slice differs from original asset')
        expected,flags=convert(p)
        require(p['after_input']==expected,f'Fighter conversion/history differs at tick{p["tick"]}')
        require(p['after_flags']==flags,f'Conversion flags differ at tick{p["tick"]}')
        key='current' if bytes.fromhex(p['before_flags'])[5]&0x10 else 'saved'
        histories[key]=histories.get(key,0)+1
        outputs.append({'tick':p['tick'],'input':expected})
    return dict(scope='All 80 fighter input bytes plus 20 flag bytes from entry to before timers at 8006b120. Human primary Target Test, no skip, hitlag accumulation or digital L/R/Z overrides. Completed callbacks and cross-tick history writers are not modeled.',
                asset_parameters=asset,history_sources=histories,points=len(points),outputs=outputs)
