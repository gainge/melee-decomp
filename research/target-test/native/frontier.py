#!/usr/bin/env python3
"""Order a fighter's motion states by where qualified references first need them.

Each qualified full-recording reference lists the action it occupies on every
scene tick. Against each recording's current native matched prefix, a state is
matched (every occupied tick lies inside the prefix), partial (entered inside
the prefix, occupied again after it), beyond_frontier (first occupied after the
prefix) or unreached. Rows are ordered by the earliest occupied tick after a
frontier, so the first row names the next slice the references require.

Retained calibrated-seed fixtures are reported in a separate field and never
change status or order. With --build-dir, each row also lists its motion-table
callbacks missing from that build and the original functions reachable from them
that the build lacks, and a fighter summary deduplicates those lists for bulk
porting. States disposed unreachable in coverage/state-reachability.json leave the
summaries, and a reference that reaches one is an error. Occupancy is not branch coverage: a matched state has matched observed
fields on its occupied ticks only. No captures are launched and no native code runs.
"""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess

from definitions import FIGHTERS
from fighter_inventory import COMMON_SOURCE, COMMON_TABLE, ROOT, digest, fighter_motion_states

LOCAL = ROOT / 'research/target-test/local'
# Qualified full-recording cases; bounded through-N cases share their recording.
CASES = {
    'pichu': (LOCAL/'phase3/pichu11-95-v5-case/case.json', LOCAL/'phase3/pichu21-90-v5-case/case.json'),
    'mario': (LOCAL/'phase5/mario12-50-v5-case/case.json',),
    'pikachu': (LOCAL/'phase5/pikachu18-67-v5-case/case.json',),
    'dr-mario': (LOCAL/'phase5/dr-mario20-23-v5-case/case.json',),
    'fox': (LOCAL/'phase5/fox11-18-v5-case/case.json',),
    'falco': (LOCAL/'phase5/falco14-40-v5-case/case.json',),
    'luigi': (LOCAL/'phase5/luigi19-26-v5-case/case.json',),
    'bowser': (LOCAL/'phase5/bowser15-33-v5-case/case.json',),
    'peach': (LOCAL/'phase5/peach17-75-v5-case/case.json',),
    'yoshi': (LOCAL/'phase5/yoshi14-10-v5-case/case.json',),
    'donkey-kong': (LOCAL/'phase5/donkey-kong11-08-v5-case/case.json',),
    'captain-falcon': (LOCAL/'phase5/captain-falcon13-63-v5-case/case.json',),
    'ganondorf': (LOCAL/'phase5/ganondorf6-15-v5-case/case.json',),
    'ness': (LOCAL/'phase5/ness25-00-v5-case/case.json',),
    'ice-climbers': (LOCAL/'phase5/ice-climbers20-30-v5-case/case.json',),
    'kirby': (LOCAL/'phase5/kirby17-70-v5-case/case.json',),
    'samus': (LOCAL/'phase5/samus19-20-v5-case/case.json',),
    'zelda': (LOCAL/'phase5/zelda28-72-v5-case/case.json',),
    'link': (LOCAL/'phase5/link17-33-v5-case/case.json',),
    'young-link': (LOCAL/'phase5/young-link10-40-v5-case/case.json',),
    'jigglypuff': (LOCAL/'phase5/jigglypuff9-38-v5-case/case.json',),
    'mewtwo': (LOCAL/'phase5/mewtwo22-92-v5-case/case.json',),
    'game-and-watch': (LOCAL/'phase5/game-and-watch5-46-v5-case/case.json',),
    'marth': (LOCAL/'phase5/marth15-65-v5-case/case.json',),
    'roy': (LOCAL/'phase5/roy10-83-v5-case/case.json',),
    'sheik': (LOCAL/'phase5/sheik9-25-v5-case/case.json',),
}
FLOORS = Path(__file__).resolve().parent / 'coverage/ratchet-floors.json'
NO_FRONTIER = 0
OBJECTS = ROOT / 'build/GALE01/obj'
OBJDUMP = ROOT / 'build/binutils/powerpc-eabi-objdump'
FIGHTER_DATA = 'src/melee/ft/ftdata.c'
COMMAND_SOURCE = 'src/melee/ft/ftaction.c'
COMMON_COMMAND_SOURCE = 'src/melee/lb/lbcommand.c'
REACHABILITY = Path(__file__).resolve().parent / 'coverage/state-reachability.json'
DECISION = 'excluded_by_decision'
MODULE_SCOPE = Path(__file__).resolve().parent / 'coverage/module-scope.json'
SLOTS = ('animation', 'input', 'physics', 'collision', 'camera')
SCOPE_CLASSES = ('in_scope', 'excluded_coupled', 'excluded')


def recording_key(case):
    """Bounded and full cases cut from one recording share origin and movie."""
    movie = next(a['sha256'] for a in case['artifacts'] if a['role'] == 'movie')
    return case['origin']['id'], movie


def occupancy(observations):
    """Per action: first tick, entries and contiguous [start, end] tick spans."""
    actions, previous, last_tick = {}, None, None
    for row in observations:
        tick, action = row['tick'], row['fields']['action']['value']
        if last_tick is not None and tick != last_tick + 1:
            raise ValueError(f'reference ticks are not contiguous at {tick}')
        entry = actions.setdefault(action, {'first_tick': tick, 'spans': [], 'entered_from': []})
        if action != previous:
            entry['spans'].append([tick, tick])
            entry['entered_from'].append(previous)
        else:
            entry['spans'][-1][1] = tick
        previous, last_tick = action, tick
    return actions


def classify(entry, frontier):
    if entry is None:
        return 'unreached', None, None
    after = [(max(start, frontier + 1), index) for index, (start, end) in enumerate(entry['spans'])
             if end > frontier]
    if not after:
        return 'matched', None, None
    tick, index = after[0]
    # The state's own transition is the slice only when it starts past the prefix;
    # a span crossing the frontier continues an already matched entry.
    source = entry['entered_from'][index] if entry['spans'][index][0] > frontier else None
    return ('partial' if entry['first_tick'] <= frontier else 'beyond_frontier'), tick, source


def worklist(states, recordings):
    names = {s['id']: s['name'] for s in states}
    rows = []
    for state in states:
        cases, pending = {}, []
        for recording in recordings:
            entry = recording['actions'].get(state['id'])
            status, next_tick, source = classify(entry, recording['frontier'])
            cases[recording['id']] = dict(
                status=status, frontier=recording['frontier'],
                first_tick=entry and entry['first_tick'],
                entries=len(entry['spans']) if entry else 0,
                occupied_ticks=sum(end - start + 1 for start, end in entry['spans']) if entry else 0,
                spans=entry['spans'] if entry else [],
                next_unmatched_tick=next_tick, entered_from=source,
                entered_from_name=names.get(source))
            if next_tick is not None:
                pending.append(next_tick)
        statuses = {c['status'] for c in cases.values()}
        overall = ('unreached' if statuses == {'unreached'} else
                   'matched' if statuses <= {'matched', 'unreached'} else
                   'beyond_frontier' if statuses <= {'beyond_frontier', 'unreached'} else 'partial')
        rows.append(dict(id=state['id'], name=state['name'], source=state['source'],
                         line=state['line'], callbacks=state['callbacks'], status=overall,
                         next_unmatched_tick=min(pending) if pending else None,
                         pending_cases=sum(1 for c in cases.values() if c['next_unmatched_tick'] is not None),
                         cases=cases))
    order = {'partial': 0, 'beyond_frontier': 0, 'matched': 1, 'unreached': 2}
    rows.sort(key=lambda r: (order[r['status']], r['next_unmatched_tick'] or 0,
                             -r['pending_cases'], r['id']))
    return rows


def floor_entries(path):
    """Ratchet floors (ratchet.py) keyed by full case id."""
    document = json.loads(path.read_text())
    # v2 adds a failure message and action to `stop`; the floor contract is unchanged.
    if document.get('schema') not in ('btt.ratchet-floors.v1', 'btt.ratchet-floors.v2'):
        raise ValueError(f'unsupported ratchet floor schema: {path}')
    result = {}
    for entry in document['cases']:
        if type(entry.get('floor')) is not int or entry['floor'] < 0 or entry['id'] in result:
            raise ValueError(f'invalid floor entry: {entry.get("id")}')
        result[entry['id']] = dict(floor=entry['floor'], case_sha256=entry.get('case_sha256'),
                                   stop=entry.get('stop'))
    return result


def comparison_evidence(path):
    report = json.loads(path.read_text())
    result = report['result']
    if result.get('schema') != 'btt.result.v1' or type(result.get('matched_prefix')) is not int:
        raise ValueError(f'not a native comparison result: {path}')
    case = json.loads(Path(report['case_file']).read_text())
    return recording_key(case), result['matched_prefix'], result['status']


def frontiers(cases, comparisons=(), floors=None, overrides=()):
    """Evidence order: explicit override, else best comparison or floor.

    Comparisons and floors may come from different builds; the larger matched
    prefix is used and every contributing source is recorded.
    """
    found = {key: [] for key in cases}
    by_id = {case['id']: key for key, case in cases.items()}
    for key, prefix, status, source in comparisons:
        if key not in found:
            raise ValueError(f'comparison does not belong to a listed recording: {source}')
        found[key].append(dict(source=source, matched_prefix=prefix, status=status))
    if floors is not None:
        path, entries = floors
        for name, entry in entries.items():
            key = by_id.get(name)
            if key is None:
                continue
            # A floor binds to one case file; an edited case needs a fresh floor.
            if entry['case_sha256'] not in (None, cases[key].get('sha256')):
                raise ValueError(f'ratchet floor {name} was recorded for a different case file')
            found[key].append(dict(source=str(path), matched_prefix=entry['floor'],
                                   status='ratchet_floor', stop=entry['stop']))
    unknown = {name for name, _ in overrides} - set(by_id)
    if unknown:
        raise ValueError(f'--frontier names no listed full case: {sorted(unknown)}')
    result = {}
    for key, case in cases.items():
        override = next((tick for name, tick in overrides if name == case['id']), None)
        if override is not None:
            result[key] = (override, [dict(source='--frontier', matched_prefix=override)])
        elif found[key]:
            result[key] = (max(e['matched_prefix'] for e in found[key]), found[key])
        else:
            result[key] = (NO_FRONTIER, [])
    return result


def load_reachability(states, definition, path=REACHABILITY):
    """State dispositions for this fighter, checked against tables and sources.

    Returns {state id: disposition record}. Common-table groups apply to every
    fighter; other groups apply when their table is this fighter's table.
    """
    document = json.loads(Path(path).read_text())
    if document.get('schema') != 'btt.state-reachability.v1':
        raise ValueError(f'unsupported state reachability schema: {path}')
    names = {(COMMON_TABLE if s['source'] == COMMON_SOURCE else definition.motion_table, s['id']): s['name']
             for s in states}
    known_tables = {COMMON_TABLE} | {f.motion_table for f in FIGHTERS.values()}
    result = {}
    for group in document['groups']:
        if group['disposition'] not in document['dispositions_allowed']:
            raise ValueError(f'unknown disposition: {group["disposition"]}')
        if group['table'] not in known_tables:
            raise ValueError(f'unknown motion table: {group["table"]}')
        if not group.get('reason'):
            raise ValueError(f'disposition needs a reason: {group["family"]}')
        # A scope decision is not a source proof: it names who decided, when, and
        # the evidence question it leaves open instead of requiring citations.
        if group['disposition'] == DECISION:
            if not (group.get('decided_by') and group.get('date') and group.get('open_question')):
                raise ValueError(f'decision needs decided_by, date and open_question: {group["family"]}')
        elif not group.get('evidence'):
            raise ValueError(f'disposition needs source evidence: {group["family"]}')
        for anchor in group.get('evidence', ()):
            text = (ROOT / anchor['path']).read_text()
            if not re.search(r'\b' + re.escape(anchor['symbol']) + r'\b', text):
                raise ValueError(f'stale reachability evidence: {anchor}')
        for state_id, name in group['states']:
            key = (group['table'], state_id)
            if group['table'] == COMMON_TABLE or group['table'] == definition.motion_table:
                if names.get(key) != name:
                    raise ValueError(f'reachability names {name} but table row {key} is {names.get(key)}')
                if state_id in result:
                    raise ValueError(f'duplicate reachability disposition: {name}')
                result[state_id] = dict(disposition=group['disposition'], family=group['family'],
                                        **{k: group[k] for k in ('decided_by', 'date', 'open_question') if k in group})
    return result


def check_reachability(dispositions, recordings, fixtures):
    """A reference occupying a disposed state falsifies the disposition."""
    for source in [*recordings, *fixtures]:
        reached = sorted(set(source['actions']) & set(dispositions))
        if reached:
            raise ValueError(f'{source["id"]} reaches disposed states: '
                             f'{[(s, dispositions[s]["disposition"]) for s in reached]}; '
                             'revise coverage/state-reachability.json')


def calibrated_reach(kind):
    """Retained calibrated fixtures for this fighter, kept apart from cold-boot evidence."""
    from retained_cases import CASE_IDS, load_case
    fixtures = []
    for case_id in CASE_IDS:
        case = load_case(case_id)
        document = case['document']
        if document['origin']['setup']['fighter'] != kind:
            continue
        fixtures.append(dict(id=case_id, origin=document['origin']['id'],
                             horizon=document['endpoint']['tick'],
                             actions=occupancy(case['reference']['observations'])))
    return fixtures


def annotate_calibrated(rows, fixtures):
    for row in rows:
        reach = {}
        for fixture in fixtures:
            entry = fixture['actions'].get(row['id'])
            if entry is None:
                continue
            reach[fixture['id']] = dict(
                origin=fixture['origin'], first_tick=entry['first_tick'],
                entries=len(entry['spans']), spans=entry['spans'],
                oracle_horizon=fixture['horizon'],
                # The retained gate compares native output with these references
                # through the horizon; this tool does not rerun that comparison.
                native_evidence='retained_gate_through_horizon')
        row['calibrated_fixtures'] = reach


# Function-pointer kind tables in ftdata.c. MotionState* tables are excluded:
# the character table is the fighter's own motion table, and UnkMotionStates0 is
# installed only by ftdemo.c.
KIND_TABLE_TYPES = ('HSD_GObjEvent', 'Event', 'Fighter_ItemEvent', 'Fighter_UnkMtxEvent',
                    'Fighter_UnkPtrEvent', 'Fighter_MotionFileStringGetter')


DEMO_SOURCE = 'src/melee/ft/ftdemo.c'


@lru_cache(maxsize=None)
def table_readers(table):
    """Original sources outside ftdata.c that name a kind table."""
    pattern = re.compile(rf'\b{re.escape(table)}\b')
    return {str(path.relative_to(ROOT)) for path in (ROOT / 'src/melee').rglob('*.c')
            if str(path.relative_to(ROOT)) != FIGHTER_DATA and pattern.search(path.read_text(errors='replace'))}


def kind_table_scope(table):
    # Some demo-only tables carry address names (ftData_803C24EC), so scope
    # comes from who reads the table, not only its name.
    readers = table_readers(table)
    return ('item_system_excluded' if 'Item' in table else
            'demo_excluded' if 'Demo' in table or (readers and readers <= {DEMO_SOURCE}) else 'fighter')


def fighter_hooks(kind):
    """Per-kind entries of the original ftData_* function-pointer tables."""
    text = (ROOT / FIGHTER_DATA).read_text()
    hooks = []
    for match in re.finditer(r'\n(\w+)\s+(\w+)\[Ft_Kind_Max\]\s*=\s*{(.*?)};', text, re.S):
        if match[1] not in KIND_TABLE_TYPES:
            continue
        entries = [e.strip() for e in re.sub(r'/\*.*?\*/|//[^\n]*', '', match[3], flags=re.S).split(',')]
        entries = [e for e in entries if e]
        if len(entries) <= kind or not all(re.fullmatch(r'[A-Za-z_]\w*', e) for e in entries):
            continue
        if entries[kind] != 'NULL':
            hooks.append(dict(table=match[2], index=kind, symbol=entries[kind],
                              scope=kind_table_scope(match[2])))
    return hooks


def command_tables():
    """Action-script command dispatch tables by index: the fighter command tables
    in ftaction.c and the common command table in lbcommand.c."""
    tables = {}
    for source, pattern in ((COMMAND_SOURCE, r'\bFtCmd\s+(\w+)\[[^\]]*\]\s*=\s*{(.*?)};'),
                            (COMMON_COMMAND_SOURCE, r'void\s*\(\*(lbCommand_\w+)\[\d+\]\)\([^)]*\)\s*=\s*{(.*?)};')):
        found = re.findall(pattern, (ROOT / source).read_text(), re.S)
        if not found:
            raise ValueError(f'no command tables in {source}')
        for name, body in found:
            tables[name] = [e.strip() for e in body.split(',') if e.strip()]
    return tables


def parse_disassembly(outputs, objects):
    """Code edges from `objdump -dr` text, labeled by kind.

    `call`: direct calls (R_PPC_REL24). `address`: function addresses
    materialized in code (R_PPC_ADDR16_LO), such as collision callbacks passed
    as arguments. Other symbols a function addresses are kept as data references
    so named dispatch tables can be attached to the code that reads them.
    """
    edges, owner, refs = {}, {}, {}
    for output in outputs:
        module = function = None
        for line in output.splitlines():
            if line.endswith('file format elf32-powerpc'):
                module = str(Path(line.split(':', 1)[0]).relative_to(objects).with_suffix(''))
            elif line.endswith('>:') and ' <' in line:
                function = line[line.index('<')+1:-2]
                owner.setdefault(function, module)
                edges.setdefault(function, {})
            elif function is None:
                continue
            elif 'R_PPC_REL24' in line:
                target = line.split('R_PPC_REL24', 1)[1].strip()
                if target and not target.startswith('.'):
                    edges[function][target] = 'call'
            else:
                for kind in ('R_PPC_ADDR16_LO', 'R_PPC_EMB_SDA21'):
                    if kind in line:
                        target = line.split(kind, 1)[1].strip()
                        if target and not target.startswith(('.', '@')):
                            refs.setdefault(function, set()).add(target)
    for function, targets in refs.items():
        for target in targets:
            if target in owner:
                edges[function].setdefault(target, 'address')
    return edges, owner, refs


def add_table_edges(edges, refs, tables):
    """Attach named table entries to every function that addresses the table.

    `tables` maps a table symbol to [(index, entry)]; edges are labeled
    `table:<symbol>[index]`. Returns tables no original function addresses.
    """
    readers = {}
    for function, targets in refs.items():
        for target in targets & set(tables):
            readers.setdefault(target, []).append(function)
    for table, entries in tables.items():
        for function in readers.get(table, ()):
            for index, entry in entries:
                if entry and entry != 'NULL':
                    edges[function].setdefault(entry, f'table:{table}[{index}]')
    return sorted(set(tables) - set(readers))


def dispatch_tables(kind):
    """The fixed dispatch tables the closure follows for one fighter kind."""
    tables = {name: list(enumerate(entries)) for name, entries in command_tables().items()}
    for hook in fighter_hooks(kind):
        if hook['scope'] == 'fighter':
            tables[hook['table']] = [(hook['index'], hook['symbol'])]
    return tables


def original_call_graph(objects=OBJECTS, objdump=OBJDUMP):
    paths = sorted(objects.rglob('*.o'))
    if not paths:
        raise ValueError(f'no original objects under {objects}')
    batches = [paths[i:i+40] for i in range(0, len(paths), 40)]

    def dump(batch):
        return subprocess.run([str(objdump), '-dr', '--no-show-raw-insn', *map(str, batch)],
                              capture_output=True, text=True, check=True).stdout
    with ThreadPoolExecutor(8) as pool:
        edges, owner, refs = parse_disassembly(pool.map(dump, batches), objects)
    return edges, owner, refs, dict(objects=str(objects), object_count=len(paths), objdump=str(objdump))


def own_modules(definition, owner, states):
    modules = {'melee/ft/kinds/ftCommon', str(Path(definition.source).relative_to('src').parent)}
    for state in states:
        if state['source'] != definition.source:
            continue
        for symbol in state['callbacks'].values():
            if symbol in owner and owner[symbol].startswith('melee/ft/kinds/'):
                modules.add(str(Path(owner[symbol]).parent))
    return modules


def missing_closure(roots, graph, native, modules):
    """Functions reachable from labeled roots that the native executable lacks.

    Each entry records its depth, the function it was reached from and the edge
    label (root table, call, address or dispatch table). Expansion continues
    through present and missing functions alike, because a port needs the whole
    original body. It stops at other fighters' kind directories: shared code
    branches on fighter kind, and those calls are reached only for that fighter.
    """
    edges, owner = graph
    linked, traps = native
    missing, foreign = {}, set()
    queue = deque((root, 0, None, label) for root, label in roots if root and root != 'NULL')
    seen = set()
    while queue:
        symbol, depth, via, edge = queue.popleft()
        if symbol in seen:
            continue
        seen.add(symbol)
        module = owner.get(symbol)
        if module and module.startswith('melee/ft/kinds/') and str(Path(module).parent) not in modules:
            foreign.add(symbol)
            continue
        # Generated trap stubs are defined symbols, so test traps first.
        if symbol in traps or symbol not in linked:
            missing[symbol] = dict(kind='trap' if symbol in traps else 'absent',
                                   module=module, depth=depth, via=via, edge=edge)
        for callee, label in sorted(edges.get(symbol, {}).items()):
            queue.append((callee, depth + 1, symbol, label))
    return missing, sorted(foreign)


def inlined_functions(path):
    """Functions an object compiled only as inlined copies.

    A static function GCC inlines into every caller keeps no symbol, not even a
    local one; its abstract DWARF subprogram (DW_AT_inline "inlined" or
    "declared as inline and inlined") records that its code is present.
    """
    dump = subprocess.run(['readelf', '--debug-dump=info', '--dwarf-depth=2', str(path)],
                          capture_output=True, text=True, check=True).stdout
    found, name, subprogram = set(), None, False
    for line in dump.splitlines():
        if 'Abbrev Number' in line:
            subprogram, name = 'DW_TAG_subprogram' in line, None
        elif subprogram and 'DW_AT_name' in line:
            name = line.rsplit(':', 1)[-1].strip()
        elif subprogram and name and 'DW_AT_inline' in line and re.search(r'\((declared as inline and )?inlined\)', line):
            found.add(name)
    return found


def native_build(build_dir, fighter):
    """Callback status from fighter_inventory plus the executable's symbol sets."""
    from fighter_inventory import inventory
    report = inventory(build_dir, False, fighter)
    # GCC may inline a compiled original into every caller and drop its section,
    # so presence comes from the native objects as well as the executable.
    linked = set()
    for path in [build_dir/'scene-start-probe', *sorted(build_dir.glob('*.o'))]:
        symbols = subprocess.run(['nm', '--defined-only', str(path)],
                                 capture_output=True, text=True, check=True)
        linked |= {line.split()[-1] for line in symbols.stdout.splitlines() if line.split()}
        if path.suffix == '.o':
            linked |= inlined_functions(path)
    identity = {k: report['build'].get(k) for k in ('report_sha256', 'executable_sha256', 'revision', 'tree', 'sanitized')}
    identity['build_dir'] = str(build_dir)
    states = {s['id']: s['callback_implementation'] for s in report['motion_states']}
    return identity, states, (linked, set(report['build']['unresolved_symbols']))


def unreachable_only(kept, dropped):
    """Missing functions reached only through disposed states."""
    return {symbol: info for symbol, info in dropped.items() if symbol not in kept}


def load_module_scope(path=MODULE_SCOPE):
    document = json.loads(Path(path).read_text())
    if document.get('schema') != 'btt.module-scope.v1':
        raise ValueError(f'unsupported module scope schema: {path}')
    rules = {}
    for rule in document['rules']:
        if rule['class'] not in SCOPE_CLASSES or not rule.get('reason') or not rule.get('basis'):
            raise ValueError(f'module scope rule needs a class, reason and basis: {rule.get("match")}')
        if rule['match'] in rules:
            raise ValueError(f'duplicate module scope rule: {rule["match"]}')
        rules[rule['match']] = rule
    return rules


def module_class(module, rules):
    """Exact module or longest `prefix/` rule; unmatched modules stay visible."""
    if module is None:
        return 'unclassified', None
    if module in rules:
        return rules[module]['class'], module
    prefixes = [m for m in rules if m.endswith('/') and module.startswith(m)]
    if not prefixes:
        return 'unclassified', None
    match = max(prefixes, key=len)
    return rules[match]['class'], match


def scoped_list(missing, rules):
    """Split a missing-function map by module class; `excluded` is counted, not listed."""
    shown = {'port': {}, 'excluded_coupled': {}}
    counts = dict.fromkeys(SCOPE_CLASSES + ('unclassified',), 0)
    unclassified = set()
    for symbol, info in sorted(missing.items()):
        scope, rule = module_class(info['module'], rules)
        counts[scope] += 1
        if scope == 'excluded':
            continue
        if scope == 'unclassified':
            unclassified.add(info['module'] or 'undefined')
        entry = dict(info, scope=scope, scope_rule=rule)
        shown['excluded_coupled' if scope == 'excluded_coupled' else 'port'][symbol] = entry
    by_module = {}
    for symbol, info in shown['port'].items():
        by_module.setdefault(info['module'] or 'undefined', []).append(symbol)
    return dict(port=shown['port'], port_by_module=by_module,
                excluded_coupled=shown['excluded_coupled'], counts=counts,
                unclassified_modules=sorted(unclassified))


def annotate_build(rows, states, definition, build_dir, objects, closure=True, scope_file=MODULE_SCOPE):
    identity, implementation, native = native_build(build_dir, definition.name)
    linked, traps = native
    status = lambda symbol: ('none' if symbol == 'NULL' else 'explicit_trap' if symbol in traps
                             else 'linked_requires_branch_audit' if symbol in linked else 'not_in_executable')
    graph = modules = rules = None
    limits = ['Callback status is link-level: linked code may still contain guarded native_fail branches.']
    unread_tables = []
    if closure:
        edges, owner, refs, graph_identity = original_call_graph(objects)
        unread_tables = add_table_edges(edges, refs, dispatch_tables(definition.kind))
        graph, modules = (edges, owner), own_modules(definition, owner, states)
        rules = load_module_scope(scope_file)
        identity['call_graph'] = graph_identity
        identity['module_scope'] = dict(path=str(scope_file), sha256=digest(Path(scope_file)))
        limits += ['Closure follows direct calls, function addresses taken in code, and a fixed set of '
                   'dispatch tables: each state starts from its own motion-table row, the fighter\'s '
                   'non-item ftData_* kind-table entries are attached to the code that indexes them, and '
                   'every ftaction.c and lbcommand.c command handler is attached to the script interpreter. '
                   'Other data tables (item/effect/stage tables) and callbacks stored in '
                   'object state are not followed; there is no general pointer analysis.',
                   'Per-state closures do not expand motion-table dispatch into other states (every state '
                   'would include every other); the reached and table summaries start from all rows in their scope.',
                   'Closure over-approximates within shared code: branches for other kinds or unreachable '
                   'conditions are listed; other fighters\' kind directories are cut off.',
                   'States disposed in coverage/state-reachability.json (source-proven or excluded by decision) '
                   'are left out of both summaries; '
                   'functions only they reach are counted under unreachable, shared functions stay listed.',
                   'Module classes come from coverage/module-scope.json. port_summary hides only `excluded` '
                   'modules (counted); `excluded_coupled` modules are listed separately because they affect '
                   'gameplay, timing or shared RNG; unclassified modules stay in the port list.']

    def missing(roots):
        return (None, None) if graph is None else missing_closure(roots, graph, native, modules)

    def row_roots(state):
        table = COMMON_TABLE if state['source'] == COMMON_SOURCE else definition.motion_table
        return [(state['callbacks'][slot], f'motion_table:{table}[{state["id"]}].{slot}') for slot in SLOTS]
    by_id = {s['id']: s for s in states}
    for row in rows:
        state = by_id[row['id']]
        callbacks = state['callbacks']
        found, foreign = missing(row_roots(state))
        if found is not None:
            for symbol, info in found.items():
                info['scope'] = module_class(info['module'], rules)[0]
        row['native_build'] = dict(
            callbacks={slot: dict(symbol=callbacks[slot], implementation=implementation[row['id']][slot])
                       for slot in SLOTS},
            missing_callbacks=sorted({callbacks[s] for s in SLOTS if implementation[row['id']][s] in
                                      ('explicit_trap', 'not_in_executable')}),
            missing_closure=found, other_fighter_calls=len(foreign) if foreign is not None else None)
    hooks = fighter_hooks(definition.kind)
    for hook in hooks:
        hook['implementation'] = status(hook['symbol'])
    hook_roots = [(h['symbol'], f'kind_table:{h["table"]}[{h["index"]}]') for h in hooks if h['scope'] == 'fighter']

    def summary(selected, extra_roots=()):
        # Disposed states leave the port list; functions they share with open
        # states stay because the open states' closure still reaches them.
        kept = [r for r in selected if r['reachability']['disposition'] == 'open']
        dropped = [r for r in selected if r['reachability']['disposition'] != 'open']
        callbacks = sorted({c for r in kept for c in r['native_build']['missing_callbacks']})
        dropped_callbacks = {c for r in dropped for c in r['native_build']['missing_callbacks']} - set(callbacks)
        by_disposition = {}
        for r in dropped:
            by_disposition.setdefault(r['reachability']['disposition'], []).append(r['name'])
        result = dict(states=len(kept), missing_callbacks=callbacks,
                      unreachable=dict(states=len(dropped), by_disposition=by_disposition,
                                       missing_callbacks_only_there=len(dropped_callbacks)))
        if graph is not None:
            roots = [root for r in kept for root in row_roots(by_id[r['id']])] + list(extra_roots)
            found, _ = missing(roots)
            result.update(scoped_list(found, rules))
            dropped_found, _ = missing([root for r in dropped for root in row_roots(by_id[r['id']])])
            only = unreachable_only(found, dropped_found)
            result['unreachable']['missing_closure_only_there'] = scoped_list(only, rules)['counts']
        return result
    reached = [r for r in rows if r['status'] != 'unreached']
    return dict(build=identity, own_modules=sorted(modules) if modules else None,
                reached_by_cold_boot_references=summary(reached),
                fighter_table=summary(rows, hook_roots),
                fighter_hooks=hooks,
                fighter_hooks_closure=summary([], hook_roots) if graph is not None else None,
                unread_dispatch_tables=unread_tables, limits=limits)


def build(fighter, case_files, comparison_files=(), floor_file=None, overrides=(),
          build_dir=None, objects=OBJECTS, closure=True, calibrated=True, scope_file=MODULE_SCOPE,
          reachability_file=REACHABILITY):
    from dtm_native import load_case_file
    definition = FIGHTERS[fighter]
    states = fighter_motion_states(definition)
    loaded, cases = {}, {}
    for path in case_files:
        case, reference = load_case_file(path)
        if case['endpoint']['kind'] != 'terminal':
            raise ValueError(f'frontier references need a full terminal case: {path}')
        if case['origin']['setup']['fighter'] != definition.kind:
            raise ValueError(f'case fighter differs from {fighter}: {path}')
        key = recording_key(case)
        loaded[key] = (Path(path), case, reference)
        cases[key] = dict(case, sha256=digest(Path(path)))
    comparisons = [(*comparison_evidence(Path(p)), str(p)) for p in comparison_files]
    floors = (floor_file, floor_entries(floor_file)) if floor_file else None
    resolved = frontiers(cases, comparisons, floors, overrides)
    recordings = []
    for key, (path, case, reference) in loaded.items():
        frontier, evidence = resolved[key]
        actions = occupancy(reference['observations'])
        unknown = sorted(set(actions) - {s['id'] for s in states})
        if unknown:
            raise ValueError(f'reference actions outside {fighter} motion tables: {unknown}')
        recordings.append(dict(id=case['id'], case_file=str(path), case_sha256=digest(path),
                               terminal_tick=case['endpoint']['tick'], frontier=frontier,
                               frontier_evidence=evidence, actions=actions))
    rows = worklist(states, recordings)
    fixtures = calibrated_reach(definition.kind) if calibrated else []
    annotate_calibrated(rows, fixtures)
    dispositions = load_reachability(states, definition, reachability_file)
    check_reachability(dispositions, recordings, fixtures)
    for row in rows:
        row['reachability'] = dispositions.get(row['id'], dict(disposition='open'))
    report = dict(schema='btt.frontier.v1', fighter=fighter,
                  recordings=[{k: v for k, v in r.items() if k != 'actions'} for r in recordings],
                  calibrated_fixtures=[{k: v for k, v in f.items() if k != 'actions'} for f in fixtures],
                  reachability=dict(path=str(reachability_file), sha256=digest(Path(reachability_file)),
                                    unreachable_states=len(dispositions)),
                  motion_states=rows,
                  limits=['Occupancy of an action on a tick, not execution of every callback or branch.',
                          'A frontier is the evidence-backed matched prefix; ticks after it are unvalidated even when a state matched earlier.',
                          'Recordings without frontier evidence use frontier 0 and list every reached state as pending.',
                          'status, ordering and frontiers use cold-boot recordings only. calibrated_fixtures '
                          'reports retained calibrated-seed fixtures separately; they never change status or order.'])
    if build_dir is not None:
        report['port_summary'] = annotate_build(rows, states, definition, Path(build_dir), Path(objects), closure,
                                                scope_file)
    return report


def table(report, top):
    built = 'port_summary' in report
    lines = [f'{"id":>4} {"state":<28} {"status":<16} {"next":>5}  per-recording (first/next/from)'
             + ('  | missing callbacks/port/coupled' if built else '') + '  | calibrated']
    for row in report['motion_states'][:top]:
        detail = '; '.join(
            f'{name.split("-", 1)[-1]}:{c["first_tick"] or "-"}/{c["next_unmatched_tick"] or "-"}'
            f'/{(c["entered_from_name"] or "-").split("_MS_")[-1]}'
            for name, c in row['cases'].items())
        if built:
            native = row['native_build']
            closure = native['missing_closure']
            port = '-' if closure is None else sum(i['scope'] in ('in_scope', 'unclassified') for i in closure.values())
            coupled = '-' if closure is None else sum(i['scope'] == 'excluded_coupled' for i in closure.values())
            detail += f'  | {len(native["missing_callbacks"])}/{port}/{coupled}'
        calibrated = ','.join(f'{k.split("-", 1)[-1]}@{v["first_tick"]}' for k, v in row['calibrated_fixtures'].items())
        lines.append(f'{row["id"]:>4} {row["name"].split("_MS_")[-1]:<28} {row["status"]:<16} '
                     f'{row["next_unmatched_tick"] or "-":>5}  {detail}  | {calibrated or "-"}')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fighter', choices=FIGHTERS, default='pichu')
    parser.add_argument('--case-file', type=Path, action='append',
                        help='qualified full case; defaults to the registered recordings')
    parser.add_argument('--comparison', type=Path, action='append', default=[],
                        help='validate_case.py comparison.json supplying a matched prefix')
    parser.add_argument('--floors', type=Path,
                        help=f'ratchet floor file (default {FLOORS.relative_to(ROOT)} when present)')
    parser.add_argument('--frontier', action='append', default=[], metavar='CASE_ID=TICK',
                        help='explicit matched prefix for a full case id')
    parser.add_argument('--build-dir', type=Path,
                        help='annotate rows with callbacks and original call closure missing from this build')
    parser.add_argument('--original-objects', type=Path, default=OBJECTS,
                        help='original PowerPC objects used for the direct-call closure')
    parser.add_argument('--module-scope', type=Path, default=MODULE_SCOPE,
                        help='module class table for the port summary')
    parser.add_argument('--reachability', type=Path, default=REACHABILITY,
                        help='motion-state reachability dispositions')
    parser.add_argument('--no-closure', action='store_true', help='with --build-dir, report callbacks only')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--top', type=int, default=15)
    args = parser.parse_args()
    overrides = []
    for item in args.frontier:
        name, _, tick = item.partition('=')
        if not tick.isdigit():
            parser.error(f'invalid --frontier {item}')
        overrides.append((name, int(tick)))
    if args.output.exists():
        parser.error('preserve existing report; choose a fresh output')
    floor_file = args.floors or (FLOORS if FLOORS.is_file() else None)
    report = build(args.fighter, args.case_file or CASES[args.fighter], args.comparison,
                   floor_file, overrides, args.build_dir, args.original_objects, not args.no_closure,
                   scope_file=args.module_scope, reachability_file=args.reachability)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(table(report, args.top))
    summary = {'recordings': {r['id']: r['frontier'] for r in report['recordings']},
               'pending_states': sum(r['next_unmatched_tick'] is not None for r in report['motion_states'])}
    if 'port_summary' in report:
        for scope in ('reached_by_cold_boot_references', 'fighter_table'):
            part = report['port_summary'][scope]
            summary[scope] = dict(states=part['states'], missing_callbacks=len(part['missing_callbacks']),
                                  closure_by_class=part.get('counts'),
                                  unreachable_states=part['unreachable']['states'],
                                  unreachable_only_closure=part['unreachable'].get('missing_closure_only_there'),
                                  unclassified_modules=part.get('unclassified_modules'))
    summary['output'] = str(args.output)
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
