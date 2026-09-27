import copy
import unittest

from audit_invocation_v1 import REGS,decision,ledger
from test_scheduler_v1 import fixture,hexwords


def invocation_fixture(mask=0,flags=0):
    seed=fixture();points=[seed,fixture(157)]
    for p in points:
        p['mask']=f'{mask:016x}'
        for n in p['procs']:
            d=bytearray.fromhex(n['data']);d[13]=flags;n['data']=d.hex()
    objects={o['pointer']:o for o in seed['objects']};memory={n['pointer']:bytearray.fromhex(n['data']) for n in seed['procs']}
    events=[];offset=15460
    def emit(kind,pred,epoch,node=None,data=None,priority=0,next_='00000000',owner=None):
        nonlocal offset
        regs={r:'00000000' for r in REGS};regs.update({'1b':node or '00000000','1c':f'{priority:08x}','1e':f'{mask&0xffffffff:08x}','1f':f'{mask>>32:08x}'})
        active=kind in ('invoke','return');owner=owner if active or kind=='visit' else None
        procdata=data.hex() if kind in ('visit','invoke') else None
        if kind=='invoke':regs.update({'3':owner,'18':owner,'c':data[20:24].hex()})
        if kind=='return':regs['43']='80390e00'
        current=owner if active else '00000000';gproc=node if active else '00000000'
        row={'index':len(events),'kind':kind,'pc':'80000000','registers':regs,'counters':f'{pred:08x}'*3,
             'globals':hexwords(int(next_,16),priority,int(gproc,16),epoch,0x80c02200,0x80c02300),
             'current_owner':current,'delayed':'00'*16,'process_data':procdata,
             'owner_pointer':owner if procdata is not None else None,'owner_header':objects[owner]['data'][:16] if procdata is not None else None,
             'resume_pc':'80000004','after_counters':f'{pred:08x}'*3,
             'after_registers':{'1b':next_ if kind=='advance' else regs['1b'],'43':regs['c'] if kind=='invoke' else regs['43']},
             'event_range':[offset,offset+2]}
        if kind=='pass_end':row['globals']=hexwords(0,1,0,epoch,0x80c02200,0x80c02300)
        events.append(row);offset+=2
    for pred,epoch in [(154,2),(155,0),(156,1)]:
        emit('pass_begin',pred,epoch)
        for n in seed['procs']:
            addr=n['pointer'];data=memory[addr];owner=data[16:20].hex();next_=data[4:8].hex()
            emit('visit',pred,epoch,addr,data,owner=owner)
            why=decision(data[13],epoch,mask,int(objects[owner]['data'][4:6],16))
            if why!='epoch':data[13]=(data[13]&~48)|(epoch<<4)
            if why=='invoke':
                emit('invoke',pred,epoch,addr,data,next_=next_,owner=owner)
                emit('return',pred,epoch,addr,data,next_=next_,owner=owner)
            emit('advance',pred,epoch,addr,data,next_=next_)
        emit('pass_end',pred,epoch,priority=2)
    return {'scheduler_points':points,'scheduler_events':[],'lifecycle_points':[],
            'invocation_window':[154,157],'invocation_events':events,
            'invocation_control_ranges':[{'enabled':True,'event_range':[15450,15460]},{'enabled':False,'event_range':[15700,15712]}]}


class DecisionTests(unittest.TestCase):
    def test_epoch_takes_precedence(self):self.assertEqual(decision(0xe0,2,1,0),'epoch')
    def test_mask_takes_precedence_over_flags(self):self.assertEqual(decision(0xc0,2,1<<63,63),'mask')
    def test_first_flag_precedes_second(self):self.assertEqual(decision(0xc0,2,0,0),'flags_1')
    def test_second_flag(self):self.assertEqual(decision(0x40,2,0,0),'flags_2')
    def test_unblocked_callback(self):self.assertEqual(decision(0x0f,2,0,0),'invoke')
    def test_epoch_three_is_initial_unvisited(self):self.assertEqual(decision(0x30,0,0,0),'invoke')
    def test_out_of_range_rejects(self):
        with self.assertRaises(ValueError):decision(0,3,0,0)


class InvocationLedgerTests(unittest.TestCase):
    def test_three_ordered_passes(self):
        out=ledger(invocation_fixture());self.assertEqual([p['visits'] for p in out['passes']],[3]*3)
        self.assertEqual(out['event_counts']['invoke'],9)

    def test_mask_skip_has_no_call_or_return(self):
        out=ledger(invocation_fixture(mask=4));self.assertEqual([p['decisions']['mask'] for p in out['passes']],[1]*3)

    def test_flag_skip_has_no_call_or_return(self):
        out=ledger(invocation_fixture(flags=128));self.assertNotIn('invoke',out['event_counts'])

    def test_already_visited_epoch_skips_first_pass(self):
        out=ledger(invocation_fixture(flags=32));self.assertEqual(out['passes'][0]['decisions'],{'epoch':3})

    def test_second_flag_skip(self):
        out=ledger(invocation_fixture(flags=64));self.assertEqual(out['passes'][0]['decisions'],{'flags_2':3})

    def test_missing_return_rejects(self):
        r=invocation_fixture();del r['invocation_events'][3]
        for i,p in enumerate(r['invocation_events']):p['index']=i
        with self.assertRaisesRegex(ValueError,'Missing callback'):ledger(r)

    def test_wrong_callback_target_rejects(self):
        r=invocation_fixture();r['invocation_events'][2]['registers']['c']='80000000'
        with self.assertRaisesRegex(ValueError,'target/LR'):ledger(r)

    def test_wrong_advance_target_rejects(self):
        r=invocation_fixture();r['invocation_events'][4]['after_registers']['1b']='00000000'
        with self.assertRaisesRegex(ValueError,'Next-process'):ledger(r)

    def test_decision_does_not_silently_drop_callback(self):
        r=invocation_fixture();p=r['invocation_events'][1];d=bytearray.fromhex(p['process_data']);d[13]|=128;p['process_data']=d.hex()
        with self.assertRaisesRegex(ValueError,'Unexpected callback'):ledger(r)

    def test_missing_pass_rejects(self):
        r=invocation_fixture();r['invocation_events']=r['invocation_events'][:-14]
        with self.assertRaisesRegex(ValueError,'Incomplete invocation window'):ledger(r)

    def test_wrong_live_child_rejects(self):
        r=invocation_fixture();p=r['invocation_events'][1];p['process_data']='80c00300'+p['process_data'][8:]
        with self.assertRaisesRegex(ValueError,'owner-child link'):ledger(r)

    def test_wrong_epoch_rejects(self):
        r=invocation_fixture();p=r['invocation_events'][0];p['globals']=p['globals'][:24]+'00000000'+p['globals'][32:]
        with self.assertRaisesRegex(ValueError,'epoch progression'):ledger(r)


if __name__=='__main__':unittest.main()
