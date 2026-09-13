# R21 reference adapter — current bounded capability

Use the original DOL with the [stable modern Dolphin runtime](stable-dolphin-runtime.md)
for new Pichu reference captures. R21 remains in progress. The accepted report index
is [reference traces](experiments/reference-traces-v3.json); each report owns its
scope and immutable evidence hashes.

## Current adapter contract

- Windows-local debugger client127.0.0.1:55121; verify actual listener ownership
  and bind address before connecting. The validated listener is wildcard IPv4.
- Fixed executable installation/hash; new process and explicit isolated `-u`
  directory, fresh save/movie/work/temp/evidence and unused trial name every time.
- Pinned CPUCore 1, single CPU thread, fixed RTC, connected controller 0, background
  execution enabled and update checks disabled. Archive exact initial settings.
- The paired V4 runner captures consumed raw input with interrupts disabled, then
  master/copy/game layers and completed gameplay state. Its completed boundary is
  PC801a4ff0 with counters(t,t−1,t). Preserve full byte payloads and packet ranges.
- Validate identity/route, object bounds/backlinks, counter continuity, input
  conditioning, timer/control alignment and every retained field across repeats.
  Stop at the first difference and preserve the smallest failing trace.
- Phase-aligned state saves use predecessor801a4fec and explicit CPU-job release;
  restore acknowledgement requires both owned UI completion and exact checkpoint
  equality. Checkpoints100 and130 are bounded validated cases.
- New held replay V3 uses the tested append-only UI JSONL protocol. Archive the
  runner, support, owned UI helper and logging module. Accepted older versions
  remain frozen; see [held replay](held-replay-validation.md).

[Paired input](paired-input-validation.md), [timer/control transitions](transition-validation.md),
[phase replay](phase-replay-validation.md) and [observer comparison](observer-validation.md)
describe the measured coverage. The first effective X/KneeBend tick is 85, JumpF 88,
HUD 124 and timer 125 for the accepted earlier action movie. The later state-edge
movie presses 126 and releases 136. Movie polls and gameplay ticks are distinct;
never transplant an estimated offset without auditing consumed input.

## Boundaries of qualification

The completed-only observer matches all shared fields over 140 ticks with fewer
stops. Both arms still use a debugger. The older Lua source-ring and writer-control
results remain useful in their own runtime/build/layout; their states cannot be
imported into modern Dolphin or treated as original/instrumented parity.

Current same-run/repeated comparisons retain raw pointers and padding to detect
changes. They are not a complete pointer-neutral interchange trace or full fighter/
physics snapshot. [State and oracle](state-and-oracle.md) defines the broader
contract still to implement. Successful target completion and result offset now
repeat on the corrected route; full observer nonperturbation, pointer-neutral
interchange and cross-core/build parity remain open.
No full simulator, cold-cache isolation or throughput qualification is implied.

No firewall change or prompt dismissal is part of routine setup. Earlier captures
worked with a visible untouched prompt and Block rules. Later broad Allow rules
persist, with unknown change actor/time. Any future firewall change needs explicit
approval and an exact rollback. NVIDIA cache writes also remain outside the fresh
Dolphin user directories. Read [the handoff](r21-handoff.md) before resuming.

## Natural failure and first-target follow-up

[Natural-failure validation](terminal-validation.md) now verifies death/stock176,
outcome177 and exported match frame52, with equal complete results from a
no-gameplay-interior-stop arm and a fresh100ms trace. [First-target validation](first-target-validation.md)
adds repeated150-tick captures and the actual damage callback10→9. Its candidate
linear route timing is rejected at126; the smallest input counterexample is
preserved. Original Lua replay/full-clear timing remains unqualified. See
[harness readiness](r21-harness-readiness.md) for the useful interface contracts
and remaining native-development gates.


## Corrected successful route follow-up

[Poll markers](poll-mapping-validation.md) measure the one-poll stride at107→108.
[Geometry comparison](route-geometry-validation.md) identifies the missed static
T2 and tests a separate one-poll timing intervention. The corrected movie matches
all intended consumed inputs85–446 and breaks all ten targets in two fresh full
traces with0/100ms pauses. Every retained field matches. [Completion validation](route-completion-validation.md)
records final target446, success447 and frozen/exported match frame322. The original
failed movie and timing counterexample remain immutable. The no-interior-stop
successful endpoint control matches every retained VS-exit/export field. Original
Lua timing is not a general poll-to-tick API. Use measured consumed inputs for native harness development.
