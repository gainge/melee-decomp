# R21 deterministic button-edge corpus and navigation gate

Two original-DOL interpreter runs delivered and captured three X-button
press/hold/release cycles over twelve startup ticks each. Every captured field
matched across the normal and 100 ms observation-pause runs. This extends the
previous neutral-input result to a bounded non-neutral input sequence.

[Machine-readable evidence](experiments/movie-edge-validation.json) and the
[packet/edge auditor](scripts/audit_movie_edges.py) preserve raw queue input,
master/game controller records, counters, route and RNG. The existing
[input-consumption checks](gdb-input-validation.md) still pass. No fields or
padding bytes were removed for the passing comparison. All 26 tooling tests
pass, including rejection of duplicated press edges, delayed game input and a
disconnected controller. These checks do not establish full debugger
nonperturbation or Target Test gameplay equivalence.

## Playback and observed input

The [movie generator](scripts/make_input_movie.py) creates a synthetic DTM with
one connected GameCube controller, neutral sticks/triggers, and alternating
four-record neutral/four-record X blocks. The
[playback probe](scripts/run_gdb_movie_probe.ps1) uses modern Dolphin's `-m`
playback option alongside the original-code debugger checkpoints. It changes
emulator input, not guest game memory or registers. Fixed-clock, single-core,
interpreter and isolated-user settings remain pinned.

The format is based on Dolphin's
[Movie.h](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/Core/Movie.h)
and [playback implementation](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/Core/Movie.cpp).
The 256-byte header and 8-byte controller records were exercised on the supplied
binary. This is a generated transport fixture, not a recorded TAS. Header
frame/tick values are synthetic bounds, not observed timing; the 120-second
emulated tick bound and 10,000-record stream bound are separate. Config loading
from the movie is disabled in favor of the explicit isolated configuration.
The movie MD5 field uses the legacy zero/no-check sentinel; game identity rests
on the pinned original ISO/DOL evidence, not that movie field. Current upstream
source corroborates the format but is not an exact source match to this older
Dolphin binary.

| Gameplay-loop tick | Raw held X | Master/game pressed X | Released X |
| --- | --- | --- | --- |
| 1, 5, 9 | 0 | 0 | 0 |
| 2, 6, 10 | 1 | 1 | 0 |
| 3, 7, 11 | 1 | 0 | 0 |
| 4, 8, 12 | 0 | 0 | 1 |

Both runs reproduce this sequence. The auditor independently checks held/last/
pressed/released relationships in master and game input against the selected
raw entry, rather than merely checking that two summaries match. The complete
records, including RNG and queue state, also match exactly. The active scene
remains startup major 40/minor 0; no fighter is sampled.

Movie records are consumed on emulator controller polling, not directly on
Melee's completed ticks. This experiment establishes the observed sequence;
it does not uniquely identify every consumed movie record index or establish
an arbitrary frame-indexed scheduling contract. A future reference adapter
must continue to capture the queue entry actually consumed by each tick.

## What this enables

The two traces provide a small regression corpus for early standalone work on
digital button conditioning and input history. Relevant source includes
[master-pad renewal](../../src/sysdolphin/baselib/controller.c#L351). Such work
must preserve valid initial history, including repeat counters; it cannot infer
all initial state from one raw controller sample. This is only X-button/startup
coverage. Analog conversion, other buttons, fighter input handling, physics,
collision and target completion remain separate validation gates. R21 is not
complete and dependent gameplay claims remain blocked.

## Normal Pichu initialization attempts

[Navigation evidence](experiments/pichu-navigation-probes.json) records three
failed attempts using the original executable and an isolated copy of the
verified unlocked memory card. No Pichu fixture was established.

| Attempt | Requested CPU core / route | Outcome |
| --- | --- | --- |
| navigation-01 | Interpreter / first candidate movie | Timed out in opening mode 24 |
| navigation-02 | JIT / same movie, sparse scene checkpoints | Repeated title/attract scenes and eventual menu 1; owned process was deliberately closed, producing the retained connection-closed error |
| navigation-03 | JIT / repeated initial Start pulses | Reached menu 1 then Classic mode 3; timed out before Target Test entry |

The configured JIT attempts are a separate runtime baseline, not proof of
interpreter/JIT parity. Reaching the menu or completing a movie is not success:
the probe requires source-defined Target Test entry/course setup and then
Pichu fighter/stage/target identities. None of these runs reached that gate.
The Pichu sample decoder in the candidate probe therefore remains unexercised.

A concrete navigation problem is now identified: the menu maps Start and A to
[Confirm](../../src/melee/gm/gm_1A36.c#L118), which
[menu input](../../src/melee/mn/mnmain.c#L649) propagates to selections.
Unconditional repeated Start pulses can continue selecting items after title
entry. Classic entry is consistent with that overshoot; the captures do not
prove which individual pulse selected each menu. The first route also missed
useful title timing windows. Preserve both failures; do not keep adding blind
Start pulses or describe them as target gameplay.

The next initialization task is to capture menu kind, hovered selection and
consumed input at source-defined menu checkpoints. Use those observations to
align one action at a time or author a calibrated cold-boot movie. Stop on a
wrong major mode, and bound the whole navigation attempt as well as individual
waits. Once normal Pichu entry is verified, create a same-runtime/same-build
fixture, capture active fighter/target state, and replay the input/observer
controls there. Never import an older Lua-build or differently linked savestate.

## Reproduction and retained artifacts

```sh
.venv/bin/python -B research/target-test/scripts/audit_movie_edges.py
.venv/bin/python -B research/target-test/scripts/audit_gdb_inputs.py
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -v
```

The checked-in experiment records refer to ignored `local/gdb-r21/` packet
logs, movies, initial settings and executed probe versions. The current
[edge-movie builder](scripts/make_input_movie.py) and
[first navigation builder](scripts/make_navigation_movie.py) refuse to overwrite
existing movies. The second navigation candidate's exact action schedule and
hash are retained in `pichu-navigation-v2.json` locally; it is rejected evidence,
not a supported replay route. Do not rerun the navigation candidate as a
qualified initialization method.

Original save SHA-256 was rechecked unchanged as
`0a7e84b44f322e8975ab0127d586dc7b377345501353548df0948428cf3a914e`.
All movie and navigation probe processes are closed. No extracted game assets
or savestates are added to research source, and no global dependencies were
installed. Standalone simulation fidelity and throughput remain unmeasured.

## Menu calibration follow-up

[Menu-state calibration](menu-calibration.md) resolved the repeated-Start
overshoot and observed normal original-DOL Target Test OnLoad in a configured
JIT trial. This supersedes the earlier menu-navigation blocker, while Pichu
gameplay, restore and interpreter/JIT comparison gates remain open.

## Original-DOL Pichu initialization now observed

[The initial gameplay reference](pichu-initialization.md) supersedes the earlier
CSS initialization blocker: two cold boots produce exactly matching eight-tick
Pichu guest-state captures. The unchanged movie succeeds with a wait long enough
for the measured CSS sequence. Earlier timeouts alone did not demonstrate failed
selection, absent Start input or debugger perturbation; see
[the timing correction](css-calibration.md).

This enables a bounded initial regression corpus. Exact gameplay input
consumption, longer observer/cross-core comparisons, timer activation and
same-runtime restore remain open; R21 and full simulation fidelity are not complete.
