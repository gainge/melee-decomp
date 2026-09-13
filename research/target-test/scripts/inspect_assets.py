#!/usr/bin/env python3
"""Hash user-supplied extracted assets and inspect DAT tables without relocating.

This identifies archive roots, not geometry or animation semantics. No game data
is embedded in its JSON output. Supply an extracted filesystem, not an ISO/RVZ.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

EXPECTED_DOL_SHA1 = "08e0bf20134dfcb260699671004527b2d6bb1a45"


def parse_dat(data):
    if len(data) < 32:
        raise ValueError("truncated DAT header")
    size, body_size, relocations, public_count, extern_count = struct.unpack_from(
        ">5I", data)
    if size != len(data):
        raise ValueError("DAT size mismatch")
    reloc_start = 32 + body_size
    public_start = reloc_start + 4 * relocations
    extern_start = public_start + 8 * public_count
    strings = extern_start + 8 * extern_count
    if strings > size:
        raise ValueError("DAT tables extend beyond file")
    for i in range(relocations):
        offset = struct.unpack_from(">I", data, reloc_start + i * 4)[0]
        if offset + 4 > body_size:
            raise ValueError("relocation slot outside data body")

    def table(start, count, external=False):
        entries = []
        for i in range(count):
            offset, name_offset = struct.unpack_from(">2I", data, start + i * 8)
            if offset >= body_size and not (external and offset == 0xffffffff):
                raise ValueError("symbol offset outside data body")
            name_start = strings + name_offset
            if name_start >= size:
                raise ValueError("symbol name outside string table")
            end = data.find(b"\0", name_start)
            if end < 0:
                raise ValueError("unterminated symbol name")
            entries.append({"name": data[name_start:end].decode("ascii", errors="replace"),
                            "data_offset": offset})
        return entries

    return {"file_size": size, "data_size": body_size,
            "relocation_count": relocations,
            "version_hex": data[20:24].hex(),
            "public_symbols": table(public_start, public_count),
            "external_symbols": table(extern_start, extern_count, True)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--dol", type=Path, help="Default: ROOT/sys/main.dol")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.root.is_dir():
        parser.error("--root must be an extracted filesystem directory")
    dol = args.dol or args.root / "sys" / "main.dol"
    report = {"schema_version": 1, "expected_dol_sha1": EXPECTED_DOL_SHA1,
              "dol": {"status": "missing"}, "assets": [],
              "limits": "DAT table inspection only; does not decode collision, joints, or animation"}
    if dol.is_file():
        digest = hashlib.sha1(dol.read_bytes()).hexdigest()
        report["dol"] = {"sha1": digest, "status": "match" if digest == EXPECTED_DOL_SHA1 else "mismatch"}
    for path in sorted(args.root.rglob("*")):
        if not path.is_file() or path.suffix.lower() != ".dat":
            continue
        data = path.read_bytes()
        entry = {"path": path.relative_to(args.root).as_posix(),
                 "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        try:
            entry["archive"] = parse_dat(data)
        except ValueError as exc:
            entry["inspection_error"] = str(exc)
        report["assets"].append(entry)
    payload = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload)
    else:
        print(payload, end="")
    return 2 if report["dol"]["status"] != "match" else 0


if __name__ == "__main__":
    raise SystemExit(main())
