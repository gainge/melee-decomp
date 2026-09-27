#!/usr/bin/env python3
"""A bounded walk/stop/turn candidate; consumed state coverage requires capture."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from make_conditioning_movie_v1 import BASE_HASH, FIRST_POLL

COUNT=160
CASES=[('walk_right',32,10),('stop_right',0,12),
       ('turn_walk_left',-32,10),('stop_left',0,12),
       ('turn_walk_right_faster',48,6),('stop_right_faster',0,12),
       ('turn_walk_left_faster',-48,6),('final_stop',0,8)]


def build(data):
    if hashlib.sha256(data).hexdigest()!=BASE_HASH:raise ValueError('Pinned neutral calibration movie required')
    out=bytearray(data);poll=FIRST_POLL;tick=85;cases=[]
    for label,x,duration in CASES:
        record=struct.pack('<H6B',0x4000,0,0,x+128,128,128,128)
        stop=poll+2*duration
        if 256+8*stop>len(data):raise ValueError('Candidate exceeds original movie length')
        out[256+8*poll:256+8*stop]=record*(stop-poll)
        cases.append(dict(label=label,axes=[x,0,0,0],button=0,triggers=[0,0],
            candidate_tick_first=tick,candidate_ticks=duration,poll_first=poll,poll_stop=stop,
            record=record.hex(),expected_consumed_raw_prefix=f'0000{x%256:02x}000000'))
        tick+=duration;poll=stop
    if tick!=COUNT+1:raise ValueError('Candidate duration differs')
    return bytes(out),dict(schema_version=1,status='ground_movement_candidate_requires_runtime_coverage',
        base_sha256=BASE_HASH,movie_sha256=hashlib.sha256(out).hexdigest(),count=COUNT,
        first_changed_poll=FIRST_POLL,last_scheduled_poll_exclusive=poll,cases=cases,
        required_checks=['Exact consumed case order, raw inputs and held/released fighter inputs at actual completed ticks.',
            'Walking actions, grounded acceleration, directional turns and stopped ground velocity with neutral input must actually occur.',
            'Capture movement/ECB/current surface fields on every fixture tick; preserve any first failure or early stock loss.',
            'Verify complete control-stream recovery and fresh 0/100 ms repeats before acceptance.'],
        limits=['Two-poll durations are fixture candidates, not a general tick API.',
                'This aims for short walks and neutral stops on the initial moving solid floor; survival to160 is not assumed.',
                'Run/RunBrake and eligible-floor platform Pass remain separate coverage. No jump/projectile actions are requested.'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--base',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();recipe_path=args.output.with_suffix('.json')
    if args.output.exists() or recipe_path.exists():raise ValueError('Preserve candidate movie and recipe versions')
    data,recipe=build(args.base.read_bytes())
    with args.output.open('xb') as f:f.write(data)
    with recipe_path.open('x') as f:json.dump(recipe,f,indent=2);f.write('\n')
    print(json.dumps(dict(status=recipe['status'],movie_sha256=recipe['movie_sha256'],cases=len(recipe['cases']),count=COUNT)))
