#!/usr/bin/env python3
"""Compare each natively compiled original function's numerics with the original object.

MWCC fuses `a*b + c`, expands MSL sqrtf inline and calls MSL/Melee math routines
whose results differ from host libm. For every compiled function whose source is
original game code, the preprocessed native text must account for each original
fused instruction (an `fmaf`), each square-root sequence (the routed MSL helper
or the Gekko estimate) and each math call (the routed original routine). Host
libm math in original code fails. `coverage/numeric-allowlist.json` names the
exceptions, each with a reason.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OBJECTS = ROOT / 'build/GALE01/obj'
OBJDUMP = ROOT / 'build/binutils/powerpc-eabi-objdump'
ALLOWLIST = HERE / 'coverage/numeric-allowlist.json'

FUSED = re.compile(r'^f(n?m(add|sub))s?$')
PAIRED_FUSED = re.compile(r'^ps_(n?m(add|sub))')
# Original call targets and the native routine that must replace each.
CALLS = {
    'sinf': 'native_msl_sinf', 'sin__Ff': 'native_msl_sinf',
    'cosf': 'native_msl_cosf', 'cos__Ff': 'native_msl_cosf',
    'tanf': 'native_msl_tanf',
    'atan2f': 'native_lb_atan2f', 'acosf': 'native_lb_acosf',
    'asinf': 'native_lb_asinf', 'atanf': 'native_lb_atanf',
    'powf': 'native_lb_powf', 'expf': 'native_lb_expf', 'fmodf': 'native_msl_fmodf',
}
# Routed MSL square roots: each stands for one estimate and this many fused double Newton steps.
# native_msl_sqrtf takes the host's instruction for their result, equal on every float (test_sqrt.py).
STEPS = {'native_msl_sqrtf': 3, 'native_msl_sqrtf_accurate': 4}
ROUTED = sorted(set(CALLS.values()) | {'native_msl_sqrtf', 'native_msl_sqrtf_accurate', 'native_frsqrte_estimate'})
# Host libm entry points whose results are not the original's.
HOST = ('sqrtf', 'sqrt', 'sinf', 'cosf', 'tanf', 'sin', 'cos', 'tan', 'atan2f', 'atan2',
        'acosf', 'acos', 'asinf', 'asin', 'atanf', 'atan', 'powf', 'pow', 'fmodf', 'fmod',
        'expf', 'exp', 'logf', 'log', 'log10f', 'log10', 'sincosf', 'hypotf', 'hypot')


# ---- original objects -------------------------------------------------------

def object_for(origin):
    """Split original object for an original source path, or None."""
    if not origin.endswith('.c'):
        return None
    for prefix in ('src/', 'libs/dolphin/src/', 'libs/doldecomp/src/'):
        if origin.startswith(prefix):
            path = OBJECTS / Path(origin[len(prefix):]).with_suffix('.o')
            if path.is_file():
                return path
    return None


def disassemble(obj):
    """{function: [(mnemonic, operands, call_target_or_None)]} for one object."""
    # Gekko mode decodes paired-single instructions instead of later POWER opcodes.
    text = subprocess.run([str(OBJDUMP), '-M', 'gekko', '-dr', '--no-show-raw-insn', str(obj)],
                          capture_output=True, text=True, check=True).stdout
    functions, current = {}, None
    for line in text.splitlines():
        m = re.match(r'^[0-9a-f]+ <(.+)>:$', line)
        if m:
            current = functions.setdefault(m[1], [])
            continue
        if current is None:
            continue
        m = re.match(r'^\s+[0-9a-f]+:\s+R_PPC_REL24\s+(\S+)$', line)
        if m and current and current[-1][0] == 'bl':
            current[-1] = ('bl', current[-1][1], m[1])
            continue
        m = re.match(r'^\s*[0-9a-f]+:\s+(\S+)\s*(.*)$', line)
        if m:
            operands = [a.strip() for a in m[2].split(',')] if m[2] else []
            current.append((m[1], operands, None))
    return functions


def _newton(ins, i, steps, single):
    """True when frsqrte at i starts `steps` MSL-shaped Newton steps.

    MSL sqrtf/sqrtf_accurate run in double and end with x*guess and frsp;
    single-precision variants (lbtrigf) round the estimate first.
    """
    guess, value = ins[i][1][0], ins[i][1][1]
    mul, nmsub = ('fmuls', 'fnmsubs') if single else ('fmul', 'fnmsub')
    j = i + 1
    if single:
        while j < len(ins) and not (ins[j][0] == 'frsp' and ins[j][1][1] == guess):
            j += 1
        if j == len(ins):
            return False
        guess = ins[j][1][0]
        j += 1

    def find(pred):
        nonlocal j
        while j < len(ins):
            op, args, _ = ins[j]
            j += 1
            if pred(op, args):
                return args
            if args and args[0] in (guess, value) and op.startswith('f'):
                return None
        return None
    for _ in range(steps):
        square = half = None
        for _ in range(2):
            got = find(lambda op, a: op == mul and guess in a[1:])
            if not got:
                return False
            if got[1:] == [guess, guess]:
                square = got[0]
            else:
                half = got[0]
        if not (square and half):
            return False
        corr = find(lambda op, a: op == nmsub and sorted(a[1:3]) == sorted([value, square]))
        if not corr:
            return False
        new = find(lambda op, a: op == mul and sorted(a[1:]) == sorted([half, corr[0]]))
        if not new:
            return False
        guess = new[0]
    while j < len(ins) and guess not in ins[j][1][1:]:
        j += 1
    if j < len(ins) and ins[j][0] == mul and ins[j][1][1:] == [guess, guess]:
        return False
    return True


def classify(ins):
    """Numeric profile of one original function."""
    profile = Counter()
    for i, (op, args, target) in enumerate(ins):
        if FUSED.match(op):
            profile['fused' if op.endswith('s') else 'fused_double'] += 1
        elif PAIRED_FUSED.match(op):
            profile['paired_fused'] += 1
        elif op == 'frsqrte':
            # Every refinement is the estimate plus its fused steps; native code
            # reaches MSL's either through native_msl_sqrtf or as written.
            profile['estimate'] += 1
            if _newton(ins, i, 3, False):
                profile['info:msl_sqrtf'] += 1
            elif _newton(ins, i, 4, False):
                profile['info:msl_sqrtf_accurate'] += 1
        elif op == 'bl' and target == 'sqrtf__Ff':
            # Out-of-line copy of the inline MSL sequence.
            profile['estimate'] += 1
            profile['fused_double'] += 3
            profile['info:msl_sqrtf'] += 1
        elif op == 'bl' and target in CALLS:
            profile['call:' + CALLS[target]] += 1
        elif op == 'bl' and target in HOST:
            profile['call:' + target] += 1
    return profile


# ---- native preprocessed text -----------------------------------------------

def preprocessor_args(command):
    """A recorded compile command without its compile, output and diagnostic flags."""
    keep, skip = [], False
    for arg in command:
        if skip:
            skip = False
            continue
        if arg in ('-c', '-g', '-MMD') or arg.startswith(('-fsanitize', '-W', '-l')):
            continue
        if arg in ('-o', '-MF'):
            skip = True
            continue
        keep.append(arg)
    return keep


def preprocess(command):
    """Rerun a recorded compile command as a preprocessor-only invocation.

    Already-preprocessed `.i` inputs (contracted copies) are read as they are.
    """
    keep = preprocessor_args(command)
    done = [arg for arg in keep[1:] if arg.endswith('.i')]
    keep = [arg for arg in keep if not arg.endswith('.i')]
    parts = [Path(path if Path(path).is_absolute() else ROOT / path).read_text() for path in done]
    if any(arg.endswith('.c') for arg in keep):
        result = subprocess.run(keep + ['-E'], cwd=ROOT, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(f'preprocessing failed: {" ".join(keep)}\n{result.stderr[-2000:]}')
        parts.append(result.stdout)
    return '\n'.join(parts)


_marker = re.compile(r'^# (\d+) "([^"]+)"[^\n]*$', re.M)
_head = re.compile(r'([A-Za-z_]\w*)\s*\(((?:[^()]|\([^()]*\))*)\)\s*$')
_ident_call = re.compile(r'(?<![\w.>])([A-Za-z_]\w*)\s*\(')
# Only braces and semicolons change the scan state, so the scan visits just those.
_structure = re.compile(r'[{};]')


def functions(text):
    """[(name, origin, body, parameter names)] for top-level function definitions."""
    origins = [(m.start(), m[2]) for m in _marker.finditer(text)]
    masked = re.sub(r'^#[^\n]*', lambda m: ' ' * len(m[0]), text, flags=re.M)
    masked = re.sub(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'',
                    lambda m: ' ' * len(m[0]), masked)
    out, depth, last, start, name = [], 0, 0, 0, None
    import bisect
    starts = [p for p, _ in origins]
    for match in _structure.finditer(masked):
        i, c = match.start(), match[0]
        if c == '{':
            if depth == 0:
                head = _head.search(masked[last:i].rstrip())
                name, start = (head[1] if head else None), i
                params = _parameter_names(head[2]) if head else ()
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                if name and not re.search(r'=\s*$', masked[last:start]):
                    k = bisect.bisect(starts, start) - 1
                    origin = origins[k][1] if k >= 0 else ''
                    out.append((name, origin, masked[start:i + 1], params))
                last, name = i + 1, None
        elif c == ';' and depth == 0:
            last = i + 1
    return out


def native_profile(body):
    profile = Counter()
    profile['fused'] = len(re.findall(r'(?<![\w.>])fmaf\s*\(', body))
    profile['fused_double'] = len(re.findall(r'(?<![\w.>])fma\s*\(', body))
    for m in _ident_call.finditer(body):
        name = m[1]
        if name in ROUTED:
            if name in STEPS:
                profile['estimate'] += 1
                profile['fused_double'] += STEPS[name]
            elif name == 'native_frsqrte_estimate':
                profile['estimate'] += 1
            else:
                profile['call:' + name] += 1
        elif name in HOST:
            profile['host:' + name] += 1
    if re.search(r'\(\s*sqrtf\s*\)\s*\(', body):
        profile['host:sqrtf'] += len(re.findall(r'\(\s*sqrtf\s*\)\s*\(', body))
    return profile


def _parameter_names(text):
    names = []
    for part in text.split(','):
        ident = re.findall(r'[A-Za-z_]\w*', part.split('[')[0])
        if ident and ident != ['void']:
            names.append(ident[-1])
    return tuple(names)


def _balanced(text, start, opening, closing):
    """Index just past the bracket matching text[start]."""
    depth = 0
    for i in range(start, len(text)):
        depth += (text[i] == opening) - (text[i] == closing)
        if not depth:
            return i + 1
    raise ValueError('unbalanced helper body')


def _call_arguments(body, end):
    """Top-level argument texts of the call whose '(' ends at body[end - 1]."""
    close = _balanced(body, end - 1, '(', ')')
    args, depth, last = [], 0, end
    for i in range(end, close - 1):
        depth += (body[i] in '([{') - (body[i] in ')]}')
        if body[i] == ',' and not depth:
            args.append(body[last:i].strip())
            last = i + 1
    args.append(body[last:close - 1].strip())
    return args


def _literal(arg):
    """Truth of a constant argument (`true` preprocesses to `1`), else None."""
    m = re.fullmatch(r'\(*\s*(true|false|\d+)\s*\)*', arg)
    if not m:
        return None
    return m[1] == 'true' or (m[1] != 'false' and int(m[1]) != 0)


def prune_constant_branches(body, constants):
    """`body` with `if (p)` / `if (!p)` statements on a constant-bound parameter
    reduced to the branch taken. MWCC removes the other branch of an inlined
    helper called with a literal, so its sites never reach the object."""
    pattern = re.compile(r'\bif\s*\(\s*(!?)\s*(' + '|'.join(map(re.escape, constants)) + r')\s*\)\s*\{')
    while constants:
        m = pattern.search(body)
        if not m:
            break
        then_end = _balanced(body, m.end() - 1, '{', '}')
        taken = constants[m[2]] != bool(m[1])
        rest = re.match(r'\s*else\s*\{', body[then_end:])
        else_end = _balanced(body, then_end + rest.end() - 1, '{', '}') if rest else then_end
        branch = (body[m.end():then_end - 1] if taken else
                  body[then_end + rest.end():else_end - 1] if rest else '')
        body = body[:m.start()] + '{' + branch + '}' + body[else_end:]
    return body


# ---- comparison --------------------------------------------------------------

def original_name(name, original):
    """Routed definitions (native_lb_atan2f) carry their original name's numerics."""
    for prefix in ('native_lb_', 'native_msl_'):
        if name.startswith(prefix) and name[len(prefix):] in original:
            return name[len(prefix):]
    return name


def _self_recursive(name, body):
    return any(m[1] == name for m in _ident_call.finditer(body))


def total(name, body, by_name, original, obj, memo, stack=(), called=None, unroll=False):
    """Native profile of `body` plus the helpers MWCC inlined into it.

    A helper comes from a header or from the same original unit. By default it
    is inlined when the original object has no symbol for it. With `called`
    (the original function's call targets), a helper with an out-of-line symbol
    also counts as inlined when the original function does not call it: MWCC
    expanded it in place as well. With `unroll`, a self-recursive function is
    expanded one level, in its callers and in itself, keeping the inner
    recursive call (ftCo_CalcYScaledKnockback), so its symbol is still called.
    """
    profile = Counter(native_profile(body))
    for m in _ident_call.finditer(body):
        helper = m[1]
        if helper not in by_name or helper in stack:
            continue
        if helper == name:
            if not (unroll and not stack):
                continue
        else:
            helper_original = original_name(helper, original)
            if (helper_original in original and (called is None or helper_original in called) and
                    not (unroll and _self_recursive(helper, by_name[helper][1]))):
                continue
        origin, helper_body, params = by_name[helper]
        if not origin.startswith(('src/', 'libs/')):
            continue
        if origin.endswith('.c') and object_for(origin) != obj:
            continue
        constants = {param: _literal(arg) for param, arg in zip(params, _call_arguments(body, m.end()))
                     if _literal(arg) is not None}
        if constants:
            pruned = prune_constant_branches(helper_body, constants)
            helper_profile = total(helper, pruned, by_name, original, obj, {}, stack + (name,), called, unroll)
        else:
            if helper not in memo:
                memo[helper] = total(helper, helper_body, by_name, original, obj, memo, stack + (name,),
                                     called, unroll)
            helper_profile = memo[helper]
        for key, value in helper_profile.items():
            profile[key] += value
    return profile


def audit(groups, jobs=8, examined=None):
    """Findings for every original function compiled by `groups` ({label: [command]}).

    A function compiled in several units of one group is audited once; the same
    function in two groups (differently patched builds) is audited per group.
    """
    work = [(label, command) for label, commands in groups.items() for command in commands]
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        texts = list(pool.map(lambda item: (item[0], preprocess(item[1])), work))
    objects, findings, checked, seen = {}, [], Counter(), set()
    for label, text in texts:
        defined = functions(text)
        by_name = {name: (origin, body, params) for name, origin, body, params in defined}
        for native_name, origin, body, _ in defined:
            obj = object_for(origin)
            if obj is None:
                continue
            if obj not in objects:
                objects[obj] = disassemble(obj)
            original = objects[obj]
            name = original_name(native_name, original)
            if name not in original or (label, origin, name) in seen:
                continue  # inlined helpers are counted in their callers
            seen.add((label, origin, name))
            if examined is not None:
                examined.add((origin, name))
            expected = classify(original[name])

            def differences(native):
                keys = {k for k in set(expected) | set(native) if k != 'paired_fused' and not k.startswith('info:')}
                return {k: [expected.get(k, 0), native.get(k, 0)] for k in sorted(keys)
                        if expected.get(k, 0) != native.get(k, 0)}
            diff = differences(total(native_name, body, by_name, original, obj, {}))
            if diff:
                # Textual calls include dead code MWCC removed, so expanding out-of-line
                # helpers the original does not call is only an alternative explanation,
                # accepted when it reproduces every original count.
                called = {target for _, _, target in original[name] if target}
                if (not differences(total(native_name, body, by_name, original, obj, {}, called=called)) or
                        not differences(total(native_name, body, by_name, original, obj, {},
                                              called=called, unroll=True))):
                    diff = {}
            if expected.get('paired_fused'):
                diff['paired_fused'] = [expected['paired_fused'], None]
            checked['functions'] += 1
            for k, v in expected.items():
                if k != 'paired_fused':
                    checked[k] += v
            if diff:
                findings.append(dict(build=label, origin=origin, function=name, original_vs_native=diff))
    return findings, checked


def load_allowlist(path=ALLOWLIST):
    data = json.loads(Path(path).read_text())
    if data.get('schema') != 'btt.numeric-allowlist.v1':
        raise ValueError('unexpected numeric allowlist schema')
    classes = data['classes']
    entries = {}
    for entry in data['entries']:
        if entry.get('class') not in classes:
            raise ValueError(f'allowlist entry without a documented class: {entry}')
        key = (entry['build'], entry['origin'], entry['function'])
        if key in entries:
            raise ValueError(f'duplicate allowlist entry: {key}')
        entries[key] = entry
    return entries


def check(groups, allowlist=None, jobs=8):
    """(unexpected findings, allowlisted findings, stale allowlist keys, counts).

    An allowlist entry pins the exact mismatch; a changed mismatch fails, and an
    entry that no longer matches any finding is stale and fails too.
    """
    if not OBJECTS.is_dir() or not OBJDUMP.is_file():
        raise RuntimeError('numeric audit needs the original objects (build/GALE01/obj) and binutils')
    allowlist = load_allowlist() if allowlist is None else allowlist
    findings, checked = audit(groups, jobs)
    unexpected, allowed, used = [], [], set()
    for f in findings:
        key = (f['build'], f['origin'], f['function'])
        entry = allowlist.get(key)
        if entry and entry['original_vs_native'] == f['original_vs_native']:
            allowed.append(f)
            used.add(key)
        else:
            unexpected.append(f)
    stale = sorted(':'.join(key) for key in set(allowlist) - used)
    return unexpected, allowed, stale, checked


# Scripts outside build_skeleton.py that compile original source with host.h,
# each exposing compile_commands(out) -> [gcc command] for this audit.
STANDALONE = ('build.py', 'check_raw_controller.py', 'test_iteration.py')


def standalone_factories():
    import importlib
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    return {name: importlib.import_module(Path(name).stem).compile_commands for name in STANDALONE}


def build_commands(build_dir):
    report = json.loads((Path(build_dir) / 'build-report.json').read_text())
    return [r['command'] for r in report['compilation'].values()]


def groups(build_dir, temp):
    """Skeleton build commands plus every registered standalone compile."""
    result = {'skeleton': build_commands(build_dir)}
    for name, factory in standalone_factories().items():
        result[name] = factory(Path(temp) / Path(name).stem)
    return result


def main():
    import tempfile
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--jobs', type=int, default=8)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='btt-numeric-') as temp:
        unexpected, allowed, stale, checked = check(groups(args.build_dir, temp), jobs=args.jobs)
    report = dict(schema='btt.numeric-audit.v1', checked=dict(checked),
                  allowlisted=len(allowed), stale_allowlist=stale, failures=unexpected)
    if args.report:
        args.report.write_text(json.dumps(report, indent=1))
    print(json.dumps(dict(checked=dict(checked), allowlisted=len(allowed),
                          stale_allowlist=len(stale), failures=len(unexpected))))
    for f in unexpected:
        print(f"FAIL [{f['build']}] {f['origin']} {f['function']}: {f['original_vs_native']}")
    for key in stale:
        print(f'STALE allowlist entry: {key}')
    sys.exit(1 if unexpected or stale else 0)


if __name__ == '__main__':
    main()
