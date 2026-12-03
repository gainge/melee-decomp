# Linux host setup

How a Linux host runs the whole Target Test loop: the native harness, route search
and headless Dolphin captures. Agents run captures directly on the host
(`native/route_capture.py`, [captures](native/dtm-validation.md)), with no launcher,
queue or approval step. Working from Windows, see the archived
[Windows and WSL hosts](archive/windows-wsl.md).

## Setup

```sh
git clone https://github.com/gainge/melee-decomp.git && cd melee-decomp
git switch research/target-test
sudo apt-get install build-essential python3-venv git rsync cmake
# put the GALE01 v1.02 ISO in research/target-test/resources/
research/target-test/scripts/setup_linux_host.sh --build-decomp --dolphin --learn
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
| `requirements-learn.txt` | CPU torch index (`--learn`), numpy from PyPI | The `rl_*.py` scripts and the gate's learning tests, which skip without it; about 1 GB in `.venv` |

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
identity. The executable embeds its source paths, so the same revision built in a
checkout at another path (another host, or a moved clone) is a different identity:
its captures form their own set, and cases name the runtime they were captured on.

Vendoring keeps system library updates from changing the runtime; it still links
the host's glibc and libstdc++. `LINUX_LOCAL_DEV` makes Dolphin read `Sys/` (which
holds the default game settings) from beside the executable, so the installed
directory is the whole runtime.

The build applies one frontend patch, [`nogui-movie.patch`](scripts/linux-host/nogui-movie.patch):
at this revision the headless frontend parses `--movie` but only the Qt frontend
starts playback. The patch makes the same call Qt does. The manifest records its
hash.

Capture settings:

- `-p headless`, `GFXBackend = Null`, `[DSP] Backend = No Audio Output`.
- `[Interface] DebugModeEnabled = True` (what the `-d` flag sets). Without it the JIT emits no breakpoint checks and the GDB stub's
  breakpoints never fire.
- The DTM header's tick budget (`tickCount`, offset 237) must cover the run.
  Playback ends once emulated CPU ticks pass it, and a zero budget ends it at boot,
  leaving every port disconnected.
- No memory card ([boot path](#boot-path)).
- Dolphin runs as the runner's child process, so the movie observer can read its
  memory through `/proc/<pid>/mem` under the default Yama `ptrace_scope=1`.

`scripts/dolphin_linux.py` holds the capture primitives: runtime verification
against its manifest, an isolated trial (fresh user directory, generated
settings, its own GDB port, Dolphin as a child process), the GDB stub client and
the movie observer. Trials are independent, so captures run concurrently.

- **Observer:** `MovieManager` is located by its copy of the full DTM header and
  input payload and read through `/proc/<pid>/mem`, at this revision's member
  offsets.
- **Initial pause:** with a GDB port, Dolphin queues `SetState(Paused)` as a host
  job after the stub accepts the connection, and the headless frontend runs host
  jobs every 100 ms. A continue handled before that job is undone by it, and the CPU
  then waits with nothing polling the stub. A trial waits 1 s after connecting,
  with the CPU halted, before its first continue.

### Boot path

Boot movies are generated (`scripts/boot_movie.py`), not recorded. Every fighter
uses the same movie:

1. The Boot to Break the Targets code (`041BFA20 3860000F`) goes straight to the
   Target Test CSS after the boot scene.
2. With no memory card, the boot scene shows the "no memory card" prompt; the movie
   dismisses it with A. An unlock-all code (`0445BF28 FFFFFFFF`,
   `0445BF2C FFFFFFFF`) makes all 25 icons selectable, and the game never saves.
3. The movie moves the cursor to the Fox icon, selects it and presses Start. The
   Force Character code rewrites that icon's character kind
   (`003F0C3D 000000XX`, `icons[10].char_kind`), so the CSS selects and preloads the
   forced character itself. A later override (`gm_801B6428`'s load of the saved
   selection) loads a fighter the CSS preload did not budget for, and the game
   asserts in `lbmemory.c`.
4. Sheik is Zelda with A held in the frame the CSS accepts Start (`fn_8016D8AC`).
   The A that selected the icon stays held, because a fresh A press on the CSS
   picks the coin back up.

Menu presses last 16 polls. Scene ticks consume every second poll group, and a
shorter press can fall entirely on unread polls. Positions in the movie are
measured on this runtime: the CSS appears at poll 837 and accepts cursor input
from poll 913. `scripts/check_boot.py` boots every registered fighter (13 at a
time, about 20 s) and checks the loaded selection, fighter, course, costume and
targets against `definitions.py`. Run it after rebuilding the runtime or changing
the boot. The 26 standard fighters were checked at several clocks. The three bonus
fighters use Force Stage, with Mario’s course as the checker’s default fixture
and `--course` to choose another. [Bonus fighter comparisons](native/bonus-fighters.md).

A capture records the runtime identity and manifest hash it ran on, and the
importer checks them against its request. Captures from another runtime form a
separate canonical set.

## Services

`scripts/linux-host/install_run_viewer.sh` installs and starts three systemd user
units: the [run viewer](run-viewer.md#service) (`btt-run-viewer`, port 8766), its
Lua export worker (`btt-lua-export`) and the [search dashboard](search-dashboard.md)'s
queue (`btt-search`). Enable lingering so they start at boot. The search build and
per-job memory ceiling are host settings in `~/.config/btt-search.env`
([installation](search-dashboard.md#installation-and-host-settings)). Lua export
verification needs its own Dolphin runtime
([installation](lua-exports.md#runtime-and-installation)).

## Storage bounds

Work here repeats (builds, captures, comparisons, gate runs), so nothing it
writes may grow without bound:

- **Captures and references** are stored gzip-compressed (`result.json.gz`,
  `reference-core.json.gz`, deterministic so their hashes are stable), about
  30:1. A moveset tour costs about 3 MB in `local/`.
- **Comparisons** keep their report and drop the native stream (about 90 MB a
  tour) once a run passes; a failing run keeps it for diagnosis.
- **The iteration cache** (`build/native-iteration-cache`) is capped at 8 GiB
  (`BTT_CACHE_MAX_GB`). The gate and `build_skeleton.py` evict its least
  recently used entries beyond the cap, sparing anything used in the last 30
  minutes.
- **Gate runs** keep their 20 newest report directories per `--out-root`.

Build directories (`build/<name>/native-gate`, about 300 MB each) are named by
whoever runs a build; reuse a name rather than minting a new one per iteration.
`build/` never needs to move between hosts, since cache objects are keyed on the
compiler binary's digest.
