"""Generate the version 3 control adapter; no runtime mutation on import."""
def add_writer_control(template):
    assert "require('writer_control')" not in template
    template=template.replace("local trace_trial = require('trace_trial')", "local trace_trial = require('trace_trial')\nlocal writer = require('writer_control')")
    template=template.replace("    elseif action == 'trial' then", """    elseif action == 'writer' then
        writer.request(words[3], words[4], tonumber(words[6]), id)
        input = {buttons=words[4], x=128, y=128, cx=128, cy=128}; release_vi=nil
        LoadState(true, tonumber(words[5]))
    elseif action == 'trial' then""")
    template=template.replace("    trace_trial.loaded(epoch)", "    trace_trial.loaded(epoch)\n    writer.loaded(epoch)")
    template=template.replace("        if ordinal % 240 == 0 and trace_trial.identity_allowed() then", "        if not writer.active() and ordinal % 240 == 0 and trace_trial.identity_allowed() then")
    old="""        for _, row in ipairs(boundary.drain()) do
            row.ordinal=ordinal; row.vi=GetFrameCount(); trace_trial.push(row, emit)
        end"""
    new="""        if writer.active() then
            writer.poll(emit)
        else
            for _, row in ipairs(boundary.drain()) do
                row.ordinal=ordinal; row.vi=GetFrameCount(); trace_trial.push(row, emit)
            end
        end"""
    assert old in template
    template=template.replace(old,new)
    template=template.replace("rejected=boundary.rejected", "rejected=writer.rejected or boundary.rejected")
    template=template.replace("function onStateLoaded()", "local function state_loaded_impl()")
    template+='''
function onStateLoaded()
    local ok, err=pcall(state_loaded_impl)
    if not ok then
        emit({event='error',source='state_loaded',message=tostring(err),rejected=writer.rejected or boundary.rejected},true)
        stopped=true;PauseEmulation()
    end
end
'''
    return template
