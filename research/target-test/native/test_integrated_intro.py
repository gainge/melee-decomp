#!/usr/bin/env python3
"""Original intro/OnStart/Go completion with125 simultaneous neutral gameplay ticks."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from prepare_wait import convert_wait
from prepare_status import convert_status
from prepare_effect import convert_effect
from test_integrated_tick import expected_order


def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path): return json.loads(path.read_text(encoding='utf-8-sig'))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable',type=Path,default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--asset-root',type=Path,required=True)
    parser.add_argument('--report',type=Path)
    args=parser.parse_args();root=Path(__file__).resolve().parents[3]
    payload,metadata=convert_wait(args.asset_root);status,timing=convert_status(args.asset_root);effect,fx_metadata=convert_effect(args.asset_root)
    refs=[root/'research/target-test/local/gdb-r21'/run/'result.json' for run in ('transition-01','stable-neutral-01')]
    pins=['074ef9ff3a5caf3dea1999dcfa090138c3f46298b58c664fe13f813d5fdd95a4','527d380f1e0e260de587c0d93dd8c7522f72b83c37d4760ef0c9092403e889ec']
    for path,pin in zip(refs,pins): assert digest(path)==pin
    cases=[];rejections={}
    with tempfile.TemporaryDirectory(prefix='btt-intro-') as directory:
        directory=Path(directory);paths=[directory/name for name in ('startup.btt','status.btt','effect.btt')]
        for path,data in zip(paths,(payload,status,effect)):path.write_bytes(data)
        command=[str(args.executable.resolve()),str(paths[0]),'125','--integrated-intro-probe',f'--status-package={paths[1]}',f'--effect-package={paths[2]}','--seed=1']
        def run():return subprocess.run(command,capture_output=True,text=True,timeout=30)
        for seed in (1,749031168):
            command[-1]=f'--seed={seed}';result=run()
            assert result.returncode==0 and not result.stderr,(result.returncode,result.stderr)
            rows=[json.loads(x) for x in result.stdout.splitlines()];ticks=[];transitions=[];diagnostics=[];cursor=6
            base=sorted(expected_order()+[[15,11,8],[15,12,8]])
            while cursor<len(rows):
                row=rows[cursor]
                if 'integrated_tick' not in row:
                    (transitions if 'motion_transition' in row else diagnostics).append(row);cursor+=1;continue
                tick,control,counters,banner,course,procs,motion,particles=rows[cursor:cursor+8];cursor+=8;n=tick['integrated_tick']
                assert n==len(ticks)+1 and tick['motion_id']==(29 if n<25 else 42 if n<55 else 14)
                assert tick['anim_frame']==(n%8 if n<25 else n-25 if n<55 else n-55)
                assert tick['floor_index']==(-1 if n<25 else 3) and tick['ground_or_air']==(1 if n<25 else 0)
                assert tick['input_disabled']==(n<85) and tick['hud_enabled']==(n>=124)
                assert tick['scene_frames']==tick['timer_subframes']==int(n==125)
                assert tick['scene_phase']==tick['match_outcome']==tick['timer_seconds']==0
                assert counters['scene_counters']==[n,0,n] and counters['proc_mask']==0 and counters['on_frame_due']
                assert control['input_bytes']=='00'*80
                assert control['zako_live']==(n>=85) and control['zako_updates']==max(0,n-85)
                assert control['zako_iterations']==81*max(0,n-85)
                if n>=85:
                    assert {k:control[k] for k in ('zako_entry_count','zako_first_id','zako_last_id','zako_sentinel','zako_empty_descriptor','zako_enabled','zako_cursor')}=={'zako_entry_count':81,'zako_first_id':32,'zako_last_id':111,'zako_sentinel':-1,'zako_empty_descriptor':True,'zako_enabled':True,'zako_cursor':0}
                intro,go=banner['startup_status']
                assert intro['live']==(n<85) and intro['frame']==(n if n<85 else 0) and intro['active_animation']==(n<85)
                assert go['live']==(85<=n<124) and go['frame']==(n-84 if 85<=n<124 else 0) and go['active_animation']==(85<=n<124)
                assert intro['start_callback_run'] and go['start_callback_run']==(n>=85)
                order=base.copy()
                if n>=85:order.append([10,5,3])
                if n==85:order.append([0,14,14]) # Original inserted Go executes same pass.
                if n>=86:order.append([0,4,2])
                if n==125:order.remove([0,14,14])
                assert procs['proc_order']==sorted(order),(n,procs)
                assert course['target_count']==course['remaining_target_count']==10 and len(course['targets'])==10
                assert course['maps']==[{'id':0,'frame':0},{'id':1,'frame':n},{'id':2,'frame':n}]
                assert all(t['position']==t['parent_position'] and t['floor']==-1 and t['motion']==0 and t['hurt_state']==0 for t in course['targets'])
                assert motion['anim_id']==(20 if n<25 else 35 if n<55 else 2) and motion['ik_flags']==0 and motion['floor_flags']==0
                expected_draws=12 if n<25 else 18+3*(n-25) if n<=28 else 27+min(n-28,15)
                assert particles['rng_draws']==expected_draws
                if n>=43:assert particles['particles']==particles['generators']==particles['children']==0
                ticks.append({'fighter_scene':tick,'intro_control':control,'counters_mask':counters,'status':banner,'course':course,'procedures':procs,'motion':motion,'effect':particles})
            assert len(ticks)==125 and len(transitions)==2 and len(diagnostics)==2
            comparisons=[]
            if seed==749031168:
                for path in refs:
                    guest=load(path)['samples'][:125];assert len(guest)==125
                    for n,(native,capture) in enumerate(zip(ticks,guest),1):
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
                    comparisons.append({'path':str(path.relative_to(root)),'sha256':digest(path),'bitwise_equal_supported_ticks':125,'first_divergence':None})
            cases.append({'initial_seed':seed,'startup_records':rows[:6],'motion_transitions':transitions,'diagnostics':diagnostics,'completed_ticks':ticks,'reference_comparison':comparisons,'exit_code':0})
        # These newly reached opcode40 operands must be checked even when texture playback is omitted.
        pcd=payload.index(b'BTTPCD1\0');pcbody=pcd+116;sub=payload.index(b'BTTSUB1\0')+12
        targets={};offset=sub
        for _ in range(2):
            source,length=struct.unpack_from('<2I',payload,offset);targets[source]=offset+8;offset+=8+length
        for label,value in [('texture_index',0xa2080801),('texture_frame',0xa2000803)]:
            damaged=bytearray(payload)
            for source,offset in targets.items():
                struct.pack_into('>I',damaged,offset,value);struct.pack_into('>I',damaged,pcbody+source,value)
            paths[0].write_bytes(damaged);result=run()
            assert result.returncode==2 and 'unsupported Wait texture animation output' in result.stderr,(label,result.returncode,result.stderr)
            rejections[label]=result.stderr.strip()
        paths[0].write_bytes(payload);command[2]='126';result=run()
        assert result.returncode==2 and 'at most 125 completed ticks' in result.stderr
        rejections['unsupported_tick_extension']=result.stderr.strip()
    build=load(args.executable.parent/'build-report.json');sources=dict(build['source_sha256']);sources[str(Path(__file__).relative_to(root))]=digest(Path(__file__))
    for path,value in sources.items():assert digest(root/path)==value,path
    assets={name:digest(args.asset_root/name) for name in ('GrTPc.dat','ItCo.usd','TyDatai.usd','PdPm.dat','PlCo.dat','PlPc.dat','PlPcNr.dat','PlPcAJ.dat','IfAll.usd','EfCoData.dat')}
    report={'checkpoint':'original integrated intro/OnStart/Go/input/HUD/timer with125 neutral ticks','build':{'sanitized':build['sanitized'],'compiler':build['compiler'],'executable':str(args.executable),'executable_sha256':digest(args.executable)},'command':f'{args.executable} PACKAGE 125 --integrated-intro-probe --status-package=STATUS --effect-package=EFFECT --seed=SEED','observed_seed_cases':cases,'source_sha256':sources,'assets':assets,'package_sha256':{'startup':hashlib.sha256(payload).hexdigest(),'status':hashlib.sha256(status).hexdigest(),'effect':hashlib.sha256(effect).hexdigest()},'startup_timing_asset':timing,'new_operand_boundary_rejections':rejections,'supported_reference_fields':['all f32 position/selfvelocity/animation bits','action,kind,stage,target counts,RNG','all80 fighter input bytes,input_disabled','HUD,phase,outcome,matchframes,timerseconds/subframes','gameplay counters0/8'], 'adaptations':['original ftLib_EnableAllInput walker,Stage OnStart,Pichu NULL-descriptor grZako81-entry initialization/query loop,Ground priority10 and Go callback run in original scheduler order','existing bounded texture-output adapter now linked for scene opcode40;original timer/subroutine/return and x221E_b7 retained;Pichu callback-pair row23 is sourceNULL','generator update/iteration and input observations are read-only;all map/target/fighter procedures continue','shared neutral PadCopyStatus primitive and original DefaultVSGetPauser retail/TargetTest guard;unpaused neutral human policy only;pause behavior is excluded from MVP','fixed target-speed both-periods-due stepping retains original shared masks/OnFrame/counters;headless render counter remains0'], 'limits':['125 cold calibrated neutral ticks only;no menu/profile/poll-consumption or general frame-exact/search/throughput claim','presentation-only TObj/audio/render/UI/rumble/bonus output absent;any retained gameplay/timing/RNG calculations remain','pause/unpause,CPUcontrolled behavior,general item spawning/pickups and presentation fidelity are excluded from MVP;engine API linkage does not expand scope','other moves/results,nonempty enemy descriptors,effect graphs and active IK remain explicit unsupported branches;other SDK/MSL operations remain qualified by supported125-tick physics coverage'], 'next_slice':'bounded input-enabled gameplay/action coverage and TargetTest completion/failure timing; no acceptance of unsupported moves/results'}
    if args.report:args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'seed_cases':2,'completed_ticks':125,'input_enable_tick':85,'HUD_tick':124,'first_timer_tick':125,'new_rejections':len(rejections),'strict_reference_runs':2,'first_divergence':None}))


if __name__=='__main__':main()
