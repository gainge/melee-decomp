"""Input provenance, endpoint, and v2 compatibility rejection checks."""
import copy
import json
from pathlib import Path
import struct
import unittest

from dtm_intake import ROOT
from dtm_reference import input_mapping, sdk_sample, qualified_rows, IncompleteReference, displayed_centiseconds
from validation_contracts import validate, ContractError
from validation_compare import compare


class MappingTests(unittest.TestCase):
    def fixture(self):
        movie=bytes(256)+struct.pack('<H6B',0x4002,0,0,128,128,128,128)*8
        raw=(bytes.fromhex('010000000000000000000000'))*4
        lib=bytearray(52);lib[:5]=bytes([2,0,0,0,0]);lib[8:12]=(0x80400000).to_bytes(4,'big')
        producer={'sequence':1,'movie':{'payload_byte':32},'raw':raw.hex(),
                  'pad_lib':lib.hex(),'origin':bytes(48).hex()}
        lib[:5]=bytes([2,0,1,1,0])
        consumer={'tick':1,'consumption_sequence':2,'pad_lib':lib.hex(),'raw':raw.hex()}
        capture={'startup':{'serial_mode_spec':'0000030000000005'},
                 'raw_productions':[producer],'samples':[consumer]}
        return capture,movie

    def test_production_identity_not_consumption_cursor(self):
        capture,movie=self.fixture()
        capture['samples'][0]['movie_consumption']={'payload_byte':64}
        self.assertEqual(input_mapping(capture,movie)[0]['sources'][0]['movie_indices'],[0,1,2,3])

    def test_missing_and_corrupt_evidence(self):
        for change in ('missing','bad_cursor','wrong_raw','duplicate','wrong_queue'):
            with self.subTest(change=change):
                capture,movie=self.fixture()
                if change=='missing':capture['raw_productions']=[]
                elif change=='bad_cursor':capture['raw_productions'][0]['movie']['payload_byte']=31
                elif change=='wrong_raw':capture['samples'][0]['raw']='00'*48
                elif change=='duplicate':capture['samples'][0]['consumption_sequence']=1
                else:
                    lib=bytearray.fromhex(capture['samples'][0]['pad_lib']);lib[1]=1
                    capture['samples'][0]['pad_lib']=lib.hex()
                with self.assertRaises(ValueError):input_mapping(capture,movie)

    def test_calibration_and_connection(self):
        raw=sdk_sample(struct.pack('<H6B',0x4000,60,63,23,123,124,116),
                       bytes.fromhex('000002f7fcf43c3c00000000'))
        self.assertEqual(raw.hex(),'0000950400000003000000')
        self.assertEqual(sdk_sample(bytes(8),bytes(12)),bytes(10)+b'\xff')
        with self.assertRaisesRegex(ValueError,'origin request'):
            sdk_sample(struct.pack('<H6B',0xc000,0,0,128,128,128,128),bytes(12))

    def test_v1_rejects_cold_boot_kind(self):
        # Version dispatch must never reinterpret the historical savestate schema.
        with self.assertRaises(ContractError):
            validate({'schema':'btt.origin.v1','kind':'clock_cold_boot'})

    def test_v2_requires_complete_mapping(self):
        startup={'pad_lib':'00'*52,**{key:'00'*272 for key in ('master','copy','game')}}
        document={'schema':'btt.input.v2','representation':'observed_sdk_pad','coordinate':'scene_tick',
                  'sampling':'samples','startup':startup,'records':[{'index':1,'raw':'00'*48}],
                  'consumption':[]}
        with self.assertRaisesRegex(ContractError,'incomplete'):validate(document)

    def test_incomplete_terminal_is_not_a_bounded_pass(self):
        capture={'samples':[{'tick':1}]}
        with self.assertRaises(IncompleteReference):
            qualified_rows(capture,{'kind':'terminal','outcome':6,'expected_centiseconds':1195})
        with self.assertRaises(IncompleteReference):
            qualified_rows(capture,{'kind':'bounded','tick':2})

    def test_missing_or_duplicate_ticks(self):
        for ticks in [[],[1,3],[1,1]]:
            with self.subTest(ticks=ticks),self.assertRaises(IncompleteReference):
                qualified_rows({'samples':[{'tick':t} for t in ticks]}, {'kind':'bounded','tick':1})

    @unittest.skipUnless((ROOT/'research/target-test/local/captures/phase3-pichu11-production-01/result.json').exists(),
                         'local production qualification absent')
    def test_measured_nonuniform_mapping(self):
        folder=ROOT/'research/target-test/local/captures/phase3-pichu11-production-01'
        capture=json.loads((folder/'result.json').read_text())
        mapping=input_mapping(capture,(folder/'input.dtm').read_bytes())
        self.assertEqual(len(mapping),100)
        self.assertEqual(mapping[0]['sources'][0]['movie_indices'],[4568,4569,4570,4571])
        self.assertNotEqual(mapping[0]['sources'][0]['movie_indices'][0],
                            capture['samples'][0]['movie_consumption']['payload_byte']//8-4)

    @unittest.skipUnless((ROOT/'research/target-test/local/phase3/pichu11-95-case/case.json').exists(),
                         'qualified local case absent')
    def test_real_case_missing_fields_origin_and_float_divergence(self):
        folder=ROOT/'research/target-test/local/phase3/pichu11-95-case'
        case=json.loads((folder/'case.json').read_text())
        reference=json.loads((folder/'reference-core.json').read_text())
        incomplete=copy.deepcopy(reference);incomplete['observations'].pop()
        result=compare(case,incomplete,reference)
        self.assertEqual((result['status'],result['matched_prefix']),('incomplete_reference',0))
        actual=copy.deepcopy(reference);actual['origin_id']='wrong-origin'
        self.assertEqual(compare(case,reference,actual)['status'],'initialization_mismatch')
        actual=copy.deepcopy(reference)
        actual['observations'][0]['fields']['floor_normal']['value'][0]='3f800000'
        result=compare(case,reference,actual)
        self.assertEqual((result['status'],result['first_failure']['tick']),('gameplay_divergence',1))

    def test_displayed_centiseconds_follow_result_screen(self):
        # 40 subframes display as .67 (pikachu18_67), not 40*100//60 = 66.
        self.assertEqual([displayed_centiseconds(s) for s in (0, 30, 40, 54, 57, 59)],
                         [0, 50, 67, 90, 95, 99])
        self.assertEqual(displayed_centiseconds(40), int(99.0*40/59.0))

    @unittest.skipUnless((ROOT/'research/target-test/local/captures/phase3-pichu11-qualified-01/result.json').exists(),
                         'qualified local reference absent')
    def test_real_time_and_explicit_bounded_clip(self):
        capture=json.loads((ROOT/'research/target-test/local/captures/phase3-pichu11-qualified-01/result.json').read_text())
        with self.assertRaisesRegex(ValueError,'completion time'):
            qualified_rows(capture,{'kind':'terminal','outcome':6,'expected_centiseconds':1194})
        rows,_=qualified_rows(capture,{'kind':'bounded','tick':95})
        self.assertEqual(len(rows),95)
        capture['samples'].pop()
        with self.assertRaises(IncompleteReference):
            qualified_rows(capture,{'kind':'terminal','outcome':6,'expected_centiseconds':1195})


if __name__=='__main__':unittest.main()
