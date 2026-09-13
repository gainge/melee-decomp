"""Synthetic protocol checks, separate from runtime or gameplay qualification."""
import ctypes
import ctypes.util
from pathlib import Path
import unittest

class BoundaryReaderTests(unittest.TestCase):
    def test_publication_and_continuity(self):
        library=ctypes.util.find_library('lua5.3')
        if not library: self.skipTest('Lua 5.3 shared library unavailable')
        lua=ctypes.CDLL(library)
        lua.luaL_newstate.restype=ctypes.c_void_p
        lua.luaL_openlibs.argtypes=[ctypes.c_void_p]
        lua.luaL_loadstring.argtypes=[ctypes.c_void_p,ctypes.c_char_p]
        lua.lua_pcallk.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_longlong,ctypes.c_void_p]
        lua.lua_tolstring.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_void_p]
        lua.lua_tolstring.restype=ctypes.c_char_p
        lua.lua_close.argtypes=[ctypes.c_void_p]
        path=(Path(__file__).parent/'lua/boundary_reader.lua').as_posix()
        code=r'''
package.preload.boundary_config=function() return {address=4096,code_address=8192,code_word=123} end
local seq,reads,torn,codeword=2,0,false,123
function ReadValue32(a)
 if a==8192 then return codeword end
 local i=(a-4096)/4
 if i==1 then reads=reads+1; if torn and reads>1 then return seq+2 end; return seq end
 if i==0 then return 0x54544231 end
 if i==2 then return 1 end
 if i==3 then return 64 end
 if i==63 then return seq end
 return 0
end
local b=dofile(READER_PATH)
assert(b.read().words['1']==2)
assert(b.read()==nil)
seq=3;assert(b.read()==nil)
seq=4;assert(b.read().words['1']==4)
seq=8;assert(not pcall(b.read))
b.reset();assert(b.read().words['1']==8)
seq=10;reads=0;torn=true;assert(b.read()==nil)
torn=false;assert(b.read().words['1']==10)
seq=8;assert(not pcall(b.read))
codeword=456;assert(not pcall(b.read))
'''.replace('READER_PATH', "'"+path.replace("'", "\\'")+"'")
        state=lua.luaL_newstate();lua.luaL_openlibs(state)
        try:
            self.assertEqual(lua.luaL_loadstring(state,code.encode()),0)
            status=lua.lua_pcallk(state,0,0,0,0,None)
            if status: self.fail(lua.lua_tolstring(state,-1,None).decode())
        finally: lua.lua_close(state)

    def test_ring_protocol(self):
        library=ctypes.util.find_library('lua5.3')
        if not library: self.skipTest('Lua 5.3 shared library unavailable')
        lua=ctypes.CDLL(library)
        lua.luaL_newstate.restype=ctypes.c_void_p
        lua.luaL_openlibs.argtypes=[ctypes.c_void_p]
        lua.luaL_loadstring.argtypes=[ctypes.c_void_p,ctypes.c_char_p]
        lua.lua_pcallk.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_longlong,ctypes.c_void_p]
        lua.lua_tolstring.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_void_p]
        lua.lua_tolstring.restype=ctypes.c_char_p
        lua.lua_close.argtypes=[ctypes.c_void_p]
        directory=Path(__file__).parent/'lua'
        import json
        code='READER_PATH='+json.dumps(str(directory/'ring_reader.lua'))+'\n'+(directory/'test_ring_reader.lua').read_text()
        state=lua.luaL_newstate();lua.luaL_openlibs(state)
        try:
            self.assertEqual(lua.luaL_loadstring(state,code.encode()),0)
            status=lua.lua_pcallk(state,0,0,0,0,None)
            if status: self.fail(lua.lua_tolstring(state,-1,None).decode())
        finally: lua.lua_close(state)

if __name__=='__main__':unittest.main()
