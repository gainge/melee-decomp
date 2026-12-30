#!/usr/bin/env python3
"""Check every host header override against the GameCube semantics it restores.

For each struct build_host_headers.py reverses, the expected field values of a
set of integers are computed from the original declaration the way MWCC lays
it out (big-endian bytes, bit-fields from the most significant bit), and the
generated host declaration is compiled with the host compiler, overlaid on the
same integers and printed. Every text patch must still apply. No executable or
assets are involved.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import build_host_headers as hh  # noqa: E402
import toolchain  # noqa: E402

PATTERNS = (0x00000000, 0xFFFFFFFF, 0x00340414, 0x13800000, 0x12345678, 0x80000001, 0xA5C3F00F)


def original_fields(text, struct):
    """[(path, bits)] in MWCC allocation order (most significant first)."""
    match = re.search(rf'\bstruct {struct} \{{', text)
    body = text[match.end():hh._block(text, match.end() - 1) - 1]
    fields = []
    for member in hh._members(body):
        nested = re.fullmatch(r'struct (\w+) \{(.*)\} (\w+)', member)
        field = re.fullmatch(r'(\w+) (\w+) : (\d+)', member)
        plain = re.fullmatch(r'(\w+) (\w+)', member)
        if nested:
            fields += [(f'{nested.group(3)}.{path}', bits)
                       for path, bits in original_fields(f'struct {nested.group(1)} {{{nested.group(2)}}}',
                                                         nested.group(1))]
        elif field:
            fields.append((field.group(2), int(field.group(3))))
        else:
            fields.append((plain.group(2), 8 * hh._SIZES[plain.group(1)]))
    return fields


def check_struct(header, struct, failures):
    text = (ROOT / header).read_text()
    fields = original_fields(text, struct)
    width = sum(bits for _, bits in fields)
    generated = hh.reverse_bitfields(text, struct)
    start = re.search(rf'\bstruct {struct} \{{', generated)
    declaration = generated[start.start():hh._block(generated, start.end() - 1)]
    integer = {8: 'uint8_t', 16: 'uint16_t', 32: 'uint32_t', 64: 'uint64_t'}[width]
    values = [v & ((1 << width) - 1) for v in PATTERNS]
    prints = ''.join(f'printf("%u ", (unsigned) u.s.{path} & {(1 << bits) - 1}u);' for path, bits in fields)
    program = ('#include <stdint.h>\n#include <stdio.h>\n'
               'typedef uint8_t u8; typedef int8_t s8; typedef uint16_t u16; typedef int16_t s16;'
               'typedef uint32_t u32; typedef int32_t s32;\n'
               f'{declaration};\n'
               f'union U {{ struct {struct} s; {integer} i; }};\n'
               f'_Static_assert(sizeof(union U) == {width // 8}, "reversed size");\n'
               'int main(void) { union U u; '
               + ''.join(f'u.i = {v}u; {prints} printf("\\n");' for v in values) + ' return 0; }\n')
    with tempfile.TemporaryDirectory() as tmp:
        source, binary = Path(tmp) / 'check.c', Path(tmp) / 'check'
        source.write_text(program)
        subprocess.run([toolchain.DEFAULT_CC, '-std=gnu11', '-Wall', '-Werror', str(source), '-o', str(binary)],
                       check=True, capture_output=True, text=True)
        rows = subprocess.run([str(binary)], check=True, capture_output=True, text=True).stdout.splitlines()
    for value, row in zip(values, rows):
        shift, expected = width, []
        for _, bits in fields:
            shift -= bits
            expected.append((value >> shift) & ((1 << bits) - 1))
        actual = [int(x) for x in row.split()]
        if actual != expected:
            failures.append(f'{struct} 0x{value:0{width // 4}x}: host {actual} != GameCube {expected}')
    return dict(header=header, struct=struct, fields=len(fields), bits=width, patterns=len(values))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--executable', type=Path, help='unused; accepted from gate.py')
    parser.add_argument('--asset-root', type=Path, help='unused; accepted from gate.py')
    args = parser.parse_args()
    failures, checked = [], []
    for header, entry in hh.HEADERS.items():
        text = (ROOT / header).read_text()
        try:
            hh.apply(header, text)
        except ValueError as error:
            failures.append(str(error))
        for struct, _ in entry.get('reverse_bitfields', ()):
            checked.append(check_struct(header, struct, failures))
    report = dict(schema='btt.host-headers-test.v1', headers=list(hh.HEADERS),
                  reversed=checked, failures=failures, passed=not failures)
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if not failures else 1


if __name__ == '__main__':
    sys.exit(main())
