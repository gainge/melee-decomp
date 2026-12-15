"""Read and write the upstream input-table grammar as data.

A table may carry an optional `pre` field: commands for the ticks before the
table's first input, read backwards from run start by the patched input_runner
(lua-exports.md#pre-run-inputs). Its last frame is the tick before frame 1.
"""
import json
import re

TOKEN = re.compile(r'\s+|--[^\n]*|"[^"\\\n]*"|\x27[^\x27\\\n]*\x27|[0-9]+|[A-Za-z_][A-Za-z_0-9]*|[{},;=]')
SHAPES = {'idle': 2, 'up': 3, 'down': 3, 'left': 3, 'right': 3, 'sticks': 6, 'all': 7}
MAX_BYTES = 2_000_000
# Every Target Test table starts on scene tick 85, so only 84 earlier ticks exist.
PRE_LIMIT = 84


def parse_table(text, limit=10000):
    """The table's commands and its `pre` commands ([] when absent)."""
    if len(text) > MAX_BYTES:
        raise ValueError('input table exceeds 2 MB')
    tokens, offset = [], 0
    for match in TOKEN.finditer(text):
        if match.start() != offset:
            raise ValueError('input file contains unsupported Lua syntax')
        offset = match.end()
        token = match.group()
        if not token.isspace() and not token.startswith('--'):
            tokens.append(token)
    if offset != len(text):
        raise ValueError('input file contains unsupported Lua syntax')
    cursor = 0

    def take(expected=None):
        nonlocal cursor
        if cursor >= len(tokens):
            raise ValueError('truncated input table')
        token = tokens[cursor]
        cursor += 1
        if expected is not None and token != expected:
            raise ValueError(f'expected {expected!r} in input table')
        return token

    def command():
        take('{')
        row = []
        while True:
            token = take()
            if token[0] in ('"', "'"):
                row.append(token[1:-1])
            elif token.isdecimal():
                row.append(int(token))
            else:
                raise ValueError('input command must contain strings and integers')
            separator = take()
            if separator == '}':
                break
            if separator != ',':
                raise ValueError('invalid command separator')
        kind = row[0]
        if kind not in SHAPES or len(row) != SHAPES[kind]:
            raise ValueError(f'unsupported input command {kind!r}')
        if type(row[1]) is not int or not 1 <= row[1] <= limit:
            raise ValueError('invalid input duration')
        values = row[2:]
        if kind == 'all':
            if not isinstance(values[0], str) or any(b not in 'ABXYZLRS' for b in values[0]):
                raise ValueError('unsupported input buttons')
            values = values[1:]
        if any(type(v) is not int or not 0 <= v <= 255 for v in values):
            raise ValueError('stick values must be bytes')
        return row

    def separator():
        if cursor < len(tokens) and tokens[cursor] == ',':
            take(',')
        elif cursor < len(tokens) and tokens[cursor] != '}':
            raise ValueError('missing command separator')

    for token in ('local', 'inputs', '=', '{'):
        take(token)
    commands, pre, duration = [], None, 0
    while cursor < len(tokens) and tokens[cursor] != '}':
        if tokens[cursor] == 'pre':
            if pre is not None:
                raise ValueError('input table has more than one pre field')
            for token in ('pre', '=', '{'):
                take(token)
            pre = []
            while cursor < len(tokens) and tokens[cursor] != '}':
                pre.append(command())
                separator()
            take('}')
            if sum(row[1] for row in pre) > PRE_LIMIT:
                raise ValueError(f'pre-run inputs exceed the {PRE_LIMIT} ticks before run start')
        else:
            row = command()
            duration += row[1]
            if duration > limit:
                raise ValueError('input table exceeds route horizon limit')
            commands.append(row)
        separator()
    take('}')
    if cursor < len(tokens) and tokens[cursor] == ';':
        take(';')
    take('return')
    take('inputs')
    if cursor < len(tokens) and tokens[cursor] == ';':
        take(';')
    if cursor != len(tokens) or not commands:
        raise ValueError('expected one nonempty input table')
    return commands, pre or []


def parse(text, limit=10000):
    """The table's commands from run start; parse_table also returns `pre`."""
    return parse_table(text, limit)[0]


def rows(commands):
    return ['{' + ', '.join(json.dumps(value) for value in row) + '},' for row in commands]


def pre_field(pre):
    """`pre` as the last field of a table constructor; nothing when empty."""
    return ['pre = {', *rows(pre), '},'] if pre else []


def render(commands, pre=()):
    return '\n'.join(['local inputs = {', *rows(commands), *pre_field(pre), '};', 'return inputs', ''])


def with_pre(body, pre):
    """An InputSaver table `body` with `pre` added as its last field."""
    if not pre:
        return body
    if parse_table(body)[1]:
        raise ValueError('input table already has pre-run inputs')
    end = body.rstrip().rfind('}')
    head = body[:end].rstrip()
    lines = [head if head.endswith((',', '{')) else head + ',', *pre_field(pre)]
    result = '\n'.join(lines) + '\n' + body[end:]
    if parse_table(result) != (parse(body), [list(row) for row in pre]):
        raise ValueError('could not add pre-run inputs to the input table')
    return result
