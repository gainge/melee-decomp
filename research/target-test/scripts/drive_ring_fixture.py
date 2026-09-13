#!/usr/bin/env python3
"""Navigate the isolated ring probe to the candidate Pichu CSS fixture."""
import json
import argparse
from pathlib import Path
import subprocess
import time
ROOT=Path(__file__).resolve().parents[3]
EXPERIMENT='ring-r21'
RUN=ROOT/'research/target-test/local'/EXPERIMENT/'runtime/User/Research'

def latest():
    path=RUN/'trace.jsonl'
    if not path.exists():return None
    with path.open('rb') as f:
        f.seek(max(0,path.stat().st_size-100000));lines=f.read().splitlines()
    result=None
    for line in lines:
        try:row=json.loads(line)
        except (ValueError,UnicodeDecodeError):continue
        if row.get('event')=='error':raise RuntimeError(row)
        if row.get('event')=='boundary':result=row
    return result

def wait_mode(major,minor=0,timeout=30):
    started=time.monotonic()
    while time.monotonic()-started<timeout:
        row=latest()
        if row and (row['words']['7'],row['words']['8'])==(major,minor):return row
        time.sleep(.1)
    raise RuntimeError(f'Mode {major}/{minor} not reached; last={row}')

def pulse(button='-',x=128,y=128,duration=3):
    subprocess.run([str(ROOT/'.venv/bin/python'),str(ROOT/'research/target-test/scripts/lua_probe_command.py'),'--experiment',EXPERIMENT,'pulse',button,str(x),str(y),'128','128',str(duration)],check=True)
    time.sleep(max(1.3,duration/60+.3))

def main():
    global RUN, EXPERIMENT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment',choices=['ring-r21','writer-r21'],default='ring-r21')
    args=parser.parse_args();EXPERIMENT=args.experiment
    RUN=ROOT/'research/target-test/local'/EXPERIMENT/'runtime/User/Research'
    # Fresh boot may be in opening movie or already on the title screen.
    started=time.monotonic()
    while time.monotonic()-started<30:
        row=latest()
        if row and row['words']['7'] in (0,1,24):break
        time.sleep(.1)
    else:raise RuntimeError('No boot mode observed')
    if row['words']['7']==24:pulse('Start',duration=6);wait_mode(0)
    if latest()['words']['7']==0:pulse('Start',duration=6)
    wait_mode(1)
    time.sleep(1.3)
    for button in ['A','D-Down','D-Down','A','A']:pulse(button)
    wait_mode(15)
    pulse(y=255,duration=20)
    pulse(x=255,duration=9)
    pulse(x=0,duration=4)
    pulse('A')
    print('Candidate Pichu selected at normal Target Test CSS; inspect before starting gameplay')
if __name__=='__main__':main()
