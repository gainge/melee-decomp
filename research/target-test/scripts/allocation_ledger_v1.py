"""Event-ordered generations and source-modeled owner/process membership.

Only the seeded observation epoch and observed constructors/identity/free hooks
create or retire identities. Raw addresses are provenance, never lifetime IDs.
"""
from collections import Counter
from audit_gdb_inputs import require
from audit_item_lifetimes_v1 import live_subject
from audit_scheduler_v1 import callback,constructor,graph
from project_reference_v1 import unhex,word

ZERO='00000000'


class Generations:
    def __init__(self):
        self.live={};self.history={};self.records=[]

    def birth(self,kind,address,identity,tick,origin):
        key=(kind,address)
        require(address!=ZERO and int(address,16)%4==0,'Invalid allocation address')
        require(key not in self.live,'Allocation aliases a live generation')
        require(not any(a==address for _,a in self.live),'Allocation aliases another live allocation type')
        old=self.history.get(key,[])
        require(identity not in {r['id'] for r in self.records},'Duplicate lifetime identity')
        record={'id':identity,'kind':kind,'generation':len(old),'born_tick':None if origin=='seed' else tick,'first_observed_tick':tick,'origin':origin,
            'retired_tick':None,'reused_from':old[-1]['id'] if old else None}
        self.live[key]=record;self.history.setdefault(key,[]).append(record);self.records.append(record)
        return identity

    def resolve(self,kind,address):
        require((kind,address) in self.live,'Unresolved or retired '+kind+' generation')
        return self.live[kind,address]['id']

    def retire(self,kind,address,tick):
        identity=self.resolve(kind,address);self.live.pop((kind,address))['retired_tick']=tick;return identity


def ledger(raw):
    require(raw['observation']=='Trace','Complete allocation ledger needs Trace')
    require([p['tick'] for p in raw['scheduler_points']]==[154,157,168,180,200,220,240],'Allocation snapshot coverage')
    require(raw['lifecycle_window']==[154,240] and [p['tick'] for p in raw['lifecycle_boundaries']]==list(range(154,241)),'Allocation counter coverage')
    for field in ('scheduler_events','lifecycle_points'):
        require([p['index'] for p in raw[field]]==list(range(len(raw[field]))),'Allocation event sequence gap')
        require([p['event_range'] for p in raw[field]]==sorted(p['event_range'] for p in raw[field]),'Allocation events reordered')
    seed=raw['scheduler_points'][0];g=graph(seed);life=Generations();objects={};processes={};items={};children={};queues={i:[] for i in range(g['smax']+1)};owners={i:[] for i in range(g['pmax']+1)}
    log=[];snapshots=[];creations=Counter();destroy_requested=set();userdata_freed=set()
    def attrs(data):
        d=unhex(data,56);return (word(d[:2],0),d[2],d[4])
    for o in seed['objects']:
        a=o['pointer'];c,plink,priority=attrs(o['data']);objects[a]=(c,plink,priority);owners[plink].append(a);children[a]=[]
        life.birth('gobj',a,f'seed154/plink/{plink}/ordinal/{o["ordinal"]}/classifier/{c}/gobj',154,'seed')
    for owner,chain in g['children'].items():
        for i,a in enumerate(chain):life.birth('proc',a,life.resolve('gobj',owner)+f'/seed-proc/{i}',154,'seed')
        children[owner]=list(chain)
    for p in seed['procs']:
        d=unhex(p['data'],24);a=p['pointer'];processes[a]=(d[16:20].hex(),d[12],d[20:24].hex());queues[d[12]].append(a)
    initial=next(p for p in raw['geometry_points'] if p['tick']==154)
    for it in initial['items']:
        d=unhex(it['item_header'],88);gp=it['gobj_pointer'];ip=it['item_pointer'];kind,serial=word(d,16),word(d,28)
        require(gp in objects and d[4:8].hex()==gp and unhex(it['gobj'])[44:48].hex()==ip,'Seed item binding differs')
        owner=life.resolve('gobj',gp);life.birth('item',ip,f'item/kind/{kind}/serial/{serial}',154,'seed');items[ip]=(gp,kind,serial)
    next_serial=int(raw['lifecycle_boundaries'][0]['next_serial'],16)
    require(all(s<next_serial for _,_,s in items.values()),'Seed serial counter differs')
    def proc_links(a,d):
        owner,priority,cb=processes[a];queue=queues[priority];i=queue.index(a);chain=children[owner];j=chain.index(a)
        require(d[:12].hex()==(chain[j+1] if j+1<len(chain) else ZERO)+(queue[i+1] if i+1<len(queue) else ZERO)+(queue[i-1] if i else ZERO),'Process links differ from lifetime queue model')
        require(d[16:20].hex()==owner and d[12]==priority and d[20:24].hex()==cb,'Process owner/callback/priority rebound')
    def check_snapshot(p):
        actual=graph(p)
        require(set(actual['objects'])==set(objects) and set(actual['procs'])==set(processes),'Snapshot membership differs from allocation ledger')
        require([o['pointer'] for o in p['objects']]==[a for link in owners.values() for a in link],'Owner insertion/removal order differs')
        require([n['pointer'] for n in p['procs']]==[a for queue in queues.values() for a in queue],'Process insertion/removal order differs')
        for a,o in actual['objects'].items():require(attrs(o['data'])==objects[a] and actual['children'][a]==children[a],'Owner attributes/child order changed')
        for a,n in actual['procs'].items():proc_links(a,unhex(n['data'],24))
        snapshots.append({'tick':p['tick'],'owners':[life.resolve('gobj',o['pointer']) for o in p['objects']],
            'processes':[{'id':life.resolve('proc',n['pointer']),'owner':life.resolve('gobj',processes[n['pointer']][0]),'priority':n['slink'],'callback':callback(int(processes[n['pointer']][2],16))} for n in p['procs']]})
    check_snapshot(seed)
    timeline=[(p['event_range'][0],'scheduler',p) for p in raw['scheduler_events']]
    timeline += [(p['event_range'][0],'life',p) for p in raw['lifecycle_points'] if not p['kind'].startswith('victims_')]
    timeline += [(p['event_range'][0],'snapshot',p) for p in raw['scheduler_points'][1:]]
    timeline += [(p['event_range'][0],'counter',p) for p in raw['lifecycle_boundaries']]
    timeline += [(p['event_range'][0],'geometry',p) for p in raw['geometry_points'] if p['tick']>154]
    for _,category,p in sorted(timeline,key=lambda e:e[0]):
        if category=='snapshot':check_snapshot(p);continue
        if category=='counter':require(int(p['next_serial'],16)==next_serial,'Unobserved or missing item allocation');continue
        if category=='geometry':
            require({x['item_pointer'] for x in p['items']}==set(items),'Live item snapshot differs from allocation ledger')
            for it in p['items']:
                d=unhex(it['item_header'],88);require(items[it['item_pointer']]==(it['gobj_pointer'],word(d,16),word(d,28)),'Live item generation rebound')
            continue
        tick=int(p['counters'][:8],16)+1;k=p['kind']
        if category=='scheduler':
            a=p['pointer'];d=unhex(p['after'] if k=='gobj_constructor_fields' else p['before'])
            if k=='gobj_constructor_fields':
                constructor(p);require(int(p['registers']['1a'],16)==0,'Only CreateGObj where0 insertion is qualified')
                creations['gobj']+=1;identity=life.birth('gobj',a,f'gobj/create/{creations["gobj"]}',tick,f'scheduler/{p["index"]}')
                objects[a]=attrs(p['after']);c,plink,priority=objects[a];children[a]=[]
                require(plink in owners,'Created owner plink out of bounds')
                chain=owners[plink];i=next((i for i,b in enumerate(chain) if objects[b][2]>priority),len(chain));chain.insert(i,a)
                log.append({'tick':tick,'kind':k,'id':identity,'classifier':c,'plink':plink,'priority':priority,'x34_unchanged':True})
            elif k=='proc_queued':
                require(p['after']==p['before'] and a==p['registers']['1e'],'Queued process observation differs')
                owner=d[16:20].hex();owner_id=life.resolve('gobj',owner);priority=d[12];cb=d[20:24].hex()
                require(p['owner_pointer']==owner and attrs(p['owner'])==objects[owner],'New process owner differs')
                require(d[13]&0xf0==0x30,'New process initial flags/epoch differ')
                require(priority in queues,'New process priority out of bounds')
                creations['proc']+=1;identity=life.birth('proc',a,f'proc/create/{creations["proc"]}',tick,f'scheduler/{p["index"]}')
                # QueueProc scans this owner and its previous owners, selecting
                # the newest same-priority child, then preceding plink tails.
                plink=objects[owner][1];chain=owners[plink];dst=None
                for b in reversed(chain[:chain.index(owner)+1]):
                    dst=next((x for x in children[b] if processes[x][1]==priority),None)
                    if dst is not None:break
                if dst is None:
                    dst=next((x for x in reversed(queues[priority]) if objects[processes[x][0]][1]<plink),None)
                queue=queues[priority];i=queue.index(dst)+1 if dst is not None else 0
                queue.insert(i,a);children[owner].insert(0,a);processes[a]=(owner,priority,cb)
                proc_links(a,d);require(unhex(p['owner'])[24:28].hex()==a,'Created process missing owner head')
                log.append({'tick':tick,'kind':k,'id':identity,'owner':owner_id,'priority':priority,'callback':callback(int(cb,16)),
                    'previous':life.resolve('proc',queue[i-1]) if i else None,'next':life.resolve('proc',queue[i+1]) if i+1<len(queue) else None})
            else:
                require(k in ('proc_free','proc_free_all') and a in processes and p['after'] is None,'Unknown/repeated process retirement')
                owner,priority,cb=processes[a];require(p['owner_pointer']==owner and attrs(p['owner'])==objects[owner],'Retired process owner differs')
                proc_links(a,d)
                if k=='proc_free_all':require(children[owner][0]==a,'RemoveAll retirement order differs')
                identity=life.retire('proc',a,tick);queues[priority].remove(a);children[owner].remove(a);del processes[a]
                log.append({'tick':tick,'kind':k,'id':identity,'owner':life.resolve('gobj',owner)})
        else:
            subject=p['subject'];gp=subject['gobj_pointer'];owner=life.resolve('gobj',gp)
            if k=='gobj_unlinked_free':
                require(not children[gp] and not any(v[0]==gp for v in items.values()),'Owner freed with live processes/userdata')
                life.retire('gobj',gp,tick);owners[objects[gp][1]].remove(gp);del objects[gp];del children[gp]
                log.append({'tick':tick,'kind':k,'id':owner});continue
            kind,serial=live_subject(subject);ip=subject['item_pointer']
            if k=='item_identity_initialized':
                require(serial==next_serial,'Nonsequential new item serial');next_serial=(next_serial+1)&0xffffffff
                require(not any(v[0]==gp for v in items.values()),'Owner already has live item userdata')
                creations['item']+=1;identity=life.birth('item',ip,f'item/kind/{kind}/serial/{serial}',tick,f'lifecycle/{p["index"]}');items[ip]=(gp,kind,serial)
                log.append({'tick':tick,'kind':k,'id':identity,'owner':owner,'item_kind':kind,'serial':serial})
            else:
                require(items.get(ip)==(gp,kind,serial),'Item free/request generation differs');identity=life.resolve('item',ip)
                if k=='item_destroy_requested':require(identity not in destroy_requested,'Repeated destroy request');destroy_requested.add(identity)
                elif k=='item_userdata_free':
                    require(identity in destroy_requested,'Item userdata free lacks destroy request');life.retire('item',ip,tick);del items[ip];userdata_freed.add(identity)
                else:raise ValueError('Unknown allocation lifecycle event')
                log.append({'tick':tick,'kind':k,'id':identity,'owner':owner})
    require(destroy_requested==userdata_freed,'Incomplete item destruction')
    return {'schema':'r21-allocation-generations-v1','scope':'Seed154 plus observed constructor/identity/process/free history through240; no unobserved lifetimes or full-state projection.',
        'generations':life.records,'events':log,'snapshots':snapshots,'created_counts':dict(creations),
        'reused_counts':dict(Counter(r['kind'] for r in life.records if r['reused_from'] is not None)),
        'final_live_counts':dict(Counter(k for k,a in life.live))},life
