"""Execute actual control logic with mock guest state; not gameplay equivalence."""
import ctypes
import ctypes.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
BASE=Path(__file__).parent

class WriterControlTests(unittest.TestCase):
    def test_game_over_contract_is_separate(self):
        from qualify_writer_control import domain
        words={str(i):0 for i in range(64)}
        words.update({str(k):v for k,v in {7:15,8:1,31:56,32:10,33:10,34:1,35:23,60:2,61:24}.items()})
        domain(words,'X')
        with self.assertRaises(RuntimeError):domain(words,'X',terminal=True)
        words.update({'50':1,'51':4})
        domain(words,'X',terminal=True)
        with self.assertRaises(RuntimeError):domain(words,'X')
        words['51']=6
        with self.assertRaises(RuntimeError):domain(words,'X',terminal=True)

    def test_lua_protocol(self):
        library=ctypes.util.find_library('lua5.3')
        if not library:self.skipTest('Lua 5.3 shared library unavailable')
        lib=ctypes.CDLL(library)
        lib.luaL_newstate.restype=ctypes.c_void_p
        lib.luaL_openlibs.argtypes=[ctypes.c_void_p]
        lib.luaL_loadstring.argtypes=[ctypes.c_void_p,ctypes.c_char_p]
        lib.lua_pcallk.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_longlong,ctypes.c_void_p]
        lib.lua_tolstring.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_void_p];lib.lua_tolstring.restype=ctypes.c_char_p
        lib.lua_close.argtypes=[ctypes.c_void_p]
        code='WRITER_PATH='+json.dumps(str(BASE/'lua/writer_control.lua'))+'\n'+(BASE/'lua/test_writer_control.lua').read_text()
        state=lib.luaL_newstate();lib.luaL_openlibs(state)
        try:
            self.assertEqual(lib.luaL_loadstring(state,code.encode()),0)
            if lib.lua_pcallk(state,0,0,0,0,None):self.fail(lib.lua_tolstring(state,-1,None).decode())
        finally:lib.lua_close(state)

    def test_guest_control_logic(self):
        if not shutil.which('gcc'):self.skipTest('GCC unavailable')
        source=(BASE/'instrumentation/boundary_control.inc').read_text()
        source='\n'.join(x for x in source.splitlines() if not x.startswith('#include'))
        stub=r'''
#include <stdint.h>
#include <string.h>
#include <assert.h>
typedef uint32_t u32;typedef uint16_t u16;typedef uint8_t u8;
typedef struct {u16 classifier;u8 user_data_kind;void* user_data;} HSD_GObj;
static struct {u32 unk_0,unk_4,unk_8;} gm_80479D58;
static u8 stage_info[0x700],HSD_PadGameStatus[1][0x44],vs[0x300],player[0x100];
static u32 seed=7,*seed_ptr=&seed;static u32 mode=15,minor=1;
static u32 gm_GetCurrentGameMode(void){return mode;}
static u32 gm_GetCurrentSceneIndex(void){return minor;}
static void* gmVs_GetSceneController(void){return vs;}
static void* Player_GetPtrForSlot(int slot){return player;}
'''
        checks=r'''
static void reset(u32 mode_arg,u32 n) {
 memset((void*)tt_ring_control,0,sizeof(tt_ring_control));
 memset((void*)tt_trial,0,sizeof(tt_trial));
 memset((void*)tt_start,0,sizeof(tt_start));memset((void*)tt_endpoint,0,sizeof(tt_endpoint));
 tt_trial[0]=9;tt_trial[1]=mode_arg;tt_trial[2]=n;gm_80479D58.unk_0=100;
}
int main(void) {
 u32 modes[2]={1,2},horizons[5]={1,8,60,120,600};int m,h;u32 i;
 for(m=0;m<2;m++)for(h=0;h<5;h++) {
  reset(modes[m],horizons[h]);tt_observe_boundary();
  assert(tt_trial[3]==1 && tt_start[4]==100 && tt_start[1]==18 && tt_start[63]==18);
  for(i=1;i<=horizons[h];i++){gm_80479D58.unk_0=100+i;tt_observe_boundary();}
  assert(tt_trial[3]==2 && tt_trial[6]==horizons[h]-1 && tt_trial[7]==9);
  assert(tt_endpoint[4]==100+horizons[h] && tt_endpoint[1]==18 && tt_endpoint[63]==18);
  assert(tt_ring_control[1]==(modes[m]==1 ? 2*(horizons[h]-1):0));
  gm_80479D58.unk_0++;tt_observe_boundary();assert(tt_endpoint[4]==100+horizons[h]);
 }
 reset(3,8);tt_observe_boundary();assert(tt_trial[3]==3);
 reset(1,0);tt_observe_boundary();assert(tt_trial[3]==3);
 reset(1,601);tt_observe_boundary();assert(tt_trial[3]==3);
 reset(1,8);gm_80479D58.unk_0=0xFFFFFFFA;tt_observe_boundary();assert(tt_trial[3]==3);
 reset(1,8);tt_observe_boundary();gm_80479D58.unk_0=109;tt_observe_boundary();assert(tt_trial[3]==3);
 reset(1,8);tt_observe_boundary();tt_observe_boundary();assert(tt_trial[3]==3);
 reset(1,8);tt_observe_boundary();gm_80479D58.unk_0++;minor=0;tt_observe_boundary();assert(tt_trial[3]==3);
 return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='tt-writer-test-') as directory:
            path=Path(directory);(path/'test.c').write_text(stub+source+checks)
            result=subprocess.run(['gcc','-std=c99','-O2','-Wno-pointer-to-int-cast','-Wno-int-to-pointer-cast',str(path/'test.c'),'-o',str(path/'test')],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(subprocess.run([str(path/'test')]).returncode,0)

if __name__=='__main__':unittest.main()
