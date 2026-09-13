import copy,json,unittest
from audit_gdb_inputs import BASE
from audit_route_geometry_v1 import geometry,item_reads
from make_route_alignment_v1 import build,REMOVED_POLL

ROOT=BASE/'local/gdb-r21'
@unittest.skipUnless((ROOT/'route-geometry-01/result.json').exists(),'Requires original geometry fixture')
class GeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r=json.loads((ROOT/'route-geometry-01/result.json').read_text());cls.events=json.loads((ROOT/'route-geometry-01/rsp-events.json').read_text());cls.point=cls.r['geometry_points'][0]
    def test_recorded_objects_resolve_all_target_slots(self):
        self.assertEqual({x['slot'] for x in geometry(self.point,self.events)},set(range(199,209)))
    def test_item_backlink_corruption_rejected(self):
        item=copy.deepcopy(self.point['items'][0]);item['item_header']=item['item_header'][:8]+'80000000'+item['item_header'][16:]
        with self.assertRaisesRegex(ValueError,'backlink'):item_reads(item)
    def test_missing_live_item_rejected(self):
        p=copy.deepcopy(self.point);p['items']=p['items'][:-1]
        with self.assertRaisesRegex(ValueError,'Incomplete'):geometry(p,self.events)
    def test_hitbox_geometry_corruption_rejected(self):
        p=copy.deepcopy(self.point);p['fighter_hit_capsules']='ff'+p['fighter_hit_capsules'][2:]
        with self.assertRaisesRegex(ValueError,'packet/metadata'):geometry(p,self.events)
    def test_alignment_is_one_pinned_idle_poll_removal(self):
        original=(ROOT/'pichu-route-candidate-v1.dtm').read_bytes();changed,recipe=build(original);off=256+8*REMOVED_POLL
        self.assertEqual(changed[:off],original[:off]);self.assertEqual(changed[off:-8],original[off+8:]);self.assertEqual(len(changed),len(original))
        self.assertEqual(changed,(ROOT/'pichu-route-aligned-v1.dtm').read_bytes());self.assertEqual(recipe['status'],'timing_adjustment_candidate_requires_consumed_input_validation')
    def test_alignment_rejects_unpinned_movie(self):
        with self.assertRaisesRegex(ValueError,'Pinned'):build(b'not the reference')
