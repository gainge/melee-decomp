-- Compares output cadence only: both modes still copy, check and retain records.
local M={}
local trial=nil
function M.start(mode,button,ticks,id)
    assert(trial==nil, 'Another trace trial is active')
    assert(mode=='immediate' or mode=='deferred', 'Unknown trace mode')
    assert(button=='-' or button=='X', 'Unsupported trial input')
    assert(ticks and ticks%1==0 and ticks>=1 and ticks<=600, 'Invalid trial length')
    trial={mode=mode,input=button,ticks=ticks,command_id=id,records={},waiting=true}
end
function M.loaded(epoch)
    if trial then trial.waiting=false;trial.epoch=epoch end
end
function M.identity_allowed()
    return not trial or trial.waiting or trial.mode=='immediate'
end
function M.push(row,emit)
    if not trial or trial.waiting then emit(row,true);return end
    assert(row.epoch==trial.epoch, 'Trial restore epoch mismatch')
    trial.records[#trial.records+1]=row
    if trial.mode=='immediate' then emit(row,true) end
    if #trial.records==trial.ticks then
        trial.event='trace_trial_end'
        emit(trial,true) -- both modes export full records after measured branch
        trial=nil
    end
end
return M
