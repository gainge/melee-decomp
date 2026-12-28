#!/usr/bin/env python3
"""No dynamics chain that gameplay reads is skipped (chains_native.c).

The native rule keeps a fighter's chain when a hurt capsule, a body-collision joint, a part named
by code or an item's part rides on it. What it cannot see from the fighter is which parts the
moves' hitboxes and effects use, so every archive's motion scripts are walked here:

- in every fighter archive, a part a script puts a hitbox on lies on a chain only if a hurt
  capsule of the archive lies on that chain too;
- on the build, each registered fighter's chains are judged as the archive says, no script hitbox,
  hurt capsule, body-collision part or script effect is on a skipped one, and the chains kept are
  the ones listed in KEPT;
- a run whose chains with riders are skipped by force stops at once, so a position asked of a
  skipped chain cannot pass for a gameplay value.

Skips without the extracted assets or cases.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'research/target-test/scripts'))
from inspect_fighter_data import Archive  # noqa: E402
import route as R  # noqa: E402
from definitions import FIGHTERS  # noqa: E402
from prepare_wait import _command_lengths  # noqa: E402
from test_command_decode import kinds  # noqa: E402

# The fighters with a chain gameplay reads: Fox's tail, Jigglypuff's tuft, Mewtwo's tail.
KEPT = {'fox', 'jigglypuff', 'mewtwo'}
EFFECT, HITBOX, CALL, GOTO = 10, 11, 5, 7
STOP = b'position asked of a skipped dynamics chain'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def script_parts(archive, start, lengths):
    """[(opcode, part, whether by common number)] of a script's hitboxes and effects, its calls followed."""
    found, seen, ahead = [], set(), [start]
    while ahead:
        at = ahead.pop()
        while at not in seen:
            seen.add(at)
            word, = archive.read(at, 'I')
            opcode = word >> 26
            require(opcode in lengths, f'unknown script command {opcode}')
            if opcode == HITBOX:
                found.append((opcode, word >> 11 & 0xff, bool(word >> 10 & 1)))
            elif opcode == EFFECT:
                found.append((opcode, word >> 18 & 0xff, bool(word >> 17 & 1)))
            elif opcode in (CALL, GOTO) and at + 4 in archive.relocations:
                ahead.append(archive.pointer(at + 4))
            if opcode in (0, 6, GOTO):
                break
            at += 4 * lengths[opcode]
    return found


def common_parts(root):
    """{fighter kind: the part each common part number stands for} (PlCo.dat)."""
    common = Archive((root / 'PlCo.dat').read_bytes())
    table = common.pointer(common.public('ftLoadCommonData') + 16)
    out = {}
    for kind in range(33):
        if table + 4 * kind in common.relocations:
            out[kind] = list(common.span(common.pointer(common.pointer(table + 4 * kind) + 4), 0x36))
    return out


def survey(root):
    """{archive name: kind, chains (their parts), hurt parts, script hitbox parts, script effect parts}."""
    known, common, lengths, out = kinds(), common_parts(root), _command_lengths(), {}
    for path in sorted(root.glob('Pl??.dat')):
        archive = Archive(path.read_bytes())
        roots = [s for s in archive.info['public_symbols'] if s['name'] in known]
        if len(roots) != 1:
            continue
        (kind, rows), at = known[roots[0]['name']], roots[0]['data_offset']
        found, table = set(), archive.pointer(at + 0xC)
        for row in range(rows):
            if table + 24 * row + 12 in archive.relocations:
                found.update(script_parts(archive, archive.pointer(table + 24 * row + 12), lengths))
        part = lambda number, shared: common[kind][number] if shared and number < 0x36 else number
        chains = []
        if at + 0x2C in archive.relocations:
            dynamics = archive.pointer(at + 0x2C)
            for i in range(archive.read(dynamics, 'I')[0]):
                template = archive.pointer(dynamics + 4) + 24 * i
                first, _, count = archive.read(template, 'III')
                chains.append(set(range(first, first + count)))
        hurt = archive.pointer(at + 0x30)
        count, inits = archive.read(hurt, 'I')[0], archive.pointer(hurt + 4)
        out[path.name] = {
            'kind': kind, 'chains': chains,
            'hurt': {archive.read(inits + 40 * i, 'I')[0] for i in range(count)},
            'hit': {part(n, shared) for opcode, n, shared in found if opcode == HITBOX},
            'effect': {part(n, shared) for opcode, n, shared in found if opcode == EFFECT},
            'body': set(archive.read(archive.pointer(at + 0x44), '6h')) if at + 0x44 in archive.relocations else set()}
    return out


def judged(executable, root, name, mode, ticks=4):
    """The native verdicts of a fighter's chains after a few ticks: ([(kept, parts)], how the run ended)."""
    floors = json.loads((HERE / 'coverage/ratchet-floors.json').read_text())['cases']
    case = next((ROOT / c['case_file'] for c in floors if c['setup']['fighter'] == FIGHTERS[name].kind), None)
    if case is None or not case.is_file():
        return None
    origin = R.Origin(case)
    with R.RouteSession(executable, root, origin) as session:
        raw = Path(session._directory.name) / 'chains.raw'
        raw.write_bytes(origin.transport(R.Route(origin.id, origin.recorded.pads[:ticks])))
        run = subprocess.run(session.command(raw, ticks), cwd=ROOT, env=dict(session.environment, BTT_CHAINS=mode),
                             capture_output=True, timeout=120)
    rows = re.findall(rb'dynamics chain: kind (\d+) kept (\d) parts((?: \d+)*)', run.stderr)
    return [(kept == b'1', set(map(int, parts.split()))) for kind, kept, parts in rows
            if int(kind) == FIGHTERS[name].kind], run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if not (args.asset_root / 'PlCo.dat').is_file():
        print(json.dumps({'skipped': True, 'reason': f'no extracted fighter archives under {args.asset_root}'}))
        return
    archives = survey(args.asset_root)
    require(len(archives) >= 27, 'fighter archives missing')
    for name, row in archives.items():
        for chain in row['chains']:
            require(not chain & row['hit'] or chain & row['hurt'],
                    f"{name}: a script puts a hitbox on parts {sorted(chain & row['hit'])} of a chain with no hurt capsule")
    by_kind = {row['kind']: row for row in archives.values()}

    def check(name):
        found = judged(args.executable, args.asset_root, name, 'report')
        if found is None:
            return name, None
        verdicts, run = found
        require(run.returncode == 0, f'{name}: {run.stderr[-300:]!r}')
        row = by_kind[FIGHTERS[name].kind]
        require(len(verdicts) == len(row['chains']), f"{name}: {len(verdicts)} chains judged of {len(row['chains'])}")
        for (kept, parts), chain in zip(verdicts, row['chains']):
            require(chain <= parts, f'{name}: chain parts {sorted(chain)} are not the ones judged, {sorted(parts)}')
            for what in ('hit', 'hurt', 'body', 'effect'):
                require(kept or not parts & row[what], f'{name}: {what} parts {sorted(parts & row[what])} on a skipped chain')
        keeps = any(kept for kept, _ in verdicts)
        require(keeps == (name in KEPT), f'{name}: chains kept changed; check what rides on them and update KEPT')
        if keeps:
            _, run = judged(args.executable, args.asset_root, name, 'skip')
            require(run.returncode != 0 and STOP in run.stdout + run.stderr,
                    f'{name}: a chain with riders was skipped and the run went on')
        return name, [(kept, len(parts)) for kept, parts in verdicts]

    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        rows = dict(pool.map(check, FIGHTERS))
    ran = {name: row for name, row in rows.items() if row is not None}
    summary = {'archives': len(archives), 'archives_with_chains': sum(bool(r['chains']) for r in archives.values()),
               'fighters_run': len(ran), 'chains_judged': sum(map(len, ran.values())),
               'chains_kept': sum(kept for row in ran.values() for kept, _ in row), 'without_a_case': sorted(set(rows) - set(ran))}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(dict(summary, schema='btt.chains.v1', chains=ran), indent=1) + '\n')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
