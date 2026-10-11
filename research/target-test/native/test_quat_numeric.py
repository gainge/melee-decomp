#!/usr/bin/env python3
"""PSMTXQuat bits against Dolphin: a quaternion joint's world matrix.

Bowser's joint 3 (JOBJ_USE_QUATERNION) is built by HSD_MtxSRTQuat. The
dtm-diagnostics-v4 skeleton capture of bowser15_33 records its local transform,
its parent's world matrix and its own world matrix after mpColl_LoadECB_JObj
evaluates it (ticks 374 and 375). This rebuilds the world matrix with the
native SDK emulation (sdk_math.py) and requires Dolphin's bits.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'reference'))
from capture import CAPTURE_ROOT  # noqa: E402

CAPTURE = CAPTURE_ROOT / 'diagnostic-cd6f4620079aca5b/result.json'
CAPTURE_SHA256 = '541ba4eee184f43cf6cf8c0a23d61b25b71e5e3cd70d955cd18c47c06d496386'

DRIVER = r'''
#include <dolphin.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
void native_fail(const char* reason){fputs(reason,stderr);exit(2);}
void __assert(const char* file,u32 line,const char* reason){(void)file;(void)line;native_fail(reason);}
static f32 word(const char* text){uint32_t bits=(uint32_t)strtoul(text,NULL,16);f32 value;memcpy(&value,&bits,4);return value;}
/* Arguments: quaternion[4] scale[3] translation[3] parent[12]; the order of
 * HSD_MtxSRTQuat without a parent scale, then the parent concatenation of
 * HSD_JObjMakeMatrix. */
int main(int argc,char** argv){
    if(argc!=23)return 3;
    Quaternion q={word(argv[1]),word(argv[2]),word(argv[3]),word(argv[4])};
    Mtx local,temp,parent;
    PSMTXScale(local,word(argv[5]),word(argv[6]),word(argv[7]));
    PSMTXQuat(temp,&q);
    PSMTXConcat(temp,local,local);
    PSMTXTrans(temp,word(argv[8]),word(argv[9]),word(argv[10]));
    PSMTXConcat(temp,local,local);
    for(int k=0;k<12;++k)parent[k/4][k%4]=word(argv[11+k]);
    PSMTXConcat(parent,local,local);
    for(int k=0;k<12;++k){uint32_t bits;memcpy(&bits,&local[k/4][k%4],4);printf("%08x%s",bits,k==11?"\n":" ");}
    return 0;
}
'''


def compile_commands(out, sanitize=False):
    """The PSMTXQuat probe, with the original math routing (audited by numeric_audit.py)."""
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
               *math_runtime.sources(out), str(driver), '-Wl,--gc-sections', '-lm', '-o', str(out / 'quat')]
    if sanitize:
        command += ['-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-fno-omit-frame-pointer', '-fno-pie', '-no-pie']
    return [fma_contraction.prepare(command, out)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path)
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    if not CAPTURE.is_file():
        print(json.dumps({'skipped': 'skeleton capture absent'}))
        return
    assert hashlib.sha256(CAPTURE.read_bytes()).hexdigest() == CAPTURE_SHA256
    capture = json.loads(CAPTURE.read_text(encoding='utf-8-sig'))
    assert capture['status'] == 'observed' and capture['runtime_closed'] and capture['runner_version'] == 'dtm-diagnostics-v4'
    events = {(e['tick'], e['phase'], e['entity']): e for e in capture['diagnostic_events']}
    checked = 0
    with tempfile.TemporaryDirectory(prefix='btt-quat-numeric-') as temp:
        command, = compile_commands(temp, args.sanitize)
        subprocess.run(command, check=True, capture_output=True, text=True)
        for tick in (374, 375):
            # Matrices are read as stored; after the ECB load the joint is evaluated.
            joint = events[(tick, 'exit', 'fighter:0/joint:3')]
            parent = events[(tick, 'exit', 'fighter:0/joint:2')]
            assert joint['flags'] & (1 << 17), 'joint 3 no longer uses a quaternion'
            result = subprocess.run([str(Path(temp) / 'quat'), *joint['rotation'], *joint['scale'],
                                     *joint['translation'], *parent['matrix']],
                                    capture_output=True, text=True, check=True)
            assert not result.stderr and result.stdout.split() == joint['matrix'], (tick, result.stdout)
            checked += 1
    print(json.dumps({'dolphin_quaternion_matrices': checked}))


if __name__ == '__main__':
    main()
