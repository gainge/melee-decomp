-- Version 2 copied-record transport; callback frequency does not define a tick.
local config = require('boundary_config')
local M = {epoch=0, rejected=nil}
local previous, checked, retries = 0, false, 0
local MOD = 4294967296
local function reject(reason, detail)
    M.rejected = {reason=reason, detail=detail, previous=previous, epoch=M.epoch}
    error(reason)
end
local function identity()
    if ReadValue32(config.code_address) ~= config.code_word then reject('Guest code mismatch') end
    if not checked then
        for _, section in ipairs(config.code_checks) do
            for i, expected in ipairs(section.words) do
                if ReadValue32(section.address + (i-1)*4) ~= expected then
                    reject('Guest writer/call-site code mismatch', {address=section.address+(i-1)*4})
                end
            end
        end
        checked=true
    end
end
local function latest()
    if ReadValue32(config.control_address) ~= (config.control_magic or 0x54545232) then return nil end
    if ReadValue32(config.control_address+8) ~= config.capacity or
       ReadValue32(config.control_address+12) ~= (config.record_schema or 2) then reject('Ring control schema mismatch') end
    local seq=ReadValue32(config.control_address+4)
    if seq%2~=0 then reject('Odd published ring sequence', seq) end
    return seq
end
function M.reset()
    checked=false; identity()
    previous=latest()
    if previous==nil then reject('Restore has no committed ring') end
    M.epoch=M.epoch+1; M.rejected=nil; retries=0
    return previous, M.epoch
end
function M.drain()
    identity()
    local head=latest()
    if head==nil then return {} end
    local delta=(head-previous)%MOD
    if delta>config.capacity*2 then reject('Ring overflow or unacknowledged rewind', {head=head, delta=delta}) end
    local output={}
    for step=2,delta,2 do
        local expected=(previous+step)%MOD
        local address=config.address+((expected/2)%config.capacity)*256
        local before=ReadValue32(address+4)
        local words={}
        for i=0,63 do words[tostring(i)]=ReadValue32(address+i*4) end
        local after=ReadValue32(address+4)
        if before~=expected or after~=expected or words['63']~=expected then
            local now=latest()
            if now and (now-previous)%MOD>config.capacity*2 then
                reject('Ring overwritten during drain', {head=now,expected=expected,words=words})
            end
            retries=retries+1
            if retries>8 then reject('Ring record remains uncommitted', {expected=expected,words=words}) end
            return {} -- no partially accepted batch; retry from previous
        end
        if words['0']~=(config.record_magic or 0x54544232) or words['2']~=(config.record_schema or 2) or words['3']~=64 then
            reject('Ring record schema mismatch', words)
        end
        output[#output+1]={event='boundary',words=words,epoch=M.epoch,batch_size=delta/2}
    end
    previous=head; retries=0
    return output
end
return M
