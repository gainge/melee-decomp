#!/usr/bin/env python3
"""Create a separately versioned poll marker movie; effects require comparison."""
import argparse,hashlib,json
from pathlib import Path
BASE_HASH='8164467529e4244004aadc91190aae6eb4792ec67098fa6c333c6149165f4520'
FIRST=3900
COUNT=150

def build(data):
    if hashlib.sha256(data).hexdigest()!=BASE_HASH:raise ValueError('Pinned route candidate required')
    out=bytearray(data);tags=[]
    for n in range(COUNT):
        poll=FIRST+n;offset=256+8*poll
        if data[offset+6:offset+8]!=bytes([128,128]):raise ValueError('Would replace route C-stick input')
        x,y=1+n%15,1+n//15
        out[offset+6:offset+8]=bytes([128+x,128+y]);tags.append({'poll':poll,'cstick_signed':[x,y]})
    return bytes(out),{'schema_version':1,'status':'marker_effects_require_validation','base_sha256':BASE_HASH,'first_poll':FIRST,'poll_count':COUNT,'tags':tags,'modified_record_byte_offsets':[6,7],'scope':'Unique small C-stick tags identify consumed source polls; not inherently nonperturbing or a tick API.'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists() or a.output.with_suffix('.json').exists():raise ValueError('Preserve existing evidence')
    data,recipe=build(a.base.read_bytes());recipe['movie_sha256']=hashlib.sha256(data).hexdigest()
    a.output.write_bytes(data);a.output.with_suffix('.json').write_text(json.dumps(recipe,indent=2)+'\n');print(recipe['movie_sha256'])
if __name__=='__main__':main()
