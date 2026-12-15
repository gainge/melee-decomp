"""Action-state comments for verified Lua input tables.

Each comment names an action the fighter starts, in the form the run viewer
shows, with the scene tick and in-game timer it starts on:

    -- AttackAirHi (68) tick: 99 [0.00]
    {"sticks", 1, 49, 126, 143, 206},

The states come from the export's own independent replay in Dolphin, so they
describe the table as it plays, registered extra codes included. A comment sits
above the command whose frames contain the start: on its first frame when the
new input begins it, or on a later tick while that input is held (a jump squat
ending, a landing). Comments never change the table: the annotated text must
parse to exactly the same commands.
"""
from __future__ import annotations

import struct

from lua_inputs import TOKEN, parse_table
from run_view import centiseconds, motion_names
from trace_core import reference_core

LEGEND = ('Comments above inputs: action starts in the independent replay, '
          'as <action> tick: <scene tick> [<in-game timer>].')


def clock(seconds, subframes):
    """The in-game timer as the viewer shows it, in the score's units."""
    cs = centiseconds(seconds, subframes)
    return f'{cs // 100}.{cs % 100:02d}'


def _animation_frame(core):
    return struct.unpack('>f', bytes.fromhex(core['animation']))[0]


def action_starts(commands, samples, first_tick, fighter):
    """Every action the fighter starts while the table plays: (frame, tick,
    action, label, timer), with table frame 1 consumed on `first_tick`."""
    names = motion_names(fighter)
    starts_of_commands, frame = set(), 1
    for command in commands:
        starts_of_commands.add(frame)
        frame += command[1]
    last_frame = frame - 1
    cores = {row['tick']: reference_core(row) for row in samples}
    found = []
    for tick in sorted(cores):
        frame = tick - first_tick + 1
        if not 1 <= frame <= last_frame or tick - 1 not in cores:
            continue
        now, before = cores[tick], cores[tick - 1]
        entered = now['action'] != before['action']
        # Re-entering the same state (a second up air) keeps its id; its
        # animation starts over and advances, and a new input begins it. A
        # looping animation wraps to zero while its input is held instead.
        if not entered:
            entered = (_animation_frame(now) < _animation_frame(before) - 0.5
                       and _animation_frame(now) >= 0.5 and frame in starts_of_commands)
        if entered:
            action = now['action']
            name = names.get(str(action))
            found.append({'frame': frame, 'tick': tick, 'action': action,
                          'label': f'{name} ({action})' if name else f'motion {action}',
                          'timer': clock(now['timer_seconds'], now['timer_subframes'])})
    return found


def annotate(text, starts):
    """`text` with each start's comment above the command whose frames hold it."""
    table = parse_table(text)
    commands = table[0]
    # Locate each command's opening brace with the parser's own tokenizer, so
    # braces inside comments or strings are never mistaken for commands. The
    # `pre = {` field opens after '='; its commands precede run start.
    braces, depth, previous = [], 0, None
    for match in TOKEN.finditer(text):
        token = match.group()
        if token.isspace() or token.startswith('--'):
            continue
        if token == '{':
            depth += 1
            if depth == 2 and previous != '=':
                braces.append(match.start())
        elif token == '}':
            depth -= 1
        previous = token
    if len(braces) != len(commands):
        raise ValueError('could not locate every input command')
    spans, frame = [], 1
    for command in commands:
        spans.append((frame, frame + command[1] - 1))
        frame += command[1]
    notes = {}
    for start in starts:
        index = next(i for i, (lo, hi) in enumerate(spans) if lo <= start['frame'] <= hi)
        notes.setdefault(index, []).append(f"-- {start['label']} tick: {start['tick']} [{start['timer']}]")
    out, cursor = [], 0
    for index, position in enumerate(braces):
        if index not in notes:
            continue
        line = text.rfind('\n', 0, position) + 1
        if line < cursor:
            raise ValueError('two annotated commands share a line')
        indent = text[line:position] if not text[line:position].strip() else ''
        out.append(text[cursor:line])
        out.append(''.join(indent + note + '\n' for note in notes[index]))
        cursor = line
    out.append(text[cursor:])
    annotated = ''.join(out)
    if parse_table(annotated) != table:
        raise ValueError('annotations changed the input table')
    return annotated
