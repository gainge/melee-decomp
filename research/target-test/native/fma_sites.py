"""Site-level evidence for fused multiply-adds in original objects.

Equal fused-instruction counts do not prove the same operations were fused. This
module traces each original fused instruction's operands through the function's
floating-point data flow into symbolic trees, then matches them against the
native contraction sites' operand trees (fma_contraction.py builds those).

Trees are tuples: ('const', value), ('mem', offset) for a field load at a known
guest offset, ('mul'|'add'|'sub'|'div', x, y), ('neg', x),
('fused', kind, a, c, b) with kind madd/msub/nmadd/nmsub computing
a*c+b, a*c-b, -(a*c+b), -(a*c-b); and ('?', why) for values the trace cannot
name (memory loads, arguments, call results, integer conversions). Original
unknowns match only constant-free source subtrees; source unknowns (variables,
calls) match anything. A site is verified when it pairs with a distinct original
instruction; a two-product site is ambiguous when the other product also fits
the instruction it pairs with.
"""
from pathlib import Path
import re
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[3]
OBJDUMP = ROOT / 'build/binutils/powerpc-eabi-objdump'
FUSED = {'fmadd': 'madd', 'fmsub': 'msub', 'fnmadd': 'nmadd', 'fnmsub': 'nmsub'}
UNKNOWN = ('?', 'unknown')
# MWCC int->float conversion: (double)(magic ^ i) - magic.
MAGIC = {4503601774854144.0, 4503599627370496.0}

_objects = {}


def _sections(obj):
    """{section: bytes}, {symbol: (section, value)} for constant lookups."""
    dump = subprocess.run([str(OBJDUMP), '-s', str(obj)], capture_output=True, text=True, check=True).stdout
    sections, current = {}, None
    for line in dump.splitlines():
        m = re.match(r'^Contents of section (\S+):$', line)
        if m:
            current = sections.setdefault(m[1], bytearray())
            continue
        m = re.match(r'^ ([0-9a-f]+) ((?:[0-9a-f]{2,8} ){1,4})', line)
        if m and current is not None:
            current += bytes.fromhex(m[2].replace(' ', ''))
    symbols = {}
    table = subprocess.run([str(OBJDUMP), '-t', str(obj)], capture_output=True, text=True, check=True).stdout
    for line in table.splitlines():
        m = re.match(r'^([0-9a-f]{8}) .{7} (\S+)\s+[0-9a-f]{8} (\S+)$', line)
        if m:
            symbols[m[3]] = (m[2], int(m[1], 16))
    return sections, symbols


def _functions(obj):
    """{function: [(mnemonic, operands, relocs)]} with every relocation attached."""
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
        m = re.match(r'^\s+[0-9a-f]+:\s+(R_PPC_\S+)\s+(\S+)$', line)
        if m and current:
            current[-1][2].append((m[1], m[2]))
            continue
        m = re.match(r'^\s*([0-9a-f]+):\s+(\S+)\s*(.*)$', line)
        if m:
            operands = [a.strip() for a in m[3].split(',')] if m[3] else []
            current.append((m[2], operands, []))
    return functions


def load(obj):
    if obj not in _objects:
        _objects[obj] = (_functions(obj), *_sections(obj))
    return _objects[obj]


def _constant(sections, symbols, target, double):
    m = re.match(r'^([^+]+)(?:\+0x([0-9a-f]+))?$', target)
    if not m or m[1] not in symbols:
        return None
    section, value = symbols[m[1]]
    if section not in ('.sdata2', '.rodata'):
        return None  # writable data is a variable, not a constant
    data = sections.get(section)
    offset = value + int(m[2] or '0', 16)
    size = 8 if double else 4
    if data is None or offset + size > len(data):
        return None
    return struct.unpack('>d' if double else '>f', bytes(data[offset:offset + size]))[0]


def _memory(operand):
    m = re.match(r'^(-?\d+)\((r\d+)\)$', operand)
    return (int(m[1]), m[2]) if m else (None, None)


def trace(obj, function):
    """[(index, kind, double, a, c, b)] for each fused instruction of an original function."""
    functions, sections, symbols = load(obj)
    regs = {f'f{i}': ('?', 'argument') for i in range(1, 14)}
    stack, out = {}, []

    def get(r):
        return regs.get(r, UNKNOWN)
    for index, (op, args, relocs) in enumerate(functions[function]):
        base = op[:-1] if op.endswith('.') else op
        if base in ('lfs', 'lfd', 'lfsu', 'lfdu') and args:
            value = None
            for kind, target in relocs:
                if kind in ('R_PPC_EMB_SDA21', 'R_PPC_ADDR16_LO'):
                    value = _constant(sections, symbols, target, base.startswith('lfd'))
            offset, reg = _memory(args[1]) if len(args) > 1 else (None, None)
            if value is not None:
                regs[args[0]] = ('const', value)
            elif reg == 'r1':
                regs[args[0]] = stack.get(offset, ('?', 'load'))
            elif reg and not relocs:
                regs[args[0]] = ('mem', offset)
            else:
                regs[args[0]] = ('?', 'load')
        elif base in ('stfs', 'stfd') and len(args) > 1:
            offset, reg = _memory(args[1])
            if reg == 'r1':
                stack[offset] = get(args[0])
        elif base in ('stw', 'sth', 'stb') and len(args) > 1:
            offset, reg = _memory(args[1])
            if reg == 'r1':
                stack[offset] = ('?', 'integer')
        elif base in ('fmr', 'frsp') and len(args) == 2:
            regs[args[0]] = get(args[1])
        elif base == 'fneg' and len(args) == 2:
            regs[args[0]] = ('neg', get(args[1]))
        elif base in ('fmuls', 'fmul') and len(args) == 3:
            regs[args[0]] = ('mul', get(args[1]), get(args[2]))
        elif base in ('fadds', 'fadd') and len(args) == 3:
            regs[args[0]] = ('add', get(args[1]), get(args[2]))
        elif base in ('fsubs', 'fsub') and len(args) == 3:
            a, b = get(args[1]), get(args[2])
            if b[0] == 'const' and b[1] in MAGIC:
                regs[args[0]] = ('?', 'conversion')
            else:
                regs[args[0]] = ('sub', a, b)
        elif base in ('fdivs', 'fdiv') and len(args) == 3:
            regs[args[0]] = ('div', get(args[1]), get(args[2]))
        elif base.rstrip('s') in FUSED and len(args) == 4:
            a, c, b = get(args[1]), get(args[2]), get(args[3])
            tree = ('fused', FUSED[base.rstrip('s')], a, c, b)
            out.append((index, FUSED[base.rstrip('s')], not base.endswith('s'), a, c, b))
            regs[args[0]] = tree
        elif base == 'frsqrte' and args:
            regs[args[0]] = ('?', 'rsqrte')
        elif base == 'bl':
            for i in range(0, 14):
                regs[f'f{i}'] = ('?', 'clobbered')
            regs['f1'] = ('?', 'call')
        elif args and re.match(r'^f\d+$', args[0]) and base.startswith('f'):
            regs[args[0]] = UNKNOWN
        elif args and re.match(r'^f\d+$', args[0]) and base.startswith('ps_'):
            regs[args[0]] = UNKNOWN
    return out


def _has_const(tree):
    if not isinstance(tree, tuple):
        return False
    if tree[0] == 'const':
        return True
    return any(_has_const(t) for t in tree[1:] if isinstance(t, tuple))


def _rsqrte(tree):
    if not isinstance(tree, tuple):
        return False
    if tree == ('?', 'rsqrte'):
        return True
    return any(_rsqrte(t) for t in tree[1:] if isinstance(t, tuple))


def _same_const(a, b):
    if a == b:
        return True
    try:
        return struct.pack('>f', a) == struct.pack('>f', b)
    except (OverflowError, struct.error):
        return False


def match(original, source):
    """Does an original operand tree fit a source operand tree?"""
    if source[0] == '?':
        return True
    if original[0] == 'mem':
        # A field load: the source operand is that field (same offset) or a variable.
        return source[0] == 'mem' and source[1] == original[1]
    if original[0] == '?':
        return not _has_const(source)
    if source[0] == 'mem':
        return False
    if original[0] != source[0]:
        # Negated constants fold into the constant.
        if original[0] == 'const' and source[0] == 'neg' and source[1][0] == 'const':
            return _same_const(original[1], -source[1][1])
        return False
    if original[0] == 'const':
        return _same_const(original[1], source[1])
    if original[0] == 'neg':
        return match(original[1], source[1])
    if original[0] in ('mul', 'add'):
        return ((match(original[1], source[1]) and match(original[2], source[2]))
                or (match(original[1], source[2]) and match(original[2], source[1])))
    if original[0] in ('sub', 'div'):
        return match(original[1], source[1]) and match(original[2], source[2])
    if original[0] == 'fused':
        return original[1] == source[1] and fits(original[2:], source[2:])
    return False


def fits(original, assignment):
    """(a, c, b) of an original fused instruction against a source (a, c, b)."""
    a, c, b = original
    sa, sc, sb = assignment
    return match(b, sb) and ((match(a, sa) and match(c, sc)) or (match(a, sc) and match(c, sa)))


def verify(obj, function, sites):
    """Pair source sites injectively with the original function's fused instructions.

    `sites`: dicts with kind, double, rule=(a, c, b), and for two-product sums the
    alternative contraction (alternative_kind, alternative). Returns
    ([per-site status], detail). A site is verified when it pairs with a distinct
    instruction it fits and, for two-product sums, the other product does not fit
    that instruction; ambiguous when it does; contradicted when only the
    alternative fits an instruction no other site claims; unmatched otherwise. A function still
    carrying unpatched fused instructions has fewer sites than instructions.
    """
    instructions = trace(obj, function)
    edges = []
    for s in sites:
        edges.append([k for k, (_, kind, double, a, c, b) in enumerate(instructions)
                      if kind == s['kind'] and double == s['double'] and fits((a, c, b), s['rule'])])
    pair = [-1] * len(instructions)

    def augment(site, seen):
        for k in edges[site]:
            if k not in seen:
                seen.add(k)
                if pair[k] < 0 or augment(pair[k], seen):
                    pair[k] = site
                    return True
        return False
    # Explicit fmaf/fma patches cite their original instruction; rule sites
    # compete for the instructions those leave.
    for s in sorted(range(len(sites)), key=lambda s: sites[s].get('rule_site', True)):
        augment(s, set())
    matched = {s: k for k, s in enumerate(pair) if s >= 0}
    statuses = []
    for s, site in enumerate(sites):
        alternative = site.get('alternative')
        if s in matched:
            _, kind, double, a, c, b = instructions[matched[s]]
            ambiguous = alternative is not None and kind == site['alternative_kind'] and fits((a, c, b), alternative)
            statuses.append('ambiguous' if ambiguous else 'verified')
        elif alternative is not None and any(
                pair[k] < 0 and kind == site['alternative_kind'] and double == site['double']
                and fits((a, c, b), alternative)
                for k, (_, kind, double, a, c, b) in enumerate(instructions)):
            statuses.append('contradicted')
        else:
            statuses.append('unmatched')
    two_product = sum(1 for s in sites if s.get('alternative') is not None)
    ambiguous = statuses.count('ambiguous')
    detail = dict(sites=len(sites), instructions=len(instructions), two_product=two_product,
                  ambiguous=ambiguous, discriminated=sum(1 for s, st in zip(sites, statuses)
                                                         if s.get('alternative') is not None and st == 'verified'),
                  contradicted=statuses.count('contradicted'), unmatched=statuses.count('unmatched'),
                  fitting=[len(e) for e in edges])
    return statuses, detail
