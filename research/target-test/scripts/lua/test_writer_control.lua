local config={control_address=10000,writer_control={tt_trial=8192,tt_start=4096,tt_endpoint=4352}}
package.loaded.boundary_config=nil
package.preload.boundary_config=function() return config end
local memory,writes={},{ }
function ReadValue32(a) return memory[a] or 0 end
function WriteValue32(a,v) writes[#writes+1]={a,v};memory[a]=v end
local function fresh()
 memory={};writes={};return dofile(WRITER_PATH)
end
local function record(a,serial,counter)
 for i=0,63 do memory[a+4*i]=0 end
 memory[a]=0x54544233;memory[a+4]=serial*2;memory[a+8]=3;memory[a+12]=64
 memory[a+16]=counter;memory[a+252]=serial*2
end
local m=fresh();m.request('off','X',8,9);m.loaded(1)
assert(#writes==4 and writes[4][1]==8192 and writes[4][2]==9)
assert(memory[8196]==2 and memory[8200]==8)
for _,w in ipairs(writes) do assert(w[1]>=8192 and w[1]<=8204) end
local output={};local function emit(row) output[#output+1]=row end
record(4096,9,100);memory[8204]=1;memory[8208]=100;memory[8212]=108
m.poll(emit);assert(#output==0)
record(4352,9,108);memory[8216]=7;memory[8220]=9;memory[8204]=2
m.poll(emit);assert(output[1].event=='writer_end' and output[1].interiors==7)
m.poll(emit);assert(#output==1)
m=fresh();m.request('on','-',1,10);m.loaded(2)
record(4096,10,200);record(4352,10,201)
memory[8204]=2;memory[8208]=200;memory[8212]=201;memory[8216]=0;memory[8220]=10
output={};m.poll(emit);assert(output[1].interiors==0)
m=fresh();m.request('on','-',8,11);memory[4096+4]=2;assert(not pcall(m.loaded,3)) -- stale fixture
m=fresh();m.request('on','-',8,12);m.loaded(3);memory[8204]=3;assert(not pcall(m.poll,emit))
m=fresh();m.request('on','-',8,13);m.loaded(3);memory[8192]=14;assert(not pcall(m.poll,emit))
m=fresh();m.request('on','-',8,15);m.loaded(3)
record(4096,15,100);record(4352,15,109);memory[8204]=2;memory[8208]=100;memory[8212]=109;memory[8216]=7;memory[8220]=15
assert(not pcall(m.poll,emit)) -- missed endpoint must fail
m=fresh();assert(not pcall(m.request,'off','-',0,16));assert(not pcall(m.request,'off','-',601,16))
print('Writer Lua request publication, endpoint contract, zero-interior control and stale/error rejection passed')

m=fresh();assert(not pcall(m.request,'off','-',1,1.5))
