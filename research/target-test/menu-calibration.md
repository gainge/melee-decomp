# R21 normal-menu calibration

The original executable now reaches Target Test through normal menus on the
supplied modern Dolphin, using an isolated copy of the unlocked save. Run
`menu-04` observed Target Test OnLoad at `0x801B6808` with route
`0f0f01000000`. This is a menu-entry result, not yet a Pichu gameplay fixture.

[Evidence and schedules](experiments/menu-calibration.json) preserve the passing
route and rejected attempts. The [probe](scripts/run_gdb_menu_probe.ps1) reads
source-defined action branches before selection changes and again at handler
exit. The [auditor](scripts/audit_menu_probe.py) verifies the records against
RSP packet replies, instruction guards, menu transitions and unchanged tick
counters within each handler. No guest memory/register writes deliver input.

## Observed navigation

| Run | Input | Observation |
| --- | --- | --- |
| menu-01 | Prior repeated-Start movie | Fresh Start presses confirmed Main → 1-P → Regular Match → Classic; stopped immediately on major 3 |
| menu-02 | Only first three Start pulses, then menu actions | Missed title input window; returned to attract mode and timed out, no menu action captured |
| menu-03 | Distinguishable Start pulses using C-stick markers | Same three confirmations at menu ticks 42, 92, 142; markers identified movie intervals 1000, 1100, 1200 |
| menu-04 | Retain startup Start through interval 1000, then Down/Down/A/A | Normal Target Test entry; five menu actions verified |

The passing menu actions occur at scene ticks 42, 142, 242, 342, 442:
main selection 0 → 1-P; 1-P selection 0 → 1; selection 1 → 3;
selection 3 → Stadium; Stadium selection 0 → Target Test. Selection 2 is
hidden by [mn_80229938](../../src/melee/mn/mnmain.c#L710).
The [menu enums](../../src/melee/mn/forward.h#L84) distinguish menu kind from
hovered selection; [MenuFlow](../../src/melee/mn/mnmain.h#L29) stores its
selection as a big-endian u16 at offset 2, and buttons as u64 at offset 8.

The original disassembly and runtime opcode checks place main Confirm at
`8022DB50`, 1-P Confirm at `8022D838`, 1-P Down at `8022DAB8`, Regular
Confirm at `8022CC68`, and Stadium Confirm at `8022C810`. These are conditional
branches already selected by the game, not every call to the input mapper.
The source [input mapping](../../src/melee/mn/mnmain.c#L632) and
[virtual-button evaluation](../../src/melee/gm/gm_1A36.c#L118) explain the
observed Start/Confirm relationship.

## Poll alignment and limits

Scene counters reset and exclude some initialization activity. The failed
three-pulse prefix demonstrates why scene ticks cannot simply be substituted
for movie poll indices. The tagged movie supplies C-stick X = 158 + pulse
ordinal (unsigned); observed conditioned values 40/41/42 identify ordinals
10/11/12. Captured clamp settings are type 0, shift 1, min 0, max 80, consistent
with [the clamp implementation](../../src/sysdolphin/baselib/controller.c#L170).

Those markers add a C-stick direction bit to conditioned input. They are a
calibration aid, not an inert observation or a gameplay parity arm. The menu
uses D-pad/main-stick directions, and the three observed menu actions/counters
match the untagged run. The final passing movie restores neutral C-stick.
Intervals are identified; individual movie records are not mapped uniquely to
completed gameplay ticks. Master/game snapshots at menu branches are not a
replacement for the previously qualified raw-queue consumption checkpoints.

All these trials configure JIT, single CPU thread, fixed RTC, cheats off and
isolated user/save paths. They are separate from the interpreter button-edge
baseline; no JIT/interpreter parity or debugger nonperturbation is inferred.
The probes bound individual reads to 60 seconds and navigation to 180 seconds
by default, with at most 64 sparse events. The navigation deadline starts after
debugger connection, not before runtime copying/launch, and bounded diagnostic
reads/process cleanup follow it. Unexpected major modes are rejected early.

## Reproduction and next gate

```sh
.venv/bin/python -B research/target-test/scripts/audit_menu_probe.py menu-01 menu-03 menu-04
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -v
```

All 29 tooling tests passed, including wrong-transition, crossed-tick and
altered-packet rejection. The [schedule builder](scripts/make_menu_movie.py)
reproduces retained movie bytes from explicit action lists. It refuses existing
outputs and overlapping/out-of-range action intervals. Movie header bounds
remain synthetic rather than timing measurements. Ignored local evidence
contains exact executed scripts, packet logs, movies and copied configuration.

The next gate is normal character selection followed by Pichu identity and
active gameplay capture on the same original executable. Only then extend the
input and observer comparisons into gameplay and establish a same-runtime
restore fixture. R21 remains in progress; standalone physics/collision and
snapshot fidelity are unqualified.

## Character-selection follow-up

`navigation-04` independently reached Target Test OnLoad using the calibrated
prefix, then timed out in major 15/minor 0 (`0F0F01000000`) without reaching
course setup at `801B6428`. Its CSS extension provisionally converted the prior
Lua cursor movement durations to two movie polls per tick. That assumption did
not establish a usable selection; no fighter sample or Pichu identity exists.
[The rejected navigation record](experiments/pichu-navigation-probes.json)
preserves this attempt and the exact bounded probe version.

The next experiment should capture these source-defined domains before changing
cursor durations again:

- [CursorThink](../../src/melee/mn/mncharsel.c#L2372): controller port, consumed
  game input and cursor userdata, including coordinates at offsets C/10.
  The cursor pointer table is `804A0BC0`; validate pointers and GObj backlinks.
- [CSS doors](../../src/melee/mn/types.h#L403): selected icon, player kind and
  selected-since-load state. Do not confuse icon index with character kind.
- [Start acceptance](../../src/melee/mn/mncharsel.c#L3710): cooldown
  `804D6CF2`, ready flag `804D6CF7`, pending scene change `804D6CF6` and the
  actual Start trigger. The source rejects Start when readiness is false.
  That is a candidate diagnostic, not a measured cause of this failure.
- [Scene exit decision](../../src/melee/mn/mncharsel.c#L5353): selected character
  and character-model readiness before requesting course setup.

Guard all new instruction sites against original disassembly and runtime bytes.
These CSS fields were identified in source but have not been captured by the
current menu probe. Keep the calibrated menu prefix fixed while resolving this
narrower gate. All five owned runtimes from this investigation are closed and
the original memory card hash was rechecked unchanged.

## CSS boundary follow-up

[CSS calibration](css-calibration.md) now captures and audits the first CSS
readiness state and the actual controller-copy buffer. It also records a menu
route failure without the previous scene checkpoints; do not generalize the
calibrated menu prefix to arbitrary observation setups.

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
