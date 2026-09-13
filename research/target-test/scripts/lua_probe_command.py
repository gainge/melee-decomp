#!/usr/bin/env python3
"""Send one command to the isolated running Lua qualification adapter."""
import argparse
import json
from pathlib import Path
import time

BASE = Path(__file__).resolve().parents[1] / 'local/lua-qualification/runtime/User/Research'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', choices=['lua-qualification','boundary-r21','ring-r21','writer-r21'], default='lua-qualification')
    parser.add_argument('action', choices=['input', 'pulse', 'save', 'load', 'stop', 'trial', 'writer'])
    parser.add_argument('arguments', nargs='*')
    args = parser.parse_args()
    directory = BASE.parents[3] / args.experiment / 'runtime/User/Research'
    command = directory / 'command.txt'
    prior = command.read_text().split() if command.exists() else []
    seq = int(prior[0]) + 1 if prior else 1
    command.write_text(' '.join([str(seq), args.action, *args.arguments]) + '\n')
    print(json.dumps({'command_id': seq, 'action': args.action, 'arguments': args.arguments}))
    # Brief acknowledgment wait, not an emulator performance measurement.
    for _ in range(30):
        time.sleep(0.1)
        trace = directory / 'trace.jsonl'
        if not trace.exists():
            continue
        with trace.open('rb') as stream:
            stream.seek(max(0, trace.stat().st_size - 200000))
            lines = stream.read().split(b'\n')
        for line in lines:
            try:
                row = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if row.get('event') == 'command' and row.get('id') == seq:
                print(json.dumps(row)); return
    raise SystemExit('No command acknowledgment within 3 seconds; inspect runtime before retry')


if __name__ == '__main__':
    main()
