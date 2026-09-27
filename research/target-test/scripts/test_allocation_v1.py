import unittest
from allocation_ledger_v1 import Generations


class GenerationTests(unittest.TestCase):
    def test_same_address_after_free_is_new_generation(self):
        g=Generations();g.birth('item','80c00000','item/serial/1',154,'seed');g.retire('item','80c00000',180)
        g.birth('item','80c00000','item/serial/11',181,'create')
        self.assertEqual(g.resolve('item','80c00000'),'item/serial/11')
        self.assertEqual(g.records[-1]['reused_from'],'item/serial/1');self.assertEqual(g.records[-1]['generation'],1)
        self.assertEqual(g.records[0]['retired_tick'],180)

    def test_same_tick_reuse_preserves_event_order(self):
        g=Generations();g.birth('proc','80c00000','a',180,'create');g.retire('proc','80c00000',180);g.birth('proc','80c00000','b',180,'create')
        self.assertEqual(g.resolve('proc','80c00000'),'b');self.assertEqual(len(g.records),2)

    def test_live_rebinding_rejects(self):
        g=Generations();g.birth('gobj','80c00000','a',154,'seed')
        with self.assertRaisesRegex(ValueError,'live generation'):g.birth('gobj','80c00000','b',181,'create')

    def test_cross_type_live_alias_rejects(self):
        g=Generations();g.birth('gobj','80c00000','a',154,'seed')
        with self.assertRaisesRegex(ValueError,'another live allocation type'):g.birth('proc','80c00000','b',181,'create')

    def test_stale_generation_cannot_resolve(self):
        g=Generations();g.birth('proc','80c00000','a',154,'seed');g.retire('proc','80c00000',180)
        with self.assertRaisesRegex(ValueError,'retired'):g.resolve('proc','80c00000')

    def test_duplicate_retirement_rejects(self):
        g=Generations();g.birth('proc','80c00000','a',154,'seed');g.retire('proc','80c00000',180)
        with self.assertRaises(ValueError):g.retire('proc','80c00000',181)

    def test_identity_cannot_return_under_another_address(self):
        g=Generations();g.birth('item','80c00000','item/serial/1',154,'seed');g.retire('item','80c00000',180)
        with self.assertRaisesRegex(ValueError,'Duplicate lifetime identity'):g.birth('item','80c00100','item/serial/1',181,'create')

    def test_null_and_unaligned_allocations_reject(self):
        for address in ('00000000','80c00001'):
            with self.assertRaises(ValueError):Generations().birth('gobj',address,'a',154,'seed')


def ledger_fixture():
    from test_scheduler_v1 import fixture,hexwords
    import copy
    seed=fixture();retired=fixture(157,True);returned=fixture(200)
    before='03'*56;after=bytearray.fromhex(before);after[:8]=bytes.fromhex('000602ff0000ffff');after[16:52]=bytes(36)
    ctor={'index':1,'kind':'gobj_constructor_fields','pointer':'80c01100','before':before,'after':after.hex(),
        'owner_pointer':None,'owner':None,'registers':{'1f':'80c01100','1b':'00000006','1c':'00000002','1d':'00000000','1a':'00000000'},
        'counters':hexwords(189,189,189),'event_range':[19000,19020]}
    proc=bytearray.fromhex(seed['procs'][2]['data']);proc[13]=48
    queued={'index':2,'kind':'proc_queued','pointer':'80c00300','before':proc.hex(),'after':proc.hex(),'owner_pointer':'80c01100',
        'owner':seed['objects'][1]['data'],'registers':{'1e':'80c00300'},'counters':hexwords(190,190,190),'event_range':[19100,19120]}
    free={'index':0,'kind':'proc_free_all','pointer':'80c00300','before':seed['procs'][2]['data'],'after':None,
        'owner_pointer':'80c01100','owner':seed['objects'][1]['data'],'counters':hexwords(155,155,155),'event_range':[15600,15620]}
    return {'observation':'Trace','scheduler_points':[seed,retired,fixture(168,True),fixture(180,True),returned,fixture(220),fixture(240)],
        'scheduler_events':[free,ctor,queued],
        'lifecycle_points':[{'index':0,'kind':'gobj_unlinked_free','subject':{'gobj_pointer':'80c01100','gobj':seed['objects'][1]['data']},'counters':hexwords(155,155,155),'event_range':[15630,15640]}],
        'lifecycle_boundaries':[{'tick':t,'next_serial':'0000000b','event_range':[t*100+80,t*100+82]} for t in range(154,241)],
        'lifecycle_window':[154,240],'geometry_points':[{'tick':154,'items':[],'event_range':[15400,15410]}]}


class AllocationLedgerTests(unittest.TestCase):
    def test_seed_free_and_reused_owner_process(self):
        from allocation_ledger_v1 import ledger
        out,_=ledger(ledger_fixture())
        self.assertEqual(out['created_counts'],{'gobj':1,'proc':1});self.assertEqual(out['reused_counts'],{'gobj':1,'proc':1})
        self.assertEqual(out['final_live_counts'],{'gobj':2,'proc':3})

    def test_missing_free_rejects_reuse(self):
        from allocation_ledger_v1 import ledger
        r=ledger_fixture();r['scheduler_events']=r['scheduler_events'][1:]
        for i,p in enumerate(r['scheduler_events']):p['index']=i
        with self.assertRaisesRegex(ValueError,'live processes'):ledger(r)

    def test_missing_constructor_rejects_new_owner(self):
        from allocation_ledger_v1 import ledger
        r=ledger_fixture();del r['scheduler_events'][1];r['scheduler_events'][1]['index']=1
        with self.assertRaisesRegex(ValueError,'retired gobj'):ledger(r)

    def test_missing_queue_event_rejects_snapshot(self):
        from allocation_ledger_v1 import ledger
        r=ledger_fixture();r['scheduler_events'].pop()
        with self.assertRaisesRegex(ValueError,'Snapshot membership'):ledger(r)

    def test_wrong_new_queue_link_rejects(self):
        from allocation_ledger_v1 import ledger
        r=ledger_fixture();p=r['scheduler_events'][2];p['before']=p['after']='80c00100'+p['before'][8:]
        with self.assertRaisesRegex(ValueError,'lifetime queue model'):ledger(r)

    def test_new_process_must_start_unvisited(self):
        from allocation_ledger_v1 import ledger
        r=ledger_fixture();p=r['scheduler_events'][2];d=bytearray.fromhex(p['before']);d[13]=0;p['before']=p['after']=d.hex()
        with self.assertRaisesRegex(ValueError,'initial flags'):ledger(r)

    def test_counter_change_without_creation_rejects(self):
        from allocation_ledger_v1 import ledger
        r=ledger_fixture();r['lifecycle_boundaries'][45]['next_serial']='0000000c'
        with self.assertRaisesRegex(ValueError,'missing item allocation'):ledger(r)


if __name__=='__main__':unittest.main()
