# R21 interior writer control validation

The same-layout writer-on/off/on experiment produced equal selected START and
END records for neutral horizons of 1, 8, 60, 120 and 600 ticks, and held-X
horizons of 1, 8 and 60 ticks. A separately scoped X/120 test produced equal
game-over endpoints in all three arms. This is a bounded partial pass. R21
remains in progress; neither full instrumentation nonperturbation nor parity
with the original executable is established.

The [machine-readable report](experiments/writer-control-validation.json) records
individual runs, hashes, retained local evidence and remaining gates. The
[independent review](writer-control-review.md) checks the implementation and raw
observations. This experiment follows the [ring delivery validation](ring-validation.md).

## Experiment and boundary

One instrumented executable contains the ring, control block, START and END
records in both arms. Lua restores a fresh same-build slot-2 Pichu fixture,
requests constant neutral or X input, and writes the dedicated experimental
control block, publishing the request serial last. It does not write gameplay
fields. At the post-GObj/post-scene-counter, pre-CPU-time/pre-render boundary,
the guest accepts the request, samples START and sets END to N ticks later.

At each strictly interior boundary, the on arm captures a ring record; the off
arm skips that capture. Both arms take the same END sample and freeze further
observer writes until restore. There are N−1 differential writer calls, making
N=1 a zero-interior-work control. The shared guard and START/END sampler remain
in both arms. Gameplay can continue after END, but cannot overwrite it.

Lua neither drains the ring nor emits per-tick/START output during the active
trial. It polls the common control and copies the committed START/END records.
END output occurs after the interval. The reader verifies request identity,
commit markers, schema, exact target counter and actual ring publication count:
on advances the ring head by 2(N−1), off by zero. A terminal trial remains in
writer-only mode; use another clean-fixture writer request, or restart the
runtime before normal navigation logging.

The guest rejects invalid horizons/modes, duplicate/skipped counters, mode/minor
changes and a horizon reaching the stopped-counter sentinel. The host requires
matching STARTs before interpreting matching ENDs. All 62 nonserial record
words are compared bit-for-bit, including float bits, render count and pad
fields. Only request serial header/footer words 1 and 63 are excluded.

## Schema 3 and fixture identity

Schema 3 retains the 64-word [ring record](ring-validation.md#implementation-and-schema),
with record magic `TTB3` and ring-control magic `TTR3`. Formerly reserved words
55–62 now capture fighter controller index, raw pauser byte, terminate-match
byte, single-player byte, spawn number, player state, selected character kind
and fighter player ID respectively. Raw pauser and single-player bytes were
both zero here; their presence is not proof of an unpaused or fully classified
mode. The active domain additionally requires timer advancement, Target Test
mode/minor 15/1, Pichu course 56, fighter kind 23, selected kind 24, controller
and player ID zero, and ten remaining targets.

The final DOL SHA-256 is
`c7f39c7f212d6635947d29f95a8c0b28104acaf524c937df03b37a0e3e35c957`.
The slot-2 fixture SHA-256 is
`0926d8d894ca4575ad3e0cad6ad4f9c4190061fa37701b89aa0fa69c26c6ee2a`.
It was created by normal menu/course entry in this executable. No older-build
state was imported. Every accepted START has scene counter 715 and match frame
591, and the ring restore anchor is 6138. Neutral and X have distinct START
hashes; starts agree across all horizons within each input.

The experiment boots a local ISO copy containing this DOL. The disc preparation
verified all 1,209 file extents and every byte outside its three declared edit
ranges. Guest checks pin compiled words for the loop, sampler, ring writer and
control function. Original ISO/save resources are inputs only; original save
hashes were checked unchanged after the experiment. The isolated process is
closed. The build report's `build_only`/`runtime_validated: false` fields describe
its preparation stage; runtime evidence is reported separately here.

## Results and preserved rejection

| Input | Horizon(s) | On/off/on result | Scope |
| --- | --- | --- | --- |
| Neutral | 1, 8, 60, 120, 600 | All START/END words match | 15 active-gameplay trials |
| Held X | 1, 8, 60 | All START/END words match | 9 active-gameplay trials |
| Held X | 120 | Original active-suite trial 25 rejected | END phase 1/outcome 4; active timer stopped |
| Held X | 120 | Separate three-arm comparison matches | Explicit game-over endpoint contract |
| Held X | 600 | Not run | Expansion stopped at active-domain rejection |

In the rejected trial, unconditional and eligible counters advanced 120 ticks,
but the match timer advanced from 591 to 682, only 91 frames. END shows phase 1,
outcome 4, action 0 and ten remaining targets. Source names these values
[OUTCOME_1P_GAME_OVER](../../src/melee/gm/forward.h#L127) and
[DeadDown](../../src/melee/ft/ftmotionstates.c#L135). The active-gameplay comparator
correctly rejected this endpoint; its summary and events remain unchanged.

A separate `--terminal-game-over` run deliberately requires an active START
and phase-1/outcome-4 END at X/120, with a stopped gameplay timer. Its on/off/on
arms all match the original rejected endpoint's 62-word projection, including
match frame 682. Each starts at the same X START. This supports equal selected
game-over endpoint state under both writer settings. It does not identify the
precise death transition tick or prove a complete failure/result-export trace.
No target was broken in these comparisons.

## Reproduction and verification

Implementation is in [the source include](scripts/instrumentation/boundary_control.inc),
[Lua control](scripts/lua/writer_control.lua),
[adapter installer](scripts/install_writer_control.py) and
[comparison runner](scripts/qualify_writer_control.py). Build using
`build_boundary_probe.py --writer-control` from a verified baseline; prepare a
fresh runtime/disc with `--experiment writer-r21`. Preserve existing local
outputs before another session; preparation intentionally rejects overwriting
an evidence directory. Follow the earlier ring procedure for isolated startup,
normal Pichu navigation and acknowledged same-build saves, validating the
fixture before trials. These tests depend on the selected fixture phase; a new
save is a new experiment and may not reproduce the X/120 death.

With the recorded runtime and clean slot-2 fixture loaded, the commands used are:

```sh
.venv/bin/python research/target-test/scripts/qualify_writer_control.py --output research/target-test/local/writer-r21/interior-comparison
.venv/bin/python research/target-test/scripts/qualify_writer_control.py --terminal-game-over --output research/target-test/local/writer-r21/terminal-comparison
```

The first command exits 2 on the preserved active-domain rejection; the second
exits 0 for its separate contract. The terminal option was added after the
rejection; it does not loosen the default active-gameplay contract. Final host
tooling is archived alongside actual runtime scripts/configuration, states,
build identities and raw events in ignored local storage. Original game assets
and savestates are not distributed as research source.

Tests execute the actual Lua module with mock memory and the actual C control
include with mock game symbols and a null fighter. They exercise publication,
invalid/stale requests, counter progression, zero-interior and long horizons,
ring counts and terminal freezing. A host test keeps active and game-over
domain contracts separate. These are protocol tests, not native gameplay tests. All 23 tooling tests pass;
Python syntax and the research consistency validator pass (14 packets, 587
source anchors and document links). The independent audit matched all 28
endpoint events to the runtime trace, including the preserved rejection.

## Next R21 gates

The immediate next design task is an unchanged-build comparison using independent
normal initialization and a comparable input/observation contract. Never transfer
savestates across linked layouts. First define what can be compared with the
original executable despite its unqualified Lua tick boundary; do not reuse the
rejected last-per-scene selector. A narrowly scoped independent checkpoint or
verified boundary mechanism is required before attributing cross-build mismatch
to instrumentation.

In parallel with that design, qualify exact per-tick raw input delivery and add
target-destruction/success/result-export fixtures. Expand death-transition
coverage separately from active gameplay. Shared sampler overhead, hidden state
and transient divergence/reconvergence remain untested. Broader restoration,
pause/lag behavior, fresh initialization, presentation removal and headless
throughput remain open. These results reduce one reference-adapter uncertainty;
they do not establish standalone simulator fidelity or a speedup.
