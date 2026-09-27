# R21 reference adapter — current bounded capability

Use the original DOL with the [stable modern Dolphin runtime](stable-dolphin-runtime.md)
for new Pichu reference captures. R21 remains in progress. The accepted report index
is [reference traces](experiments/reference-traces-v22.json); each report owns its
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
changes. The [versioned partial projection](reference-projection-validation.md)
adds explicit identities, exact retained bits and documented reference exclusions.
[V2](joint-bindings-validation.md) adds primary joint links/flags and active hitbox
bindings at tick 1 and ticks 85–180, with exact repeat and relocation controls.
[V3](item-lifetimes-validation.md) adds proven retired item-victim identities at
completed154–180, with repeated lifecycle/packet evidence and rejection controls.
[V4](scheduler-validation.md) adds complete ordered scheduler graphs at four
completed154–180 boundaries and twenty process retirements, with exact full-route
packet repeats. The separate startup constructor intervention remains rejected on
three raw padding bytes; `+0x34` is still excluded. [V5](invocation-validation.md)
adds actual dispatch/return order over completed155–157, including delayed target
removal after its callback returns. All 437 visited processes invoke in that successful-route fixture. The separate
[pause/resume fixture](pause-validation.md) adds 420 actual mask skips and 437 resumed
calls, with exact independent Control equality and complete 0/100 ms Trace repeats.
Its 227-identity scheduler sidecar is separate from V5 and has no outcome/export.
The separate [allocation fixture](allocation-validation.md) adds observed
generations for three new GObj, twelve process and one item lifetimes, all reusing
freed addresses. Its partial ledger matches seven graphs and exact Control/Trace
repeats through 240. Epoch/flag skips, other delayed actions, general allocator
coverage, active collision behavior across reuse, thrown ownership and uncaptured animation/asset
coverage remain gaps. [V6 primary hitbox flags](hit-flag-validation.md) now compare
45 active flag observations using original-DOL bit accesses, retaining residual
and inactive bits as exclusions and recovering V5 exactly. The [victim reuse companion](victim-reuse-validation.md)
now retains 158 proven references, including six disabled target references whose
address holds the live jolt. It preserves insertion history and address equality
independently, with exact repeats and synthetic relocation/corruption controls.
[V7](partmaps-validation.md) adds the two original-asset map slices and a complete
observed interpolation graph at 97 boundaries, retaining 46 separate interpolation
joint identities. Its fresh repeats and old-stream/field comparisons pass;
interpolation matrices and animation-object state remain uncaptured. The separate
phase companion retains primary/stage joint stored matrices at four selected ticks.
These views are not a complete pointer-neutral interchange trace or full fighter/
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

The corrected [two-jolt companion](two-jolt-validation.md) preserves the route
through 176, releases left at 177 and consumes B178/238 from Wait. Distinct jolts
appear at 195/255, overlap 255–277, and the first retires at 278. Recovery at 235/295 and
survival through 300 repeat. Removing 904 added exchanges per Trace restores its Control;
full 0/100 ms Trace streams and 260-generation views match. This companion remains
separate from V7 and does not qualify projectile hits or a platform deadline.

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

## Silent host output

[The new Null runner](scripts/run_gdb_null_audio_v1.ps1) uses
`[DSP] Backend = No Audio Output` with the existing emulated DSP settings.
[Neutral240 validation](null-audio-validation.md) matches every retained field
of the accepted control. `Backend = Null` is the wrong spelling for this pinned
build. Two [joint capture repeats](joint-bindings-validation.md) now also match
the full successful route and result records with silent output and added reads.
That is a combined intervention; keep old runners frozen and audit each migration.

The [cardinal HSD fixture](conditioning-validation.md) now qualifies connected
port0 clamp/ADC/normalization and independent master/copy/game button histories
through244, with complete consumed-case order and exact Control/Trace repeats.
The [fighter conversion companion](fighter-input-validation.md) now binds live
ordinary dead zones, the Target Test C-stick gate, trigger combination and
input-history/edges at 96 direct before/after stops. Exact Control/Trace and
0/100 ms repeats pass. Digital/hitlag/CPU/error paths, cross-tick history/timers
and broader input cases remain open. The [selected phase companion](gameplay-phases-validation.md)
now records 103 states after PAD/scene/pre-GObj/every occupied priority/completed
on four ticks, with exact old-stream recovery and fresh delayed equality. Its
partial view binds declared fighter hurt capsules and the JObj ECB variant;
missing item/phase-local references and wider fixture/observer coverage remain open.

The [phase-local hitbox companion](phase-hit-validation.md) now binds44 active
hitbox observations and20 insertion-proven victim references (2 live/18 retired)
across all103 selected states. Full target Item/root-joint validation now passes in the separate companion below.

The [full target Item companion](phase-items-validation.md) now adds 943 full
Item/root-joint observations at 103 states per arm. Removing 4,715 added
exchanges recovers the entire accepted phase stream and all old fields; fresh
0/100 ms streams, typed values and prior hitbox provenance match exactly.
The observed Fixed ECB, damage and owner fields remain bounded to target kind209.
Other ECB variants, nonzero hitlag, enabled alternate ownership and projectile
hitboxes require separate fixtures. All 318 tests pass; V19 preserves 32 reports
and 2,117 overlapping evidence hashes. R21 remains in progress.

The [direct projectile-hit companion](projectile-hit-validation.md) now binds
jolt kind 91 / serial 10, hitbox 0, to target slot 199 / serial 0, hurt capsule 0,
at tick 150. It records damage 10 and retirement of the target followed by the
jolt. Full control recovery and exact 0/100 ms repeats pass. All 329 tests pass;
V20 preserves 33 reports and 2,213 overlapping evidence hashes. Movement/ECB,
broader input/RNG, observer and reset coverage remain open.

The [movement route companion](movement-route-validation.md) now records movement,
ECB history and collision surfaces at all 446 completed route ticks. Full jumps
at 188/270 and a short hop at 399 bind to live flags and attributes. Complete
control recovery and exact 0/100 ms repeats pass. All 345 tests pass; V21 preserves
34 reports and 2,310 overlapping evidence hashes. Walking/stopping and an
eligible-floor Pass fixture remain open, along with broader input/RNG/observer/reset
coverage. R21 remains in progress.

The [ground movement fixtures](ground-movement-validation.md) now qualify walking
in both directions at two stick magnitudes, completed turns, acceleration and
neutral stops on the moving floor. Each variant passes independent Control
recovery and exact fresh 0/100 ms movement/ECB repeats through tick 160.
The first fixture's missing-walk rejection remains preserved. All 356 tests pass;
V22 preserves 35 reports and 2,507 overlapping evidence hashes. WalkMiddle/
WalkFast, Run/RunBrake,
eligible-floor Pass and broader input/RNG/observer/reset gates remain open.
R21 remains in progress.
