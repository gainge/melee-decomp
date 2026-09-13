-- Writes only the dedicated experimental control block. Never writes game fields.
local config=require('boundary_config')
local M={}
local current=nil
local function reject(reason)
    M.rejected={reason=reason,command_id=current and current.id}
    error(reason)
end
function M.request(mode,button,horizon,id)
    if current and not current.done then reject('Writer trial already active') end
    assert(mode=='on' or mode=='off','Invalid writer mode')
    assert(button=='-' or button=='X','Unsupported writer trial input')
    assert(horizon and horizon%1==0 and horizon>=1 and horizon<=600,'Invalid horizon')
    assert(id and id%1==0 and id>0 and id<2147483648,'Invalid request serial')
    current={id=id,mode=mode,input=button,horizon=horizon,waiting=true,polls=0}
end
function M.loaded(epoch)
    if not current or not current.waiting then return end
    assert(type(WriteValue32)=='function','WriteValue32 unavailable')
    local a=config.writer_control.tt_trial
    if ReadValue32(a)~=0 then reject('Fixture contains an armed writer trial') end
    if ReadValue32(config.writer_control.tt_start+4)~=0 or
       ReadValue32(config.writer_control.tt_endpoint+4)~=0 then reject('Fixture contains old endpoint records') end
    WriteValue32(a+4,current.mode=='on' and 1 or 2)
    WriteValue32(a+8,current.horizon)
    WriteValue32(a+12,0)
    WriteValue32(a,current.id) -- publish request last; guest accepts at a boundary
    if ReadValue32(a)~=current.id or ReadValue32(a+8)~=current.horizon then reject('Writer request readback mismatch') end
    current.ring_anchor=ReadValue32(config.control_address+4)
    current.waiting=false;current.epoch=epoch
end
function M.active() return current~=nil end
local function record(address)
    local expected=current.id*2
    local before=ReadValue32(address+4)
    if before~=expected then return nil end
    local words={}
    for i=0,63 do words[tostring(i)]=ReadValue32(address+i*4) end
    if ReadValue32(address+4)~=expected or words['63']~=expected then return nil end
    if words['0']~=0x54544233 or words['2']~=3 or words['3']~=64 then reject('Endpoint schema mismatch') end
    return words
end
function M.poll(emit)
    if not current or current.waiting or current.done then return end
    current.polls=current.polls+1
    if current.polls>12000 then reject('Writer trial polling timeout') end
    local a=config.writer_control.tt_trial
    if ReadValue32(a)~=current.id then reject('Writer request changed') end
    local status=ReadValue32(a+12)
    if status==3 then reject('Guest rejected writer trial boundary progression') end
    if status==1 or status==2 then
        if not current.start then current.start=record(config.writer_control.tt_start) end
    elseif status~=0 then reject('Unknown guest writer status') end
    if status~=2 then return end
    local last=record(config.writer_control.tt_endpoint)
    if not current.start or not last then return end
    local start_counter=ReadValue32(a+16)
    local target=ReadValue32(a+20)
    local interiors=ReadValue32(a+24)
    if ReadValue32(a+28)~=current.id or current.start['4']~=start_counter or
       last['4']~=target or (target-start_counter)%4294967296~=current.horizon or
       interiors~=current.horizon-1 then reject('Guest writer endpoint contract mismatch') end
    local ring_head=ReadValue32(config.control_address+4)
    local expected_writes=current.mode=='on' and current.horizon-1 or 0
    if (ring_head-current.ring_anchor)%4294967296~=expected_writes*2 then reject('Interior writer publication count mismatch') end
    current.done=true
    emit({event='writer_end',command_id=current.id,mode=current.mode,input=current.input,
          horizon=current.horizon,epoch=current.epoch,interiors=interiors,
          start=current.start,finish=last,polls=current.polls,ring_before=current.ring_anchor,ring_after=ring_head},true)
end
return M
