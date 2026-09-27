import copy
import unittest

from audit_scheduler_v1 import constructor, graph, ledger


def hexwords(*words):return b''.join(w.to_bytes(4,'big') for w in words).hex()


def fixture(tick=154,retired=False):
    o1,o2=0x80c01000,0x80c01100;a,b,c=0x80c00100,0x80c00200,0x80c00300
    def obj(addr,link,proc):
        d=bytearray(56);d[:2]=b'\0\6';d[2]=link;d[24:28]=proc.to_bytes(4,'big')
        return {'pointer':f'{addr:08x}','plink':link,'ordinal':0,'data':d.hex()}
    def proc(addr,child,next_,prev,owner,ordinal):
        return {'pointer':f'{addr:08x}','slink':0,'ordinal':ordinal,'data':hexwords(child,next_,prev,0,owner,0x80080e18)}
    p={'tick':tick,'init':'02020100'+'00000000'+'80479d80','mask_pointer':'80479d80','mask':'00'*8,
       'plink_heads_pointer':'80c02000','plink_tails_pointer':'80c02100',
       'plink_heads':hexwords(0,o1,0 if retired else o2),'plink_tails':hexwords(0,o1,0 if retired else o2),
       'objects':[obj(o1,1,b)]+([] if retired else [obj(o2,2,c)]),
       'globals':hexwords(0,1,0,1,0x80c02200,0x80c02300),'current_owner':'00000000','delayed':'00'*16,
       'queue_heads_pointer':'80c02200','queue_index_pointer':'80c02300','queue_heads':hexwords(a,0),
       'queue_index':hexwords(0,b,0 if retired else c,0,0,0),
       'procs':[proc(a,0,b,0,o1,0),proc(b,a,0 if retired else c,a,o1,1)]+([] if retired else [proc(c,0,0,b,o2,2)]),
       'event_range':[tick*100,tick*100+50]}
    return p


def ledger_fixture():
    seed=fixture();event={'index':0,'kind':'proc_free_all','pointer':'80c00300','owner_pointer':'80c01100',
                          'before':seed['procs'][2]['data'],'counters':'0000009c'*3,'event_range':[15600,15620]}
    return {'scheduler_points':[seed,*[fixture(t,True) for t in (157,168,180)]],
            'scheduler_events':[event],
            'scheduler_control_ranges':[{'phase':'gameplay','enabled':True,'event_range':[15450,15458]},
                                        {'phase':'gameplay','enabled':False,'event_range':[18050,18058]}],
            'lifecycle_points':[{'kind':'gobj_unlinked_free','subject':{'gobj_pointer':'80c01100'},'event_range':[15630,15640]}]}


class SchedulerGraphTests(unittest.TestCase):
    def test_ordered_owner_and_global_views(self):
        g=graph(fixture());self.assertEqual(g['children']['80c01000'],['80c00200','80c00100'])

    def test_bad_tail_index_rejects(self):
        p=fixture();p['queue_index']=hexwords(0,0x80c00100,0x80c00300,0,0,0)
        with self.assertRaisesRegex(ValueError,'tail index'):graph(p)

    def test_duplicate_node_rejects(self):
        p=fixture();p['procs'].append(p['procs'][0])
        with self.assertRaisesRegex(ValueError,'Duplicate'):graph(p)

    def test_owner_chain_cycle_rejects(self):
        p=fixture();p['procs'][0]['data']='80c00200'+p['procs'][0]['data'][8:]
        with self.assertRaisesRegex(ValueError,'cyclic owner'):graph(p)

    def test_missing_owner_rejects(self):
        p=fixture();d=p['procs'][0]['data'];p['procs'][0]['data']=d[:32]+'80c01200'+d[40:]
        with self.assertRaisesRegex(ValueError,'owner mismatch'):graph(p)

    def test_callback_unresolved_rejects(self):
        p=fixture();d=p['procs'][0]['data'];p['procs'][0]['data']=d[:40]+'817ffffc'
        with self.assertRaisesRegex(ValueError,'callback'):graph(p)

    def test_reordered_serialized_records_rejects(self):
        p=fixture();p['procs'][0],p['procs'][1]=p['procs'][1],p['procs'][0]
        with self.assertRaisesRegex(ValueError,'incomplete/reordered'):graph(p)

    def test_active_callback_at_completed_boundary_rejects(self):
        p=fixture();p['current_owner']='80c01000'
        with self.assertRaisesRegex(ValueError,'still active'):graph(p)

    def test_process_free_and_owner_retirement(self):
        out=ledger(ledger_fixture());self.assertEqual(len(out['retired_processes']),1)
        self.assertEqual(out['snapshot_counts'][-1]['processes'],2)

    def test_missing_free_rejects(self):
        p=ledger_fixture();p['scheduler_events']=[]
        with self.assertRaisesRegex(ValueError,'Owner freed with live'):ledger(p)

    def test_duplicate_free_rejects(self):
        p=ledger_fixture();q=copy.deepcopy(p['scheduler_events'][0]);q['index']=1;q['event_range']=[15620,15624];p['scheduler_events'].append(q)
        with self.assertRaisesRegex(ValueError,'repeated process free'):ledger(p)

    def test_creation_not_silently_aliased_to_seed(self):
        p=ledger_fixture();p['scheduler_events'][0]['kind']='proc_queued'
        with self.assertRaisesRegex(ValueError,'new scheduler epoch'):ledger(p)


class ConstructorTests(unittest.TestCase):
    def point(self):
        before=bytearray([3]*56);after=bytearray(before);after[:8]=bytes.fromhex('000408ff0000ffff');after[16:52]=bytes(36)
        return {'pointer':'80c01000','before':before.hex(),'after':after.hex(),'owner':None,'owner_pointer':None,
                'registers':{'1f':'80c01000','1b':'00000004','1c':'00000008','1d':'00000000'}}

    def test_nonzero_unwritten_x34(self):
        p=constructor(self.point());self.assertTrue(p['x34_nonzero']);self.assertTrue(p['x34_unchanged'])

    def test_changed_x34_rejects(self):
        p=self.point();p['after']=p['after'][:104]+'00000000'
        with self.assertRaisesRegex(ValueError,'write set'):constructor(p)

    def test_missing_initialized_field_rejects(self):
        p=self.point();p['after']=p['after'][:48]+'03030303'+p['after'][56:]
        with self.assertRaisesRegex(ValueError,'write set'):constructor(p)


if __name__=='__main__':unittest.main()
