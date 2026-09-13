-- Executed by the Python unittest runner through the system Lua shared library.
local config={address=4096,control_address=8192,capacity=4,code_address=9000,code_word=123,
              code_checks={{address=9000,words={123,456}}}}
package.preload.boundary_config=function() return config end
local memory,hook={}
function ReadValue32(address)
    if hook then hook(address) end
    return memory[address] or 0
end
local function initialize()
    memory={[9000]=123,[9004]=456};hook=nil
    return dofile(READER_PATH)
end
local function publish(seq)
    local address=config.address+((seq/2)%config.capacity)*256
    for i=0,63 do memory[address+i*4]=0 end
    memory[address]=0x54544232;memory[address+4]=seq
    memory[address+8]=2;memory[address+12]=64;memory[address+252]=seq
    memory[8192]=0x54545232;memory[8196]=seq;memory[8200]=4;memory[8204]=2
end
local b=initialize();assert(#b.drain()==0)
publish(2);publish(4);local rows=b.drain();assert(#rows==2 and rows[1].words['1']==2 and rows[2].words['1']==4)
assert(#b.drain()==0)
for seq=6,12,2 do publish(seq) end
rows=b.drain();assert(#rows==4 and rows[4].words['1']==12) -- exact capacity and slot wrap
for seq=14,22,2 do publish(seq) end
assert(not pcall(b.drain));assert(b.rejected.reason=='Ring overflow or unacknowledged rewind')
local anchor,epoch=b.reset();assert(anchor==22 and epoch==1 and #b.drain()==0)
publish(24);rows=b.drain();assert(#rows==1 and rows[1].epoch==1)
publish(20);assert(not pcall(b.drain)) -- rewind without epoch
b=initialize();publish(4294967294);b.reset();publish(0);rows=b.drain();assert(#rows==1 and rows[1].words['1']==0) -- numeric wrap
b=initialize();publish(2);memory[4096+256+252]=0;assert(#b.drain()==0)
memory[4096+256+252]=2;assert(#b.drain()==1) -- torn footer retries, no partial acceptance
b=initialize();publish(2);memory[4096+256+4]=1
for i=1,8 do assert(#b.drain()==0) end
assert(not pcall(b.drain)) -- bounded unresolved commit
b=initialize();publish(2);publish(4)
hook=function(address)
 if address==4096+256+8 then
  hook=nil;for seq=6,12,2 do publish(seq) end
 end
end
assert(not pcall(b.drain));assert(b.rejected.reason=='Ring overwritten during drain')
b=initialize();memory[9004]=999;assert(not pcall(b.drain)) -- full region fingerprint beyond tripwire
b=initialize();publish(2);memory[8200]=8;assert(not pcall(b.drain))
print('Ring protocol: capacity, ordered batches, duplicate suppression, slot/numeric wrap, overflow, rewind, epoch, torn/overwritten records, code/schema rejection passed')

local function trial_module() return dofile(READER_PATH:gsub('ring_reader.lua','trace_trial.lua')) end
local trial=trial_module();local emitted={}
local function emit(row) emitted[#emitted+1]=row end
trial.start('deferred','-',3,1);trial.loaded(2)
trial.push({epoch=2,words={a=1}},emit);trial.push({epoch=2,words={a=2}},emit)
assert(#emitted==0 and not trial.identity_allowed())
trial.push({epoch=2,words={a=3}},emit)
assert(#emitted==1 and emitted[1].event=='trace_trial_end' and #emitted[1].records==3)
assert(emitted[1].records[1].words.a==1 and trial.identity_allowed())
trial=trial_module();emitted={};trial.start('immediate','X',2,2);trial.loaded(3)
trial.push({epoch=3},emit);trial.push({epoch=3},emit)
assert(#emitted==3 and emitted[3].event=='trace_trial_end')
trial=trial_module();trial.start('deferred','-',2,3);trial.loaded(4)
assert(not pcall(trial.push,{epoch=5},emit))
print('Trace output buffering and epoch checks passed')
