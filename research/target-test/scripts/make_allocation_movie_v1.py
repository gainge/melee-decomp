#!/usr/bin/env python3
"""Preserve route through180, then attempt neutral specials; input timing needs capture."""
import argparse,hashlib,json,struct
from pathlib import Path
BASE_HASH='d4bf9f0099daabd6253ac24a4188e2d84ceeb7401d9645dae500e21df1d17836'
FIRST_POLL=4091
COUNT=240
SPECIAL_TICKS=(181,221)


def build(data):
    if hashlib.sha256(data).hexdigest()!=BASE_HASH:raise ValueError('Pinned aligned route required')
    out=bytearray(data);changes=[]
    for tick in range(181,COUNT+1):
        record=struct.pack('<H6B',0x4000|(4 if tick in SPECIAL_TICKS else 0),0,0,128,128,128,128)
        for poll in (FIRST_POLL+2*(tick-181),FIRST_POLL+2*(tick-181)+1):
            off=256+8*poll;before=data[off:off+8];out[off:off+8]=record
            if before!=record:changes.append({'poll':poll,'before':before.hex(),'after':record.hex()})
    return bytes(out),{'schema_version':1,'status':'allocation_candidate_requires_consumed_input_and_runtime_validation',
        'base_sha256':BASE_HASH,'movie_sha256':hashlib.sha256(out).hexdigest(),'changes':changes,
        'first_replaced_poll':FIRST_POLL,'candidate_special_ticks':list(SPECIAL_TICKS),'count':COUNT,'prefix_expected_through_completed':180,
        'scope':'Only polls for candidate181-240 are replaced. Neutral axes and B at181/221 attempt projectile creation. Actual consumed inputs, allocations and reuse must be observed; no universal two-polls-per-tick assumption.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists() or a.output.with_suffix('.json').exists():raise ValueError('Preserve movie/recipe versions')
    data,recipe=build(a.base.read_bytes());a.output.write_bytes(data);a.output.with_suffix('.json').write_text(json.dumps(recipe,indent=2)+'\n');print(recipe['movie_sha256'])


if __name__=='__main__':main()
