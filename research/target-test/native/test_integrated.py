#!/usr/bin/env python3
"""Verify the shared course path's original stage/item/fighter startup state before its first tick."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

from prepare_assets import Archive
from prepare_effect import convert_effect
from prepare_stage import convert_stage
from prepare_status import convert_status
from prepare_wait import convert_wait
from retained_target import MODE, parse_stdout


def lcg(seed):
    return (seed * 214013 + 2531011) & 0xffffffff


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    payload, metadata = convert_wait(args.asset_root)
    course_footer = payload.index(b'BTTCOR1\0')
    _, size, reloc_count, param, _ = struct.unpack_from('<5I', payload, course_footer+8)
    course_body = course_footer+28+4*reloc_count
    item_footer = payload.index(b'BTTITC1\0')
    _, _, item_reloc_count, _ = struct.unpack_from('<4I', payload, item_footer+8)
    item_body = item_footer+24+4*item_reloc_count
    aux_footer = payload.index(b'BTTINI1\0')
    toy_size, player_size = struct.unpack_from('<2I', payload, aux_footer+8)
    toy_body = aux_footer+16
    player_body = toy_body+toy_size
    assert (size, param, toy_size, player_size) == (198080, 67684, 19144, 392)
    for name, start, length in [('TyDatai.usd', toy_body, toy_size), ('PdPm.dat', player_body, player_size)]:
        original = (args.asset_root/name).read_bytes()
        assert payload[start:start+length] == original[32:32+length]
    cases = []
    rejected = {}
    with tempfile.TemporaryDirectory(prefix='btt-integrated-') as directory:
        directory = Path(directory)
        package = directory/'startup.btt'
        status, effect, neutral = directory/'status.btt', directory/'effect.btt', directory/'controller.btt'
        status.write_bytes(convert_status(args.asset_root, failure=True)[0])
        effect.write_bytes(convert_effect(args.asset_root, fighter='pichu')[0])
        neutral.write_bytes(b'BTTINP1\0' + struct.pack('<I', 0))
        # The initial-fall state is the shared course path's startup before its first tick.
        command = [str(args.executable.resolve()), str(package), '1', MODE, f'--controller-timeline={neutral}',
                   f'--status-package={status}', f'--effect-package={effect}', '--seed=1']
        for initial_seed in (1, 0x12345678):
            package.write_bytes(payload)
            command[-1] = f'--seed={initial_seed}'
            result = subprocess.run(command, text=True, capture_output=True)
            if result.returncode or result.stderr:
                raise AssertionError(f'integrated startup failed: {result.returncode} {result.stderr} {result.stdout}')
            records, groups, _, errors = parse_stdout(result.stdout)
            assert not errors and len(groups) == 1, errors

            def record(key):
                return next(row for row in records if key in row)
            entry, course, ready = record('course_init_boundary'), record('course_init_complete'), record('integrated_course_ready')
            rng, onload, fighter = record('integrated_rng_trace'), record('integrated_stage_onload_complete'), record('Fighter_Create_completed')
            seed = initial_seed
            expected_seeds = []
            for _ in range(12):
                seed = lcg(seed)
                expected_seeds.append(seed)
            assert rng['integrated_rng_trace'] == [
                {'kind': 1 if i < 10 else 2, 'seed': value}
                for i, value in enumerate(expected_seeds)]
            assert ready['integrated_course_ready'] and ready['stage_external'] == 49 and ready['stage_internal'] == 56
            assert ready['toy_display_id'] == -1 and ready['toy_runtime_category_flags'] == 4
            assert ready['typed_character_registry_count'] == 118 and ready['input_tick_period'] == 675000 and ready['ALDYakuAll_assignment_checked']
            assert ready['seed_before_stage'] == initial_seed and ready['seed_after_targets'] == expected_seeds[9]
            assert entry['joint_counts'] == [8,7,21] and entry['tracks'] == [0,10,18]
            assert entry['procs_per_map'] == [3,3,3] and entry['collision_bindings'] == 10
            assert entry['camera_offset'] == [0.282714993,36.441925]
            assert entry['blast_zone'] == [-205.388336,182.653748,-159.560669,139.132385]
            assert course['course_init_complete'] and course['pre_fighter']
            assert course['targets_created'] == course['item_count'] == 10 and course['target_count_fields'] == [10,10]
            assert [t['slot'] for t in course['targets']] == list(range(199,209))
            assert [t['initial_facing'] for t in course['targets']] == [1 if ((s>>16)*2//65536) else -1 for s in expected_seeds[:10]]
            for target in course['targets']:
                assert target['parent_bound'] and target['motion'] == 0 and target['animation'] == -1 and target['facing'] == 0
                assert target['damage_multipliers'] == [1,1,1] and abs(target['hurt_scale']-6.6) < 1e-6
                assert target['proc_priorities'] == [0,1,4,5,9,11,12,13,14,16]
            assert onload['integrated_stage_onload_complete'] and not onload['scheduler_stepped'] and not onload['input_enable_callback_run']
            assert onload['runtime_collision_joints'] == 12 and onload['collision_refresh_proc_priority'] == 4
            assert fighter['Fighter_Create_completed'] and fighter['Fall_transition_completed'] and fighter['Fall_entry_completed']
            assert fighter['motion_id'] == 29 and fighter['anim_id'] == 20 and fighter['anim_frame'] == 0
            assert fighter['Fall_nodes'] == 46 and fighter['Fall_tracks_bound'] == 113 and fighter['anim_duration'] == 8
            assert fighter['floor_index'] == -1 and fighter['ground_or_air'] == 1 and fighter['self_velocity'] == [0,0,0]
            assert fighter['input_disabled'] and fighter['action_callbacks_installed'] and not fighter['action_callbacks_executed']
            assert fighter['model_scale'] == [0.5,0.5,0.5] and fighter['player_state'] == 2
            assert fighter['rng_seed_before_CPU'] == expected_seeds[9] and fighter['rng_seed_after_CPU'] == fighter['rng_seed_final'] == expected_seeds[11]
            assert fighter['cpu_floor_ray_hit'] and fighter['cpu_floor_ray_index'] == 3
            for value, expected in zip(fighter['position'], metadata['target_stage']['spawn_world_position']):
                assert abs(value-expected) < 1e-6
            cases.append({'initial_seed': initial_seed, 'records': records, 'exit_code': result.returncode})
        command[-1] = '--seed=1'
        mutations = [
            ('stage_parameter_count', course_body+param+0xb4, '>I', 2, 'invalid GrTPc StageParam identity/count'),
            ('stage_external_kind', course_body+67584, '>I', 56, 'invalid GrTPc StageParam identity/count'),
            ('fixed_camera_flag', course_body+param+0x4c, '>I', 2, 'invalid GroundParam fixed-camera flag'),
            ('fixed_camera_nan', course_body+param+0x50, '>I', 0x7fc00000, 'nonfinite course descriptor scalar'),
            ('character_unrelocated_pointer', item_body+20324, '>I', 19040, 'invalid ItCo character Article pointer'),
            ('character_pointer_oob', item_body+20168, '>I', 0xffffffff, 'invalid ItCo relocation'),
            ('random_state_nonnull', item_body+19576, '>I', 1, 'unsupported initial RandomPokemon state graph'),
            ('random_model_count', item_body+19564, '>I', 2, 'unsupported initial RandomPokemon model/hurt graph'),
            ('random_hurt_scale', item_body+19896+28, '>I', 0x40000000, 'unsupported RandomPokemon hurt capsule'),
            ('toy_main_sentinel', toy_body+10548, '>I', 0, 'invalid TrophyData main sentinel/ID'),
            ('toy_diff_sentinel', toy_body+10764, '>I', 0, 'invalid TrophyData different sentinel/ID'),
            ('toy_scalar_nan', toy_body+8, '>I', 0x7fc00000, 'nonfinite TrophyData scalar'),
            ('toy_skip_sentinel', toy_body+10802, '>H', 0, 'invalid trophy US exclusion list'),
            ('player_relocated_zero_root', player_body+388, '>I', 4, 'PdPm relocated zero root changed'),
            ('auxiliary_body_size', aux_footer+8, '<I', toy_size-1, 'invalid startup auxiliary size'),
        ]
        for name, offset, fmt, value, message in mutations:
            damaged = bytearray(payload)
            struct.pack_into(fmt, damaged, offset, value)
            package.write_bytes(damaged)
            result = subprocess.run(command, text=True, capture_output=True)
            if result.returncode != 2 or message not in result.stderr:
                raise AssertionError(f'{name} failed rejection: {result.returncode} {result.stderr}')
            rejected[name] = message
        source = Archive((args.asset_root/'GrTPc.dat').read_bytes())
        relocations = sorted(source.relocations)
        damaged = bytearray(payload)
        struct.pack_into('<I', damaged, course_footer+28+4*relocations.index(param+0xb0), param+0xac)
        package.write_bytes(damaged)
        result = subprocess.run(command, text=True, capture_output=True)
        assert result.returncode == 2 and 'course pointer missing relocation' in result.stderr
        rejected['stage_parameter_missing_relocation'] = 'course pointer missing relocation'
        for name in ('GrTPc.dat','ItCo.usd','TyDatai.usd','PdPm.dat'):
            shutil.copyfile(args.asset_root/name, directory/name)
        toy_source = bytearray((directory/'TyDatai.usd').read_bytes())
        archive = Archive(toy_source)
        public_table = 32+archive.size+4*archive.info['relocation_count']
        index = next(i for i,row in enumerate(archive.info['public_symbols']) if row['name']=='tyInitModelTbl')
        struct.pack_into('>I', toy_source, public_table+8*index, 36)
        (directory/'TyDatai.usd').write_bytes(toy_source)
        try:
            convert_stage(directory)
        except ValueError as error:
            assert str(error) == 'unsupported startup auxiliary public root'
        else:
            raise AssertionError('wrong Toy public root accepted')
        rejected['converter_wrong_public_root'] = 'unsupported startup auxiliary public root'
    build = json.loads((args.executable.parent/'build-report.json').read_text())
    reference = root/'research/target-test/experiments/pichu-initialization.json'
    first = json.loads(reference.read_text())['runs']['navigation-05']['result']['samples'][0]['fighter']
    ref_pos = struct.unpack('>3f',bytes.fromhex(first['position']))
    spawn = metadata['target_stage']['spawn_world_position']
    assert first['action']=='0000001d' and ref_pos[0]==spawn[0] and abs(ref_pos[1]-(spawn[1]-0.11))<0.002
    report = {
        'checkpoint': 'original integrated Pichu stage/item/fighter initialization before startup callback',
        'command': ' '.join([command[0], 'PACKAGE']+command[2:]),
        'build': {'sanitized': build['sanitized'], 'compiler': build['compiler'], 'scene_probe_link_exit_code': build['scene_probe_link']['returncode']},
        'verification_commands': [
            '.venv/bin/python research/target-test/native/build_skeleton.py',
            '.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize',
            '.venv/bin/python research/target-test/native/test_integrated.py --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-integrated-startup-checkpoint.json',
            'ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_integrated.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/integrated-startup-validation.json',
        ] + [
            f'{"ASAN_OPTIONS=detect_leaks=0 " if sanitized else ""}.venv/bin/python research/target-test/native/test_{name}.py '
            f'--executable build/{"native-skeleton-sanitize" if sanitized else "native-skeleton"}/{"scene-start-probe" if name in ("course","scene") else "wait-transition-probe"} '
            f'--asset-root research/target-test/local/extracted/files --report build/{"native-skeleton-sanitize" if sanitized else "native-skeleton"}/{name}-regression.json'
            for sanitized in (False,True) for name in ('course','scene','neutral','transition')],
        'observed_seed_cases': cases,
        'assets': {name: hashlib.sha256((args.asset_root/name).read_bytes()).hexdigest() for name in ('GrTPc.dat','ItCo.usd','TyDatai.usd','PdPm.dat','PlCo.dat','PlPc.dat','PlPcNr.dat','PlPcAJ.dat')},
        'package_sha256': hashlib.sha256(payload).hexdigest(),
        'ALDYakuAll_script_provenance': {'source_offset':67916,'raw_bytes':source.span(67916,28).hex(),'sha256':hashlib.sha256(source.span(67916,28)).hexdigest(),'original_typed_state1_assignment_verified':True,'script_executed':False},
        'original_executed_order': [
            'shared gmvs rules/player setup, gm_801A4B50(1), original lb_80019880 period store; Camera_Init subject-pool segment adaptation; fn_8016DCC0',
            'Player_80036DD8; ftCo_800C06C0; mpColl_80041C78; Ground_801C0378',
            'Stage_802251E8 -> Ground_801C0754 -> Ground_801BFFB0/grDatFiles_801C6038/Ground_801C28CC/Ground_801C5878',
            'original Toy metadata/flag/selection helpers: source cold runtime candidate count0 yields displayID-1, no RNG',
            'original get_unk_float writes shared controller.state.unk_34=1',
            'Item_80266F70/66FCC/it_8026D018; signed item_freq=-1 naturally skips random scheduler',
            'Stage_8022524C -> Ground_801C0800: real parameter writes, article registration/ALDYakuAll state1 assignment, mpLibLoad/mpLib_80058820',
            'grTPichu_OnInit/Ground_InitTargetStage: actual map GObjs/semantic parents/collision bindings and all ten original Mato constructors/counts',
            'original fn_8016E2BC six-slot branch -> Player_80031AD0 -> Fighter_Create/Fighter_Spawn/Fall transition and callbacks',
            'Stage_80225298 -> original empty Pichu Ground_OnLoad callback'],
        'adaptations': [
            'host driver invokes retained gameplay source helpers in fn_8016E730 order; whole fn_8016E730 presentation body has not executed',
            'typed64bit GroundParam/StageParam/map_head, full character118 pointer array; source true NULL Pichu slots preserved before OnLoad registrations',
            'unreachable character Article graphs retain opaque archive identities behind Mato-only constructor guard; RandomPokemon Article/statearray/model/hurt graph typed for reached ALDYakuAll script pointer assignment, script remains opaque/unexecuted',
            'TyDatai public roots and pointer-free tables/sentinels and PdPm relocated zero root validated; zero runtime Toy BSS and zero persistent profile scalars declare a cold no-profile fixture; source persistent/category flag writes execute',
            'GameCube bus-clock fixture162000000; source f32 1/GM_FPS/game_speed then timer_clock multiply and u64 cast; original lb19880 store675000; active OS queue/alarm/input cadence pending',
            'source RNG observer logs seeds after original writes, with no extra draw or changed value',
            'fog/background, light output GObj/proc, material RENDER_SHADOW mutation, particle/light/quake/toy rendering roots omitted; source audited no gameplay or RNG coupling on these paths',
            'Ground5878 trophy selection is retained; only tyDisplay454 reached Toy124 prefix/id-1 return runs; nonempty render graph fails explicitly',
            'six GameCube pointer-offset assertions for excluded ToyED8 display graph omitted in generated header; actual scalar TrophyData and player-common sizes asserted',
            'all previous fighter/core output sinks remain bounded; no rumble or audio/render output implementation'],
        'regression_reference': {'path': str(reference.relative_to(root)), 'sha256': hashlib.sha256(reference.read_bytes()).hexdigest(), 'scope': 'retained first Fall sample matches spawn x and y after one -0.11 step; this probe has not run that step'},
        'corruption_rejections': rejected,
        'first_unsupported_service': None,
        'limits': [
            'bounded initialization returns; no match startup callback, input enable, HUD/timer enable, scheduler or gameplay tick has executed',
            'cold Toy/no-profile fixture is explicit, not saved-profile initialization parity; nonempty display graph remains rejected',
            'full camera/presentation scene setup excluded; valid source subject pool/allocation maintained',
            'map animation and collision callbacks remain live but scheduled refresh has not executed',
            'no target damage/destruction/result processing; no other reachable Article constructor support beyond Mato',
            'standalone fighter and manually grounded Wait probes retain their separate documented scope'],
        'next_slice': 'original startup animation/callback timing and fn_8016B7F8 input enable, then original integrated Fall scheduler ticks',
    }
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'checkpoint': report['checkpoint'], 'seed_cases': len(cases), 'corruption_cases': len(rejected), 'maps': 3, 'targets': 10, 'fighter_action': 29}))


if __name__ == '__main__':
    main()
