# First-divergence development loop

The day-to-day loop for porting: validate qualified DTM cases, choose the next
slice, diagnose a failure, fix it and ratchet the floor. Dolphin references are
captured once per recording ([recordings and capture](dtm-validation.md)) and reused
across every native edit. The per-fighter procedure is the
[porting playbook](fighter-extension.md).

## Validate and inspect

Run from the repository root with `.venv`. Choose a fresh output directory for
every run; neither previous results nor qualified references are overwritten.

```sh
.venv/bin/python -B research/target-test/native/validate_case.py run --case-file research/target-test/local/phase3/pichu11-95-v5-case/case.json --build-dir build/<iteration>/native-gate --asset-root research/target-test/local/extracted/files --output build/iteration-pichu11-01
.venv/bin/python -B research/target-test/native/validate_case.py inspect --report build/iteration-pichu11-01/comparison.json
```

Add `--sanitize` and use a separate build directory for ASan/UBSan. An explicit
`--executable` must match a current build manifest. `--build-dir` always invokes
the incremental builder; successful compile/link outputs are reused only when
commands, compiler, inputs and output hashes match. Failed link probes are rerun.

`comparison.json` contains the typed result, matched prefix, failing coordinate,
expected/actual values, input provenance, last observed fighter state, executable
and package identities, timings, and a reproduction command. `native.jsonl` and
`stderr.txt` retain the observed records and process diagnostics. The first failure
is the first difference in required observed fields, not proof of its root cause.

The native process emits `btt.native-stream.v1` tick envelopes after all tick data
and terminal metadata. It waits for `continue TICK` or `stop` on stdin before
advancing. The comparator validates the full reference coverage before execution,
then compares each complete tick. A mismatch stops before the next tick executes.
An unsupported service retains its prefix and a distinct result. Missing evidence,
malformed records, early termination, timeout and crash never count as passes.
A native failure envelope always starts on its own line. If the process fails while
a record is half written, the harness still drains stdout and stderr, classifies the
run by the native failure, and keeps the native message plus a `harness:` note with
the exit status or signal in `comparison.json` and `stderr.txt`.
Retained calibrated cases run on the same shared course path, with their own Dolphin
comparisons.

## Choose the next slice

`frontier.py` orders a fighter's motion states by the earliest tick at which a
qualified full reference occupies them after the current native matched prefix.
The first row is the next slice those references require; per recording it gives
first-reached and next-unmatched ticks, entry spans and the state entered from.
A transition can fail inside the exiting state's callbacks, so check that state too.

```sh
.venv/bin/python -B research/target-test/native/frontier.py --fighter pichu --build-dir build/<iteration>/native-gate --output build/frontier-pichu-01/frontier.json
```

Each matched prefix comes from evidence: the ratchet floor file
`coverage/ratchet-floors.json` (bound to its case file hash), `--comparison`
reports (bounded and full cases of one recording share its origin and movie),
or an explicit `--frontier CASE_ID=TICK`. A recording without evidence uses
frontier0. Statuses describe action occupancy on observed ticks, not callback or
branch coverage. Retained calibrated-seed fixtures appear only in each row's
`calibrated_fixtures` field and never change status or order.

`--build-dir` adds, per row, the motion-table callbacks that build traps or lacks
and the original functions reachable from them that it lacks (`missing_closure`,
with call depth, caller, module and the edge that reached it). The closure, built
from the original PowerPC objects (`build/GALE01/obj`), follows direct calls,
function addresses taken in code and a fixed set of dispatch tables: each state's
own motion-table row, the fighter's non-item `ftData_*` kind-table entries (from the
code that indexes them) and the `ftaction.c` and `lbcommand.c` command handlers. It does no general
pointer analysis, and per-state closures do not expand motion-table dispatch into
other states.

`port_summary` deduplicates both lists across reached states and across the whole
fighter table, lists the fighter's kind hooks, and records the build, call-graph and
module-scope identities. [`coverage/module-scope.json`](coverage/module-scope.json)
classifies modules: `in_scope` modules form the port list; `excluded_coupled`
modules (HUD RNG and banner timing, magnifier, effect spawning, particle generators
and sound-selection RNG) are
listed separately; `excluded` modules are only counted. Unmatched modules stay in
the port list as unclassified.
[`coverage/state-reachability.json`](coverage/state-reachability.json) disposes
motion states that need another fighter (holding or being held, thrown, captured
by another fighter's special) or a general item (item shooting, Screw Attack, Warp
Star, Hammer, Like Like, Barrel Cannon) in this envelope, each with cited source entry
points. Item pickup, carry and throw states stay open because fighter articles use
them, and states entered by a hit's element stay open. `excluded_by_decision`
records a user scope decision rather than a source proof (item swing and mushroom
states), with who decided, when, and the evidence question it leaves open. Every
disposition is removed from the port lists and checked against the references.
Disposed states leave both summaries; functions they share with open states stay
listed, and those reached only through them are counted under `unreachable`. A
reference or retained fixture that reaches a disposed state fails the run, because
it falsifies the disposition. Shared code still lists branches for other kinds and
unreachable conditions, so treat the summary as a porting list, not a reachability
proof. `--no-closure` reports callbacks only.

## Investigate a window

Choose a short interval around a concrete failure; replay still starts cold.

```sh
.venv/bin/python -B research/target-test/native/validate_case.py diagnose --report build/iteration-pichu11-01/comparison.json --window 94:96 --families callbacks,collision,joints,rng --output build/iteration-pichu11-diagnostic01
```

This writes an immutable diagnostic request, executes native diagnostics, and
writes `commands.json` containing exact launcher `-Plan`, capture, `enqueue` and
import commands. Run `enqueue` to hand the capture to the
[capture queue](../dolphin-launcher.md#capture-queue) and `wait` on it, or execute
`plan` and then `capture` serially through the stable launcher yourself. Do not interrupt or overlap another Dolphin session. Import only after
the capture has finished. Native source changes never require a baseline recapture.

The diagnostic profile currently selects three common fighter scheduler callbacks:
`Fighter_procAnim`, `Fighter_procCollPos`, and `Fighter_procCollResolve`. Families
can be selected independently:

- **Callbacks:** callback entry/exit and fighter action.
- **Collision:** entry/exit positions, velocity, environment/floor flags and normals
  at the two selected collision callbacks.
- **Joints:** fighter root local transform, flags and existing matrix at selected
  callback boundaries. Dirty matrices are read without forcing evaluation.
- **RNG:** shared `HSD_Rand`/`HSD_Randf` seed transitions and return values; selected
  enclosing callback context when available.
- **Skeleton:** each joint-sourced ECB load (`mpColl_LoadECB_JObj`) of the fighter,
  at entry and exit: the CollData position, ECB and desired ECB, then every joint
  of the fighter tree depth first (child before next sibling) with its flags, local
  rotation, scale, translation and stored matrix. Use it when a collision push
  differs by rounding and the ECB, which comes from joint world positions, is the
  remaining input. Requires `dtm-diagnostics-v4`.
- **Generators:** with `--profile effects`, at entry to each effect pass
  (`efLib_particles_proc_main`/`_aux`, `hsd_8039EE24`): every particle generator in
  list order (kind, type, bank, link, id, life, generator life, random, count and
  child count), the insertion cursor `hsd_804D78F8` as a list index, then every
  particle list (kind, bank, id, command offset, life and owning generator as a list
  index). Use it when the RNG callers match but are arranged differently: the list
  order decides which generator each shared draw feeds. Requires
  `dtm-diagnostics-v5`.

`--profile effects` adds the effect passes as context: `efLib_particles_proc_main`/`_aux`,
`hsd_8039EE24` (particle generator update) and `efAsync_QueueProcessDeferred`, as
entry/exit events with entity `context`. Every RNG draw then also names its `caller`,
the original function containing the draw's return address (from
`config/GALE01/symbols.txt` for captures, from the executable's symbols for native
runs, with GCC clone suffixes removed), and its `callback` is the innermost enclosing
hook. `fighter` is the default profile.

The runner follows the case's capture request:

| Case request | `fighter` profile | `effects` profile |
| --- | --- | --- |
| `btt.capture-request.v1` (Pichu phase-3 cases) | `dtm-diagnostics-v1`, request `btt.diagnostic-request.v1` | `dtm-diagnostics-v2`, request `btt.diagnostic-request.v2` |
| `btt.capture-request.v2` (`dtm-gameplay-v4`/`v5` recordings, e.g. Mario) | `dtm-diagnostics-v3`, request `btt.diagnostic-request.v3` | same, with `"profile": "effects"` |
| `btt.capture-request.v2` with the `skeleton` family | `dtm-diagnostics-v4`, request `btt.diagnostic-request.v4` | same, with `"profile": "effects"` |
| `btt.capture-request.v2` with the `generators` family | not available | `dtm-diagnostics-v5`, request `btt.diagnostic-request.v5` |

`dtm-diagnostics-v4` is `dtm-diagnostics-v3` plus the skeleton hook, and
`dtm-diagnostics-v5` is v4 plus the generators family; other requests keep v3 so
their evidence and procedure are unchanged.
`dtm-diagnostics-v3` checks the request's `expected_setup` (fighter, course,
costume) instead of a fixed Pichu setup and observes the `dtm-gameplay-v5` fighter
state every tick, so a v5 baseline can be compared. One runner serves both profiles;
the request's `profile` selects the permitted hooks. It also accepts v1 case
requests, but v1 cases keep the runners their existing evidence used. The launch
`CaseName` is the `local/phase3` directory whose `capture-request.json` matches the
reference capture's request by SHA-256, because re-recorded cases (for example
`mario12-50-v5`) keep their original request ID.

These are selected observations, not exhaustive callback, contact or skeleton
coverage. Additional hook profiles need source/offset review and qualification.
Fighter identities use player slots; joint identities use semantic paths. Raw
addresses never serve as cross-runtime entity identities. Event coordinates carry
scene tick, phase and ordinal. An unobserved requested family is incomplete.

Diagnostic import verifies capture identities and compares all lightweight
baseline observations through the requested endpoint against the original capture,
including the v5 fighter state when the baseline has it.
If instrumentation changes them, the capture is rejected. Qualified diagnostic
sidecars are compared separately; an internal diagnostic difference does not
rewrite baseline gameplay evidence or identify an unobserved underlying cause.

## Fix and revalidate

Use one build per iteration. Rebuild from the current tree with `gate.py` into a
fresh out-root, then run the ratchet, the frontier worklist (`--build-dir
<out-root>/native-gate`) and any `validate_case.py` comparisons against that same
`<out-root>/native-gate` build and its `-sanitize` sibling. Do not mix results from
builds of different trees.

Inspect the original source for the first failure, make the smallest supported
change, rebuild, rerun the gate and retain the extended matched prefix with
`ratchet.py raise`. Stop at the next unsupported path unless porting that path is
part of the current work.

Register a new case once it reaches a passing stop:
`ratchet.py add --case-file <case.json> --comparison <comparison.json>` records
floor 0 with that stop, taking the case's identity from the case file.

```sh
# Full gate (includes fighter_structure); use --only fighter_structure for a quicker loop.
.venv/bin/python -B research/target-test/native/gate.py --out-root build/<iteration>
.venv/bin/python -B research/target-test/native/ratchet.py raise --report build/<iteration>/native-gate-runs/<timestamp>/opt-fighter_structure.json
.venv/bin/python -B research/target-test/native/ratchet.py show
```

Regressions are full-reference floors rather than truncated cases.
[`coverage/ratchet-floors.json`](coverage/ratchet-floors.json) (`btt.ratchet-floors.v2`)
records, per qualified case, its case and Dolphin reference hashes, the minimum
continuous matched prefix and the expected stop: result category, tick, unsupported
service symbol, native failure message and the requested action of a rejected
transition (null where diagnostics do not provide them). `fighter_structure` runs every
full reference on both builds. It fails on any divergence, mismatch, protocol or
execution failure, on a prefix below the floor, on any different stop identity at the
floor, or when the builds' native records differ (wall-clock fields excluded). A
longer prefix passes and is reported as raisable; `raise` records it from a passing
two-build report, or from one whose only failures are changed stops at unchanged
floors. Raised entries record the measuring builds' source-tree identity. Floors are
never lowered. `ratchet.py show` prints the current floors.

Build reports record the git revision plus `tree` (`build_identity.py`): whether the
build-relevant tree was dirty and a hash of the uncommitted diff and untracked
sources. Comparison reports carry it as `build_tree`.

The gate checks both build variants, existing retained evidence, deliberate
input/state discrepancies, strict stop-before-next-tick behavior and cache faults.

Caches default to ignored `build/native-iteration-cache`; override with
`--cache-root`. Reference decoding keys include evidence, request and decoder
identities ([caches](README.md#caches)). Asset packages use converter/options and
input-asset identities. Corrupt entries fail explicitly; use a fresh cache root to
rebuild without deleting evidence. Build, preparation, reference loading, native
execution/acknowledgment and comparison timings are separate. Reused references
report zero capture cost; diagnostic captures carry their own elapsed runtime. No
snapshot or throughput claim follows from these measurements.

## Iteration cost

Measured 2026-10-06 on a 16-core machine, current tree, warm caches unless noted.
The native simulation itself is a small part: a full 842-tick reference executes
in 0.15 s and compares in 0.04 s.

| Step | Checkout on `/mnt/c` (9p) | Checkout on ext4 |
|---|---|---|
| `build_skeleton.py`, cold caches | 2 min 58 s | 29 s |
| `build_skeleton.py`, warm caches, fresh out-root | 2 min 4 s | 8 s |
| `validate_case.py run`, one full reference | 12 s | 2 s |
| `gate.py`, both tiers, 70 runs | 4 min 9 s | 55 s |

On 2026-10-11, with 22 ratchet cases run in parallel, a full gate on ext4 took
68 s (builds about 25 s, tests 40 s) and `gate.py --quick --only fighter_structure
article_survey numeric_audit` 39 s.

Before the content-keyed caches (2026-10-05) a build took 5 to 5.5 minutes on
either filesystem, almost all of it libclang contraction passes serializing in a
thread pool, and a full gate 9 minutes on `/mnt/c`.
