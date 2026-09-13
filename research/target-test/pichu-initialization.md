# R21 original-DOL Pichu initialization reference

Two independent cold boots of normal Pichu Target Test now produce **exactly
matching eight-tick guest-state captures** on the supplied modern Dolphin using the original executable,
normal menus and an isolated unlocked-save copy. The unchanged input movie
that previously timed out succeeds with a 120-second individual wait inside a
300-second navigation deadline. [CSS evidence](css-calibration.md) shows actual
Pichu selection and Start acceptance; the measured CSS interval exceeded the
old wait budget.

[The machine-readable corpus](experiments/pichu-initialization.json) contains
both runs (`navigation-05` and `navigation-06`). All recorded guest fields and
derived pointer evidence match, including float bit patterns, RNG and counters.
Only host `captured_utc` timestamps are excluded from the comparison. No guest
fields were ignored or normalized to obtain equality.

The [packet auditor](scripts/audit_pichu_initialization.py) verifies every
captured sample against retained RSP replies, including source instruction
`801A4FF0: 481D924D`, route, counters, player/course/target identities, fighter
pointer/backlink, controller index, position, self velocity, action, animation,
RNG and match header. These are initial reference samples, not full reference
adapter qualification or a standalone simulation.

## What was measured

- Target Test major/minor 15/1; player state 2 and selected character kind 24.
- Internal course 56, fighter kind 23, controller 0, all ten targets present.
- Eight consecutive completed-loop counters: (1,0,1) through (8,7,8).
- Fighter action 29; vertical self velocity progresses from approximately
  -0.11 to -0.88 and position Y from -16.176003 to -20.026001.
- Phase/outcome 0/0 throughout, while the match frame counter remains zero.
  The fighter moves before the observed match timer advances. This does not
  establish the first controllable or timed frame.

The machine-readable corpus preserves original float bit patterns; decoded
numbers are only for inspection. No guest memory/register writes deliver input.
Raw controller queue consumption is not sampled by this initialization probe,
so do not call these eight states a qualified neutral-input gameplay trace merely
because the remaining movie schedule is neutral.

## Scope and next gates

The configuration uses JIT, a single CPU thread, fixed RTC, cheats off, the pinned
original ISO/DOL and the supplied modern Dolphin executable. Emulator copies,
movies, packet logs and exact executed script versions remain in ignored local
storage. Do not import an older Lua-build savestate into this runtime.

This corpus supplies an initial movement/state regression reference for scoped
standalone work. It does not establish missing-state closure, physics/collision
coverage, debugger nonperturbation, interpreter/JIT equality, target completion,
restored branching or throughput. The candidate checks pointer bounds and the
fighter backlink/kind. The subsequent [paired capture](paired-input-validation.md)
adds GObj classifier, fighter player ID and spawn identity; full lifecycle
validation remains open.

The [paired capture](paired-input-validation.md) now aligns consumed raw input,
all three controller layers and fighter state on this route, with exact equality
across two eight-tick cold boots including observation pauses. Next extend
captures through timer activation, exercise non-neutral input and
observer controls, and establish same-runtime save/restore plus suffix replay.
Full R21-dependent gameplay claims remain gated. Small standalone arithmetic
or decoder experiments can use this bounded corpus with their scope explicit.

## Reproduction

The route movie is `local/gdb-r21/pichu-calibration-v3.dtm` (SHA-256
`e971428038fd018cdbb9a23388311b963e966430a80ce48200c15095ef449035`).
[The menu schedule builder](scripts/make_menu_movie.py) reproduces its bytes from
the retained explicit action list. Original save identity is verified before
copying, and the original save is never supplied as Dolphin's writable card.

```sh
.venv/bin/python -B research/target-test/scripts/audit_pichu_initialization.py navigation-05 navigation-06
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
```

Run [the navigation probe](scripts/run_gdb_navigation_probe.ps1) with a fresh
trial name, `-Connected -FixedRTC -CPUCore 1 -MovieName pichu-calibration-v3.dtm
-MaxSeconds 300 -StopWaitSeconds 120 -Count 8`. Preserve the exact script and
configuration with each run. Host timestamps are observation metadata and
must not be compared as guest state.

All 35 research tooling tests and the retained payload audits pass. All seven
owned runtimes from this CSS/gameplay investigation are closed. The original
memory-card SHA-256 was rechecked unchanged. No gameplay source files or
extracted game assets are added by this experiment.

## Executed timer/control follow-up — 2026-09-12

[The transition corpus](transition-validation.md) now measures input-effective
X/KneeBend at completed tick85, JumpF at88, HUD activation at124 and first timer
increment at125 for the tested normal Pichu route. Four neutral240 traces match
all sampled fields; two action160 traces also match under 0/100 ms observation
pauses. These distinct boundaries supersede earlier statements that control and
timer activation were unobserved. First-tick CSS Start history remains preserved.
[Stable-path qualification](stable-dolphin-runtime.md) supplies the reusable
runtime setup; full observer, restore, completion and standalone gates stay open.
