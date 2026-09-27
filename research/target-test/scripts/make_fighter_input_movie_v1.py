#!/usr/bin/env python3
"""Fighter dead-zone candidates; qualify actual consumed cases, not poll timing."""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from make_conditioning_movie_v1 import BASE_HASH, FIRST_POLL

COUNT = 180

def cases():
    out = []
    def add(label, axes=(0, 0, 0, 0), triggers=(0, 0), button=0, ticks=1):
        out.append(dict(label=label, axes=list(axes), triggers=list(triggers), button=button, candidate_ticks=ticks))
    for axis, name in enumerate(('main_x', 'main_y', 'c_x', 'c_y')):
        values = (0, 21, -21, 22, -22, 23, -23, 24, -24)
        if axis >= 2:
            values += (29, -29, 30, -30, 80, -80)
        for v in values:
            axes = [0] * 4
            axes[axis] = v
            add(f'{name}_{v}', axes)
        add(name + '_release')
    for axis, name in enumerate(('analog_l', 'analog_r')):
        for v in (0, 1, 41, 42, 43, 44, 139, 140, 141):
            triggers = [0, 0]
            triggers[axis] = v
            add(f'{name}_{v}', triggers=triggers)
        add(name + '_release')
    for l, r in ((42,43), (43,42), (43,43), (42,42), (0,0)):
        add(f'dual_{l}_{r}', triggers=(l,r))
    add('b_hold_3', button=512, ticks=3)
    add('b_release', ticks=5)
    return out

def build(data):
    if hashlib.sha256(data).hexdigest() != BASE_HASH:
        raise ValueError('Pinned neutral calibration movie required')
    out=bytearray(data); poll=FIRST_POLL; entries=[]
    for e in cases():
        rec=struct.pack('<H6B',0x4000|(4 if e['button']==512 else 0),*e['triggers'],*(v+128 for v in e['axes']))
        stop=poll+2*e['candidate_ticks']
        out[256+8*poll:256+8*stop]=rec*(stop-poll)
        entries.append(e|dict(poll_first=poll,poll_stop=stop,record=rec.hex()));poll=stop
    return bytes(out),dict(schema_version=1,status='fighter_input_candidate_requires_runtime_coverage',
        base_sha256=BASE_HASH,movie_sha256=hashlib.sha256(out).hexdigest(),first_changed_poll=FIRST_POLL,
        last_scheduled_poll_exclusive=poll,count=COUNT,cases=entries,
        scope='Ordinary fighter stick dead-zone edges, Target Test C-stick suppression, independent/max trigger edges and B history. Digital L/R/Z, CPU, hitlag and timers require separate cases. Consumed order and durations must be measured.')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists() or a.output.with_suffix('.json').exists(): raise ValueError('Preserve movie/recipe versions')
    data,recipe=build(a.base.read_bytes());a.output.write_bytes(data);a.output.with_suffix('.json').write_text(json.dumps(recipe,indent=2)+'\n')
    print(json.dumps({'sha256':recipe['movie_sha256'],'cases':len(cases()),'candidate_ticks':sum(e['candidate_ticks'] for e in cases())}))

if __name__=='__main__':main()
