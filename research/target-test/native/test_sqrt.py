#!/usr/bin/env python3
"""The native square root is the original's on every float there is.

MWCC expands sqrtf as the Gekko's estimate, three Newton steps in double and a rounding. The
native helper takes the host's square-root instruction where that gives the same float. Both
are taken from the generated source the builds compile and compared on all 2^32 bit patterns,
infinity's explicit stop included.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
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
import toolchain  # noqa: E402

HEAD = '''#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static _Thread_local int stopped;
static void native_fail(const char* message) { (void) message; stopped = 1; }
'''
HARNESS = r'''
int main(int argc, char** argv)
{
    /* One shard of SHARDS equal ranges of the patterns: shards run as processes, as not every compiler has OpenMP. */
    uint64_t shard = strtoull(argv[1], 0, 10), shards = strtoull(argv[2], 0, 10), all = UINT64_C(1) << 32;
    (void) argc;
    uint64_t differ = 0, rooted = 0;
    uint32_t first = 0;
    for (uint64_t i = all / shards * shard; i < all / shards * (shard + 1); i++) {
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
            first = bits;
        }
    }
    printf("{\"patterns\": %llu, \"positive_finite\": %llu, \"different\": %llu, \"one_of_them\": \"%08x\"}\n",
           (unsigned long long) (all / shards), (unsigned long long) rooted, (unsigned long long) differ, first);
    return differ != 0;
}
'''


def function(text, head):
    start = text.index(head)
    return text[start:text.index('\n}\n', start) + 3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cc', default=toolchain.DEFAULT_CC)
    parser.add_argument('--report', type=Path)
    args, _ = parser.parse_known_args()
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        generate(ROOT, folder / 'sdk_math.c')
        text = (folder / 'sdk_math.c').read_text()
        source = folder / 'every_float.c'
        source.write_text(HEAD + ''.join(function(text, head) for head in ('double native_frsqrte_estimate(',
                                  'static float native_msl_newton_sqrtf(', 'float native_msl_sqrtf(float x)')) + HARNESS)
        subprocess.run([shutil.which(args.cc), '-O2', '-ffp-contract=off', *math_runtime.fused(),
                        str(source), '-o', str(folder / 'every_float'), '-lm'], check=True)
        shards = 64     # a power of two: the ranges cover every pattern
        with ThreadPoolExecutor(os.cpu_count() or 1) as pool:
            runs = list(pool.map(lambda k: subprocess.run([str(folder / 'every_float'), str(k), str(shards)],
                                                          capture_output=True, text=True), range(shards)))
    parts = [json.loads(run.stdout) for run in runs]
    report = {key: sum(part[key] for part in parts) for key in ('patterns', 'positive_finite', 'different')}
    report['one_of_them'] = next((part['one_of_them'] for part in parts if part['different']), '00000000')
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(dict(report, schema='btt.sqrt.v1'), indent=1) + '\n')
    print(json.dumps(report))
    if any(run.returncode for run in runs) or report['different'] or report['patterns'] != 1 << 32:
        raise SystemExit('the native square root is not the original')


if __name__ == '__main__':
    main()
