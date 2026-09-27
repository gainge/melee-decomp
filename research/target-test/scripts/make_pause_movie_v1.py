#!/usr/bin/env python3
"""Add two bounded Start intervals to the accepted route; timing needs observation."""
import argparse
import hashlib
import json
from pathlib import Path

BASE_HASH='d4bf9f0099daabd6253ac24a4188e2d84ceeb7401d9645dae500e21df1d17836'
INTERVALS=[(4039,4041,155),(4065,4067,168)]


def build(data):
    if hashlib.sha256(data).hexdigest()!=BASE_HASH:raise ValueError('Pinned aligned route required')
    out=bytearray(data);changes=[]
    for begin,end,tick in INTERVALS:
        for poll in range(begin,end):
            off=256+8*poll;before=data[off:off+8];flags=int.from_bytes(before[:2],'little')
            if flags&1:raise ValueError('Would overlap existing Start input')
            out[off:off+2]=(flags|1).to_bytes(2,'little')
            changes.append({'poll':poll,'before':before.hex(),'after':out[off:off+8].hex()})
    return bytes(out),{'schema_version':1,'status':'pause_resume_candidate_requires_consumed_input_validation',
        'base_sha256':BASE_HASH,'movie_sha256':hashlib.sha256(out).hexdigest(),'changes':changes,
        'candidate_start_ticks':[155,168],'prefix_expected_through_completed':154,
        'scope':'Only four movie records gain Start. Candidate ticks use prior route alignment; actual consumed raw input decides timing, not a universal poll-to-tick assumption.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists() or a.output.with_suffix('.json').exists():raise ValueError('Preserve existing movie/recipe')
    data,recipe=build(a.base.read_bytes());a.output.write_bytes(data);a.output.with_suffix('.json').write_text(json.dumps(recipe,indent=2)+'\n');print(recipe['movie_sha256'])


if __name__=='__main__':main()
