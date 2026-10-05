#!/usr/bin/env python3
"""Qualify the cold course backend against original success447 and failure177.

Movement evidence ends446; generic geometry ends180. Later contacts/inventory
remain native diagnostics. This test uses native subprocesses and cannot pass
from candidate text or process exit alone.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import sys

# This path also permits unapplied /tmp staging; applied imports are ordinary.
if '/tmp/' in str(Path(__file__).resolve()):
    sys.path.insert(0, str(Path.cwd()/'research/target-test/native'))
import test_integrated_route447 as success
import test_integrated_failure as failure
import retained_cases
import validation_compare
import validation_contracts
from retained_cases import load_case, compare_case, marker_check

base, first = success.baseline, success.first
ROOT, SEED = success.ROOT, success.SEED
MODE = '--integrated-course-probe'

def require(ok, message):
    if not ok:
        raise ValueError(message)

def timeline(records):
    return b'BTTINP1\0'+struct.pack('<I', len(records))+b''.join(struct.pack('<3I6f', *r) for r in records)


def run(command, wanted, label, output_dir):
    child=subprocess.run(command,capture_output=True,text=True,timeout=60)
    raw=output_dir/(label+'.jsonl');err=output_dir/(label+'.stderr')
    raw.write_text(child.stdout);err.write_text(child.stderr)
    startup,groups,diagnostics,errors=base.parse_stdout(child.stdout)
    mark=marker_check(child.stdout,groups,wanted,int(command[2]))
    return child,groups,diagnostics,{'command':command,'exit_code':child.returncode,'stderr':child.stderr,
        'stdout':str(raw),'stdout_sha256':base.digest(raw),'stderr_sha256':base.digest(err),
        'completed_tick_groups':sum(len(g)==8 for g in groups),'parse_errors':errors,'terminal':mark}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--executable',type=Path,default=Path('build/native-course-replay/scene-start-probe'))
    p.add_argument('--asset-root',type=Path,required=True)
    p.add_argument('--stdout-dir',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True)
    args=p.parse_args();require(not args.report.exists(),'refusing to overwrite backend report')
    require(not args.stdout_dir.exists(),'refusing to overwrite backend raw directory');args.stdout_dir.mkdir(parents=True)
    provenance=base.source_provenance(args.executable.resolve())
    decoder={**success.decoder_provenance(),str(Path(failure.__file__).resolve().relative_to(ROOT)):base.digest(Path(failure.__file__)),str(Path(__file__).resolve().relative_to(ROOT)):base.digest(Path(__file__))}
    for module in (retained_cases, validation_compare, validation_contracts):
        path=Path(module.__file__).resolve();decoder[str(path.relative_to(ROOT))]=base.digest(path)
    refs,manifest,_,projectile=base.references();full={n:success.retained_samples(r)for n,r in refs.items()}
    wanted=full['projectile-hit-01'];payload,records=success.controller(wanted)
    failrefs,failmanifest,historical=failure.references();failwanted=failrefs['terminal-trace-01']['samples']
    require(int(failrefs['terminal-trace-01']['terminal_samples'][-1]['stock_stats'][12:14],16)==0,'original177 stock changed')
    packages={};runs={};comparisons={};guard_results={}
    with tempfile.TemporaryDirectory(prefix='btt-course-backend-')as directory:
        d=Path(directory);paths=[d/n for n in ('startup.btt','status.btt','effect.btt')]
        payloads=(first.convert_wait(args.asset_root)[0],first.convert_status(args.asset_root,failure=True)[0],first.convert_effect(args.asset_root, fighter='pichu')[0])
        for path,blob in zip(paths,payloads):path.write_bytes(blob);packages[path.name]=base.digest(path)
        pads={}
        for name,blob in [('success',payload),('failure',timeline(failure.RECORDS))]:
            path=d/(name+'.btt');path.write_bytes(blob);pads[name]=path;packages[path.name]=base.digest(path)
        def cmd(horizon,pad):return [str(args.executable.resolve()),str(paths[0]),str(horizon),MODE,f'--controller-timeline={pad}',f'--status-package={paths[1]}',f'--effect-package={paths[2]}',f'--seed={SEED}']
        child,groups,diagnostics,runs['success447']=run(cmd(447,pads['success']),wanted,'success447',args.stdout_dir)
        common_success=compare_case(load_case('pichu-completion447'),child.stdout,447)
        comparisons.update(common_success['comparisons'])
        child,groups,diagnostics,runs['failure177']=run(cmd(447,pads['failure']),failwanted,'failure177',args.stdout_dir)
        common_failure=compare_case(load_case('pichu-failure177'),child.stdout,447)
        comparisons.update(common_failure['comparisons'])
        child,groups,diagnostics,runs['bounded176']=run(cmd(176,pads['failure']),failwanted[:176],'bounded176',args.stdout_dir)
        comparisons['bounded_core']={n:base.compare_core(groups,r['samples'][:176],176)for n,r in failrefs.items()}
        beyond=cmd(448,pads['success']);z=subprocess.run(beyond,capture_output=True,text=True,timeout=60)
        guard_results['course_horizon448']={'command':beyond,'exit_code':z.returncode,'stderr':z.stderr,'rejected':z.returncode==2 and 'course probe supports at most 447 completed ticks' in z.stderr}
        # Exact frozen timeline input is restored before every mutation.
        for name,offset,bits,message in [('negative_zero_main',24,0x80000000,'noncanonical course controller axes'),('negative_zero_other_axis',32,0x80000000,'noncanonical course controller axes'),('nonintegral_main',24,0x3f000001,'unsupported course stick quantization/direction')]:
            damaged=bytearray(payload);struct.pack_into('<I',damaged,offset,bits);bad=d/(name+'.btt');bad.write_bytes(damaged);c=cmd(447,bad);z=subprocess.run(c,capture_output=True,text=True,timeout=60)
            guard_results[name]={'command':c,'exit_code':z.returncode,'stderr':z.stderr,'rejected':z.returncode==2 and message in z.stderr}
    divergences=[]
    for common in (common_success, common_failure):
        if not common['result']['status'].startswith('matched_'):
            divergences.append({'category':'shared_case', 'reference':common['result']['case_id'], **common['result']['first_failure']})
    for category,rows in comparisons.items():
        for name,result in rows.items():
            if result.get('first_divergence')is not None:divergences.append({'category':category,'reference':name,**result['first_divergence']})
    for name,run_result in runs.items():
        if run_result['terminal']['first_divergence']is not None:divergences.append({'category':'terminal_marker','reference':name,**run_result['terminal']['first_divergence']})
    divergences.sort(key=lambda v:v.get('tick',0));passed=(not divergences and all(r['exit_code']==0 and not r['stderr'] and not r['parse_errors']for r in runs.values()) and provenance['link_exit_code']==0 and len(guard_results)==4 and all(r['rejected']for r in guard_results.values()))
    report={'checkpoint':'cold native course original success447/failure177 and bounded176','passed':passed,'status':'passed'if passed else'incomplete_or_diverged','mode':MODE,'seed':SEED,'build':provenance,'decoder_sha256':decoder,'packages':packages,'references':manifest,'failure_references':failmanifest,'failure_historical_audit':historical,'success_controller_records':records,'failure_controller_records':failure.RECORDS,'runs':runs,'comparisons':comparisons,'shared_cases':[common_success['result'],common_failure['result']],'guards':guard_results,'first_divergence':divergences[0]if divergences else None,'limits':['Movement ends446, generic geometry180. Later projectile inventory/contact/winners are not guest oracles.','Success stock1 is source-derived from unchanged one-stock initialization/no loss; failure177 stock0 is directly retained.','No postterminal extra stable frame, horizon padding, profile persistence/results UI, broad move-set or generalitems. Native error gives no success claim.']}
    args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'passed':passed,'actual_ticks':{n:r['completed_tick_groups']for n,r in runs.items()},'first_divergence':report['first_divergence'],'guards':len(guard_results)}));return 0 if passed else 1

if __name__=='__main__':
    raise SystemExit(main())
