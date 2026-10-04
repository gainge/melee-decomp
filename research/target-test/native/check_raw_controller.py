"""Build and compare original HSD controller conditioning at selected-queue inputs.

This is a component check; it does not qualify movie poll alignment or gameplay.
"""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess

from dtm_intake import ROOT, artifact, write_bundle, require


def compile_commands(output, sanitize=False):
    """The probe build, with the original math routing (numeric_audit.py audits it)."""
    import fma_contraction
    import math_runtime
    native = ROOT / 'research/target-test/native'
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    sources = [ROOT / 'src/sysdolphin/baselib/controller.c', native / 'controller_raw_probe.c',
               native / 'controller_raw.c', *math_runtime.sources(output)]
    command = ['gcc', '-std=gnu11', '-DMELEE_NATIVE', '-include', str(native/'host.h'),
               *math_runtime.flags(output),
               '-Isrc', '-Ilibs/dolphin/include', '-Ilibs/doldecomp/include', '-O1' if sanitize else '-O2',
               '-fno-fast-math', '-ffp-contract=off', '-fno-strict-aliasing',
               '-ffunction-sections', '-fdata-sections', *map(str, sources),
               '-Wl,--gc-sections', '-lm', '-o', str(output / 'controller-probe')]
    if sanitize:
        command += ['-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                    '-fno-omit-frame-pointer', '-fno-pie', '-no-pie']
    return [fma_contraction.prepare(command, output)]


def check(capture_path, output, sanitize=False):
    capture_path = Path(capture_path).resolve()
    capture = json.loads(capture_path.read_text(encoding='utf-8-sig'))
    require(capture['status'] == 'observed' and capture['runtime_closed'], 'capture did not finish cleanly')
    rows, startup = capture['samples'], capture['startup']
    require(rows and all('raw' in row for row in rows), 'selected raw input observations required')
    output = Path(output).resolve()
    require(not output.exists(), 'preserve existing controller check')
    output.mkdir(parents=True)
    executable = output / 'controller-probe'
    command, = compile_commands(output, sanitize)
    sources = [Path(arg) for arg in command if arg.endswith('.c')]
    build = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    (output/'build.log').write_text(build.stdout+build.stderr)
    require(build.returncode == 0, f'controller build failed: {output / "build.log"}')
    transport = b'BTTRAW1\0'+struct.pack('>I',len(rows))+bytes.fromhex(startup['pad_lib'])
    transport += b''.join(bytes.fromhex(startup[key]) for key in ('master','copy','game'))
    transport += b''.join(bytes.fromhex(row['raw']) for row in rows)
    (output/'controller.raw').write_bytes(transport)
    process = subprocess.run([str(executable)], input=transport, capture_output=True,
                             env=dict(os.environ, ASAN_OPTIONS='detect_leaks=0'), timeout=60)
    (output/'native.jsonl').write_bytes(process.stdout)
    (output/'stderr.txt').write_bytes(process.stderr)
    require(process.returncode == 0, f'controller execution failed: {process.stderr.decode()}')
    actual = [json.loads(line) for line in process.stdout.splitlines()]
    require(len(actual) == len(rows), 'native controller record count mismatch')
    failure = None
    for tick, (reference, observed) in enumerate(zip(rows, actual),1):
        for key in ('master','copy','game'):
            # PPC structure padding is not controller state.
            expected = ''.join(reference[key][i:i+132]+'0000' for i in range(0,544,136))
            if expected != observed[key]:
                failure = {'tick':tick,'field':key,'expected':expected,'actual':observed[key]}
                break
        if failure: break
    report = {'schema':'btt.controller-check.v1', 'status':'divergent' if failure else 'matched_interval',
              'ticks':len(rows),'first_failure':failure,'sanitized':sanitize,'build_command':command,
              'artifacts':[artifact('capture',capture_path),artifact('executable',executable),
                           *[artifact(p.name,p) for p in sources]],
              'limits':['Selected raw-queue conditioning only; no movie alignment or gameplay qualification.']}
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--sanitize',action='store_true')
    args=parser.parse_args()
    report=check(args.capture,args.output,args.sanitize)
    print(json.dumps({k:report[k] for k in ('status','ticks','first_failure')}))
    raise SystemExit(0 if report['first_failure'] is None else 1)
