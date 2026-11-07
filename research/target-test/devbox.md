# Linux host setup

How a Linux host runs the whole Target Test loop: the native harness, route search
and headless Dolphin captures. The original WSL2 + Windows setup (PowerShell
launcher, capture queue, pinned Windows Dolphin) is described in the
[launcher](dolphin-launcher.md) and stays as the record of how the existing evidence
was produced. It is not used on a Linux host.

## Setup

```sh
git clone https://github.com/gainge/melee-decomp.git && cd melee-decomp
git switch research/target-test
sudo apt-get install build-essential python3-venv git rsync cmake
# put the GALE01 v1.02 ISO in research/target-test/resources/
research/target-test/scripts/setup_linux_host.sh --build-decomp --dolphin
```

The bootstrap checks everything and is safe to rerun. It creates the repository
`.venv`, copies `main.dol` and the game filesystem (`local/extracted`) out of the ISO,
builds the original decomp objects that `numeric_audit` disassembles, builds the
capture runtime, and runs `scripts/check_local.py`.

| Component | Comes from | Notes |
|---|---|---|
| Linux x86-64, checkout on a native filesystem | — | ARM is unsupported (data layout, `char` signedness) |
| GCC with ASan/UBSan, `python3-venv`, git, rsync, cmake | apt | The only system packages |
| Repository `.venv` | `requirements.txt` (ninja, libclang) | |
| ISO | The user, in ignored `resources/` | SHA-256 `0de05981a34156b9cedcef73c73d4244ac05cf6149ab3c9cfed917698819e464` |
| `orig/GALE01/sys/main.dol`, `local/extracted/` | The ISO, through the decomp's pinned `dtk` (`vfs cp --no-decompress`) | Checked against the DOL SHA-1 and `manifests/assets.json` |
| Original decomp objects (`build/GALE01/obj`, `build/binutils`) | `configure.py` + `ninja` | Rebuilds the matching DOL |
| Capture runtime (`local/dolphin/<id>/`) | `scripts/linux-host/build_dolphin.sh` | [Below](#capture-runtime) |
| `requirements-learn.txt` | CPU torch index (`--learn`) | Optional; only the `rl_*.py` scripts |

No containers. The ISO is the only game input. Dolphin's `dolphin-tool` is not
needed for extraction.

## Toolchain

Native behavior depends on the host compiler. The host's own GCC is the toolchain
(adopted 2026-11-07 on Ubuntu 26.04: GCC 15.2, glibc 2.43). Evidence recorded before
then was built with GCC 11.4 and glibc 2.35 on WSL2
([host probes](experiments/host-probes-linux.json)).

- **CPU:** no `-march`; contraction is disabled (`-ffp-contract=off`) and fused
  multiply-adds are explicit `fma`/`fmaf` calls, so results do not depend on the CPU.
- **GCC version:** a different optimizer can change behavior wherever decomp code
  relies on undefined behavior. It shows up as logic divergences against
  captures, which are fixed at their source like any other divergence
  ([divergence loop](native/divergence-loop.md)).
- **glibc headers:** the build includes the system `<math.h>`. The contraction
  record (`native/coverage/fma-contraction.json`) is derived for one header set. A
  header change stops the build with "contraction evidence is stale". Re-derive the
  record from an uncontracted build (`fighter-eager-port` skill,
  `references/hazards.md`) and check that the diff only refreshes digests.

## Capture runtime

`build_dolphin.sh` shallow-fetches Dolphin at the evidence revision
`a9544510468740b77cf06ef28daaa65fe247fd32` (5.0-21460), builds only the headless
`dolphin-emu-nogui` with every library vendored, and installs it read-only as
`local/dolphin/5.0-21460-linux-<sha8>/` (executable plus `Sys/`), beside a manifest
that hashes every file and records the compiler, glibc and linked libraries. The
build takes about a minute on 32 cores. Its working tree under `build/dolphin` is
disposable; the installed runtime is an evidence identity and is never
overwritten. A rebuild that produces a different executable installs under a new
identity.

Vendoring keeps system library updates from changing the runtime; it still links
the host's glibc and libstdc++. `LINUX_LOCAL_DEV` makes Dolphin read `Sys/` (which
holds the default game settings) from beside the executable, so the installed
directory is the whole runtime.

The build applies one frontend patch, [`nogui-movie.patch`](scripts/linux-host/nogui-movie.patch):
at this revision the headless frontend parses `--movie` but only the Qt frontend
starts playback. The patch makes the same call Qt does. The manifest records its
hash.

Capture settings that differ from the Windows runners:

- `-p headless`, `GFXBackend = Null`, `[DSP] Backend = No Audio Output`.
- `[Interface] DebugModeEnabled = True`. This is what the Windows runners' `-d`
  flag sets. Without it the JIT emits no breakpoint checks and the GDB stub's
  breakpoints never fire.
- The DTM header's tick budget (`tickCount`, offset 237) must cover the run.
  Playback ends once emulated CPU ticks pass it, and a zero budget ends it at boot,
  leaving every port disconnected.
- No memory card. The boot movie dismisses the "no memory card" prompt with A, and
  an unlock-all gecko code (`0445BF28 FFFFFFFF`, `0445BF2C FFFFFFFF`) makes all 25
  CSS icons selectable. Both were checked on this runtime: the Target Test CSS is
  reached with the route and stop instruction the Windows runners asserted.
- Dolphin runs as the runner's child process, so the movie observer can read its
  memory through `/proc/<pid>/mem` under the default Yama `ptrace_scope=1`.

A capture from this runtime is not interchangeable with a Windows capture: the
executable identity differs, and so do the in-process movie-manager offsets the
observer reads. Captures from it form a new canonical set.

## Iteration cache and build outputs

`build/` holds run outputs and the iteration cache. Nothing in it needs to move
between hosts, since cache objects are keyed on the compiler binary's digest.
