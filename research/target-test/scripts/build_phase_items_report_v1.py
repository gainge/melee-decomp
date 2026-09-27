#!/usr/bin/env python3
"""Qualify full target Item records only after complete observer/delayed repeats."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
from audit_gdb_inputs import BASE,digest,require
from audit_phase_items_v1 import audit,item_point,FIELDS,exact
from audit_terminal_v1 import pairs
from phase_item_view_v1 import view,LIMITS,OWNER_FIELDS
from phase_hit_provenance_v1 import view as hit_view
from diagnose_phase_items_prefix_v1 import diagnose


def prior():
    p=BASE/'experiments/reference-traces-v18.json';idx=json.loads(p.read_text());evidence={str(p.relative_to(BASE)):digest(p)};n=0
    for entry in idx['reports']:
        p=BASE/entry['path'];require(digest(p)==entry['sha256'],'Prior report changed: '+entry['path']);evidence[entry['path']]=entry['sha256']
        for rel,sha in json.loads(p.read_text()).get('evidence_sha256',{}).items():require(digest(BASE/rel)==sha,'Prior evidence changed: '+rel);n+=1
    require(n==idx['evidence_map_entries_verified'],'Prior evidence count differs')
    return evidence,dict(reports=len(idx['reports']),overlapping_evidence_entries=n)


def archive(name,raw,evidence,success=True):
    path=BASE/'local/dolphin-launcher'/name
    request=json.loads((path/'request.json').read_text(encoding='utf-8-sig'));completion=json.loads((path/'completion.json').read_text(encoding='utf-8-sig'))
    expected=dict(Trial=name,Count=500,Connected=True,FixedRTC=True,CPUCore=1,AdvanceMode='Continue',PauseMs=raw['pause_ms'],MovieName='pichu-route-aligned-v1.dtm',MaxSeconds=raw['max_navigation_seconds'],StopWaitSeconds=120)
    require(request['probe']=='phase-items-v1' and request['runner_sha256']==raw['script_sha256'] and request['parameters']==expected,'Item launcher identity/parameters differ')
    if success:require(completion['exit_code']==0 and completion['error'] is None and raw['runtime_closed'],'Item launcher/runtime not successfully closed')
    for file,key in [('r21-launch.ps1','launcher_sha256'),('r21_launcher_support.ps1','support_sha256'),('r21-launch-probes.json','registry_sha256'),('selected-runner.ps1','runner_sha256')]:require(digest(path/file)==request[key],'Item launcher archive differs: '+file)
    trial=BASE/'local/gdb-r21'/name
    for p in [*path.iterdir(),*trial.glob('*.json'),*trial.glob('*.jsonl'),*trial.glob('*.dtm'),*trial.glob('executed-*.ps1'),*trial.joinpath('initial-config').glob('*'),trial/'User/Config/Dolphin.ini',trial/'User/Config/Logger.ini',trial/'User/Logs/dolphin.log']:
        if p.is_file():evidence[str(p.relative_to(BASE))]=digest(p)
    return dict(request=request,completion=completion)


def controls(raw,stream):
    out=[];phase=next(p for p in raw['phase_points'] if p['state'] is not None)
    for label in ('damage_payload','root_matrix_payload','missing_item','wrong_phase'):
        p=copy.deepcopy(raw['phase_item_points'][0])
        if label=='missing_item':p['items'].pop()
        elif label=='wrong_phase':p['tick']+=1
        else:
            field,off=('data',0xcbc) if label=='damage_payload' else ('root_data',68)
            b=bytearray.fromhex(p['items'][0][field]);b[off]^=1;p['items'][0][field]=b.hex()
        try:item_point(p,phase,stream)
        except ValueError as e:out.append(dict(case=label,result='rejected',reason=str(e)))
        else:raise ValueError('Full item packet corruption escaped: '+label)
    original=view(raw)
    for label,off,expected in [('hitlag_value',0xcbc,False),('unused_hitbox_joint',0x5d4+72,True),('disabled_alternate_owner',0x51c,True)]:
        changed=copy.deepcopy(raw);item=changed['phase_item_points'][0]['items'][0];b=bytearray.fromhex(item['data']);b[off]^=1;item['data']=b.hex()
        require((view(changed)==original)==expected and changed!=raw,'Item value/raw difference lost: '+label)
        out.append(dict(case=label,result='raw_difference_preserved_partial_view_equal' if expected else 'partial_view_difference_preserved'))
    changed=copy.deepcopy(raw);item=changed['phase_item_points'][0]['items'][0];b=bytearray.fromhex(item['data']);b[0x518:0x51c]=bytes.fromhex('80001000');item['data']=b.hex()
    try:view(changed)
    except ValueError as e:out.append(dict(case='unknown_owner',result='rejected',reason=str(e)))
    else:raise ValueError('Unknown item owner escaped')
    changed=copy.deepcopy(raw);item=changed['phase_item_points'][0]['items'][0];b=bytearray.fromhex(item['data']);b[0xdc8]|=128;b[0x51c:0x520]=bytes.fromhex('80001000');item['data']=b.hex()
    try:view(changed)
    except ValueError as e:out.append(dict(case='enabled_unknown_alternate_owner',result='rejected',reason=str(e)))
    else:raise ValueError('Enabled unknown alternate owner escaped')
    relocated=copy.deepcopy(raw);roots=0;owners=0
    phases=[p for p in relocated['phase_points'] if p['state'] is not None]
    for phase,point in zip(phases,relocated['phase_item_points']):
        primary=phase['state']['gameplay']['gobj_pointer'];new_primary=format(int(primary,16)+0x100000,'08x')
        phase['state']['gameplay']['gobj_pointer']=new_primary
        for item,old in zip(point['items'],phase['state']['geometry']['items']):
            root=item['root_pointer'];new_root=format(int(root,16)+0x100000,'08x');item['root_pointer']=new_root
            old['gobj']=old['gobj'][:80]+new_root+old['gobj'][88:]
            b=bytearray.fromhex(item['data'])
            for i in range(b[0xac8]):
                off=0xacc+68*i+32;require(b[off:off+4].hex()==root,'Relocation expected captured root hurt bone')
                b[off:off+4]=bytes.fromhex(new_root);roots+=1
            for off in OWNER_FIELDS.values():
                if b[off:off+4].hex()==primary:b[off:off+4]=bytes.fromhex(new_primary);owners+=1
            item['data']=b.hex()
    require(roots==943 and owners==1 and view(relocated)==original and relocated!=raw,'Scoped Item reference relocation differs')
    out.append(dict(case='scoped_root_and_primary_owner_relocation',result='partial_view_equal_raw_difference',hurt_root_references=roots,primary_owner_references=owners,scope='Only named target hurt/root and observed primary-owner references are relocated; packet audit and whole-guest relocation are not claimed.'))
    return out


def summarize(value):
    items=[i for p in value for i in p['items']]
    changed=[dict(tick=p['tick'],kind=p['kind'],priority=p['priority'],id=i['id'],damage=i['damage'],references=i['references']) for p in value for i in p['items'] if any(i['damage'][k] for k in ('xC34_damageDealt','xC9C','xCA0')) or i['damage']['xCBC_hitlagFrames']!='00000000']
    return dict(item_observations=len(items),hurt_capsule_observations=sum(i['declared_hurt_count'] for i in items),ecb_variants=sorted({i['collision']['source']['kind'] for i in items}),alternate_owner_enabled_observations=sum(i['alternate_owner']['enabled'] for i in items),nonnull_owner_references=sum(v is not None for i in items for v in i['references'].values()),damage_observations=changed,partial_value_sha256=hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest())


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--trials',nargs=2,required=True);parser.add_argument('--rejected',nargs='*',default=[]);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args();require(not args.output.exists(),'Preserve accepted reports')
    evidence,old=prior();root=BASE/'local/gdb-r21';runs=[audit(root/name) for name in args.trials]
    require([r['pause_ms'] for r,s in runs]==[0,100] and len({r['user_directory'] for r,s in runs})==2,'Wrong item repeat arms')
    streams=[pairs(json.loads((root/name/'rsp-events.json').read_text())) for name in args.trials];exact(streams[0],streams[1],'Complete full-item streams differ')
    for key in (*FIELDS,'phase_item_points'):exact(runs[0][0][key],runs[1][0][key],'Full-item retained fields differ: '+key)
    values=[view(r) for r,s in runs];exact(values[0],values[1],'Typed item views differ')
    hits=[hit_view(r) for r,s in runs];accepted_hits=json.loads((BASE/'experiments/phase-hit-validation-v1.json').read_text())['projection']
    for name,hit in zip(args.trials,hits):exact(hit,accepted_hits,'Accepted phase hit provenance differs: '+name)
    checked=controls(runs[0][0],streams[0]);launches={name:archive(name,r,evidence) for name,(r,s) in zip(args.trials,runs)};rejected={}
    for name in args.rejected:
        raw=json.loads((root/name/'result.json').read_text());require(raw['status']!='route_terminal_export_observed' and raw['runtime_closed'],'Rejected item trial is not terminal')
        rejected[name]=dict(diagnostic=diagnose(root/name),launch=archive(name,raw,evidence,False))
        initial=root/name/'initial-item-decoder.py'
        if initial.exists():evidence[str(initial.relative_to(BASE))]=digest(initial)
    initial_diagnostic=BASE/'experiments/phase-items-prefix-diagnostic-v1.json'
    if initial_diagnostic.exists():
        evidence[str(initial_diagnostic.relative_to(BASE))]=digest(initial_diagnostic)
    result=dict(schema_version=1,status='bounded_full_target_items_phase_observer_and_delayed_repeat_pass',prior_corpus_verified=old,runs={name:dict(audit=s,typed=summarize(v)) for name,(r,s),v in zip(args.trials,runs,values)},launches=launches,rejected_runs=rejected,controls=checked,full_trace_rsp_difference=None,all_retained_fields_difference=None,old_phase_hit_projection_difference=None,limits=LIMITS+['The full successful route/result remains required. Prefix diagnostics from rejected runs are preserved without treating them as full-route passes.', 'R21 remains in progress. Other item kinds/projectile hits, movement fixtures, input/RNG/observer/reset coverage and native fidelity remain open.'],next_bounded_step='Capture direct damage-log attacker/victim and lifecycle evidence around ticks149-150 of the unchanged route, where jolt serial10 and target199 disappear. Positions alone are not attacker proof. Then extend movement fixtures; preserve the corrected standing two-jolt result and remaining input, RNG, observer and reset requirements.',evidence_sha256=evidence)
    for pattern in ('*phase_items*v1.*','phase_item_view_v1.py','test_phase_item_payload_v1.py'):
        for p in (BASE/'scripts').glob(pattern):evidence[str(p.relative_to(BASE))]=digest(p)
    prior()
    with args.output.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(status=result['status'],summary=summarize(values[0]),controls=checked),indent=2))


if __name__=='__main__':main()
