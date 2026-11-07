"""Qualification of registered DTM captures and strict case export."""
from definitions import setup_for
import json
from pathlib import Path
import struct

from dtm_intake import ROOT, artifact, canonical, load_request, read_json, require, sha, verify, write_bundle
from validation_contracts import validate
from retained_cases import core_fields
from retained_target import reference_core, native_core

LINUX_RUNNER = 'dtm-gameplay-linux-v1'
REFERENCE = 'reference-core.json.gz'   # a case's decoded reference trace (earlier cases: reference-core.json)
LINUX_SOURCES = ('capture_gameplay.py', 'dolphin_linux.py', 'boot_movie.py')
GAME_SHA256 = '0de05981a34156b9cedcef73c73d4244ac05cf6149ab3c9cfed917698819e464'

BUTTONS = {1:4096,2:256,4:512,8:1024,16:2048,32:16,64:8,128:4,
           256:1,512:2,1024:64,2048:32}


def fields(row, native=False):
    out=core_fields(native_core(row) if native else reference_core(row))
    if native:
        items=sorted(row[4]['items'],key=lambda i:(i['kind'],i['creation_serial']))
        identities=[n for i in items for n in (i['kind'],i['creation_serial'],i['motion']&0xffffffff)]
        values=[struct.pack('>f',v).hex() for i in items for v in
                (*i['position'],*i['self_velocity'],i['facing'],i['scale'])]
        targets=sorted(row[4]['targets'],key=lambda t:t['slot'])
        slots=[t['slot'] for t in targets]
        positions=[struct.pack('>f',v).hex() for t in targets for v in t['position']]
        motion=row[6]
        floor=row[0]['floor_index']
        flags=motion['floor_flags']
        normal=[struct.pack('>f',v).hex() for v in motion['floor_normal']]
    else:
        headers=sorted([bytes.fromhex(i['header']) for i in row['entities']],
                       key=lambda h:(int.from_bytes(h[16:20],'big'),int.from_bytes(h[28:32],'big')))
        identities=[int.from_bytes(h[o:o+4],'big') for h in headers for o in (16,28,36)]
        values=[h[o:o+4].hex() for h in headers for o in (76,80,84,64,68,72,44,56)]
        targets=sorted([i for i in row['entities'] if 'target_slot' in i],key=lambda i:i['target_slot'])
        slots=[i['target_slot'] for i in targets]
        positions=[i['header'][2*o:2*o+8] for i in targets for o in (76,80,84)]
        collision=bytes.fromhex(row['gameplay']['collision'])
        floor=int.from_bytes(collision[0x14c:0x150],'big',signed=True)
        flags=int.from_bytes(collision[0x150:0x154],'big')
        normal=[collision[o:o+4].hex() for o in (0x154,0x158,0x15c)]
    out.update(fighter_state(row, native))
    out.update(entity_inventory={'type':'u32_array','value':identities},
               entity_state={'type':'f32_bits_array','value':values},
               target_slots={'type':'u32_array','value':slots},
               target_positions={'type':'f32_bits_array','value':positions},
               floor_index={'type':'i32','value':floor},floor_flags={'type':'u32','value':flags},
               floor_normal={'type':'f32_bits_array','value':normal})
    return out


def fighter_state(row, native=False):
    """Per-tick fighter fields captured by dtm-gameplay-v5 (empty for older captures).

    Facing, ground/air state, ground and animation speed, percent, hitlag, jump
    counts and the fp+221A hitlag/fast-fall bits locate a first divergence
    inside a move before it reaches position or action. The runner also records
    command variables, but they are not required: until an action writes them
    they hold stale heap bytes from before the fighter existed (0x4a4a4a4a and
    earlier allocations' data), which a host heap cannot reproduce.
    """
    if native:
        motion,state=row[6],row[0]
        f32=lambda v:struct.pack('>f',v).hex()
        values=dict(facing=f32(motion['facing']),ground_or_air=state['ground_or_air'],
                    ground_velocity=f32(motion['ground_velocity']),frame_speed=f32(motion['frame_speed']),
                    percent=f32(motion['percent']),hitlag_frames=f32(motion['hitlag_frames']),
                    jumps_used=motion['jumps_used'],
                    hitlag_fall_flags=motion['hitlag_fall_flags'])
    else:
        state=row['gameplay'].get('state')
        if state is None:
            return {}
        air=bytes.fromhex(state['air'])
        jumps=bytes.fromhex(state['jumps'])
        values=dict(facing=state['facing'],ground_or_air=int.from_bytes(air[0:4],'big'),
                    ground_velocity=air[12:16].hex(),frame_speed=state['frame_speed'],
                    percent=state['percent'],hitlag_frames=state['hitlag_frames'],
                    jumps_used=[jumps[0],jumps[1]],
                    hitlag_fall_flags=bytes.fromhex(row['gameplay']['control']['flags'])[2]&0x78)
    types=dict(facing='f32_bits',ground_or_air='u32',ground_velocity='f32_bits',frame_speed='f32_bits',
               percent='f32_bits',hitlag_frames='f32_bits',jumps_used='u32_array',
               hitlag_fall_flags='u32')
    return {name:{'type':types[name],'value':value} for name,value in values.items()}


def sdk_sample(packed, origin):
    """Observed envelope: SDK spec5/analog mode3, connected ordinary GC pad.

    DTM bytes are emulator values, not SDK signed sticks. The SDK subtracts its
    calibrated origin and saturates. SI mode3 omits analog A/B channels, even
    though MovieManager sets those channels in the emulator pad structure.
    Reset/disc/origin requests need their actual error/update observations.
    """
    flags,left,right,x,y,cx,cy=struct.unpack('<H6B',packed)
    require(not flags&0x3000, 'reset/disc event in gameplay')
    if not flags&0x4000:
        return bytes(10)+b'\xff'
    require(not flags&0x8000, 'controller origin request at sampled SDK boundary needs qualification')
    buttons=sum(value for bit,value in BUTTONS.items() if flags&bit)
    axes=[max(-128,min(127,value-128-int.from_bytes(origin[i+2:i+3],'big',signed=True)))&255
          for i,value in enumerate((x,y,cx,cy))]
    return buttons.to_bytes(2,'big')+bytes(axes)+bytes([
        max(0,left-origin[6]), max(0,right-origin[7]), 0, 0, 0])


def input_mapping(capture, movie):
    require(capture['startup']['serial_mode_spec']=='0000030000000005', 'unsupported SI mode/spec')
    require(capture.get('raw_productions'), 'capture lacks raw production observations; use gameplay runner v2')
    events=[(p['sequence'],'produce',p) for p in capture['raw_productions']]
    events += [(r['consumption_sequence'],'consume',r) for r in capture['samples']]
    require(len({e[0] for e in events})==len(events), 'duplicate input event sequence')
    slots={}; mapping=[];last_cursor=-1
    def merge(a,b):
        # Pre-observation queue history remains unknown until overwritten or
        # flushed. It may never become a qualified consumed input by merging.
        if a is None or b is None:
            return None
        raw=bytearray(b[0])
        for port in range(4):
            offset=12*port
            button=int.from_bytes(a[0][offset:offset+2],'big')|int.from_bytes(raw[offset:offset+2],'big')
            raw[offset:offset+2]=button.to_bytes(2,'big')
        return bytes(raw),a[1]+b[1]
    for sequence,kind,event in sorted(events):
        lib=bytes.fromhex(event['pad_lib']);num,read,write,count,mode=lib[:5]
        base=int.from_bytes(lib[8:12],'big')
        require(num and read<num and write<num and count<=num and mode<=2,'invalid raw queue metadata')
        raw=bytes.fromhex(event['raw'])
        require(len(raw)==48,'invalid raw controller sample')
        if kind=='produce':
            cursor=event['movie']['payload_byte']
            require(cursor%32==0 and 32<=cursor<=len(movie)-256 and cursor>=last_cursor,
                    'unrecognized four-port playback cursor/order')
            last_cursor=cursor
            start=cursor//8-4
            origin=bytes.fromhex(event['origin'])
            for port in range(4):
                packed=movie[256+8*(start+port):264+8*(start+port)]
                predicted=sdk_sample(packed,origin[12*port:12*port+12])
                require(predicted==raw[12*port:12*port+11],
                        f'SDK/movie mismatch at production {sequence}, port {port}')
            item=(raw,[{'production_sequence':sequence,'movie_indices':list(range(start,start+4))}])
            if count==num:
                if mode==2: continue
                if mode==0:
                    if num==1: item=merge(item,slots.get((base,write)))
                    else:
                        next_read=(read+1)%num
                        slots[base,next_read]=merge(slots.get((base,write)),slots.get((base,next_read)))
            slots[base,write]=item
        else:
            require(count>0, 'consumed empty input queue')
            selected=slots.get((base,read))
            require(selected is not None, f'unobserved input source at tick {event["tick"]}')
            require(all(selected[0][12*p:12*p+11]==raw[12*p:12*p+11] for p in range(4)),
                    f'raw queue source mismatch at tick {event["tick"]}')
            mapping.append({'scene_tick':event['tick'],'phase':'before_scene_tick','sources':selected[1]})
    require([m['scene_tick'] for m in mapping]==list(range(1,len(capture['samples'])+1)),
            'incomplete consumption interval')
    return mapping


class IncompleteReference(ValueError):
    pass


def displayed_centiseconds(subframes):
    """The result screen's (u8)(99.0f * subframes / 59.0f) (gm_1601.c). For
    subframes 0-59 the quotient is integral only at 0 and 59, so integer floor
    division equals the float truncation."""
    return 99*subframes//59


def qualified_rows(capture, endpoint):
    rows=capture['samples']
    if not rows or [r['tick'] for r in rows]!=list(range(1,len(rows)+1)):
        raise IncompleteReference('missing/duplicate scene observations')
    if endpoint['kind']=='bounded':
        if len(rows)<endpoint['tick']:
            raise IncompleteReference('incomplete bounded reference')
        rows=rows[:endpoint['tick']]
    elif (capture.get('terminal_outcome')!=endpoint['outcome'] or
          capture.get('terminal_tick')!=len(rows)):
        raise IncompleteReference('incomplete or unexpected terminal reference')
    core=[reference_core(r) for r in rows]
    if endpoint['kind']=='terminal':
        last=core[-1]
        require(last['timer_subframes']<60, 'invalid match subframe')
        require(last['match_frames']==last['timer_seconds']*60+last['timer_subframes'], 'timer/frame count disagree')
        if endpoint['outcome']==6:
            require(last['outcome']==6 and last['targets']==[10,0], 'terminal gameplay disagrees')
            require(last['timer_seconds']*100+displayed_centiseconds(last['timer_subframes'])==endpoint['expected_centiseconds'],
                    'observed completion time differs from expected time')
        else:
            require(last['outcome']==4 and last['targets'][0]==10 and last['targets'][1]>0,
                    'failure terminal gameplay disagrees')
    return rows,core


def expected_setup(request):
    """The pairing a request asks for: its own course, or a forced one (v3, v4)."""
    return (request['expected_setup'] if request['schema'] in ('btt.capture-request.v3','btt.capture-request.v4')
            else setup_for(request['character']))


def inspect_capture(request_path, capture_path):
    request=load_request(request_path)
    capture_path=Path(capture_path).resolve();folder=capture_path.parent
    capture=read_json(capture_path)
    if capture['status']!='observed' or not capture['runtime_closed']:
        raise IncompleteReference('capture did not finish cleanly')
    require(capture['stable_installation_unchanged'], 'changed runtime installation')
    require(capture['capture_request_sha256']==sha(Path(request_path).read_bytes()), 'capture request mismatch')
    if request['schema']=='btt.capture-request.v4':
        # Linux runtime: the result names its executed sources and the
        # runtime manifest; there is no save and no runner registry.
        require(capture.get('platform')=='linux' and capture['runner_version']==LINUX_RUNNER, 'unknown Linux runner')
        require((capture['runtime'],capture['runtime_manifest_sha256'])==
                (request['runtime']['identity'],request['runtime']['manifest_sha256']), 'Dolphin runtime mismatch')
        require(set(capture['executed'])=={'executed-'+n for n in LINUX_SOURCES}, 'incomplete executed sources')
        for filename,digest in capture['executed'].items():
            require(sha((folder/filename).read_bytes())==digest, f'capture artifact mismatch: {filename}')
        require(sha((folder/'input.dtm').read_bytes())==capture['movie_sha256'], 'capture artifact mismatch: input.dtm')
        require(capture['gecko']==request['gecko'], 'capture ran other gecko codes than requested')
        require(capture['iso_sha256']==GAME_SHA256, 'game image identity unverified')
    else:
        require(capture['dolphin_sha256']==request['runtime_sha256'], 'Dolphin identity mismatch')
        for filename,key in [('input.dtm','movie_sha256'),('executed-runner.ps1','script_sha256'),
                             ('executed-support.ps1','support_sha256'),('executed-observer.cs','observer_sha256')]:
            require(sha((folder/filename).read_bytes())==capture[key],f'capture artifact mismatch: {filename}')
        registry=json.loads((ROOT/'research/target-test/scripts/launch-probes.json').read_text())
        registered=registry['probes'].get(capture['runner_version'])
        require(registered is not None and registered['sha256']==capture['script_sha256'],
                'capture runner is not a registered immutable version')
        require(capture['initial_save_sha256']==capture['original_save_sha256_after'], 'initial save changed')
    movie=(folder/'input.dtm').read_bytes()
    require(sha(movie)==next(a['sha256'] for a in request['artifacts'] if a['role']=='movie'),'wrong replay movie')
    require(capture.get('game_md5')==request['movie']['game_md5'], 'game image identity unverified')
    require(capture['embedded_configuration']==request['movie']['configuration_hex'], 'movie configuration mismatch')
    setup=capture['gameplay']
    if request['schema'] in ('btt.capture-request.v3','btt.capture-request.v4'):
        require(capture.get('force_stage')==request.get('force_stage'), 'capture did not force the requested stage')
    expected=expected_setup(request)
    require((setup['ckind'],setup['ftkind'],setup['stage'],setup['controller'],setup.get('costume'))==tuple(expected[k] for k in ('selection','fighter','stage'))+('00',0),
            'incompatible observed fighter/course/controller')
    rows,core=qualified_rows(capture,request['endpoint'])
    mapping=input_mapping(capture,movie)[:len(rows)]
    return request,capture,rows,core,mapping


def build_case(request_path,capture_path,bounded_ticks=None):
    request,capture,rows,core,mapping=inspect_capture(request_path,capture_path)
    if bounded_ticks is not None:
        require(type(bounded_ticks) is int and 0<bounded_ticks<=len(rows), 'bounded clip exceeds qualified reference')
        rows,core,mapping=rows[:bounded_ticks],core[:bounded_ticks],mapping[:bounded_ticks]
        request=dict(request,endpoint={'kind':'bounded','tick':bounded_ticks,'outcome':None,'expected_centiseconds':None})
    capture_path=Path(capture_path).resolve();folder=capture_path.parent
    origin_id=request['id']+'-cold-origin-v2'
    if request['schema']=='btt.capture-request.v4':
        runtime=ROOT/'research/target-test/local/dolphin'/(capture['runtime']+'.json')
        artifacts=request['artifacts']+[artifact('boundary_observations',capture_path),
            {'role':'game','path':canonical(next((ROOT/'research/target-test/resources').glob('*.iso'))),'sha256':GAME_SHA256},
            {'role':'dolphin','path':canonical(runtime),'sha256':capture['runtime_manifest_sha256']},
            artifact('configuration',folder/'initial-config/Dolphin.ini')]
    else:
        artifacts=request['artifacts']+[artifact('boundary_observations',capture_path),
            {'role':'game','path':str(Path('C:/Users/gaing/Desktop/Gaming/ISOs/Super Smash Bros. Melee (USA) (v1.02).iso')),'sha256':capture['game_sha256']},
            {'role':'dolphin','path':capture['stable_executable'],'sha256':capture['dolphin_sha256']},
            {'role':'save','path':canonical(ROOT/'research/target-test/local/captures/route-aligned-02/User/GC/MemoryCardA.USA.raw'),'sha256':capture['initial_save_sha256']},
            artifact('configuration',folder/'initial-config/Dolphin.ini')]
    limits=['Native gameplay support is independent of reference qualification.',
            'Core, floor summaries and entity inventory/state observed per tick; detailed contacts/joints remain unqualified.']
    kind='generated_cold_boot' if request['schema']=='btt.capture-request.v4' else 'clock_cold_boot'
    origin={'schema':'btt.origin.v2','id':origin_id,'kind':kind,'qualification':'qualified',
            'setup':expected_setup(request),
            'initialization':{'seed':int(capture['before_course_setup']['rng'],16),
                              'seed_phase':'before_scene_init','recipe':request['id'],'clock':request['movie']['clock']},
            'boundary':{'coordinate':'scene_tick','tick':0,'phase':'before_scene_init'},
            'artifacts':artifacts,'limits':limits}
    inputs={'schema':'btt.input.v2','representation':'observed_sdk_pad','coordinate':'scene_tick','sampling':'samples',
            'startup':{k:capture['startup'][k] for k in ('pad_lib','master','copy','game')},
            'records':[{'index':r['tick'],'raw':r['raw']} for r in rows],'consumption':mapping}
    trace={'schema':'btt.trace.v1','origin_id':origin_id,'phase':'completed_scene_tick','coordinate':'scene_tick',
           'observations':[{'tick':i,'fields':fields(row)} for i,row in enumerate(rows,1)]}
    endpoint={'kind':request['endpoint']['kind'],'tick':len(rows),'outcome':request['endpoint']['outcome']}
    case_id=request['id']+(f'-through-{bounded_ticks}' if bounded_ticks is not None else '')
    case={'schema':'btt.case.v2','id':case_id,'origin':origin,'input':inputs,'artifacts':artifacts,
          'requirements':[{'field':name,'type':field['type'],'ticks':list(range(1,len(rows)+1))}
                          for name,field in trace['observations'][0]['fields'].items()],
          'endpoint':endpoint,'expected_centiseconds':request['endpoint']['expected_centiseconds'],'limits':limits}
    for doc in (case,trace):validate(doc)
    return case,trace


def import_reference(request_path,capture_path,output,bounded_ticks=None):
    case,trace=build_case(request_path,capture_path,bounded_ticks)
    write_bundle(output,{'case.json':case,REFERENCE:trace})
    return case
