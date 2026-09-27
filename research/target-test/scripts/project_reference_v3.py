#!/usr/bin/env python3
"""V3 includes bounded, provenance-checked remembered item victim identities."""
import argparse
import json
from pathlib import Path

from audit_gdb_inputs import BASE, digest, require
from audit_item_lifetimes_v1 import EXTRA, POINT_KEYS, REGISTERS, lifetime_ledger
from project_reference_v1 import unhex, word
from project_reference_v2 import JointProjection, V2_GAPS

V3_GAPS = dict(V2_GAPS,
    inactive_or_unobserved_victim='Uninitialized/disabled seed bytes or outside the lifecycle observation window; no victim lifetime promoted.',
    lifecycle_scratch='Unqualified scratch register or unrelated capsule argument; retained in raw evidence.',
    lifecycle_subject_fields='Only observed identity/classifier/backlink/serial fields have lifecycle semantics here.',
    lifecycle_capsule_fields='Only victim slots/cursors are added by this sidecar; other capsule fields remain in raw evidence.',
    lifecycle_unrelated='Unrelated GObj/capsule payload outside the primary fighter/item lifetime view.')


class LifetimeProjection(JointProjection):
    def __init__(self, raw):
        require(EXTRA <= set(raw), 'Missing lifecycle projection fields')
        self.lifecycle_raw=raw
        self.ledger=lifetime_ledger(raw)
        self.victims={(r['tick'],r['hitbox'],r['array'],r['entry']):r for r in self.ledger['proven_victim_references']}
        self.initialized={(r['tick'],r['hitbox']) for r in self.ledger['initialized_hitboxes']}
        self.item_ids={r['item_pointer']:r['identity'] for r in self.ledger['identities']}
        self.gobj_ids={r['gobj_pointer']:r['identity'] for r in self.ledger['identities']}
        super().__init__({k:v for k,v in raw.items() if k not in EXTRA})

    def discover(self):
        super().discover()
        fp=int(self.raw['samples'][153]['gameplay']['fighter_pointer'],16)
        for i in range(4):self.bind(fp+2324+312*i,f'player/0/entity/0/hitbox/{i}')
        for r in self.ledger['identities']:
            self.bind(int(r['item_pointer'],16),r['identity']+'/item')
            self.bind(int(r['gobj_pointer'],16),r['identity']+'/gobj')

    def hit_capsules(self,value,path):
        data=unhex(value,1248);refs={};gaps={};tick=self.raw['geometry_points'][path[1]]['tick']
        for i,base in enumerate(range(0,1248,312)):
            active=word(data,base)!=0
            if active:refs[base+72]='dynamic'
            else:gaps[base+72]='inactive_hit_joint'
            gaps[base+308]='hit_owner'
            for group,start in ((1,116),(2,212)):
                for entry in range(12):
                    off=base+start+8*entry
                    if (tick,i) in self.initialized:refs[off]='dynamic'
                    else:gaps[off]='inactive_or_unobserved_victim'
        result=self.blob(value,path,1248,refs=refs,gaps=gaps)
        for segment in result:
            off=segment['offset'];i,local=divmod(off,312)
            if 'reference' in segment and segment['reference'] is not None and local>=116:
                group=1 if local<212 else 2;entry=(local-(116 if group==1 else 212))//8
                evidence=self.victims.get((tick,i,group,entry))
                require(evidence is not None,'Projected victim lacks lifetime evidence')
                require(segment['reference']=={'id':evidence['identity']+'/item'},'Victim identity differs from provenance')
                segment['reference'].update(lifetime=evidence['lifetime'],creation_serial=evidence['creation_serial'])
        return result

    def nullable_pointer(self,value,path,mode='dynamic'):
        if value is None:return self.scalar('not_applicable',path)
        return self.pointer(mode)(value,path)

    def subject(self,value,path):
        if value is None:return self.scalar('not_applicable',path)
        known=value['gobj_pointer'] in self.gobj_ids
        if not known:return self.exclude('lifecycle_unrelated')(value,path)
        handlers={'gobj_pointer':self.pointer(),'gobj':lambda v,p:self.blob(v,p,56,
            refs={44:'dynamic',48:'code'},gaps={i:'lifecycle_subject_fields' for i in (8,12,16,20,24,28,32,36,40,52)})}
        if 'item_pointer' in value:
            handlers.update(item_pointer=self.pointer(),item_header=lambda v,p:self.blob(v,p,32,
                refs={4:'dynamic'},gaps={i:'lifecycle_subject_fields' for i in (0,8,12)}))
        return self.record(value,path,handlers)

    def capsule(self,value,path):
        if value is None:return self.scalar('not_applicable',path)
        # Sidecar has raw disabled garbage before clear: only null/known item references qualify.
        data=unhex(value,312);refs={};gaps={i:'lifecycle_capsule_fields' for i in range(0,64,4)}
        gaps.update({i:'lifecycle_capsule_fields' for i in range(72,116,4)});gaps[308]='hit_owner'
        for start in (116,212):
            for i in range(12):
                off=start+8*i
                if word(data,off)==0 or data[off:off+4].hex() in self.item_ids:refs[off]='dynamic'
                else:gaps[off]='inactive_or_unobserved_victim'
        return self.blob(value,path,312,refs=refs,gaps=gaps)

    def lifecycle_point(self,value,path):
        require(set(value)==POINT_KEYS,'Lifecycle point inventory mismatch')
        relevant=value['hitbox_index'] is not None
        kind=value['kind']
        def registers(v,p):
            handlers={r:self.exclude('lifecycle_scratch') for r in REGISTERS}
            handlers['43']=self.pointer('code')
            if kind=='item_identity_initialized':handlers.update({'1a':self.pointer(),'1c':self.pointer()})
            elif kind=='item_destroy_requested':handlers['3']=self.pointer()
            elif kind=='item_userdata_free':handlers.update({'3':self.pointer('data'),'4':self.pointer()})
            elif kind=='gobj_unlinked_free':
                handlers['3']=self.pointer('data')
                if value['subject']['gobj_pointer'] in self.gobj_ids:handlers['4']=self.pointer()
            elif relevant:
                handlers['3']=self.pointer()
                if kind=='victims_copy':handlers['4']=self.pointer()
                elif kind.startswith('victims_insert_'):
                    handlers['4']=self.bits(4);handlers['5']=self.pointer()
                elif kind=='victims_remove_1':handlers['4']=self.pointer()
            return self.record(v,p,handlers)
        return self.record(value,path,{'index':self.scalar,'kind':self.scalar,'pc':self.pointer('code'),
            'registers':registers,'counters':self.bits(12),'subject':self.subject,
            'capsule_pointer':self.nullable_pointer,'hitbox_index':lambda v,p:self.scalar('not_applicable' if v is None else v,p),
            'capsule_before':self.capsule,'capsule_after':self.capsule,'copy_source':self.capsule,
            'resume_pc':self.pointer('code'),'resume_word':self.bits(4),
            'return_r3':self.bits(4) if relevant and kind.startswith('victims_insert_') else self.exclude('lifecycle_scratch'),
            'after_counters':self.bits(12),'event_range':self.exclude('packet_range')})

    def run(self):
        result=super().run();result['schema']='r21-pointer-neutral-v3'
        result['records']['lifecycle_points']=[self.lifecycle_point(p,('lifecycle_points',i)) for i,p in enumerate(self.lifecycle_raw['lifecycle_points'])]
        result['records']['lifecycle_boundaries']=[self.record(p,('lifecycle_boundaries',i),
            {'tick':self.scalar,'next_serial':self.bits(4),'event_range':self.exclude('packet_range')})
            for i,p in enumerate(self.lifecycle_raw['lifecycle_boundaries'])]
        result['records']['lifecycle_control_ranges']=[self.record(p,('lifecycle_control_ranges',i),
            {'enabled':self.scalar,'event_range':self.exclude('packet_range')}) for i,p in enumerate(self.lifecycle_raw['lifecycle_control_ranges'])]
        result['records']['lifecycle_window']=self.lifecycle_raw['lifecycle_window']
        result['lifetime_summary']={k:v for k,v in self.ledger.items() if k not in ('identities','active_victim_references','proven_victim_references')}
        result['lifetime_summary']['identities']=[{k:v for k,v in r.items() if k not in ('item_pointer','gobj_pointer')}
                                                  for r in self.ledger['identities']]
        return result


def project(raw):
    view=LifetimeProjection(raw);return view.run(),view


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    rawpath=BASE/'local/gdb-r21'/a.trial/'result.json';out,view=project(json.loads(rawpath.read_text()))
    with a.output.open('x') as f:json.dump({'raw_sha256':digest(rawpath),'projection':out,'inventory':view.inventory,'exclusion_reasons':V3_GAPS},f,indent=2);f.write('\n')
    print(f'V3 projected: {len(view.identities)} identities; {len(view.inventory)} field patterns')


if __name__=='__main__':main()
