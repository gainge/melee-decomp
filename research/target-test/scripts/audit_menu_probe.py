#!/usr/bin/env python3
"""Audit sparse menu action evidence; no claim of movie-poll or gameplay parity."""
import argparse
import json
from pathlib import Path
from audit_gdb_inputs import BASE, digest, require

POINTS = {
    'main_confirm': ('8022db50', '38000005', '8022dd24', 'bb61001c', 0, 16),
    'main_up': ('8022dc8c', '38600002', '8022dd24', 'bb61001c', 0, 1),
    'main_down': ('8022dce0', '38600002', '8022dd24', 'bb61001c', 0, 2),
    'one_player_confirm': ('8022d838', '3ba00001', '8022dafc', 'bb410018', 1, 16),
    'one_player_up': ('8022da64', '38600002', '8022dafc', 'bb410018', 1, 1),
    'one_player_down': ('8022dab8', '38600002', '8022dafc', 'bb410018', 1, 2),
    'regular_confirm': ('8022cc68', '38000005', '8022ce4c', '8001002c', 6, 16),
    'stadium_confirm': ('8022c810', '38000005', '8022ca40', 'bb61001c', 9, 16),
}

def decode_flow(value):
    raw = bytes.fromhex(value)
    require(len(raw) == 24, 'Invalid MenuFlow size')
    return {'kind': raw[0], 'previous': raw[1], 'selection': int.from_bytes(raw[2:4], 'big'),
            'buttons': int.from_bytes(raw[8:16], 'big')}

def validate_action(row):
    pc, code, end, end_code, kind, mask = POINTS[row['action']]
    require(row['pc'] == pc, 'Action PC mismatch')
    before, after = decode_flow(row['before']), decode_flow(row['after'])
    require(before['kind'] == kind and before['buttons'] & mask, 'Menu action identity mismatch')
    require(row['route'][:2] == '01', 'Action outside menu major')
    require(row['counters'] == row['after_counters'], 'Handler crossed completed tick boundary')
    for name in ('master', 'game'):
        raw = bytes.fromhex(row[name])
        require(len(raw) == 272 and raw[65] == 0, 'Controller record invalid')
    if row['action'] == 'main_confirm':
        require((after['kind'], after['selection']) == (before['selection'] + 1, 0), 'Wrong main menu transition')
    if row['action'] == 'one_player_confirm' and before['selection'] in (0, 3):
        require((after['kind'], after['selection']) == ({0: 6, 3: 9}[before['selection']], 0), 'Wrong 1P transition')
    if row['action'] == 'one_player_down':
        require(after['kind'] == 1 and after['selection'] == {0: 1, 1: 3, 3: 4, 4: 0}.get(before['selection']), 'Wrong 1P down/hidden-selection skip')
    return {'action': row['action'], 'before': before, 'after': after,
            'game_pressed': int.from_bytes(bytes.fromhex(row['game'])[8:12], 'big'),
            'counters': row['counters']}

def audit(path):
    result = json.loads((path / 'result.json').read_text())
    events = json.loads((path / 'rsp-events.json').read_text())
    require(result['runtime_closed'], 'Runtime still open')
    require(result['menu_actions'], 'No menu action evidence')
    require(digest(path / 'input.dtm') == result['movie_sha256'], 'Movie changed')
    # Diagnostics can leave unmatched asynchronous packets after a rejected run.
    # Audit each action against its exact ordered capture segment before diagnostics.
    for event in events:
        if event['direction'] == 'send':
            require(not event['body'].startswith(('M', 'P', 'G', 'X')), 'Guest memory/register write')
    cursor = 0
    decoded = []
    for row in result['menu_actions']:
        decoded.append(validate_action(row))
        pc, code, end, end_code, _, _ = POINTS[row['action']]
        expected = [('m' + pc + ',4', code), ('m80479d30,6', row['route']),
                    ('m804a04f0,18', row['before']), ('m804d6bc8,8', row['cooldown']),
                    ('m80479d58,c', row['counters']), ('m804c1fac,110', row['master']),
                    ('m804c21cc,110', row['game']), ('m' + end + ',4', end_code),
                    ('m804a04f0,18', row['after']), ('m80479d58,c', row['after_counters'])]
        if 'pad_lib' in row:
            expected.insert(4, ('m804c1f78,34', row['pad_lib']))
        for query, reply in expected:
            while cursor < len(events) and events[cursor] != {'direction': 'send', 'body': query}:
                cursor += 1
            require(cursor + 1 < len(events), 'Missing capture request: ' + query)
            require(events[cursor + 1]['direction'] == 'receive' and events[cursor + 1]['body'].lower() == reply.lower(), 'Capture payload mismatch: ' + query)
            cursor += 2
    if result.get('status') == 'target_test_menu_entry_observed':
        require(result['target_test_entry'] == '0f0f01000000', 'Wrong Target Test OnLoad route')
        for query, reply in [('m801b6808,4', '7c0802a6'), ('m80479d30,6', result['target_test_entry'])]:
            while cursor < len(events) and events[cursor] != {'direction': 'send', 'body': query}:
                cursor += 1
            require(cursor + 1 < len(events), 'Missing Target Test entry evidence')
            require(events[cursor + 1]['direction'] == 'receive' and events[cursor + 1]['body'].lower() == reply, 'Wrong Target Test entry payload')
            cursor += 2
    return result, decoded

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trials', nargs='+')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    runs = {}
    files = {}
    for name in args.trials:
        require(Path(name).name == name, 'Trial must be a basename')
        path = BASE / 'local/gdb-r21' / name
        result, decoded = audit(path)
        runs[name] = {'result': result, 'decoded_actions': decoded}
        for file in [path / 'result.json', path / 'rsp-events.json', path / 'input.dtm']:
            files[str(file.relative_to(BASE))] = digest(file)
    report = {'status': 'menu_action_evidence_audited', 'runs': runs, 'evidence_sha256': files,
              'limits': ['Sparse menu branch captures, not full tick/input queue coverage',
                         'Configured JIT is separate from the interpreter input baseline',
                         'Target Test entry alone does not establish a Pichu gameplay fixture']}
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + '\n')
    for name, run in runs.items():
        print(name, run['result']['status'], json.dumps(run['decoded_actions']))

if __name__ == '__main__':
    main()
