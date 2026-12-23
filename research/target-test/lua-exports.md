# Lua InputSaver exports

The run viewer prepares a Lua download only after the original route and a fresh
Lua replay agree on the outcome, exact internal timer, scene horizon and remaining
target slots. **Lua outcome verified** is separate from native capture evidence.
It asserts the endpoint and the targets on every tick ([what a replay must do](#what-a-replay-must-do)), not equal RNG histories or controller samples.
Completion, death and unfinished routes use the same gate.

Select a registered or discovered run and choose **Prepare Lua export**. Once
verification succeeds, choose **View Lua** to read the source in the browser or
**Download Lua** to save it. Use **Copy Lua** in the modal to copy the entire
source to your clipboard. A table with [pre-run inputs](#pre-run-inputs) also offers
**Download input_runner.lua**, the patched runner it was verified with and the only
one that plays them. A failed preparation shows its explanation and
diagnostics. Preparation is on demand. Reading a status or download URL never
launches an emulator.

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
inputs, not just the inputs a movie intended to provide.

[input-runner-pre.patch](scripts/linux-host/input-runner-pre.patch) lets upstream
`input_runner.lua` play a table's [pre-run inputs](#pre-run-inputs). The installer
applies it to the staged copy of the modules, never to the pinned checkout. It is the
only change to a replay module; no emulated game instruction, InputSaver code or
input-table command is changed. The runtime manifest hashes the executable, system
assets, scripts and both patches (`patch_sha256`, `runner_patch_sha256`), so a changed
patch is a new runtime identity, and an export records the identity it was verified
with. A table with pre-run inputs is published only from a runtime whose manifest
records the runner patch.

When only the replay modules or their patch change, `--stage-only` installs a new
identity from the current runtime's executable and build flags without configuring
or compiling:

```sh
.venv/bin/python research/target-test/scripts/linux-host/build_lua_dolphin.py --stage-only
```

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

The attachment is a standard `local inputs = {...}; return inputs` file, with a
`pre` field when the route has [pre-run inputs](#pre-run-inputs). All setup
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
the pinned `Melee_core` and the patched `input_runner` (the viewer's **Download
input_runner.lua**, or the pinned module with
[input-runner-pre.patch](scripts/linux-host/input-runner-pre.patch) applied). The
unpatched module plays a table without `pre` identically. The callback sequence is documented in
the attachment and implemented in [lua_export_runner.lua](scripts/lua_export_runner.lua).
The qualified setup uses four standard GC ports, neutral host controls, no memory
card and the recorded clock. Enable only the listed Boot to BTT, unlock, Force
Character, for mismatches Force Stage, and [Set RNG Seed](#rng-seed) codes. Sheik is
selected by holding A through the character-select stage-load sequence.
**InputSaver is disabled during independent replay.** The helper uses a four-record
neutral movie solely to set the clock, then switches to recording before menu
navigation; movie playback is inactive throughout gameplay. It drives the menu with
scene time; the seed code makes the RNG independent of that path, so a manual menu
sequence reaches the same match.

Two measured timing boundaries matter:

- Upstream InputSaver begins at buffer slot 169 and folds its duplicate/padding
  records, so its table starts on tick 85. The source pass still executes and records
  every route input, and inputs before tick 85 travel in the table's
  [`pre` field](#pre-run-inputs). An endpoint before the saver has a representable
  table cannot be exported.
- The table is indexed by the scene frame counter: an input set in the callback during
  scene frame F is consumed on tick F + 1, so the callback is
  `input_runner.executeInputs(Melee_core.timerCurrentFrame() + 1)` and each table frame
  is the input of one scene tick, from tick 85. The upstream helper's
  `timerNextInput()` is not used: it settles on the scene's start in one of two ways,
  by where the controller polls fall when the course has loaded (polling drift), and
  in one of them names a tick too late, which plays a table a tick early (Female
  Wireframe on Mewtwo's course, among others). Ganondorf's IBG table on Mewtwo's
  course plays a tick late with it instead ([pre-run inputs](#pre-run-inputs)). The Polling Drift Fix code does not
  settle it: it only moves which pairings fall which way. With the frame counter,
  every pairing checked follows the source on every tick. The table itself is neither
  shifted nor trimmed.

## What a replay must do

A replay is accepted when its endpoint is the expected one, the targets stand as the
source playback's on every tick and the fighter stands where the source's did on every
tick. `verification.json` records both counts (`following`). The endpoint alone is not
enough: a three-target route replayed one tick early ends with the same targets and
timer at its horizon.

When a route has inputs before tick 85 and its replay still fails, the error names
those ticks first and says which of them the `pre` field plays, since they are the
first thing to suspect, whatever the origin mode.

InputSaver normalizes dead-zone stick values; the upstream runner does not restore
analog trigger levels explicitly. Digital L/R can therefore replay differently
from analog-only triggers or an original analog-L value of 140. Verification,
rather than a claim that those differences are irrelevant, determines whether a
particular file is downloadable. No minimization search is performed.

A [steered roll](native-plan.md#steered-rng) is asked for by a C-stick inside that dead zone. With no button held the saver
writes such a tick as `idle` or one direction and the roll is lost, so on a steered origin the exporter has it written whole, as
`sticks`. The saver's file is unchanged: its reading of an entry is corrected as it runs (`lua_export_runner.lua`). On other
origins, conversions included, the saver's reading stands, since there a C-stick in the dead zone is a controller's noise.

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
recorded are not extended. An export whose record lacks inclusive endpoint
coverage must be prepared again before downloading; GET requests never regenerate
one automatically.

Clock, setup and RNG seed come from the origin. Native-only seed, geometry or setup
overrides are not exportable, and an unregistered override is rejected. The one
RNG code is [Set RNG Seed](#rng-seed), which writes the origin's own seed, the value
the native engine starts from and the capture was compared under; an export never chooses another.
A steered origin's export also lists its fighter's [outcome code](native-plan.md#steered-rng).
Any other RNG-forcing code would need a shared capture/native definition and a replay
qualification, rather than accepting an arbitrary code list from a run envelope.
The one exception is [DTM conversions](#conversions): their registered extra codes
are never native or capture evidence and are labelled as such.

## RNG seed

Melee seeds its RNG from the CPU time base during boot (`OSGetTick()` in gmmain,
before `0x8015FFA8`), so the seed depends on the emulator build and settings, not
on the clock or inputs. The capture runtime and the pinned Lua runtime boot to
different seeds and the menus draw from them alike, so without the seed code a Lua
match begins from a different RNG than its capture. A route that draws nothing random reaches its endpoint from any
seed; one that does needs the capture's (an Ice Climbers route on Luigi's course
leaves a target standing under the Lua runtime's seed, when an Ice Shot misses). A
user's Dolphin boots to yet another seed, so a table must carry the seed it was
verified with.

Every export, conversion and pared table therefore lists **Set RNG Seed** after the
pairing codes. It is a C2 hook on the epilogue of `gm_801B6428` (`0x801B65BC`, the
replaced `lwz r0,0x1C(r1)`), which sets up the Target Test match once on leaving the
character select. It stores the origin's seed through `HSD_RandSeedPtr`. The origin's
seed is the RNG its capture held on entering that function (`before_course_setup`),
and the native engine starts from the same value. Nothing in the function draws, so
on the generated capture boot the code rewrites the value already there: captures and
the native engine need no change, and the code is a value the evidence already holds,
not an override. Retrying from the character select reseeds each attempt.

An [origin of a chosen seed](native-plan.md#steered-rng) is the exception: its captures boot with the code too, which there
replaces the boot's seed. Its exports list the code like any other, and Pare finds such an origin by the seed in the
table's header.

Calibration checks that the Lua boot begins the match (scene tick 1) with the origin
capture's RNG, and Pare checks its baseline playback the same way, so a seed code that
fails to take effect blocks the job rather than verifying under another RNG. The
independent `replay` command accepts tables with or without the seed code; tables
exported before it have none and still verify only routes that draw nothing random.

Why not a per-fighter seed table: one such code, written by hand, looked a seed up
by the selected fighter and also installed itself as the match-start callback
(`rules.on_match_start`), reseeding after the scene's stage and fighter setup. That
is not the boundary the native engine starts from, and one seed per fighter cannot
serve mismatch pairings, whose origins each have their own seed.

## Pre-run inputs

A route can act on its first gameplay tick from what is held before it: Melee buffers
the countdown's last inputs, so a stick held on tick 84 changes what tick 85 does
(Ganondorf's 393-tick IBG run on Mewtwo's course, `loop-ganondorf-mewtwo-ibg-268-01`,
needs it). The saver's table starts on tick 85, so those ticks travel in an optional
field of the same table:

```lua
local inputs = {
{"idle", 3},
{"right", 1, 208},
pre = {
{"sticks", 1, 168, 128, 128, 128},
},
}
return inputs
```

**Reading.** `pre` uses the main list's commands and is read backwards from run start:
its last expanded frame is the tick before the table's first input (tick 84), the one
before it tick 83, and so on. It covers only as many ticks as it has frames; earlier
ticks get no input. In `executeInputs(index)`, an index of 0 or less reads
`pre[num_pre + index]`, so index 0 is the last entry; an index outside `pre` presses
nothing. Upstream runners read the main list with `ipairs` and ignore `pre`, and a table
without `pre` plays identically under both runners, so every existing table and runner
stays compatible.
The grammar (`native/lua_inputs.py`) accepts one `pre` field of at most 84 frames
anywhere among the table's fields.

**Ticks.** With this project's callback, `executeInputs(Melee_core.timerCurrentFrame()
+ 1)` during the in-game scene, index 1 is tick 85 and index 0 is tick 84, measured in
Dolphin: the 393-tick run consumes its `pre` entry on tick 84 and neutral on tick 83,
exactly as its source playback does. With upstream's own callback,
`executeInputs(timerNextInput())`, index 0 is still the tick before index 1, but
`timerNextInput()` shifts the whole table with polling drift: Ganondorf's IBG table on
Mewtwo's course plays a tick late (index 1 on tick 86, index 0 on tick 85) and the
Female Wireframe table on the same course a tick early (index 1 on tick 84). Neither
reproduces its route that way; `pre` moves with the table rather than breaking it.

Ticks 1 and 2 are not reliably the callback's: when the in-game scene starts, its frame
counter still holds the previous scene's count for a callback or two, so the runner
presses an input from the main list there (observed with and without `pre`, on every
runtime). A `pre` entry for tick 1 or 2 may therefore not be what the game reads.
Verification, not the format, decides whether that matters for a route.

**Building `pre`.** The source pass observes the controller sample the game consumed
on every tick, and the InputSaver hook records the countdown as it does gameplay. From
the first non-neutral pad before tick 85, each tick's sample is checked against the
hook's own record and passed to the unchanged saver, through the same read-only buffer
extension as a [missing final tick](#what-a-replay-must-do), so `pre` gets the table's
own dead zones, stick and button encoding and run-length folding. Leading frames the
saver reads as neutral are dropped, because a table plays nothing before its `pre`;
later neutral frames keep their place. A route whose pre-run pads all fall in the dead
zones gets no `pre`. Verification replays the table with its `pre` field, and
`format.json` records its frames and first tick.

**Patches.** [input-runner-pre.patch](scripts/linux-host/input-runner-pre.patch) is
the change the runtime installer applies. [upstream-pr/](scripts/linux-host/upstream-pr/)
holds the same change as a `git format-patch` commit against
tauKhan1/ssbm-lua-core-and-replay-system at `6b227704a20922fdab54b0c4f5560e46a5b234e0`,
with a README note, ready to open as a pull request there (`git am` it on that commit).
`test_lua_saver_boundary.py` checks the installed patch with the bundled Lua: a table
without `pre` presses the same inputs as the pinned module at every index, and a
partial `pre` is read backwards from run start.

## Action annotations

Exports, conversions, and pared tables carry a comment above the command during which each
fighter action starts:

```lua
-- KneeBend (24) tick: 85 [0.00]
-- JumpB (26) tick: 91 [0.00]
{"all", 7, "X", 49, 126, 128, 128},
```

The format is `<action> tick: <scene tick> [<in-game timer>]`:

- **Action:** the run viewer's own label, `Name (id)`, from the decomp's motion-state enums.
- **Timer:** the match timer on that tick, using the score's canonical conversion
  (`run_view.centiseconds`, the result screen's `99*subframes//59`).
- **Source:** the states come from the export's own independent replay. They
  describe the table as it plays, registered extra codes included, and cost no
  extra emulator time.
- **Ticks:** table frame 1 is the scene tick `endpoint - duration + 1` from
  `format.json`. That is the first tick the fighter reads input (85 on every export
  so far).

Where comments sit:

- **New input:** an action begun by the command's input starts on its first frame.
- **Held input:** an action that begins later, such as a jump squat ending or a
  landing, carries its own later tick above the same command.
- **Same-state re-entry:** a second up air keeps its id. It counts as a start when
  its animation restarts and a new command begins on that tick; a looping animation
  does not.

Comments never change the table. `lua_annotate.annotate` refuses any result that
does not parse to the same commands, and the verified `lua_sha256` covers the
annotated file. `annotations.json` in the job keeps the same starts as data.
An export prepared without annotations stays as it was verified; preparing the run
again produces an annotated file.

## Pare Lua

Open **Pare Lua** in the viewer and upload or paste an InputSaver table from
a completed run. Choose the fighter, course, and Standard or IBG mode for its
qualified start. The table is parsed as data. If it has a BTT playback header,
the pairing, mode, clock and any seed code must agree with the selected origin. A
header without a seed code (an export from before it) is accepted; the result lists
the origin's seed code like any export. Paring depends on the native simulator, whose
model covers the pairing codes, IBG, steered RNG and the origin's seed.

Dolphin establishes the baseline by playing the submitted inputs, `pre` included.
Paring changes nothing before tick 85, so an uploaded `pre` field stands as given in
the result. The native
Pare tool proposes simpler inputs, then a fresh Dolphin replay checks the
completion time and per-tick fighter state, RNG, and target slots against the
baseline. Paring therefore keeps an input whenever removing it changes any of
those per-tick fields, even if the change never reaches the finish (an L-cancel
on a landing spent in hitlag changes only the frame speed). The result has the same playback header and action annotations as
other viewer Lua files. A run can finish before the end of its uploaded table,
in which case the result ends on the last gameplay tick. Paring jobs use the
Lua export worker and keep their artifacts under `local/lua-pare/`.

## Conversions

A conversion turns a user's own recording of a completed run into a verified Lua
table (`native/lua_convert.py`, page `/convert` on the run viewer). The recording
comes from the user's Dolphin build, boot path and controllers, so it is never
replayed as is. Its player's controller records become a `btt.route.v1` from the
pairing's canonical origin, which this exporter's source pass and independent
replay then verify.

**Reading the movie** (`native/dtm_convert.py`). The movie must be a cold-boot
GameCube recording of Melee NTSC 1.02 with no reset or disc change; any Dolphin
revision is accepted. These values are detected, and each one can be overridden:

- **Player port:** the port with deliberate input. Idle controllers only show noise.
- **Calibration:** the port's first record. A movie that opens with every port read
  twice holds these origin reads first.
- **Poll rate:** one poll per frame on the user's build. Two per frame applies to this
  project's own revision.
- **Gameplay start:** found from the first deliberate input after the character select,
  which lands on the first tick the fighter reads input (tick 85) in frame-perfect
  recordings. The last Start that leaves the character select bounds the search:
  the delay from it to gameplay depends on what the boot loads (47 poll groups for
  Mario on Marth's course, 62 and 65 for Ganondorf), so it is too loose to place the
  start by itself.

Inputs are re-centred in SDK space on that calibration, so a physical controller
resting at 130/130 reads the same to the game as it did when recorded.

A recording's inputs before tick 85 (a direction held through the countdown) become
the table's [`pre` field](#pre-run-inputs) the same way as an export's, and are
verified with it. Controller noise in the dead zones adds nothing.

**Input changes.** Every change is logged with the job:

- Start and the d-pad are stripped before input is enabled.
- A Start held from the character select is stripped while it stays held.
- A new Start or d-pad press during gameplay is rejected: pausing and taunts are out of scope.
- A trigger held past the shield level (above 0.3 of 140 after calibration) with no
  digital press gains its digital press. Lua playback drops analog levels, and a
  digital press reads as a full trigger to the fighter.

**Claimed time.** The claimed time fixes the expected endpoint:

- The result screen shows `99*subframes//59` hundredths, so a displayable time has
  exactly one frame count, and 40 of the 100 hundredths (.64, …) are refused.
- The completion lands on the origin capture's first timed tick plus that frame count.

**Registered extras.** The pairing's own codes can be followed by extras registered
in `native/extra_codes.py`:

- `C-Stick in 1P` (`0416B480 60000000`): vanilla zeroes the C-stick in single-player modes.
- `UCF 0.73`.

The native engine models neither of them. A conversion's reference kind is therefore
`claimed_dolphin`: the claimed endpoint must be reached by the Lua source pass and by
the independent replay. Native agreement is not required; for a conversion with no
extras it is recorded as an advisory. The Lua header names the reference kind and
lists every enabled code, and `replay` accepts the pairing codes, the seed code and
registered extras only.

**Candidate starts.** A job calibrates once, then tries up to eight candidate starts
in Dolphin:

- first the start the first input implies, wherever it falls;
- then the start the next input onset implies, in case the first input was held from
  before input was enabled (a buffered input), when that start is later and in the
  window;
- then the remaining starts by distance from the first, earlier before later on ties.
  They come from a window of 30 to 110 poll groups after the character select's last
  Start, which always reaches 10 starts either side of the first. A window entered on
  the page bounds every candidate;
- each pass runs 30 ticks past the claim;
- a pass that completes at another time moves the next try by the frame difference,
  so finishing one frame late means starting one tick later.

The first exact match becomes the extraction pass. A job that reaches no match
reports every start it tried, for example "1190: completed at 9.63; 1189: completed
at 9.65", so a mistyped time or a missing code shows in the result.

```sh
.venv/bin/python research/target-test/native/lua_convert.py analyze MOVIE.dtm
.venv/bin/python research/target-test/native/lua_convert.py prepare MOVIE.dtm \
  --fighter ganondorf --course fox-targets --time 9.63 --extra cstick --extra ucf --wait
.venv/bin/python research/target-test/native/lua_convert.py download ID --out run.lua
```

**Storage and scheduling.**

- Jobs and uploads live under `local/conversions/`. Uploads are stored by sha256.
- The viewer's scan skips this directory, so conversions never enter the browse table
  or `runs/`.
- The default worker serves exports and conversions together (`lua_export.job_roots`),
  one emulator job at a time.
- A conversion job may run for 2400 s.
- HTTP endpoints:
  - `POST /api/dtm`: octet-stream, at most 2 MiB;
  - `POST /api/conversions`: JSON with movie ids, never paths;
  - `GET /api/conversions[?id=]`, `/api/conversions/options` and `/api/conversions/download?id=`.
- POSTs are same-origin only.

**Limits.** Replay uses the origin's clock and [RNG seed](#rng-seed), not the
recording's. A recorded run whose outcome depended on its own RNG may therefore not
reproduce.

## Worker, retention and deployment

There is one low-priority worker, with a filesystem lock shared by CLI and viewer
requests. A job has a 20-minute wall-clock limit, at most four source-scheduling
attempts, the native route limit of 10,000 ticks, and a 128 MiB per-file ceiling.
Each attempt reschedules from the poll groups the previous one consumed. Where the
emulated poll clock jitters, Dolphin's playback cursor can already have passed the
group the game sampled. A sample that matches only the group one behind the cursor
is measured at that group (`lagging_productions`). This changes scheduling only:
whether the game consumed the route's own pads is still checked separately, and
capture qualification keeps the strict check.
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
.venv/bin/python research/target-test/native/test_dtm_convert.py
.venv/bin/python research/target-test/native/test_lua_saver_boundary.py
.venv/bin/python research/target-test/native/test_run_view.py \
  --executable build/run-viewer/native-gate/scene-start-probe
.venv/bin/python research/target-test/native/test_lua_export_runtime.py \
  --out research/target-test/local/lua-qualification/NEW_RUN
```

The runtime matrix covers the five fixed Ganondorf mismatch pairings, an own-course
route, Sheik, an RNG-using Peach pull, completion, death, unfinished routes, startup
and long-horizon timing, analog-only inputs, and a stick held from tick 77 through
the countdown into gameplay (`pre-run`), which walks with its `pre` field and dashes
without it. A compatibility failure must leave
the download unavailable. Detailed qualification results are retained locally;
the committed integration tests do not require an emulator or game image.
The saver-boundary test additionally uses the optional bundled Lua 5.3.1 CLI at
`build/lua-dolphin/lua`; it skips when that executable is unavailable. It checks a
distinct last-frame input against the pinned saver across duplicate-record padding
boundaries, the saver's normalization of pre-run samples, and the patched runner
against the pinned one.

The 2026-12-19 seed checks exported Popo's 376-tick run on Luigi's course
(`beam-ice-climbers-luigi-251-01`), blocked without the seed code: its source playback,
replay and the downloaded file's `replay` all held the capture's RNG on every one of
its 376 ticks. On the Lua boot, the RNG on entering `gm_801B6428` was still the
runtime's own, yet fighter spawn held the capture's value: the store precedes the same
ten draws the capture made from the function's entry. Re-exports of Mario/Marth IBG
`beam-mario-marth-ibg-458-01`, Ganondorf/Mewtwo `beam-ganondorf-mewtwo-287-01` and
`loop-ganondorf-mewtwo-ibg-268-01` verified with input tables identical to their
earlier exports. In the runtime matrix the historical Ganondorf own-course recording
(`historical-own`) now verifies as well. The synthetic Sheik walk (`sheik`) still
fails as an earlier job of the same route did without the seed code: its extracted
table starts the walk 125 frames late, so the replay misses the source from tick 126.

The 2026-12-14 pre-run checks exported Ganondorf's IBG runs on Mewtwo's course:
`loop-ganondorf-mewtwo-ibg-268-01` (393 ticks, one `pre` frame on tick 84),
`-275-01` (400 ticks, 84 frames) and `-299-01` (424 ticks, 83 frames); each replay
reached the completion and followed the source on every tick. The Female Wireframe
run `pared-fwf-mewtwo-305-01` has no pre-run inputs; its commands and annotations
are identical to its 2026-11-26 export. The Ganondorf/Fox 9.63 recording's commands are
identical to its 2026-11-24 conversion, and a copy of that movie holding right on ticks
60–75 converted with a 25-frame `pre`.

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
blocked cases. All five fixed Ganondorf mismatch pairings passed, as did a cold-boot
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
