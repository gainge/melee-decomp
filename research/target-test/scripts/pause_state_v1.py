"""Source-bound fields in pause scene reads; offsets follow DOL loads/stores."""
import struct
from audit_gdb_inputs import require
from project_reference_v1 import unhex


def states(raw):
    require([p['tick'] for p in raw['pause_points']]==list(range(154,173)),'Pause state coverage')
    out=[]
    for p in raw['pause_points']:
        tick=p['tick'];d=unhex(p['scene_state'],76);r=raw['samples'][tick-1]
        paused=155<=tick<168;mask='000000000082fffa' if paused else '0000000000000000'
        require(d[16:20]==bytes((2,2,0,0)) if paused else d[16:20]==bytes(4),'Pause flag transition differs')
        require(d[32:40].hex()==d[40:48].hex()==mask,'Pause cached/applied mask transition differs')
        require(int(p['pause_menu_slot'],16)==(0 if paused else 99),'Pause menu transition differs')
        require(d[:12].hex()==r['finish'],'Pause snapshot counter association differs')
        out.append({'tick':tick,'pause_flags':d[16],'cached_mask':d[32:40].hex(),'mask':mask,
            'match_frame':int(r['gameplay']['match'][72:80],16),'scene_counters':list(struct.unpack('>3I',d[:12])),
            'pause_menu_slot':int(p['pause_menu_slot'],16)})
    for p in raw['scheduler_points']:
        require(p['mask_pointer']=='80479d80' and p['mask']==out[p['tick']-154]['mask'],'Scene mask/scheduler snapshot binding differs')
    if raw['observation']=='Trace':
        for p in raw['invocation_events']:
            pred=int(p['counters'][:8],16)
            mask=(int(p['registers']['1f'],16)<<32)|int(p['registers']['1e'],16)
            require(mask==(0x82fffa if 154<=pred<167 else 0),'Latched scheduler mask differs from pause phase')
    return out
