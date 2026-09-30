# Feasibility decision: conditional go for a validation harness

> Historical assessment/evidence: follow the [native implementation plan](native-plan.md)
> for work sequencing as of 2026-09-27. Unfinished reference gates do not block
> the port; the findings below retain their original revision and scope.
> The [current MVP scope](native-plan.md#scope) is unpaused human fighter gameplay
> and physics; ancillary features below create no implementation or acceptance requirements.

**An accurate standalone Target Test simulator is a credible engineering project,
but this checkout is not close to a direct native recompile.** Proceed first with
a reference-tracing and asset-semantics harness. Do not yet commit to a complete
native port or promise high-throughput speedups.

This conclusion is based on executed source analysis, actual asset inspection,
and Linux/Windows host probes. Frame-exact standalone gameplay, complete snapshot
restoration and performance advantages have **not** been demonstrated.

## Evidence that reduces uncertainty

- Both the user-supplied executable and the rebuilt source match the exact repository target SHA-1.
  Dedicated stage/item code and a recoverable scheduler give identifiable seams.
- All 25 normal courses are covered, along with a 26th source-mapped Sheik archive.
  Source and asset counts agree once ordinary Sheik startup is understood: it
  retains Zelda's course. All normal course archives declare ten target slots.
- All 26 mapped course DATs pass the bounded structural decoder. All 228
  source-named fighter archive references are present and hashed. Motion
  containers need their own interpretation; generic DAT rejection is recorded.
- Target completion has a concrete source chain: damage callback, stage flag,
  later pre-scheduler outcome poll, result capture. It is not equivalent to
  deleting an item or immediately stopping when target count reaches zero.
- Normal Ice Climbers Target Test uses solo Popo. This removes a presumed partner
  dependency from the normal-mode requirement; Zelda/Sheik alternate forms remain.
- Native Windows preserves the SDK's 32-bit `long` aliases and the tested RNG
  sequence; Linux does not. Both hosts still have wider pointers and opposite
  byte order from serialized game data. Windows can reduce one repair category,
  but does not eliminate the portability layer.

## Main risks and their gates

| Risk | Evidence / confidence | Required next proof |
|---|---|---|
| Hidden animation dependencies | High: joints drive ECB, hitboxes and target positions; initialization reads animation metadata | Decode motion/script data and compare evaluated transforms to reference |
| Numeric divergence | High: original Linux RNG fails; non-Metrowerks reciprocal-root macro is not equivalent; SDK uses paired-single math | Test reachable math primitives against original execution, then long gameplay traces |
| Incomplete snapshot state | High: globals, queues, pointers, RNG, input history and mutable asset attributes | Audited snapshot slice passes repeat, A/B/A, fresh replay and worker-isolation tests |
| Unsafe presentation removal | High for coupling existence; mode-specific reachability varies | Compare each proposed removal with unmodified reference including RNG and camera-related paths |
| All-course dependency expansion | High: custom collision, material objects, flippers, projectiles and alternate forms | Exercise structural and behavioral exceptions in a coverage corpus |
| Little throughput benefit | Unknown: no whole-game benchmark yet | Equal-workload restore/step/worker benchmark after parity |

## Recommended architecture sequence

1. **Reference-first:** The R21 ring now passes bounded delivery, neutral/jump
   restoration and Lua output-cadence checks. Next validate C-writer nonperturbation
   and unchanged-build behavior, then exact input consumption and target/result
   timing. Retain isolated runtimes and modern-Dolphin comparison. Pichu remains a
   reference fixture; the provisional native pilot is unchanged.
2. **Source reuse with explicit compatibility:** Retain scheduler, action scripts,
   joints, fighter/stage/item collision and required mode logic. Evaluate typed
   asset conversion versus a guest-address representation before fixing a host
   state layout. Avoid blanket camera/effect/animation stubs.
3. **One validated slice:** Provisionally use Captain Falcon's normal course and
   common movement/jump/landing plus one target-breaking attack. This pairs shared
   course initialization with a relatively bounded first move set; it is not a
   claim that all of Falcon's moves are dependency-free. Continue to full moveset
   and course completion only after reference agreement. Source/asset evidence is
   sufficient for this provisional choice, but initialization parity is a gate.
4. **Generalization stress case:** Use solo Popo's course next for destructible
   material/collision machinery, then Jigglypuff's position-gated collision. Add
   projectile/RNG and Zelda-to-Sheik fixtures before claiming broad coverage.
5. **Branching and scaling:** Start with process-isolated workers. Select snapshot
   representation from measured state closure and restore cost, then compare
   short branches to a tuned reference. Thread-safe multi-instance state and
   distributed search are later changes.

An isolated PowerPC executor remains a fallback if native numeric/layout repair
is disproportionate. It would need its own service boundary and correctness
proof; no claim is made that it would outperform Dolphin.

## Work estimate and scope control

Relative effort, not calendar promises: reference instrumentation **medium/high
uncertainty**; asset/motion decoding **large**; numeric and ABI compatibility
**large/high uncertainty**; first complete gameplay slice **large/high
uncertainty**; all-course validation and snapshots **large**. A small number of
header changes cannot substitute for these subsystems. Estimate calendar time
only after the reference adapter and one complete dependency slice reveal the
actual closure and divergence rate.

[Task packets](tasks.json) give implementers bounded next steps and rejection
conditions. Current research supports a conditional go for those validation
tasks, not a conclusion that all portability risks are solved. No full-game speed
measurement or frame-exact claim should appear until the corresponding packet
produces reproducible evidence.

## Additional reference option: Lua Dolphin

The [Lua resource review](lua-reference-review.md) identifies existing memory,
controller and savestate APIs, plus a BTT route. These may reduce adapter effort
and provide a practical emulator branching baseline. The replay has lossy input
export, incomplete controller coverage and timing assumptions that need runtime
qualification. Use playback with cheats off initially: its InputSaver recording
code modifies the game. Lua observations do not replace internal phase/event
traces or resolve native portability risks. [R21L](lua-adapter-qualification.md) exercised normal Pichu gameplay and acknowledged
save/load; three neutral 600-scene-group projections repeat exactly. Its trial
completed-tick selector is rejected because observations mix processing intervals.
This narrows adapter work to a source-placed coherent record, while leaving the
conditional standalone feasibility verdict and performance question unchanged.

## R21 boundary prototype follow-up

[The source-placed prototype](boundary-probe.md) built and delivered 4,502
consecutive records, then rejected one missed publication. R21 remains in
progress: replace single-slot storage with an ordered ring and explicit overflow
detection before gameplay expansion. No gameplay or nonperturbation comparison
passed in this run; the conditional standalone feasibility verdict is unchanged.

## R21 ring iteration

[The ring validation](ring-validation.md) supersedes the single-slot retention
failure: tested records are continuous, three 600-tick neutral branches match,
120-tick jump and A/B/A checks match, and immediate/deferred Lua output agrees.
These are same-build selected-field checks, with the C writer always enabled.
R21 remains in progress. C-writer nonperturbation and unchanged-build comparison
are next, alongside exact input scheduling and target completion. No standalone
simulation fidelity or speedup follows from these results.

## R21 interior writer control

[Same-layout on/off/on comparisons](writer-control-validation.md) now match
selected endpoints for neutral through 600 ticks and held X through 60 ticks.
The active X/120 trial reached game over and was rejected; a separate terminal
comparison matched that game-over endpoint in all three arms. Only the N−1
interior ring captures differ; shared START/END sampling and control remain.
This narrows the observer question but leaves original-build parity, exact input,
target completion and the standalone performance verdict open.

## Original-code debugger boundary follow-up

The [modern Dolphin debugger probe](gdb-boundary-validation.md) passes 15
original-DOL startup boundary stops across two fresh processes. This offers
an instruction-placed observation mechanism without relinking the game. It
does not yet qualify Target Test gameplay, exact consumed input or debugger
nonperturbation. Same-runtime original/instrumented comparison remains pending.

## Raw-input follow-up

[The input-consumption probe](gdb-input-validation.md) pairs selected raw queue
entries, conditioned pads and completed ticks. Four fixed-clock connected-neutral
startup runs match recorded state under continue/pause/step/continue controls.
Earlier unfixed-clock/disconnected trials remain capture-only evidence. Active
Target Test and non-neutral input qualification remain open.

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

This enables a bounded initial regression corpus. The subsequent
[paired input/state capture](paired-input-validation.md) validates consumed raw
input, all three controller layers and stronger object identity over these eight
ticks. Two cold boots match every sampled field with 0/100 ms observation pauses.
The first neutral tick retains the CSS Start-release history, which a standalone
reset must preserve. Longer observer/cross-core comparisons, timer activation,
non-neutral gameplay and same-runtime restore remain open; R21 and full
simulation fidelity are not complete.
