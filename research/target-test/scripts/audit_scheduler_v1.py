#!/usr/bin/env python3
"""Audit complete bounded scheduler graphs and generic GObj construction writes."""
import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
import re
import struct

from audit_css_probe import pointer
from audit_gdb_inputs import BASE, digest, require
from audit_item_lifetimes_v1 import EXTRA as LIFE_EXTRA, shifted, strip_ranges
from audit_null_audio_v1 import config, validate_audio_log
from audit_stable_host_v1 import audit_host
from audit_terminal_v1 import pairs
from audit_transition_probe import first_difference
from project_reference_v1 import SECTIONS, pinned_source, unhex, word

EXTRA={'scheduler_points','scheduler_events','scheduler_control_ranges'}
TICKS=[154,157,168,180]
REGS=('3','4','1a','1b','1c','1d','1e','1f')
GRAPH_KEYS=set('tick init mask_pointer mask plink_heads_pointer plink_tails_pointer plink_heads plink_tails objects globals current_owner delayed queue_heads_pointer queue_index_pointer queue_heads queue_index procs event_range'.split())
EVENT_KEYS=set('index kind pc registers counters pointer before after owner_pointer owner resume_pc after_counters event_range'.split())


@lru_cache(maxsize=1)
def symbols():
    out=[]
    for line in pinned_source('config/GALE01/symbols.txt').decode().splitlines():
        m=re.match(r'(\S+) = (\.[\w.]+):0x([0-9A-Fa-f]+);.*size:0x([0-9A-Fa-f]+)',line)
        if m:out.append((int(m[3],16),int(m[4],16),m[2],m[1]))
    return out


@lru_cache(maxsize=None)
def callback(address):
    matches=[(name,address-start) for start,size,section,name in symbols() if section=='.text' and start<=address<start+size]
    require(len(matches)==1,'Unresolved process callback')
    return {'symbol':matches[0][0],'offset':matches[0][1]}


def graph(p):
    require(set(p)==GRAPH_KEYS,'Scheduler graph fields')
    init=unhex(p['init'],12);pmax,smax=init[0],init[2]
    require(pmax<=63 and smax<=31,'Scheduler dimensions out of bounds')
    require(p['mask_pointer']==init[8:12].hex(),'Scheduler mask pointer mismatch');pointer(p['mask_pointer'],8);unhex(p['mask'],8)
    ph,pt=unhex(p['plink_heads'],4*(pmax+1)),unhex(p['plink_tails'],4*(pmax+1))
    for key,size in [('plink_heads_pointer',len(ph)),('plink_tails_pointer',len(pt)),('queue_heads_pointer',4*(smax+1)),('queue_index_pointer',4*(pmax+1)*(smax+1))]:pointer(p[key],size)
    require(len(p['objects'])<=1024 and len(p['procs'])<=2048,'Oversized scheduler graph')
    objects={o['pointer']:o for o in p['objects']};procs={n['pointer']:n for n in p['procs']}
    require(len(objects)==len(p['objects']) and len(procs)==len(p['procs']),'Duplicate scheduler node')
    require(not set(objects)&set(procs),'Object/process allocation alias')
    for o in p['objects']:
        require(set(o)=={'pointer','plink','ordinal','data'},'Scheduler object fields');pointer(o['pointer'],56);unhex(o['data'],56)
    for n in p['procs']:
        require(set(n)=={'pointer','slink','ordinal','data'},'Scheduler process fields');pointer(n['pointer'],24);unhex(n['data'],24)
    object_order=[]
    for link in range(pmax+1):
        cur=ph[4*link:4*link+4].hex();prev='00000000';ordinal=0;last_priority=-1
        while cur!='00000000':
            require(cur in objects and cur not in object_order,'Object traversal missing/cyclic')
            o=objects[cur];d=unhex(o['data'],56)
            require(o['plink']==d[2]==link and o['ordinal']==ordinal,'Object plink/order mismatch')
            require(d[12:16].hex()==prev and d[4]>=last_priority,'Object backlink/priority mismatch')
            object_order.append(cur);prev=cur;cur=d[8:12].hex();ordinal+=1;last_priority=d[4]
        require(pt[4*link:4*link+4].hex()==prev,'Object list tail mismatch')
    require(object_order==[o['pointer'] for o in p['objects']],'Object traversal incomplete/reordered')
    globals_=unhex(p['globals'],24)
    require(globals_[16:20].hex()==p['queue_heads_pointer'] and globals_[20:24].hex()==p['queue_index_pointer'],'Queue pointer mismatch')
    require(word(globals_,0)==word(globals_,8)==int(p['current_owner'],16)==0,'Scheduler callback still active at completed boundary')
    require(word(globals_,4)==smax and word(globals_,12)<=2,'Completed scheduler priority/epoch mismatch')
    require(word(unhex(p['delayed'],16),0)==0,'Pending delayed scheduler action')
    qh=unhex(p['queue_heads'],4*(smax+1));qi=unhex(p['queue_index'],4*(pmax+1)*(smax+1))
    queues=[];tails={};owned={a:[] for a in objects};object_rank={a:i for i,a in enumerate(object_order)}
    for slink in range(smax+1):
        cur=qh[4*slink:4*slink+4].hex();prev='00000000';ordinal=0;last_owner_rank=-1
        while cur!='00000000':
            require(cur in procs and cur not in queues,'Process traversal missing/cyclic')
            n=procs[cur];d=unhex(n['data'],24);owner=d[16:20].hex()
            require(n['slink']==d[12]==slink and n['ordinal']==ordinal,'Process slink/order mismatch')
            require(d[8:12].hex()==prev and owner in objects,'Process backlink/owner mismatch')
            require(object_rank[owner]>=last_owner_rank,'Global process order differs from object order')
            callback(word(d,20));owned[owner].append(cur);queues.append(cur)
            tails[(slink,objects[owner]['plink'])]=cur
            prev=cur;cur=d[4:8].hex();ordinal+=1;last_owner_rank=object_rank[owner]
        for link in range(pmax+1):
            off=4*(slink*(pmax+1)+link)
            require(qi[off:off+4].hex()==tails.get((slink,link),'00000000'),'Priority/plink tail index mismatch')
    require(queues==[n['pointer'] for n in p['procs']],'Process traversal incomplete/reordered')
    children={}
    for address,o in objects.items():
        child=unhex(o['data'],56)[24:28].hex();chain=[]
        while child!='00000000':
            require(child in procs and child not in chain,'Missing/cyclic owner process chain')
            d=unhex(procs[child]['data'],24)
            require(d[16:20].hex()==address,'Owner child-chain backlink mismatch')
            chain.append(child);child=d[:4].hex()
        require(set(chain)==set(owned[address]),'Owner/global process membership differs')
        # QueueProc inserts after the newest same-priority sibling; the child chain prepends.
        for slink in range(smax+1):
            require([a for a in owned[address] if procs[a]['slink']==slink]==
                    list(reversed([a for a in chain if procs[a]['slink']==slink])), 'Sibling process order differs')
        children[address]=chain
    return {'objects':objects,'procs':procs,'children':children,'pmax':pmax,'smax':smax}


def constructor(p):
    before=unhex(p['before'],56);after=unhex(p['after'],56);regs=p['registers']
    require(int(p['pointer'],16)==int(regs['1f'],16),'Constructor object register mismatch')
    expected=bytearray(before)
    expected[:2]=(int(regs['1b'],16)&65535).to_bytes(2,'big')
    expected[2:8]=bytes((int(regs['1c'],16)&255,255,int(regs['1d'],16)&255,0,255,255))
    expected[16:52]=bytes(36)
    require(after==expected,'Generic constructor write set differs')
    require(p['owner_pointer'] is p['owner'] is None,'Constructor has unrelated owner payload')
    return {'classifier':int.from_bytes(after[:2],'big'),'plink':after[2],'priority':after[4],
            'x34_unchanged':before[52:56]==after[52:56],'x34_nonzero':word(before,52)!=0}


def graph_packets(p,stream):
    graph(p);init=unhex(p['init'],12);pm,sm=init[0],init[2]
    q=[('m804ce380,c',p['init']),('m'+p['mask_pointer']+',8',p['mask']),
       ('m804d782c,4',p['plink_heads_pointer']),('m804d7828,4',p['plink_tails_pointer']),
       ('m'+p['plink_heads_pointer']+','+format(4*(pm+1),'x'),p['plink_heads']),('m'+p['plink_tails_pointer']+','+format(4*(pm+1),'x'),p['plink_tails'])]
    q += [('m'+o['pointer']+',38',o['data']) for o in p['objects']]
    q += [('m804d7830,18',p['globals']),('m804d781c,4',p['current_owner']),('m804ce3e4,10',p['delayed']),
          ('m'+p['queue_heads_pointer']+','+format(4*(sm+1),'x'),p['queue_heads'])]
    length=4*(pm+1)*(sm+1)
    for off in range(0,length,1024):
        size=min(1024,length-off);q.append(('m'+format(int(p['queue_index_pointer'],16)+off,'x')+','+format(size,'x'),p['queue_index'][off*2:(off+size)*2]))
    q += [('m'+n['pointer']+',18',n['data']) for n in p['procs']]
    lo,hi=p['event_range'];require(stream[lo//2:hi//2]==q,'Scheduler graph packet/metadata mismatch')


def event_packets(p,stream,sites):
    require(set(p)==EVENT_KEYS and set(p['registers'])==set(REGS),'Scheduler event fields')
    pc=p['pc'];require(pc in sites,'Unknown scheduler event site');site=sites[pc];regs=p['registers']
    require(p['kind']==site['kind'] and p['resume_pc']==site['resume'],'Scheduler event site/resume mismatch')
    size=56 if p['kind']=='gobj_constructor_fields' else 24;pointer(p['pointer'],size)
    q=[('c',None),('p40',pc),('p40',pc),('m'+pc+',4',site['instruction'])]
    q += [('p'+r,regs[r]) for r in REGS];q += [('m80479d58,c',p['counters']),('m'+p['pointer']+','+format(size,'x'),p['before'])]
    if p['kind']=='gobj_constructor_fields':constructor(p)
    else:
        data=unhex(p['before'],24);require(p['owner_pointer']==data[16:20].hex(),'Process event owner mismatch');pointer(p['owner_pointer'],56);unhex(p['owner'],56)
        callback(word(data,20));q.append(('m'+p['owner_pointer']+',38',p['owner']))
        if p['kind']=='proc_queued':
            require(p['pointer']==regs['1e'] and p['after']==p['before'],'Queued process register/data mismatch')
        else:
            require(p['pointer']==regs['4'] and regs['3']=='804ce3b8' and p['after'] is None,'Process free payload/allocator mismatch')
    resume=site['resume']
    q += [('Z0,'+resume+',4','ok'),('z0,'+pc+',4','ok'),('c',None),('p40',resume),('m'+resume+',4',site['resume_instruction']),('m80479d58,c',p['after_counters'])]
    require(p['after_counters']==p['counters'],'Scheduler event crosses counter boundary')
    if p['after'] is not None:q.append(('m'+p['pointer']+','+format(size,'x'),p['after']))
    q += [('z0,'+resume+',4','ok'),('Z0,'+pc+',4','ok')]
    lo,hi=p['event_range'];actual=stream[lo//2:hi//2]
    require(len(actual)==len(q) and all(a==b and (expected is None or v==expected) for (a,v),(b,expected) in zip(actual,q)), 'Scheduler event packet/metadata mismatch')


def ledger(raw):
    snapshots=raw['scheduler_points'];require([p['tick'] for p in snapshots]==TICKS,'Scheduler snapshot coverage')
    graphs=[graph(p) for p in snapshots];seed=graphs[0]
    events=raw['scheduler_events'];require([e['index'] for e in events]==list(range(len(events))),'Scheduler event sequence gap')
    control=raw['scheduler_control_ranges'];require([(c['phase'],c['enabled']) for c in control]==[('gameplay',True),('gameplay',False)],'Scheduler observation phases')
    live_lo,live_hi=control[0]['event_range'][1],control[1]['event_range'][0]
    runtime=[]
    for p in events:
        lo,hi=p['event_range']
        require(live_lo<=lo<hi<=live_hi,'Scheduler event outside armed phases');runtime.append(p)
    live_procs=set(seed['procs']);live_objects=set(seed['objects']);retired=[]
    timeline=[(p['event_range'][0],'scheduler',p) for p in runtime]
    timeline += [(p['event_range'][0],'gobj_free',p) for p in raw['lifecycle_points'] if p['kind']=='gobj_unlinked_free']
    timeline += [(p['event_range'][0],'snapshot',(p,g)) for p,g in zip(snapshots[1:],graphs[1:])]
    timeline.sort(key=lambda x:x[0])
    for _,kind,value in timeline:
        if kind=='scheduler':
            p=value
            require(p['kind'] in ('proc_free','proc_free_all'),'Creation/reuse requires a new scheduler epoch contract')
            address=p['pointer'];require(address in live_procs,'Unknown/repeated process free')
            data,initial=unhex(p['before'],24),unhex(seed['procs'][address]['data'],24)
            require(data[12]==initial[12] and data[16:24]==initial[16:24],'Process owner/callback/priority rebound')
            require(p['owner_pointer'] in live_objects,'Process owner already freed')
            if p['kind']=='proc_free_all':
                chain=[a for a in seed['children'][p['owner_pointer']] if a in live_procs]
                require(chain and address==chain[0],'RemoveAll process retirement order differs')
                require(data[:4].hex()==(chain[1] if len(chain)>1 else '00000000'),'RemoveAll saved child differs')
            live_procs.remove(address);retired.append({'pointer':address,'owner_pointer':p['owner_pointer'],'event_index':p['index'],'predecessor':word(unhex(p['counters'],12),0)})
        elif kind=='gobj_free':
            address=value['subject']['gobj_pointer'];require(address in live_objects,'Unknown/repeated scheduler owner free')
            require(not any(unhex(seed['procs'][a]['data'],24)[16:20].hex()==address for a in live_procs),'Owner freed with live processes')
            live_objects.remove(address)
        else:
            p,g=value
            require(set(g['objects'])==live_objects and set(g['procs'])==live_procs,'Snapshot differs from process/owner lifetime ledger')
            require([n['pointer'] for n in p['procs']]==[n['pointer'] for n in snapshots[0]['procs'] if n['pointer'] in live_procs], 'Unexpected global process reordering')
            for address in live_procs:
                a=unhex(seed['procs'][address]['data'],24);b=unhex(g['procs'][address]['data'],24)
                require(a[12]==b[12] and a[16:24]==b[16:24],'Live process owner/callback/priority rebound')
            for address in live_objects:
                require(g['children'][address]==[a for a in seed['children'][address] if a in live_procs],'Owner process ordering changed')
    return {
            'snapshot_counts':[{'tick':p['tick'],'objects':len(g['objects']),'processes':len(g['procs'])} for p,g in zip(snapshots,graphs)],
            'retired_processes':retired,'runtime_event_counts':dict(Counter(p['kind'] for p in runtime)),
            'creation_or_reuse_observed':False}


def audit(path):
    raw=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text());stream=pairs(events)
    require(raw['runner_version']=='scheduler-v2' and raw['status']=='route_terminal_export_observed','Incomplete scheduler route')
    require(raw['cpu_core']==1 and raw['cpu_thread'] is False and raw['fixed_rtc'] and raw['connected_requested'] and raw['advance_mode']=='Continue','Scheduler fixture settings changed')
    host=audit_host(path,raw);require(digest(path/'executed-runner.ps1')==digest(BASE/'scripts/run_gdb_scheduler_v2.ps1'),'Scheduler runner changed')
    oldpath=BASE/'local/gdb-r21/item-lifetimes-01';report=json.loads((BASE/'experiments/item-lifetimes-validation-v1.json').read_text())
    for name in ('result.json','rsp-events.json'):
        require(digest(oldpath/name)==report['evidence_sha256'][str((oldpath/name).relative_to(BASE))],'Lifetime control changed')
    old=json.loads((oldpath/'result.json').read_text())
    for key in ('movie_sha256','recipe_sha256','alignment_recipe_sha256','binding_control_sha256','audio_backend_requested'):
        require(raw[key]==old[key],'Fixture identity differs')
    for name,key in [('input.dtm','movie_sha256'),('route-recipe.json','recipe_sha256'),('alignment-recipe.json','alignment_recipe_sha256')]:require(digest(path/name)==raw[key],'Fixture file changed')
    for name in ('Dolphin.ini','Logger.ini','GCPadNew.ini'):
        require((path/'initial-config'/name).read_text().replace(path.name,'TRIAL')==(oldpath/'initial-config'/name).read_text().replace(oldpath.name,'TRIAL'),'Initial configuration differs')
    final,prev=config(path/'User/Config/Dolphin.ini'),config(oldpath/'User/Config/Dolphin.ini')
    for section,key in [('DSP','Backend'),('DSP','DSPThread'),('DSP','EnableJIT'),('Core','DSPHLE')]:require(final.get(section,key,fallback=None)==prev.get(section,key,fallback=None),'DSP setting differs')
    validate_audio_log((path/'User/Logs/dolphin.log').read_text())
    contract=json.loads((BASE/'experiments/scheduler-contract-v1.json').read_text());sites=contract['sites']
    for rel,sha in contract['pinned_source_sha256'].items():require(hashlib.sha256(pinned_source(rel)).hexdigest()==sha,'Pinned scheduler source differs')
    dol=(BASE.parents[1]/'orig/GALE01/sys/main.dol').read_bytes();require(hashlib.sha1(dol).hexdigest()==contract['original_dol_sha1'],'Original DOL differs')
    for pc,site in sites.items():
        for address,value in [(pc,site['instruction']),(site['resume'],site['resume_instruction'])]:
            addr=int(address,16);found=[]
            for off,base,size in zip(struct.unpack('>18I',dol[:72]),struct.unpack('>18I',dol[72:144]),struct.unpack('>18I',dol[144:216])):
                if base<=addr<=base+size-4:found.append(dol[off+addr-base:off+addr-base+4].hex())
            require(found==[value],'Scheduler instruction mismatch')
    ranges=[]
    for p in raw['scheduler_control_ranges']:
        pcs=['80390028'] if p['phase']=='setup' else list(sites);op='Z' if p['enabled'] else 'z';lo,hi=p['event_range']
        require(stream[lo//2:hi//2]==[(op+'0,'+pc+',4','ok') for pc in pcs],'Scheduler arm/disarm packets differ');ranges.append(p['event_range'])
    for p in raw['scheduler_events']:event_packets(p,stream,sites);ranges.append(p['event_range'])
    for p in raw['scheduler_points']:
        graph_packets(p,stream);ranges.append(p['event_range'])
        g=raw['samples'][p['tick']-1]['gameplay'];objects={o['pointer']:o['data'] for o in p['objects']}
        require(objects.get(g['gobj_pointer'])==g['gobj'],'Scheduler fighter header differs')
        geo=next(g for g in raw['geometry_points'] if g['tick']==p['tick'])
        for item in geo['items']:require(objects.get(item['gobj_pointer'])==item['gobj'],'Scheduler item header differs')
    require([p['event_range'] for p in raw['scheduler_events']]==sorted(p['event_range'] for p in raw['scheduler_events']),'Scheduler events reordered')
    ranges.sort();stripped=strip_ranges(events,ranges)
    require(first_difference(pairs(json.loads((oldpath/'rsp-events.json').read_text())),pairs(stripped)) is None,'Old RSP stream differs after scheduler episodes removed')
    sections=(*SECTIONS,'joint_points',*sorted(LIFE_EXTRA))
    require(first_difference({k:old[k] for k in sections},shifted({k:raw[k] for k in sections},ranges)) is None,'Old field/packet association differs')
    require(raw['scheduler_control_ranges'][0]['event_range'][0]==raw['scheduler_points'][0]['event_range'][1] and
            raw['scheduler_control_ranges'][1]['event_range'][0]==raw['scheduler_points'][-1]['event_range'][1], 'Scheduler arm/disarm boundary differs')
    summary=ledger(raw)
    return raw,{'status':'bounded_scheduler_graph_audit_pass','host':host,'scheduler':summary,'old_rsp_difference':None,
                'old_retained_fields_difference':None,'added_rsp_pairs':(len(events)-len(stripped))//2,'paired_ticks':len(raw['samples'])}


def audit_rejected(path):
    """Qualify constructor bytes only; retain the startup raw-oracle rejection."""
    raw=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text())
    require(raw['runner_version']=='scheduler-v1' and raw['status']=='rejected' and
            raw['error']=='Reference difference route-prefix-1 .raw','Different startup rejection')
    require(digest(path/'executed-runner.ps1')==digest(BASE/'scripts/run_gdb_scheduler_v1.ps1'),'Rejected runner changed')
    require(len(raw['samples'])==1 and not raw['scheduler_points'],'Unexpected rejected coverage')
    host=audit_host(path,raw)
    # Complete sample packets end here. The following interrupt/cleanup diagnostics
    # are not a request/reply stream; retain them verbatim instead of repairing it.
    end=4806
    stream=pairs(events[:end]);suffix=events[end:]
    require([(e['direction'],e['body']) for e in suffix]==[
        ('receive','T0540:801a4ff0;01:804eeaf8;'),('send','m80479d30,6'),
        ('receive',''),('receive','0F0F01010000')],'Rejected cleanup suffix differs')
    contract=json.loads((BASE/'experiments/scheduler-contract-v1.json').read_text())
    for rel,sha in contract['pinned_source_sha256'].items():
        require(hashlib.sha256(pinned_source(rel)).hexdigest()==sha,'Pinned source differs')
    controls=raw['scheduler_control_ranges'];observed=raw['scheduler_events']
    require([(c['phase'],c['enabled']) for c in controls]==[('setup',True),('setup',False)],'Rejected observation phases')
    ranges=[]
    for c in controls:
        lo,hi=c['event_range'];op='Z' if c['enabled'] else 'z'
        require(stream[lo//2:hi//2]==[(op+'0,80390028,4','ok')],'Rejected constructor controls differ');ranges.append(c['event_range'])
    summaries=[]
    for i,event in enumerate(observed):
        require(event['index']==i and event['kind']=='gobj_constructor_fields','Unexpected startup event')
        require(controls[0]['event_range'][1]<=event['event_range'][0]<event['event_range'][1]<=controls[1]['event_range'][0], 'Constructor outside setup window')
        event_packets(event,stream,contract['sites']);summaries.append(constructor(event));ranges.append(event['event_range'])
    ranges.sort();stripped=pairs(strip_ranges(events[:end],ranges))
    oldpath=BASE/'local/gdb-r21/item-lifetimes-01';old=json.loads((oldpath/'result.json').read_text())
    oldstream=pairs(json.loads((oldpath/'rsp-events.json').read_text()))[:len(stripped)]
    differences=[{'pair_index':i,'control':list(a),'observed':list(b)} for i,(a,b) in enumerate(zip(oldstream,stripped)) if a!=b]
    require([d['pair_index'] for d in differences]==[79,81] and all(d['control'][0]==d['observed'][0]=='m8046b198,30' for d in differences),'Unexpected rejected packet differences')
    left,right=old['samples'][0],shifted(raw['samples'][0],ranges)
    require(all(d['control'][1]==left['raw'] and d['observed'][1]==right['raw'] for d in differences),'Rejected raw field/packet association differs')
    require(first_difference({k:v for k,v in left.items() if k!='raw'},{k:v for k,v in right.items() if k!='raw'}) is None,'Rejected tick differs beyond raw PADStatus')
    byte_diffs=[{'byte_offset':i,'port':i//12,'port_byte_offset':i%12,'control':a,'observed':b}
                for i,(a,b) in enumerate(zip(unhex(left['raw'],48),unhex(right['raw'],48))) if a!=b]
    require([d['byte_offset'] for d in byte_diffs]==[23,35,47],'Different startup raw differences')
    require(all(unhex(left['raw'])[12*port+10]==unhex(right['raw'])[12*port+10]==255 for port in (1,2,3)),'Disconnected-port evidence differs')
    require(len(summaries)==99 and sum(x['x34_nonzero'] for x in summaries)==66,'Constructor coverage differs')
    return {'status':'startup_observer_rejected_constructor_write_set_only','host':host,
            'constructor_observations':len(summaries),'nonzero_x34_unchanged':sum(x['x34_nonzero'] for x in summaries),
            'paired_prefix_events':end,'cleanup_suffix_events':len(suffix),'stripped_prefix_pairs':len(stripped),
            'packet_differences':differences,'raw_byte_differences':byte_diffs,'other_retained_tick_fields_difference':None,
            'interpretation':'Pinned PADStatus ends at err byte10; byte11 is trailing padding. The complete raw oracle still rejects. No full-route or startup observer parity is claimed.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');a=p.parse_args();_,out=audit(BASE/'local/gdb-r21'/a.trial);print(json.dumps(out,indent=2))


if __name__=='__main__':main()
