#!/usr/bin/env python3
"""Audit retained R21 input records against RSP replies; not gameplay equivalence."""
import argparse
import hashlib
import json
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def require(value,message):
    if not value:raise ValueError(message)

def audit(path, *, expected_status='startup_input_boundary_capability_pass', neutral=True):
    result=json.loads((path/'result.json').read_text())
    require(result['status']==expected_status,'Rejected capture: '+path.name)
    require(result['runtime_closed'],'Runtime not closed')
    events=json.loads((path/'rsp-events.json').read_text())
    require(len(events)%2==0,'Unpaired RSP events')
    pairs=[]
    for a,b in zip(events[::2],events[1::2]):
        require(a['direction']=='send' and b['direction']=='receive','RSP direction/order')
        require(not a['body'].startswith(('M','P','G')),'Unexpected guest memory/register write')
        pairs.append((a['body'],b['body'].lower()))
    starts=[i for i,(q,v) in enumerate(pairs) if q=='m801a4de8,4']
    rows=result['samples'];require(len(starts)==len(rows),'Sample/outer-stop count')
    require(sum(q=='s' for q,v in pairs)==(5*len(rows)-1 if result.get('advance_mode')=='Step' else 0),'Step workload differs')
    for index,(start,row) in enumerate(zip(starts,rows)):
        chunk=pairs[start:starts[index+1] if index+1<len(starts) else len(pairs)]
        values={}
        for q,v in chunk:values.setdefault(q,[]).append(v)
        def reads(q):return values.get(q,[])
        for address,word in [('801a4de8','4be74af9'),('80377538','881e0003'),('80377584','3b7e0028'),('801a4dec','800d9368'),('801a4ff0','481d924d')]:
            require(reads('m'+address+',4')==[word],'Breakpoint instruction identity')
        require(reads('m80479d58,c')==[row['before'],row['finish']],'Counter evidence mismatch')
        require(reads('m804c1f78,34')==[row['pad_lib']]*2,'Queue freeze evidence mismatch')
        require(reads('m'+row['selected_address']+',30')==[row['raw']]*2,'Raw entry evidence mismatch')
        for q,key in [('m804c1f78,c','consumed_lib'),('m804c1fac,110','master'),('m804c21cc,110','game'),('p19','selected_register'),('p41','msr')]:
            require(reads(q)==[row[key].lower()],'Payload evidence mismatch: '+key)
        require(reads('m80479d30,6')==[row['route']]*2,'Route evidence mismatch')
        pointers=reads('m804d5f94,4');require(pointers and len(set(pointers))==1,'RNG pointer changed')
        expected=[row['rng_before'],row['rng']] if 'rng_before' in row else [row['rng']]
        require(reads('m'+pointers[0]+',4')==expected,'RNG evidence mismatch')
        lib=bytes.fromhex(row['pad_lib']);after=bytes.fromhex(row['consumed_lib']);raw=bytes.fromhex(row['raw'])
        n,r,count=lib[0],lib[1],lib[3];pointer=int.from_bytes(lib[8:12],'big')
        require(0<n and r<n and 0<count<=n and pointer%4==0 and 0x80000000<=pointer and pointer+n*48<=0x81800000,'Invalid queue bounds')
        require(int(row['selected_address'],16)==pointer+48*r==int(row['selected_register'],16),'Selected entry identity')
        require(after[1]==(r+1)%n and after[3]==count-1,'Not one consumed entry')
        require(int(row['msr'],16)&0x8000==0,'Interrupts enabled at capture')
        require(len(raw)==48 and len(bytes.fromhex(row['master']))==272 and len(bytes.fromhex(row['game']))==272,'Payload size')
        require(row['scene_before']==index and row['scene_after']==index+1,'Startup counter discontinuity')
        if result.get('connected_requested'):
            if neutral:require(raw[:11]==bytes(11),'Invalid connected-neutral raw input')
            require(bytes.fromhex(row['master'])[0x41]==0 and bytes.fromhex(row['game'])[0x41]==0,'Conditioned controller error')
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path);args=p.parse_args()
    root=BASE/'local/gdb-r21';runs={d.name:audit(d) for d in sorted(root.glob('input-[0-9][0-9]')) if (d/'result.json').exists()}
    require(set(runs)=={'input-%02d'%i for i in range(1,7)},'Expected six retained trials')
    fixed=[runs['input-%02d'%i] for i in range(3,7)]
    require(all(r['fixed_rtc'] and r['connected_requested'] for r in fixed),'Fixture config mismatch')
    require(all(r['samples']==fixed[0]['samples'] for r in fixed[1:]),'Fixed fixture selected-state divergence')
    require([(r['advance_mode'],r['pause_ms']) for r in fixed]==[('Continue',0),('Continue',100),('Step',0),('Continue',0)],'Unexpected comparison arms')
    differences=[]
    for i,(a,b) in enumerate(zip(runs['input-01']['samples'],runs['input-02']['samples'])):
        differences.append({'tick':i+1,'fields':[k for k in a if a[k]!=b[k]],'raw_byte_offsets':[j for j,(x,y) in enumerate(zip(bytes.fromhex(a['raw']),bytes.fromhex(b['raw']))) if x!=y]})
    files={str(f.relative_to(BASE)):digest(f) for d in root.glob('input-[0-9][0-9]') for f in [d/'result.json',d/'rsp-events.json',*d.joinpath('initial-config').glob('*')] if f.is_file()}
    report={'schema_version':1,'status':'bounded_startup_input_capture_pass','scope':'32 paired startup ticks; 16 connected fixed-clock selected records equal; not Target Test parity or full debugger nonperturbation','runs':runs,'unfixed_disconnected_comparison':{'status':'not_comparable_as_observer_effect','differences':differences},'fixed_connected_comparison':{'status':'all_recorded_fields_equal','arms':['Continue/0ms','Continue/100ms','Step/0ms','Continue/0ms'],'raw_padding_excluded':False},'evidence_sha256':files,'verification':{'rsp_payload_audit':'pass','all_processes_closed':True},'open_gates':['Non-neutral and edge-input delivery','Normal Target Test initialization and fighter/target traces','Broader debugger timing effects and pause/lag/queue stress','Same-modern-runtime original/instrumented comparison','Success/failure/result export','Snapshot closure and headless throughput']}
    if args.output:args.output.write_text(json.dumps(report,indent=2)+'\n')
    print('Audited 32 paired ticks and four equal fixed-clock connected trial records; R21 gameplay gates remain open.')
if __name__=='__main__':main()
