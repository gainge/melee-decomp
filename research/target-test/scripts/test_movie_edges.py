import struct
import unittest
from audit_movie_edges import validate_edges

class MovieEdgeTests(unittest.TestCase):
    def fixture(self):
        rows=[];previous=0
        for value in [0,1024,1024,0]*3:
            state=struct.pack('>5I',value,previous,value&~previous,0,previous&~value).hex()
            rows.append({'raw':(value.to_bytes(2,'big')+bytes(46)).hex(),'master':state,'game':state})
            previous=value
        return rows
    def test_duplicate_press_on_hold_rejected(self):
        rows=self.fixture();validate_edges(rows)
        data=bytearray.fromhex(rows[2]['master']);struct.pack_into('>I',data,8,1024);rows[2]['master']=data.hex()
        with self.assertRaises(ValueError):validate_edges(rows)
    def test_game_input_lag_rejected(self):
        rows=self.fixture();rows[1]['game']=rows[0]['game']
        with self.assertRaises(ValueError):validate_edges(rows)
    def test_disconnected_input_rejected(self):
        rows=self.fixture();raw=bytearray.fromhex(rows[1]['raw']);raw[10]=255;rows[1]['raw']=raw.hex()
        with self.assertRaises(ValueError):validate_edges(rows)
