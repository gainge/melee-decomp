#!/usr/bin/env python3
"""Convert every fighter archive's articles with the native generic converter.

No Dolphin capture is involved. Each Pl??.dat character archive's article
table (FighterData x48) is mapped to item kinds through the fighter's original
OnLoad registrations (it_8026B3F8(items[N], kind)); a kind read from the
fighter's special attributes is resolved from the archive. Each kind's item
unit is found through the it_3F2F.c logic table, its layout is derived as for
a registered article (build_projectile.generic_layout), and article-survey-test
runs the simulator's converter on it. Converting an article establishes its
data layout, not its gameplay support. Registered fighters' articles must all
convert; the rest are reported. Exits 0 with a skipped report when the
extracted assets are absent.
"""
import argparse
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'research/target-test/scripts'))
from inspect_fighter_data import Archive  # noqa: E402
from build_projectile import _item_kinds, generic_layout  # noqa: E402
from build_setup import _original_row  # noqa: E402
from definitions import FIGHTER_RUNTIME, FIGHTERS  # noqa: E402
from sdk_math import definition  # noqa: E402
from test_command_decode import kinds  # noqa: E402
import toolchain  # noqa: E402

REGISTRATION = re.compile(r'it_8026B3F8\(\s*(\w+)\[(\d+)\],\s*([^;]+?)\);')


@lru_cache(maxsize=None)
def _sources():
    return tuple((path, path.read_text()) for path in sorted((ROOT / 'src/melee/ft/kinds').rglob('*.c')))


def _body(name):
    for path, text in _sources():
        if re.search(rf'^\w[\w\s\*]*\b{name}\(', text, re.M):
            return definition(text, name)[0]
    return None


def registrations(kind):
    """(slot, kind expression, declarations) from the kind's OnLoad and the
    fighter helpers it calls, which some fighters delegate registration to."""
    ftdata = (ROOT / 'src/melee/ft/ftdata.c').read_text()
    pending = [_original_row(ftdata, 'HSD_GObjEvent ftData_OnLoad[Ft_Kind_Max] = {', kind)]
    seen, found = set(), []
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        body = _body(name)
        if body is None:
            continue
        found += [(int(slot), expression.strip(), body) for _, slot, expression in REGISTRATION.findall(body)]
        pending += [c for c in re.findall(r'\b(ft[A-Z]\w*)\(', body) if c not in seen]
    return found


@lru_cache(maxsize=None)
def _functions(text):
    """Top-level function bodies (name, body) of one unit, comments stripped."""
    text = re.sub(r'/\*.*?\*/|//[^\n]*', '', text, flags=re.S)
    for match in re.finditer(r'^[A-Za-z_][\w \t\*]*\b(\w+)\s*\([^;{]*\)\s*\{', text, re.M):
        depth = 0
        for end in range(match.end() - 1, len(text)):
            depth += text[end] == '{'
            depth -= text[end] == '}'
            if depth == 0:
                yield match[1], text[match.start():end + 1]
                break


def article_slot_reads(units):
    """Article-table slots fighter code reads other than through OnLoad's
    it_8026B3F8 registrations: {slot: [(function, typed_as_joint)]}. A slot read
    into an HSD_Joint variable holds a bare joint tree (FighterRuntime.joint_slots):
    Sheik's chain poses her arm from slots 4 and 5 (ftSk_SpecialS_80110610)."""
    reads = {}
    for unit in units:
        for name, body in _functions((ROOT / unit).read_text(errors='replace')):
            if 'x48_items' not in body:
                continue
            aliases = set(re.findall(r'(\w+)\s*=\s*[\w>.\-]*x48_items\s*;', body))
            sites = [(m[1], m[2], m[3]) for m in re.finditer(
                r'(?:(\w+)\s*=\s*)?(\w+(?:->x48_items)?)\[(\d+)\]', body)
                if m[2] in aliases or m[2].endswith('x48_items')]
            for target, _, slot in sites:
                line = body[:body.find(f'[{slot}]')].rsplit('\n', 1)[-1]
                if 'it_8026B3F8' in line:
                    continue
                joint = bool(target and re.search(rf'HSD_Joint\s*\**\s*{target}\b', body))
                reads.setdefault(int(slot), []).append((name, joint))
    return reads


def _offset(struct, member, headers):
    """Guest byte offset of member (a dotted field path or an array index) in
    struct, from libclang laid out for the GameCube's PowerPC target."""
    if member.isdigit():
        return 4 * int(member)
    import attribute_layout
    import fma_contraction
    ci = fma_contraction.clang()
    source = ''.join(f'#include <{h}>\n' for h in headers) + f'{struct} native_offset_probe;\n'
    pre = subprocess.run([toolchain.DEFAULT_CC, *attribute_layout.FLAGS, '-x', 'c', '-', '-E'], cwd=ROOT,
                         input=source.encode(), capture_output=True)
    if pre.returncode:
        return None
    tu = ci.Index.create().parse('offset.i', args=['-x', 'cpp-output', '-std=gnu11', '-Wno-everything',
                                                   '-target', 'powerpc-unknown-eabi'],
                                 unsaved_files=[('offset.i', pre.stdout.decode('utf-8', 'replace'))])
    probe = next((c for c in tu.cursor.get_children() if c.spelling == 'native_offset_probe'), None)
    if probe is None:
        return None
    type_, offset = probe.type.get_canonical(), 0
    for name in member.split('.'):
        bits = type_.get_offset(name)
        if bits < 0:
            return None
        offset += bits // 8
        type_ = next(f.type.get_canonical() for f in type_.get_fields() if f.spelling == name)
    return offset


def resolve_kind(expression, body, archive, root, kinds_by_name):
    """An item kind from an enumerator or a special-attribute field read."""
    if expression in kinds_by_name:
        return kinds_by_name[expression], None
    import attribute_layout
    field = re.fullmatch(r'(\w+)(?:->|\.)([\w.]+)|(\w+)\[(\d+)\]', expression)
    if not field:
        return None, f'unrecognized kind expression {expression}'
    variable, member = (field[1], field[2]) if field[1] else (field[3], field[4])
    # Declared with its initializer, or bare and assigned later (ftDr_Init_OnLoad).
    declared = re.search(rf'(\w+)\s*\*\s*{variable}\s*[=;]', body)
    if not declared:
        return None, f'undeclared kind source {variable}'
    struct = declared[1]
    headers = ['melee/ft/types.h']
    if struct not in ('s32', 'int', 'u32'):
        try:
            headers.append(attribute_layout.declaring_header(struct))
        except ValueError as error:
            return None, str(error)
    offset = _offset(struct, member, tuple(headers))
    if offset is None:
        return None, f'offset of {struct}.{member} did not compile'
    special = archive.pointer(root + 4)
    return archive.read(special + offset, 'I')[0], None


@lru_cache(maxsize=None)
def item_sources():
    """Item kind value -> item unit, from the it_3F2F.c logic table rows."""
    text = (ROOT / 'src/melee/it/it_3F2F.c').read_text()
    start = text.index('struct ItemLogicTable it_803F3100[')
    body = text[text.index('{', start) + 1:text.index('\n};', start)]
    rows, depth, current = [], 0, ''
    for char in body:
        if char == '{':
            depth += 1
        if depth:
            current += char
        if char == '}':
            depth -= 1
            if not depth:
                rows.append(current)
                current = ''
    units = {path: path.read_text() for path in sorted((ROOT / 'src/melee/it/kinds').glob('*.c'))}
    kinds = _item_kinds(ROOT)
    base = kinds['It_Kind_Kuriboh']
    result = {}
    for index, row in enumerate(rows):
        # A row can name only its state table (the PK Thunder trails).
        for name in re.findall(r'\b(it\w+)\b', row):
            owner = [p for p, t in units.items() if re.search(rf'^\w[\w\s\*]*\b{name}\s*[(\[]', t, re.M)]
            if owner:
                result[base + index] = owner[0]
                break
    return result


def survey(executable, asset_root):
    known = kinds()
    kinds_by_name = _item_kinds(ROOT)
    names_by_kind = {v: k for k, v in kinds_by_name.items()}
    units = item_sources()
    results = {}
    for path in sorted(Path(asset_root).glob('Pl??.dat')):
        archive = Archive(path.read_bytes())
        roots = [s for s in archive.info['public_symbols'] if s['name'] in known]
        if len(roots) != 1:
            continue
        name, root = roots[0]['name'], roots[0]['data_offset']
        kind, _ = known[name]
        table = archive.pointer(root + 0x48) if root + 0x48 in archive.relocations else None
        articles, lines = [], []
        for slot, expression, body in registrations(kind):
            entry = {'slot': slot, 'kind_expression': expression}
            articles.append(entry)
            item_kind, problem = resolve_kind(expression, body, archive, root, kinds_by_name)
            if problem:
                entry['error'] = problem
                continue
            entry['item_kind'] = names_by_kind.get(item_kind, item_kind)
            unit = units.get(item_kind)
            word = table + 4 * slot if table is not None else None
            if unit is None:
                entry['error'] = 'no item unit in the logic table'
            elif word is None or word not in archive.relocations:
                entry['error'] = 'article slot holds no relocated Article'
            if 'error' in entry:
                continue
            entry['item_source'] = str(unit.relative_to(ROOT))
            try:
                states, size, floats, _, (moves, host_size) = generic_layout(unit.read_text(), ROOT)
            except ValueError as error:
                entry['error'] = f'layout: {error}'
                continue
            entry['offset'] = archive.read(word, 'I')[0]
            model = entry['offset'] + 16
            joint = archive.pointer(model) if model in archive.relocations else None
            unrelocated = int(joint is not None and joint not in archive.relocations
                              and archive.read(joint, 'I')[0] == 0xffffffff)
            lines.append(' '.join(map(str, (entry['offset'], states, size, len(floats), *floats,
                                            host_size, len(moves), *(x for move in moves for x in move),
                                            unrelocated))))
        if lines:
            run = subprocess.run([str(executable), str(path), '32', str(archive.size)],
                                 input='\n'.join(lines) + '\n', capture_output=True, text=True, timeout=120)
            if run.returncode:
                raise RuntimeError(f'{path.name}: article survey driver failed: {run.stderr.strip()}')
            converted = {a['offset']: a for a in json.loads(run.stdout)['articles']}
            for entry in articles:
                if 'offset' in entry and 'error' not in entry:
                    entry['error'] = converted[entry['offset']]['error']
        results[path.name] = {'symbol': name, 'kind': kind, 'articles': articles}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, help='article-survey-test binary')
    parser.add_argument('--build-dir', type=Path, help='build directory containing article-survey-test')
    parser.add_argument('--asset-root', type=Path,
                        default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    executable = args.executable or (args.build_dir / 'article-survey-test' if args.build_dir else None)
    if not executable or not executable.is_file():
        parser.error('a built article-survey-test is required (--executable or --build-dir)')
    args.report.parent.mkdir(parents=True, exist_ok=True)
    if not args.asset_root.is_dir() or not any(args.asset_root.glob('Pl??.dat')):
        report = {'schema': 'btt.article-survey.v1', 'skipped': True,
                  'reason': f'no extracted fighter archives under {args.asset_root}'}
        args.report.write_text(json.dumps(report, indent=1) + '\n')
        print(json.dumps(report))
        return
    results = survey(executable, args.asset_root)
    articles = [(name, a) for name, r in results.items() for a in r['articles']]
    registered = {FIGHTERS[name].kind for name in FIGHTER_RUNTIME if name in FIGHTERS}
    failing_registered = sorted(f'{name}[{a["slot"]}]: {a["error"]}' for name, a in articles
                                if a.get('error') and results[name]['kind'] in registered)
    reasons = {}
    for _, a in articles:
        if a.get('error'):
            reasons[a['error']] = reasons.get(a['error'], 0) + 1
    summary = {
        'schema': 'btt.article-survey.v1', 'skipped': False,
        'archives': len(results), 'articles': len(articles),
        'converted': sum(1 for _, a in articles if 'error' in a and a['error'] is None),
        'failing_registered': failing_registered,
        'failure_reasons': dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
        'archives_detail': results,
    }
    args.report.write_text(json.dumps(summary, indent=1) + '\n')
    print(json.dumps({k: summary[k] for k in ('archives', 'articles', 'converted',
                                               'failing_registered', 'failure_reasons')}))
    if failing_registered:
        raise SystemExit('registered fighter article conversion failed: ' + '; '.join(failing_registered))


if __name__ == '__main__':
    main()
