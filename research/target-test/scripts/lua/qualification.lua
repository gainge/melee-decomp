-- R21L diagnostic adapter. No game memory writes, timing offset, or cheats.
-- Launch in isolated runtime CWD. Commands: SEQ input BUTTONS X Y CX CY,
-- SEQ save SLOT, SEQ load SLOT, SEQ stop. BUTTONS is comma-separated or '-'.
local path = GetScriptsDir()
package.path = path .. '?.lua;' .. package.path
local ok_map, memory = pcall(require, 'memory_map')
local out, command_id, ordinal = nil, -1, 0
local input = {buttons = '-', x = 128, y = 128, cx = 128, cy = 128}
local stopped = false
local saves, loads = 0, 0
local release_vi = nil
local buttons = {'A', 'B', 'X', 'Y', 'Z', 'L', 'R', 'Start', 'D-Up', 'D-Down', 'D-Left', 'D-Right'}

local function json(v)
    if type(v) == 'number' then
        if v ~= v or v == math.huge or v == -math.huge then return 'null' end
        return tostring(v)
    end
    if type(v) == 'boolean' then return tostring(v) end
    if type(v) == 'string' then
        return '"' .. v:gsub('\\', '\\\\'):gsub('"', '\\"'):gsub('\n', '\\n'):gsub('\r', '\\r'):gsub('\t', '\\t') .. '"'
    end
    if type(v) ~= 'table' then return 'null' end
    local entries = {}
    for k, value in pairs(v) do entries[#entries + 1] = json(tostring(k)) .. ':' .. json(value) end
    table.sort(entries)
    return '{' .. table.concat(entries, ',') .. '}'
end

local function emit(v, flush)
    if out then out:write(json(v), '\n'); if flush then out:flush() end end
end

local function read_command()
    local f = io.open('User/Research/command.txt', 'r')
    if not f then return end
    local line = f:read('*l'); f:close()
    if not line then return end
    local words = {}; for word in line:gmatch('%S+') do words[#words + 1] = word end
    local id = tonumber(words[1])
    if not id or id <= command_id then return end
    command_id = id
    local action = words[2]
    emit({event='command', id=id, action=action, ordinal=ordinal}, true)
    if action == 'input' or action == 'pulse' then
        input = {buttons=words[3] or '-', x=tonumber(words[4]) or 128,
                 y=tonumber(words[5]) or 128, cx=tonumber(words[6]) or 128, cy=tonumber(words[7]) or 128}
        release_vi = action == 'pulse' and (GetFrameCount() + (tonumber(words[8]) or 2)) or nil
    elseif action == 'save' then SaveState(true, tonumber(words[3]) or 1)
    elseif action == 'load' then LoadState(true, tonumber(words[3]) or 1)
    elseif action == 'stop' then
        stopped = true; emit({event='stopped', ordinal=ordinal}, true); CancelScript()
    end
end

function onScriptStart()
    out = assert(io.open('User/Research/trace.jsonl', 'w'))
    local apis = {}
    for _, name in ipairs({'ReadValue8','ReadValue16','ReadValue32','ReadValueFloat',
                          'GetGameID','GetFrameCount','GetInputFrameCount','PressButton',
                          'ReleaseButton','SetMainStickX','SetMainStickY','SetCStickX',
                          'SetCStickY','SaveState','LoadState','PauseEmulation'}) do
        apis[name] = type(_G[name]) == 'function'
    end
    emit({event='start', game=GetGameID(), apis=apis, memory_map_loaded=ok_map,
          map_error=not ok_map and tostring(memory) or nil}, true)
    if GetGameID() ~= 'GALE01' then stopped=true; CancelScript() end
end

function onStateSaved()
    saves = saves + 1
    emit({event='saved', ordinal=ordinal, command_id=command_id, saves=saves}, true)
end

function onStateLoaded()
    loads = loads + 1
    emit({event='loaded', ordinal=ordinal, command_id=command_id, loads=loads}, true)
end

function onScriptCancel()
    emit({event='cancel', ordinal=ordinal}, true)
    if out then out:close(); out=nil end
end

function onScriptUpdate()
    if stopped then return end
    ordinal = ordinal + 1
    local success, err = pcall(function()
        read_command()
        if stopped then return end
        if release_vi and GetFrameCount() >= release_vi then
            input = {buttons='-', x=128, y=128, cx=128, cy=128}; release_vi=nil
        end
        for _, button in ipairs(buttons) do ReleaseButton(button) end
        for button in input.buttons:gmatch('[^,]+') do if button ~= '-' then PressButton(button) end end
        SetMainStickX(input.x); SetMainStickY(input.y)
        SetCStickX(input.cx); SetCStickY(input.cy)
        local record = {event='sample', ordinal=ordinal, command_id=command_id,
            vi=GetFrameCount(), input_count=GetInputFrameCount(),
            scene=ReadValue32(0x80479D60), qwrite=ReadValue8(0x804C1F7A),
            qcount=ReadValue8(0x804C1F7B), desired_input=input,
            match_frame=ReadValue32(0x8046B6C4), match_seconds=ReadValue32(0x8046B6C8)}
        -- memory_map.capture is optional; API probe remains useful before map install.
        if ok_map then
            local a = memory.address
            local state = {major=ReadValue8(a.state_machine), minor=ReadValue8(a.state_machine+3),
                match_phase=ReadValue8(a.vs_controller), outcome=ReadValue8(a.vs_controller+8),
                result_frame=ReadValue32(a.vs_controller+0x254),
                qread=ReadValue8(a.pad_lib+1), qslots=ReadValue8(a.pad_lib),
                engine_time_lo=ReadValue32(a.perf_start_time_lo), cpu_time_bits=ReadValue32(a.perf_cpu_time_bits)}
            state.rng = memory.rng_seed()
            state.master_buttons=ReadValue32(a.pad_master)
            state.game_buttons=ReadValue32(a.pad_game)
            for _, name in ipairs({'stick_x','stick_y','cstick_x','cstick_y','analog_l','analog_r','error'}) do
                state['master_'..name] = ReadValue8(a.pad_master + memory.pad[name])
                state['game_'..name] = ReadValue8(a.pad_game + memory.pad[name])
            end
            if state.major == 15 and state.minor == 1 then
                state.target_initial=ReadValue16(a.stage_info+memory.stage.targets_initial)
                state.target_remaining=ReadValue16(a.stage_info+memory.stage.targets_remaining)
                state.stage_flags=ReadValue32(a.stage_info+memory.stage.flags)
                state.ground_kind=ReadValue32(a.stage_info+memory.stage.ground_kind)
                local fighter, reason = memory.player_fighter(0)
                if not fighter then state.fighter_error = reason end
                if fighter then
                    state.fighter_kind=ReadValue32(fighter+4)
                    state.action=ReadValue32(fighter+0x10)
                    state.animation_frame_bits=ReadValue32(fighter+memory.fighter.animation_frame)
                    state.fighter_buttons=ReadValue32(fighter+memory.fighter.held_buttons)
                    state.fighter_pressed=ReadValue32(fighter+memory.fighter.pressed_buttons)
                    for _, name in ipairs({'position','self_velocity','knockback_velocity'}) do
                        local off=memory.fighter[name]
                        state[name..'_bits']={x=ReadValue32(fighter+off),y=ReadValue32(fighter+off+4),z=ReadValue32(fighter+off+8)}
                    end
                end
            end
            record.state=state
        end
        emit(record, ordinal % 60 == 0)
    end)
    if not success then
        emit({event='error', ordinal=ordinal, message=tostring(err)}, true)
        stopped=true; CancelScript()
    end
end
