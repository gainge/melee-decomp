import copy
import json
import struct
import unittest
from audit_gdb_inputs import BASE
from fighter_input_model_v1 import convert,model
from audit_fighter_input_v1 import audit,coverage


def fixture(x=0,y=0,l=0,r=0,button=0):
    game=bytearray(272);struct.pack_into('>I',game,0,button);struct.pack_into('>8f',game,32,x/80,y/80,1,-1,l/140,r/140,0,0)
    return dict(before_input=bytes(80).hex(),before_flags=bytes(20).hex(),game=game.hex(),
                common=struct.pack('>7f',.28,.28,.25,.25,.3,.35,.25).hex(),player=bytes(16).hex(),selector='00000000',route='0f0f01010000',single_button='00')

class ConversionTests(unittest.TestCase):
    def test_signed_stick_dead_zone(self):
        for axis in ('x','y'):
            for value,expected in [(22,0),(-22,0),(23,23/80),(-23,-23/80)]:
                out,_=convert(fixture(**{axis:value}));offset=0 if axis=='x' else 4
                self.assertEqual(bytes.fromhex(out)[offset:offset+4],struct.pack('>f',expected))
    def test_trigger_equal_threshold_and_max(self):
        for l,r,expected in [(42,42,0),(42,43,43/140),(43,42,43/140)]:
            out,_=convert(fixture(l=l,r=r));b=bytes.fromhex(out)
            self.assertEqual(b[48:52],struct.pack('>f',expected))
            self.assertEqual(int.from_bytes(b[60:64],'big'),0x80000000 if expected else 0)
    def test_target_test_suppresses_cstick(self):
        out,_=convert(fixture());self.assertEqual(bytes.fromhex(out)[24:32],bytes(8))
    def test_saved_history_and_edges(self):
        p=fixture(button=512);b=bytearray(80);struct.pack_into('>f',b,16,.5);struct.pack_into('>I',b,68,256);p['before_input']=b.hex()
        out,flags=convert(p);out=bytes.fromhex(out)
        self.assertEqual(out[8:12],struct.pack('>f',.5));self.assertEqual(out[64:68],(256).to_bytes(4,'big'))
        self.assertEqual(out[72:80],struct.pack('>2I',512,256));self.assertEqual(bytes.fromhex(flags)[5],16)
    def test_current_history(self):
        p=fixture();b=bytearray(80);struct.pack_into('>f',b,0,-.5);p['before_input']=b.hex();f=bytearray(20);f[5]=16;p['before_flags']=f.hex()
        out,_=convert(p);self.assertEqual(bytes.fromhex(out)[8:12],struct.pack('>f',-.5))
    def test_unsupported_hitlag_and_digital_reject(self):
        p=fixture();f=bytearray(20);f[1]=4;p['before_flags']=f.hex()
        with self.assertRaisesRegex(ValueError,'Hitlag'):convert(p)
        with self.assertRaisesRegex(ValueError,'Digital'):convert(fixture(button=32))

class CaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=BASE/'local/gdb-r21/fighter-input-02/result.json'
        if not path.exists():raise unittest.SkipTest('Completed local Trace required')
        cls.raw=json.loads(path.read_text())
    def test_live_conversion_and_model(self):
        self.assertEqual(model(self.raw['conversion_points'])['points'],96)
    def test_threshold_mutation_rejects(self):
        points=copy.deepcopy(self.raw['conversion_points']);points[0]['common']='00000000'+points[0]['common'][8:]
        with self.assertRaisesRegex(ValueError,'Live common'):model(points)
    def test_after_input_mutation_rejects(self):
        points=copy.deepcopy(self.raw['conversion_points']);b=bytearray.fromhex(points[0]['after_input']);b[0]^=1;points[0]['after_input']=b.hex()
        with self.assertRaisesRegex(ValueError,'conversion/history'):model(points)
    def test_missing_matrix_value_rejects(self):
        rows=copy.deepcopy(self.raw['samples']);i=next(i for i,r in enumerate(rows) if r['raw'][4:6]=='17');rows[i]['raw']=rows[i-1]['raw']
        # Remove every occurrence of the same plateau, since consumed dwell is measured.
        for row in rows:
            if row['raw'][4:6]=='17':row['raw']=rows[i-1]['raw']
        with self.assertRaisesRegex(ValueError,'Missing/reordered'):coverage(rows)

if __name__=='__main__':unittest.main()
