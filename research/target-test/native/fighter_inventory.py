#!/usr/bin/env python3
"""Inventory source motion tables, native guards and optional build/case evidence.

Table presence, linked symbols and observed action IDs are independent facts;
none proves complete callback or branch coverage. No captures are launched.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from definitions import FIGHTERS, setup_for

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMMON_SOURCE = 'src/melee/ft/ftmotionstates.c'
COMMON_TABLE = 'ftData_MotionStateList'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table_block(text, symbol):
    # Fighters name rows with a shared family prefix (Pichu uses ftPk_, Falco
    # ftFx_), so the prefix cannot identify the table; its definition does.
    match = re.search(r'\bMotionState\s+' + re.escape(symbol) + r'\s*\[[^\]]*\]\s*=\s*{', text)
    if not match:
        raise ValueError(f'motion table definition not found: {symbol}')
    end = text.index('\n};', match.end())
    return text[:end], match.end()


def motion_rows(text, path, symbol=None):
    rows = []
    start = 0
    if symbol is not None:
        text, start = table_block(text, symbol)
    for match in re.compile(r'// (ft[A-Z][a-z]_MS_\w+) = (\d+)\s*\n(.*?)\n\s*}', re.S).finditer(text, start):
        body = re.sub(r'//[^\n]*', '', match[3])
        fields = [v.strip() for v in body.strip().rstrip(',').split(',')]
        if len(fields) != 8:
            raise ValueError(f'unrecognized motion row {match[1]}')
        rows.append({'id': int(match[2]), 'name': match[1], 'source': path,
                     'line': text.count('\n', 0, match.start())+1,
                     'submotion': fields[0], 'flags': fields[1], 'move': fields[2],
                     'callbacks': dict(zip(('animation', 'input', 'physics', 'collision', 'camera'), fields[3:]))})
    if not rows:
        raise ValueError(f'no motion states parsed: {path}')
    return rows


def fighter_tables(definition):
    return ((COMMON_SOURCE, COMMON_TABLE), (definition.source, definition.motion_table))


def fighter_motion_states(definition):
    states = []
    for name, symbol in fighter_tables(definition):
        states.extend(motion_rows((ROOT / name).read_text(), name, symbol))
    if [r['id'] for r in states] != list(range(len(states))):
        raise ValueError('fighter motion table coverage changed; inspect parser/source')
    return states


def command_table(text, symbol, count, traps=()):
    start = text.index(symbol)
    block = text[text.index('{', start)+1:text.index('};', start)]
    values = {}
    for match in re.finditer(r'\[(\d+)(?:\s*\.\.\.\s*(\d+))?\]\s*=\s*(\w+)', block):
        for i in range(int(match[1]), int(match[2] or match[1])+1):
            values[i] = match[3]
    if not values:
        # Original positional initializer; unlisted trailing entries are NULL.
        names = [n.strip() for n in block.replace('\n', ' ').split(',') if n.strip()]
        values = {i: names[i] if i < len(names) else 'NULL' for i in range(count)}
    if set(values) != set(range(count)):
        raise ValueError(f'incomplete command dispatch: {symbol}')
    return [{'opcode': i, 'callback': name, 'implementation':
             'none' if name == 'NULL' else
             'explicit_trap' if 'unsupported' in name or name in traps else 'linked_requires_branch_audit'}
            for i, name in sorted(values.items())]


def _retained_cases():
    from retained_cases import CASE_IDS, load_case
    cases = {}
    for name in CASE_IDS:
        case = load_case(name)
        observed = {}
        for row in case['reference']['observations']:
            observed.setdefault(str(row['fields']['action']['value']), []).append(row['tick'])
        cases[name] = (observed, case['document']['artifacts'], {})
    return cases


def _external_case(path):
    def load():
        from dtm_native import load_case_file
        case, reference = load_case_file(path)
        observed = {}
        for row in reference['observations']:
            observed.setdefault(str(row['fields']['action']['value']), []).append(row['tick'])
        return {case['id']: (observed, case['artifacts'], dict(
            qualification='Dolphin reference; see work-item evidence and phase5-checkpoint.json for native acceptance'))}
    return load


# Action observations attached to an inventory, per registered fighter.
INVENTORY_CASES = {
    'pichu': _retained_cases,
    'mario': _external_case(ROOT/'research/target-test/local/phase5/mario-through165-case/case.json'),
    'pikachu': _external_case(ROOT/'research/target-test/local/phase5/pikachu18-67-v5-case/case.json'),
    'dr-mario': _external_case(ROOT/'research/target-test/local/phase5/dr-mario20-23-v5-case/case.json'),
    'fox': _external_case(ROOT/'research/target-test/local/phase5/fox11-18-v5-case/case.json'),
    'falco': _external_case(ROOT/'research/target-test/local/phase5/falco14-40-v5-case/case.json'),
    'luigi': _external_case(ROOT/'research/target-test/local/phase5/luigi19-26-v5-case/case.json'),
    'bowser': _external_case(ROOT/'research/target-test/local/phase5/bowser15-33-v5-case/case.json'),
    'peach': _external_case(ROOT/'research/target-test/local/phase5/peach17-75-v5-case/case.json'),
    'yoshi': _external_case(ROOT/'research/target-test/local/phase5/yoshi14-10-v5-case/case.json'),
    'donkey-kong': _external_case(ROOT/'research/target-test/local/phase5/donkey-kong11-08-v5-case/case.json'),
    'captain-falcon': _external_case(ROOT/'research/target-test/local/phase5/captain-falcon13-63-v5-case/case.json'),
    'ganondorf': _external_case(ROOT/'research/target-test/local/phase5/ganondorf6-15-v5-case/case.json'),
    'ness': _external_case(ROOT/'research/target-test/local/phase5/ness25-00-v5-case/case.json'),
    'ice-climbers': _external_case(ROOT/'research/target-test/local/phase5/ice-climbers20-30-v5-case/case.json'),
    'kirby': _external_case(ROOT/'research/target-test/local/phase5/kirby17-70-v5-case/case.json'),
    'samus': _external_case(ROOT/'research/target-test/local/phase5/samus19-20-v5-case/case.json'),
    'zelda': _external_case(ROOT/'research/target-test/local/phase5/zelda28-72-v5-case/case.json'),
    'link': _external_case(ROOT/'research/target-test/local/phase5/link17-33-v5-case/case.json'),
    'young-link': _external_case(ROOT/'research/target-test/local/phase5/young-link10-40-v5-case/case.json'),
    'jigglypuff': _external_case(ROOT/'research/target-test/local/phase5/jigglypuff9-38-v5-case/case.json'),
    'mewtwo': _external_case(ROOT/'research/target-test/local/phase5/mewtwo22-92-v5-case/case.json'),
    'game-and-watch': _external_case(ROOT/'research/target-test/local/phase5/game-and-watch5-46-v5-case/case.json'),
    'marth': _external_case(ROOT/'research/target-test/local/phase5/marth15-65-v5-case/case.json'),
    'roy': _external_case(ROOT/'research/target-test/local/phase5/roy10-83-v5-case/case.json'),
    'sheik': _external_case(ROOT/'research/target-test/local/phase5/sheik9-25-v5-case/case.json'),
}


def inventory(build_dir=None, with_cases=False, fighter="pichu"):
    definition = FIGHTERS[fighter]
    sources, states, guards = {}, [], []
    for name, symbol in fighter_tables(definition):
        path = ROOT / name
        sources[name] = digest(path)
        states.extend(motion_rows(path.read_text(), name, symbol))
    if [r['id'] for r in states] != list(range(len(states))):
        raise ValueError('fighter motion table coverage changed; inspect parser/source')
    # Include literal and constructed failure calls in the generator source. A
    # line anchor is an investigation lead, not a reconstructed branch condition.
    for path in sorted(HERE.iterdir()):
        if path.suffix not in ('.c', '.h', '.inc', '.py') or path.name.startswith('test_'):
            continue
        if path.name in ('inventory_pichu.py', 'fighter_inventory.py', 'retained_cases.py', 'validation_contracts.py'):
            continue
        name = str(path.relative_to(ROOT))
        text = path.read_text()
        sources[name] = digest(path)
        for line, content in enumerate(text.splitlines(), 1):
            if 'native_fail(' in content or 'native_unsupported' in content:
                guards.append({'source': name, 'line': line, 'text': content.strip(),
                               'reachability': 'requires_audit'})
    items = json.loads((HERE / f'coverage/{fighter}.json').read_text())
    validate_worklist(items)
    result = {'schema': 'btt.inventory.v1', 'setup': items['setup'], 'sources': sources,
              'motion_states': states, 'guards': guards, 'work_items': items['items'],
              'asset_dependencies': items['asset_dependencies'],
              'build': None, 'action_observations': {},
              'limits': ['All common states are candidates; shared table presence does not establish fighter/course reachability.',
                         'Literal source scan lists guard call sites, not a complete control-flow graph.',
                         'Linked callbacks may contain unsupported internal branches or call traps.',
                         'Observed action IDs establish state occupancy only, not execution of every callback or branch.']}
    if build_dir is not None:
        report_path = build_dir / 'build-report.json'
        build = json.loads(report_path.read_text())
        if build['scene_probe_link']['returncode'] != 0:
            raise ValueError('build did not link')
        symbols = subprocess.run(['nm', '--defined-only', str(build_dir/'scene-start-probe')],
                                 capture_output=True, text=True, check=True)
        linked = {line.split()[-1] for line in symbols.stdout.splitlines() if line.split()}
        traps = set(build['scene_unresolved_symbols'])
        for state in states:
            state['callback_implementation'] = {slot:
                'none' if symbol == 'NULL' else 'explicit_trap' if symbol in traps else
                'linked_requires_branch_audit' if symbol in linked else 'not_in_executable'
                for slot, symbol in state['callbacks'].items()}
        # The command interpreter compiles whole from the original units.
        command_path = build_dir / 'whole_ftaction.c'
        commands = command_path.read_text()
        common = (build_dir / 'whole_lbcommand.c').read_text()
        result['build'] = {'report_sha256': digest(report_path),
                           'executable_sha256': digest(build_dir/'scene-start-probe'),
                           'revision': build['revision'], 'tree': build.get('tree'),
                           'sanitized': build['sanitized'],
                           'unresolved_symbols': sorted(traps),
                           'command_source_sha256': digest(command_path),
                           'common_commands': command_table(common, 'lbCommand_803B9840[16]', 16, traps),
                           'fighter_commands': command_table(commands, 'ftAction_803C06E8[]', 49, traps)}
    if with_cases:
        for case_id, (actions, references, extra) in INVENTORY_CASES[fighter]().items():
            result['action_observations'][case_id] = dict(actions=actions, references=references, **extra)
    return result


def validate_worklist(document):
    if document['schema'] != 'btt.coverage.v1':
        raise ValueError('unsupported coverage schema')
    seen = set()
    for item in document['items']:
        if item['id'] in seen:
            raise ValueError('duplicate work item')
        seen.add(item['id'])
        if item['implementation'] not in ('missing', 'partial', 'implemented', 'excluded'):
            raise ValueError('invalid implementation status')
        if item['evidence'] not in ('unobserved', 'native_only', 'matched_cases', 'divergent'):
            raise ValueError('invalid evidence status')
        for anchor in item['sources']:
            text = (ROOT / anchor['path']).read_text()
            if anchor['symbol'] not in text:
                raise ValueError(f'stale work item anchor: {anchor}')
        if not item['next'] or not item['conditions'] or not item['limits']:
            raise ValueError('work item needs conditions, limits and next action')
        if item['evidence'] == 'matched_cases' and not item['cases']:
            raise ValueError('matched item needs named cases')
    for asset in document['asset_dependencies']:
        if not asset['archive'] or not asset['purpose'] or not set(asset['work_items']) <= seen:
            raise ValueError('invalid asset dependency')
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fighter', choices=FIGHTERS, default='pichu')
    parser.add_argument('--build-dir', type=Path)
    parser.add_argument('--with-cases', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = inventory(args.build_dir, args.with_cases, args.fighter)
    if args.check:
        if json.loads(args.output.read_text()) != report:
            parser.error('inventory differs; regenerate to a fresh output and review')
    else:
        if args.output.exists():
            parser.error('preserve existing report; choose a fresh output')
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'states': len(report['motion_states']), 'guard_sites': len(report['guards']),
                      'work_items': len(report['work_items']), 'output': str(args.output)}))


if __name__ == '__main__':
    main()
