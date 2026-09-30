#!/usr/bin/env python3
"""Verify original integrated neutral scheduling and retained startup timing."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

from prepare_status import convert_status
from prepare_wait import convert_wait


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def status_layout(data):
    """Locate typed fields independently, for bounded malformed-package cases."""
    pos = 12
    models = []
    for _ in range(2):
        entry, count = struct.unpack_from('<II', data, pos)
        pos += 8
        joints = [pos + 48*i for i in range(count)]
        pos += 48*count
        anims, tracks = [], []
        for _ in range(count):
            anims.append(pos)
            tc, = struct.unpack_from('<I', data, pos+16)
            pos += 24
            for _ in range(tc):
                tracks.append(pos)
                length, = struct.unpack_from('<I', data, pos+12)
                pos += 20+length
        models.append((entry, joints, anims, tracks))
    assert pos == len(data)
    return models


def expected_order():
    fighter = [0,1,2,3,4,6,7,8,9,12,13,14,16,18,22]
    item = [0,1,4,5,9,11,12,13,14,16]
    rows = [(p,8,4) for p in fighter] + [(p,9,6) for p in item for _ in range(10)]
    rows += [(1,5,3)]*3 + [(4,5,3)]*6 + [(4,6,1), (0,14,14)]
    # Earlier startup retains the original fighter light GObj's scheduling
    # footprint, with an output-only callback; it adds one call to the core126.
    rows += [(1,3,12)]
    return [list(row) for row in sorted(rows)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    payload, metadata = convert_wait(args.asset_root)
    status, timing = convert_status(args.asset_root)
    layout = status_layout(status)
    reference = root/'research/target-test/experiments/pichu-initialization.json'
    captures = json.loads(reference.read_text())['runs']
    cases, rejected = [], {}
    with tempfile.TemporaryDirectory(prefix='btt-neutral-tick-') as directory:
        directory = Path(directory)
        package, intro = directory/'startup.btt', directory/'intro.btt'
        package.write_bytes(payload)
        intro.write_bytes(status)
        command = [str(args.executable.resolve()), str(package), '8', '--integrated-neutral-probe', f'--status-package={intro}', '--seed=1']

        def run():
            return subprocess.run(command, text=True, capture_output=True)

        for seed in (1, 0x12345678):
            command[-1] = f'--seed={seed}'
            result = run()
            assert result.returncode == 0 and not result.stderr, (result.returncode, result.stderr)
            records = [json.loads(line) for line in result.stdout.splitlines()]
            assert len(records) == 6+8*5
            initial = records[:6]
            rng_seed = initial[5]['rng_seed_final']
            ticks = []
            for i in range(8):
                tick, counters, banner, course, procs = records[6+5*i:11+5*i]
                n = i+1
                assert tick['integrated_tick'] == n and tick['motion_id'] == 29 and tick['anim_frame'] == n%8
                assert tick['floor_index'] == -1 and tick['ground_or_air'] == 1 and tick['environment_flags'] == 0
                assert tick['input_disabled'] and not tick['hud_enabled']
                assert tick['scene_phase'] == tick['match_outcome'] == tick['scene_frames'] == tick['timer_seconds'] == tick['timer_subframes'] == 0
                assert tick['rng_seed'] == rng_seed
                assert counters == {'scene_counters':[n,0,n], 'proc_mask':0, 'period0_due':True, 'period1_due':True, 'on_frame_due':True}
                assert banner['startup_status'][0] == {'entry':3,'live':True,'frame':n,'active_animation':True,'start_callback_run':True}
                assert not banner['startup_status'][1]['live'] and not banner['startup_status'][1]['start_callback_run']
                assert procs['proc_order'] == expected_order() and len(procs['proc_order']) == 127
                assert course['maps'] == [{'id':0,'frame':0},{'id':1,'frame':n},{'id':2,'frame':n}]
                assert course['target_count'] == course['remaining_target_count'] == 10
                assert len(course['targets']) == 10
                for target in course['targets']:
                    assert target['position'] == target['parent_position']
                    assert target['floor'] == -1 and target['motion'] == 0 and target['hurt_state'] == 0
                    assert abs(target['hurt_scale']-6.6) < 1e-6
                for navigation in ('navigation-05','navigation-06'):
                    ref = captures[navigation]['result']['samples'][i]
                    fighter = ref['fighter']
                    pos = struct.unpack('>3f', bytes.fromhex(fighter['position']))
                    vel = struct.unpack('>3f', bytes.fromhex(fighter['velocity']))
                    assert fighter['action'] == '0000001d'
                    assert struct.pack('>f',tick['anim_frame']).hex() == fighter['animation']
                    guest_counters = struct.unpack('>3I',bytes.fromhex(ref['counters']))
                    assert [guest_counters[0],guest_counters[2]] == [n,n]
                    assert struct.pack('>3f',*tick['position']).hex() == fighter['position']
                    assert struct.pack('>3f',*tick['self_velocity']).hex() == fighter['velocity']
                ticks.append({'fighter_scene':tick,'counters_mask':counters,'status':banner,'course':course,'procedures':procs})
            assert any(initial[1]['targets'][i]['position'] != ticks[0]['course']['targets'][i]['position'] for i in range(10))
            cases.append({'initial_seed':seed,'startup_records':initial,'completed_ticks':ticks,'exit_code':0})

        command[-1] = '--seed=1'
        command[2] = '25'
        result = run()
        assert result.returncode == 2 and 'unsupported scene service: mpColl_80044838_Floor' in result.stderr, result.stderr
        boundary_records = [json.loads(line) for line in result.stdout.splitlines()]
        completed = [row for row in boundary_records if 'integrated_tick' in row]
        assert len(completed) == 24 and completed[-1]['integrated_tick'] == 24
        assert 'active proc priority=6 plink=8 classifier=4' in result.stderr
        boundary = {'requested_ticks':25,'completed_ticks':24,'last_completed_state':completed[-1],'exit_code':result.returncode,'diagnostic':result.stderr.strip()}
        command[2] = '1'
        _, joints, anims, tracks = layout[0]
        _, joints4, anims4, tracks4 = layout[1]
        mutations = [
            ('count',16,9,'invalid status entry/count'),
            ('instance_flag',joints[0],0x1000,'unsupported status joint flags'),
            ('zero_scale',joints[0]+24,0,'zero status joint scale'),
            ('nan_scale',joints[0]+24,0x7fc00000,'nonfinite status scalar'),
            ('cycle',joints[0]+4,0,'cyclic status topology'),
            ('disconnected',joints[0]+4,0xffffffff,'disconnected status topology'),
            ('shared',joints[0]+8,1,'shared/cyclic status topology'),
            ('animation_topology',anims[0],0xffffffff,'status model/animation topology mismatch'),
            ('animation_flag',anims[0]+8,0,'unsupported status AObj timing'),
            ('duration',anims[0]+20,struct.unpack('<I',struct.pack('<f',84.))[0],'unsupported status AObj timing'),
            ('channel',tracks[0],11,'unsupported status track descriptor'),
            ('wide_fraction',tracks[0]+4,256,'invalid status track byte field'),
            ('stream_length',tracks[0]+12,4097,'unsupported status track descriptor'),
            ('stream_opcode',tracks[0]+20,0,'unsupported animation opcode'),
            ('cumulative_tracks',anims4[0]+16,3,'excessive cumulative status tracks'),
        ]
        for name, offset, value, diagnostic in mutations:
            damaged = bytearray(status)
            struct.pack_into('<I',damaged,offset,value)
            # A second nonempty node needs a valid end frame so the cumulative
            # guard, before tracks[4] writes, is the intended rejection.
            if name == 'cumulative_tracks':
                struct.pack_into('<f',damaged,anims4[0]+20,40.)
                length, = struct.unpack_from('<I',status,tracks4[-1]+12)
                added=status[tracks4[0]:tracks4[-1]+20+length]
                damaged[anims4[0]+24:anims4[0]+24]=added
            intro.write_bytes(damaged)
            result = run()
            assert result.returncode == 2 and diagnostic in result.stderr, (name,result.returncode,result.stderr)
            rejected[name] = result.stderr.strip()
        intro.write_bytes(status+b'x')
        result = run()
        assert result.returncode == 2 and 'status package trailing data' in result.stderr
        rejected['trailing_data'] = result.stderr.strip()
        # Asset conversion rejects a same-count animation/model topology mismatch.
        asset_copy = directory/'asset'
        asset_copy.mkdir()
        original = (args.asset_root/'IfAll.usd').read_bytes()
        malformed = bytearray(original)
        size, relocations = struct.unpack_from('>II',original,4)
        struct.pack_into('>II',malformed,32+405884,0,405904)
        # Move the root's child relocation to its sibling slot: all four
        # preorder nodes remain, but the model and animation topology differ.
        slots = [32+size+4*i for i in range(relocations)
                 if struct.unpack_from('>I',original,32+size+4*i)[0] == 405884]
        assert len(slots) == 1
        struct.pack_into('>I',malformed,slots[0],405888)
        (asset_copy/'IfAll.usd').write_bytes(malformed)
        try:
            convert_status(asset_copy)
        except ValueError as error:
            assert 'topology mismatch' in str(error)
            rejected['converter_topology'] = str(error)
        else:
            raise AssertionError('malformed raw status topology accepted')

    build = json.loads((args.executable.parent/'build-report.json').read_text())
    hashes = build['source_sha256'].copy()
    hashes[str(Path(__file__).relative_to(root))] = digest(Path(__file__))
    for name, value in hashes.items():
        assert digest(root/name) == value, f'stale source hash: {name}'
    report = {
        'checkpoint':'original integrated Pichu neutral gameplay ticks with retained startup animation',
        'build':{'sanitized':build['sanitized'],'compiler':build['compiler'],'scene_probe_link_exit_code':build['scene_probe_link']['returncode']},
        'command':f'{args.executable} PACKAGE 8 --integrated-neutral-probe --status-package=STATUS --seed=SEED',
        'observed_seed_cases':cases,'next_runtime_boundary':boundary,
        'startup_timing_asset':timing,'package_sha256':hashlib.sha256(payload).hexdigest(),
        'assets':{name:digest(args.asset_root/name) for name in ('GrTPc.dat','ItCo.usd','TyDatai.usd','PdPm.dat','PlCo.dat','PlPc.dat','PlPcNr.dat','PlPcAJ.dat','IfAll.usd')},
        'corruption_rejections':rejected,'source_sha256':hashes,
        'regression_reference':{'path':str(reference.relative_to(root)),'sha256':digest(reference),'samples_per_run':8,'runs':['navigation-05','navigation-06'],'scope':'Fall position/velocity/action/animation scalar regression; retained movie has Start history, so neutral input consumption and absolute captured RNG/render counters are not asserted'},
        'adaptations':[
            'fixed target-speed deterministic due-period adapter: both input periods due each step; original shared scene readiness, pause mask and guarded counters retained; host OS queues/alarms not stepped',
            'original gm_Scene_Vs_OnFrame precedes original HSD_GObj_RunProcs; shared gm_80479D58 drives mask/counters; render counter remains0 in headless mode',
            'host64bit scheduler bootstrap supports source plink0..63/proc0..24, valid JObj destruction; diagnostic proc observer runs before/after unchanged original callbacks',
            'typed IfAll entries3/4 reproduce original loader assignments; real JObj/AObj/FObj timing including animation flag1 retained, DObj/material/render refs omitted',
            'original status callback chain installed; entry3 start callback runs naturally in priority0 and original timing animation advances alongside all gameplay procedures',
            'original cleared NULL color-overlay body runs behind explicit nonempty-script/blend/priority guard; active overlay gameplay opcodes unsupported',
            'original four SpecialAir tables preserve nonnull Pichu callbacks; unsupported actual move entry traps rather than silently skipping input',
            'source ledge queries reuse the same mplib runtime arrays; source floor-edge pointer arithmetic adapted to host-width byte pointers',
            'camera callback writes only CmSubject output in this GrTPc slice; valid subject retained, output writes narrowly omitted; original damage shift state clears remain',
            'per-frame bonus-stat pl_8003FAA8 omitted after source audit; original player pose/facing updates and stale-move gameplay state retained',
            'existing fighter light GObj footprint adds one output-only priority1 proc to126core calls; headless audio playback sink leaves original startup callback/timing logic intact',
        ],
        'limits':[
            '24 ticks return; tick25 stops inside original air floor-contact resolution at mpColl_80044838_Floor, before a complete landing tick',
            'intro end85/Go end40 streams and callback identities are loaded, but intro completion/input enable/OnStart/Go/HUD/timer activation have not executed before this collision boundary',
            'no hardcoded countdown, direct input-enable callback, manufactured ground state or replacement physics; Land/Wait/move/result paths remain explicit dependencies',
            'active damage logs, grounded IK descriptors and active shake/overlay graphs deliberately trap until typed; cold Pichu branches execute original source',
            'cold wind-list BSS is empty in this supported course fixture; active wind object allocation/registration remains unsupported',
            'no broader frame-exact, saved-profile, throughput or complete match-startup claim',
        ],
        'next_slice':'original air floor-contact resolution and authentic landing action before intro completion; then original OnStart/input-enable/Go timing with gameplay still scheduled',
    }
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'seed_cases':len(cases),'verified_neutral_ticks':8,'later_completed_ticks':24,'rejections':len(rejected),'sanitized':build['sanitized']}))


if __name__ == '__main__':
    main()
