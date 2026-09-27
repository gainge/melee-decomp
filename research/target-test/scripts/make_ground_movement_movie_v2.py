#!/usr/bin/env python3
"""Retain both direction/speed pairs, allowing full turns in separate short fixtures."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from make_conditioning_movie_v1 import BASE_HASH,FIRST_POLL

COUNT=160
CASES={
 'slow':[('walk_right',32,10),('stop_right',0,12),('turn_walk_left',-32,22),('stop_left',0,32)],
 'fast':[('turn_walk_left_faster',-48,18),('stop_left_faster',0,12),('turn_walk_right_faster',48,18),('stop_right_faster',0,28)]}


def build(data,variant):
    if hashlib.sha256(data).hexdigest()!=BASE_HASH:raise ValueError('Pinned neutral calibration movie required')
    if variant not in CASES:raise ValueError('Unknown ground movement variant')
    out=bytearray(data);poll=FIRST_POLL;tick=85;cases=[]
    for label,x,duration in CASES[variant]:
        record=struct.pack('<H6B',0x4000,0,0,x+128,128,128,128);stop=poll+2*duration
        if 256+8*stop>len(data):raise ValueError('Ground candidate exceeds original movie')
        out[256+8*poll:256+8*stop]=record*(stop-poll)
        cases.append(dict(label=label,axes=[x,0,0,0],button=0,triggers=[0,0],candidate_tick_first=tick,candidate_ticks=duration,
                          poll_first=poll,poll_stop=stop,record=record.hex(),expected_consumed_raw_prefix=f'0000{x%256:02x}000000'))
        tick+=duration;poll=stop
    if tick!=COUNT+1:raise ValueError('Ground variant horizon differs')
    return bytes(out),dict(schema_version=2,status='ground_movement_candidate_requires_runtime_coverage',variant=variant,
        base_sha256=BASE_HASH,movie_sha256=hashlib.sha256(out).hexdigest(),count=COUNT,first_changed_poll=FIRST_POLL,last_scheduled_poll_exclusive=poll,cases=cases,
        reason='V1 survived but all three Turn intervals ended before walking. Preserve both direction/speed pairs across two160-tick fixtures, allowing11 turn ticks plus walking.',
        limits=['All durations remain movie candidates until consumed order and actual actions are audited.',
                'Each fixture must stay grounded, stop with zero ground velocity and survive; prior survival does not prove these changed suffixes.',
                'Run/RunBrake and eligible-floor platform Pass remain separate.'])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--variant',choices=CASES,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists() or a.output.with_suffix('.json').exists():raise ValueError('Preserve ground movie/recipe versions')
    data,recipe=build(a.base.read_bytes(),a.variant)
    with a.output.open('xb') as f:f.write(data)
    with a.output.with_suffix('.json').open('x') as f:json.dump(recipe,f,indent=2);f.write('\n')
    print(json.dumps(dict(variant=a.variant,sha256=recipe['movie_sha256'])))
