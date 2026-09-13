#!/usr/bin/env python3
"""Prepare an isolated, portable Windows Lua Dolphin qualification runtime."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / 'research/target-test'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--distribution', type=Path, required=True)
    parser.add_argument('--save-root', type=Path, required=True)
    parser.add_argument('--refresh', action='store_true', help='Reset configs, scripts and copied saves in the owned runtime')
    args = parser.parse_args()
    runtime = BASE / 'local/lua-qualification/runtime'
    if runtime.exists() and not args.refresh:
        parser.error('runtime already exists; preserve the existing experiment')
    if (runtime / 'User/Research/process-id.txt').exists():
        parser.error('close the owned runtime with run_lua_probe.ps1 -Action Stop before refreshing')
    expected = '27ff20ba9f96184c3be8fa096fc323b99dce562b45203c7c25ee8fcb9062165a'
    digest = hashlib.sha256((args.distribution / 'Dolphin.exe').read_bytes()).hexdigest()
    if digest != expected:
        parser.error('Lua Dolphin executable does not match reviewed SHA-256')
    if not runtime.exists():
        shutil.copytree(args.distribution, runtime,
                        ignore=shutil.ignore_patterns('Scripts', 'User', 'portable.txt'))
    (runtime / 'portable.txt').write_text('')
    user = runtime / 'User'
    for directory in ['Config', 'GC', 'GameSettings', 'Research', 'StateSaves']:
        (user / directory).mkdir(parents=True, exist_ok=True)
    scripts = runtime / 'Sys/Scripts'
    scripts.mkdir(parents=True, exist_ok=True)
    shutil.copy2(BASE / 'scripts/lua/qualification.lua', scripts / '_target_test_qualification.lua')
    for name in ['memory_map.lua']:
        source = BASE / 'scripts/lua' / name
        if source.exists():
            shutil.copy2(source, scripts / name)
    copied = []
    for rel in ['MemoryCardA.USA.raw', 'USA/Card A/01-GALE-SuperSmashBros0110290334.gci']:
        source = args.save_root / rel
        if source.is_file():
            target = user / 'GC' / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            copied.append({'relative_path': rel, 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()})
    (user / 'Config/Dolphin.ini').write_text('''[General]
ShowLag = True
ShowFrameCount = True
[Core]
CPUThread = False
CPUCore = 1
DSPHLE = True
EnableCheats = False
SkipIPL = True
SIDevice0 = 6
SIDevice1 = 0
SIDevice2 = 0
SIDevice3 = 0
SlotA = 1
SlotB = 255
EmulationSpeed = 1.0
GFXBackend = D3D
GPUDeterminismMode = auto
MMU = False
FPRF = True
[DSP]
Backend = No audio output
Volume = 0
[Display]
Fullscreen = False
RenderToMain = True
RenderWindowWidth = 640
RenderWindowHeight = 480
[Interface]
ConfirmStop = False
PauseOnFocusLost = False
UsePanicHandlers = True
MainWindowWidth = 800
MainWindowHeight = 650
[Analytics]
Enabled = False
PermissionAsked = True
''')
    (user / 'Config/GCPadNew.ini').write_text('[GCPad1]\nDevice =\n')
    (user / 'GameSettings/GALE01.ini').write_text('''[Core]
CPUThread = False
EnableCheats = False
MMU = False
[Gecko_Enabled]
[ActionReplay_Enabled]
''')
    (user / 'Research/command.txt').write_text('')
    report = {'schema_version': 1, 'binary_sha256': digest, 'save_inputs': copied,
              'runtime': runtime.relative_to(ROOT).as_posix(),
              'script_sha256': hashlib.sha256((scripts / '_target_test_qualification.lua').read_bytes()).hexdigest(),
              'config_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in (user / 'Config').iterdir()},
              'runtime_executed': False}
    (runtime.parent / 'setup.json').write_text(json.dumps(report, indent=2) + '\n')
    print(runtime)


if __name__ == '__main__':
    main()
