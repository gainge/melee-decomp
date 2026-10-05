#!/usr/bin/env python3
"""Controller-driven KneeBend/JumpF and X release through140 integrated gameplay ticks."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import subprocess
import tempfile

from prepare_wait import convert_wait
from prepare_status import convert_status
from prepare_effect import convert_effect
from prepare_assets import Archive

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'reference'))
from capture import CAPTURE_ROOT
from retained_target import MODE, parse_stdout


def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path): return json.loads(path.read_text(encoding='utf-8-sig'))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable',type=Path,default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--asset-root',type=Path,required=True)
    parser.add_argument('--report',type=Path)
    args=parser.parse_args();root=Path(__file__).resolve().parents[3]
    payload,metadata=convert_wait(args.asset_root);status,timing=convert_status(args.asset_root,failure=True);effect,fx_metadata=convert_effect(args.asset_root, fighter='pichu')
    refs=[CAPTURE_ROOT/run/'result.json' for run in ('state-edge-control-01','held-replay-02')]
    pins=['8ef30c06fd3a852fcc8d64fe2b9d9baeab3b8a5fc02bd8d0c05d5aeeb302d6bf','c041262bbd4cd8550531279856d40b1e7b8cd4154b3668b6be056833861b7aa1']
    for path,pin in zip(refs,pins): assert digest(path)==pin
    cases=[];rejections={}
    with tempfile.TemporaryDirectory(prefix='btt-intro-') as directory:
        directory=Path(directory);paths=[directory/name for name in ('startup.btt','status.btt','effect.btt')]
        for path,data in zip(paths,(payload,status,effect)):path.write_bytes(data)
        timeline=directory/'controller.btt'
        def record(tick,port,button,axes=(0.,)*6):return struct.pack('<3I6f',tick,port,button,*axes)
        controller=b'BTTINP1\0'+struct.pack('<I',2)+record(126,0,1024)+record(136,0,0)
        timeline.write_bytes(controller)
        command=[str(args.executable.resolve()),str(paths[0]),'140',MODE,f'--controller-timeline={timeline}',f'--status-package={paths[1]}',f'--effect-package={paths[2]}','--seed=1']
        def run():return subprocess.run(command,capture_output=True,text=True,timeout=30)
        for seed in (1,749031168):
            command[-1]=f'--seed={seed}';result=run()
            assert result.returncode==0 and not result.stderr,(result.returncode,result.stderr)
            startup_rows,groups,diagnostics,errors=parse_stdout(result.stdout);ticks=[]
            assert not errors,errors
            transitions=[r for r in diagnostics if 'motion_transition' in r]
            for tick,control,counters,banner,course,procs,motion,particles in groups:
                n=tick['integrated_tick']
                assert n==len(ticks)+1 and tick['motion_id']==(29 if n<25 else 42 if n<55 else 14 if n<126 else 24 if n<129 else 25)
                assert tick['anim_frame']==(n%8 if n<25 else n-25 if n<55 else n-55 if n<126 else n-126 if n<129 else n-129)
                assert tick['floor_index']==(-1 if n<25 else 3) and tick['ground_or_air']==(1 if n<25 or n>=129 else 0)
                assert tick['input_disabled']==(n<85) and tick['hud_enabled']==(n>=124)
                assert tick['scene_frames']==tick['timer_subframes']==max(0,n-124)
                assert tick['scene_phase']==tick['match_outcome']==tick['timer_seconds']==0
                assert counters['scene_counters']==[n,0,n] and counters['proc_mask']==0 and counters['on_frame_due']
                assert control['controller_button']==(1024 if 126<=n<=135 else 0)
                assert control['controller_pressed']==(1024 if n==126 else 0) and control['controller_released']==(1024 if n==136 else 0)
                assert control['controller_records_applied']==(0 if n<126 else 1 if n<136 else 2)
                assert control['zako_live']==(n>=85) and control['zako_updates']==max(0,n-85)
                assert control['zako_iterations']==81*max(0,n-85)
                if n>=85:
                    assert {k:control[k] for k in ('zako_entry_count','zako_first_id','zako_last_id','zako_sentinel','zako_empty_descriptor','zako_enabled','zako_cursor')}=={'zako_entry_count':81,'zako_first_id':32,'zako_last_id':111,'zako_sentinel':-1,'zako_empty_descriptor':True,'zako_enabled':True,'zako_cursor':0}
                entries={e['entry']:e for e in banner['startup_status']};intro,go=entries[3],entries[4]
                assert intro['live']==(n<85) and intro['frame']==(n if n<85 else 0) and intro['active_animation']==(n<85)
                assert go['live']==(85<=n<124) and go['frame']==(n-84 if 85<=n<124 else 0) and go['active_animation']==(85<=n<124)
                assert intro['start_callback_run'] and go['start_callback_run']==(n>=85)
                assert course['target_count']==course['remaining_target_count']==10 and len(course['targets'])==10
                assert course['maps']==[{'id':0,'frame':0},{'id':1,'frame':n},{'id':2,'frame':n}]
                assert all(t['position']==t['parent_position'] and t['floor']==-1 and t['motion']==0 and t['hurt_state']==0 for t in course['targets'])
                assert motion['anim_id']==(20 if n<25 else 35 if n<55 else 2 if n<126 else 15 if n<129 else 16) and motion['ik_flags']==0 and motion['floor_flags']==0
                expected_draws=12 if n<25 else 18+3*(n-25) if n<=28 else 27+min(n-28,15)
                if n<132:assert particles['rng_draws']==expected_draws
                if 43<=n<=130:assert particles['particles']==particles['generators']==particles['children']==0
                ticks.append({'fighter_scene':tick,'intro_control':control,'counters_mask':counters,'status':banner,'course':course,'procedures':procs,'motion':motion,'effect':particles})
            assert len(ticks)==140 and len(transitions)==4
            comparisons=[]
            if seed==749031168:
                for path in refs:
                    reference=load(path)
                    guests=[('control',reference['samples'])] if len(reference['samples'])==140 else [(arm['label'],reference['samples']+arm['samples']) for arm in reference['suffixes']]
                    for label,guest in guests:assert len(guest)==140
                    guest=guests[0][1]
                    for n,(native,capture) in enumerate(zip(ticks,guest),1):
                        assert all(arm[n-1]==capture for _,arm in guests),(path,n,'held suffix equality')
                        state=native['fighter_scene'];g=capture['gameplay'];f=g['fighter'];match=bytes.fromhex(g['match']);flags=bytes.fromhex(g['control']['flags'])
                        assert f['kind']=='00000017' and g['stage']=='00000038' and g['targets']=='000a000a'
                        assert struct.pack('>3f',*state['position']).hex()==f['position'],(path,n,'position')
                        assert struct.pack('>3f',*state['self_velocity']).hex()==f['velocity'],(path,n,'velocity')
                        assert struct.pack('>f',state['anim_frame']).hex()==f['animation'],(path,n,'animation')
                        assert f'{state["motion_id"]:08x}'==f['action'] and f'{state["rng_seed"]:08x}'==capture['rng']
                        assert state['input_disabled']==bool(flags[5]&8) and native['intro_control']['input_bytes']==g['control']['input']
                        assert state['hud_enabled']==bool(match[5]) and state['scene_phase']==match[0] and state['match_outcome']==match[8]
                        assert state['scene_frames']==int.from_bytes(match[36:40],'big') and state['timer_seconds']==int.from_bytes(match[40:44],'big') and state['timer_subframes']==int.from_bytes(match[44:46],'big')
                        guest_counters=struct.unpack('>3I',bytes.fromhex(capture['finish']))
                        assert [native['counters_mask']['scene_counters'][i] for i in (0,2)]==[guest_counters[i] for i in (0,2)]
                    comparisons.append({'path':str(path.relative_to(root)),'sha256':digest(path),'bitwise_equal_supported_ticks':140,'reference_arms':[label for label,_ in guests],'first_divergence':None})
            cases.append({'initial_seed':seed,'startup_records':startup_rows,'motion_transitions':transitions,'diagnostics':diagnostics,'completed_ticks':ticks,'reference_comparison':comparisons,'exit_code':0})
        # The transport is a bounded human-X interface, never fighter-state injection.
        good=controller
        malformed={
            'magic':(b'BADINP1\0'+good[8:],'invalid controller timeline magic'),
            'count':(good[:8]+struct.pack('<I',3)+good[12:],'invalid controller timeline count'),
            'truncated':(good[:-1],'invalid controller timeline count'),
            'trailing':(good+b'\0','invalid controller timeline count'),
            'order':(good[:12]+record(136,0,1024)+record(126,0,0),'invalid controller timeline tick order'),
            'duplicate':(good[:12]+record(126,0,1024)+record(126,0,0),'invalid controller timeline tick order'),
            'zero_tick':(good[:12]+record(0,0,1024)+record(136,0,0),'invalid controller timeline tick order'),
            'late_tick':(good[:12]+record(141,0,1024)+record(142,0,0),'invalid controller timeline tick order'),
            'port':(good[:12]+record(126,1,1024)+record(136,0,0),'unsupported controller timeline port'),
            'buttons':(good[:12]+record(126,0,1)+record(136,0,0),'unsupported controller timeline buttons'),
            'analog':(good[:12]+record(126,0,1024,(.5123,0,0,0,0,0))+record(136,0,0),'unsupported course stick quantization/direction'),
            'analog_nan':(good[:12]+record(126,0,1024,(float('nan'),0,0,0,0,0))+record(136,0,0),'unsupported controller timeline analog input')}
        for label,(data,diagnostic) in malformed.items():
            timeline.write_bytes(data);result=run()
            assert result.returncode==2 and diagnostic in result.stderr,(label,result.returncode,result.stderr)
            rejections[label]=result.stderr.strip()
        timeline.write_bytes(good)
        pcd=payload.index(b'BTTPCD1\0');pcbody=pcd+116
        for label,relative,encoding,value,diagnostic in [
            ('sfx_root',0x9600+0x4c,'>I',0,'fighter pointer slot disagrees with source body')]:
            damaged=bytearray(payload);struct.pack_into(encoding,damaged,pcbody+relative,value);paths[0].write_bytes(damaged);result=run()
            assert result.returncode==2 and diagnostic in result.stderr,(label,result.returncode,result.stderr)
            rejections[label]=result.stderr.strip()
        paths[0].write_bytes(payload)
        ajbody=payload.index(b'BTTMAJ1\0')+12
        pc=Archive((args.asset_root/'PlPc.dat').read_bytes());table=pc.pointer(pc.public('ftDataPichu')+12)
        graphs={};aj=(args.asset_root/'PlPcAJ.dat').read_bytes()
        for msid in (15,16):
            row=pc.read(table+msid*24,'6I');arc=Archive(aj[row[1]:row[1]+row[2]])
            # Archive public FigaTree name is the row's real relocated string.
            tree=arc.public(pc.string(row[0]))
            nodes=arc.pointer(tree+12);tracks=arc.pointer(tree+16);graphs[msid]={'row':list(row),'frames':arc.read(tree+8,'f')[0],'nodes':46,'tracks':sum(arc.read(nodes,'46b')),'public':pc.string(row[0]),'segment_sha256':hashlib.sha256(aj[row[1]:row[1]+row[2]]).hexdigest(),'command_offset':row[3]}
            base=ajbody+row[1]+32
            for suffix,offset,fmt,value,diagnostic in [('node',nodes,'>B',255,'invalid fighter Fall node graph count'),('terminator',nodes+46,'>B',0,'invalid fighter Fall node graph or track total'),('track_length',tracks,'>H',0,'invalid fighter Fall track descriptor'),('track_pointer',tracks+8,'>I',0xffffffff,'invalid fighter Fall track descriptor'),('stream',arc.pointer(tracks+8),'>B',0,'unsupported animation opcode')]:
                damaged=bytearray(payload);struct.pack_into(fmt,damaged,base+offset,value);paths[0].write_bytes(damaged);result=run()
                assert result.returncode==2 and diagnostic in result.stderr,(msid,suffix,result.returncode,result.stderr)
                rejections[f'motion{msid}_{suffix}']=result.stderr.strip()
        paths[0].write_bytes(payload)
        timeline.write_bytes(b'BTTINP1\0'+struct.pack('<I',0));result=run()
        assert result.returncode==0 and not result.stderr
        neutral=[json.loads(line) for line in result.stdout.splitlines()];neutral_ticks=[r for r in neutral if 'integrated_tick' in r]
        assert len(neutral_ticks)==140 and all(r['motion_id']==14 for r in neutral_ticks[55:])
        assert all(r['input_bytes']=='00'*80 for r in neutral if 'intro_control' in r)
        missing=command.copy();missing.pop(4);result=subprocess.run(missing,capture_output=True,text=True,timeout=30)
        assert result.returncode==2 and 'controller timeline required' in result.stderr
        rejections['missing_timeline']=result.stderr.strip()
        neutral_timeline={'completed_ticks':140,'action_at140':neutral_ticks[-1]['motion_id'],'last_state':neutral_ticks[-1],'source_input_history_zero':True}
    build=load(args.executable.parent/'build-report.json')
    assets={name:digest(args.asset_root/name) for name in ('GrTPc.dat','ItCo.usd','TyDatai.usd','PdPm.dat','PlCo.dat','PlPc.dat','PlPcNr.dat','PlPcAJ.dat','IfAll.usd','EfCoData.dat')}
    report={'checkpoint':'original controller-driven human KneeBend/JumpF/X-release through140 integrated ticks','build':{'sanitized':build['sanitized'],'compiler':build['compiler'],'executable':str(args.executable),'executable_sha256':digest(args.executable)},'command':f'{args.executable} PACKAGE 140 {MODE} --controller-timeline=TIMELINE --status-package=STATUS --effect-package=EFFECT --seed=SEED','observed_seed_cases':cases,'assets':assets,'package_sha256':{'startup':hashlib.sha256(payload).hexdigest(),'status':hashlib.sha256(status).hexdigest(),'effect':hashlib.sha256(effect).hexdigest()},'startup_timing_asset':timing,'new_adapter_and_asset_rejections':rejections,'neutral_empty_timeline':neutral_timeline,'timeline_layout':'BTTINP1 NUL,LEu32 count,ordered36-byte LE records(tick,port,button,sixf32 axes);hold last record;X only/port0/canonical neutral axes qualified','new_motion_graphs':graphs,'controller_timeline_sha256':hashlib.sha256(controller).hexdigest(),'supported_reference_fields':['all f32 position/selfvelocity/animation bits','action,kind,stage,target counts,RNG','all80 fighter input bytes,input_disabled','HUD,phase,outcome,matchframes,timerseconds/subframes','gameplay counters0/8'], 'adaptations':['timeline only publishes typed port0 Game/CopyStatus buttons and neutral analog before original sceneOnFrame/RunProcs;original fighter history and conditioning compute all80 input bytes','original KneeBend/Jump Enter,IASA,physics,collision run with real46-node AJ graphs:row15 real Landing figatree30frames/210tracks,row16 JumpF45frames/117tracks','typed host command cells preserve JumpF opcode17 SFX74,opcode2 frame2,opcode10 gfx402 and END;original interpreter dispatch/timers run','real PlPc x4C SFX scalars converted;original Jump voice helper naturally skips sentinel0x83D60;SFX74 bank0 translation preserves no-RNG branch with playback output omitted','original EfCo89 attached generator and full particle interpreter retain emission,size-randomization,live-child cleanup and shared RNG;texture/drawing omitted','original ftLib_EnableAllInput walker,Stage OnStart,Pichu NULL-descriptor grZako81-entry initialization/query loop,Ground priority10 and Go callback run in original scheduler order','existing bounded texture-output adapter now linked for scene opcode40;original timer/subroutine/return and x221E_b7 retained;Pichu callback-pair row23 is sourceNULL','generator update/iteration and input observations are read-only;all map/target/fighter procedures continue','shared neutral PadCopyStatus primitive and original DefaultVSGetPauser retail/TargetTest guard;unpaused human policy;qualified X-button timeline;pause behavior is excluded from MVP','fixed target-speed both-periods-due stepping retains original shared masks/OnFrame/counters;headless render counter remains0'], 'limits':['140 cold calibrated ticks for Xpress126/held126..135/release136 only;no menu/profile/poll-consumption or general frame-exact/search/throughput claim','presentation-only TObj/audio/render/UI/rumble/bonus output absent;any retained gameplay/timing/RNG calculations remain','pause/unpause,CPUcontrolled behavior,general item spawning/pickups and presentation fidelity are excluded from MVP;engine API linkage does not expand scope','other moves/results,nonempty enemy descriptors,effect graphs and active IK remain explicit unsupported branches;other SDK/MSL operations remain qualified by supported140-tick physics coverage'], 'next_slice':'supported fighter target interaction, snapshot branching and search;broader moves/short-hop/doublejump/results remain unqualified'}
    if args.report:args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'seed_cases':2,'completed_ticks':140,'input_enable_tick':85,'HUD_tick':124,'first_timer_tick':125,'new_rejections':len(rejections),'strict_reference_runs':2,'first_divergence':None}))


if __name__=='__main__':main()
