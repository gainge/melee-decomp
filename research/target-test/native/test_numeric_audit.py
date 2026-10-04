#!/usr/bin/env python3
"""Gate: every native compile of original source handles the original numerics.

Audits the skeleton build's recorded compile commands and each registered
standalone compile (numeric_audit.STANDALONE) against the original objects, and
fails when a native script force-includes host.h without being registered.
"""
import argparse
import json
from pathlib import Path
import re
import sys
import tempfile

import numeric_audit

HERE = Path(__file__).resolve().parent


def unregistered():
    known = set(numeric_audit.STANDALONE) | {'build_skeleton.py'}
    return [path.name for path in sorted(HERE.glob('*.py'))
            if re.search(r"'-include',\s*str\([^)]*host\.h", path.read_text())
            and path.name not in known]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    missing = unregistered()
    if missing:
        sys.exit(f'register these host.h compiles in numeric_audit.STANDALONE: {missing}')
    with tempfile.TemporaryDirectory(prefix='btt-numeric-') as temp:
        unexpected, allowed, stale, checked = numeric_audit.check(
            numeric_audit.groups(args.executable.parent, temp))
    report = dict(schema='btt.numeric-audit.v1', checked=dict(checked), allowlisted=len(allowed),
                  stale_allowlist=stale, failures=unexpected)
    if args.report:
        args.report.write_text(json.dumps(report, indent=1))
    print(json.dumps(dict(checked=dict(checked), allowlisted=len(allowed),
                          stale_allowlist=len(stale), failures=len(unexpected))))
    for f in unexpected:
        print(f"FAIL [{f['build']}] {f['origin']} {f['function']}: {f['original_vs_native']}")
    for key in stale:
        print(f'STALE allowlist entry: {key}')
    sys.exit(1 if unexpected or stale else 0)


if __name__ == '__main__':
    main()
