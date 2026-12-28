#!/usr/bin/env python3
"""The native square root is the original's on every float there is.

MWCC expands sqrtf as the Gekko's estimate, three Newton steps in double and a rounding. The
native helper takes the host's square-root instruction where that gives the same float. Both
are taken from the generated source the builds compile and compared on all 2^32 bit patterns,
infinity's explicit stop included.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import math_runtime  # noqa: E402
from sdk_math import generate  # noqa: E402

HEAD = '''#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
static _Thread_local int stopped;
static void native_fail(const char* message) { (void) message; stopped = 1; }
'''
HARNESS = r'''
int main(void)
{
    uint64_t differ = 0, rooted = 0;
    uint32_t first = 0;
    #pragma omp parallel for schedule(static) reduction(+:differ,rooted)
    for (uint64_t i = 0; i < UINT64_C(1) << 32; i++) {
        uint32_t bits = (uint32_t) i;
        float x, native, original;
        memcpy(&x, &bits, 4);
        stopped = 0;
        native = native_msl_sqrtf(x);
        int native_stopped = stopped;
        stopped = 0;
        original = native_msl_newton_sqrtf(x, 3);
        rooted += x > 0.0f && x <= 3.40282347e38f;
        if (native_stopped != stopped || (!stopped && memcmp(&native, &original, 4))) {
            differ++;
            #pragma omp critical
            first = bits;
        }
    }
    printf("{\"patterns\": 4294967296, \"positive_finite\": %llu, \"different\": %llu, \"one_of_them\": \"%08x\"}\n",
           (unsigned long long) rooted, (unsigned long long) differ, first);
    return differ != 0;
}
'''


def function(text, head):
    start = text.index(head)
    return text[start:text.index('\n}\n', start) + 3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cc', default='gcc')
    parser.add_argument('--report', type=Path)
    args, _ = parser.parse_known_args()
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        generate(ROOT, folder / 'sdk_math.c')
        text = (folder / 'sdk_math.c').read_text()
        source = folder / 'every_float.c'
        source.write_text(HEAD + ''.join(function(text, head) for head in ('double native_frsqrte_estimate(',
                                  'static float native_msl_newton_sqrtf(', 'float native_msl_sqrtf(float x)')) + HARNESS)
        subprocess.run([shutil.which(args.cc), '-O2', '-fopenmp', '-ffp-contract=off', *math_runtime.fused(),
                        str(source), '-o', str(folder / 'every_float'), '-lm'], check=True)
        run = subprocess.run([str(folder / 'every_float')], capture_output=True, text=True)
    report = json.loads(run.stdout)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(dict(report, schema='btt.sqrt.v1'), indent=1) + '\n')
    print(json.dumps(report))
    if run.returncode or report['different']:
        raise SystemExit('the native square root is not the original')


if __name__ == '__main__':
    main()
