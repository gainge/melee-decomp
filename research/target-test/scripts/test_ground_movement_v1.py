import copy
import struct
import unittest
from audit_ground_movement_v1 import coverage
from ground_movement_model_v1 import input_actions,number
from make_ground_movement_movie_v1 import CASES
from conditioning_model_v1 import condition


def fixture():
    recipe={'cases':[]};rows=[dict(scene_after=t,raw='00'*48,game='00'*272,
        gameplay=dict(fighter=dict(action='0000000e'),control=dict(input='00'*80))) for t in range(1,161)]
    tick=85;previous=0
    for label,x,n in CASES:
        recipe['cases'].append(dict(label=label,axes=[x,0,0,0],button=0,triggers=[0,0],candidate_ticks=n))
        for k in range(n):
            raw='0000'+f'{x%256:02x}'+'00'*45;button,channels=condition(raw)
            game=button.to_bytes(4,'big')+bytes(20)+channels+bytes(208)
            f=bytearray(80);f[:8]=game[32:40];f[60:64]=button.to_bytes(4,'big')
            f[72:76]=(button&~previous).to_bytes(4,'big');f[76:80]=(previous&~button).to_bytes(4,'big')
            action=18 if label.startswith('turn_') and k==0 else (15 if x else 14)
            rows[tick-1].update(raw=raw,game=game.hex(),gameplay=dict(fighter=dict(action=f'{action:08x}'),control=dict(input=f.hex())))
            previous=button;tick+=1
    return rows,recipe


class GroundCoverageTests(unittest.TestCase):
    def test_all_eight_consumed_runs_are_distinct_by_order(self):
        rows,r=fixture();c=coverage(rows,r)['cases'];self.assertEqual(len(c),8)
        self.assertEqual([x['start'] for x in c],[85,95,107,117,129,135,147,153])
    def test_measured_duration_not_universal_poll_stride(self):
        rows,r=fixture();rows[94]['raw']=rows[93]['raw'];c=coverage(rows,r)['cases']
        self.assertEqual((c[0]['end'],c[1]['start']),(95,96))
    def test_missing_direction_rejects(self):
        rows,r=fixture()
        for row in rows[106:116]:row['raw']='00'*48
        with self.assertRaisesRegex(ValueError,'case order'):coverage(rows,r)
    def test_reordered_direction_rejects(self):
        rows,r=fixture();rows[106]['raw']=rows[84]['raw']
        with self.assertRaisesRegex(ValueError,'case order'):coverage(rows,r)


class GroundActionTests(unittest.TestCase):
    def test_fighter_axes_edges_walk_turn_and_wait(self):
        rows,r=fixture();self.assertEqual(len(input_actions(dict(samples=rows),coverage(rows,r)['cases'])),8)
    def test_dash_does_not_satisfy_walk(self):
        rows,r=fixture();rows[84]['gameplay']['fighter']['action']='00000014'
        with self.assertRaisesRegex(ValueError,'Unexpected ground'):input_actions(dict(samples=rows),coverage(rows,r)['cases'])
    def test_missing_turn_rejects(self):
        rows,r=fixture();rows[106]['gameplay']['fighter']['action']='0000000f'
        with self.assertRaisesRegex(ValueError,'Missing grounded turn'):input_actions(dict(samples=rows),coverage(rows,r)['cases'])
    def test_no_idle_recovery_rejects(self):
        rows,r=fixture();rows[105]['gameplay']['fighter']['action']='0000000f'
        with self.assertRaisesRegex(ValueError,'Wait recovery'):input_actions(dict(samples=rows),coverage(rows,r)['cases'])
    def test_fighter_axis_disagreement_rejects(self):
        rows,r=fixture();s=rows[84]['gameplay']['control']['input'];rows[84]['gameplay']['control']['input']='00'*4+s[8:]
        with self.assertRaisesRegex(ValueError,'axes/triggers'):input_actions(dict(samples=rows),coverage(rows,r)['cases'])
    def test_lost_release_edge_rejects(self):
        rows,r=fixture();s=rows[94]['gameplay']['control']['input'];rows[94]['gameplay']['control']['input']=s[:152]+'00'*4
        with self.assertRaisesRegex(ValueError,'button edges'):input_actions(dict(samples=rows),coverage(rows,r)['cases'])
    def test_nonfinite_ground_velocity_rejects(self):
        with self.assertRaisesRegex(ValueError,'Nonfinite'):number('7fc00000')


if __name__=='__main__':unittest.main()
