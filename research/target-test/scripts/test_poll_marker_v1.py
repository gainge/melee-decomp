import copy,json,unittest
from audit_gdb_inputs import BASE
from audit_poll_marker_v1 import remove_marker,decode
from make_poll_marker_v1 import build,FIRST,COUNT

ROOT=BASE/'local/gdb-r21'
@unittest.skipUnless((ROOT/'pichu-route-candidate-v1.dtm').exists(),'Requires pinned route')
class MarkerTests(unittest.TestCase):
    def test_only_unique_cstick_tags_change(self):
        before=(ROOT/'pichu-route-candidate-v1.dtm').read_bytes();after,recipe=build(before)
        expected={256+8*p+offset for p in range(FIRST,FIRST+COUNT) for offset in (6,7)}
        self.assertEqual({i for i,(a,b) in enumerate(zip(before,after)) if a!=b},expected)
        self.assertEqual(len({tuple(x['cstick_signed']) for x in recipe['tags']}),COUNT)
        self.assertEqual(after,(ROOT/'pichu-poll-marker-v1.dtm').read_bytes())

    def test_unpinned_input_rejected(self):
        with self.assertRaisesRegex(ValueError,'Pinned'):build(b'wrong movie')

    def test_projection_preserves_gameplay_and_padding_corruption(self):
        row=json.loads((ROOT/'first-target-01/result.json').read_text())['samples'][84]
        changed=copy.deepcopy(row);changed['gameplay']['fighter']['action']='deadbeef'
        self.assertNotEqual(remove_marker(changed),row)
        changed=copy.deepcopy(row);raw=bytearray.fromhex(row['raw']);raw[11]^=1;changed['raw']=raw.hex()
        self.assertNotEqual(remove_marker(changed),row)

    def test_recorded_mapping_and_input_consistency(self):
        trial=ROOT/'poll-marker-01'
        if not (trial/'result.json').exists():self.skipTest('Marker capture pending')
        r=json.loads((trial/'result.json').read_text());movie=(trial/'input.dtm').read_bytes()
        mapping=decode(r['samples'],movie);self.assertEqual(len(mapping),66)
        rows=copy.deepcopy(r['samples']);raw=bytearray.fromhex(rows[125]['raw']);raw[2]=42;rows[125]['raw']=raw.hex()
        with self.assertRaisesRegex(ValueError,'explain consumed'):decode(rows,movie)
