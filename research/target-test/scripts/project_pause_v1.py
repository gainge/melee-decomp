#!/usr/bin/env python3
"""Partial scheduler-only view of the separate pause fixture, not route V6."""
from audit_gdb_inputs import require
from audit_scheduler_v1 import graph,symbols
from pause_lifetimes_v1 import scheduler_lifetimes,invocation_lifetimes
from project_reference_v5 import InvocationProjection,V5_GAPS

GAPS=dict(V5_GAPS,pause_padding='Unqualified scene padding and bytes beyond the 0x40-byte scene object remain raw-only.')


class PauseProjection(InvocationProjection):
    def __init__(self,raw):
        self.raw=raw;self.addresses={};self.identities={};self.inventory={};self.references=[];self.exclusions=[]
        self.symbols=symbols();self.symbol_cache={}
        self.scheduler_ledger=scheduler_lifetimes(raw)
        self.invocation_ledger=invocation_lifetimes(raw) if raw['observation']=='Trace' else None
        seed=raw['scheduler_points'][0];g=graph(seed)
        # Every owner uses the same fixture-local structural anchor. This sidecar
        # does not assert cross-fixture player/item identity or allocation epochs.
        for o in seed['objects']:
            self.bind(int(o['pointer'],16),f'pause/seed154/plink/{o["plink"]}/ordinal/{o["ordinal"]}/classifier/{int(o["data"][:4],16)}/gobj')
        for owner,children in g['children'].items():
            for i,address in enumerate(children):self.bind(int(address,16),self.addresses[int(owner,16)]+f'/proc/{i}')
        for key,name in [('plink_heads_pointer','gobj/list_table'),('plink_tails_pointer','scheduler/plink_tails'),('queue_heads_pointer','scheduler/queue_heads'),('queue_index_pointer','scheduler/queue_index')]:
            for p in raw['scheduler_points']:self.bind(int(p[key],16),name)

    def run(self):
        raw=self.raw;records={}
        for key,handler in [('scheduler_points',self.scheduler_point),('scheduler_events',self.scheduler_event),('invocation_events',self.invocation_event)]:
            records[key]=[handler(p,(key,i)) for i,p in enumerate(raw[key])]
        records['pause_points']=[self.record(p,('pause_points',i),{'tick':self.scalar,
            'scene_state':lambda x,q:self.blob(x,q,76,refs={20:'code',24:'code',48:'code'},gaps={j:'pause_padding' for j in (28,60,64,68,72)}),
            'pause_menu_slot':self.bits(4),'event_range':self.exclude('packet_range')}) for i,p in enumerate(raw['pause_points'])]
        records['owner_retirements']=[]
        for i,p in enumerate(raw['lifecycle_points']):
            if p['kind']=='gobj_unlinked_free':
                records['owner_retirements'].append({'index':p['index'],'owner':self.ref(p['subject']['gobj_pointer'],('lifecycle_points',i,'subject','gobj_pointer'))})
        summary=self.invocation_ledger
        if summary is not None:
            summary={k:v for k,v in summary.items() if k not in ('visits','retirements','delayed_owner_removals')}
            for key,fields in [('visits',('pointer','owner')),('retirements',('pointer','callback_process')),('delayed_owner_removals',('pointer','owner'))]:
                summary[key]=[{k:self.addresses[int(v,16)] if k in fields else v for k,v in p.items()} for p in self.invocation_ledger[key]]
        return {'schema':'r21-pause-scheduler-sidecar-v1','scope':'Five scheduler snapshots, bounded retirements, nineteen scene-state reads and six traced passes only.',
            'identities':sorted(self.identities),'records':records,'invocation_summary':summary}


def project(raw):
    view=PauseProjection(raw);return view.run(),view
