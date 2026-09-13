#!/usr/bin/env python3
"""Bounded host experiments; no production edits or game files required.

Run from any directory. Output includes commands, diagnostics, and source hashes.
The fixed-width variant changes a temporary copy of ONE SDK header, not the repo.
It is an experiment, not a compatibility layer or a PowerPC correctness oracle.
"""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]


def run(command):
    try:
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                                timeout=30)
        return {"command": list(map(str, command)), "returncode": result.returncode,
                "stdout": result.stdout, "stderr": result.stderr}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": list(map(str, command)), "error": str(exc)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default="gcc", help="GCC-compatible host C compiler")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cc = shutil.which(args.cc)
    if not cc:
        parser.error(f"compiler not found: {args.cc}")
    sources = ["extern/dolphin/include/dolphin/types.h",
               "src/sysdolphin/baselib/random.c", "src/sysdolphin/baselib/archive.c",
               "src/melee/ft/ft_081B.c", "extern/dolphin/src/dolphin/mtx/vec.c"]
    report = {"schema_version": 1, "host": platform.platform(),
              "commit": run(["git", "rev-parse", "HEAD"])["stdout"].strip(),
              "compiler": run([cc, "--version"]),
              "source_sha256": {s: hashlib.sha256((ROOT / s).read_bytes()).hexdigest()
                                for s in sources}, "probes": []}
    with tempfile.TemporaryDirectory(prefix="target-test-") as temporary:
        work = Path(temporary)
        shim = work / "fixed-width" / "dolphin"
        shim.mkdir(parents=True)
        original = (ROOT / sources[0]).read_text()
        fixed = original.replace("typedef signed long s32;", "typedef signed int s32;")
        fixed = fixed.replace("typedef unsigned long u32;", "typedef unsigned int u32;")
        (shim / "types.h").write_text(fixed)
        report["temporary_header_changes"] = ["s32: signed long -> signed int",
                                              "u32: unsigned long -> unsigned int"]

        def compile_probe(name, text, inputs=(), fixed_width=False, extra=()):
            source = work / (name + ".c")
            executable = work / (name + (".exe" if platform.system() == "Windows" else ""))
            source.write_text(text)
            command = [cc, "-std=c11", "-O0", "-ffp-contract=off"]
            if fixed_width:
                command += ["-I" + str(shim.parent)]
            command += ["-Isrc", "-Iextern/dolphin/include", *extra, str(source),
                        *inputs, "-o", str(executable)]
            build = run(command)
            probe = {"id": name, "build": build}
            if build.get("returncode") == 0:
                probe["execution"] = run([str(executable)])
            report["probes"].append(probe)

        layout = '''#include <sysdolphin/baselib/archive.h>
#include <stdio.h>
int main(void) {
    unsigned int endian = 1;
    printf("u32=%zu s32=%zu pointer=%zu archive_header=%zu archive=%zu little_endian=%d\\n",
        sizeof(u32), sizeof(s32), sizeof(void*), sizeof(HSD_ArchiveHeader),
        sizeof(HSD_Archive), *(unsigned char*)&endian);
    return 0;
}
'''
        compile_probe("original_layout", layout)
        compile_probe("fixed_width_layout", layout, fixed_width=True)
        rng = '''#include <sysdolphin/baselib/random.h>
#include <stdio.h>
int main(void) {
    int i;
    *seed_ptr = 1;
    for (i = 0; i < 8; i++) {
        s32 value = HSD_Rand();
        printf("%llu %lld\\n", (unsigned long long)*seed_ptr, (long long)value);
    }
    return 0;
}
'''
        compile_probe("original_rng", rng, [sources[1]])
        compile_probe("fixed_width_rng", rng, [sources[1]], fixed_width=True)
        seed = 1
        reference = []
        for _ in range(8):
            seed = (seed * 214013 + 2531011) & 0xffffffff
            reference.append([seed, seed >> 16])
        report["rng_reference"] = {"method": "source-derived 32-bit modular arithmetic; not Dolphin",
                                   "values": reference}
        for probe in report["probes"]:
            if probe["id"].endswith("_rng") and "execution" in probe:
                rows = [list(map(int, line.split())) for line in
                        probe["execution"]["stdout"].splitlines()]
                probe["matches_32bit_source_model"] = rows == reference
        archive = '''#include <sysdolphin/baselib/archive.h>
#include <stdio.h>
void OSReport(const char* format, ...) { (void)format; }
int main(void) {
    unsigned char data[32] = {0, 0, 0, 32};
    HSD_Archive archive;
    printf("empty_big_endian_archive_parse=%ld\\n",
           (long)HSD_ArchiveParse(&archive, data, sizeof(data)));
    return 0;
}
'''
        compile_probe("fixed_width_big_endian_archive", archive, [sources[2]],
                      fixed_width=True, extra=["-include", "stdint.h"])
        # Isolate archive byte-order behavior from unrelated OS header conflicts.
        (shim / "os.h").write_text("#include <Runtime/platform.h>\n"
                                   "void OSReport(const char*, ...);\n")
        report["temporary_os_header"] = "Only OSReport declaration; harness supplies no-op logging"
        compile_probe("isolated_big_endian_archive", archive, [sources[2]],
                      fixed_width=True, extra=["-include", "stdint.h"])
        fma = '''#include <math.h>
#include <stdio.h>
int main(void) {
    volatile float a = 0x1.000002p0f, b = 0x1.fffffcp-1f, c = -1.0f;
    volatile float product = a*b;
    printf("separate=%a fused=%a\\n", (double)(product+c), (double)fmaf(a,b,c));
    return 0;
}
'''
        compile_probe("synthetic_fma_sensitivity", fma, extra=[], inputs=["-lm"])
        for source in [sources[2], sources[3], sources[4]]:
            report["probes"].append({"id": "syntax_" + Path(source).stem,
                "build": run([cc, "-std=c11", "-fsyntax-only", "-fmax-errors=4",
                              "-Isrc", "-Iextern/dolphin/include", source])})
        # Temporary paths are deliberately normalized so reports remain readable.
        payload = json.dumps(report, indent=2).replace(str(work), "<temporary>") + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload)
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
