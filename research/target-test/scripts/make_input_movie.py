#!/usr/bin/env python3
"""Make a bounded synthetic GC-controller movie for input transport tests only."""
import argparse,hashlib,json,struct
from pathlib import Path

def make_movie(count=10000):
    if not 32<=count<=10000:raise ValueError('Bounded poll count required')
    header=bytearray(256);header[:4]=b'DTM\x1a';header[4:10]=b'GALE01';header[11]=1
    struct.pack_into('<QQQ',header,13,count,count,0) # synthetic bounds, not measured VI counts
    header[49:62]=b'R21 synthetic'
    struct.pack_into('<Q',header,129,0x386d4380)
    struct.pack_into('<Q',header,237,486000000*120) # bounded movie lifetime, not measured duration
    # bSaveConfig=false: use explicitly pinned isolated runtime settings.
    # MD5 zero is the legacy no-check sentinel; game identity is checked separately.
    records=[]
    for index in range(count):
        x=(index//4)%2==1
        records.append(struct.pack('<H6B',0x4000|(8 if x else 0),0,0,128,128,128,128))
    return bytes(header)+b''.join(records)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists():p.error('Preserve existing movie')
    data=make_movie();a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_bytes(data)
    a.output.with_suffix('.json').write_text(json.dumps({'scope':'synthetic poll stream, not a recorded TAS or tick-aligned input contract','sha256':hashlib.sha256(data).hexdigest(),'game':'GALE01','input_records':10000,'controller_mask':1,'rtc_seconds':0x386d4380,'pattern':'four neutral poll records, four X poll records, repeated; sticks centered, triggers zero','header_frame_and_tick_counts':'synthetic bounds, not measurements','movie_source':'https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/Core/Movie.h'},indent=2)+'\n')
if __name__=='__main__':main()
