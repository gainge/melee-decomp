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

    def test_ibg_request_requires_exact_code_and_boolean(self):
        import dolphin_linux
        with tempfile.TemporaryDirectory() as tmp, patch.object(dolphin_linux, 'runtime', return_value={
                'identity': 'test', 'manifest_sha256': '0' * 64}):
            folder = Path(tmp)
            dtm = folder / 'boot.dtm'
            dtm.write_bytes(movie())
            request = intake.prepare_generated(dtm, 'giga-bowser', 'flipper', folder / 'request',
                                               course='bowser-targets', bounded_ticks=198, ibg=True)
            self.assertEqual(intake.load_generated_request(request), request)
            base = intake.gecko_for('giga-bowser', 'bowser-targets')
            self.assertEqual(request['gecko'], base + [{'name': 'Invincibility Bypass Glitch',
                                                         'lines': ['0416B074 38600000']}])
            for altered in (dict(request, gecko=base), dict(request, ibg=1), dict(request, ibg=False),
                            {k: v for k, v in request.items() if k != 'ibg'}):
                with self.assertRaises(ValueError):
                    intake.load_generated_request(altered)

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

    def test_bonus_movie_requires_matching_stage_and_gecko(self):
        import dolphin_linux
        with tempfile.TemporaryDirectory() as tmp, patch.object(dolphin_linux, 'runtime', return_value={
                'identity': 'test', 'manifest_sha256': '0' * 64}):
            folder = Path(tmp)
            dtm = folder / 'boot.dtm'
            dtm.write_bytes(movie())
            request = intake.prepare_generated(dtm, 'male-wireframe', 'stage-test', folder / 'request',
                                               course='mario-targets', bounded_ticks=3)
            self.assertEqual(intake.load_generated_request(request), request)
            for change in ('missing', 'wrong', 'gecko'):
                with self.subTest(change=change):
                    altered = copy.deepcopy(request)
                    if change == 'missing':
                        del altered['force_stage']
                    elif change == 'wrong':
                        altered['force_stage'] += 1
                    else:
                        altered['gecko'].pop()
                    with self.assertRaisesRegex(ValueError, 'forced stage|gecko codes'):
                        intake.load_generated_request(altered)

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

if __name__=='__main__':unittest.main()
