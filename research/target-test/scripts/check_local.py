#!/usr/bin/env python3
"""Check a checkout's untracked game data against hashes the repository already tracks.

Run after moving `research/target-test/local/` (and the user's DOL) to a new host,
before the first gate. It reads only; nothing is written.

- the essential `local/` entries ([local data](../local-data-manifest.md)) exist;
- `local/extracted/files` matches `manifests/assets.json`;
- every ratchet case in `native/coverage/ratchet-floors.json` is the exact case file
  its floor was measured on, and the in-checkout artifacts it pins (recording, boot
  movie, recipes, Dolphin reference, memory card, configuration, pinned Windows
  Dolphin executable) match their hashes;
- `orig/GALE01/sys/main.dol` is the expected DOL.

Recorded artifact paths name the checkout that recorded them, so any path containing
`research/target-test/` is looked up in this checkout (the rule
`dtm_intake.canonical` applies). The ISO lives outside the checkout and is not
checked. The Windows Dolphin pin only identifies the runtime that captured the
evidence, so a missing one warns instead of failing.

    .venv/bin/python research/target-test/scripts/check_local.py [--sizes-only]
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
MARKER = 'research/target-test/'

# (path under local/, what needs it). Only `gate` entries fail the check when missing.
ESSENTIAL = (
    ('extracted/files', 'gate'),
    ('css-dtm', 'gate'),
    ('recordings/runs', 'gate'),
    ('phase3', 'gate'),
    ('phase5', 'gate'),
    ('qualified-recipes', 'gate'),
    ('captures', 'gate'),
    ('dolphin-launcher/platform-numeric-02', 'gate'),
    ('native-root-audits/fighter-hit160-next171-independent-review-20260928T214229Z.json', 'gate'),
    ('routes', 'search'),
    ('search', 'search'),
    ('dolphin-stable', 'evidence identity'),
)
# Capture recipes are frozen by content under qualified-recipes/ (dtm_intake.verify).
FROZEN_ROLES = ('definitions', 'clock_recipe')
# Pinned for provenance; no native run reads them.
EVIDENCE_ONLY_ROLES = ('dolphin',)


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def sha1(path):
    return hashlib.sha1(Path(path).read_bytes()).hexdigest()


def locate(root, recorded):
    """The file a recorded artifact path names in this checkout, or None when it
    names something outside any checkout."""
    text = str(recorded).replace('\\', '/')
    marker = text.find(MARKER)
    return root / text[marker:] if marker >= 0 else None


class Report:
    def __init__(self):
        self.errors, self.warnings, self.notes = [], [], []

    def error(self, text):
        self.errors.append(text)

    def warn(self, text):
        self.warnings.append(text)

    def note(self, text):
        self.notes.append(text)


def check_layout(root, report):
    local = root / 'research/target-test/local'
    if local.is_symlink() and not local.exists():
        report.error(f'{local} is a dangling symlink to {local.readlink()}')
        return False
    if not local.is_dir():
        report.error(f'{local} is missing; copy the essential entries (devbox.md#move-the-data)')
        return False
    report.note(f"local/ is a {'symlink to ' + str(local.resolve()) if local.is_symlink() else 'plain directory'}")
    for entry, need in ESSENTIAL:
        if not (local / entry).exists():
            (report.error if need == 'gate' else report.warn)(f'missing local/{entry} (needed by the {need})')
    return True


def check_assets(root, report, sizes_only=False):
    manifest = json.loads((root / 'research/target-test/manifests/assets.json').read_text())
    base = root / 'research/target-test/local/extracted'
    bad = 0
    for asset in manifest['assets']:
        path = base / asset['path']
        if not path.is_file():
            report.error(f"asset missing: extracted/{asset['path']}")
            bad += 1
        elif path.stat().st_size != asset['size'] or (not sizes_only and sha256(path) != asset['sha256']):
            report.error(f"asset differs from manifests/assets.json: extracted/{asset['path']}")
            bad += 1
    report.note(f"assets: {len(manifest['assets']) - bad}/{len(manifest['assets'])} match"
                + (' (sizes only)' if sizes_only else ''))
    return manifest['expected_dol_sha1']


def check_cases(root, report, sizes_only=False):
    floors = json.loads((root / 'research/target-test/native/coverage/ratchet-floors.json').read_text())
    recipes = root / 'research/target-test/local/qualified-recipes'
    good, external, missing_evidence = 0, set(), set()
    for entry in floors['cases']:
        case_path = root / entry['case_file']
        if not case_path.is_file():
            report.error(f"{entry['id']}: case file missing: {entry['case_file']}")
            continue
        if sha256(case_path) != entry['case_sha256']:
            report.error(f"{entry['id']}: case file differs from its floor")
            continue
        ok = True
        for artifact in json.loads(case_path.read_text())['artifacts']:
            path = locate(root, artifact['path'])
            if artifact['role'] in FROZEN_ROLES and (recipes / artifact['sha256']).is_file():
                path = recipes / artifact['sha256']
            if path is None:
                external.add(artifact['role'])
                continue
            if not path.is_file():
                if artifact['role'] in EVIDENCE_ONLY_ROLES:
                    missing_evidence.add(str(path.relative_to(root)))
                    continue
                report.error(f"{entry['id']}: {artifact['role']} missing: {path.relative_to(root)}")
                ok = False
            elif not sizes_only and sha256(path) != artifact['sha256']:
                report.error(f"{entry['id']}: {artifact['role']} differs from its recorded hash: {path.relative_to(root)}")
                ok = False
        good += ok
    report.note(f"ratchet cases: {good}/{len(floors['cases'])} complete"
                + (' (presence only for artifacts)' if sizes_only else ''))
    if external:
        report.note(f"not checked (outside the checkout): {', '.join(sorted(external))}")
    for path in sorted(missing_evidence):
        report.warn(f'evidence-only artifact missing: {path}')


def check_dol(root, report, expected):
    dol = root / 'orig/GALE01/sys/main.dol'
    if not dol.is_file():
        report.error('orig/GALE01/sys/main.dol is missing (the original build and numeric audit need it)')
    elif sha1(dol) != expected:
        report.error(f'orig/GALE01/sys/main.dol SHA-1 {sha1(dol)} is not the expected {expected}')
    else:
        report.note('main.dol matches the expected SHA-1')


def check(root=ROOT, sizes_only=False):
    report = Report()
    if check_layout(root, report):
        expected = check_assets(root, report, sizes_only)
        check_cases(root, report, sizes_only)
    else:
        expected = json.loads((root / 'research/target-test/manifests/assets.json').read_text())['expected_dol_sha1']
    check_dol(root, report, expected)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--sizes-only', action='store_true',
                        help='skip content hashes: check presence (and asset sizes) only')
    args = parser.parse_args()
    report = check(sizes_only=args.sizes_only)
    for text in report.notes:
        print(f'ok    {text}')
    for text in report.warnings:
        print(f'warn  {text}')
    for text in report.errors:
        print(f'FAIL  {text}')
    print(f'{len(report.errors)} error(s), {len(report.warnings)} warning(s)')
    sys.exit(1 if report.errors else 0)


if __name__ == '__main__':
    main()
