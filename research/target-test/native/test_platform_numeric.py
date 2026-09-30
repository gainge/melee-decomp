#!/usr/bin/env python3
"""Strict60-tick physics parity and paired original-DOL platform-chain evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from prepare_wait import convert_wait
from prepare_status import convert_status
from prepare_effect import convert_effect


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def guest_fobj(row):
    raw=row['raw']
    result={'length':int(raw[24:32],16),'ad_offset':int(raw[8:16],16)-int(raw[16:24],16),
            'nb_pack':int(raw[44:48],16),'startframe':int.from_bytes(bytes.fromhex(raw[48:52]),'big',signed=True),
            'fterm':int(raw[52:56],16),'interpolation':raw[56:96],'stream':row['stream']}
    for name,offset in [('flags',32),('op',34),('op_intrp',36),('obj_type',38),('frac_value',40),('frac_slope',42)]:
        result[name]=int(raw[offset:offset+2],16)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable',type=Path,default=Path('build/native-skeleton/scene-start-probe'))
    parser.add_argument('--asset-root',type=Path,required=True)
    parser.add_argument('--report',type=Path)
    args=parser.parse_args();root=Path(__file__).resolve().parents[3]
    capture=root/'research/target-test/local/gdb-r21/platform-numeric-02/result.json'
    assert digest(capture)=='393135e6d46933b915688f2ca7aa33053e2629ad2ed3e2f513a40afd1ca39f67'
    guest=load(capture)
    assert guest['status']=='platform_numeric_capture_pass' and len(guest['samples'])==27 and len(guest['numeric_points'])==9
    assert guest['runtime_closed'] and guest['stable_installation_unchanged']
    assert guest['initial_save_sha256']==guest['original_save_sha256_after']=='0a7e84b44f322e8975ab0127d586dc7b377345501353548df0948428cf3a914e'
    assert guest['external_original_save_before']==guest['external_original_save_after']
    assert guest['original_dol_sha1']=='08e0bf20134dfcb260699671004527b2d6bb1a45'
    assert hashlib.sha1((root/'research/target-test/local/extracted/sys/main.dol').read_bytes()).hexdigest()==guest['original_dol_sha1']
    refs=[root/'research/target-test/local/gdb-r21'/run/'result.json' for run in ('transition-01','stable-neutral-01')]
    assert digest(refs[0])=='074ef9ff3a5caf3dea1999dcfa090138c3f46298b58c664fe13f813d5fdd95a4'
    assert digest(refs[1])=='527d380f1e0e260de587c0d93dd8c7522f72b83c37d4760ef0c9092403e889ec'
    captured=load(refs[0])['samples']
    for a,b in zip(guest['samples'],captured):
        assert all(a[key]==b[key] for key in ('before','finish','route','raw','master','game','rng','gameplay'))
    payload,_=convert_wait(args.asset_root);status,_=convert_status(args.asset_root);effect,_=convert_effect(args.asset_root)
    with tempfile.TemporaryDirectory(prefix='btt-numeric-') as directory:
        directory=Path(directory);landing_report=directory/'landing.json'
        command=[sys.executable,str(Path(__file__).with_name('test_integrated_landing.py')),'--executable',str(args.executable),
                 '--asset-root',str(args.asset_root),'--report',str(landing_report)]
        result=subprocess.run(command,capture_output=True,text=True,timeout=180)
        assert not result.returncode,(result.stdout,result.stderr)
        report=load(landing_report)
        paths=[directory/name for name in ('startup.btt','status.btt','effect.btt')]
        for path,data in zip(paths,(payload,status,effect)):path.write_bytes(data)
        command=[str(args.executable.resolve()),str(paths[0]),'60','--integrated-landing-probe',
                 f'--status-package={paths[1]}',f'--effect-package={paths[2]}','--seed=749031168','--numeric-diagnostics']
        result=subprocess.run(command,capture_output=True,text=True,timeout=30)
        assert not result.returncode and not result.stderr,(result.returncode,result.stderr)
        records=[json.loads(x) for x in result.stdout.splitlines()]
        # New host trig integer conversion is deliberately bounded; malformed
        # finite map-root Euler angles must trap before conversion, not invoke UB.
        footer=payload.index(b'BTTCOR1\0');relocations=struct.unpack_from('<I',payload,footer+16)[0]
        body_offset=footer+28+4*relocations;numeric_rejections={}
        for label,value in [('positive_trig_range',10000000.0),('negative_trig_range',-10000000.0)]:
            damaged=bytearray(payload);struct.pack_into('>f',damaged,body_offset+32712+20,value);paths[0].write_bytes(damaged)
            failure=subprocess.run(command,capture_output=True,text=True,timeout=30)
            assert failure.returncode==2 and 'unsupported MSL trig argument range' in failure.stderr,(label,failure.returncode,failure.stderr)
            numeric_rejections[label]=failure.stderr.strip()
        paths[0].write_bytes(payload)
    native=[r for r in records if r.get('platform_numeric')]
    ticks=[r for r in records if 'integrated_tick' in r]
    expected=report['observed_seed_cases'][1]['completed_ticks']
    assert len(ticks)==60 and ticks==[r['fighter_scene'] for r in expected]
    assert len(native)==4 and [r['tick'] for r in native]==[24,25,26,27]
    paired=[]
    for n in native:
        g=next(r for r in guest['numeric_points'] if r['label']=='completed_tick' and r['tick']==n['tick'])
        assert n['vertices']==g['vertices'] and len(n['chain'])==len(g['joint_chain'])==3
        for a,b in zip(n['chain'],g['joint_chain']):
            assert a['flags']==int(b['raw'][40:48],16)
            assert all(a[k]==b[k] for k in ('rotation','scale','translation','matrix'))
            if a['aobj'] is None:assert not b.get('aobj')
            else:
                assert a['aobj']['state']==b['aobj'][:40]
                assert a['aobj']['fobjs']==[guest_fobj(f) for f in b['fobjs']]
        paired.append({'tick':n['tick'],'native':n,'guest':g,'all_SRT_matrix_vertices_AObj_FObj_stream_bits_equal':True})
    refs_comparison=[]
    for ref in refs:
        rows=load(ref)['samples'][:60]
        assert len(rows)==60
        for n,(a,b) in enumerate(zip(ticks,rows),1):
            f=b['gameplay']['fighter']
            assert struct.pack('>3f',*a['position']).hex()==f['position'],(ref,n,'position')
            assert struct.pack('>3f',*a['self_velocity']).hex()==f['velocity'],(ref,n,'velocity')
            assert struct.pack('>f',a['anim_frame']).hex()==f['animation'],(ref,n,'animation')
            assert f"{a['motion_id']:08x}"==f['action'] and f"{a['rng_seed']:08x}"==b['rng']
            assert b['gameplay']['match'][:2]==b['gameplay']['match'][16:18]=='00'
            assert a['scene_frames']==0 and b['gameplay']['match'][72:80]=='00000000'
            counters=expected[n-1]['counters_mask']['scene_counters']
            assert counters[0]==int(b['finish'][:8],16)==n
            assert counters[2]==int(b['finish'][16:24],16)==n
        refs_comparison.append({'path':str(ref.relative_to(root)),'sha256':digest(ref),'bitwise_equal_ticks':60,
                                'fields':['position_xyz','self_velocity_xyz','action','animation','rng','gameplay_counters0_and8','phase','outcome','match_frames'],
                                'exclusions':['headless render counter stays0; guest render counter n-1','calibrated startup seed is not menu/profile boot parity','input stays disabled; no input-enabled moves or startup completion']})
    chain=[r for r in guest['numeric_points'] if r['tick']==26 and r['label']!='completed_tick']
    assert [r['label'] for r in chain]==['fighter_update_entry','mp_get_speed_entry','remap_return','carry_difference_written','fighter_map_entry']
    carry=next(r for r in records if r.get('first_platform_carry'))
    pack=lambda xs:struct.pack('>'+str(len(xs))+'f',*xs).hex()
    assert pack(carry['before'])==chain[0]['gameplay']['fighter']['position']
    assert pack(carry['remapped'])==''.join(chain[2]['remapped_xy'])=='41c33088c236ad40'
    assert pack(carry['difference'])==chain[3]['difference']=='be458900bd93740000000000'
    assert pack(ticks[25]['position'])==chain[4]['gameplay']['fighter']['position']
    capture_files={}
    for directory in (capture.parent,root/'research/target-test/local/dolphin-launcher/platform-numeric-02'):
        for path in directory.rglob('*'):
            if path.is_file() and path.name in ('result.json','rsp-events.json','executed-runner.ps1','executed-support.ps1','input.dtm','request.json','completion.json','installation-before.json','installation-after.json'):
                capture_files[str(path.relative_to(root))]=digest(path)
    for name in ('run_gdb_platform_numeric_v1.ps1','run_gdb_platform_numeric_v2.ps1','r21-launch.ps1','r21_stable_support_v1.ps1','r21-launch-probes.json','register_r21_probe.py'):
        p=root/'research/target-test/scripts'/name;report['source_sha256'][str(p.relative_to(root))]=digest(p)
    report['source_sha256'][str(Path(__file__).relative_to(root))]=digest(Path(__file__))
    for name,value in report['source_sha256'].items():assert digest(root/name)==value,name
    report.update(checkpoint='proved moving-platform numeric restoration and strict integrated60-tick core parity',
                  targeted_capture={'path':str(capture.relative_to(root)),'sha256':digest(capture),'files_sha256':capture_files,
                                    'tick_budget':27,'numeric_points':9,'no_input_or_gameplay_memory_writes':True,'pristine_save_reused_from_menu02':True,
                                    'scope':'original completed-tick selector and code/pointer guards; all27 core/input records agree with retained transition01'},
                  new_numeric_range_rejections=numeric_rejections,paired_numeric_chain=paired,guest_tick26_carry_boundaries=chain,numeric_diagnostics_are_read_only=True,
                  strict_regression_references=refs_comparison,
                  causal_chain={'historical_tick26_native_X':'41c3308a','guest_X':'41c33088',
                                'tick24':'identicalSRT/FObjs; host libm differs from original MSL polynomial sin/cos by1ULP',
                                'tick25':'identicalFObj inputs; three original Hermite f32 FMAs produce rotation3ecbfe81 rather than3ecbfe80',
                                'tick25_vertex0_Y':'PS multiply/FMA/add grouping producesc24958b1 rather than SDK Cc24958b2 with identical corrected matrix',
                                'tick26':'original remap and carry now consume matching current/previous vertices, return41c33088/c236ad40; all60 positions match'},
                  numeric_adaptations=['source MSL coefficient tables/ctor/reduction/quadrants/epsilon/signed-zero paths retained; explicit fmaf at verified original instructions; sign word read via memcpy',
                                       'lazy one-time MSL table initialization is mutable native adapter state; values match source ctor and originalDOL tables; finite/abs<=1000000 argument guard bounds native integer conversion',
                                       'original Hermite f32 intermediates retained; final multiply and three nested fmaf operations restore original80378A80..8C order',
                                       'SDK PSMTXMultVec pair multiply, pair FMA and pair sum restored; source values captured before dst writes for src==dst',
                                       'read-only startup collision-point expectation uses the same verified PS instruction order; original gameplay setup body/writes unchanged',
                                       'PSMTXConcat and mpRemap2d remain existing source/C paths; no broad numeric replacement or guest-state injection'],
                  limits=['60 cold integrated ticks before original intro completion85; input disabled, HUD/timer0, no OnStart/Go/input-enabled search claim',
                          'strict supported fields match two retained60-tick traces only under declared calibrated12-startup-draw fixture; no complete MSL/PS numerical equivalence claim',
                          'existing nonempty material/effect/IK/move/result guards and deterministic due-period/OS timing limitations remain'])
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'seed_cases':2,'complete_ticks':60,'exact_position_ticks':60,'paired_chain_ticks':[24,25,26,27],
                      'references':2,'retained_corruption_rejections':len(report['corruption_rejections'])}))


if __name__=='__main__':main()
