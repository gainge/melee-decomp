#!/usr/bin/env python3
"""Prepare a fresh R21 runtime, preserving all R21L evidence."""
import hashlib
import json
from pathlib import Path
import shutil
import argparse
import re
BASE = Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--experiment',choices=['boundary-r21','ring-r21','writer-r21'],default='boundary-r21')
    a=p.parse_args()
    report=json.loads((a.build/'boundary-build.json').read_text())
    target=BASE/'local'/a.experiment
    if target.exists(): p.error('existing R21 evidence must be preserved')
    old=BASE/'local/lua-qualification/runtime'
    runtime=target/'runtime'
    shutil.copytree(old,runtime,ignore=shutil.ignore_patterns('User','Scripts'))
    for directory in ['Config','GC','GameSettings','Research','StateSaves']:
        (runtime/'User'/directory).mkdir(parents=True,exist_ok=True)
    for directory in ['Config','GameSettings']:
        for f in (BASE/'local/lua-qualification/executed-inputs/User'/directory).iterdir():
            shutil.copy2(f,runtime/'User'/directory/f.name)
    saves=Path('/mnt/c/Users/gaing/AppData/Roaming/Dolphin Emulator/GC')
    for rel in ['MemoryCardA.USA.raw','USA/Card A/01-GALE-SuperSmashBros0110290334.gci']:
        dest=runtime/'User/GC'/rel; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(saves/rel,dest)
    ini=runtime/'User/Config/Dolphin.ini'
    s=re.sub(r'^DefaultISO\s*=.*\n?', '', ini.read_text(), flags=re.M)
    s=s.replace('[Core]', '[Core]\nDefaultISO = C:\\Users\\gaing\\Desktop\\Gaming\\ISOs\\Super Smash Bros. Melee (USA) (v1.02).iso')
    ini.write_text(s)
    scripts=runtime/'Sys/Scripts'; scripts.mkdir(parents=True,exist_ok=True)
    template=(BASE/'scripts/lua/qualification.lua').read_text()
    template=template[:template.index('function onScriptUpdate()')]
    template=template.replace("local ok_map, memory = pcall(require, 'memory_map')", "local ok_map, memory = true, nil")
    template=template.replace("memory_map_loaded=ok_map", "boundary_config_loaded=true")
    template=template.replace("local saves, loads = 0, 0", "local saves, loads = 0, 0\nlocal boundary = require('boundary_reader')")
    template=template.replace("    loads = loads + 1", "    local restored_sequence, epoch = boundary.reset()\n    emit({event='restore_epoch', sequence=restored_sequence, epoch=epoch, command_id=command_id}, true)\n    loads = loads + 1")
    template+='''function onScriptUpdate()
    if stopped then return end
    ordinal = ordinal + 1
    local success, err = pcall(function()
        read_command()
        if release_vi and GetFrameCount() >= release_vi then
            input = {buttons='-', x=128, y=128, cx=128, cy=128}; release_vi=nil
        end
        for _, button in ipairs(buttons) do ReleaseButton(button) end
        for button in input.buttons:gmatch('[^,]+') do if button ~= '-' then PressButton(button) end end
        SetMainStickX(input.x); SetMainStickY(input.y)
        SetCStickX(input.cx); SetCStickY(input.cy)
        if ordinal % 240 == 0 then emit({event='identity', ordinal=ordinal,
            instruction=ReadValue32(require('boundary_config').code_address),
            magic=ReadValue32(require('boundary_config').address),
            sequence=ReadValue32((require('boundary_config').control_address or require('boundary_config').address) + 4)}, true) end
        local row = boundary.read()
        if row then row.ordinal=ordinal; row.vi=GetFrameCount(); emit(row, true) end
    end)
    if not success then emit({event='error', ordinal=ordinal, message=tostring(err)}, true); stopped=true; PauseEmulation() end
end
'''
    if report.get('ring_capacity'):
        template=template.replace("require('boundary_reader')", "require('ring_reader')")
        template=template.replace("        local row = boundary.read()\n        if row then row.ordinal=ordinal; row.vi=GetFrameCount(); emit(row, true) end", "        for _, row in ipairs(boundary.drain()) do\n            row.ordinal=ordinal; row.vi=GetFrameCount(); emit(row, true)\n        end")
        template=template.replace("message=tostring(err)", "message=tostring(err), rejected=boundary.rejected")
        shutil.copy2(BASE/'scripts/lua/ring_reader.lua',scripts/'ring_reader.lua')
        from install_trace_trial import add_trace_trial
        template=add_trace_trial(template)
        shutil.copy2(BASE/'scripts/lua/trace_trial.lua',scripts/'trace_trial.lua')
    if report.get('writer_control'):
        from install_writer_control import add_writer_control
        template=add_writer_control(template)
        shutil.copy2(BASE/'scripts/lua/writer_control.lua',scripts/'writer_control.lua')
    (scripts/'_target_test_boundary.lua').write_text(template)
    shutil.copy2(BASE/'scripts/lua/boundary_reader.lua',scripts/'boundary_reader.lua')
    (scripts/'boundary_config.lua').write_text('return {address = '+str(report['record_address'])+', code_address = '+str(report['code_address'])+', code_word = '+str(report['code_word'])+'}\n')
    if report.get('ring_capacity'):
        def lua(value):
            if isinstance(value,dict): return '{'+','.join(k+'='+lua(v) for k,v in value.items())+'}'
            if isinstance(value,list): return '{'+','.join(lua(v) for v in value)+'}'
            return json.dumps(value)
        config={'address':report['record_address'],'control_address':report['control_address'],'capacity':report['ring_capacity'],'code_address':report['code_address'],'code_word':report['code_word'],'code_checks':report['code_checks']}
        if report.get('writer_control'):
            config.update(writer_control=report['writer_control'],record_schema=3,record_magic=0x54544233,control_magic=0x54545233)
        (scripts/'boundary_config.lua').write_text('return '+lua(config)+'\n')
    shutil.copy2(a.build/'build/GALE01/main.dol',target/'main.dol')
    assert hashlib.sha256((target/'main.dol').read_bytes()).hexdigest()==report['dol_sha256']
    (runtime/'User/Research/command.txt').write_text('')
    report['same_build_savestates_only']=True
    report['adapter_sha256']=hashlib.sha256((scripts/'_target_test_boundary.lua').read_bytes()).hexdigest()
    (target/'setup.json').write_text(json.dumps(report,indent=2)+'\n')
    print(target)
if __name__=='__main__': main()
