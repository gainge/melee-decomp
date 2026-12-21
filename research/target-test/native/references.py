#!/usr/bin/env python3
"""Route-time references: the standard a pairing's route is judged against.

The learned search is measured in branch ticks to a first completion; the
goal is routes as fast as the best human and tool-assisted runs, measured on
the in-game timer. This module keeps, per pairing (fighter on course), the
times a route can be compared with and the provenance of each:

- **registered**: every qualified full-run case (coverage/ratchet-floors.json)
  with its timer at completion (`expected_centiseconds`), by kind: `human`
  (a recording the user played: its DTM comes from `local/css-dtm/`),
  `native` (a search route from a clean start, captured and matched through
  completion: its DTM was generated from `local/routes/`) and `human-derived`
  (a native route whose origin chain leads to a human recording, so human
  inputs are its prefix: trims and continuations of a recording). All are
  verified on Dolphin; only `human` and `native` set a pairing's `human` and
  `native` times.
- **external**: records and tool-assisted times, never derived here. They
  come from the user's snapshot sheets in `research/target-test/resources/`
  (`import-csv`: fighters by row, courses by column; a cell may hold a time,
  a partial result such as "9 targets", or "-" for a mismatch pairing not
  yet shown completable) or are entered by hand, each with its source.
  IBG runs have their own captured starts, but their times are as valid as
  standard ones, so both modes are judged against the same references: the
  fastest of every entry of the requested kind, glitch or not. `glitch` on an
  external entry and the `_ibg` registered times record how a time was set,
  not what it may be compared with. The sheets do not identify which mechanic
  produced an unflagged time.

`build` rebuilds the registered part from the floors and keeps the external
entries; `report` joins ledger rows (their runs' `best_centiseconds`) to the
references and prints each arm's route time per pairing as a ratio to the
standard: the fastest human recording, or an external record when `--standard`
names one. A ratio is a prediction about a native route until its capture
matches, like the route itself.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import median

from dtm_intake import ROOT, require

SCHEMA = 'btt.route-references.v1'
REFERENCES = Path(__file__).resolve().parent / 'puzzles' / 'route-references-v1.json'
FLOORS = ROOT / 'research/target-test/native/coverage/ratchet-floors.json'
HUMAN_RECORDINGS = 'research/target-test/local/css-dtm/'
STANDARDS = ('human', 'rta', 'tas')


def pairing_name(fighter_kind, stage):
    import definitions as D
    fighter = next(k for k, f in D.FIGHTERS.items() if f.kind == fighter_kind)
    course = next(k for k, c in D.COURSES.items() if c.stage == stage)
    return f"{fighter}-on-{course.removesuffix('-targets')}"


def recording_source(case, root=ROOT):
    """(source path of the case's DTM, the route folder it was generated from
    or None): a human recording's DTM comes from `local/css-dtm/`, a native
    route's from `local/routes/<name>/`."""
    provenance = next((a for a in case['origin']['artifacts'] if a.get('role') == 'provenance'), None)
    source = json.loads((root / provenance['path']).read_text()).get('source_path', '') if provenance else ''
    source = source.replace('\\', '/')
    marker = '/local/routes/'
    folder = root / 'research/target-test/local/routes' / source.split(marker, 1)[1].split('/', 1)[0] \
        if marker in source else None
    return source, folder


def registered_cases(rows, root=ROOT):
    """The floors' completed full runs with a timer, as reference entries.
    A native route is `human-derived` when its origin chain (route.json's
    origin case, that case's route's origin, ...) reaches a human recording."""
    found, origins = {}, {}
    for row in rows:
        if row['endpoint']['kind'] != 'terminal':
            continue
        case = json.loads((root / row['case_file']).read_text())
        if case.get('expected_centiseconds') is None:
            continue
        source, folder = recording_source(case, root)
        route = folder / 'route.json' if folder else None
        origins[row['id']] = json.loads(route.read_text()).get('origin') if route and route.is_file() else None
        setup = case['origin']['setup']
        found[row['id']] = {'pairing': pairing_name(setup['fighter'], setup['stage']), 'case': row['id'],
                            'kind': 'human' if HUMAN_RECORDINGS in source else 'native',
                            'centiseconds': case['expected_centiseconds'], 'tick': row['endpoint']['tick']}
        if case['origin']['initialization'].get('ibg'):
            found[row['id']]['ibg'] = True
    for entry in found.values():
        origin, seen = origins.get(entry['case']), set()
        while origin in found and origin not in seen:
            seen.add(origin)
            if found[origin]['kind'] == 'human':
                entry['kind'] = 'human-derived'
                break
            origin = origins.get(origin)
    return list(found.values())


def build(floors=FLOORS, output=REFERENCES, root=ROOT):
    """The references file: registered entries from the floors, external
    entries carried over from the file as it stands."""
    prior = json.loads(output.read_text()) if Path(output).is_file() else {}
    require(not prior or prior.get('schema') == SCHEMA, f'{output} holds another schema')
    external = {p: v.get('external', []) for p, v in (prior.get('pairings') or {}).items()}
    pairings = {}
    for entry in registered_cases(json.loads(Path(floors).read_text())['cases'], root):
        pairing = pairings.setdefault(entry['pairing'], {'registered': [], 'external': []})
        pairing['registered'].append({k: v for k, v in entry.items() if k != 'pairing'})
    for name, entry in pairings.items():
        entry['registered'].sort(key=lambda r: r['centiseconds'])
        entry['external'] = external.pop(name, [])
        for kind in ('human', 'native'):
            runs = [r for r in entry['registered'] if r['kind'] == kind]
            entry[kind] = min((r['centiseconds'] for r in runs if not r.get('ibg')), default=None)
            ibg_times = [r['centiseconds'] for r in runs if r.get('ibg')]
            if ibg_times:
                entry[kind + '_ibg'] = min(ibg_times)
    for name, entries in external.items():       # pairings with external times but no registered case yet
        pairings[name] = {'registered': [], 'external': entries, 'human': None, 'native': None}
    value = {'schema': SCHEMA, 'floors': str(Path(floors).resolve().relative_to(root)) if Path(floors).resolve().is_relative_to(root) else str(floors),
             'unit': 'centiseconds of the in-game timer at completion',
             'pairings': dict(sorted(pairings.items()))}
    Path(output).write_text(json.dumps(value, indent=1) + '\n')
    return value


FIGHTER_SLUGS = {'dr. mario': 'dr-mario', 'doctor mario': 'dr-mario', 'c.falcon': 'captain-falcon',
                 'c. falcon': 'captain-falcon', 'captain falcon': 'captain-falcon', 'dk': 'donkey-kong',
                 'donkey kong': 'donkey-kong', 'popo': 'ice-climbers', 'ice climbers': 'ice-climbers',
                 'mr.g&w': 'game-and-watch', 'mr. game&watch': 'game-and-watch', 'young link': 'young-link',
                 'seak': 'sheik', 'm. wireframe': 'male-wireframe', 'f. wireframe': 'female-wireframe',
                 'giga bowser': 'giga-bowser'}


def slug(name):
    name = name.strip().lower()
    return FIGHTER_SLUGS.get(name, name.replace(' ', '-'))


def parse_cell(text):
    """A sheet cell: {'centiseconds'} for a time, {'targets'} for a partial
    run, {'status': 'not-shown-completable'} for "-", None when blank."""
    text = text.strip()
    if not text:
        return None
    if text == '-':
        return {'status': 'not-shown-completable'}
    if text.endswith('targets') or text.endswith('target'):
        return {'status': 'partial', 'targets': int(text.split()[0])}
    seconds = float(text)
    return {'centiseconds': round(seconds * 100)}


def import_csv(path, kind, references=REFERENCES, root=ROOT):
    """External entries of one kind from a snapshot sheet (fighters by row,
    courses by column), replacing the entries that came from the same sheet.
    Columns that are not a course are kept aside in the result, not
    imported: the RTA sheet's "Seak" column is the beta stage thought to have
    been Sheik's, one flat platform with three targets, out of scope."""
    import csv
    import definitions as D
    rows = list(csv.reader(Path(path).read_text().splitlines()))
    header = [slug(c) for c in rows[0][1:]]
    courses = {i: f'{c}-targets' for i, c in enumerate(header) if f'{c}-targets' in D.COURSES}
    skipped = [header[i] for i in range(len(header)) if i not in courses]
    value = json.loads(Path(references).read_text()) if Path(references).is_file() else {'schema': SCHEMA, 'pairings': {}}
    require(value.get('schema') == SCHEMA, f'{references} holds another schema')
    source = str(Path(path).resolve().relative_to(root)) if Path(path).resolve().is_relative_to(root) else str(path)
    pairings = value.setdefault('pairings', {})
    for pairing in pairings.values():
        pairing['external'] = [e for e in pairing.get('external', []) if e.get('source') != source]
    imported = 0
    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        fighter = slug(row[0])
        for i, course in courses.items():
            cell = parse_cell(row[i + 1]) if i + 1 < len(row) else None
            if cell is None:
                continue
            name = f"{fighter}-on-{course.removesuffix('-targets')}"
            pairing = pairings.setdefault(name, {'registered': [], 'external': [], 'human': None, 'native': None})
            pairing['external'].append({'kind': kind, 'source': source, **cell})
            imported += 1
    value['pairings'] = dict(sorted(pairings.items()))
    Path(references).write_text(json.dumps(value, indent=1) + '\n')
    return {'kind': kind, 'source': source, 'entries': imported, 'skipped_columns': skipped}


def standard_of(entry, standard):
    """The fastest recorded time of the requested standard, in either mode."""
    if standard == 'human':
        times = [entry.get('human'), entry.get('human_ibg')]
    else:
        times = [e.get('centiseconds') for e in entry.get('external', []) if e.get('kind') == standard]
    return min((t for t in times if t), default=None)


def search_report(row, root=ROOT):
    """The search's time and boot mode, including reports from before ledger mode tracking."""
    run = Path(row['run'])
    report = run / 'report.json' if run.is_dir() else None
    if report is None or not report.is_file():
        report = root / run / 'report.json'
    return json.loads(report.read_text()) if report.is_file() else {}


def report(rows, references, suite, arms=None, standard='human', root=ROOT):
    """Per arm and pairing: completions, the median route time of the
    completed runs, and its ratio to the standard."""
    pairings = references['pairings']
    out = []
    for row in rows:
        if row.get('suite') != suite or (arms and row['arm'] not in arms):
            continue
        run = search_report(row, root)
        out.append(dict(row, ibg=run.get('ibg', row.get('ibg', False)), time=run.get('best_centiseconds')))
    arms = arms or sorted({r['arm'] for r in out})
    lines = []
    for arm in arms:
        for item, ibg in sorted({(r['item'], r['ibg']) for r in out if r['arm'] == arm}):
            group = [r for r in out if r['arm'] == arm and r['item'] == item and r['ibg'] == ibg]
            times = [r['time'] for r in group if r['completed'] and r['time'] is not None]
            reference = standard_of(pairings.get(item, {}), standard)
            best = min(times) if times else None
            lines.append({'arm': arm, 'item': item, 'runs': len(group), 'completed': sum(r['completed'] for r in group),
                          'timed': len(times), 'median_cs': round(median(times)) if times else None, 'best_cs': best,
                          'standard': standard, 'reference_cs': reference,
                          'median_ratio': round(median(times) / reference, 2) if times and reference else None,
                          'best_ratio': round(best / reference, 2) if best and reference else None,
                          **({'ibg': True} if ibg else {}),
                          'native_cs': pairings.get(item, {}).get('native_ibg' if ibg else 'native')})
    return lines


def print_lines(lines):
    head = ('arm', 'item', 'completed', 'median s', 'best s', 'standard s', 'median x', 'best x', 'captured s')
    fmt = lambda cs: f'{cs / 100:.2f}' if cs is not None else '-'
    rows = [(l['arm'], l['item'] + (' (IBG)' if l.get('ibg') else ''), f"{l['completed']}/{l['runs']}", fmt(l['median_cs']), fmt(l['best_cs']),
             fmt(l['reference_cs']), str(l['median_ratio'] or '-'), str(l['best_ratio'] or '-'), fmt(l['native_cs']))
            for l in lines]
    widths = [max(len(str(r[i])) for r in [head] + rows) for i in range(len(head))]
    for r in [head] + rows:
        print('  '.join(str(c).ljust(w) for c, w in zip(r, widths)).rstrip())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('build', help='rebuild the registered references from the ratchet floors')
    b.add_argument('--floors', type=Path, default=FLOORS)
    b.add_argument('--output', type=Path, default=REFERENCES)
    c = sub.add_parser('import-csv', help='external times from a snapshot sheet (fighters by row, courses by column)')
    c.add_argument('--csv', type=Path, required=True)
    c.add_argument('--kind', choices=STANDARDS[1:], required=True)
    c.add_argument('--references', type=Path, default=REFERENCES)
    r = sub.add_parser('report', help="an arm's route times per pairing against the standard")
    r.add_argument('--suite', required=True)
    r.add_argument('--arm', action='append', default=[])
    r.add_argument('--standard', choices=STANDARDS, default='human')
    r.add_argument('--references', type=Path, default=REFERENCES)
    r.add_argument('--ledger', type=Path)
    r.add_argument('--json', action='store_true')
    args = parser.parse_args()
    if args.command == 'build':
        value = build(args.floors, args.output)
        print(json.dumps({'pairings': len(value['pairings']),
                          'human': sum(p['human'] is not None for p in value['pairings'].values()),
                          'native': sum(p['native'] is not None for p in value['pairings'].values()),
                          'external': sum(len(p['external']) for p in value['pairings'].values())}))
    elif args.command == 'import-csv':
        print(json.dumps(import_csv(args.csv, args.kind, args.references)))
    else:
        import ledger as L
        references = json.loads(args.references.read_text())
        require(references.get('schema') == SCHEMA, f'{args.references} is not a references file')
        lines = report(L.load(args.ledger) if args.ledger else L.load(), references, args.suite, args.arm, args.standard)
        if args.json:
            for line in lines:
                print(json.dumps(line))
        else:
            print_lines(lines)


if __name__ == '__main__':
    main()
