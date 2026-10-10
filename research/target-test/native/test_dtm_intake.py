"""Cold-boot intake rejection and coordinate semantics; no Dolphin launch."""
import copy
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import dtm_intake as intake


def movie():
    data=bytearray(256)
    data[:10]=b'DTM\x1aGALE01';data[11]=15;data[137]=1
    data[209:229]=bytes.fromhex(intake.REVISION)
    struct.pack_into('<QQQ',data,13,3,16,1)
    struct.pack_into('<Q',data,129,123)
    data.extend(struct.pack('<H6B',0xc003,255,100,0,255,128,127)*16)
    return data


class IntakeTests(unittest.TestCase):
    def test_coordinates_and_origin_flags(self):
        decoded=intake.decode(movie())
        self.assertEqual((decoded['record_count'],decoded['poll_groups'],decoded['header_frames']),(16,4,3))
        sample=decoded['records'][0]
        self.assertTrue(sample['connected'] and sample['get_origin'])
        self.assertEqual(sample['main'],[0,255])
        self.assertNotIn('port',sample)  # Runtime establishes actual polling order.

    def test_rejects_incompatible_movies(self):
        for offset,value in [(0,0),(11,1),(12,1),(137,0),(153,1),(161,1),(163,1),(209,0)]:
            with self.subTest(offset=offset):
                data=movie();data[offset]=value
                with self.assertRaises(ValueError): intake.decode(data)
        data=movie();data[257]|=0x10
        with self.assertRaisesRegex(ValueError,'reset/disc'):intake.decode(data)

    def test_truncated_and_limits(self):
        for data in [movie()[:-1],movie()[:-8]]:
            with self.assertRaises(ValueError):intake.decode(data)
        with self.assertRaisesRegex(ValueError,'limit'):intake.decode(movie(),15)
        with self.assertRaises(ValueError):intake.decode(movie(),True)

    def test_times(self):
        self.assertEqual(intake.centiseconds('11.95'),1195)
        self.assertEqual(intake.centiseconds('21.90'),2190)
        for value in ['NaN','Infinity','-1','0','11.955','wat']:
            with self.subTest(value=value),self.assertRaises(ValueError):intake.centiseconds(value)

    def test_atomic_immutable_bundle_and_artifact_check(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)/'case'
            intake.write_bundle(folder,{'case.json':{'status':'pending'}})
            entry=intake.artifact('case',folder/'case.json')
            intake.verify(entry)
            with self.assertRaises(ValueError):intake.write_bundle(folder,{})
            (folder/'case.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'changed'):intake.verify(entry)

    @unittest.skipUnless((intake.recording.CSS_DTM/'pichu/pichu11_95.dtm').exists(),'local recordings absent')
    def test_real_recordings_keep_configuration_and_bytes(self):
        for name,count,frames in [('pichu11_95.dtm',11580,1465),('pichu21_90.dtm',16436,2072)]:
            data=(intake.recording.CSS_DTM/'pichu'/name).read_bytes()
            decoded=intake.decode(data)
            self.assertEqual(decoded['record_count'],count)
            self.assertEqual(decoded['header_frames'],frames)
            self.assertEqual(bytes.fromhex(''.join(r['packed'] for r in decoded['records'])),data[256:])

    @unittest.skipUnless((intake.ROOT/'research/target-test/local/phase3/pichu11-95/capture-request.json').exists(),
                         'prepared local request absent')
    def test_request_metadata_cannot_override_movie_origin(self):
        path=intake.ROOT/'research/target-test/local/phase3/pichu11-95/capture-request.json'
        request=intake.load_request(path)
        with tempfile.TemporaryDirectory() as folder:
            changed=Path(folder)/'request.json'
            for field,value in [('clock',request['movie']['clock']+1),('header_frames',999)]:
                document=copy.deepcopy(request);document['movie'][field]=value
                changed.write_text(json.dumps(document))
                with self.assertRaisesRegex(ValueError,'metadata differs'):intake.load_request(changed)


if __name__=='__main__':unittest.main()
