#!/usr/bin/env python3
"""Convert the supplied route commands to a candidate DTM; timing is unqualified."""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from make_transition_movie import BASE_SHA256,NEUTRAL
SOURCE_SHA256='773970c370aafc7a91be3fe8fde9c426540f6f561893b0d73d2cb810cde3f6b3'
BITS={'A':2,'B':4,'X':8,'Y':16,'Z':32,'L':1024,'R':2048,'S':1}

def build(base,source,poll=3900):
    if hashlib.sha256(base).hexdigest()!=BASE_SHA256 or hashlib.sha256(source).hexdigest()!=SOURCE_SHA256:raise ValueError('Pinned navigation/route source required')
    commands=[json.loads(line.strip().rstrip(',').replace('{','[').replace('}',']')) for line in source.decode().splitlines() if line.strip().startswith('{')]
    if len(commands)!=39 or sum(c[1] for c in commands)!=362:raise ValueError('Unexpected route command coverage')
    records=[];expanded=[]
    for c in commands:
        kind,count=c[:2];buttons='';axes=[128]*4
        if kind=='all':buttons=c[2];axes=c[3:]
        elif kind in ('left','right'):axes[0]=c[2]
        elif kind in ('up','down'):axes[1]=c[2]
        elif kind!='idle':raise ValueError('Unsupported route command')
        if len(axes)!=4 or any(type(x)!=int or not 0<=x<=255 for x in axes):raise ValueError('Invalid axes')
        bits=sum(BITS[x] for x in buttons)
        record=struct.pack('<H6B',0x4000|bits,0,0,*axes)
        records.extend([record]*(count*2));expanded.extend([{'buttons':buttons,'axes':axes}]*count)
    begin=256+poll*8;end=begin+len(records)*8
    if base[begin:end]!=NEUTRAL*len(records):raise ValueError('Would overwrite non-neutral navigation')
    result=base[:begin]+b''.join(records)+base[end:]
    return result,{'schema_version':1,'status':'candidate_requires_consumed_input_and_start_alignment','source_sha256':SOURCE_SHA256,'base_sha256':BASE_SHA256,
        'movie_sha256':hashlib.sha256(result).hexdigest(),'first_poll':poll,'polls_per_command_entry':2,'commands':commands,'expanded_entries':expanded,
        'limitations':['No starting savestate or golden result supplied.','Two movie polls per command entry is a candidate schedule; actual raw input defines tick alignment.','Axes are copied as bytes, analog triggers zero, no injected origin correction; verify consumed input.','No Lua, cheats, gameplay writes or forced target counts used.']}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists() or a.output.with_suffix('.json').exists():raise ValueError('Preserve existing movie/recipe')
    data,recipe=build(a.base.read_bytes(),a.source.read_bytes());a.output.write_bytes(data);a.output.with_suffix('.json').write_text(json.dumps(recipe,indent=2)+'\n')
    print('Prepared candidate route',recipe['movie_sha256'])

if __name__=='__main__':main()
