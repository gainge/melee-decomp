# Lua InputSaver exports

The run viewer prepares a Lua download only after the original route and a fresh
Lua replay agree on the outcome, exact internal timer, scene horizon and remaining
target slots. **Lua outcome verified** is separate from native capture evidence.
It does not assert equal trajectories, RNG histories, or controller samples.
Completion, death and unfinished routes use the same gate.

Select a registered or discovered run, choose **Prepare Lua export**, and wait for
**Download Lua**. A failure leaves its explanation and diagnostics available but
does not expose an attachment. Preparation is on demand. Reading a status or
download URL never launches an emulator.

## Runtime and installation

The primary runtime is [TASLabz Dolphin Lua Core](https://github.com/TASLabz/dolphin-lua-core)
at `d5b0f9ee0ef03881a04480d60a7337267785c9d4`, with
[tauKhan's saver and replay modules](https://github.com/tauKhan1/ssbm-lua-core-and-replay-system)
at `6b227704a20922fdab54b0c4f5560e46a5b234e0`.
The TASLabz unattended extraction and independent replay proof passed on this host;
SwareJonge was not needed. If a future host cannot qualify TASLabz after a small
build/frontend fix, record its specific blocker before testing the fallback,
[SwareJonge v3.5.1](https://github.com/SwareJonge/Dolphin-Lua-Core/releases/tag/v3.5.1),
revision `35b49111cc0fb1f6911edd2ad72c30de129321a3`, against the same gates.

Use the repository's `.venv`, the extracted assets and legally supplied NTSC 1.02
game image described in [devbox.md](devbox.md). The build needs a C/C++ compiler,
CMake, Ninja, Git, pkg-config, EGL/OpenGL development headers and the libraries
selected by upstream CMake. The tested host is Ubuntu 26.04.1, GCC 15.2 and CMake
4.2.3, with software Mesa EGL. Run from the repository root:

```sh
.venv/bin/python -m pip install 'ninja==1.13.2'
.venv/bin/python research/target-test/scripts/linux-host/build_lua_dolphin.py --local-egl --jobs 4
```

`--local-egl` extracts the distro's `libegl-dev`, `libgl-dev` and `libglx-dev`
packages under the ignored build directory; it does not install system packages.
Omit it when those headers are already installed. It currently targets Debian-like
x86-64 Linux. Build failures are logged under `build/lua-dolphin/`.

External checkouts and compilation live in `build/lua-dolphin/`. Installed runtime
identities live in `research/target-test/local/lua-dolphin/`. Each trial has its own
working directory, Dolphin user directory and scripts. These directories are
ignored. The existing capture Dolphin and search builds are not modified.
An export needing a native prediction copies the selected executable and build
report into its own directory and checks the required extracted-asset hashes.

[lua-headless.patch](scripts/linux-host/lua-headless.patch) supplies modern compiler
includes, removes GUI-only dependencies from the headless build, initializes the
existing controller interfaces, accepts isolated user/movie paths, and connects
the existing GDB breakpoints to JIT execution. The observer must see consumed
inputs, not just the inputs a movie intended to provide. No emulated game
instruction, InputSaver code, input-table command or upstream replay module is
changed. The runtime manifest hashes the executable, system assets, scripts and
patch. A changed runtime gets a new identity.

## CLI

```sh
.venv/bin/python research/target-test/native/lua_export.py prepare RUN_OR_ROUTE.json --wait
.venv/bin/python research/target-test/native/lua_export.py status EXPORT_ID
.venv/bin/python research/target-test/native/lua_export.py download EXPORT_ID --out run.lua
.venv/bin/python research/target-test/native/lua_export.py batch research/target-test/runs --wait
```

`prepare` returns the job identity immediately unless `--wait` is supplied.
Duplicate requests reuse an identity. `--retry` preserves the previous attempt
under `local/lua-exports/history/` and retries a blocked or interrupted job.
Changes to route content, origin, setup, integration sources, runtime or reference
produce a new identity. An envelope's unchecked result claim is never the expected
result. Matched capture records must also pass artifact and input-alignment checks;
otherwise preparation uses a bounded native prediction and labels it accordingly.

The HTTP interface is `POST /api/lua-export` with JSON `{"path":"…"}` (optionally
`"retry":true`), `GET /api/lua-export?id=…` or `?path=…`, and
`GET /api/lua-export/download?id=…`. Paths use the viewer's allowed roots. Downloads
are attachments and their hashes are checked before serving.

## Reproducing a downloaded file

The attachment is a standard `local inputs = {...}; return inputs` file. All setup
information is comments; there are no executable setup mutations or extra input
commands. Keep those comments with the file. With the pinned runtime installed,
reproduce it from the repository root:

```sh
.venv/bin/python research/target-test/native/lua_export.py replay run.lua \
  --out research/target-test/local/my-independent-lua-replay
```

The output directory must be new. This command reads the downloaded table and its
public setup comment, validates the pairing codes against the project definitions,
cold-boots a fresh process, and writes observed endpoint comparisons there. It
does not need the export job, its origin artifacts, its native executable, or a
savestate. Only the installed runtime/modules, game image and integration are
required. The input file is parsed as data before Lua loads it.

For another frontend, copy the table to `Sys/Scripts/inputfiles/export.lua` and use
the pinned `input_runner` and `Melee_core`. The callback sequence is documented in
the attachment and implemented in [lua_export_runner.lua](scripts/lua_export_runner.lua).
The qualified setup uses four standard GC ports, neutral host controls, no memory
card and the recorded clock. Enable only the listed Boot to BTT, unlock, Force
Character and, for mismatches, Force Stage codes. Sheik is selected by holding A
through the character-select stage-load sequence. **InputSaver is disabled during
independent replay.** The helper uses a four-record neutral movie solely to set
the clock, then switches to recording before menu navigation; movie playback is
inactive throughout gameplay. It drives the menu with scene time, so an arbitrary
manual menu sequence is not a substitute for the documented boot when RNG matters.

Two measured timing boundaries matter:

- Upstream InputSaver begins at buffer slot 169 and folds its duplicate/padding
  records. This omits the startup interval from the downloadable table. The source
  pass still executes and records every route input, including that interval.
  An endpoint before the saver has a representable table cannot be exported.
- On this TASLabz build, the callback invokes
  `input_runner.executeInputs(Melee_core.timerNextInput() + 1)`. Without that
  measured offset, the Ganondorf/Fox proof replays one scene tick late and fails
  the exact timer/outcome gate. The table itself is neither shifted nor trimmed.

InputSaver normalizes dead-zone stick values; the upstream runner does not restore
analog trigger levels explicitly. Digital L/R can therefore replay differently
from analog-only triggers or an original analog-L value of 140. Verification,
rather than a claim that those differences are irrelevant, determines whether a
particular file is downloadable. No minimization search is performed.

The table includes the final observed scene tick. Completion and death can stop
the game's fighter-input hook before that tick is recorded by InputSaver. The
exporter detects the stopped buffer counter and supplies the endpoint's consumed
buttons/triggers and HSD master sticks to the upstream saver through a read-only
buffer extension. It does not advance into another scene, mutate game memory, or
repeat the previous tick's input. The saver still performs its own normalization
and run-length encoding. Export records identify this extension as `appended_final`.
Reconstructed samples follow the pinned Gecko hook's buffer encoding, including
its swapped digital L/R bit positions relative to DTM, so the upstream saver
interprets them consistently with the recorded prefix.
An independent coverage check rejects a table that ends before the requested
horizon, even if replay would eventually reach the expected outcome on neutral
input after the table ends. Unfinished routes whose final tick was already
recorded are not extended.
Exports prepared before inclusive endpoint coverage was introduced must be
prepared again before downloading. Their historical evidence is retained; GET
requests never regenerate them automatically.
Existing run and route records remain eligible for preparation.

Clock and setup come from the origin. Native-only seed, geometry or setup overrides
are not exportable. The current generated-capture definitions register pairing
codes, not additional RNG-forcing codes; an unregistered override is rejected.
Adding such an override requires a shared capture/native definition and a replay
qualification, rather than accepting an arbitrary code list from a run envelope.

## Worker, retention and deployment

There is one low-priority worker, with a filesystem lock shared by CLI and viewer
requests. A job has a 20-minute wall-clock limit, at most four source-scheduling
attempts, the native route limit of 10,000 ticks, and a 128 MiB per-file ceiling.
The queue admits at most 128 jobs and stops admitting work at 8 GiB of retained
export data. It never deletes canonical evidence to make space. Remove unwanted
completed export directories explicitly when reclaiming storage.

Source snapshots, executed integration sources, reference identity, required
codes, runtime/script hashes, settings, compressed observations, source alignment,
endpoint comparisons and the Lua hash live under `local/lua-exports/EXPORT_ID/`.
The observations retain trajectories and target-break information for diagnosis;
trace equality is not a download gate. Runtime asset copies, user caches and
per-trial executable links are removed after each trial. Interrupted jobs retain
their evidence and can be retried. Worker startup recovers abandoned active states.

[btt-lua-export.service](scripts/linux-host/btt-lua-export.service) runs independently
of the viewer's systemd control group. Install it alongside the viewer with
[install_run_viewer.sh](scripts/linux-host/install_run_viewer.sh), adapting paths
for another checkout. The viewer unit's `BTT_LUA_EXPORT_SERVICE` setting directs
preparation to that service. Restarting `btt-run-viewer` leaves search, canonical
capture processes and the Lua worker running. Each viewer export request and each
queued job runs in a fresh Python process, loading the current exporter without
restarting either service. The source identity excludes the viewer's deferred
rendering imports and their search/model dependencies. Relevant changes between
preparation and execution block only that job with an instruction to prepare
again; a worker restart is unnecessary. Loaded-source checks still prevent
certifying different code than the preserved source snapshot. Direct CLI
use can start its own detached worker when the service setting is absent.

## Validation

```sh
.venv/bin/python research/target-test/native/test_lua_export.py
.venv/bin/python research/target-test/native/test_lua_saver_boundary.py
.venv/bin/python research/target-test/native/test_run_view.py \
  --executable build/run-viewer/native-gate/scene-start-probe
.venv/bin/python research/target-test/native/test_lua_export_runtime.py \
  --out research/target-test/local/lua-qualification/NEW_RUN
```

The runtime matrix covers the five cataloged mismatch pairings, an own-course
route, Sheik, an RNG-using Peach pull, completion, death, unfinished routes, startup
and long-horizon timing, and analog-only inputs. A compatibility failure must leave
the download unavailable. Detailed qualification results are retained locally;
the committed integration tests do not require an emulator or game image.
The saver-boundary test additionally uses the optional bundled Lua 5.3.1 CLI at
`build/lua-dolphin/lua`; it skips when that executable is unavailable. It checks a
distinct last-frame input against the pinned saver across duplicate-record padding
boundaries.

The 2026-11-15 endpoint regression checks require the 963-tick Ganondorf/Fox
completion to emit 879 input frames after the saver's startup offset. A variant
changes only the final tick to A + left and confirms that the fresh Lua replay
consumes that distinct input on tick 963. Death receives its missing final tick;
an unfinished 962-tick route keeps its existing 878-frame table.
The Ganondorf/Donkey Kong `beam-553-01` regression covers a digital L press with
analog L=140 immediately before completion. Reconstruction matches all 677
hook-recorded samples, and its 594-frame Lua export includes tick 678 and replays
to the observed 9-second, 13-subframe completion with no targets remaining.

The 2026-11-12 qualification produced 14 verified exports and three correctly
blocked cases. All five cataloged mismatch pairings passed, as did a cold-boot
Ganondorf own-course death, Sheik selection, an RNG-using Peach pull, analog-only
inputs, dead-zone normalization, a 2,200-tick horizon and the tick immediately
before completion. Historical Ganondorf and Sheik floor recordings changed their
outcome or target state on standard Lua replay; an 84-tick route ended before the
saver could emit a table. Those three had no downloadable artifact.

The live browser test clicked preparation and attachment download, restarted the
viewer during preparation without replacing the export worker, and reproduced
the downloaded file with the independent playback command. The optional
`native/test_lua_export_browser.py` uses Playwright 1.56.0. On this host its Ubuntu
24.04 Chromium bundle was used with `PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=ubuntu24.04-x64`
and `PLAYWRIGHT_BROWSERS_PATH=build/lua-dolphin/browser`; these test dependencies
are installed into `.venv` and ignored build storage, not required by the viewer.

Both supplied examples were parsed with the pinned upstream runner using its
bundled Lua 5.3.1: [Bowser/Ganondorf](https://gist.github.com/mchen91/3d9cc2dd6e6a0697da2b565b3fcfcd9d)
(gist revision `88a3d5eb7d66bbfd80353d7b34372213ee1cf693`, 82 commands/245 frames),
and [Ness/Pichu](https://gist.github.com/megaqwertification/c8f2c4b650777747e4ed1e1fcc21959e)
(revision `da24b2a1ac6baacf12c85608a85e01214ae9e14b`, 247 commands/493 frames).
This checks format compatibility, not those examples' gameplay results.
