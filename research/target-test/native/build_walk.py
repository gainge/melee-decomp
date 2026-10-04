"""Source-backed common walking command resumption on animation changes."""
from sdk_math import definition, enter


def generate_walk(root, out):
    source = 'src/melee/ft/ftaction.c'
    original = (root / source).read_text()
    commands = out / 'wait_command.c'
    with commands.open('a') as stream:
        for name in ('ftAction_80072E24', 'ftAction_8007296C'):
            body, line = definition(original, name)
            stream.write(f'#line {line} "{source}"\n{body}\n')
        # Original resume dispatch deliberately skips footsteps and rumble.
        # Other resume events remain explicit traps until their handlers are
        # compiled.
        stream.write('static FtCmd ftAction_803C07AC[49] = {\n'
                     ' [0 ... 48] = native_unsupported_fighter_command,\n'
                     ' [33] = ftAction_8007296C, [44] = ftAction_80072E24 };\n')
        body, line = definition(original, 'ftAction_80073354')
        original = '                eventCode =\n                    gmScriptEventCast(cmd->x8.u, gmScriptEventDefault)->opcode;'
        if body.count(original) != 1:
            raise ValueError('original command resume dispatch changed')
        body = body.replace(original, '                native_script_check_cursor(cmd->x8.u);\n' + original)
        stream.write(f'#line {line} "{source}"\n{body}\n')
