import copy
import unittest
from pause_lifetimes_v1 import invocation_lifetimes
from test_invocation_v1 import invocation_fixture
from test_scheduler_v1 import fixture,hexwords


def pause_fixture():
    first=invocation_fixture(mask=4);second=invocation_fixture()
    # Independent three-pass windows with a masked interval between them.
    for p in second['invocation_events']:
        p['index']+=len(first['invocation_events'])
        for field in ('counters','after_counters'):
            pred=int(p[field][:8],16)+13;p[field]=f'{pred:08x}'*3
        p['event_range']=[x+2000 for x in p['event_range']]
    r=copy.deepcopy(first);r['observation']='Trace'
    r['invocation_events']+=second['invocation_events'];r['invocation_window']=[154,170];r['invocation_windows']=[[154,157],[167,170]]
    r['invocation_control_ranges']+=copy.deepcopy(second['invocation_control_ranges'])
    for p in r['invocation_control_ranges'][2:]:p['event_range']=[x+2000 for x in p['event_range']]
    r['scheduler_points']=[first['scheduler_points'][0],first['scheduler_points'][1],fixture(167),fixture(170),fixture(172)]
    r['samples']=[{'finish':hexwords(i,i-1,i)} for i in range(1,173)]
    return r


class PauseLedgerTests(unittest.TestCase):
    def test_mask_then_resume(self):
        out=invocation_lifetimes(pause_fixture())
        self.assertEqual([p['completed_tick'] for p in out['passes']],[155,156,157,168,169,170])
        self.assertEqual([p['decisions'] for p in out['passes']],[{'invoke':2,'mask':1}]*3+[{'invoke':3}]*3)

    def test_event_in_unobserved_gap_rejects(self):
        r=pause_fixture();r['invocation_events'][0]['event_range']=[16500,16502]
        with self.assertRaises(ValueError):invocation_lifetimes(r)

    def test_changed_mask_inside_pass_rejects(self):
        r=pause_fixture();r['invocation_events'][1]['registers']['1e']='00000000'
        with self.assertRaisesRegex(ValueError,'current scheduler pass'):invocation_lifetimes(r)

    def test_missing_resumed_pass_rejects(self):
        r=pause_fixture();r['invocation_events']=r['invocation_events'][:-14]
        with self.assertRaisesRegex(ValueError,'Incomplete invocation window'):invocation_lifetimes(r)

    def test_wrong_scene_counter_phase_rejects(self):
        r=pause_fixture();r['invocation_events'][0]['counters']='0000009a000000990000009a'
        with self.assertRaisesRegex(ValueError,'counter phase'):invocation_lifetimes(r)

    def test_second_window_epoch_rejects(self):
        r=pause_fixture();p=next(p for p in r['invocation_events'] if p['kind']=='pass_begin' and p['counters'].startswith('000000a7'))
        p['globals']=p['globals'][:24]+'00000000'+p['globals'][32:]
        with self.assertRaisesRegex(ValueError,'epoch progression'):invocation_lifetimes(r)


def state_fixture():
    from test_scheduler_v1 import hexwords
    r={'observation':'Control','samples':[{'finish':hexwords(i,i-1,i),'gameplay':{'match':'00'*36+f'{i:08x}'+'00'*8}} for i in range(1,173)],'pause_points':[],'scheduler_points':[]}
    for tick in range(154,173):
        paused=155<=tick<168;d=bytearray(76);d[:12]=bytes.fromhex(r['samples'][tick-1]['finish']);d[16:20]=bytes((2,2,0,0)) if paused else bytes(4)
        d[32:40]=d[40:48]=(0x82fffa if paused else 0).to_bytes(8,'big')
        r['pause_points'].append({'tick':tick,'scene_state':d.hex(),'pause_menu_slot':f'{0 if paused else 99:08x}'})
        if tick in [154,157,167,170,172]:r['scheduler_points'].append({'tick':tick,'mask_pointer':'80479d80','mask':d[40:48].hex()})
    return r


class PauseStateTests(unittest.TestCase):
    def test_actual_field_offsets(self):
        from pause_state_v1 import states
        self.assertEqual([s['pause_flags'] for s in states(state_fixture())],[0]+[2]*13+[0]*5)

    def test_stale_comment_offset_not_accepted(self):
        from pause_state_v1 import states
        r=state_fixture();p=r['pause_points'][1];d=bytearray.fromhex(p['scene_state']);d[56:64]=d[40:48];d[40:48]=bytes(8);p['scene_state']=d.hex()
        with self.assertRaisesRegex(ValueError,'mask transition'):states(r)

    def test_wrong_menu_slot_rejects(self):
        from pause_state_v1 import states
        r=state_fixture();r['pause_points'][1]['pause_menu_slot']='00000063'
        with self.assertRaisesRegex(ValueError,'menu transition'):states(r)

    def test_wrong_scheduler_mask_pointer_rejects(self):
        from pause_state_v1 import states
        r=state_fixture();r['scheduler_points'][0]['mask_pointer']='80479d90'
        with self.assertRaisesRegex(ValueError,'snapshot binding'):states(r)


class PauseAllocationBoundaryTests(unittest.TestCase):
    def fixture(self):
        return {'lifecycle_boundaries':[{'tick':t,'next_serial':'0000000b'} for t in range(154,173)],
            'scheduler_points':[fixture(t) for t in (154,157,167,170,172)],'scheduler_events':[],'lifecycle_points':[],
            'scheduler_control_ranges':[{'phase':'gameplay','enabled':True,'event_range':[15450,15460]},
                {'phase':'gameplay','enabled':False,'event_range':[17200,17210]}]}

    def test_constant_allocation_counter(self):
        from pause_lifetimes_v1 import scheduler_lifetimes
        self.assertFalse(scheduler_lifetimes(self.fixture())['creation_or_reuse_observed'])

    def test_unobserved_allocation_rejects(self):
        from pause_lifetimes_v1 import scheduler_lifetimes
        r=self.fixture();r['lifecycle_boundaries'][5]['next_serial']='0000000c'
        with self.assertRaisesRegex(ValueError,'Unobserved item allocation'):scheduler_lifetimes(r)

    def test_missing_allocation_counter_rejects(self):
        from pause_lifetimes_v1 import scheduler_lifetimes
        r=self.fixture();del r['lifecycle_boundaries'][5]
        with self.assertRaisesRegex(ValueError,'Allocation counter coverage'):scheduler_lifetimes(r)


if __name__=='__main__':unittest.main()
