# Native validation contracts and retained cases

Phase 1 provides versioned JSON contracts, a shared comparison interface for the
retained Pichu completion/failure cases, and a source-based coverage inventory.
The existing calibrated fixtures keep their original identity and evidence limits.
The [authoring workflow](../recording-workflow.md) stores recorded four-port cold-boot
DTMs with a `provenance.json` (hashes, clock-selected character, prefix length).
Phase 3 now turns these into executable native cases through the
[cold-boot DTM workflow](dtm-validation.md). Its v2 origin/input/case contracts
preserve the historical v1 savestate requirements documented below. DTM streaming
execution is available through the [first-divergence loop](divergence-loop.md).

## Run a retained case

Run from the repository root with the repository `.venv`. Use a current build;
these commands do not rebuild or launch Dolphin. Output directories must be new.

```sh
.venv/bin/python -B research/target-test/native/validate_case.py export --case pichu-completion447 --output build/export-completion447
.venv/bin/python -B research/target-test/native/validate_case.py run --case pichu-completion447 --executable build/native-phase1/scene-start-probe --asset-root research/target-test/local/extracted/files --output build/validate-completion447
.venv/bin/python -B research/target-test/native/validate_case.py run --case pichu-failure177 --executable build/native-phase1/scene-start-probe --asset-root research/target-test/local/extracted/files --output build/validate-failure177
```

Both commands export `case.json` and `reference-core.json`. `export` only decodes
the pinned evidence; it cannot establish a native pass. `run` adds `native.jsonl`
and `comparison.json`, executes the current cold backend, and returns nonzero on
failure. The comparison report includes the typed result, original detailed
comparison results, terminal-marker checks and runtime provenance.

`retained_cases.load_case(id)` loads/pin-checks the case.
`retained_cases.compare_case(case, stdout, requested_horizon)` compares an already
executed course-mode episode; callers must separately check process exit/stderr.
`validate_case.execute` performs both execution and comparison. The existing
course-backend gate now uses the shared comparison interface. The independent
route447, failure, replay and guard tests remain in place.

The adapter preserves all prior backend comparison categories: core against four
completion captures or paired failure captures; completion geometry, events,
callbacks, movement, earlier projectile interaction, hitlag, route and terminal
checks. Success stock1 follows the existing source/initialization contract;
failure stock0 is directly observed. The separate failure-mode gate still checks
native stable178, which is not added to the Dolphin-qualified interval.

Detailed decoders still live in the historical test modules. Phase 1 puts a stable
interface around them; extracting their internals and removing route-specific
runtime switches belongs to Phase 5. The retained adapter remains in-memory. The DTM path now compares
acknowledged tick records during execution; see the [loop guide](divergence-loop.md).

## Wire schemas

[validation_contracts.py](validation_contracts.py) is the executable schema
definition, implemented with the Python standard library. These are versioned JSON
wire contracts, not JSON Schema documents. `validate(document)` returns the
document or raises `ContractError`. It rejects unknown versions, extra/missing
fields, invalid types, duplicate coordinates and inconsistent endpoints. Structural
validation never verifies file contents, origin qualification or gameplay parity.

All objects below require exactly their listed fields. `schema` carries the exact
version string. IDs are nonempty strings, integers exclude booleans, and binary
values use lowercase hexadecimal. Artifact entries have `role`, `path`, `sha256`;
roles must be unique within an artifact list. Hashes identify inputs and evidence,
not successful behavior. Artifact paths are descriptive; schema validation does
not open them. A future intake layer must resolve and verify them.

### Origin version 1

`btt.origin.v1` fields: `id`, `kind`, `qualification`, `setup`, `initialization`,
`boundary`, `artifacts`, `limits`, plus `schema`.

- `setup`: integer `selection`, `fighter`, `stage`, `costume`, `port` (0..3).
  Selection and active fighter/course identities remain distinct.
- `initialization`: uint32 `seed`, `seed_phase`, `recipe`, `clock`. Seed phase is
  `before_scene_init`, `before_scene_tick` or `completed_scene_tick`. Clock is an
  unsigned 64-bit integer for clock origins. The phase prevents treating a
  post-startup seed as a pre-startup initialization value.
- `boundary`: `coordinate` = `scene_tick`, nonnegative `tick`, and `phase` using
  the same phase vocabulary. This describes the origin, not movie time zero by
  assumption; their association needs measured evidence.
- A `calibrated_fixture` has `qualification` = `retained_fixture`, null recipe and
  clock. The retained cases name `pichu-calibrated-start-v1`; they have no invented
  savestate or poll history.
- A `clock_savestate` is `candidate` or `qualified`, names a recipe/clock, and
  requires artifact roles `boot_movie`, `canonical_state`, `startup_input`,
  `boundary_observations`, `game`, `dolphin`, `save`, `configuration`.
  Qualification requires the historical savestate evidence, not just schema validation.
- `limits` is an array of explicit support/evidence limitations.

### Input version 1

`btt.input.v1` fields: `representation`, `coordinate`, `sampling`, `records`,
`consumption`, plus `schema`. Records sort strictly by `(index, port)`.

`normalized_game_pad_f32` uses `scene_tick` coordinates and records with `index`,
`port`, `buttons`, and six `axes` encoded as finite float32 bit strings. The retained
cases use `sampling` = `changes`: each record replaces the held pad values until
the next change. Their `consumption` list is empty because they do not establish
movie-poll transport. The native adapter retains its existing input restrictions.

`raw_gc_pad` uses `movie_poll` coordinates and `sampling` = `samples`. Each record
has `index`, `port`, `buttons`, signed-byte pairs `main` and `cstick`, unsigned-byte
pairs `triggers` and `analog_ab`, and signed-byte `error`. This represents decoded
raw GC pad status; it is not the DTM's packed eight-byte controller record. This historical representation remains distinct from the v2 observed SDK
transport, whose conversion and queue provenance are checked during reference import.

`consumption` entries have `sample_index`, `port`, `scene_tick`, and `phase` =
`before_scene_tick`. They reference existing input samples, are ordered by scene
tick and explicitly permit nonuniform consumption. Structural validity does not
prove complete mapping; this historical v1 encoding is not used by the implemented v2 cold-boot path.

### Case version 1

`btt.case.v1` fields: `id`, embedded `origin` and `input`, `artifacts`,
`requirements`, `endpoint`, `limits`, plus `schema`.

Historical `clock_savestate` cases require both `movie` and `recording_state` artifact roles. The
recording's actual companion savestate remains separate from the canonical origin.
Retained calibrated cases instead reference the original capture identities.

Each requirement has `field`, `type` and an explicit sorted unique `ticks` array.
Sparse coverage stays sparse. `endpoint` has `kind` (`bounded` or `terminal`),
`tick`, and `outcome` (null for bounded, positive integer for terminal). A terminal
case must require its outcome at the endpoint. Requirements and scene inputs
cannot exceed the endpoint.

The exported retained case requirements describe the typed **core** trace. Full
retained qualification also requires the adapter's legacy comparison suites;
calling only `validation_compare.compare` is not equivalent to `validate_case run`.
The retained `--case` command accepts the two registered IDs. The separate
`--case-file` path accepts qualified cold-boot v2 cases; see the DTM guide.

### Trace version 1

`btt.trace.v1` fields: `origin_id`, `phase` = `completed_scene_tick`, `coordinate` =
`scene_tick`, `observations`, plus `schema`. Each observation has `tick` and a
`fields` mapping. Ticks are strictly increasing; missing required ticks fail
comparison. v1 supports the completed-tick boundary; deeper diagnostic phases
require an explicit contract extension.

Each field has `type` and `value`. Types are `u32`, `i32`, `bool`, `bytes`,
`f32_bits`, `u32_array`, and `f32_bits_array`. Float bits are eight hex digits;
arrays preserve order. Field names can encode stable entity identities as the
trace expands; host/PPC pointer addresses must not become comparison identities.

The retained core includes fighter kind, action, animation, position/velocity,
RNG, all 80 fighter input bytes, control/timing gates, course, target counts, scene
counters and match timing/outcome. Movement and geometry remain in their existing
typed legacy decoders with their original intervals.

### Result version 1

`btt.result.v1` fields: `case_id`, `status`, `matched_prefix`, `first_failure`,
`provenance`, `limits`, plus `schema`. Statuses distinguish `matched_interval`,
`matched_terminal`, `invalid_case`, `initialization_mismatch`,
`input_alignment_mismatch`, `gameplay_divergence`, `unsupported_native_path`,
`incomplete_reference`, `execution_failure`, and `protocol_failure`.

A matching result has null failure. Otherwise `first_failure` has `tick` (null
when unknown), `phase`, `field`, typed or null `expected`/`actual`, and `detail`.
`matched_prefix` is continuously compared coverage from tick1; sparse matches do
not imply missing ticks were observed. Preflight reference failure claims no
matched prefix. First failure means earliest observed difference, not necessarily
its underlying cause. Origin labels alone are not proof of initialization parity.

## Coverage inventory

[coverage/pichu.json](coverage/pichu.json) contains 20 initial work items with
source-symbol anchors, dependencies, conditions, implementation/evidence statuses,
named cases, limits and next actions. A `matched_cases` label means only the listed
conditions and retained evidence intervals. The initial entries deliberately mark
the gameplay families partial even when their retained route succeeds.

```sh
.venv/bin/python -B research/target-test/native/inventory_pichu.py --build-dir build/native-phase1 --with-cases --output build/pichu-inventory.json
.venv/bin/python -B research/target-test/native/inventory_pichu.py --build-dir build/native-phase1 --with-cases --output build/pichu-inventory.json --check
```

Without `--build-dir` or `--with-cases`, the generator needs only repository source.
It catalogs all 341 common and 26 Pichu state-table rows and native guard call sites.
Build enrichment adds trap/linked status per callback and the effective action
command tables, including range initializers and later overrides. Case enrichment
adds observed state occupancy by tick. Neither linked callbacks nor observed states
establish branch closure. Common states need a reachability audit before inclusion
or exclusion from solo human Pichu gameplay.

Choose a work item, inspect its source/dependencies and generated guards, port the
slice, then validate the relevant cases. Record new evidence separately from
implementation status. Current concrete gaps include ground neutral-special entry,
side special, up special, and ground/later aerial Thunder states. Ground neutral
special state occupancy through landing does not prove its input-entry path works.

## Checks

```sh
.venv/bin/python -B research/target-test/native/test_validation_contracts.py
.venv/bin/python -B research/target-test/native/gate.py --only validation_cases course_backend course_replay route447 failure
```

The gate rebuilds both variants. `validation_cases` checks the contract rejection
paths, real success/failure execution, optimized/sanitized output agreement,
missing terminal markers and a deliberate non-core movement divergence. The
other selected tests run their retained Dolphin comparisons and replay checks on the
shared course path.
