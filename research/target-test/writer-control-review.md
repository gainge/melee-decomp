# R21 same-build writer control review

The initial sections review the experiment design; the final section independently
audits its implementation and executed evidence. The existing [ring validation](ring-validation.md) establishes bounded
delivery and selected-field repeatability while the C writer is enabled. It does
not establish that the writer leaves gameplay unchanged.

The proposed control is useful: restore one fixture into the **same executable**,
keep its allocations and common control logic, enable or skip intermediate ring
captures, and obtain the endpoint from one common source-placed sampler. This can
test effects of the intermediate capture work on the selected endpoint fields.
It cannot remove the shared control/sampler overhead or establish parity with the
original executable's layout.

## Boundary and arming contract

Keep the existing post-GObj/post-counter, pre-render location, before
`HSD_PerfSetCPUTime`. The game can consume several queued ticks before rendering;
the unconditional scene counter is a tick coordinate, not a rendered-frame
coordinate. Source: [game loop](../../src/melee/gm/gmscene.c#L303).

The most important additional gate is an acknowledged start at this boundary.
Lua's observation of a scene counter does not identify the exact instruction
where arming occurs. The [earlier timing failure](lua-timing-analysis.md) already
demonstrated gameplay changing before that counter advances. A savestate load
callback alone does not prove identical first resumed input consumption.

A strong bounded implementation would:

1. Restore the same executable/fixture and await the load acknowledgment. Reset
   Lua host state explicitly; a guest restore does not rewind that state.
2. Publish an arm request with an epoch/request ID, desired mode and horizon.
   Write the ready/commit word last. The guest accepts it only at the named
   boundary, never while interpreting partly written parameters.
3. Capture a START record using the same sampler in both arms. Acknowledge its
   actual unconditional counter, and set the target to that counter plus N.
   Compare start payloads directly across the arms before interpreting endpoints.
4. For boundaries strictly between start and target, enable or skip the ring
   writer according to the arm. At the exact target, take the common END record
   before any mode-dependent writer call at that boundary.
5. Commit the endpoint and enter a terminal mode. Do not resume navigation
   capture automatically while the host is reading it.

This convention yields N elapsed ticks and N−1 differential intermediate writer
calls. Another convention is possible, but the manifest must state its exact
call count and order. If Lua supplies the start counter instead, the guest must
acknowledge that exact boundary, reject a missed start, and supply an equivalent
start snapshot. Do not silently shift a missed request to a later tick.

Reject zero/invalid horizons, scene-counter wrap or the special stopped-counter
value for this bounded pilot. Require a monotonically reached target; passing it,
scene reset, unexpected scene exit or timeout is failure, not permission to use
the next available sample. Store the accepted request identity separately from
the payload and check it on both sides of reading the committed endpoint.

## Comparable arms and observation

| Concern | Required interpretation or check |
| --- | --- |
| Executable and state identity | One DOL and one saved fixture per comparison; hashes and load acknowledgment recorded. Never load an older ring-build state into a newly linked control build. |
| Layout | Ring, endpoint and control allocations exist in both modes. Runtime mode selection changes work, not the executable or reserved layout. |
| Shared observer | One common endpoint sampler and endpoint publication path; inspect generated PPC placement and invalidate/payload/commit stores. |
| Endpoint identity | Dedicated endpoint sequence/request identity must not depend on the ring head, which intentionally diverges between modes. |
| Ring use | Do not drain, hash, validate or log ring entries in either trial arm. Reader state must be reanchored after restore/navigation resumes; skipped captures are intentional here. |
| Lua workload | Use the same bounded control/endpoint polling in each arm. Avoid mode-specific per-tick logging or memory inspection. Record unavoidable callback-count/timing differences separately. |
| Input | Request the same constant neutral or X state through each trial, starting consistently around restore/arming. Validate observed conditioned input and fighter routing; requested input alone is not a consumed-input trace. |
| Terminal behavior | Later guest gameplay may continue, but cannot overwrite the committed endpoint. Claims stop at that endpoint. |

Checking START and END pad values helps identify bad fixtures, but cannot prove
that every intervening consumed pad value was identical when the off arm has no
per-tick capture. Constant-input fixtures narrow this uncertainty; they do not
qualify arbitrary frame-indexed input changes. In particular, held X can produce
a jump only when the game's restored held/pressed history permits it. Validate
that the selected horizon actually contains input-sensitive fighter behavior.

Copy selected gameplay words bit-for-bit, including floats as integer bits. Keep
transport metadata out of the gameplay equality projection. Retain scene/render/
eligible counters and conditioned pads in the raw endpoint; classify any
differences explicitly rather than silently discarding them. A changed render
count can identify scheduling effects even if the selected fighter fields match.
Raw performance time, host time, callback ordinals and intentionally divergent
ring heads are diagnostics, not gameplay equality fields.

The current [ring schema](ring-validation.md#implementation-and-schema) covers
RNG, conditioned controller-0 input, match time/phase/outcome, selected Pichu
fighter state and target counts. Controller index, pause and termination flags,
spawn identity, raw input history, other object state and scene-exit result export
are incomplete or absent. Either extend the common schema for this control and
document its new version, or state those limits explicitly. Endpoint equality
does not establish equality of every gameplay-relevant state domain.

## Bounded validation and verdict

First test neutral with a short horizon, then longer horizons, then an
input-sensitive X fixture. At each input/horizon, perform writer-on → writer-off
→ writer-on restoration, preferably with repeated off arms as well. Compare
START records and all selected END gameplay words directly, retaining first
difference details rather than only hashes. Small horizons exercise ordering;
longer horizons provide more opportunity for intermediate writer cost to matter.
Each horizon is an independently restored endpoint test, not a continuous trace.

Stop and preserve evidence on an identity, arming, validity, target, input or
comparison failure. Do not infer instrumentation perturbation until differing
starts and input delivery have been ruled out. A synthetic control test should
cover missed targets, stale request/endpoint IDs, wrong scene, and incomplete
publication, in addition to the actual runtime comparison.

A pass supports only: **for these same-build restored fixtures and horizons,
enabling the tested intermediate ring capture work produced equal selected
gameplay endpoint fields under this shared observer**. Transient divergence can
reconverge before an endpoint; unrecorded state can still differ. The common
sampler/control code, altered allocation layout, whole-executable perturbation,
fresh-initialization parity, target completion, full input timing, snapshot
closure and maximum-speed throughput remain separate R21 gates.

## Independent audit of implementation and executed comparisons

The sections above specify the design. This section reviews the final control
implementation and preserved executed evidence; no emulator was launched by the
reviewer. The reviewer used repository `.venv` to recompute comparisons, match
all 28 endpoint events to the runtime trace, and run both actual-C and actual-Lua
protocol tests. Both tests passed. The runtime trace contained no Lua error event
at the time of the audit.

The build manifest identifies DOL SHA-256
`c7f39c7f212d6635947d29f95a8c0b28104acaf524c937df03b37a0e3e35c957`.
The reviewed `boundary_control.inc` hash matches that manifest's include hash.
This review checked source and artifact consistency; it does not independently
prove every compiled instruction or all loaded guest code is equivalent to the
source.

The final guest logic captures START and returns before any differential work.
At deltas 1 through N−1 it increments the interior count and conditionally calls
the ring writer. At delta N it calls the common endpoint sampler and commits
terminal status before any mode-dependent writer call. It rejects skipped or
repeated counters, invalid modes/horizons, mode/scene drift, and a start/horizon
that would reach the counter sentinel or wrap. Request publication is last;
Lua rejects old START/END fixture records, fractional/invalid request serials,
wrong schema, mismatched footer/serial, and incorrect endpoint identities and
counter/count relationships. It also checks the actual ring-head delta: exactly
2(N−1) in the on arm and zero in the off arm.

The final Lua adapter does **not** emit START output during the active interval.
It reads the copied START and polls controls in both arms, then emits one END
event containing both snapshots after completion. Ring draining and periodic
identity output remain suppressed during these trials. The common polling and
guest control/sampling overhead remain part of both arms. The adapter remains
in trial mode after completion; subsequent writer requests restore and rearm,
but ordinary navigation is not an automatic return to ring collection.

Schema 3 adds controller index, pauser byte, termination flag, singleplayer byte,
fighter spawn identity, player state/character kind and fighter player ID. The
comparator checks active Pichu/controller-0 domains and compares **all 62 words
other than request serials at words 1 and 63**. It retains raw float bits,
render/eligible/unconditional counters, all recorded pad words and new fields;
there is no silent exclusion of scheduling-counter differences. Exact equality
still covers only this copied schema.

| Executed group | Independent result |
| --- | --- |
| Neutral N=1/8/60/120/600 | Five on/off/on groups; all START and corresponding END projections equal; timer advances N |
| X N=1/8/60 | Three on/off/on groups; all START and corresponding END projections equal; timer advances N |
| Active-suite X N=120 first on arm | Correctly rejected: END phase 1/outcome 4 violates required phase 0/outcome 0 |
| Separate terminal X N=120 | Three new on/off/on trials pass the explicitly selected phase 1/outcome 4 endpoint contract; all START and END projections equal |

The active suite therefore remains **rejected after 24 accepted trials**. The
25th endpoint is preserved and was not reclassified as an active-gameplay pass.
X N=600 was not reached. All accepted active trials start at match frame 591;
neutral END frames are 592/599/651/711/1191 and X END frames are 592/599/651.
X's action IDs at those endpoints are 24/25/29, while neutral remains at 14.
Recorded conditioned and fighter held buttons are 1024 for X and zero for
neutral, supporting an input-sensitive fixture rather than only static equality.

The rejected first X120 endpoint and all three separate terminal endpoints have
unconditional counter 835, match frame 682, phase 1, outcome 4 and ten remaining
targets. Each terminal trial starts at counter 715/frame 591, advances 120
unconditional and eligible ticks, but only 91 gameplay timer ticks. The on arms
publish 119 intermediate ring records (head 6138 → 6376); the off arm leaves the
head at 6138. Source names outcome 4 `OUTCOME_1P_GAME_OVER`; the match outcome
path sets phase 1 and bypasses the ordinary timer advance when an outcome is
present. See [outcome enum](../../src/melee/gm/forward.h#L119) and
[outcome/timer control](../../src/melee/gm/gmvs.c#L1400).
This is a matching game-over endpoint, not target completion or proof of its
exact first transition tick. The stock-loss check is one source path to this
outcome, but these endpoint fields alone do not establish the entire causal
history of the loss.

The separate terminal END projection hash is
`61ad9745f155854d4f1052f0f271d3cd0b17cb473bcf58c23bfe3d5bb056b39e`.
Hashes use SHA-256 over UTF-8 Python `json.dumps(projection, sort_keys=True)`;
the audit also compared complete projected objects directly. Summary provenance:

| Ignored local artifact under `local/writer-r21/` | SHA-256 |
| --- | --- |
| `interior-comparison/summary.json` | `50abead6817b7cbd213b844ca00ed0f0976a34f70168cbf243af0e3ea93f4787` |
| `terminal-comparison/summary.json` | `29b99c97d9706e47edc43cb807293ca710fba4d69758e0ed5b183e1019947ef9` |

The implementation and evidence support bounded equality with intermediate
capture enabled/disabled, including the separate terminal endpoint. They do not
establish complete writer removal, uninstrumented-build parity, equality of all
intermediate state, complete consumed-input history, target completion or useful
maximum-speed throughput. R21's remaining gates should retain those distinctions.
