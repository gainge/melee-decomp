"""Bounded EfCo bank0 generators60/89 for shared landing/jump RNG and lifetime."""
import hashlib
import struct
from prepare_assets import Archive


def convert_effect(root, target=False, *, fighter=None):
    data=(root/'EfCoData.dat').read_bytes()
    arc=Archive(data)
    if arc.public('effCommonDataTable')!=0 or arc.pointer(0)!=1024 or arc.pointer(4)!=72704:
        raise ValueError('unsupported common effect roots')
    if arc.size!=1316768 or arc.read(1024,'III')!=(0x420000,0,592):
        raise ValueError('unsupported common effect bank')
    entries={}
    for idx in (60,89,150,151,152,539):
        relative,=arc.read(1024+12+idx*4,'I')
        if relative!={60:9624,89:12840,150:19488,151:19680,152:19872,539:64664}[idx]:
            raise ValueError('landing effect hook identity changed')
        offset=1024+relative
        arc.span(offset,60)
        entries[idx]=offset
    if entries[60]!=10648:
        raise ValueError('unsupported landing generator root')
    script=arc.span(10708,44)
    expected=bytes.fromhex('a00040400000a00f40a00000cf00ffffffffaddf00ffffff00400003400103400203cf06ffffff00400306ff')
    if script!=expected:
        raise ValueError('unsupported landing particle script')
    jump_script=arc.span(13924,44)
    if jump_script!=bytes.fromhex('ac003fc0000040400000cf009c9c9c5aaddf002e2e2e00cf157d7d7d0040050aa23a83126f40050aff856c60'):
        raise ValueError('unsupported jump particle script')
    texture=72704+arc.read(72704+4+11*4,'I')[0]
    if texture!=655168 or arc.read(texture,'IIIIIHH')!=(6,0,0,32,32,0,0):
        raise ValueError('unsupported landing texture metadata')
    payload=b'BTTFX01\0'+struct.pack('<I',arc.size)+arc.span(0,arc.size)
    projectile_asset = None
    if target:
        projectile_asset=(root/'EfPkData.dat').read_bytes()
        projectile=Archive(projectile_asset)
        if projectile.size!=109444 or projectile.public('effPikachuDataTable')!=0 or projectile.read(0,'2I')!=(128,1216) or projectile.read(128,'3I')!=(0x420007,7000,10):
            raise ValueError('unsupported projectile effect roots/bank')
        payload+=b'BTTFXPK1'+struct.pack('<I',projectile.size)+projectile.span(0,projectile.size)
    if fighter == 'mario':
        projectile_asset=(root/'EfMrData.dat').read_bytes()
        projectile=Archive(projectile_asset)
        if projectile.size!=77916 or projectile.public('effMarioDataTable')!=0 or projectile.read(0,'2I')!=(64,1792) or projectile.read(64,'3I')!=(0x420001,1000,14):
            raise ValueError('unsupported Mario effect bank')
        payload+=b'BTTFXMR1'+struct.pack('<I',projectile.size)+projectile.span(0,projectile.size)
    return payload,{'asset_sha256':hashlib.sha256(data).hexdigest(),'package_sha256':hashlib.sha256(payload).hexdigest(),
                    'generator':60,'descriptor_offset':10648,'script_offset':10708,'script_length':44,
                    'jump_generator':89,'jump_descriptor_offset':13864,'jump_script_sha256':hashlib.sha256(jump_script).hexdigest(),
                    'script_sha256':hashlib.sha256(script).hexdigest(),'hook_identity_offsets':entries,
                    'texture_header':[6,0,0,32,32,0,0],
                    'projectile_asset_sha256':hashlib.sha256(projectile_asset).hexdigest() if projectile_asset else None,
                    'scope':'original landing/jump generator/particle RNG and lifetime; optional projectile bank7; texture/render output omitted'}
