-- Loaded by the qualification command transport in an isolated Dolphin runtime.
local config = require('boundary_config')
local M = {}
local previous = nil
function M.reset() previous = nil end
function M.read()
    local address = config.address
    if ReadValue32(config.code_address) ~= config.code_word then
        error('Guest executable identity mismatch')
    end
    local before = ReadValue32(address + 4)
    if before == 0 or before % 2 ~= 0 then return nil end
    local words = {}
    for i = 0, 63 do words[tostring(i)] = ReadValue32(address + i * 4) end
    local after = ReadValue32(address + 4)
    if before ~= after or words['63'] ~= after then return nil end
    if words['0'] ~= 0x54544231 or words['2'] ~= 1 or words['3'] ~= 64 then
        error('Boundary record schema mismatch')
    end
    if previous == after then return nil end
    local delta = previous and ((after - previous) % 4294967296) or 2
    if delta ~= 2 then error('Boundary sequence gap or rewind: ' .. tostring(delta)) end
    previous = after
    return {event='boundary', words=words}
end
return M
