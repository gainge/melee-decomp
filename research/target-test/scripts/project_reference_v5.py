#!/usr/bin/env python3
"""V5 adds bounded actual scheduler visits, decisions and callback call/return order."""
import argparse
import json
from pathlib import Path

from audit_gdb_inputs import BASE,digest
from audit_invocation_v1 import EXTRA,ledger
from project_reference_v4 import SchedulerProjection,V4_GAPS

V5_GAPS=dict(V4_GAPS,invocation_scratch='Register meaning not qualified at this invocation boundary.')


class InvocationProjection(SchedulerProjection):
    def __init__(self,raw):
        self.invocation_raw=raw;self.invocation_ledger=ledger(raw)
        super().__init__({k:v for k,v in raw.items() if k not in EXTRA})

    def invocation_event(self,v,p):
        kind=v['kind']
        def registers(x,q):
            rules={k:self.exclude('invocation_scratch') for k in x}
            rules.update({'1e':self.bits(4),'1f':self.bits(4)})
            if kind!='pass_begin':rules.update({'1b':self.pointer(),'1c':self.bits(4)})
            if kind=='invoke':rules.update({'3':self.pointer(),'c':self.pointer('code'),'18':self.pointer()})
            if kind=='return':rules['43']=self.pointer('code')
            return self.record(x,q,rules)
        def after(x,q):
            return self.record(x,q,{'1b':self.exclude('invocation_scratch') if kind in ('pass_begin','pass_end') else self.pointer(),
                                   '43':self.pointer('code') if kind=='invoke' else self.exclude('invocation_scratch')})
        def nullable(handler):return lambda x,q:self.scalar('not_read',q) if x is None else handler(x,q)
        return self.record(v,p,{'index':self.scalar,'kind':self.scalar,'pc':self.pointer('code'),'registers':registers,
            'counters':self.bits(12),'globals':lambda x,q:self.blob(x,q,24,refs={0:'dynamic',8:'dynamic',16:'dynamic',20:'dynamic'}),
            'current_owner':self.pointer(),'delayed':lambda x,q:self.blob(x,q,16,gaps={i:'scheduler_delayed_scratch' for i in (4,8,12)}),
            'process_data':nullable(self.process_header),'owner_pointer':nullable(self.pointer()),'owner_header':nullable(self.bits(8)),
            'resume_pc':self.pointer('code'),'after_counters':self.bits(12),'after_registers':after,'event_range':self.exclude('packet_range')})

    def run(self):
        out=super().run();out['schema']='r21-pointer-neutral-v5'
        out['records']['invocation_events']=[self.invocation_event(v,('invocation_events',i)) for i,v in enumerate(self.invocation_raw['invocation_events'])]
        out['records']['invocation_control_ranges']=[self.record(v,('invocation_control_ranges',i),{'enabled':self.scalar,'event_range':self.exclude('packet_range')}) for i,v in enumerate(self.invocation_raw['invocation_control_ranges'])]
        out['records']['invocation_window']=self.invocation_raw['invocation_window']
        out['invocation_summary']={k:v for k,v in self.invocation_ledger.items() if k not in ('visits','retirements','delayed_owner_removals')}
        out['invocation_summary']['visits']=[{k:(self.addresses[int(v,16)] if k in ('pointer','owner') else v) for k,v in row.items()} for row in self.invocation_ledger['visits']]
        out['invocation_summary']['retirements']=[{k:(self.addresses[int(v,16)] if k in ('pointer','callback_process') else v) for k,v in row.items()} for row in self.invocation_ledger['retirements']]
        out['invocation_summary']['delayed_owner_removals']=[{k:(self.addresses[int(v,16)] if k in ('pointer','owner') else v) for k,v in row.items()} for row in self.invocation_ledger['delayed_owner_removals']]
        return out


def project(raw):
    view=InvocationProjection(raw);return view.run(),view


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    path=BASE/'local/gdb-r21'/a.trial/'result.json';out,view=project(json.loads(path.read_text()))
    with a.output.open('x') as f:json.dump({'raw_sha256':digest(path),'projection':out,'inventory':view.inventory,'exclusion_reasons':V5_GAPS},f,indent=2);f.write('\n')
    print(f'V5 projected: {len(view.identities)} identities; {len(view.inventory)} field patterns')


if __name__=='__main__':main()
