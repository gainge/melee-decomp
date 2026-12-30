#!/usr/bin/env python3
"""Apply MWCC's floating-point contraction to compiled copies of original source.

MWCC contracts a floating multiply feeding an add or subtract into one fused
instruction. The host compiles with -ffp-contract=off, so each such site must be
an explicit fmaf/fma. The rule, on the typed libclang AST of the preprocessed
unit (so macro bodies and header inline helpers are covered):

  P + Q -> fma(P.a, P.b, Q)       Q + P -> fma(P.a, P.b, Q)   (left product first)
  P - Q -> fma(P.a, P.b, -(Q))    Q - P -> fma(-(P.a), P.b, Q)
  X += P -> X = fma(P.a, P.b, X)  X -= P -> X = fma(-(P.a), P.b, X)

P is a floating `*` seen through parentheses and implicit conversions. The add's
type selects fmaf (float) or fma (double). Only the functions listed in
coverage/fma-contraction.json are rewritten; `derive` selects them by checking
every rewritten function against the original object with numeric_audit.py.
src/ stays untouched: the build compiles a contracted `.i` copy instead.
"""
import argparse
import bisect
import json
import operator
import os
from pathlib import Path
import re
import hashlib
import tempfile
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LIST = HERE / 'coverage/fma-contraction.json'
_MARKER = re.compile(rb'^# (\d+) "([^"]+)"', re.M)

_TOKEN = re.compile(rb'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\.?\d(?:[eEpP][+-]|[\w.])*|\w+'''
                    rb'''|->|\+\+|--|<<=|>>=|[-+*/%&|^!=<>]=|&&|\|\||<<|>>|[^\s\w]''')

_ci = None


def clang():
    global _ci
    if _ci is None:
        import clang.cindex as ci
        _ci = ci
    return _ci


def _sources(command):
    """Original-source .c inputs of a recorded command."""
    if '-c' in command:
        return [command[command.index('-c') + 1]]
    return [arg for arg in command if arg.endswith('.c')]


def preprocessed(command, source):
    """gcc -E of one source under a recorded command's flags."""
    import numeric_audit
    args = [a for a in numeric_audit.preprocessor_args(command) if not a.endswith(('.c', '.i'))]
    result = subprocess.run(args + [source, '-E'], cwd=ROOT, capture_output=True)
    if result.returncode:
        raise RuntimeError(f'preprocessing failed for {source}: {result.stderr.decode()[-1500:]}')
    return result.stdout


class Unit:
    """One preprocessed translation unit and its contraction sites per function."""

    def __init__(self, data, name='unit.i'):
        ci = clang()
        self.data = data
        self.name = name
        self.tu = ci.Index.create().parse(
            name, args=['-x', 'cpp-output', '-std=gnu11', '-Wno-everything', '-ferror-limit=0'],
            unsaved_files=[(name, data.decode('utf-8', 'replace'))])
        # Clang recovers from glibc's gcc-only types (_Float128) in system
        # declarations; a function whose own body has an error is not rewritten.
        errors = [d.location.offset for d in self.tu.diagnostics if d.severity >= ci.Diagnostic.Error]
        if any(d.severity >= ci.Diagnostic.Fatal for d in self.tu.diagnostics):
            raise RuntimeError(f'{name}: fatal parse error')
        markers = [(data.count(b'\n', 0, m.start()) + 2, int(m[1]), m[2].decode()) for m in _MARKER.finditer(data)]
        lines = [line for line, _, _ in markers]
        self.functions = {}  # (origin, name) -> (cursor, [site], [problem])
        # While an inlined helper's sites are traced: its pointer parameters'
        # guest offsets from the caller's base (None: not a known field address).
        self._rebase = {}
        # (origin, name) -> indices into its [site] that MWCC left unfused.
        self.skip = {}
        for cursor in self.tu.cursor.get_children():
            if cursor.kind == ci.CursorKind.FUNCTION_DECL and cursor.is_definition():
                k = bisect.bisect_right(lines, cursor.location.line) - 1
                origin = markers[k][2] if k >= 0 else name
                sites, problems = [], []
                start, end = self._span(cursor)
                if any(start <= offset <= end for offset in errors):
                    problems.append('parse error in function body')
                else:
                    self._collect(cursor, sites, problems)
                self.functions[(origin, cursor.spelling)] = (cursor, sites, problems)

    # -- AST helpers --
    def _span(self, node):
        return node.extent.start.offset, node.extent.end.offset

    def _faithful(self, node):
        start, end = self._span(node)
        tokens = ''.join(t.spelling for t in node.get_tokens())
        return re.sub(rb'\s', b'', self.data[start:end]).decode('utf-8', 'replace') == tokens

    def _strip(self, node):
        ci = clang()
        while node.kind in (ci.CursorKind.UNEXPOSED_EXPR, ci.CursorKind.PAREN_EXPR):
            children = list(node.get_children())
            if len(children) != 1:
                break
            node = children[0]
        return node

    def _operator(self, node):
        children = list(node.get_children())
        if len(children) != 2:
            return None
        end = children[0].extent.end.offset
        for token in node.get_tokens():
            if token.extent.start.offset >= end:
                return token.spelling
        return None

    def _floating(self, node):
        ci = clang()
        return node.type.get_canonical().kind in (ci.TypeKind.FLOAT, ci.TypeKind.DOUBLE)

    def _product(self, node):
        ci = clang()
        inner = self._strip(node)
        if (inner.kind == ci.CursorKind.BINARY_OPERATOR and self._floating(inner)
                and self._operator(inner) == '*'
                # MWCC folds a constant product (2 * M_PI) into one constant.
                and any(self.tree(c, {})[0] != 'const' for c in inner.get_children())):
            return inner
        return None

    def _collect(self, node, sites, problems):
        ci = clang()
        for child in node.get_children():
            self._collect(child, sites, problems)
        if node.kind not in (ci.CursorKind.BINARY_OPERATOR, ci.CursorKind.COMPOUND_ASSIGNMENT_OPERATOR):
            return
        if not self._floating(node):
            return
        op = self._operator(node)
        if op not in ('+', '-', '+=', '-='):
            return
        left, right = list(node.get_children())
        if op in ('+=', '-='):
            product, addend, form = self._product(right), left, 'assign' + op[0]
            if product is None:
                return
            if any(t.spelling in ('++', '--', '(', '=') for t in left.get_tokens()):
                problems.append('compound target with side effects')
                return
        else:
            pl, pr = self._product(left), self._product(right)
            if pl is not None:
                product, addend, form = pl, right, 'left' + op
            elif pr is not None:
                product, addend, form = pr, left, 'right' + op
            else:
                return
        if not all(self._faithful(n) for n in (node, product, addend, *product.get_children())):
            problems.append('site text does not match its tokens')
            return
        # A compound assignment computes in the common type of its operands
        # (`float += double * x` is a double fmadd, then a rounding store).
        double = any(n.type.get_canonical().kind == ci.TypeKind.DOUBLE
                     for n in ((node, right) if form.startswith('assign') else (node,)))
        sites.append((node, product, addend, form, double))

    def digest(self, key):
        """Whitespace-insensitive digest of one function's preprocessed definition."""
        import hashlib
        start, end = self._span(self.functions[key][0])
        return hashlib.sha256(re.sub(rb'\s+', b' ', self.data[start:end])).hexdigest()[:16]

    def token_digest(self, key):
        """Digest of one function's preprocessed definition as tokens. Preprocessors differ in the spaces and
        line markers they leave around an expanded macro, and in nothing else the definition is made of."""
        start, end = self._span(self.functions[key][0])
        text = re.sub(rb'^#[^\n]*$', b'', self.data[start:end], flags=re.M)
        return hashlib.sha256(b' '.join(_TOKEN.findall(text))).hexdigest()[:16]

    def attested(self, key, digests):
        """Whether the evidence list was derived from this definition: by its tokens, or by its text for
        entries from before tokens were recorded."""
        return self.token_digest(key) in digests or self.digest(key) in digests

    # -- operand trees for site-level verification (fma_sites.py) --
    KIND = {'left+': 'madd', 'right+': 'madd', 'assign+': 'madd', 'left-': 'msub',
            'right-': 'nmsub', 'assign-': 'nmsub'}
    NEGATED = {'madd': 'nmadd', 'nmadd': 'madd', 'msub': 'nmsub', 'nmsub': 'msub'}

    def _literal(self, node):
        text = ''.join(t.spelling for t in node.get_tokens())
        try:
            return float(text.rstrip('fFlL')) if node.kind == clang().CursorKind.FLOATING_LITERAL \
                else float(int(text.rstrip('uUlL'), 0))
        except ValueError:
            return None

    def _manual(self, node):
        """(kind, double, a, b, c nodes) for an explicit fmaf/fma call."""
        ci = clang()
        if node.kind != ci.CursorKind.CALL_EXPR or node.spelling not in ('fmaf', 'fma'):
            return None
        args = [self._strip(a) for a in node.get_arguments()]
        if len(args) != 3:
            return None
        a, b, c = args
        kind = 'madd'
        if self._unary_minus(c) is not None:
            kind, c = 'msub', self._unary_minus(c)
        elif self._unary_minus(a) is not None:
            kind, a = 'nmsub', self._unary_minus(a)
        return kind, node.spelling == 'fma', a, b, c

    def _unary_minus(self, node):
        ci = clang()
        node = self._strip(node)
        if node.kind == ci.CursorKind.UNARY_OPERATOR:
            tokens = list(node.get_tokens())
            if tokens and tokens[0].spelling == '-':
                return self._strip(next(node.get_children()))
        return None

    SAFE = None

    def _guest_safe(self, type_, before=None):
        """Host offsets equal guest offsets: no pointer, long or bitfield up to `before` bits."""
        ci = clang()
        if Unit.SAFE is None:
            k = ci.TypeKind
            Unit.SAFE = {k.FLOAT, k.DOUBLE, k.INT, k.UINT, k.SHORT, k.USHORT, k.CHAR_S, k.CHAR_U,
                         k.SCHAR, k.UCHAR, k.BOOL, k.ENUM, k.LONGLONG, k.ULONGLONG}
        type_ = type_.get_canonical()
        if type_.kind in Unit.SAFE:
            return True
        if type_.kind == ci.TypeKind.CONSTANTARRAY:
            return self._guest_safe(type_.element_type)
        if type_.kind != ci.TypeKind.RECORD:
            return False
        for field in type_.get_fields():
            offset = type_.get_offset(field.spelling)
            if before is not None and offset >= before:
                continue
            if field.is_bitfield() or not self._guest_safe(field.type):
                return False
        return True

    def _global(self, node):
        """A named variable with static storage: the original addresses it from a base register.

        Automatic locals live in registers or stack slots, so their fields are not
        guest-offset loads.
        """
        ci = clang()
        node = self._strip(node)
        if node.kind != ci.CursorKind.DECL_REF_EXPR or node.referenced is None:
            return False
        declaration = node.referenced
        return declaration.kind == ci.CursorKind.VAR_DECL and (
            declaration.semantic_parent.kind != ci.CursorKind.FUNCTION_DECL
            or declaration.storage_class == ci.StorageClass.STATIC)

    def _offset(self, node):
        """Guest byte offset of a field or constant-index element from its base pointer."""
        ci = clang()
        node = self._strip(node)
        if node.kind == ci.CursorKind.MEMBER_REF_EXPR:
            field = node.referenced
            if field is None or field.kind != ci.CursorKind.FIELD_DECL:
                return None
            record = field.semantic_parent.type
            bits = record.get_canonical().get_offset(field.spelling)
            if bits < 0 or not self._guest_safe(record, bits):
                return None
            base = list(node.get_children())
            # Only this member's own operator matters: `p->a.b` is `.` on `p->a`.
            if not base or base[0].type.get_canonical().kind == ci.TypeKind.POINTER:
                shift = self._pointer_shift(base[0]) if base else 0
                return None if shift is None else shift + bits // 8
            inner = self._offset(base[0])
            if inner is None and self._global(base[0]):
                inner = 0
            return None if inner is None else inner + bits // 8
        if node.kind == ci.CursorKind.ARRAY_SUBSCRIPT_EXPR:
            base, index = list(node.get_children())
            index = self._strip(index)
            if index.kind != ci.CursorKind.INTEGER_LITERAL or not self._guest_safe(node.type):
                return None
            size = node.type.get_size()
            value = self._literal(index)
            if size <= 0 or value is None:
                return None
            stripped = self._strip(base)
            if stripped.kind in (ci.CursorKind.MEMBER_REF_EXPR, ci.CursorKind.ARRAY_SUBSCRIPT_EXPR):
                inner = self._offset(stripped)
                if inner is None:
                    return None
            else:
                inner = 0
            return inner + int(value) * size
        return None

    def _pointer_shift(self, node):
        """Guest offset a pointer adds to its base: nonzero only for an inlined
        helper's parameter bound to a caller field address (`&coll->ecb.top`)."""
        ci = clang()
        node = self._strip(node)
        if node.kind == ci.CursorKind.DECL_REF_EXPR and node.referenced is not None:
            return self._rebase.get(node.referenced.hash, 0)
        return 0

    def _argument_shift(self, node):
        """The guest offset an inlined helper's pointer argument binds, or None."""
        ci = clang()
        node = self._strip(node)
        if node.kind == ci.CursorKind.UNARY_OPERATOR:
            tokens = list(node.get_tokens())
            if tokens and tokens[0].spelling == '&':
                return self._offset(next(node.get_children()))
            return None
        if node.kind == ci.CursorKind.DECL_REF_EXPR:
            return self._pointer_shift(node)
        return None

    def tree(self, node, sites):
        """Symbolic operand tree; `sites` maps site spans to their contraction."""
        ci = clang()
        node = self._strip(node)
        span = self._span(node)
        if span in sites:
            _, product, addend, form, _ = sites[span]
            a, b = product.get_children()
            return ('fused', self.KIND[form], self.tree(a, sites), self.tree(b, sites), self.tree(addend, sites))
        manual = self._manual(node)
        if manual:
            kind, _, a, b, c = manual
            return ('fused', kind, self.tree(a, sites), self.tree(b, sites), self.tree(c, sites))
        negated = self._unary_minus(node)
        if negated is not None:
            inner = self.tree(negated, sites)
            if inner[0] == 'fused':
                return ('fused', self.NEGATED[inner[1]], *inner[2:])
            if inner[0] == 'const':
                return ('const', -inner[1])
            return ('neg', inner)
        if node.kind in (ci.CursorKind.FLOATING_LITERAL, ci.CursorKind.INTEGER_LITERAL):
            value = self._literal(node)
            return ('const', value) if value is not None else ('?', 'literal')
        if node.kind == ci.CursorKind.CSTYLE_CAST_EXPR:
            child = list(node.get_children())[-1]
            inner = self._strip(child)
            if inner.kind in (ci.CursorKind.FLOATING_LITERAL, ci.CursorKind.INTEGER_LITERAL) or self._floating(inner):
                return self.tree(inner, sites)
            return ('?', 'conversion')
        if node.kind == ci.CursorKind.BINARY_OPERATOR and self._floating(node):
            op = {'*': 'mul', '+': 'add', '-': 'sub', '/': 'div'}.get(self._operator(node))
            if op:
                left, right = node.get_children()
                left, right = self.tree(left, sites), self.tree(right, sites)
                if left[0] == right[0] == 'const' and not (op == 'div' and right[1] == 0):
                    # MWCC folds constant arithmetic (M_PI / 2) into one
                    # literal-pool constant, rounded to the expression's type.
                    value = {'mul': operator.mul, 'add': operator.add,
                             'sub': operator.sub, 'div': operator.truediv}[op](left[1], right[1])
                    if node.type.get_canonical().kind == ci.TypeKind.FLOAT:
                        value = struct.unpack('<f', struct.pack('<f', value))[0]
                    return ('const', value)
                return (op, left, right)
        if not self._floating(node) and node.kind not in (ci.CursorKind.FLOATING_LITERAL,):
            return ('?', 'integer')
        if node.kind in (ci.CursorKind.MEMBER_REF_EXPR, ci.CursorKind.ARRAY_SUBSCRIPT_EXPR):
            offset = self._offset(node)
            if offset is not None:
                return ('mem', offset)
        return ('?', 'value')

    def site_list(self, key, chosen, helpers, used=None, depth=0):
        """Verification sites of one function, with inlined helpers' sites per call."""
        ci = clang()
        cursor, sites, _ = self.functions[key]
        spans, index = {}, {}
        if key in chosen:
            skipped = self.skip.get(key, ())
            spans = {self._span(s[0]): s for i, s in enumerate(sites) if i not in skipped}
            index = {self._span(s[0]): i for i, s in enumerate(sites)}
        out = []

        def visit(node, negated=False):
            target = self._unary_minus(node) if not negated else None
            inner = self._strip(node)
            span = self._span(inner)
            if span in spans or self._manual(inner):
                full = self.tree(inner, spans)
                kind = self.NEGATED[full[1]] if negated else full[1]
                if span in spans:
                    site = spans[span]
                    double = site[4]
                    alternative = None
                    if site[3] in ('left+', 'left-') and self._product(site[2]) is not None:
                        q = self._product(site[2])
                        qa, qb = q.get_children()
                        p_tree = self.tree(site[1], spans)
                        alt_kind = 'madd' if site[3] == 'left+' else 'nmsub'
                        alt_kind = self.NEGATED[alt_kind] if negated else alt_kind
                        alternative = (alt_kind, self.tree(qa, spans), self.tree(qb, spans), p_tree)
                else:
                    double = self._manual(inner)[1]
                    alternative = None
                out.append(dict(kind=kind, double=double, rule=full[2:], owner=key,
                                rule_site=span in spans, index=index.get(span),
                                text=re.sub(r'\s+', ' ', self.data[span[0]:span[1]].decode('utf-8', 'replace')),
                                alternative=alternative and alternative[1:],
                                alternative_kind=alternative and alternative[0]))
                for child in inner.get_children():
                    visit(child)
                return
            if target is not None and (self._span(target) in spans or self._manual(target)):
                visit(target, True)
                return
            if inner.kind == ci.CursorKind.CALL_EXPR and inner.spelling in helpers and depth < 8:
                if used is not None:
                    used.add(helpers[inner.spelling])
                # The original reads the helper's pointed-to fields at the
                # caller's offsets once it is inlined.
                helper = self.functions[helpers[inner.spelling]][0]
                rebase = {}
                for param, argument in zip(helper.get_arguments(), inner.get_arguments()):
                    if param.type.get_canonical().kind == ci.TypeKind.POINTER:
                        rebase[param.hash] = self._argument_shift(argument)
                saved, self._rebase = self._rebase, rebase
                try:
                    out.extend(self.site_list(helpers[inner.spelling], chosen, helpers, used, depth + 1))
                finally:
                    self._rebase = saved
            for child in inner.get_children():
                visit(child)
        for child in cursor.get_children():
            visit(child)
        return out

    # -- rewriting --
    def rewrite(self, keys):
        """Unit bytes with every site of the functions in `keys` contracted."""
        chosen = {}
        for key in keys:
            skipped = self.skip.get(key, ())
            for i, site in enumerate(self.functions.get(key, (None, ()))[1]):
                if i not in skipped:
                    chosen[self._span(site[0])] = site

        def contains(span):
            return any(s[0] >= span[0] and s[1] <= span[1] for s in chosen)

        def render(node):
            span = self._span(node)
            if span in chosen:
                _, product, addend, form, double = chosen[span]
                a, b = [render(c).decode() for c in product.get_children()]
                c = render(addend).decode()
                fma = 'fma' if double else 'fmaf'
                if form in ('left+', 'right+', 'assign+'):
                    expression = f'{fma}({a}, {b}, {c})'
                elif form == 'left-':
                    expression = f'{fma}({a}, {b}, -({c}))'
                else:  # right- and assign-: c - a*b
                    expression = f'{fma}(-({a}), {b}, {c})'
                return (f'{c} = {expression}' if form.startswith('assign') else expression).encode()
            out, cursor = [], span[0]
            for child in node.get_children():
                child_span = self._span(child)
                if child_span[0] < cursor or not contains(child_span):
                    continue
                out += [self.data[cursor:child_span[0]], render(child)]
                cursor = child_span[1]
            out.append(self.data[cursor:span[1]])
            return b''.join(out)

        result, cursor = [], 0
        for span, key in sorted((self._span(self.functions[k][0]), k) for k in keys
                                if k in self.functions and self.functions[k][1]):
            result += [self.data[cursor:span[0]], render(self.functions[key][0])]
            cursor = span[1]
        result.append(self.data[cursor:])
        return b''.join(result)


def load(path=LIST):
    """Listed functions; none while deriving (BTT_NO_FMA_CONTRACTION) or before a list exists."""
    if os.environ.get('BTT_NO_FMA_CONTRACTION') or not Path(path).is_file():
        return set()
    data = json.loads(Path(path).read_text())
    if data.get('schema') != 'btt.fma-contraction.v1':
        raise ValueError('unexpected FMA contraction list schema')
    return {tuple(entry.rsplit(':', 1)): set(data['digests'][entry]) for entry in data['functions']}


def load_unfused(path=LIST):
    """Per listed function, the indices of its sites MWCC left unfused."""
    if os.environ.get('BTT_NO_FMA_CONTRACTION') or not Path(path).is_file():
        return {}
    data = json.loads(Path(path).read_text())
    return {tuple(entry.rsplit(':', 1)): set(sites) for entry, sites in data.get('unfused', {}).items()}


def _contract(out, source, data, keys, unit=None, unfused=None):
    """Write the contracted copy of one preprocessed source if it defines listed functions."""
    names = {name for _, name in keys}
    if not any(re.search(rb'\b' + re.escape(n.encode()) + rb'\s*\(', data) for n in names):
        return None
    unit = unit or Unit(data, Path(source).name + '.i')
    unit.skip = load_unfused() if unfused is None else unfused
    wanted = [k for k in unit.functions if k in keys and unit.functions[k][1]]
    if not wanted:
        return None
    if isinstance(keys, dict):
        stale = [':'.join(k) for k in wanted if not unit.attested(k, keys[k])]
        if stale:
            raise RuntimeError(f'{source}: contraction evidence is stale for {stale}; '
                               'rerun `fma_contraction.py derive` and the numeric audit')
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / (Path(source).stem + '.i')
    target.write_bytes(unit.rewrite(wanted))
    return str(target)


def _list_identity():
    """Identity of the contraction rule and its evidence list."""
    from iteration_cache import digest
    parts = [digest(Path(__file__))]
    if not os.environ.get('BTT_NO_FMA_CONTRACTION') and Path(LIST).is_file():
        parts.append(digest(LIST))
    return parts


def _contract_cached(out, source, data, keys, cache_root):
    """`_contract` with its verdict and rewritten copy cached by preprocessed content.

    The preprocessed text with the build directory and checkout root replaced
    by tokens identifies the unit, so the verdict is shared across build
    directories and survives a checkout move. The stale-evidence check in
    `_contract` depends only on that text and the list, so a hit needs no
    re-parse.
    """
    import iteration_cache
    normalized = iteration_cache.normalize_text(data.decode('utf-8', 'surrogateescape'), out.parent)
    identity = iteration_cache.key([normalized, _list_identity()])
    entry = Path(cache_root) / 'contraction' / identity
    target = out / (Path(source).stem + '.i')
    try:
        manifest = json.loads((entry / 'manifest.json').read_text())
        if manifest['identity'] == identity:
            iteration_cache.touch(entry)
            if not manifest['rewritten']:
                return None
            rewritten = (entry / 'unit.i').read_text(encoding='utf-8', errors='surrogateescape')
            if hashlib.sha256(rewritten.encode('utf-8', 'surrogateescape')).hexdigest() == manifest['sha256']:
                out.mkdir(parents=True, exist_ok=True)
                target.write_bytes(iteration_cache.denormalize_text(rewritten, out.parent)
                                   .encode('utf-8', 'surrogateescape'))
                return str(target)
    except (OSError, ValueError, KeyError):
        pass
    result = _contract(out, source, data, keys)
    entry.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=entry.parent) as tmp:
        stage = Path(tmp) / 'entry'
        stage.mkdir()
        record = dict(identity=identity, rewritten=result is not None, source=str(source))
        if result:
            copy = iteration_cache.normalize_text(
                Path(result).read_text(encoding='utf-8', errors='surrogateescape'), out.parent)
            (stage / 'unit.i').write_text(copy, encoding='utf-8', errors='surrogateescape')
            record['sha256'] = hashlib.sha256(copy.encode('utf-8', 'surrogateescape')).hexdigest()
        (stage / 'manifest.json').write_text(json.dumps(record))
        iteration_cache.publish(entry, stage)
    return result


def prepare(command, out, keys=None, cache_root=None):
    """The command, compiling contracted `.i` copies of sources with listed functions.

    Verdicts for the listed functions are cached under `cache_root` (default:
    the iteration cache) unless explicit `keys` are supplied.
    """
    cacheable = keys is None
    keys = load() if keys is None else keys
    if cache_root is None and cacheable:
        from iteration_cache import CACHE_ROOT
        cache_root = CACHE_ROOT
    result = list(command)
    for source in _sources(command):
        data = preprocessed(command, source)
        if cacheable:
            target = _contract_cached(Path(out) / 'contracted', source, data, keys, cache_root)
        else:
            target = _contract(Path(out) / 'contracted', source, data, keys)
        if target:
            result[result.index(source)] = target
    return result


def prepare_all(commands, out, jobs=None):
    """`prepare` for many commands in worker processes; libclang parses serialize badly in threads."""
    from concurrent.futures import ProcessPoolExecutor
    from functools import partial
    jobs = jobs or os.cpu_count() or 1
    with ProcessPoolExecutor(min(jobs, max(1, len(commands)))) as pool:
        return list(pool.map(partial(prepare, out=out), commands))


# ---- derivation ---------------------------------------------------------------

def derive(build_dir, jobs=8, rounds=12, accept_ambiguous=False):
    """Contraction sites every build verifies, attributed per site to their definition.

    Each round rewrites the chosen definitions and pairs every rewritten site, in
    every examined original function that contains it (inlined helpers included),
    with a distinct original fused instruction by operand data flow (fma_sites).
    A definition owning an unmatched, contradicted or (unless `accept_ambiguous`)
    ambiguous site is dropped; definitions no examined function contains are
    dropped as unverifiable. A final numeric audit reports which functions now
    match their original fused counts completely.
    """
    import tempfile
    from collections import Counter, defaultdict
    from concurrent.futures import ThreadPoolExecutor
    import fma_sites
    import numeric_audit
    os.environ['BTT_NO_FMA_CONTRACTION'] = '1'
    with tempfile.TemporaryDirectory(prefix='btt-contraction-') as temp:
        groups = numeric_audit.groups(build_dir, temp)
        work = [(label, i, command, source) for label, commands in groups.items()
                for i, command in enumerate(commands) for source in _sources(command)]
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            texts = list(pool.map(lambda w: preprocessed(w[2], w[3]), work))
        units = {(label, i, source): Unit(data, Path(source).name + '.i')
                 for (label, i, command, source), data in zip(work, texts)}
        candidates, problems = set(), {}
        for unit in units.values():
            for key, (_, sites, issues) in unit.functions.items():
                if sites:
                    candidates.add(key)
                if issues:
                    problems.setdefault(':'.join(key), sorted(set(issues)))
        chosen = {k for k in candidates if k[0].startswith(('src/', 'libs/'))}
        reasons = {k: 'native code: no original object to verify against' for k in candidates - chosen}
        # sdk_math.py's C alternatives stand in for paired-single assembly, which
        # MWCC's C contraction never touched; their numerics are allowlisted there.
        for k in [k for k in chosen if k[0].startswith('libs/dolphin/src/dolphin/mtx/')]:
            chosen.discard(k)
            reasons[k] = 'SDK C alternative for paired-single assembly: contraction rule does not apply'
        rule_check, contradictions = Counter(), []
        # A definition's own site that no original fused instruction fits at all is left
        # unfused rather than rejecting the definition; every remaining site still pairs
        # with a distinct instruction, and the final audit checks the counts. A site that
        # fits an instruction another site claimed still rejects: the trace cannot tell
        # base pointers apart, so which of the two MWCC fused is unknown.
        skip = defaultdict(set)
        site_counts = {}
        for unit in units.values():
            unit.skip = skip
            for key, (_, sites, _) in unit.functions.items():
                site_counts[key] = len(sites)
        for round_ in range(rounds):
            evidence, owners_seen, drop, grew = {}, set(), set(), False
            for unit in units.values():
                for key in unit.functions:
                    name = _original(key[1])
                    obj = numeric_audit.object_for(key[0])
                    if obj is None or name not in fma_sites.load(obj)[0]:
                        continue
                    symbols = fma_sites.load(obj)[0]
                    helpers = {k[1]: k for k in unit.functions
                               if k[1] not in symbols and k[0].startswith(('src/', 'libs/'))
                               and (not k[0].endswith('.c') or numeric_audit.object_for(k[0]) == obj)}
                    sites = unit.site_list(key, chosen, helpers)
                    if not any(s['rule_site'] for s in sites):
                        continue
                    statuses, detail = fma_sites.verify(obj, name, sites)
                    accepted = {'verified', 'ambiguous'} if accept_ambiguous else {'verified'}
                    for site, status, fitting in zip(sites, statuses, detail['fitting']):
                        if not site['rule_site']:
                            continue
                        if round_ == 0:
                            rule_check['sites'] += 1
                            rule_check[status] += 1
                            if site['alternative'] is not None:
                                rule_check['two_product'] += 1
                                rule_check['two_product_' + status] += 1
                            if status == 'contradicted':
                                contradictions.append(dict(function=':'.join((key[0], name)),
                                                           owner=':'.join(site['owner']),
                                                           rule=repr((site['kind'], site['rule'])),
                                                           alternative=repr((site['alternative_kind'],
                                                                             site['alternative']))))
                        owners_seen.add(site['owner'])
                        if (status == 'unmatched' and not fitting and site['owner'] == key
                                and site['index'] is not None):
                            if site['index'] not in skip[key]:
                                skip[key].add(site['index'])
                                grew = True
                        elif status not in accepted:
                            drop.add(site['owner'])
                            reasons[site['owner']] = f'{status} site in {name}'
                    detail.pop('fitting')
                    detail['rule_inferred_sites'] = sorted({s['text'] for s, st in zip(sites, statuses)
                                                            if s['rule_site'] and st == 'ambiguous'})
                    detail['verified_sites'] = sum(1 for st in statuses if st == 'verified')
                    worst = detail if (key[0], name) not in evidence else max(
                        evidence[(key[0], name)], detail,
                        key=lambda d: (d['unmatched'] + d['contradicted'], d['ambiguous']))
                    evidence[(key[0], name)] = worst
            for key in chosen - owners_seen:
                drop.add(key)
                reasons[key] = 'not examined: no original symbol or caller to verify against'
            for key in chosen:
                if skip.get(key) and len(skip[key]) >= site_counts[key]:
                    drop.add(key)
                    reasons[key] = 'every site unmatched'
            drop &= chosen
            print(f'round {round_}: chosen {len(chosen)}, drop {len(drop)}, '
                  f'unfused {sum(len(v) for k, v in skip.items() if k in chosen)}', file=sys.stderr)
            if not drop and not grew:
                break
            chosen -= drop
            for key in drop:
                skip.pop(key, None)
        for key in chosen:
            reasons.pop(key, None)
        # Count completeness per examined function under the accepted contraction.
        rewritten = {}
        for label, commands in groups.items():
            rewritten[label] = []
            for i, command in enumerate(commands):
                result = list(command)
                for source in _sources(command):
                    unit = units[(label, i, source)]
                    target = _contract(Path(temp) / 'r' / label / str(i), source, unit.data, chosen, unit, skip)
                    if target:
                        result[result.index(source)] = target
                rewritten[label].append(result)
        findings, _ = numeric_audit.audit(rewritten, jobs)
        incomplete = {(f['origin'], f['function']) for f in findings
                      if {'fused', 'fused_double'} & set(f['original_vs_native'])}
        for key, detail in evidence.items():
            failing = detail['unmatched'] + detail['contradicted'] + (0 if accept_ambiguous else detail['ambiguous'])
            detail['status'] = ('rejected-sites' if failing else
                                'partial' if key in incomplete else
                                'rule-inferred' if detail['ambiguous'] else 'verified')
        digests = defaultdict(set)
        for unit in units.values():
            for key in unit.functions:
                if key in chosen:
                    digests[key].add(unit.token_digest(key))
        unfused = {key: sorted(skip[key]) for key in chosen if skip.get(key)}
        return candidates, chosen, evidence, reasons, problems, digests, rule_check, contradictions, unfused


def _original(name):
    for prefix in ('native_lb_', 'native_msl_'):
        if name.startswith(prefix):
            return name[len(prefix):]
    return name


def _feeds(unit, key, bad):
    """True when `key` is called by a mismatched function defined in the same unit."""
    for other, (cursor, _, _) in unit.functions.items():
        if (other[0], _original(other[1])) in bad and other != key:
            if any(t.spelling == key[1] for t in cursor.get_tokens()):
                return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['derive'])
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=LIST)
    parser.add_argument('--accept-ambiguous', action='store_true',
                        help='also rewrite two-product sites both contractions fit (evidence class rule-inferred)')
    parser.add_argument('--extend', action='store_true',
                        help="add this host's digests to the list, which must otherwise come out the same: "
                             'for a compiler or system headers the list has not met')
    args = parser.parse_args()
    candidates, chosen, evidence, reasons, problems, digests, rule_check, contradictions, unfused = derive(
        args.build_dir, accept_ambiguous=args.accept_ambiguous)
    if args.extend:
        held = json.loads(args.output.read_text())
        ours = dict(functions=sorted(':'.join(k) for k in chosen),
                    unfused={':'.join(k): v for k, v in sorted(unfused.items())})
        for name, value in ours.items():
            if held[name] != value:
                changed = (sorted(set(value) ^ set(held[name])) or
                           [k for k in value if value[k] != held[name][k]])
                raise SystemExit(f'this host derives other {name}: {changed}')
        for k in chosen:
            name = ':'.join(k)
            held['digests'][name] = sorted(digests[k].union(held['digests'][name]))
        args.output.write_text(json.dumps(held, indent=1) + '\n')
        print(json.dumps(dict(chosen=len(chosen), extended=True)))
        return
    # Native helper sources are named by absolute path; tokenize the checkout so
    # the committed list does not change with the host it was derived on.
    from iteration_cache import normalize_text
    args.output.write_text(json.dumps(dict(
        schema='btt.fma-contraction.v1',
        description='Definitions whose MWCC contraction sites (fma_contraction.py) each pair with a distinct '
                    'original fused instruction by operand data flow (fma_sites.py) in every examined function '
                    'that contains them, in every build. evidence status: verified (all fused instructions '
                    'accounted), partial (remaining unpatched debt), rule-inferred (accepted ambiguous '
                    'two-product sites), rejected-sites. `unfused` lists, per definition, the indices of '
                    'its own sites that pair with no original instruction and stay unfused. Generated by '
                    '`fma_contraction.py derive`; numeric_audit.py checks the counts on every gate.',
        accept_ambiguous=args.accept_ambiguous,
        rule_check=dict(sorted(rule_check.items())),
        rule_contradictions=contradictions,
        functions=sorted(':'.join(k) for k in chosen),
        digests={':'.join(k): sorted(digests[k]) for k in sorted(chosen)},
        unfused={':'.join(k): v for k, v in sorted(unfused.items())},
        evidence={':'.join(k): v for k, v in sorted(evidence.items())},
        rejected={normalize_text(':'.join(k)): reasons.get(k, 'rejected') for k in sorted(candidates - chosen)},
        unrewritable_sites=problems), indent=1) + '\n')
    print(json.dumps(dict(candidates=len(candidates), chosen=len(chosen),
                          rejected=len(candidates - chosen))))


if __name__ == '__main__':
    main()
