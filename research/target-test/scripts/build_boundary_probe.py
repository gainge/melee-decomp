#!/usr/bin/env python3
"""Build a disposable boundary probe from an already verified baseline build."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import struct

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / 'research/target-test'

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--writer-control', action='store_true', help='Build the version 3 same-layout writer control experiment')
    p.add_argument('--ring', action='store_true', help='Use the version 2 bounded ring writer')
    p.add_argument('--resume', action='store_true', help='Resume only the exact prepared probe after compiler approval')
    a = p.parse_args()
    if a.writer_control: a.ring = True
    include = BASE / 'scripts/instrumentation' / ('boundary_control.inc' if a.writer_control else 'boundary_ring.inc' if a.ring else 'boundary.inc')
    if a.output.exists() and not a.resume: p.error('output must not exist; preserve prior builds')
    dol = a.baseline / 'build/GALE01/main.dol'
    if hashlib.sha1(dol.read_bytes()).hexdigest() != '08e0bf20134dfcb260699671004527b2d6bb1a45':
        p.error('baseline DOL mismatch')
    for tree in ('src', 'extern', 'config'):
        expected = {f.relative_to(ROOT / tree): digest(f) for f in (ROOT / tree).rglob('*') if f.is_file()}
        actual = {f.relative_to(a.baseline / tree): digest(f) for f in (a.baseline / tree).rglob('*') if f.is_file()}
        if expected != actual: p.error('baseline source mismatch: ' + tree)
    if not a.resume: shutil.copytree(a.baseline, a.output)
    source = a.output / 'src/melee/gm/gmscene.c'
    original = (a.baseline / 'src/melee/gm/gmscene.c').read_text()
    marker = '            HSD_PerfSetCPUTime();'
    assert original.count(marker) == 1
    hook = 'tt_observe_boundary' if a.writer_control else 'tt_capture_boundary'
    patched = original.replace(marker, '            '+hook+'();\n' + marker)
    insertion = 'static u64 gm_803DA888[8] = {'
    patched = patched.replace(insertion, '#include "tt_boundary.inc"\n\n' + insertion)
    if a.resume:
        assert source.read_text() == patched, 'prepared probe source mismatch'
        assert digest(source.parent / 'tt_boundary.inc') == digest(include)
        for tree in ('src', 'extern', 'config'):
            expected = {f.relative_to(a.baseline / tree): digest(f) for f in (a.baseline / tree).rglob('*') if f.is_file()}
            actual = {f.relative_to(a.output / tree): digest(f) for f in (a.output / tree).rglob('*') if f.is_file() and f != source.parent / 'tt_boundary.inc'}
            if tree == 'src': expected[source.relative_to(a.output / tree)] = hashlib.sha256(patched.encode()).hexdigest()
            assert actual == expected, 'prepared source tree mismatch: ' + tree
    else:
        source.write_text(patched)
    shutil.copy2(include, source.parent / 'tt_boundary.inc')
    result = subprocess.run([str(ROOT / '.venv/bin/ninja'), '-j', '16', 'build/GALE01/main.dol'], cwd=a.output, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (a.output / 'boundary-build.log').write_text(result.stdout)
    print(result.stdout[-6000:])
    if result.returncode: raise SystemExit(result.returncode)
    nm = a.output / 'build/binutils/powerpc-eabi-nm'
    symbols = subprocess.check_output([str(nm), '-n', str(a.output / 'build/GALE01/main.elf')], text=True)
    (a.output / 'boundary-symbols.txt').write_text(symbols)
    addresses = {}
    for line in symbols.splitlines():
        parts = line.split()
        if len(parts) == 3:
            addresses.setdefault(parts[2], []).append(int(parts[0], 16))
    assert len(addresses.get('tt_boundary', [])) == 1
    code_address = addresses[hook][0] + 4
    image = (a.output / 'build/GALE01/main.dol').read_bytes()
    for i in range(7):
        off = struct.unpack_from('>I', image, i * 4)[0]
        address = struct.unpack_from('>I', image, 0x48 + i * 4)[0]
        size = struct.unpack_from('>I', image, 0x90 + i * 4)[0]
        if address <= code_address < address + size:
            code_word = struct.unpack_from('>I', image, off + code_address - address)[0]
            break
    else: raise RuntimeError('identity instruction outside DOL text')
    report = {'ring_capacity': 64 if a.ring else None, 'control_address': addresses['tt_ring_control'][0] if a.ring else None, 'code_address': code_address, 'code_word': code_word, 'schema_version': 1, 'status': 'build_only', 'boundary': 'post-GObj/post-scene-counters/pre-CPU-time/pre-render', 'record_address': addresses['tt_boundary'][0], 'record_words': 64, 'dol_sha256': digest(a.output / 'build/GALE01/main.dol'), 'include_sha256': digest(source.parent / 'tt_boundary.inc'), 'patched_source_sha256': digest(source), 'runtime_validated': False}
    sized = subprocess.check_output([str(nm), '-S', str(a.output / 'build/GALE01/main.elf')], text=True)
    checks = []
    check_names = {'tt_capture_boundary', 'gm_801A4D34'}
    if a.writer_control: check_names |= {'tt_sample_record', 'tt_observe_boundary'}
    for line in sized.splitlines():
        parts = line.split()
        if len(parts) != 4 or parts[3] not in check_names: continue
        start, length = int(parts[0],16), int(parts[1],16)
        for j in range(7):
            off = struct.unpack_from('>I', image, j*4)[0]
            addr = struct.unpack_from('>I', image, 0x48+j*4)[0]
            size = struct.unpack_from('>I', image, 0x90+j*4)[0]
            if addr <= start and start+length <= addr+size:
                checks.append({'name':parts[3], 'address':start, 'words':list(struct.unpack('>'+str(length//4)+'I', image[off+start-addr:off+start-addr+length]))})
                break
    assert len(checks) == len(check_names)
    report['code_checks'] = checks
    report['record_schema'] = 3 if a.writer_control else 2 if a.ring else 1
    if a.writer_control:
        report['writer_control'] = {name:addresses[name][0] for name in ['tt_trial','tt_start','tt_endpoint']}
    (a.output / 'boundary-build.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))

if __name__ == '__main__': main()
