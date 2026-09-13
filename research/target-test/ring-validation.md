# R21 ring validation: delivery and bounded branch checks pass

The 64-entry ring delivered the tested initialization, neutral gameplay and jump
branches without missing committed records. Three 600-tick neutral branches were
identical. Neutral/jump/neutral restoration and three repeated jump branches also
matched. Immediate versus deferred Lua output produced the same records.

**R21 remains in progress.** These are same-build checks of selected copied
fields. The C observer remained enabled throughout; unchanged-game equivalence,
C-writer nonperturbation and target completion are not established.

Evidence: [experiment manifest](experiments/ring-validation.json), independent
[source and trace audit](ring-review.md), and the superseded
[single-slot experiment](boundary-probe.md).

## Executed checks

| Check | Result | Bound |
|---|---|---|
| Actual Lua reader with mocked memory | Pass | Ordered batches, exact capacity, overflow, slot and numeric wrap, rewind, epochs, interrupted/overwritten records, schema/code rejection |
| Fresh boot and normal Pichu initialization | Pass for this fixture | Normal menus and copied unlocked save; stage 56, fighter kind 23, ten targets |
| First gameplay/restore session | 13,925 records, continuous within each of nine epochs | Eight acknowledged restores; maximum observed drain batch was two records |
| Neutral restoration | Three identical 600-record branches | Match frames 625–1224, same saved state/build and neutral input |
| Neutral → jump → neutral | Original and final neutral branches identical | 120 records each; intervening jump branches differ in fighter state |
| Repeated jump | Three identical 120-record branches | Constant X input; conditioned button bit 1024; action IDs 14/24/25/29/42 observed |
| Lua output cadence | Six 120-record trials match by input | One immediate and two deferred trials for each of neutral and X; collection/C writer enabled in both modes |
| Reuse after emulator restart | Same neutral/jump hashes | Loaded the same saved fixture; this is not fresh-initialization parity |

Comparisons cover **all 64 copied record words**, including raw float bits, scene/
match counters, RNG, conditioned pad fields, selected fighter state and target
counts. They exclude host callback ordinal, VI, epoch and batch metadata. This is
not a comparison of all game memory or every gameplay-relevant domain.

The neutral 600-record SHA-256 is
`afc17d30cdda603f5d9a0185e1a98431a969fa4fe16590ec4df472bbfb78dfc4`.
For the 120-record cases, neutral is
`550356d87ca89df7c7ab7490b7ab579827dae13b99b649674bb3cf716f19cc6a`
and X is
`75a018fd401f27e305ef9cef32b0935d806981632cd8769cf2dea7fcfcfafe3b`.
These hashes use the helpers' canonical JSON of record words, not raw emulator RAM.

The first session had nine two-record drains (18 records tagged batch size two).
The ring therefore exercised the retention mechanism needed for the previous
single-slot failure. Capacity 64 is a bounded prototype choice, not a proven
capacity for every pause/lag/workload scenario. Overflow remains an explicit error.

## Implementation and schema

`scripts/instrumentation/boundary_ring.inc` retains the same post-GObj,
post-scene-counter, pre-render location. It reserves 64 × 256 bytes plus a 16-byte
control header. Each slot has an odd/in-progress then even/committed sequence and
a footer; the global head advances only after slot commit. Disassembly confirms
these stores and call placement for this build.

`scripts/lua/ring_reader.lua` drains in sequence order, checks slot markers before
and after reads, and rejects overwrite, excess capacity, or an unacknowledged
rewind. Numeric wrap is tested synthetically. A restore callback creates a host
epoch and anchors at the then-observed committed head; historical entries are not
replayed. All fourteen measured restores anchored at sequence 5774, with the next
record at 5776/match frame 625. That is an observed restore anchor, not proof of the
exact instruction at which Dolphin serialized the savestate.

Version 2 retains the 64-word layout and adds explicit match phase/outcome/guard
fields. Target counts and timer subframes now use their actual halfword widths.

| Words | Meaning |
|---|---|
| 0–3 | TTB2 magic, even sequence, schema 2, word count 64 |
| 4–8 | Unconditional/render/eligible scene counters; major/minor mode |
| 9 | RNG seed value |
| 10–26 | Conditioned controller-0 pad structure, as 17 raw words |
| 27–29 | Match frame, seconds, u16 subframes |
| 30–33 | Stage flags, ground kind, initial/remaining target halfwords |
| 34–37 | Fighter-valid flag, kind, action, animation-frame bits |
| 38–46 | Position, self velocity and knockback velocity, three u32 float bits each |
| 47–49 | Fighter held/pressed/released buttons |
| 50–54 | Match phase, outcome, match-over guard, cached result frame, transformed index |
| 55–62 | Reserved, zero |
| 63 | Commit footer |

Target halfwords are serialized as u16 bit patterns; interpreting negative s16
sentinels remains the consumer's responsibility. Pointer checks bound the GObj and
Fighter within MEM1, check alignment, classifier/user-data kind, the transformed
index before indexing, the backlink and player ID. No invalid fighter domain was
observed during the captured Pichu gameplay. These checks do not prove arbitrary
object lifetime correctness. Fighter controller index, pause/termination flags,
raw input queue and scene-exit result export remain missing from this schema.

The first gameplay record has scene counter 1 and match frame 0. Match frame 1
first appears at scene counter 125. This measures counter startup for this build
and fixture; it does not establish the first controllable input frame or justify
a universal scheduling offset. The recorded timer seconds/subframes match the
frame counter's quotient/remainder by 60.

## Isolation and provenance

The isolated build uses baseline revision
`800752fd81d8d6765fc2dc48584e3ded7f353289`; repository gameplay sources are untouched.
The ring DOL SHA-256 is
`160cf8c452714ca3fdcc05432a8ed7822760962f9b95ec21e4480deff5214519`.
The local disc copy is
`925d1005814c20ce618139a6a371928d3da75a8a7a1adbedd1c1fe111da0b745`.
All bytes outside the DOL/FST/header edit ranges were compared to the original,
including all 1,209 file extents. Original save hashes were rechecked unchanged.

The control header is at `0x8047A1D8`, and slots begin at `0x8047A1E8`.
The reader checks the complete compiled writer and enclosing loop instruction
regions on startup/restore, plus an instruction tripwire during updates. These
addresses and words come from the linked ELF/DOL. This is stronger than the first
prototype's one-word check, but is not complete guest-executable attestation.

`__ArenaLo` moves from `0x804F0C00` to `0x804F5060`: instrumentation changes layout
as well as execution cost. Never load these savestates into the unchanged game or
another build and describe that as a valid cross-build comparison.

The first navigation automation attempt entered the trophy menu because inputs
arrived during a menu transition. Its trace is preserved separately. Longer waits
then reached normal Pichu CSS, which was visually checked before gameplay. Normal
navigation uses wall-time waits and VI pulses; the search-worker input contract
is not implemented by that script.

Both successful sessions use the same copied Lua Dolphin, single-core setting,
cheats disabled, neutral physical bindings and speed capped at 1×. Detailed logs,
savestates, executable/disc copies, exact executed scripts/configs, disassembly and
branch fixtures remain ignored under `local/ring-r21/`. The output-cadence session
has 4,489 unique records: 4,009 ordinary records plus 480 deferred records embedded
in `trace_trial_end.records`. Immediate trial records appear in both places and
must not be double-counted. No Lua error event appeared in either session.

The executed periodic `identity.sequence` diagnostic reads slot zero rather than
the ring head; acceptance uses the reader's correct control-header address. The
current generator fixes that diagnostic. Executed inputs are preserved separately.
Both owned runtime sessions are closed.

## Reproduction and next gates

Use `.venv`, a verified baseline build and new output directories; existing
experiment directories intentionally refuse replacement:

```sh
.venv/bin/python research/target-test/scripts/build_boundary_probe.py --ring --baseline /tmp/melee-baseline-jxt1kjcc --output /tmp/melee-ring-r21
.venv/bin/python research/target-test/scripts/prepare_boundary_runtime.py --experiment ring-r21 --build /tmp/melee-ring-r21
.venv/bin/python research/target-test/scripts/prepare_boundary_disc.py --experiment ring-r21 --iso 'PATH_TO_ORIGINAL_ISO'
```

Launch with `scripts/run_lua_probe.ps1 -Action Start -Experiment ring-r21` in
Windows PowerShell. The pinned compiler wrapper required execution outside the
sandbox; after approval the prepared build can resume with `--ring --resume`.

`drive_ring_fixture.py` navigates to candidate Pichu CSS. Confirm the fixture,
start gameplay and save/await acknowledgment for slot 2. The tested saved state
is around match frame 624, not one of the proposed 30/60/120 startup snapshots.
Then run `qualify_ring_repeats.py`, `qualify_ring_branches.py`, and
`qualify_trace_output.py`. All stop on differences and retain raw evidence.
The output-cadence helper buffers all records in both modes; it tests file-output
cadence, not removal of Lua collection or C instrumentation.

Next, design a **C-writer nonperturbation experiment** with a same-layout disabled-
writer control and an independently timed endpoint observation, followed by an
unchanged-build comparison. Merely suppressing Lua output or disabling the writer
and losing the oracle is insufficient. Qualify precise input consumption and
add missing state domains before expanding to target destruction/completion.
Fresh-initialization parity, wider restore points, pause/lag stress and full raw
controller coverage remain open. Measure headless throughput only after these
correctness gates; the recorded 1× wall times are not speed benchmarks.
