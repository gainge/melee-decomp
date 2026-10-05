#!/usr/bin/env python3
"""Original floor-normal bits, aliasing, and the input route through tick106."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import subprocess
import tempfile

from prepare_wait import convert_wait
from prepare_status import convert_status
from prepare_effect import convert_effect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'reference'))
from capture import CAPTURE_ROOT


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def pack(values):
    return struct.pack('>' + str(len(values)) + 'f', *values).hex()


DRIVER = r'''
#include <dolphin.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
void native_fail(const char* reason){fputs(reason,stderr);exit(2);}
void __assert(const char* file,u32 line,const char* reason){(void)file;(void)line;native_fail(reason);}
int main(int argc,char** argv){
    if(argc!=4&&argc!=5)return 3;
    Vec v,out;uint32_t words[3];
    for(int k=0;k<3;++k)words[k]=(uint32_t)strtoul(argv[k+1],NULL,16);
    memcpy(&v,words,sizeof(v));
    if(argc==5){PSVECNormalize(&v,&v);out=v;}else PSVECNormalize(&v,&out);
    memcpy(words,&out,sizeof(out));
    printf("%08x%08x%08x\n",words[0],words[1],words[2]);return 0;
}
'''


def compile_commands(out, sanitize=False):
    """The PSVECNormalize probe, with the original math routing (audited by numeric_audit.py)."""
    import fma_contraction
    import math_runtime
    root = Path(__file__).resolve().parents[3]
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    driver = out / 'driver.c'
    driver.write_text(DRIVER)
    command = ['gcc', '-std=gnu11', '-DMELEE_NATIVE', '-include', str(root / 'research/target-test/native/host.h'),
               *math_runtime.flags(out),
               '-I' + str(root / 'src'), '-I' + str(root / 'libs/dolphin/include'),
               '-I' + str(root / 'libs/doldecomp/include'), '-O1' if sanitize else '-O2',
               '-fno-fast-math', '-ffp-contract=off', '-ffunction-sections', '-fdata-sections',
               *math_runtime.sources(out), str(driver), '-Wl,--gc-sections', '-lm', '-o', str(out / 'normalize')]
    if sanitize:
        command += ['-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-fno-omit-frame-pointer', '-fno-pie', '-no-pie']
    return [fma_contraction.prepare(command, out)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    numeric_path = CAPTURE_ROOT / 'platform-numeric-02/result.json'
    route_path = CAPTURE_ROOT / 'movement-route-01/result.json'
    assert hashlib.sha256(numeric_path.read_bytes()).hexdigest() == '393135e6d46933b915688f2ca7aa33053e2629ad2ed3e2f513a40afd1ca39f67'
    assert hashlib.sha256(route_path.read_bytes()).hexdigest() == '9fa45b99a7bf839a83e15451edee5c3b10720154ca7c2e204e3ba9870048c4a8'
    numeric, route = load(numeric_path), load(route_path)
    assert numeric['runtime_closed'] and route['runtime_closed']
    f32 = lambda value: struct.unpack('>f', struct.pack('>f', value))[0]
    normal = lambda tick: bytes.fromhex(route['movement_points'][tick - 1]['fighter_ranges']['collision'])[340:352].hex()
    with tempfile.TemporaryDirectory(prefix='btt-ground-numeric-') as temp:
        directory = Path(temp)
        probe = directory / 'normalize'
        command, = compile_commands(directory, args.sanitize)
        subprocess.run(command, check=True, capture_output=True, text=True)
        primitive_cases = 0
        for tick in (25, 26, 27):
            point = next(row for row in numeric['numeric_points'] if row['label'] == 'completed_tick' and row['tick'] == tick)
            a, b = [struct.unpack_from('>2f', bytes.fromhex(value), 8) for value in point['vertices']]
            vector = [-f32(b[1] - a[1]), f32(b[0] - a[0]), 0.0]
            words = [pack([value]) for value in vector]
            for alias in (False, True):
                result = subprocess.run([str(probe), *words, *(['alias'] if alias else [])], capture_output=True, text=True, check=True)
                assert not result.stderr and result.stdout.strip() == normal(tick), (tick, alias, result.stdout)
                primitive_cases += 1
        for words in (['00000000'] * 3, ['7fc00000', '3f800000', '00000000'], ['7f800000', '3f800000', '00000000']):
            result = subprocess.run([str(probe), *words], capture_output=True, text=True)
            assert result.returncode == 2 and 'unsupported reciprocal square root magnitude' in result.stderr
        paths = [directory / (name + '.btt') for name in ('startup', 'status', 'effect', 'controller')]
        paths[0].write_bytes(convert_wait(args.asset_root)[0])
        paths[1].write_bytes(convert_status(args.asset_root, failure=True)[0])
        paths[2].write_bytes(convert_effect(args.asset_root, fighter='pichu')[0])
        events = [(1, 0, 0), (85, 0, -79 / 80), (87, 0x800, -79 / 80), (90, 0x200, 23 / 80), (91, 0, 1), (105, 0, 0)]
        paths[3].write_bytes(b'BTTINP1\0' + struct.pack('<I', len(events)) + b''.join(
            struct.pack('<3I6f', tick, 0, buttons, x, 0, 0, 0, 0, 0) for tick, buttons, x in events))
        command = [str(args.executable.resolve()), str(paths[0]), '106', '--integrated-course-probe',
                   '--controller-timeline=' + str(paths[3]), '--status-package=' + str(paths[1]),
                   '--effect-package=' + str(paths[2]), '--seed=749031168', '--numeric-diagnostics']
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0 and not result.stderr, (result.returncode, result.stderr)
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        snapshots = [row for row in rows if row.get('ground_numeric') and 25 <= row['tick'] <= 89]
        assert [row['tick'] for row in snapshots] == list(range(25, 90))
        for row in snapshots:
            a, b = [struct.unpack_from('>2f', bytes.fromhex(value), 8) for value in row['vertices']]
            words = [pack([value]) for value in (-f32(b[1] - a[1]), f32(b[0] - a[0]), 0.0)]
            for alias in (False, True):
                value = subprocess.check_output([str(probe), *words, *(['alias'] if alias else [])], text=True).strip()
                assert value == normal(row['tick']), (row['tick'], alias, words, value)
    ticks = [row for row in rows if 'integrated_tick' in row]
    assert len(ticks) == 106
    for tick, (state, reference) in enumerate(zip(ticks, route['samples']), 1):
        fighter = reference['gameplay']['fighter']
        assert pack(state['position']) == fighter['position'], (tick, 'position')
        assert pack(state['self_velocity']) == fighter['velocity'], (tick, 'velocity')
        assert pack([state['anim_frame']]) == fighter['animation'], (tick, 'animation')
        assert f"{state['motion_id']:08x}" == fighter['action'], (tick, 'action')
        assert f"{state['rng_seed']:08x}" == reference['rng'], (tick, 'rng')
    motion = {}
    tick = None
    for record in rows:
        if 'integrated_tick' in record:
            tick = record['integrated_tick']
        elif 'motion_state' in record:
            motion[tick] = record
    for row in snapshots:
        assert pack(motion[row['tick']]['floor_normal']) == normal(row['tick']), row['tick']
    print(json.dumps({'captured_vector_alias_cases': primitive_cases, 'runtime_vector_alias_cases': 2 * len(snapshots),
                      'invalid_magnitudes_rejected': 3,
                      'original_floor_normals': len(snapshots), 'exact_core_ticks': len(ticks)}))


if __name__ == '__main__':
    main()
