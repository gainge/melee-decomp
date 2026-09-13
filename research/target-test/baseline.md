# Reproducible baseline

Source revision: `800752fd81d8d6765fc2dc48584e3ded7f353289`.
Game: GALE01, US 1.02. Expected and supplied extracted DOL SHA-1:
`08e0bf20134dfcb260699671004527b2d6bb1a45`.

The supplied game identity and rebuilt executable are **verified**: the original
source build produced exactly the expected SHA-1. See [baseline.json](manifests/baseline.json).
This establishes executable reproduction, not host gameplay portability.

## Environment and inputs

- Current development host: WSL2 Linux x86-64. Host compiler: GCC, captured in the
  Linux experiment report. Python tools now use repository `.venv`.
- Windows probe: MSVC 14.40.33807 x64, recorded in the native report. No Windows
  Python dependencies were needed for that probe.
- User supplied Windows Dolphin under a directory labeled `5.0-21460`; executable
  and DolphinTool SHA-256 values are recorded in the baseline manifest. The label
  is not a measured internal build version. DolphinTool extraction ran; gameplay
  execution, settings, speed and instrumentation have not yet been validated.
- User ISO was extracted with installed DolphinTool into ignored
  `research/target-test/local/extracted`. The matching DOL was copied to ignored
  `orig/GALE01/sys/main.dol` for the original build.
- The filesystem contains 838 `.dat` files. Generic table inspection accepts 805
  and records 33 errors; `.dat` is not a guarantee of one uniform archive format.
  All 26 course archives decode under the bounded course inspector. See the
  fighter report for the source-named subset and motion-container limitations.

## Original build reproduction

From repository root, after supplying the matching DOL:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r research/target-test/requirements.txt
.venv/bin/python configure.py --ninja .venv/bin/ninja --no-always-apply --no-progress
.venv/bin/ninja -j 4
```

The build downloads its repository-pinned compiler, wrapper, binutils and decomp
toolkit when absent. `configure.py` specifies binutils `2.42-2`, compilers
`20251118`, dtk `v1.8.3`, sjiswrap `v1.2.2`, and wibo `0.7.0` at this revision.
Downloads and generated objects remain in ignored build directories.
`--no-always-apply` avoids automatic application of changes during this check.

Compare `build/GALE01/main.dol` to `config/GALE01/build.sha1`; record actual output
hash and any failures. The source's matching declarations are not an independently
measured percentage. No upstream completion percentage is assumed by this report.

## Actual build execution

The initial WSL build on the Windows mount was interrupted and resumed from a
Linux-native temporary copy with 16 jobs because mounted-filesystem compilation
was slow. The complete build then reached `main.dol: OK`. All files under `src`,
`extern`, and `config` in the build copy were hash-compared with this repository;
the aggregate digest and file count are recorded in the manifest. The verified
DOL and full build log are copied under ignored `local/`. No gameplay source was
modified. This build-location effect is not a simulation throughput benchmark.

## Boundaries still open

The reference adapter must pin Dolphin runtime settings (CPU core, dual-core
behavior, game patches/cheats, controller config, save state, timing and revision)
in a separate user directory. Existing user settings must not be overwritten.
Instrumented/uninstrumented parity precedes benchmarking. No dependency downloads,
asset extraction, compiler output or hash check counts as a gameplay test.

## Additional supplied reference candidate

The user supplied Windows Lua Dolphin and the Melee Lua replay checkout.
[The review](lua-reference-review.md) and [identity manifest](manifests/lua-reference.json)
pin the executable/DLL hashes and replay commit. They are separate from the
modern Dolphin baseline. [R21L](lua-adapter-qualification.md) subsequently ran normal Pichu gameplay with
pinned settings, observed save/load acknowledgments and repeated neutral polling.
Completed-tick correctness, full restore equivalence and speed remain unqualified. Do not transfer savestates between builds
as a baseline assumption. Use isolated runtime copies as well as user directories
to isolate bundled auto-start scripts and relative file output. The replay INI
is not an accepted research configuration; initial qualification uses cheats off.
