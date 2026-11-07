# Reproducible baseline

Source revision: `800752fd81d8d6765fc2dc48584e3ded7f353289`.
Game: GALE01, US 1.02. Expected and supplied extracted DOL SHA-1:
`08e0bf20134dfcb260699671004527b2d6bb1a45`.

The supplied game identity and rebuilt executable are **verified**: the original
source build produced exactly the expected SHA-1. See [baseline.json](manifests/baseline.json).
This establishes executable reproduction, not host gameplay portability.

## Environment and inputs

- Development host: Linux x86-64 with GCC; Python tooling in the repository
  `.venv`. All recorded evidence so far was built on WSL2 Ubuntu 22.04 with GCC
  11.4 ([host requirements](devbox.md#toolchain-identity)). The pinned Dolphin runs
  on the Windows side ([launcher](dolphin-launcher.md)).
- The user's ISO is extracted with DolphinTool into ignored
  `research/target-test/local/extracted`; the matching DOL is copied to ignored
  `orig/GALE01/sys/main.dol` for the original build and the numeric audit.
- The filesystem has 838 `.dat` files; `.dat` is not one uniform format (fighter
  `Pl*AJ.dat` files are containers of motion archives).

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

## Asset extraction reproduction

Use the supplied DolphinTool executable's `extract` subcommand. In native Windows
shell syntax (replace placeholders with paths):

```text
DolphinTool.exe extract -i "GAME.iso" -o "REPO\research\target-test\local\extracted" -q
```

A Linux Dolphin build ships the same tool as `dolphin-tool`
(`dolphin-tool extract -i GAME.iso -o research/target-test/local/extracted -q`). Copying
an existing `extracted/` is equivalent; `scripts/check_local.py` verifies it against
`manifests/assets.json` either way.

Then from the repository root:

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

Recordings start from a recorded cold boot to the Target Test character-select
screen with a character clock injected
([recordings and capture](native/dtm-validation.md)). The retained calibrated-seed
captures used an older normal-menu path; its RNG history differs, so seeds from the
two paths are not interchangeable
([frame contract](frame-contract.md#consumed-polls-versus-ticks)).
