#!/usr/bin/env python3
"""Candidate normal-menu Pichu route in movie poll coordinates; requires runtime qualification."""
import argparse,hashlib,json,struct
from pathlib import Path
from make_input_movie import make_movie

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists():p.error('Preserve existing movie')
    actions=[(400,12,'Start',128,128),(1000,12,'Start',128,128),(1600,6,'A',128,128),(1900,6,'Down',128,128),(2200,6,'Down',128,128),(2500,6,'A',128,128),(2800,6,'A',128,128),(3200,40,'-',128,255),(3600,18,'-',255,128),(3900,8,'-',0,128),(4200,6,'A',128,128),(4600,12,'Start',128,128)]
    records=[struct.pack('<H6B',0x4000,0,0,128,128,128,128) for _ in range(10000)]
    bits={'Start':1,'A':2,'Down':128,'-':0}
    for start,n,button,x,y in actions:
        records[start:start+n]=[struct.pack('<H6B',0x4000|bits[button],0,0,x,y,128,128)]*n
    data=make_movie()[:256]+b''.join(records);a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_bytes(data)
    a.output.with_suffix('.json').write_text(json.dumps({'status':'candidate_unqualified_route','scope':'normal menus using isolated unlocked save; approximate poll durations, not established gameplay timing','actions':actions,'sha256':hashlib.sha256(data).hexdigest(),'records':10000},indent=2)+'\n')
if __name__=='__main__':main()
