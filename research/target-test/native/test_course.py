#!/usr/bin/env python3
"""Verify original GrTPc/Mato startup, ten target constructors and RNG order."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from prepare_assets import Archive
from prepare_wait import convert_wait


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    payload, metadata = convert_wait(args.asset_root)
    source_path = args.asset_root / 'GrTPc.dat'
    source = Archive(source_path.read_bytes())
    footer = payload.index(b'BTTCOR1\0')
    head, size, reloc_count, param, items = struct.unpack_from('<5I', payload, footer+8)
    body_offset = footer+28+4*reloc_count
    body = payload[body_offset:body_offset+size]
    if (head, size, param, items) != (416, 198080, 67684, 67904):
        raise AssertionError('course package source identity changed')
    source_body = source_path.read_bytes()[32:32+size]
    relocations = list(struct.unpack_from('<'+'I'*reloc_count,payload,footer+28))
    assert body == source_body and relocations == sorted(source.relocations)
    map_table = source.pointer(head+8)
    mapping_table = source.pointer(head)
    pair_offset = source.pointer(mapping_table+4)
    assert pair_offset == 0 and mapping_table+4 in source.relocations
    assert [source.read(pair_offset+4*i,'2h') for i in range(10)] == [(11+i,199+i) for i in range(10)]
    article_record = source.pointer(items)
    assert source.read(article_record,'I') == (209,) and source.pointer(article_record+4)==70664
    item_footer=payload.index(b'BTTITC1\0')
    item_full,item_size,item_reloc_count,item_root=struct.unpack_from('<4I',payload,item_footer+8)
    item_body_offset=item_footer+24+4*item_reloc_count
    item_source_path=args.asset_root/'ItCo.usd'
    item_source=Archive(item_source_path.read_bytes())
    assert (item_full,item_size,item_reloc_count,item_root)==(2796232,48144,1234,16688)
    assert payload[item_body_offset:item_body_offset+item_size]==item_source_path.read_bytes()[32:32+item_size]
    assert list(struct.unpack_from('<'+'I'*item_reloc_count,payload,item_footer+24))==sorted(x for x in item_source.relocations if x<item_size)
    model2 = source.pointer(map_table+104)
    anim_table = source.pointer(map_table+104+4)
    anim_root = source.pointer(anim_table)
    # Root itself has no AObj; locate the first real FObj through the graph.
    def first_track(offset):
        if offset+8 in source.relocations:
            a = source.pointer(offset+8)
            if a+8 in source.relocations:
                return source.pointer(a+8)
        for slot in (offset,offset+4):
            if slot in source.relocations:
                result=first_track(source.pointer(slot))
                if result is not None:return result
        return None
    track = first_track(anim_root)
    assert track is not None
    boundary = ''
    rejected = {}
    seeded_states = {}
    with tempfile.TemporaryDirectory(prefix='btt-course-') as temporary:
        package = Path(temporary)/'course.btt'
        package.write_bytes(payload)
        command = [str(args.executable.resolve()),str(package),'1','--course-init-probe']
        result = subprocess.run(command,text=True,capture_output=True)
        if result.returncode!=0 or result.stderr.strip()!=boundary:
            raise AssertionError(f'course boundary failed: {result.returncode} {result.stderr} {result.stdout}')
        records=[json.loads(line) for line in result.stdout.splitlines()]
        assert len(records)==2
        observed,completion=records
        assert observed['joint_counts']==[8,7,21] and observed['tracks']==[0,10,18]
        assert observed['procs_per_map']==[3,3,3] and observed['target_candidates']==10
        assert observed['pre_fighter'] and observed['targets_created']==observed['target_count_field']==0
        assert observed['first_target_position']==[40,-62,0] and observed['first_target_slot']==199
        assert observed['stage_flags']==[0,1] and observed['collision_bindings']==10
        assert observed['display_refs_omitted']==17
        assert completion['course_init_complete'] and completion['pre_fighter']
        assert completion['targets_created']==completion['item_count']==10
        assert completion['target_count_fields']==[10,10]
        assert [target['slot'] for target in completion['targets']]==list(range(199,209))
        for target in completion['targets']:
            assert target['motion']==0 and target['animation']==-1 and target['floor']==-1
            assert target['scale']==1 and abs(target['hurt_scale']-6.6)<1e-6
            assert target['damage_multipliers']==[1,1,1] and target['facing']==0 and target['parent_bound']
            assert target['proc_priorities']==[0,1,4,5,9,11,12,13,14,16]
        spawn=metadata['target_stage']['spawn_world_position']
        assert all(abs(a-b)<1e-6 for a,b in zip(spawn,observed['spawn_position']))
        semantic=metadata['target_stage']['camera_and_death_semantic_positions']
        offset=semantic[148]
        assert all(abs(a-b)<1e-6 for a,b in zip(offset[:2],observed['camera_offset']))
        def f32(value):return struct.unpack('<f',struct.pack('<f',value))[0]
        death=[f32(min(semantic[151][0],semantic[152][0])-offset[0]),
               f32(max(semantic[151][0],semantic[152][0])-offset[0]),
               f32(min(semantic[151][1],semantic[152][1])-offset[1]),
               f32(max(semantic[151][1],semantic[152][1])-offset[1])]
        assert all(abs(a-b)<1e-5 for a,b in zip(death,observed['blast_zone']))
        for seed in (1,1234567):
            seeded=subprocess.run(command+[f'--seed={seed}'],text=True,capture_output=True)
            assert seeded.returncode==0 and seeded.stderr.strip()==boundary
            first,state=[json.loads(line) for line in seeded.stdout.splitlines()]
            next_seed=(seed*214013+2531011)&0xffffffff
            assert first['seed_before']==seed and first['seed_after']==next_seed
            assert first['facing']==(1 if next_seed>>31 else -1)
            expected=seed;facings=[]
            for _ in range(10):
                expected=(expected*214013+2531011)&0xffffffff
                facings.append(1 if expected>>31 else -1)
            assert state['seed_before']==seed and state['seed_after']==expected
            assert [target['initial_facing'] for target in state['targets']]==facings
            assert [target['position'] for target in state['targets']]==[target['position'] for target in completion['targets']]
            seeded_states[str(seed)]={'seed_after':state['seed_after'],'initial_facings':facings}
        malformed = {
            'body_size': (footer+12,'<I',size-1,'unsupported course archive layout'),
            'target_bone_out_of_tree': (body_offset+pair_offset,'>h',32,'invalid course semantic joint mapping'),
            'duplicate_target_slot': (body_offset+pair_offset+6,'>h',199,'invalid course semantic joint mapping'),
            'wrong_target_root': (body_offset+mapping_table,'>I',71100,'course semantic mapping root/count changed'),
            'zero_map_scale': (body_offset+model2+32,'>f',0.,'zero course joint scale'),
            'target_kind': (body_offset+article_record,'>I',208,'course Mato article identity changed'),
            'target_article_pointer': (body_offset+article_record+4,'>I',70668,'course Mato article identity changed'),
            'track_stream_pointer': (body_offset+track+16,'>I',size,'course relocated pointer outside body'),
            'animation_child_cycle': (body_offset+anim_root,'>I',anim_root,'course animation exceeds model tree'),
            'map_loop_flag': (body_offset+source.pointer(map_table+104+40),'B',0,'course animation loop flag changed'),
            'mato_attribute_flags': (body_offset+70400,'B',0,'invalid Mato attribute flags/scale'),
            'mato_spin_nan': (body_offset+70400+0xC,'>f',float('nan'),'nonfinite Mato spin speed'),
            'mato_scale_zero': (body_offset+70400+0x60,'>f',0.,'invalid Mato attribute flags/scale'),
            'mato_ecb_bottom': (body_offset+70400+0x24,'>f',2.,'invalid Mato ECB extents'),
            'mato_joint_instance': (body_offset+70316,'>I',0x1000,'unsupported Mato joint flags'),
            'mato_joint_spline': (body_offset+70316,'>I',0x4000,'unsupported Mato joint flags'),
            'mato_joint_zero_scale': (body_offset+70312+32,'>f',0.,'zero Mato joint scale'),
            'mato_hurt_count': (body_offset+70624,'>I',3,'invalid Mato hurt capsule count'),
            'mato_hurt_bone': (body_offset+70572,'>I',1,'invalid Mato hurt capsule bone'),
            'mato_hurt_scale': (body_offset+70572+28,'>f',0.,'invalid Mato hurt capsule scale'),
            'mato_state_script': (body_offset+70632+12,'>I',4,'course pointer missing relocation'),
            'itco_body_size': (item_footer+8,'<I',item_full-1,'invalid ItCo common package bounds'),
            'itco_relocation_high_byte': (item_footer+24,'<I',0x80000000,'invalid ItCo relocation'),
            'itco_public_pointer': (item_body_offset+item_root,'>I',768,'ItCo public pointer table identity changed'),
            'itco_lifetime': (item_body_offset+764+0x30,'>i',-1,'invalid ItCo lifetime/physics values'),
            'itco_floor_ray_nan': (item_body_offset+764+0xF4,'>f',float('nan'),'invalid ItCo lifetime/physics values'),
        }
        for name,(offset,fmt,value,message) in malformed.items():
            damaged=bytearray(payload);struct.pack_into(fmt,damaged,offset,value);package.write_bytes(damaged)
            check=subprocess.run(command,text=True,capture_output=True)
            if check.returncode!=2 or f'native: {message}' not in check.stderr or 'course_init_boundary' in check.stdout:
                raise AssertionError(f'{name} failed rejection: {check.returncode} {check.stderr}')
            rejected[name]=message
        # Keep all21 preorder animation nodes while moving the root's child
        # to its sibling edge, including a matching relocation-slot move.
        # Count-only graph validation would accept this wrong parent topology.
        damaged=bytearray(payload)
        child=source.pointer(anim_root)
        struct.pack_into('>I',damaged,body_offset+anim_root,0)
        struct.pack_into('>I',damaged,body_offset+anim_root+4,child)
        struct.pack_into('<I',damaged,footer+28+4*relocations.index(anim_root),anim_root+4)
        package.write_bytes(damaged)
        check=subprocess.run(command,text=True,capture_output=True)
        assert check.returncode==2 and 'course animation/model topology mismatch' in check.stderr
        rejected['same_count_animation_topology']='course animation/model topology mismatch'
    root=Path(__file__).resolve().parents[3]
    build=json.loads((args.executable.parent/'build-report.json').read_text())
    hashes=build['source_sha256'].copy()
    hashes['research/target-test/native/test_course.py']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    for path,digest in hashes.items():
        if hashlib.sha256((root/path).read_bytes()).hexdigest()!=digest:
            raise AssertionError(f'stale build source hash: {path}')
    report={
        'checkpoint':'original Pichu target-stage setup and all ten Mato constructors',
        'command':' '.join([command[0],'PACKAGE']+command[2:]),
        'exit_code':result.returncode,'stderr':result.stderr.strip(),
        'build':{'sanitized':build['sanitized'],
                 'scene_probe_link_exit_code':build['scene_probe_link']['returncode'],
                 'compiler_flags':build['scene_probe_link']['command'][:build['scene_probe_link']['command'].index('-Wl,--gc-sections')+1]},
        'verification_commands':[
            '.venv/bin/python research/target-test/native/build_skeleton.py',
            '.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize',
            '.venv/bin/python research/target-test/native/test_course.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/course-regression.json',
            'ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_course.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/target-constructor-validation.json',
        ],
        'observed':{'constructor_entry':observed,'course_complete':completion},
        'asset_sha256':hashlib.sha256(source_path.read_bytes()).hexdigest(),
        'item_common_asset':{'name':item_source_path.name,'asset_sha256':hashlib.sha256(item_source_path.read_bytes()).hexdigest(),
                            'full_body_bytes':item_full,'packaged_prefix_bytes':item_size,
                            'prefix_sha256':hashlib.sha256(payload[item_body_offset:item_body_offset+item_size]).hexdigest(),
                            'prefix_relocations':item_reloc_count,'public_offset':item_root},
        'course_body_sha256':hashlib.sha256(body).hexdigest(),'course_body_bytes':size,
        'course_relocation_count':reloc_count,'package_sha256':hashlib.sha256(payload).hexdigest(),
        'target_mapping':{'root_offset':model2,'pair_offset':pair_offset,'relocated_zero_is_valid':True,
                          'semantic_slots':list(range(199,209)),'live_animated_parent_preserved':True},
        'original_executed':['grTPichu_OnInit / Ground_InitTargetStage','Ground_GetStageGObj (0,1,2)',
            'Ground_801C34AC semantic binding','grMaterial_801C95C4 overlay reset','grMaterial_801C8B68 ID traversal',
            'grAnime_801C8138: descriptor SRT reset, clip0 track binding/request/animation',
            'Ground_InitMapColl / mpLib_800552B0 / mpLib_80055E9C / mpLib_80057424',
            'Ground_801C39C0 camera offsets/bounds','Ground_801C3BB4 blast bounds',
            'Ground_801C2D24 spawn lookup','it_8026B40C stage Article registration',
            'Item_80266F70 / Item_80266F3C / it_8027870C: real US common-data archive dispatch',
            'Item_80266FCC: Item/DynamicBoneTable/ItemLink allocators and counts/limits',
            'it_8026D018: item_freq=-1 branch suppresses random scheduler without RNG',
            'Ground_801C4210 all ten candidates/count writes and Ground_801C42AC NULL rain slots',
            'it_8027B5B0 / it_8026B684 / ftLib_GetOpponentsDir / HSD_Randi(2): ten pre-fighter draws and live semantic parent binding',
            'Item_80268B5C / Item_802674AC / Item_8026862C full constructor',
            'Item_80267978 / Item_80267AA8 / Item_802680CC / Item_802682F0 / Item_8026814C / Item_8026849C',
            'it_8027163C / Item_80268560: one real hurt capsule and NULL dynamics',
            'Item_80267130: state/position/ECB/velocity/damage/collision resets and it_8027B0C4 attack identity',
            'mpColl_SetECBSource_Fixed / mpColl_80043670 / mpCheckMultiple: actual floor ray against original initialized geometry',
            'ItUnkHoldKind / gm_8017E068 / fn_8017DF28: Target Test returns -1, initialized damage multiplier stays1',
            'Item_8026A810 / it_802D84F8 / it_8027B730 / it_802D8554',
            'Item_80268E5C initial state0: source anim_id=-1, animation removed, commandNULL, real Mato callbacks installed',
            'Item_802676F4: actual item counter increment after construction'],
        'adaptations':['bounded pre-Stage_Init asset/runtime collision-array preload; full Stage_802251E8/8022524C not executed',
            'typed64bit map_head mappings, all3 model/AnimJoint trees and clip0 FObj descriptors; streams retain original bytes',
            'GroundParam/StageParam scalars typed from source; this standalone helper slice reads source y=1 and does not execute full Stage init',
            'BE StageCallbacks flags0xc0000000 normalized to host b0/b1; b2=false preserves no-camera branch',
            'grAnime_801C752C only supports reached JObj loop command and preserves source recursion/AObj flag writes',
            '17 raw map display refs and one raw Mato display DObj omitted; actual JObj SRT/hierarchy and original gameplay allocation/setup retained',
            'real Mato Article, 0x84 ItemAttr with explicit GameCube bitfield conversion, one hurt descriptor/model JObj typed; source NULL dynamics preserved',
            'full-size typed ItemStateArray storage contains the one real NULL row; only source Mato state0/anim_id=-1 allowed by explicit wrapper, unsupported state/animation fails',
            'real ItCo.usd first48144 body bytes/1234 relocations preserved; reached ItemCommonData/extra record and colanim row0 typed',
            'character Article pointer array has all118 typed host slots; unreachable Article graphs and common/Pokemon arrays remain opaque behind the Mato constructor guard',
            'signed native_item_frequency uses original gmvs field-read body; corrects decomp bool signature verified against original offline DOL',
            'course and scene rule getters share original gmvs controller storage; bounded rule preload retains item_freq=-1 and source external stage0x31',
            'scheduler storage extends original plink maximum8 to9 and proc-list stride9 to10 for real item plink9',
            'existing efAsync_QueueFlush retains source empty-queue fast path, rejects active effects; no effects/RNG skipped on this branch',
            'debug display reads retain source zero-initialized BSS; no debug rendering executes'],
        'item_frequency_dol_evidence':{'dol_sha1':'08e0bf20134dfcb260699671004527b2d6bb1a45',
            'address':'0x8016AE80','byte_count':20,'words':['3c608047','3863b6a0','886324d3','7c630774','4e800020'],
            'instructions':['lis r3,0x8047','addi r3,r3,-0x4960','lbz r3,0x24d3(r3)','extsb r3,r3','blr'],
            'conclusion':'signed item_freq byte returned unchanged, without bool normalization; offline DOL review, no Dolphin capture'},
        'limits':['no fighter created in course probe; no target damage/destruction/result or gameplay tick executed',
            'ten source target-facing RNG draws complete before fighters; seed1->3750785579; later fighter CPU draws are checked in the separate integrated startup probe',
            'three original map procedures registered each; scheduler not run; source map animation callbacks retained',
            'original map collision refresh precedes clip0 animation per on_init source order; subsequent scheduled moving-joint refresh has not run',
            'standalone scene-start regression still uses its historical pre-init and is not integrated with this target setup',
            'it_8027870C publishes the typed118-entry character Article array; this standalone course mode creates no fighter or Pichu registrations',
            'full stage initialization is covered by the separate integrated startup probe; startup input-enable timing remains pending'],
        'first_unsupported_service':None,
        'next_slice':'run original integrated startup callback timing and scheduler gameplay ticks after the separate unified initialization checkpoint',
        'corruption_rejections':rejected,'seed_cases':seeded_states,'source_sha256':hashes,
    }
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'checkpoint':report['checkpoint'],'exit_code':result.returncode,
                      'first_unsupported_service':report['first_unsupported_service'],
                      'corruption_cases':len(rejected),'targets_created':completion['targets_created'],
                      'seed_after':completion['seed_after']}))

if __name__=='__main__':main()
