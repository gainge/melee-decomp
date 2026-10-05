"""DTM contract checks and native-only raw transport capacity/regression gate."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from dtm_intake import ROOT, artifact, require
from prepare_wait import convert_wait
from prepare_status import convert_status
from prepare_effect import convert_effect
from test_integrated_target import parse_stdout
from dtm_native import execute_file


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable',type=Path,required=True)
    parser.add_argument('--compare-executable',type=Path)
    parser.add_argument('--asset-root',type=Path,required=True)
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(name)
                            for name in ('test_dtm_intake','test_dtm_reference'))
    checks=unittest.TextTestRunner().run(suite)
    require(checks.wasSuccessful(),'DTM contract tests failed')
    capture_path=ROOT/'research/target-test/local/captures/phase3-pichu11-startup-01/result.json'
    capture=json.loads(capture_path.read_text())
    startup=capture['startup']
    raw=bytearray(b'BTTRAW1\0'+struct.pack('>I',512)+bytes.fromhex(startup['pad_lib'])+
                  b''.join(bytes.fromhex(startup[k]) for k in ('master','copy','game'))+
                  bytes.fromhex(capture['samples'][0]['raw'])*512)
    # Component capacity case, deliberately distinct from either user's DTM.
    for tick in (126,246,366,486):
        raw[880+(tick-1)*48:882+(tick-1)*48]=b'\x04\x00'
    results=[];outputs=[];case_results=[]
    with tempfile.TemporaryDirectory(prefix='btt-dtm-capacity-') as temp:
        folder=Path(temp)
        packages={}
        for name,convert in [('wait',lambda:convert_wait(args.asset_root)),
                             ('status',lambda:convert_status(args.asset_root,True)),
                             ('effect',lambda:convert_effect(args.asset_root, fighter='pichu'))]:
            path=folder/(name+'.btt');path.write_bytes(convert()[0]);packages[name]=path
        transport=folder/'controller.raw';transport.write_bytes(raw)
        for executable in [args.executable]+([args.compare_executable] if args.compare_executable else []):
            command=[str(executable.resolve()),str(packages['wait']),'512','--dtm-course-probe',
                     '--status-package='+str(packages['status']),'--effect-package='+str(packages['effect']),
                     '--controller-timeline='+str(transport),'--seed=1065619505']
            env=dict(os.environ,ASAN_OPTIONS='detect_leaks=0',UBSAN_OPTIONS='print_stacktrace=1')
            run=subprocess.run(command,capture_output=True,env=env,timeout=60)
            require(run.returncode==0 and not run.stderr, f'capacity execution failed: {run.stderr.decode()}')
            _,groups,_,errors=parse_stdout(run.stdout.decode())
            require(not errors and len(groups)==512,'capacity case did not reach tick 512')
            outputs.append(run.stdout)
            rejected=[]
            for name,broken in [('short',raw[:-1]),('trailing',raw+b'x'),
                                 ('magic',b'INVALID!'+raw[8:]),('zero_count',raw[:8]+bytes(4)+raw[12:]),
                                 ('oversized',raw[:8]+struct.pack('>I',1000001)+raw[12:])]:
                transport.write_bytes(broken)
                bad=subprocess.run(command,capture_output=True,env=env,timeout=60)
                require(bad.returncode==2 and b'runtime error:' not in bad.stderr and
                        b'AddressSanitizer' not in bad.stderr,f'unsafe {name} rejection')
                rejected.append(name)
            transport.write_bytes(raw)
            results.append({'executable':artifact('executable',executable),'ticks':512,'records':512,
                            'rejections':rejected})
            for case_name in ('pichu11-95','pichu21-90'):
                case_path=ROOT/f'research/target-test/local/phase3/{case_name}-case/case.json'
                report=execute_file(case_path,executable,args.asset_root,folder/f'{len(results)}-{case_name}')
                result=report['result']
                require(result['matched_prefix']>=95 and result['status'] in
                        ('unsupported_native_path','matched_terminal'),
                        f'{case_name} lost its qualified native prefix: {result}')
                case_results.append({'case':case_name,'executable':str(executable),
                                     'status':result['status'],'matched_prefix':result['matched_prefix'],
                                     'first_failure':result['first_failure']})
        require(all(out==outputs[0] for out in outputs),'optimized/sanitized capacity output differs')
    report={'passed':True,'contract_tests':checks.testsRun,'capacity':results,'cases':case_results,
            'fixture':artifact('startup_controller_history',capture_path),
            'scope':'Native-only capacity and malformed transport; no Dolphin parity claim for synthetic jumps.'}
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'passed':True,'ticks':512,'records':512,'contract_tests':checks.testsRun}))


if __name__=='__main__':main()
