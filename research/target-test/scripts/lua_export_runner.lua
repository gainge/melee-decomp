-- The boot is driven by scene time because disc loading changes poll offsets.
-- InputSaver's file is executed without edits, its reading of a steered tick corrected (saver); input_runner carries the vendored pre-run
-- patch (linux-host/input-runner-pre.patch).
local config = dofile('export-config.lua')
package.path = 'Sys/Scripts/?.lua;' .. package.path
local ready = false
local runner, core
local saved = false
local last_frame = -1

function onScriptStart()
    if config.mode == 'replay' or config.mode == 'playback' then
        core = require('Melee_core')
        runner = require('input_runner')
        runner.interpretInputFile('export')
        core.timerRestart()
    end
end

function onScriptCancel() end
function onStateSaved() end
function onStateLoaded()
    if core then core.timerRestart() end
end

-- A steered roll is asked for by a C-stick inside the deadzone, which the saver takes for neutral
-- unless a button is held: it wrote such a tick as `left` or `idle` and the roll was lost. The tick is
-- written whole instead, as the saver writes sticks.
local function saver(steered)
    local env = setmetatable({}, {__index = _G})
    assert(loadfile('Sys/Scripts/input_saver.lua', 't', env))()
    local interpret = env.interpretEntry
    if steered then
        env.interpretEntry = function(high, low)
            local entry, cx, cy = interpret(high, low), (low >> 8) & 255, low & 255
            if entry[1] ~= 'all' and (cx ~= 128 or cy ~= 128) then
                return {'sticks', 1, (low >> 24) & 255, (low >> 16) & 255, cx, cy}
            end
            return entry
        end
    end
    return env
end

local function save(request)
    local env = saver(request.steered)
    local count = ReadValue32(0x804E6BF0)
    local frame = ReadValue32(0x80479D60)
    assert(frame == request.scene_frame and count == request.count,
        'InputSaver moved past the observed extraction boundary')
    local next_index, recorded_frames = 169, 0
    while next_index < count do
        recorded_frames = recorded_frames + 1
        next_index = next_index + (env.isNotSkipFrame(next_index) and 2 or 1)
    end
    if request.pre then
        -- Pre-run ticks pass through the same saver, so they get the table's own
        -- normalization and run-length encoding. It reads them as if recorded from
        -- slot 169, two slots per tick like the hook's buffer.
        local pre = saver(request.steered)
        pre.ReadValue32 = function(address)
            if address == 0x804E6BF0 then return 169 + 2 * #request.pre end
            local offset = address - 0x804E6BF4 - 169 * 8
            local sample = request.pre[offset // 16 + 1]
            assert(sample and offset % 16 < 8, 'InputSaver read outside the pre-run samples')
            return sample[offset % 8 // 4 + 1]
        end
        pre.onScriptStart()
        assert(os.rename('Sys/Scripts/inputfiles/inputs.lua', 'Sys/Scripts/inputfiles/pre.lua'))
    end
    if request.append_final then
        -- Completion can suppress the fighter hook on the last scene tick.
        -- Give the unchanged saver a read-only extension containing that tick's
        -- observed controller sample; game memory and the scene stay untouched.
        env.ReadValue32 = function(address)
            if address == 0x804E6BF0 then return next_index + 1 end
            if address == 0x804E6BF4 + next_index * 8 then return request.high end
            if address == 0x804E6BF8 + next_index * 8 then return request.low end
            return ReadValue32(address)
        end
    end
    env.onScriptStart()
    local f = assert(io.open('extracted.json', 'w'))
    f:write(string.format('{"count":%d,"scene_frame":%d,"recorded_frames":%d,"appended_final":%s,"outcome":%d,"match_frames":%d}',
        count, frame, recorded_frames, tostring(request.append_final),
        ReadValue8(0x8046B6A8), ReadValue32(0x8046B6C4)))
    f:close()
    saved = true
    PauseEmulation()
end

function onScriptUpdate()
    if saved then return end
    if config.mode == 'boot' or config.mode == 'playback' then
        local frame = ReadValue32(0x80479D60)
        if ReadValue8(0x80479D30) == 15 and ReadValue8(0x80479D33) == 0 then
            if frame < 5 then ready = true end
            if not ready then return end
            local t = frame - 40
            if t >= 0 and t < 27 then SetMainStickY(255, 0)
            elseif t >= 27 and t < 33 then SetMainStickX(255, 0)
            elseif t >= 43 and (t < 51 or config.sheik) then PressButton('A', 0) end
            if t >= 81 and t < 89 then PressButton('Start', 0) end
        elseif not ready and math.floor(GetInputFrameCount() / 64) % 2 == 0 then
            PressButton('A', 0)
        end
    end
    if config.mode == 'replay' or config.mode == 'playback' then
        core.timerUpdate()
        if ReadValue8(0x80479D30) == 15 and ReadValue8(0x80479D33) == 1 then
            -- An input set during scene frame F is consumed on tick F + 1, on every
            -- pairing measured. The helper's timerNextInput() names that tick on
            -- some pairings and the one after on others, by where the controller
            -- polls fall when the course has loaded, so the frame counter is the
            -- index. The table still begins at saver slot 169.
            runner.executeInputs(core.timerCurrentFrame() + 1)
        end
        local frame = ReadValue32(0x80479D60)
        if frame ~= last_frame then
            local f = assert(io.open('lua-timing.tsv', 'a'))
            f:write(string.format('%d\t%d\t%d\t%d\n', ReadValue8(0x80479D30),
                ReadValue8(0x80479D33), frame, core.timerNextInput()))
            f:close()
            last_frame = frame
        end
    elseif config.mode == 'extract' then
        local request = io.open('extract.request', 'r')
        if request then
            request:close()
            save(assert(loadfile('extract.request'))())
        end
    end
end

-- The headless frontend has no panic dialog; retain upstream errors for the job.
local function checked(fn)
    return function(...)
        local ok, message = xpcall(fn, debug.traceback, ...)
        if not ok then
            local f = assert(io.open('lua-error.txt', 'w'))
            f:write(message)
            f:close()
            error(message)
        end
    end
end
onScriptStart = checked(onScriptStart)
onScriptUpdate = checked(onScriptUpdate)
