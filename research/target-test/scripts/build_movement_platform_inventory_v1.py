#!/usr/bin/env python3
"""Separate authored pass-through flags from observed grounded surface records."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from audit_gdb_inputs import BASE, digest, require
from inspect_assets import parse_dat
from project_reference_v1 import pinned_source
from audit_movement_route_v1 import audit


def inventory():
    path=BASE/'local/extracted/files/GrTPc.dat';data=path.read_bytes()
    require(digest(path)=='28e5f51396feca0d19e06f4628cc1a1bea85fbf3c9279c0848b33fcefc40ea82','Pichu stage asset changed')
    parsed=parse_dat(data);body=data[32:32+parsed['data_size']]
    roots={r['name']:r['data_offset'] for r in parsed['public_symbols']}
    col=roots['coll_data'];vertices,nv,lines,nl=struct.unpack_from('>IiIi',body,col)
    start,count=struct.unpack_from('>2h',body,col+16)
    require(0<=start<start+count<=nl and nl==87 and count==17,'Pichu floor inventory changed')
    floors=[]
    for i in range(start,start+count):
        hi,lo=struct.unpack_from('>2H',body,lines+16*i+12)
        floors.append(dict(line=i,high_flags=f'{hi:04x}',low_flags=f'{lo:04x}',
                           authored_platform=bool(lo&0x100)))
    require([f['line'] for f in floors if f['authored_platform']]==[16],'Authored platform selection changed')
    trial=BASE/'local/gdb-r21/movement-route-01';raw,summary=audit(trial)
    grounded={}
    for p in raw['movement_points']:
        core=bytes.fromhex(p['fighter_ranges']['core']);coll=bytes.fromhex(p['fighter_ranges']['collision'])
        if int.from_bytes(core[224:228],'big')!=0:continue
        line=int.from_bytes(coll[332:336],'big',signed=True)
        flags=coll[336:340].hex()
        record=grounded.setdefault(line,dict(line=line,ticks=[],stored_surface_flags=[]))
        record['ticks'].append(p['tick'])
        if flags not in record['stored_surface_flags']:record['stored_surface_flags'].append(flags)
    require(sorted(grounded)==[1,2,3],'First route grounded surface inventory changed')
    sources=['src/melee/mp/mplib.c','src/melee/mp/mpcoll.c','src/melee/mp/types.h',
             'src/melee/mp/forward.h','src/melee/ft/kinds/ftCommon/ftCo_Pass.c']
    evidence={str(path.relative_to(BASE)):digest(path),str(Path(__file__).resolve().relative_to(BASE)):digest(Path(__file__)),
              'scripts/inspect_assets.py':digest(BASE/'scripts/inspect_assets.py')}
    for name in ('result.json','rsp-events.json','input.dtm','executed-runner.ps1'):
        p=trial/name;evidence[str(p.relative_to(BASE))]=digest(p)
    return dict(schema_version=1,status='platform_fixture_preparation_not_platform_drop_validation',
        asset_sha256=digest(path),authored_floor_flags=floors,first_route_grounded_surfaces=list(grounded.values()),
        first_route_audit=summary['status'],source_commit='800752fd81d8d6765fc2dc48584e3ded7f353289',
        pinned_source_sha256={s:hashlib.sha256(pinned_source(s)).hexdigest() for s in sources},
        next_action='Use a grounded movement fixture for acceleration/stop. To qualify Pass separately, reach an eligible live floor, read groundCollLine[floor.index].x0->lo_flags, and satisfy the actual input/timer predicate before observing floor_skip and the Pass transition.',
        limits=['Authored flags identify line 16 as a candidate. Live map-line flags can be modified; this is not proof of current reachability or eligibility.',
                'The first route only stands on surfaces 1, 2 and 3; their stored SurfaceData flags are retained separately from live MapLine low flags.',
                'A moving solid platform is not automatically a pass-through platform. A down press without live eligibility does not test successful Pass.',
                'No platform-drop movie or runtime is executed by this script. The first movement capture has passed its control audit; its delayed repeat is separate.'],
        evidence_sha256=evidence)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    require(not args.output.exists(),'Preserve platform preparations')
    result=inventory()
    with args.output.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(status=result['status'],authored_platform_lines=[16],observed_grounded_lines=[r['line'] for r in result['first_route_grounded_surfaces']]),indent=2))
