# R21 raw-input consumption and observer controls

The original executable now has a tested chain from a selected raw controller
queue entry to conditioned input and completed-tick counters. Six fresh-process
probes captured 32 paired startup ticks. Four connected-controller, fixed-clock
runs match every recorded field across continue-only execution, added host
pauses, single stepping and a final continue-only repeat. This is a bounded
startup capability result; Target Test gameplay parity remains unqualified.

[Machine-readable results](experiments/gdb-input-validation.json) retain every
sample and the earlier mismatched-start comparison.
[The reproducible auditor](scripts/audit_gdb_inputs.py) checks raw debugger replies,
queue bounds/consumption, controller error state, instruction identity and exact
field equality. [The probe](scripts/run_gdb_input_probe.ps1) extends the earlier
[original-executable boundary](gdb-boundary-validation.md). All six isolated
Dolphin processes are closed. Original game files and user configuration were
read only; no guest memory/register writes, cheats or cross-build states were used.

## Observation contract

Each paired tick follows five original-code instruction stops:

| PC | Meaning and check |
| --- | --- |
| `0x801A4DE8` | Loop calls master-pad renewal; capture pre-tick counters, route and (v2) RNG |
| `0x80377538` | Inside renewal after disabling interrupts; require MSR EE clear, validate queue pointer/capacity/read index/count, read selected 48-byte entry twice |
| `0x80377584` | After selecting the entry and advancing the queue; register r25 must equal its address, qread must advance once and qcount decrease once |
| `0x801A4DEC` | Return to the original loop; copy all four 68-byte conditioned master-pad records |
| `0x801A4FF0` | Post-GObj/post-counter boundary; copy all four game-pad records, counters and RNG; require exactly one tick and unchanged routing |

The original instruction is checked at every point. Breakpoints alternate: add
the next, remove the current, then continue. The Step arm additionally executes
one instruction before each continuation (19 single-step requests for four
ticks). No single-step request occurs in Continue arms. This avoids assuming
that a video frame, controller poll and gameplay tick are the same interval.

The queue checks are anchored to
[master renewal](../../src/sysdolphin/baselib/controller.c#L351),
[queue layout](../../src/sysdolphin/baselib/controller.h#L76), and original ELF
disassembly retained by the preceding probe. The locked read interval prevents
ordinary game interrupts from replacing the selected queue entry before capture;
the later r25/count checks confirm which entry the game actually consumes.
The same source then conditions the record before returning to the loop.

This is source-backed raw-to-conditioned capture, not yet an independent
implementation of clamp, scale or input-edge semantics. Live game and master
records remain separate; their equality is not assumed. No fighter is sampled.
All observed routes are `28 00 2d 00 00 00`, identifying startup major mode 40,
minor 0, not Target Test major 15/minor 1.

## Executed comparisons

| Trial | Fixture | Advance / extra raw-capture pause | Result |
| --- | --- | --- | --- |
| input-01 | Unmapped/disconnected, unfixed clock | Continue / 0 ms, 8 ticks | Queue/paired-tick capture passes |
| input-02 | Same configuration, fresh start | Continue / 100 ms, 8 ticks | Capture passes; RNG differs from input-01, so observer-effect comparison is not qualified |
| input-03 | Connected neutral, fixed clock | Continue / 0 ms, 4 ticks | Baseline |
| input-04 | Same, fresh start | Continue / 100 ms, 4 ticks | All sample fields equal baseline |
| input-05 | Same, fresh start | Step / 0 ms, 4 ticks | All sample fields equal baseline |
| input-06 | Same, fresh start | Continue / 0 ms, 4 ticks | All sample fields equal baseline |

These are fresh boots, not restored states or an uninterrupted trajectory.
The first fixed-fixture pre-tick RNG is `0x0014A016`, advancing to `0x5AB09681`
at tick 1 and remaining there through tick 4 in every arm. Equality includes
RNG before/after, full raw/master/game bytes, queue metadata and selected pointer,
MSR, route, and scene/render/eligible counters. No fields or padding bytes are
excluded from the passing comparison. This still covers only the recorded state.

The first two runs reported raw error `0xFF` on all four ports. Their RNG values
already differ at the first captured END (`0xD5ACFB74` versus `0x26227774`);
pre-tick RNG was not captured in that version. Do not attribute the difference
to the added pause. Their other raw differences occur at byte offsets 23/35/47,
the trailing padding byte of each 12-byte
[PADStatus](../../extern/dolphin/include/dolphin/pad.h#L62). Padding is retained
in evidence; this diagnosis does not convert those runs into a parity pass.

## Reproducible fixture settings

The original DOL and modern Dolphin identities are pinned in the
[preceding report](gdb-boundary-validation.md); runtime hashes are also recorded
per new trial. The configuration requests interpreter, single core, debugger
mode (`-d`), cheats off, D3D, and no memory cards. No physical device is mapped.

The connected trials add `Options/Always Connected = True` to `GCPad1`.
Dolphin's [controller source](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/Core/HW/GCPadEmu.cpp)
explains why an unmapped device otherwise reports disconnected. The installed
binary is checked empirically: port 0's raw, master and game error bytes are zero,
and its raw buttons/axes/analogs are all neutral. Other ports remain disconnected.
This setting affects the isolated emulator controller configuration, not game RAM.

The fixed-clock trials add `EnableCustomRTC = True` and
`CustomRTCValue = 0x386d4380` in Dolphin.ini's Core section. Configuration names
are corroborated by [Dolphin settings source](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/Core/Config/MainSettings.cpp).
Melee initializes its RNG from
[OSGetTick](../../src/melee/gm/gmmain.c#L156), making initialization time part
of the fixture contract. Clock and controller settings changed together in the
new fixture; this experiment does not isolate their individual effects.
Current upstream source is corroboration, not an exact source match for the
supplied older Dolphin executable.

From Windows PowerShell, use new trial names to preserve prior evidence:

```powershell
.\research\target-test\scripts\run_gdb_input_probe.ps1 -Trial new-a -Connected -FixedRTC -Count 4
.\research\target-test\scripts\run_gdb_input_probe.ps1 -Trial new-b -Connected -FixedRTC -Count 4 -PauseMs 100
.\research\target-test\scripts\run_gdb_input_probe.ps1 -Trial new-c -Connected -FixedRTC -Count 4 -AdvanceMode Step
```

The archive auditor validates the six named recorded trials:

```sh
.venv/bin/python -B research/target-test/scripts/audit_gdb_inputs.py
```

Initial configuration, RSP events, samples and both executed script versions
remain ignored under `local/gdb-r21/`. The auditor confirms summaries match
actual read responses and checks instruction words and selected queue identity.
This is artifact/protocol verification, not full guest-state nonperturbation.

## Next R21 work

1. Add controlled non-neutral and press/hold/release fixtures. Require consumed
   raw input and conditioned edges to match the requested stream; an intent or
   Dolphin input-poll count alone is insufficient. Extend analog/trigger coverage.
2. Establish independent normal Pichu Target Test initialization on this modern
   runtime, preserving clock, rules, assets, RNG and input provenance. Add the
   existing pointer-neutral fighter/target schema at the qualified stop location.
3. Repeat observer controls within active gameplay, including queued-tick bursts,
   pause/lag, target destruction, death, success and exported result timing.
   The present four-tick neutral startup comparison cannot qualify those domains.
4. Compare original and instrumented executables using independent initialization
   on one runtime. Keep cross-build states forbidden, then qualify broader
   restoration, state closure and throughput before choosing harness boundaries.

R21 remains in progress. We now have a reproducible input-consumption capture
mechanism and a better specified startup fixture, not a validated gameplay oracle.

## Movie button-edge follow-up

[The button-edge corpus](movie-edge-validation.md) extends startup coverage to
three X press/hold/release cycles, repeated with identical captured state under
added observation pauses. It supports bounded input-conditioning regression
work. Normal Pichu movie navigation remains unqualified after opening/attract
and Classic-route failures; menu-state calibration is the next initialization
gate. No physics, collision or completion parity follows from this corpus.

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
