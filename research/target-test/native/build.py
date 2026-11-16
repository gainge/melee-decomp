#!/usr/bin/env python3
"""Build a native animation component and record the fighter link boundary."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

import fma_contraction
import math_runtime

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ENGINE = [f'src/sysdolphin/baselib/{name}.c' for name in (
    'fobj', 'spline', 'objalloc', 'gobj', 'gobjproc', 'gobjplink',
    'gobjgxlink', 'gobjobject', 'gobjuserdata')]
LOCAL = [str((HERE / name).relative_to(ROOT)) for name in ('host.c', 'animation.c')]
PROBES = ['src/melee/ft/fighter.c', 'src/melee/ft/ftcommon.c',
          'src/sysdolphin/baselib/jobj.c']


def compile_flags(out, sanitize=False):
    import math_runtime
    flags = ['-std=gnu11', '-DMELEE_NATIVE', '-include', str(HERE / 'host.h'),
             *math_runtime.flags(out),
             '-Isrc', '-Ilibs/dolphin/include', '-Ilibs/doldecomp/include', '-O1' if sanitize else '-O2',
             '-g', '-fno-fast-math', '-ffp-contract=off', '-fno-strict-aliasing',
             '-ffunction-sections', '-fdata-sections', '-Werror=implicit-function-declaration',
             # GCC 14 made these errors; the decomp's callback tables mix
             # bool and int parameters, which GCC 11 only warned about.
             '-Wno-error=incompatible-pointer-types']
    if sanitize:
        flags += ['-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                  '-fno-omit-frame-pointer', '-fno-pie', '-no-pie']
    return flags + math_runtime.fused(sanitize)


def compile_commands(out, sanitize=False):
    """Original-source compiles of this component, for numeric_audit.py."""
    import math_runtime
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    flags = compile_flags(out, sanitize)
    return [fma_contraction.prepare(['gcc', *flags, '-c', source, '-o', str(out / (Path(source).stem + '.o'))], out)
            for source in ENGINE + math_runtime.sources(out) + PROBES]


def run(command):
    result = subprocess.run(list(map(str, command)), cwd=ROOT, capture_output=True,
                            text=True, timeout=120)
    return {'command': list(map(str, command)), 'returncode': result.returncode,
            'stdout': result.stdout, 'stderr': result.stderr}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cc', default='gcc')
    parser.add_argument('--out', type=Path, default=ROOT / 'build/native-target-test')
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    cc = shutil.which(args.cc)
    if not cc:
        parser.error(f'compiler unavailable: {args.cc}')
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    flags = compile_flags(out, args.sanitize)

    def compile_source(source):
        obj = out / (Path(source).stem + '.o')
        return source, obj, run(fma_contraction.prepare([cc, *flags, '-c', str(source), '-o', str(obj)], out))

    engine = ENGINE + math_runtime.sources(out)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(compile_source, engine + LOCAL + PROBES))
    compilation = {source: result for source, _, result in results}
    objects = {source: obj for source, obj, _ in results}
    report = {
        'scope': 'animation component; fighter/course initialization remains pending',
        'revision': run(['git', 'rev-parse', 'HEAD'])['stdout'].strip(),
        'compiler': run([cc, '--version'])['stdout'].splitlines()[0],
        'sanitized': args.sanitize,
        'compilation': compilation,
    }
    executable = out / 'animation'
    if all(compilation[s]['returncode'] == 0 for s in engine + LOCAL):
        report['link'] = run([cc, *flags, '-Wl,--gc-sections',
                              *[objects[s] for s in engine + LOCAL], '-lm', '-o', executable])
        # This is intentionally a link-boundary probe, not a fake initializer.
        # Force the real entry point reachable and retain all diagnostics.
        if all(compilation[s]['returncode'] == 0 for s in PROBES):
            report['fighter_link_probe'] = run([
                cc, *flags, '-Wl,--gc-sections', '-Wl,--undefined=Fighter_Create',
                *[objects[s] for s in engine + LOCAL + PROBES], '-lm',
                '-o', out / 'fighter-link-probe'])
            report['fighter_unresolved_symbols'] = sorted(set(re.findall(
                r"undefined reference to [`‘]([^'’]+)['’]",
                report['fighter_link_probe']['stderr'])))
    (out / 'build-report.json').write_text(json.dumps(report, indent=2) + '\n')
    if report.get('link', {}).get('returncode') != 0:
        for source, result in compilation.items():
            if result['returncode']:
                print(source, result['stderr'])
        print(report.get('link', {}).get('stderr', 'component compilation failed'))
        raise SystemExit(1)
    print(json.dumps({'executable': str(executable),
                      'report': str(out / 'build-report.json'),
                      'probe_compile_failures': [s for s in PROBES if compilation[s]['returncode']],
                      'fighter_unresolved_symbols': len(report.get('fighter_unresolved_symbols', []))}))


if __name__ == '__main__':
    main()
