"""Bounded lifetimes for the separate pause fixture; V4/V5 auditors stay frozen."""
from collections import Counter
from audit_gdb_inputs import require
from audit_invocation_v1 import REGS,KEYS,decision
from audit_scheduler_v1 import graph,callback
from project_reference_v1 import unhex,word

def scheduler_lifetimes(raw):
    require([p['tick'] for p in raw['lifecycle_boundaries']]==list(range(154,173)), 'Allocation counter coverage')
    require(len({p['next_serial'] for p in raw['lifecycle_boundaries']})==1, 'Unobserved item allocation requires generations')
    snapshots=raw['scheduler_points'];require([p['tick'] for p in snapshots]==[154,157,167,170,172],'Scheduler snapshot coverage')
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


def invocation_lifetimes(raw):
    require(raw['invocation_window']==[154,170] and raw['invocation_windows']==[[154,157],[167,170]],'Pause invocation windows differ')
    controls=raw['invocation_control_ranges'];require([c['enabled'] for c in controls]==[True,False,True,False],'Invocation controls differ')
    lo,hi=controls[0]['event_range'][1],controls[-1]['event_range'][0]
    intervals=[(controls[i]['event_range'][1],controls[i+1]['event_range'][0]) for i in (0,2)]
    events=raw['invocation_events'];require([p['index'] for p in events]==list(range(len(events))),'Invocation sequence gap')
    require([p['event_range'] for p in events]==sorted(p['event_range'] for p in events),'Invocation records reordered')
    require(all(any(a<=p['event_range'][0]<p['event_range'][1]<=b for a,b in intervals) for p in events),'Invocation event outside window')
    seed=raw['scheduler_points'][0];g=graph(seed);order=[p['pointer'] for p in seed['procs']];rank={a:i for i,a in enumerate(order)}
    live=set(order);owners=set(g['objects']);active=None;current=None;passes=[];visits=[];retired=[];delayed_removals=[]
    previous_epoch=word(unhex(seed['globals'],24),12)
    timeline=[(p['event_range'][0],'event',p) for p in events]
    timeline += [(p['event_range'][0],'free',p) for p in raw['scheduler_events'] if lo<=p['event_range'][0]<hi]
    timeline += [(p['event_range'][0],'owner_free',p) for p in raw['lifecycle_points'] if p['kind']=='gobj_unlinked_free' and lo<=p['event_range'][0]<hi]
    for _,kind,p in sorted(timeline,key=lambda x:x[0]):
        if kind=='free':
            require(p['kind'] in ('proc_free','proc_free_all') and p['pointer'] in live,'Unobserved/repeated allocation or process free')
            require(current is not None and active is not None and active['phase'] in ('invoked','returned'),'Retirement in unobserved gap requires a wider invocation window')
            live.remove(p['pointer']);retired.append({'pointer':p['pointer'],'callback_process':active['pointer'],'predecessor':current['predecessor'],'already_visited':p['pointer'] in current['visited'],'phase':active['phase']});continue
        if kind=='owner_free':
            address=p['subject']['gobj_pointer'];require(address in owners and not any(unhex(g['procs'][a]['data'])[16:20].hex()==address for a in live),'Owner retirement with live processes')
            owners.remove(address);continue
        require(set(p)==KEYS and set(p['registers'])==set(REGS),'Invocation record inventory differs')
        regs=p['registers'];d=unhex(p['globals'],24);epoch=word(d,12);mask=(int(regs['1f'],16)<<32)|int(regs['1e'],16)
        counters=unhex(p['counters'],12);pred=word(counters,0)
        require(word(counters,4)==pred and counters[8:12]==unhex(raw['samples'][pred-1]['finish'])[8:12] and p['after_counters']==p['counters'],'Invocation counter phase differs')
        require(d[16:24]==unhex(seed['globals'])[16:24],'Scheduler tables rebound')
        def inactive():require(word(d,8)==int(p['current_owner'],16)==0,'Callback globals unexpectedly active')
        k=p['kind'];delayed=word(unhex(p['delayed'],16),0)
        if k!='return':require(delayed==0,'Pending scheduler action outside callback return')
        if k=='pass_begin':
            require(current is active is None and pred==[154,155,156,167,168,169][len(passes)],'Missing/nested scheduler pass')
            if pred==167:previous_epoch=word(unhex(next(p for p in raw['scheduler_points'] if p['tick']==167)['globals']),12)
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
    require(current is active is None and len(passes)==6,'Incomplete invocation window')
    end=graph(next(p for p in raw['scheduler_points'] if p['tick']==170))
    require(live==set(end['procs']) and owners==set(end['objects']),'Final invocation lifetime membership differs')
    return {'passes':passes,'visits':visits,'retirements':retired,'delayed_owner_removals':delayed_removals,'event_counts':dict(Counter(p['kind'] for p in events)),'creation_or_reuse_observed':False}
