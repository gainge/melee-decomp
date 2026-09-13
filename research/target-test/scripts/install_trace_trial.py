#!/usr/bin/env python3
"""Add bounded output-cadence trials to a stopped, owned ring adapter."""
from pathlib import Path
import shutil
BASE=Path(__file__).resolve().parents[1]
def add_trace_trial(template):
    assert "require('trace_trial')" not in template
    template=template.replace("local boundary = require('ring_reader')", "local boundary = require('ring_reader')\nlocal trace_trial = require('trace_trial')")
    template=template.replace("    elseif action == 'save' then", """    elseif action == 'trial' then
        trace_trial.start(words[3], words[4], tonumber(words[6]), id)
        input = {buttons=words[4], x=128, y=128, cx=128, cy=128}; release_vi=nil
        LoadState(true, tonumber(words[5]))
    elseif action == 'save' then""")
    template=template.replace("    local restored_sequence, epoch = boundary.reset()", "    local restored_sequence, epoch = boundary.reset()\n    trace_trial.loaded(epoch)")
    template=template.replace("if ordinal % 240 == 0 then", "if ordinal % 240 == 0 and trace_trial.identity_allowed() then")
    template=template.replace("row.ordinal=ordinal; row.vi=GetFrameCount(); emit(row, true)", "row.ordinal=ordinal; row.vi=GetFrameCount(); trace_trial.push(row, emit)")
    return template

def main():
    runtime=BASE/'local/ring-r21/runtime'
    if (runtime/'User/Research/process-id.txt').exists():raise SystemExit('Stop the owned runtime first')
    script=runtime/'Sys/Scripts/_target_test_boundary.lua'
    script.write_text(add_trace_trial(script.read_text()))
    shutil.copy2(BASE/'scripts/lua/trace_trial.lua',script.parent/'trace_trial.lua')
if __name__=='__main__':main()
