#!/usr/bin/env python3
"""Bound authentic integrated landing/Wait and shared effect RNG lifetime."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from prepare_assets import Archive
from prepare_effect import convert_effect
from prepare_status import convert_status
from prepare_wait import convert_wait
from test_integrated_tick import expected_order


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable',type=Path,default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--asset-root',type=Path,required=True)
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[3]
    payload,metadata=convert_wait(args.asset_root)
    status,timing=convert_status(args.asset_root)
    effect,effect_metadata=convert_effect(args.asset_root)
    pc=Archive((args.asset_root/'PlPc.dat').read_bytes())
    aj=(args.asset_root/'PlPcAJ.dat').read_bytes()
    ftroot=pc.public('ftDataPichu');table=pc.pointer(ftroot+12)
    pcd=payload.index(b'BTTPCD1\0');pcbody=pcd+116
    ajbody=payload.index(b'BTTMAJ1\0')+12
    graphs={}
    for msid in (35,2):
        row=pc.read(table+msid*24,'6I')
        archive=Archive(aj[row[1]:row[1]+row[2]])
        tree=archive.public(pc.string(pc.pointer(table+msid*24)))
        nodes=archive.pointer(tree+12);tracks=archive.pointer(tree+16)
        counts=archive.read(nodes,'46b')
        graphs[msid]={'row':list(row),'tree':tree,'nodes':nodes,'tracks':tracks,
                     'node_count':46,'track_count':sum(counts),'frames':archive.read(tree+8,'f')[0],
                     'segment_sha256':hashlib.sha256(aj[row[1]:row[1]+row[2]]).hexdigest(),
                     'stream0':archive.pointer(tracks+8)}
    reference=root/'research/target-test/local/gdb-r21/transition-01/result.json'
    assert digest(reference)=='074ef9ff3a5caf3dea1999dcfa090138c3f46298b58c664fe13f813d5fdd95a4'
    captured=json.loads(reference.read_text())['samples'][:60]
    cases=[];rejected={}
    with tempfile.TemporaryDirectory(prefix='btt-landing-') as directory:
        directory=Path(directory)
        package=directory/'startup.btt';intro=directory/'intro.btt';fx=directory/'effect.btt'
        package.write_bytes(payload);intro.write_bytes(status);fx.write_bytes(effect)
        command=[str(args.executable.resolve()),str(package),'60','--integrated-landing-probe',
                 f'--status-package={intro}',f'--effect-package={fx}','--seed=1']

        def run():
            return subprocess.run(command,text=True,capture_output=True,timeout=30)

        for seed in (1,749031168):
            command[-1]=f'--seed={seed}'
            result=run()
            assert result.returncode==0 and not result.stderr,(result.returncode,result.stderr)
            records=[json.loads(line) for line in result.stdout.splitlines()]
            initial=records[:6];ticks=[];transitions=[];diagnostics=[]
            expected=sorted(expected_order()+[[15,11,8],[15,12,8]])
            cursor=6
            while cursor<len(records):
                row=records[cursor]
                if 'integrated_tick' not in row:
                    (transitions if 'motion_transition' in row else diagnostics).append(row)
                    cursor+=1;continue
                tick,counters,banner,course,procs,motion,particles=records[cursor:cursor+7]
                cursor+=7;n=tick['integrated_tick']
                action=29 if n<25 else (42 if n<55 else 14)
                assert tick['motion_id']==action and tick['anim_frame']==(n%8 if n<25 else (n-25 if n<55 else n-55))
                assert tick['floor_index']==(-1 if n<25 else 3) and tick['ground_or_air']==(1 if n<25 else 0)
                assert tick['input_disabled'] and not tick['hud_enabled']
                assert tick['scene_frames']==tick['scene_phase']==tick['match_outcome']==tick['timer_seconds']==tick['timer_subframes']==0
                assert counters['scene_counters']==[n,0,n] and counters['proc_mask']==0
                assert banner['startup_status'][0]['frame']==n and not banner['startup_status'][1]['live']
                assert procs['proc_order']==expected and len(expected)==129
                assert course['target_count']==course['remaining_target_count']==10
                assert course['maps']==[{'id':0,'frame':0},{'id':1,'frame':n},{'id':2,'frame':n}]
                assert all(t['position']==t['parent_position'] and t['floor']==-1 and t['motion']==0 and t['hurt_state']==0 for t in course['targets'])
                assert motion['anim_id']==(20 if n<25 else (35 if n<55 else 2)) and motion['ik_flags']==0 and motion['blend']==(0 if n<55 else 6)
                assert motion['duration']==(8 if n<25 else (30 if n<55 else 180))
                assert motion['floor_flags']==0
                count=0 if n<25 or n>=43 else (min(12,(n-24)*3) if n<40 else (43-n)*3)
                assert particles['particles']==particles['children']==count
                assert particles['generators']==int(25<=n<43)
                expected_draws=12 if n<25 else (18+3*(n-25) if n<=28 else 27+min(n-28,15))
                assert particles['rng_draws']==expected_draws
                ticks.append({'fighter_scene':tick,'counters_mask':counters,'status':banner,'course':course,'procedures':procs,'motion':motion,'effect':particles})
            assert len(ticks)==60
            assert len(diagnostics)==2 and diagnostics[0]['first_platform_carry'] and diagnostics[1]['first_platform_matrices']
            assert diagnostics[0]['before']==ticks[24]['fighter_scene']['position']
            assert diagnostics[0]['remapped']+[0]==ticks[25]['fighter_scene']['position']
            assert [(t['action'],t['submotion'],t['floor'],t['callbacks_installed']) for t in transitions]==[(42,35,3,True),(14,2,3,True)]
            comparison={}
            if seed==749031168:
                for name,refname in [('motion_id','action'),('anim_frame','animation'),('position','position'),('self_velocity','velocity'),('rng_seed','rng')]:
                    differences=[]
                    for n,row in enumerate(ticks,1):
                        value=row['fighter_scene'][name]
                        native=(f'{value:08x}' if name in ('motion_id','rng_seed') else struct.pack('>f' if name=='anim_frame' else '>3f',*([value] if name=='anim_frame' else value)).hex())
                        guest=captured[n-1]['rng'] if name=='rng_seed' else captured[n-1]['gameplay']['fighter'][refname]
                        if native!=guest: differences.append({'tick':n,'native_bits':native,'guest_bits':guest})
                    comparison[name]={'bitwise_equal_ticks':60-len(differences),'first_divergence':differences[0] if differences else None,'differences':differences}
                assert all(comparison[k]['first_divergence'] is None for k in ('motion_id','anim_frame','self_velocity','rng_seed'))
                assert comparison['position']['first_divergence'] is None,comparison['position']['first_divergence']
                assert ticks[-1]['fighter_scene']['rng_seed']==0x28f780a2
            cases.append({'initial_seed':seed,'startup_records':initial,'motion_transitions':transitions,'diagnostics':diagnostics,'completed_ticks':ticks,'reference_comparison':comparison,'exit_code':0})

        command[-1]='--seed=1'
        mutations=[]
        for msid,g in graphs.items():
            base=ajbody+g['row'][1]+32
            mutations += [(f'motion{msid}_node_count',base+g['nodes'],'>B',255,'invalid Pichu Fall node graph count'),
                          (f'motion{msid}_terminator',base+g['nodes']+46,'>B',0,'invalid Pichu Fall node graph or track total'),
                          (f'motion{msid}_track_length',base+g['tracks'],'>H',0,'invalid Pichu Fall track descriptor'),
                          (f'motion{msid}_track_pointer',base+g['tracks']+8,'>I',0xffffffff,'invalid Pichu Fall track descriptor'),
                          (f'motion{msid}_stream',base+g['stream0'],'>B',0,'unsupported animation opcode')]
        landing_cmd=pc.pointer(table+35*24+12);wait_cmd=pc.pointer(table+2*24+12)
        mutations += [('landing_command',pcbody+landing_cmd,'>I',0xdc000408,'invalid Pichu Landing command'),
                      ('landing_end',pcbody+landing_cmd+12,'>I',0x04000001,'invalid Pichu Landing command'),
                      ('wait_command_consistency',pcbody+wait_cmd,'>I',0x08000015,'scene Wait script disagrees with typed package'),
                      ('ik_bone',pcbody+29344,'>B',46,'invalid Pichu IK bone or length'),
                      ('ik_zero_length',pcbody+29344+4,'>I',0,'invalid Pichu IK bone or length'),
                      ('ik_nan_length',pcbody+29344+12,'>I',0x7fc00000,'invalid Pichu IK bone or length')]
        for name,offset,fmt,value,message in mutations:
            damaged=bytearray(payload);struct.pack_into(fmt,damaged,offset,value);package.write_bytes(damaged)
            result=run();assert result.returncode==2 and message in result.stderr,(name,result.returncode,result.stderr)
            rejected[name]=result.stderr.strip()
        damaged=bytearray(payload);struct.pack_into('<I',damaged,pcd+20+22*4,0);struct.pack_into('>I',damaged,pcbody+ftroot+0x58,0);package.write_bytes(damaged)
        result=run();assert result.returncode==2 and 'IK descriptor outside archive or root changed' in result.stderr
        rejected['ik_null_root']=result.stderr.strip();package.write_bytes(payload)
        for name,offset,fmt,value,message in [
            ('fx_bank_count',12+1032,'>I',591,'invalid common effect roots/bank'),
            ('fx_hook_alias',12+1036+150*4,'>I',9624,'unsupported effect hook identity'),
            ('fx_kind',12+10648+8,'>I',4,'unsupported landing generator/script'),
            ('fx_lifetime',12+10648+4,'>H',0,'unsupported landing generator/script'),
            ('fx_script',12+10708,'>B',0,'unsupported landing generator/script'),
            ('fx_palette',12+655168+22,'>H',1,'unsupported effect texture metadata')]:
            damaged=bytearray(effect);struct.pack_into(fmt,damaged,offset,value);fx.write_bytes(damaged)
            result=run();assert result.returncode==2 and message in result.stderr,(name,result.returncode,result.stderr)
            rejected[name]=result.stderr.strip()
        fx.write_bytes(effect+b'x');result=run();assert result.returncode==2 and 'invalid effect package size' in result.stderr
        rejected['fx_trailing_data']=result.stderr.strip();fx.write_bytes(effect)
        # Converter must reject a raw hook alias before host allocation.
        raw=bytearray((args.asset_root/'EfCoData.dat').read_bytes());struct.pack_into('>I',raw,32+1036+150*4,9624)
        (directory/'EfCoData.dat').write_bytes(raw)
        try: convert_effect(directory)
        except ValueError as error:
            assert 'hook identity changed' in str(error);rejected['converter_hook_alias']=str(error)
        else: raise AssertionError('raw hook alias accepted')
        command[2]='85';result=run();assert result.returncode==2 and 'landing probe stops before intro completion' in result.stderr
        boundary={'requested_ticks':85,'exit_code':2,'diagnostic':result.stderr.strip(),'scope':'intentional checkpoint bound; no claimed unsupported runtime call after tick60'}

    build=json.loads((args.executable.parent/'build-report.json').read_text())
    hashes=build['source_sha256'].copy();hashes[str(Path(__file__).relative_to(root))]=digest(Path(__file__))
    for name,value in hashes.items(): assert digest(root/name)==value,f'stale source hash: {name}'
    report={'checkpoint':'original integrated Pichu floor contact, Landing, neutral Wait and shared landing effect RNG lifecycle',
            'build':{'sanitized':build['sanitized'],'compiler':build['compiler']},
            'command':f'{args.executable} PACKAGE 60 --integrated-landing-probe --status-package=STATUS --effect-package=EFFECT --seed=SEED',
            'observed_seed_cases':cases,'checkpoint_boundary':boundary,'motion_graphs':graphs,'effect_asset':effect_metadata,
            'startup_timing_asset':timing,'package_sha256':hashlib.sha256(payload).hexdigest(),
            'assets':{name:digest(args.asset_root/name) for name in ('GrTPc.dat','ItCo.usd','TyDatai.usd','PdPm.dat','PlCo.dat','PlPc.dat','PlPcNr.dat','PlPcAJ.dat','IfAll.usd','EfCoData.dat')},
            'corruption_rejections':rejected,'source_sha256':hashes,
            'regression_reference':{'path':str(reference.relative_to(root)),'sha256':digest(reference),'calibrated_initial_seed':749031168,'scope':'60 exact action/animation/position/velocity/RNG states; calibrated12-draw seed is not menu/profile parity'},
            'adaptations':['typed real Landing/Wait FigaTree graphs and host8byte CmdUnion cells preserve guest4byte words; opcode55 gfx uses typed bitfields, raw scripts retained and checked',
                           'original command RNG, async queue/flush, generator constructor/emission, particle interpreter and deletion run; only texture/render output absent, authenticated palette0 and nonmatching AppSRT hook guards',
                           'bounded source particle/generator pool bootstrap and original two priority15 procedures installed before stepping; renderer/AppSRT initialization omitted for this unattached callback-free graph',
                           'original player/rumble guards retained; feedback output omitted; sourceSFX70 bank mapping/pitch/playback sink retains original no-RNG branch',
                           'source-backed common scale/crowd/x58 foot descriptor; grounded IK natural flags0 branch runs; active footsolve unsupported and slope stack layout uses explicit line_len_sqrt',
                           'original MSL trig coefficients/reduction/polynomial, explicit original Hermite f32 FMAs, and SDK PS MultVec multiply/FMA/add order restored from paired numeric capture; concat remains C alternative',
                           'existing fixed due-period/shared mask/sourceOnFrame scheduler adapter and headless render counter exclusion remain'],
            'limits':['60 completed ticks, authentic floor3 Landing25 and Wait55; no input enable/OnStart/Go/HUD/timer activation before intro85',
                      'position parity is verified for the declared60-tick fixture after source MSL trig, Hermite FMA and PS MultVec numeric restoration; other math/poses remain qualified by focused coverage',
                      'exact60 action/animation/velocity/RNG regression is bounded to calibrated seed and retained transition01 input/startup qualification; no general search/frame-exact/throughput claim',
                      'nonempty crowd categories, alternate material sound/FX, other particle graphs/callbacks, active foot IK, moves and result paths retain explicit unsupported guards']}
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'seed_cases':len(cases),'completed_ticks':60,'Landing_tick':25,'Wait_tick':55,'corruption_rejections':len(rejected),'first_position_divergence':None}))


if __name__=='__main__': main()
