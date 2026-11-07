"""Real cached-case streaming and stop-before-next-tick regression."""
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dtm_intake import ROOT,require
import route
from definitions import setup_for
from dtm_native import execute_file
from dtm_reference import fields


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--executable',type=Path,required=True)
    p.add_argument('--compare-executable',type=Path)
    p.add_argument('--asset-root',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True)
    args=p.parse_args()
    tests=unittest.defaultTestLoader.loadTestsFromName('test_iteration')
    require(unittest.TextTestRunner().run(tests).wasSuccessful(),'iteration unit checks failed')
    # Any qualified bounded case serves; a calibration is the cheapest.
    found=route.calibrated_cases(setup_for('pichu'))
    if not found:
        print('skip: no qualified Pichu calibration case');return
    case=found[0];horizon=json.loads(case.read_text())['endpoint']['tick']
    results=[]
    with tempfile.TemporaryDirectory(prefix='btt-iteration-') as tmp:
        for index,executable in enumerate([args.executable]+([args.compare_executable] if args.compare_executable else [])):
            folder=Path(tmp)/str(index)
            passing=execute_file(case,executable,args.asset_root,folder/'pass')
            require(passing['result']['status']=='matched_interval' and passing['result']['matched_prefix']==horizon,'bounded prefix mismatch')
            for field in ('position','input80'):
                def perturb(group,native):
                    result=fields(group,native)
                    if group[0]['integrated_tick']==20:
                        value=result[field]['value']
                        if isinstance(value,list):value[0]='00000000' if value[0]!='00000000' else '80000000'
                        else:result[field]['value']=('01' if value[:2]!='01' else '00')+value[2:]
                    return result
                with patch('stream_validation.fields',perturb):
                    failed=execute_file(case,executable,args.asset_root,folder/field)
                r=failed['result']
                require(r['status']=='gameplay_divergence' and r['matched_prefix']==19 and r['first_failure']['tick']==20,'incorrect first failure')
                rows=[json.loads(line) for line in (folder/field/'native.jsonl').read_text().splitlines()]
                require(max(row['integrated_tick'] for row in rows if 'integrated_tick' in row)==20,'native ran beyond mismatch')
                require(failed['returncode']==0 and failed['stop_reason']=='comparison','intentional stop classified as execution failure')
            results.append(dict(executable=str(executable),prefix=passing['result']['matched_prefix'],timings=passing['timings']))
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(dict(passed=True,checks=tests.countTestCases(),runs=results),indent=2)+'\n')
    print(json.dumps(dict(passed=True,runs=results)))


if __name__=='__main__':main()
