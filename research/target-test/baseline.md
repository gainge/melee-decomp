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
`libs` (then named `extern`), and `config` in the build copy were hash-compared with this repository;
the aggregate digest and file count are recorded in the manifest. The verified
DOL and full build log are copied under ignored `local/`. No gameplay source was
modified. This build-location effect is not a simulation throughput benchmark.

## Boundaries still open

Dolphin reference runs must pin runtime settings (CPU core, dual-core
behavior, game patches/cheats, controller config, save state, timing and revision)
in a separate user directory. Existing user settings must not be overwritten.
No dependency downloads,
asset extraction, compiler output or hash check counts as a gameplay test.

## Asset extraction reproduction

Use the supplied DolphinTool executable's `extract` subcommand. In native Windows
shell syntax (replace placeholders with paths):

```text
DolphinTool.exe extract -i "GAME.iso" -o "REPO\research\target-test\local\extracted" -q
```

Then from the repository root in WSL:

```sh
.venv/bin/python research/target-test/scripts/inspect_assets.py --root research/target-test/local/extracted --output research/target-test/local/assets-rerun.json
.venv/bin/python research/target-test/scripts/inspect_courses.py --root research/target-test/local/extracted --output research/target-test/local/courses-rerun.json
```

`inspect_assets.py` validates top-level archive table bounds and names; it does not
validate relocation targets or decode motion containers. The 33 general `.dat`
inspection errors are recorded rather than silently ignored. In the fighter
reference subset, all 27 rejected files are motion containers. Do not treat these
as corruption or rewrite their headers to make the parser accept them.

Synthetic parser tests: `.venv/bin/python -m unittest discover -s research/target-test/scripts -p 'test_*.py' -v`.

Disc format offsets were cross-checked against Dolphin's primary source:
[DiscUtils.cpp](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/DiscIO/DiscUtils.cpp)
and [FileSystemGCWii.cpp](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/DiscIO/FileSystemGCWii.cpp).
Extraction itself used the installed DolphinTool, not a newly written ISO parser.

## Boot paths

Dolphin captures start the original DOL in one of two ways. The early calibrated
path navigated the normal menus (Main, 1-P, Regular Match, Classic, Stadium, Target
Test, then Pichu on the character-select screen) with a per-run DTM movie; the retained
oracle captures used it. The current standard path is the Gecko boot: a cheat-enabled
cold boot with code `041BFA20 3860000F` ("Boot to Break the Targets") that lands on the
Target Test character-select screen, followed by clock-controlled random character
selection. It changes RNG history, so a normal-menu seed is not interchangeable with a
Gecko-boot seed. A measured 2 polls per tick and 293-tick offset separate the two paths
(see [frame-contract.md](frame-contract.md#consumed-polls-versus-ticks)). New captures
should use the [random-CSS startup section of the README](README.md#clock-controlled-random-css-startup)
and the [launcher](dolphin-launcher.md); the older path is documented only in
[archive.md](archive.md) (recovery commit `75306a3029c8f09605bc88f7fbea678f39757eea`).

## Retired reference-tool identities

The user also supplied a Lua-scripted Dolphin build and a Melee Lua replay checkout;
their static review and a partial qualification run are retired history
([archive.md](archive.md)). The modern pinned Dolphin (see
[stable-dolphin-runtime.md](stable-dolphin-runtime.md)) is the only reference emulator in
use. Do not transfer savestates between Dolphin builds, and use isolated runtime
copies and user directories for every run.
