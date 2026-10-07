#!/usr/bin/env python3
"""Derive the fighter command-script layout table from the original source.

Archive scripts are big-endian 32-bit words; the host interpreter steps one
8-byte CmdUnion cell per word and reads per-word bitfield structs. For each
opcode and word index this records which union member the original handlers
read, so the native decoder can move every field from its GameCube bit range
into the host compiler's layout. Command lengths come from lbcommand.c and
ftAction_803C0870. Handlers whose cursor movement depends on data or on a
randomly selected word are described explicitly below and cross-checked.
"""
import json
import re
from pathlib import Path

from sdk_math import definition

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ACTION = 'src/melee/ft/ftaction.c'
COMMAND = 'src/melee/lb/lbcommand.c'
TYPES = 'src/melee/lb/types.h'
ITEM = 'src/melee/it/itanimlist.c'

# Reads that the generic linear scan cannot attribute to one word, with the
# words each original handler actually consumes. Every entry is checked
# against the scan and the original length table below.
OVERRIDES = {
    # ftAction_80071B50: behavior 0..6 reads sfx/volume words; 10..15 skips
    # them; any other behavior consumes only word 0 (see native decoder).
    17: [[('sound_effect_0', None)], [('sound_effect_1', None)], [('sound_effect_2', None)]],
    # ftAction_80071CCC advances one word on each branch.
    18: [[('Command_00', None)]],
    # ftAction_80071FC8: HSD_Randi selects one of six sfx words.
    38: [[('pseudo_random_sfx_0', None)]] + [[('pseudo_random_sfx_1', None)]] * 6,
    # ftAction_80072CD8/80072E4C copy words 0 and 2 into a sound command and
    # may run ftAction_80071B50 on the original cursor.
    54: [[('footstep_fx_0', None)], [('sound_effect_1', None)], [('sound_effect_2', None)]],
    55: [[('unk_fx_0', None)], [('sound_effect_1', None)], [('sound_effect_2', None)]],
}
# Secondary layouts read through original bits rather than the primary host
# layout of that word. Each is served by a raw-word patch in the build.
RAW_SECONDARY = {
    (54, 0, 'sound_effect_0'): 'ftAction_80071B50 behavior',
    (55, 0, 'sound_effect_0'): 'ftAction_80071B50 behavior',
    (11, 0, 'create_hitbox_5'): 'next-command peek in ftAction_8007121C',
}

_token = re.compile(r'NEXT_CMD\(\s*(?:cmd|info)\s*\)|SKIP_CMD\(\s*cmd\s*,\s*(\d+)\s*\)'
                    r'|x8\.u->(\w+)\.(\w+)')


def _octal_list(text, name):
    start = text.index(name)
    body = text[text.index('{', start) + 1:text.index('};', start)]
    return [x.strip() for x in body.replace('\n', ' ').split(',') if x.strip()]


def _scan(text, name):
    body, _ = definition(text, name)
    word, reads = 0, []
    for match in _token.finditer(body[body.index('{'):]):
        if match.group(0).startswith('NEXT'):
            word += 1
        elif match.group(0).startswith('SKIP'):
            word += int(match[1])
        else:
            reads.append((word, match[2]))
    return word, reads


def _structs(types):
    members = dict(re.findall(r'struct (\w+) (\w+);',
                              types[types.index('union CmdUnion {'):]))
    members = {member: struct for struct, member in members.items()}
    fields = {}
    for struct in set(members.values()):
        match = re.search(r'struct ' + struct + r' \{(.*?)\};', types, re.S)
        if not match:
            raise ValueError(f'missing command struct {struct}')
        names = []
        for line in match[1].split(';'):
            line = re.sub(r'///.*|/\*.*?\*/', '', line).strip()
            if not line:
                continue
            found = re.fullmatch(r'([\w ]+?)\s*(\*?)\s*(\w+)\s*(?::\s*(\d+))?', line)
            if not found:
                raise ValueError(f'unrecognized command field in {struct}: {line}')
            names.append((found[3], bool(found[2]), found[4]))
        fields[struct] = names
    return members, fields


def layout(root=ROOT):
    action = (root / ACTION).read_text()
    command = (root / COMMAND).read_text()
    members, fields = _structs((root / TYPES).read_text())
    lengths = [int(x, 8) if x.startswith('0') and len(x) > 1 else int(x)
               for x in _octal_list(action, 'static u8 ftAction_803C0870')]
    primary = _octal_list(action, 'static FtCmd ftAction_803C06E8')
    skip = _octal_list(action, 'static FtCmd ftAction_803C07AC')
    if not len(lengths) == len(primary) == len(skip) == 49:
        raise ValueError('original fighter command tables changed')
    table = {}
    # lbcommand.c opcodes 0..9; 0 (end) and 6 (return) stop the script.
    common = _octal_list(command, 'void (*lbCommand_803B9840[16])(CommandInfo*)')
    for op in range(10):
        handler = common[op]
        words, reads = _scan(command, handler)
        width = max([words] + [w + 1 for w, _ in reads] + [1])
        table[op] = {'length': width, 'handlers': [handler],
                     'words': [[(m, None) for w, m in reads if w == k] or [('Command_00', None)]
                               for k in range(width)]}
    for index, length in enumerate(lengths):
        op = index + 10
        scans = [_scan(action, primary[index]), _scan(action, skip[index])]
        reads = sorted(set(r for _, rs in scans for r in rs))
        if op in OVERRIDES:
            words = OVERRIDES[op]
            if len(words) != length:
                raise ValueError(f'command {op} override disagrees with original length')
            for word, member in reads:
                if word < length and not any(m == member for m, _ in words[word]) and \
                        (op, word, member) not in RAW_SECONDARY:
                    if not (op == 38 and member == 'pseudo_random_sfx_1'):
                        raise ValueError(f'command {op} read {member}@{word} missing from override')
        else:
            if any(words != length for words, _ in scans if words) or \
                    any(word >= length and (op, 0, member) not in RAW_SECONDARY
                        for word, member in reads):
                raise ValueError(f'command {op} handlers disagree with length {length}')
            words = []
            for k in range(length):
                used = []
                for word, member in reads:
                    if word == k and member not in used:
                        used.append(member)
                words.append([(m, None) for m in used] or [('Command_00', None)])
        table[op] = {'length': length, 'handlers': [primary[index], skip[index]],
                     'words': words}
    entries, pointers = [], []
    for op, row in table.items():
        for k, readers in enumerate(row['words']):
            first = readers[0][0]
            # Every word 0 also carries the dispatch opcode.
            if k == 0 and first != 'Command_00':
                entries.append((op, 0, 'Command_00', 'code'))
            for member, _ in readers[:1]:
                for name, is_pointer, width in fields[members[member]]:
                    if is_pointer:
                        pointers.append((op, k, member, name))
                    else:
                        entries.append((op, k, member, name))
            for member, _ in readers[1:]:
                if (op, k, member) in RAW_SECONDARY:
                    continue
                for name, is_pointer, width in fields[members[member]]:
                    entries.append((op, k, member, name))
    return table, entries, pointers


# Item handlers whose cursor movement depends on a sub-opcode in the data.
# The native item decoder rejects them until a supported article needs one.
ITEM_DATA_DEPENDENT = {16: 'it_8027978C'}
_item_token = re.compile(r'NEXT_CMD\(\s*cmd\s*\)|\+\+cmd->x8\.u\b|x8\.u->(\w+)\.(\w+)'
                         r'|\(\(\s*(u8|u16|s16)\s*\*\s*\)\s*cmd->x8\.u\s*\)\s*\[\s*(\d)\s*\]'
                         r'|\*\s*\(\s*u32\s*\*\s*\)\s*cmd->x8\.u')


def _item_scan(text, name):
    body, _ = definition(text, name)
    word, reads, raws = 0, [], []
    for match in _item_token.finditer(body[body.index('{'):]):
        token = match.group(0)
        if token.startswith('NEXT') or token.startswith('++'):
            word += 1
        elif match[1]:
            reads.append((word, match[1]))
        elif match[3]:
            width = 1 if match[3] == 'u8' else 2
            raws.append((word, width, int(match[4])))
        else:
            raws.append((word, 4, 0))
    return word, reads, raws


def item_layout(root=ROOT):
    """Item script opcodes: lbcommand.c 0..9 and itanimlist.c it_803F22A8 10..25.

    Handlers also read some words through u8/u16/s16/u32 casts of the cell;
    those raw reads are listed per word so the decoder can place the
    original bytes where the host cell exposes them."""
    text = (root / ITEM).read_text()
    command = (root / COMMAND).read_text()
    members, fields = _structs((root / TYPES).read_text())
    handlers = _octal_list(text, 'ItCmd it_803F22A8[16]')
    dispatch, _ = definition(text, 'it_802799E4')
    if len(handlers) != 16 or 'cmd->x8.u->unk0.opcode' not in dispatch or 'opcode -= 10' not in dispatch:
        raise ValueError('original item command dispatch changed')
    common = _octal_list(command, 'void (*lbCommand_803B9840[16])(CommandInfo*)')
    table = {}
    for op in range(26):
        if op in ITEM_DATA_DEPENDENT:
            if handlers[op - 10] != ITEM_DATA_DEPENDENT[op]:
                raise ValueError(f'item command {op} handler changed')
            continue
        if op < 10:
            words, reads = _scan(command, common[op])
            raws = []
        else:
            words, reads, raws = _item_scan(text, handlers[op - 10])
        width = max([words] + [w + 1 for w, _ in reads] + [w + 1 for w, _, _ in raws] + [1])
        table[op] = {'length': width, 'handler': common[op] if op < 10 else handlers[op - 10],
                     'reads': sorted(set(reads)), 'raws': sorted(set(raws))}
    entries, pointers, raws = [], [], []
    for op, row in table.items():
        entries.append((op, 0, 'unk0', 'opcode'))
        for word, member in row['reads']:
            for name, is_pointer, _ in fields[members[member]]:
                (pointers if is_pointer else entries).append((op, word, member, name))
        raws += [(op, word, width, index) for word, width, index in row['raws']]
    return table, entries, pointers, raws


def generate(out, root=ROOT):
    table, entries, pointers = layout(root)
    lengths = [table[op]['length'] if op in table else 0 for op in range(64)]
    lines = ['/* Generated by build_commands.py from ftaction.c, lbcommand.c and lb/types.h. */',
             '#include <string.h>', '#include <melee/lb/types.h>',
             'void native_command_field(unsigned, unsigned, const CmdUnion*);',
             'void native_command_pointer(unsigned, unsigned);',
             'const unsigned char native_command_length[64] = {' +
             ','.join(map(str, lengths)) + '};',
             'void native_command_layout_init(void)', '{', '    CmdUnion u;']
    for op, k, member, name in entries:
        lines.append(f'    memset(&u, 0, sizeof u); u.{member}.{name} = -1; '
                     f'native_command_field({op}, {k}, &u);')
    for op, k, member, name in pointers:
        lines.append(f'    native_command_pointer({op}, {k}); /* {member}.{name} */')
    lines.append('}')
    item_table, item_entries, item_pointers, item_raws = item_layout(root)
    lines += ['void native_item_command_field(unsigned, unsigned, const CmdUnion*);',
              'void native_item_command_pointer(unsigned, unsigned);',
              'void native_item_command_raw(unsigned, unsigned, unsigned, unsigned);',
              'const unsigned char native_item_command_length[64] = {' +
              ','.join(str(item_table[op]['length']) if op in item_table else '0' for op in range(64)) + '};',
              'void native_item_command_layout_init(void)', '{', '    CmdUnion u;']
    for op, k, member, name in dict.fromkeys(item_entries):
        lines.append(f'    memset(&u, 0, sizeof u); u.{member}.{name} = -1; '
                     f'native_item_command_field({op}, {k}, &u);')
    for op, k, member, name in dict.fromkeys(item_pointers):
        lines.append(f'    native_item_command_pointer({op}, {k}); /* {member}.{name} */')
    for op, k, width, index in item_raws:
        lines.append(f'    native_item_command_raw({op}, {k}, {width}, {index});')
    lines.append('}')
    path = Path(out) / 'command_layout.c'
    path.write_text('\n'.join(lines) + '\n')
    report = {str(op): {'length': row['length'], 'handlers': row['handlers'],
                        'words': [[m for m, _ in readers] for readers in row['words']]}
              for op, row in table.items()}
    report['item'] = {str(op): {'length': row['length'], 'handler': row['handler'],
                                'reads': row['reads'], 'raws': row['raws']}
                      for op, row in item_table.items()}
    (Path(out) / 'command_layout.json').write_text(json.dumps(report, indent=1) + '\n')
    return [str(path)], [ACTION, COMMAND, ITEM, TYPES, 'research/target-test/native/build_commands.py']


if __name__ == '__main__':
    import sys
    print(generate(sys.argv[1] if len(sys.argv) > 1 else '.'))
