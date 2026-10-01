# Headless portability assessment

> Historical assessment/evidence: follow the [native implementation plan](native-plan.md)
> for work sequencing as of 2026-09-27. Unfinished reference gates do not block
> the port; the findings below retain their original revision and scope.
> The [current MVP scope](native-plan.md#scope) is unpaused human fighter gameplay
> and physics; ancillary features below create no implementation or acceptance requirements.

Source baseline: `800752fd81d8d6765fc2dc48584e3ded7f353289`.
**Observed** means source inspection or a named experiment; **inferred** is an
architectural consequence; **unresolved** needs a broader audit or runtime check.

## What the host experiments establish

Reproduce with `.venv/bin/python research/target-test/scripts/host_probes.py`.
Raw compiler commands, diagnostics, compiler identity, and source hashes are in
[the Linux experiment record](experiments/host-probes-linux.json).

| Experiment | Observed result | Limit |
|---|---|---|
| Original headers, Linux x86-64 | `u32`/`s32` are 8 bytes; archive header 64 bytes rather than 32 | A successful compile does not preserve the original ABI |
| Original Windows headers and RNG | 32-bit integer aliases and eight expected RNG outputs; pointer 8 bytes, archive 104 | Native MSVC measurement; still little endian and not a gameplay test |
| Original RNG source, seed 1 | Second output is 8964131 rather than source-model 51235 | Compared against explicit 32-bit arithmetic, not a Dolphin trace |
| Temporary fixed-width typedefs | Eight RNG outputs agree with the 32-bit source model | Only this sequence/function was checked |
| Fixed-width archive layouts | Header becomes 32 bytes, archive object remains 104 rather than original 68 | Pointer widening is independent of integer width |
| Archive compile with fixed widths | Conflicting OS sound-mode declarations remain | Some declarations spell `unsigned long` directly |
| Isolated archive parser | A valid empty big-endian synthetic archive returns -1 on this host | OS logging shim, no relocations or game assets in this test |
| Representative original translation units | Archive, fighter collision helper, SDK vector source fail syntax checks | Minimal command, first errors only; not a full build-system port |
| Synthetic multiply-add | Separate evaluation gives 0; fused gives -2^-46 | Demonstrates sensitivity, not an observed Melee divergence |

The temporary header and OS logging substitutions exist only under a temporary
directory during the probe. Production headers are untouched. There is no tested
host gameplay loop, full-engine reset, or performance speedup in these results.

## Dependency boundary

Apply this inventory only to supported fighter and physics paths. Scheduler
eligibility for unpaused gameplay and result timing remains core; pause/unpause
behavior is outside the MVP.

| Subsystem | Initial treatment | Evidence and unresolved work |
|---|---|---|
| Object scheduler and lifecycle | Retain | `src/sysdolphin/baselib/gobj.c:88`; [frame contract](frame-contract.md). Priority, insertion, deletion and unpaused process eligibility affect gameplay. |
| Fighter state dispatch, physics, map and attack collision | Retain | `src/melee/ft/fighter.c:897`; [fighter inventory](fighters.md). Transitive callbacks and articles must be closed for each supported case. |
| AObj/FObj/JObj/RObj animation and transforms | Retain reachable portions | `src/melee/ft/ft_081B.c:54` binds ECB to joints; hitboxes and moving targets also use joints. Rendering removal does not justify discarding skeleton evaluation. |
| Archive loading and allocation | Replace representation or emulate original address space | `src/sysdolphin/baselib/archive.c:7` adds base pointers into 32-bit asset slots; `:27` copies the header without endian conversion. Need typed decoding or explicit guest pointers throughout the retained closure. |
| Controller sampling | Replace hardware transport; preserve conditioning/history | Reference boundary must distinguish raw PAD, clamped HSD status and fighter inputs. No direct mapping from a button mask to full controller state. |
| Clock/retrace/DVD/OS services | Replace under explicit deterministic contracts | `src/sysdolphin/baselib/video.c:340` waits for retrace; `src/melee/gm/gmmain.c:156` seeds from OS ticks. Inventory reachable calls before replacing clocks or I/O wholesale. |
| GPU command submission and audio device output | Candidate removal | Must preserve callback completion, allocations, RNG consumption and observable side effects. No stub has passed differential gameplay validation. |
| Effects and particles | Conditional retention or side-effect-preserving replacement | `src/melee/ft/kinds/ftPikachu/ftpikachuspecialhi.c:196` consumes RNG for effects; particle code also calls shared random functions. Audit seed aliases/call order. |
| Camera/HUD | HUD is display-only: model only its gameplay effects; audit camera before removal | `src/melee/ft/fighter.c:1595` consults camera/magnify logic in damage behavior. HUD paths are retained only for gameplay state, timing or shared RNG, per the [HUD boundary](native-plan.md#hud-boundary), which also records the open magnifier-damage question. |
| Save/menu/results | Retain initialization/result semantics, then bypass UI | Stage choice precedes Zelda-to-Sheik startup conversion; result timing differs from the target-hit callback. A direct start must reproduce those semantics. |

## Numeric and compiler hazards

**Observed:** `configure.py:278` uses Gekko alignment and floating-point contraction.
SDK vector/matrix code contains paired-single assembly, fused operations and
reciprocal-square-root estimates (`libs/dolphin/src/dolphin/mtx/vec.c:106`).
Existing C alternatives are candidates, not proven equivalents.

**Observed:** `src/placeholder.h:13` defines non-Metrowerks `__frsqrte(x)` as
`sqrt(x)`. Gameplay callers include map collision and Zelda recovery. This is not
a mathematically equivalent reciprocal-square-root operation. A host build that
accepts this macro cannot be treated as accurate without replacement and tests.

**Unresolved:** Exact reachable Gekko arithmetic semantics, rounding at storage
boundaries, estimate instructions, signed shifts/overflow, aliasing, bitfields,
enum/layout assumptions, and host optimizer behavior. Disable fast-math for
initial probes; select explicit contraction/rounding behavior per validated
primitive rather than treating one compiler flag as a global solution.

## Architecture decisions

**ADR-001 — conditional recommendation:** Reuse source at the gameplay subsystem
boundary, retaining scheduler, animation, stage and item machinery. Introduce a
small platform/numeric layer only after tracing establishes its contracts. The
evidence rejects a direct recompile with rendering calls deleted.

**ADR-002 — first worker model:** Prefer isolated processes for the initial
runtime experiment. The current code has extensive globals and pointer-linked
state. Do not promise multiple thread-safe instances in one process. Compare a
stable-address arena snapshot against a serialized state graph after the state
inventory is closed. Immutable asset sharing requires an audited freeze point:
Young Link initialization writes through archive-backed attributes.

**ADR-003 — fallback to evaluate:** An isolated PowerPC execution environment
could preserve address/layout behavior and act as an intermediate oracle, but
requires hardware/service replacement and instruction fidelity. Independence
from Dolphin alone does not establish throughput advantages. Do not build this
fallback before quantifying the native compatibility work and a baseline.

**ADR-004 — interface capabilities, not committed ABI:** A future harness needs
initialize(version/assets/course/start conditions), step(raw controller packet),
observe, reset, snapshot, restore, and destroy. Snapshots must identify build and
asset set; reject incompatible snapshots. No C API, Python binding, or wire format
is implemented here. [State and oracle](state-and-oracle.md) defines the research
boundary and required observations.

## Performance experiment to run once the native build matches its Dolphin references

Use the same recorded input corpus and start states for the Dolphin reference and the native candidate.
Measure branch lengths 1, 8, 60 and 600 simulation frames; workers 1, 2, 4 and up
to available physical cores. Record median and p95 wall time, simulated frames/s,
branches/s, restore time, startup time and resident memory. Use warm-up plus at
least 30 timed batches and report their exact workload/repetitions. Separate
instrumented correctness runs from throughput runs. Verify final state/event
digests outside the timed region. Measure Windows-native stepping separately from
WSL IPC. Do not compare microkernels against complete Dolphin gameplay.

Break-even for a branch is candidate restore plus N candidate steps versus
reference restore plus N reference steps. There is currently no measured
full-game value for any term. GPU/RL/distributed search and a numerical speedup
target are intentionally deferred.
