# R21 original-executable debugger boundary

The supplied modern Dolphin passed a bounded original-code observation probe:
three consecutive startup tick boundaries, then twelve in a fresh process.
Every stop was at `0x801A4FF0`, after GObj processing and scene-counter updates,
before the call to `HSD_PerfSetCPUTime`. This is the source boundary used by the
instrumented writer, reached without relinking or patching the game DOL.
It qualifies startup debugger control, not Target Test gameplay parity.

[Results and hashes](experiments/gdb-boundary-validation.json) retain all five
attempts, including failures. [The probe](scripts/run_gdb_boundary_probe.ps1)
creates a fresh runtime/user directory per attempt, boots the original ISO,
and closes its owned process in a finally block. No older savestates, original
memory cards, game-field writes or controller injection are used. All five
processes are closed. Original resources were read only.

## Evidence and boundaries

The ISO's embedded DOL was rechecked as SHA-1
`08e0bf20134dfcb260699671004527b2d6bb1a45`, matching the verified source baseline.
The supplied modern executable SHA-256 is
`7a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2`.
Settings request interpreter (`CPUCore=0`), single core, cheats off, unmapped
controller 0, absent memory cards and D3D rendering. Passing launches include
`-d` for debugger execution mode. This is a new emulator/settings baseline;
it is not interchangeable with the earlier Lua/JIT configuration.

At each stop, the client checks PC register 64 (`p40`), reads original instruction
`0x481D924D`, reads scene/render/eligible counters twice with a 100 ms host delay,
and rechecks PC. It removes the breakpoint, steps one guest instruction,
verifies destination `0x8037E23C`, and reinstalls the breakpoint before continuing.
Fifteen raw response pairs were decoded and matched to the summary counters.
Passing transcripts contain no register/memory-write commands.

| Attempt | Result |
| --- | --- |
| startup-01 | Connected; unsolicited initial-stop wait timed out; no RSP events file because no packet arrived |
| startup-02 | Explicit status/PC reads and breakpoint acceptance worked; no boundary stop within 30 s |
| startup-03 | Same with 120 s deadline; interrupt reported `0x8034B164` in `SelectThread`; subsequent diagnostic responses were unaligned and rejected |
| startup-04 | With `-d`, three stops pass: scene/eligible 1–3, render 0/1/1 |
| startup-05 | Fresh process, twelve stops pass: scene/eligible 1–12, render 0/1/1/1/1/2/3/4/5/6/7/8 |

The first three full sample objects match across the passing runs. This is
counter/control repeatability, not fighter or stage-state equality. Multiple
loop ticks occurred without another render; rendered frames are unsuitable
as this adapter's tick coordinate. The active scene was not classified.

The verified original ELF disassembly and source
[loop](../../src/melee/gm/gmscene.c#L342) establish the boundary location.
Current upstream [interpreter code](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/Core/PowerPC/Interpreter/Interpreter.cpp)
conditions instruction-breakpoint checking on debugging mode. This suggested
`-d`; the supplied binary then passed. Upstream is corroboration, not a verified
source revision for this older binary. Its
[GDB stub](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/Core/PowerPC/GDBStub.cpp)
provides the protocol model. The client connects locally on port 55121;
upstream binds its listener to all interfaces, so this is not described as a
loopback-only listener. No firewall changes were made.

The final probe sends an explicit initial `?`. On failure it retains the first
interrupt packet and closes; it does not treat subsequent unaligned packets as
register/memory data. This bounded client is not a general debugger reconnect
implementation. The executable was not rebuilt from identified Dolphin source.

## Reproduction

From Windows PowerShell, choose a fresh trial name:

```powershell
.\research\target-test\scripts\run_gdb_boundary_probe.ps1 -Trial startup-new -Count 12
```

Existing trial directories and occupied ports reject. Initial configuration,
RSP packet bodies and results remain under ignored `local/gdb-r21/TRIAL/`.
The executed passing script and original disassembly are retained locally.
No extra dependencies were installed. Python evidence processing used `.venv`.
Validation executed the actual PowerShell/RSP probe and audited retained packets;
it did not add or rerun unrelated Python gameplay tests.

## Next reference-adapter contract

1. **Qualify observer effects.** Stops and explicit single steps may alter guest
   timing and input batching. Stable reads prove only the sampled counters while
   halted. Compare paired execution breakpoints with continue-only transitions
   against single stepping. Vary host pause/read workload while checking consumed
   input, RNG and selected gameplay state. Do not call this an unperturbed oracle.
2. **Capture consumed raw input.** The original loop calls master-pad renewal at
   `0x801A4DE8` and resumes at `0x801A4DEC`. A stronger capture point is
   `0x80377538`, after `OSDisableInterrupts` inside
   [HSD_PadRenewMasterStatus](../../src/sysdolphin/baselib/controller.c#L351).
   Validate call context and MSR interrupt state, then read `HSD_PadLibData`
   (`0x804C1F78`), qcount, qread, queue pointer and the selected four-controller
   48-byte entry. Reject empty queue, invalid pointers/bounds or wrong context.
   Pair this with conditioned master state after renewal and game/fighter state
   at `0x801A4FF0`, using ordered stops and counters. This is proposed, not executed.
   Capturing at the outer call alone is insufficient: interrupts can change the
   queue before the routine consumes it.
3. **Initialize normal Target Test.** Independently enter Pichu on the modern
   runtime; record rules, assets, RNG and input provenance. Create only same-build,
   same-runtime fixtures. Add neutral/edge-input repeats, then target destruction,
   failure, success and exported result timing. Startup did not sample a fighter.
4. **Compare builds on one runtime.** Boot original and instrumented builds
   independently on the same qualified modern backend. Resolve each build's
   boundary address and compare pointer-neutral gameplay and consumed inputs.
   Never transfer states across linked layouts or attribute old-Lua/JIT versus
   modern-interpreter differences solely to instrumentation.

R21 remains in progress. This supplies an original-executable boundary mechanism
for further qualification; headless fidelity, state closure and throughput
remain unmeasured.

## Raw-input follow-up

[The input-consumption probe](gdb-input-validation.md) pairs selected raw queue
entries, conditioned pads and completed ticks. Four fixed-clock connected-neutral
startup runs match recorded state under continue/pause/step/continue controls.
Earlier unfixed-clock/disconnected trials remain capture-only evidence. Active
Target Test and non-neutral input qualification remain open.
