#!/usr/bin/env python3
"""Audit bounded scheduler decisions, call/return order and old-packet preservation."""
import argparse
from collections import Counter
import hashlib
import json
import struct

from audit_css_probe import pointer
from audit_gdb_inputs import BASE,digest,require
from audit_item_lifetimes_v1 import EXTRA as LIFE_EXTRA,shifted,strip_ranges
from audit_null_audio_v1 import config,validate_audio_log
from audit_scheduler_v1 import EXTRA as SCHED_EXTRA,callback,graph,ledger as scheduler_ledger
from audit_stable_host_v1 import audit_host
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from project_reference_v1 import SECTIONS,pinned_source,unhex,word

EXTRA={'invocation_events','invocation_control_ranges','invocation_window'}
REGS=('3','c','18','1b','1c','1e','1f','43')
KEYS=set('index kind pc registers counters globals current_owner delayed process_data owner_pointer owner_header resume_pc after_counters after_registers event_range'.split())


def decision(flags,epoch,mask,plink):
    require(0<=flags<=255 and 0<=epoch<=2 and 0<=mask<1<<64 and 0<=plink<=63,'Invalid scheduler decision inputs')
    if (flags>>4)&3==epoch:return 'epoch'
    if mask&(1<<plink):return 'mask'
    if flags&128:return 'flags_1'
    if flags&64:return 'flags_2'
    return 'invoke'


def event_packets(p,stream,sites):
    require(set(p)==KEYS and set(p['registers'])==set(REGS) and set(p['after_registers'])=={'1b','43'},'Invocation fields')
    pc=p['pc'];require(pc in sites,'Unknown invocation site');site=sites[pc]
    require(p['kind']==site['kind'] and p['resume_pc']==site['resume'],'Invocation site/resume differs')
    regs=p['registers'];q=[('c',None),('p40',pc),('p40',pc),('m'+pc+',4',site['instruction'])]
    q += [('p'+r,regs[r]) for r in REGS]
    q += [('m80479d58,c',p['counters']),('m804d7830,18',p['globals']),('m804d781c,4',p['current_owner']),('m804ce3e4,10',p['delayed'])]
    if p['kind'] in ('visit','invoke'):
        pointer(regs['1b'],24);d=unhex(p['process_data'],24)
        require(p['owner_pointer']==d[16:20].hex(),'Invocation owner backlink differs');pointer(p['owner_pointer'],8);unhex(p['owner_header'],8)
        q += [('m'+regs['1b']+',18',p['process_data']),('m'+p['owner_pointer']+',8',p['owner_header'])]
    else:require(p['process_data'] is p['owner_pointer'] is p['owner_header'] is None,'Unqualified process dereference')
    resume=site['resume'];q += [('Z0,'+resume+',4','ok'),('z0,'+pc+',4','ok'),('c',None),('p40',resume),('m'+resume+',4',site['resume_instruction']),
        ('m80479d58,c',p['after_counters']),('p1b',p['after_registers']['1b']),('p43',p['after_registers']['43']),('z0,'+resume+',4','ok'),('Z0,'+pc+',4','ok')]
    require(p['after_counters']==p['counters'],'Invocation instruction crosses counters')
    lo,hi=p['event_range'];actual=stream[lo//2:hi//2]
    require(len(actual)==len(q) and all(a==b and (expected is None or v==expected) for (a,v),(b,expected) in zip(actual,q)),'Invocation packet/metadata differs')


def ledger(raw):
    require(raw['invocation_window']==[154,157],'Invocation window differs')
    controls=raw['invocation_control_ranges'];require([c['enabled'] for c in controls]==[True,False],'Invocation controls differ')
    lo,hi=controls[0]['event_range'][1],controls[1]['event_range'][0]
    events=raw['invocation_events'];require([p['index'] for p in events]==list(range(len(events))),'Invocation sequence gap')
    require([p['event_range'] for p in events]==sorted(p['event_range'] for p in events),'Invocation records reordered')
    require(all(lo<=p['event_range'][0]<p['event_range'][1]<=hi for p in events),'Invocation event outside window')
    seed=raw['scheduler_points'][0];g=graph(seed);order=[p['pointer'] for p in seed['procs']];rank={a:i for i,a in enumerate(order)}
    live=set(order);owners=set(g['objects']);active=None;current=None;passes=[];visits=[];retired=[];delayed_removals=[]
    previous_epoch=word(unhex(seed['globals'],24),12)
    timeline=[(p['event_range'][0],'event',p) for p in events]
    timeline += [(p['event_range'][0],'free',p) for p in raw['scheduler_events'] if lo<=p['event_range'][0]<hi]
    timeline += [(p['event_range'][0],'owner_free',p) for p in raw['lifecycle_points'] if p['kind']=='gobj_unlinked_free' and lo<=p['event_range'][0]<hi]
    for _,kind,p in sorted(timeline,key=lambda x:x[0]):
        if kind=='free':
            require(p['kind'] in ('proc_free','proc_free_all') and p['pointer'] in live,'Unobserved/repeated allocation or process free')
            require(current is not None and active is not None and active['phase'] in ('invoked','returned'),'Process retirement outside callback/cleanup')
            live.remove(p['pointer']);retired.append({'pointer':p['pointer'],'callback_process':active['pointer'],'predecessor':current['predecessor'],'already_visited':p['pointer'] in current['visited'],'phase':active['phase']});continue
        if kind=='owner_free':
            address=p['subject']['gobj_pointer'];require(address in owners and not any(unhex(g['procs'][a]['data'])[16:20].hex()==address for a in live),'Owner retirement with live processes')
            owners.remove(address);continue
        require(set(p)==KEYS and set(p['registers'])==set(REGS),'Invocation record inventory differs')
        regs=p['registers'];d=unhex(p['globals'],24);epoch=word(d,12);mask=(int(regs['1f'],16)<<32)|int(regs['1e'],16)
        counters=unhex(p['counters'],12);pred=word(counters,0)
        require(counters==pred.to_bytes(4,'big')*3 and p['after_counters']==p['counters'],'Invocation counter phase differs')
        require(d[16:24]==unhex(seed['globals'])[16:24],'Scheduler tables rebound')
        def inactive():require(word(d,8)==int(p['current_owner'],16)==0,'Callback globals unexpectedly active')
        k=p['kind'];delayed=word(unhex(p['delayed'],16),0)
        if k!='return':require(delayed==0,'Pending scheduler action outside callback return')
        if k=='pass_begin':
            require(current is active is None and pred==154+len(passes),'Missing/nested scheduler pass')
            require(epoch==(previous_epoch+1)%3,'Scheduler epoch progression differs');previous_epoch=epoch;inactive()
            current={'predecessor':pred,'completed_tick':pred+1,'epoch':epoch,'mask':f'{mask:016x}','visited':[],'decisions':Counter()};continue
        require(current is not None and pred==current['predecessor'] and epoch==current['epoch'] and f'{mask:016x}'==current['mask'],'Event outside current scheduler pass')
        if k=='pass_end':
            require(active is None and live<=set(current['visited']),'Incomplete scheduler traversal');inactive()
            require(word(d,0)==int(regs['1b'],16)==0 and int(regs['1c'],16)==g['smax']+1 and word(d,4)==g['smax'],'Scheduler pass end differs')
            passes.append({k:v for k,v in current.items() if k!='visited'}|{'visits':len(current['visited']),'decisions':dict(current['decisions'])});current=None;continue
        address=regs['1b'];require(address in rank,'Unknown visited process identity')
        if k=='visit':
            require(active is None,'Visit before preceding process advanced');inactive()
            expected=next((a for a in order if a in live and a not in current['visited']),None)
            require(address==expected,'Scheduler visit order/membership differs')
            data=unhex(p['process_data'],24);initial=unhex(g['procs'][address]['data'],24)
            require(data[12]==initial[12] and data[16:24]==initial[16:24],'Process owner/callback/priority rebound')
            owner=data[16:20].hex();require(owner in owners and p['owner_pointer']==owner and p['owner_header']==g['objects'][owner]['data'][:16],'Decision owner identity differs')
            chain=[a for a in g['children'][owner] if a in live];child=chain.index(address)+1
            require(data[:4].hex()==(chain[child] if child<len(chain) else '00000000'),'Visited owner-child link differs from lifetime ledger')
            priority=data[12];require(priority==word(d,4)==int(regs['1c'],16),'Visited scheduler priority differs')
            queue=[a for a in order if a in live and g['procs'][a]['slink']==priority];i=queue.index(address)
            require(data[4:12]==bytes.fromhex((queue[i+1] if i+1<len(queue) else '00000000')+(queue[i-1] if i else '00000000')),'Visited queue links differ from lifetime ledger')
            reason=decision(data[13],epoch,mask,unhex(p['owner_header'])[2])
            active={'pointer':address,'owner':owner,'priority':priority,'phase':'visited','reason':reason,'data':data,'header':p['owner_header']}
            current['visited'].append(address);current['decisions'][reason]+=1
            visits.append({'completed_tick':pred+1,'ordinal':len(current['visited'])-1,'pointer':address,'owner':owner,'priority':priority,
                           'callback':callback(word(data,20)),'decision':reason,'flags_before':data[13],'epoch':epoch,'mask':f'{mask:016x}'})
        else:
            require(active is not None and address==active['pointer'],'Call/return/advance process differs')
            if k=='invoke':
                require(active['phase']=='visited' and active['reason']=='invoke','Unexpected callback invocation')
                expected=bytearray(active['data']);expected[13]=(expected[13]&~48)|(epoch<<4)
                require(p['process_data']==expected.hex() and p['owner_pointer']==active['owner'] and p['owner_header']==active['header'],'Pre-call process/epoch write differs')
                require(regs['3']==regs['18']==p['current_owner']==active['owner'] and d[8:12].hex()==address,'Callback arguments/globals differ')
                require(regs['c']==active['data'][20:24].hex()==p['after_registers']['43'],'Callback target/LR differs')
                require(d[:4]==active['data'][4:8],'Pre-call next-process differs');active['phase']='invoked'
            elif k=='return':
                require(active['phase']=='invoked' and d[8:12].hex()==address and p['current_owner']==active['owner'] and regs['43']=='80390e00','Callback return lacks matching invocation')
                require(address in live,'Current process freed before callback return')
                require(delayed in (0,0x40000000),'Unqualified delayed scheduler action')
                active.update(phase='returned',delayed_owner_removal=bool(delayed),return_event=p['index'])
            elif k=='advance':
                require(active['phase']==('returned' if active['reason']=='invoke' else 'visited'),'Missing callback call/return');inactive()
                next_=next((a for a in order if a in live and rank[a]>rank[address] and g['procs'][a]['slink']==active['priority']),'00000000')
                require(d[:4].hex()==p['after_registers']['1b']==next_,'Next-process selection differs')
                if active.get('delayed_owner_removal'):
                    require(active['owner'] not in owners and address not in live,'Delayed owner/current process not retired before advance')
                    delayed_removals.append({'pointer':address,'owner':active['owner'],'predecessor':pred,'return_event':active['return_event'],'advance_event':p['index'],'flags_at_return':'40000000'})
                else:require(address in live and active['owner'] in owners,'Retirement without qualified delayed request')
                active=None
            else:raise ValueError('Unknown invocation event kind')
        if k!='advance':require(p['after_registers']['1b']==regs['1b'],'Process register changes at non-advance instruction')
    require(current is active is None and len(passes)==3,'Incomplete invocation window')
    end=graph(next(p for p in raw['scheduler_points'] if p['tick']==157))
    require(live==set(end['procs']) and owners==set(end['objects']),'Final invocation lifetime membership differs')
    return {'passes':passes,'visits':visits,'retirements':retired,'delayed_owner_removals':delayed_removals,'event_counts':dict(Counter(p['kind'] for p in events)),'creation_or_reuse_observed':False}


def audit(path):
    raw=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text());stream=pairs(events)
    require(raw['runner_version']=='invocation-v1' and raw['status']=='route_terminal_export_observed','Incomplete invocation route')
    require(digest(path/'executed-runner.ps1')==digest(BASE/'scripts/run_gdb_invocation_v1.ps1'),'Invocation runner changed');host=audit_host(path,raw)
    oldpath=BASE/'local/gdb-r21/scheduler-02';old=json.loads((oldpath/'result.json').read_text());report=json.loads((BASE/'experiments/scheduler-validation-v1.json').read_text())
    for name in ('result.json','rsp-events.json'):require(digest(oldpath/name)==report['evidence_sha256'][str((oldpath/name).relative_to(BASE))],'Scheduler control changed')
    for key in ('cpu_core','cpu_thread','fixed_rtc','connected_requested','advance_mode','stable_executable','movie_sha256','recipe_sha256','alignment_recipe_sha256','binding_control_sha256','audio_backend_requested'):
        require(raw[key]==old[key],'Invocation fixture identity differs')
    for name in ('Dolphin.ini','Logger.ini','GCPadNew.ini'):
        require((path/'initial-config'/name).read_text().replace(path.name,'TRIAL')==(oldpath/'initial-config'/name).read_text().replace(oldpath.name,'TRIAL'),'Initial configuration differs')
    for name,key in [('input.dtm','movie_sha256'),('route-recipe.json','recipe_sha256'),('alignment-recipe.json','alignment_recipe_sha256')]:require(digest(path/name)==raw[key],'Invocation fixture file changed')
    final,prev=config(path/'User/Config/Dolphin.ini'),config(oldpath/'User/Config/Dolphin.ini')
    for section,key in [('DSP','Backend'),('DSP','DSPThread'),('DSP','EnableJIT'),('Core','DSPHLE')]:require(final.get(section,key,fallback=None)==prev.get(section,key,fallback=None),'DSP setting differs')
    validate_audio_log((path/'User/Logs/dolphin.log').read_text())
    contract=json.loads((BASE/'experiments/invocation-contract-v1.json').read_text());sites=contract['sites']
    for rel,sha in contract['pinned_source_sha256'].items():require(hashlib.sha256(pinned_source(rel)).hexdigest()==sha,'Pinned invocation source differs')
    dol=(BASE.parents[1]/'orig/GALE01/sys/main.dol').read_bytes();require(hashlib.sha1(dol).hexdigest()==contract['original_dol_sha1'],'Original DOL differs')
    for pc,site in sites.items():
        for address,value in [(pc,site['instruction']),(site['resume'],site['resume_instruction'])]:
            addr=int(address,16);found=[]
            for off,base,size in zip(struct.unpack('>18I',dol[:72]),struct.unpack('>18I',dol[72:144]),struct.unpack('>18I',dol[144:216])):
                if base<=addr<=base+size-4:found.append(dol[off+addr-base:off+addr-base+4].hex())
            require(found==[value],'Invocation instruction mismatch')
    ranges=[]
    for p in raw['invocation_control_ranges']:
        lo,hi=p['event_range'];op='Z' if p['enabled'] else 'z'
        require(stream[lo//2:hi//2]==[(op+'0,'+pc+',4','ok') for pc in sites],'Invocation arm/disarm packets differ');ranges.append(p['event_range'])
    for p in raw['invocation_events']:event_packets(p,stream,sites);ranges.append(p['event_range'])
    ranges.sort();stripped=strip_ranges(events,ranges)
    require(first_difference(pairs(json.loads((oldpath/'rsp-events.json').read_text())),pairs(stripped)) is None,'Old scheduler RSP stream differs')
    sections=(*SECTIONS,'joint_points',*sorted(LIFE_EXTRA),*sorted(SCHED_EXTRA))
    require(first_difference({k:old[k] for k in sections},shifted({k:raw[k] for k in sections},ranges)) is None,'Old scheduler fields/packet association differs')
    require(raw['invocation_control_ranges'][0]['event_range'][0]==raw['scheduler_control_ranges'][0]['event_range'][1] and raw['invocation_control_ranges'][1]['event_range'][0]==raw['scheduler_points'][1]['event_range'][1],'Invocation arm boundaries differ')
    scheduler_ledger(raw);summary=ledger(raw)
    return raw,{'status':'bounded_invocation_audit_pass','host':host,'invocation':summary,'added_rsp_pairs':(len(events)-len(stripped))//2,'old_rsp_difference':None,'old_retained_fields_difference':None,'paired_ticks':len(raw['samples'])}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');a=p.parse_args();_,out=audit(BASE/'local/gdb-r21'/a.trial);print(json.dumps(out,indent=2))


if __name__=='__main__':main()
