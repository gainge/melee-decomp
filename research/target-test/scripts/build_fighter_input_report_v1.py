#!/usr/bin/env python3
"""Freeze the fighter conversion matrix only after exact Control/Trace/delayed audits."""
import argparse
import copy
import json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_fighter_input_v1 import audit,normalize,coverage
from audit_terminal_v1 import pairs
from fighter_input_model_v1 import model


def prior():
    path=BASE/'experiments/reference-traces-v15.json';index=json.loads(path.read_text());count=0
    evidence={str(path.relative_to(BASE)):digest(path)}
    for e in index['reports']:
        p=BASE/e['path'];require(digest(p)==e['sha256'],'Prior report changed: '+e['path']);evidence[e['path']]=e['sha256']
        for rel,sha in json.loads(p.read_text()).get('evidence_sha256',{}).items():require(digest(BASE/rel)==sha,'Prior evidence changed: '+rel);count+=1
    require(count==index['evidence_map_entries_verified'],'Prior evidence count differs')
    return evidence,dict(reports=len(index['reports']),overlapping_evidence_entries=count)


def launcher(name,raw,evidence):
    path=BASE/'local/dolphin-launcher'/name
    r=json.loads((path/'request.json').read_text(encoding='utf-8-sig'));c=json.loads((path/'completion.json').read_text(encoding='utf-8-sig'))
    require(r['probe']=='fighter-input-v1' and r['runner_sha256']==raw['script_sha256'],'Launcher runner identity differs')
    expected=dict(Trial=name,Count=180,Connected=True,FixedRTC=True,CPUCore=1,AdvanceMode='Continue',PauseMs=raw['pause_ms'],Observation=raw['observation'],RepeatControl='' if raw['observation']=='Control' else 'fighter-input-01',MovieName='pichu-fighter-input-v1.dtm',MaxSeconds=600,StopWaitSeconds=120)
    require(r['parameters']==expected and c['exit_code']==0 and c['error'] is None,'Launcher parameters/completion differ')
    for f,k in [('r21-launch.ps1','launcher_sha256'),('r21_launcher_support.ps1','support_sha256'),('r21-launch-probes.json','registry_sha256'),('selected-runner.ps1','runner_sha256')]:require(digest(path/f)==r[k],'Launcher archive hash differs: '+f)
    for p in path.iterdir():
        if p.is_file():evidence[str(p.relative_to(BASE))]=digest(p)
    return dict(request=r,completion=c)


def controls(raw,stream):
    out=[]
    history_offset=60 if bytes.fromhex(raw['conversion_points'][0]['before_flags'])[5]&16 else 68
    for label,key,offset in [('live_threshold','common',0),('converted_value','after_input',0),('history_slot','before_input',history_offset),('conversion_flags','after_flags',5)]:
        points=copy.deepcopy(raw['conversion_points']);b=bytearray.fromhex(points[0][key]);b[offset]^=1;points[0][key]=b.hex()
        try:model(points)
        except ValueError as e:out.append(dict(case=label,result='rejected',reason=str(e)))
        else:raise ValueError('Model mutation escaped: '+label)
    altered=copy.deepcopy(raw);altered['conversion_points'][0]['event_range'][0]+=2
    try:normalize(altered,stream)
    except ValueError as e:out.append(dict(case='packet_association',result='rejected',reason=str(e)))
    else:raise ValueError('Packet mutation escaped')
    rows=copy.deepcopy(raw['samples'])
    for i,r in enumerate(rows):
        if r['raw'][4:6]=='17':r['raw']=rows[i-1]['raw']
    try:coverage(rows)
    except ValueError as e:out.append(dict(case='missing_boundary',result='rejected',reason=str(e)))
    else:raise ValueError('Coverage mutation escaped')
    altered=copy.deepcopy(raw['conversion_points']);altered[0]['pause_flags']='01'
    require(model(altered)==model(raw['conversion_points']) and altered!=raw['conversion_points'],'Excluded gate raw difference lost')
    out.append(dict(case='unused_pause_gate',result='raw_difference_preserved_partial_model_equal'))
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);args=p.parse_args();require(not args.output.exists(),'Preserve accepted reports')
    evidence,old=prior();root=BASE/'local/gdb-r21';names=['fighter-input-01','fighter-input-02','fighter-input-03']
    runs=[audit(root/n,root/names[0] if i else None) for i,n in enumerate(names)]
    require([(r['observation'],r['pause_ms']) for r,s in runs]==[('Control',0),('Trace',0),('Trace',100)],'Wrong repeat arms')
    require(len({r['user_directory'] for r,s in runs})==3,'Fresh user directories required')
    streams=[pairs(json.loads((root/n/'rsp-events.json').read_text())) for n in names[1:]]
    require(streams[0]==streams[1],'Complete Trace streams differ')
    for key in ('samples','boundary_points','conversion_points'):
        require(runs[1][0][key]==runs[2][0][key],'Complete retained Trace fields differ: '+key)
    require(runs[1][1]['conversion']==runs[2][1]['conversion'],'Conversion models differ')
    require(all(s['coverage']==runs[0][1]['coverage'] and s['hsd']==runs[0][1]['hsd'] for r,s in runs),'Consumed HSD/matrix results differ')
    checked=controls(runs[1][0],streams[0]);launches={n:launcher(n,r,evidence) for n,(r,s) in zip(names,runs)}
    report=dict(schema_version=1,status='bounded_fighter_deadzone_cstick_trigger_history_and_observer_repeat_pass',prior_corpus_verified=old,
                runs={n:s for n,(r,s) in zip(names,runs)},launches=launches,controls=checked,paired_ticks=[1,180],conversion_ticks=[85,180],
                full_trace_rsp_difference=None,all_retained_trace_fields_difference=None,
                next_bounded_step='Capture selected gameplay state after scene/pre-GObj and each occupied priority on a bounded fixture. Preserve remaining digital L/R/Z overrides, hitlag/CPU/input-error paths, cross-tick history/timers and broader observer/state gates.',
                limits=['The 80-byte converter is proven between the two named stops under captured gates. Later timer/action callbacks and cross-tick history writers remain outside this model.',
                        'Target Test mode suppresses fighter C-stick vectors even when HSD directions are nonzero; other modes/debug paths are unqualified.',
                        'Digital L/R/Z, CPU/subfighter, hitlag edge accumulation, skip/single-button modes, other settings and diagonal HSD math are unqualified.',
                        'Observer comparison restores each fully audited interior-hook block to the original three-exchange continuation. Shared input/completed/boundary observers and full uninstrumented equivalence remain open.',
                        'Live first28 common bytes match the original asset slice; whole-asset identity, relocation lifecycle and write closure are not established.',
                        'R21 remains in progress; this does not qualify native gameplay, full snapshots, animation matrices or throughput.'],evidence_sha256=evidence)
    for name in names:
        trial=root/name
        for path in [*trial.glob('*.json'),*trial.glob('*.jsonl'),*trial.glob('*.dtm'),*trial.glob('executed-*.ps1'),*trial.joinpath('initial-config').glob('*'),trial/'User/Config/Dolphin.ini',trial/'User/Config/Logger.ini',trial/'User/Logs/dolphin.log']:
            if path.is_file():evidence[str(path.relative_to(BASE))]=digest(path)
    for path in [*sorted((BASE/'scripts').glob('*fighter_input*v1.*')),BASE/'requirements-disassembly.txt']:
        evidence[str(path.relative_to(BASE))]=digest(path)
    prior()
    with args.output.open('x') as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps(dict(status=report['status'],cases=len(runs[0][1]['coverage']['cases']),conversion=runs[1][1]['conversion']['history_sources'],observer=runs[1][1]['observer'],controls=checked),indent=2))

if __name__=='__main__':main()
