#!/usr/bin/env python3
"""V4 adds ordered scheduler identities in the completed154-180 observation window."""
import argparse
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_scheduler_v1 import EXTRA, graph, ledger
from project_reference_v1 import unhex
from project_reference_v3 import LifetimeProjection, V3_GAPS

V4_GAPS=dict(V3_GAPS,
    scheduler_owner_fields='GX links, object/userdata bindings and unknown +0x34 are outside this scheduler view.',
    scheduler_init_functions='Scheduler initialization function table/asset binding not captured.',
    scheduler_delayed_scratch='Delayed action is inactive at these boundaries; argument storage is not promoted.',
    scheduler_register='Scratch register meaning not established at the process-free instruction.')
V4_GAPS['process']='Older route records remain outside the four scheduler snapshots and bounded lifetime sidecar.'


class SchedulerProjection(LifetimeProjection):
    def __init__(self,raw):
        require(EXTRA<=set(raw),'Missing scheduler projection fields')
        self.scheduler_raw=raw;self.scheduler_ledger=ledger(raw)
        super().__init__({k:v for k,v in raw.items() if k not in EXTRA})

    def discover(self):
        super().discover()
        p=self.scheduler_raw['scheduler_points'][0];g=graph(p)
        for o in p['objects']:
            address=int(o['pointer'],16)
            if address not in self.addresses:
                classifier=int(o['data'][:4],16)
                self.bind(address,f'scheduler/seed154/plink/{o["plink"]}/ordinal/{o["ordinal"]}/classifier/{classifier}/gobj')
        for owner,chain in g['children'].items():
            for i,address in enumerate(chain):
                self.bind(int(address,16),self.addresses[int(owner,16)]+f'/seed154/proc/{i}')
        for key,identity in [('plink_heads_pointer','gobj/list_table'),('plink_tails_pointer','scheduler/plink_tails'),
                             ('queue_heads_pointer','scheduler/queue_heads'),('queue_index_pointer','scheduler/queue_index')]:
            for point in self.scheduler_raw['scheduler_points']:self.bind(int(point[key],16),identity)

    def owner_header(self,v,p):
        return self.blob(v,p,56,refs={8:'dynamic',12:'dynamic',24:'dynamic',28:'code',48:'code'},
                         gaps={i:'scheduler_owner_fields' for i in (16,20,40,44,52)})

    def process_header(self,v,p):
        return self.blob(v,p,24,refs={0:'dynamic',4:'dynamic',8:'dynamic',16:'dynamic',20:'code'})

    def pointer_array(self,v,p):
        size=len(unhex(v));return self.blob(v,p,size,refs={i:'dynamic' for i in range(0,size,4)})

    def scheduler_point(self,v,p):
        return self.record(v,p,{
            'tick':self.scalar,'init':lambda x,q:self.blob(x,q,12,refs={8:'data'},gaps={4:'scheduler_init_functions'}),
            'mask_pointer':self.pointer('data'),'mask':self.bits(8),
            'plink_heads_pointer':self.pointer(),'plink_tails_pointer':self.pointer(),
            'plink_heads':self.pointer_array,'plink_tails':self.pointer_array,
            'objects':lambda x,q:[self.record(o,(*q,i),{'pointer':self.pointer(),'plink':self.scalar,'ordinal':self.scalar,'data':self.owner_header}) for i,o in enumerate(x)],
            'globals':lambda x,q:self.blob(x,q,24,refs={0:'dynamic',8:'dynamic',16:'dynamic',20:'dynamic'}),
            'current_owner':self.pointer(),
            'delayed':lambda x,q:self.blob(x,q,16,gaps={i:'scheduler_delayed_scratch' for i in (4,8,12)}),
            'queue_heads_pointer':self.pointer(),'queue_index_pointer':self.pointer(),
            'queue_heads':self.pointer_array,'queue_index':self.pointer_array,
            'procs':lambda x,q:[self.record(n,(*q,i),{'pointer':self.pointer(),'slink':self.scalar,'ordinal':self.scalar,'data':self.process_header}) for i,n in enumerate(x)],
            'event_range':self.exclude('packet_range')})

    def scheduler_event(self,v,p):
        require(v['kind'] in ('proc_free','proc_free_all'),'Only observed process retirement qualified in V4')
        def regs(x,q):
            rules={r:self.exclude('scheduler_register') for r in x};rules.update({'3':self.pointer('data'),'4':self.pointer()})
            return self.record(x,q,rules)
        return self.record(v,p,{'index':self.scalar,'kind':self.scalar,'pc':self.pointer('code'),'registers':regs,
            'counters':self.bits(12),'pointer':self.pointer(),'before':self.process_header,
            'after':lambda x,q:self.scalar('not_read_after_free',q) if x is None else require(False,'Freed process read'),
            'owner_pointer':self.pointer(),'owner':self.owner_header,'resume_pc':self.pointer('code'),
            'after_counters':self.bits(12),'event_range':self.exclude('packet_range')})

    def run(self):
        result=super().run();result['schema']='r21-pointer-neutral-v4'
        for key,handler in [('scheduler_points',self.scheduler_point),('scheduler_events',self.scheduler_event)]:
            result['records'][key]=[handler(v,(key,i)) for i,v in enumerate(self.scheduler_raw[key])]
        result['records']['scheduler_control_ranges']=[self.record(v,('scheduler_control_ranges',i),
            {'phase':self.scalar,'enabled':self.scalar,'event_range':self.exclude('packet_range')})
            for i,v in enumerate(self.scheduler_raw['scheduler_control_ranges'])]
        result['scheduler_summary']={k:v for k,v in self.scheduler_ledger.items() if k!='retired_processes'}
        result['scheduler_summary']['retired_processes']=[dict(
            identity=self.addresses[int(r['pointer'],16)],owner=self.addresses[int(r['owner_pointer'],16)],
            event_index=r['event_index'],predecessor=r['predecessor']) for r in self.scheduler_ledger['retired_processes']]
        return result


def project(raw):
    view=SchedulerProjection(raw);return view.run(),view


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    path=BASE/'local/gdb-r21'/a.trial/'result.json';out,view=project(json.loads(path.read_text()))
    with a.output.open('x') as f:json.dump({'raw_sha256':digest(path),'projection':out,'inventory':view.inventory,'exclusion_reasons':V4_GAPS},f,indent=2);f.write('\n')
    print(f'V4 projected: {len(view.identities)} identities; {len(view.inventory)} field patterns')


if __name__=='__main__':main()
