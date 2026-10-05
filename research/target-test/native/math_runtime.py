"""Original math routines for every native compile of original game source.

The skeleton build and the standalone tools share one routing
(fighter-extension.md#floating-point-fidelity); numeric_audit.py checks each such
compile against the original objects.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HEADER = HERE / 'msl_math.h'
UNITS = ('src/melee/lb/lbtrigf.c', 'src/MSL/float.c')


def include_dir(out):
    """Generated headers that precede libs/doldecomp/include on the include path."""
    include = Path(out) / 'host-include'
    include.mkdir(parents=True, exist_ok=True)
    placeholder = (ROOT / 'libs/doldecomp/include/placeholder.h').read_text()
    routes = {'#define sqrtf_accurate(x) sqrtf(x)': '#define sqrtf_accurate(x) native_msl_sqrtf_accurate(x)',
              # Hand-written MSL refinements start from the Gekko estimate, not 1/sqrt.
              '#define __frsqrte(x) (1.0 / sqrt(x))': '#define __frsqrte(x) native_frsqrte_estimate(x)'}
    for old, new in routes.items():
        if placeholder.count(old) != 1:
            raise ValueError(f'original placeholder alias changed: {old}')
        placeholder = placeholder.replace(old, new)
    (include / 'placeholder.h').write_text('#line 1 "libs/doldecomp/include/placeholder.h"\n' + placeholder)
    return include


def flags(out):
    """Compiler flags after `-include host.h`: the routing header and include path."""
    return ['-include', str(HEADER), '-I' + str(include_dir(out))]


def sources(out):
    """Translation units defining every routed routine, for standalone links."""
    from numeric_math import trig_source
    from sdk_math import generate as generate_sdk
    import whole_units
    out = Path(out)
    trig = out / 'math_trig.c'
    trig.write_text(trig_source(ROOT))
    sdk = out / 'math_sdk.c'
    generate_sdk(ROOT, sdk)
    return [str(trig), str(sdk), *whole_units.generate(out, only=UNITS)]
