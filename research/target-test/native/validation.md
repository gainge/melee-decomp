# Validation contracts and retained cases

[`validation_contracts.py`](validation_contracts.py) is the executable definition of
the versioned JSON wire contracts used by DTM cases and the retained calibrated
cases. `validate(document)` returns the document or raises `ContractError`; it
rejects unknown versions, extra or missing fields, invalid types, duplicate
coordinates and inconsistent endpoints. Structural validity never establishes file
contents, origin qualification or gameplay parity.

## Conventions

Every object requires exactly its listed fields, with `schema` carrying the exact
version string. IDs are nonempty strings, integers exclude booleans, and binary
values are lowercase hexadecimal. Artifact entries have `role`, `path` and
`sha256`, with unique roles per list; hashes identify inputs and evidence, not
behavior.

## Contracts

| Contract | Fields | Notes |
|---|---|---|
| `btt.origin.v1` | `id`, `kind`, `qualification`, `setup`, `initialization`, `boundary`, `artifacts`, `limits` | `setup` is selection, fighter, stage, costume, port. `initialization` names a seed and its phase (`before_scene_init`, `before_scene_tick`, `completed_scene_tick`) so a post-startup seed cannot pose as an initialization value. Kinds: `calibrated_fixture` (retained cases) and the historical `clock_savestate` |
| `btt.origin.v2` | as v1 | `clock_cold_boot`: observed pre-initialization RNG and pinned runtime/setup artifacts |
| `btt.input.v1` | `representation`, `coordinate`, `sampling`, `records`, `consumption` | `normalized_game_pad_f32` on scene ticks (retained cases, changes-only sampling); historical `raw_gc_pad` on movie polls |
| `btt.input.v2` | | Selected SDK samples with production and movie provenance, plus startup controller history |
| `btt.case.v1` / `v2` | `id`, `origin`, `input`, `artifacts`, `requirements`, `endpoint`, `limits` (v2 adds `expected_centiseconds`) | Each requirement has `field`, `type` and an explicit sorted `ticks` array; sparse coverage stays sparse. `endpoint` is `bounded` or `terminal` with tick and outcome; a terminal case must require its outcome |
| `btt.trace.v1` | `origin_id`, `phase`, `coordinate`, `observations` | Completed-scene-tick observations with typed fields: `u32`, `i32`, `bool`, `bytes`, `f32_bits`, `u32_array`, `f32_bits_array`. Float bits are eight hex digits |
| `btt.result.v1` | `case_id`, `status`, `matched_prefix`, `first_failure`, `provenance`, `limits` | Statuses listed below |

Result statuses: `matched_interval`, `matched_terminal`, `invalid_case`,
`initialization_mismatch`, `input_alignment_mismatch`, `gameplay_divergence`,
`unsupported_native_path`, `incomplete_reference`, `execution_failure` and
`protocol_failure`. A match has a null `first_failure`; otherwise it carries the
tick, phase, field, typed expected/actual values and detail. `matched_prefix` is the
continuously compared prefix from tick 1, and the first failure is the earliest
observed difference, not necessarily its cause.

## Retained calibrated cases

The original Pichu fixtures (`pichu-completion447`, `pichu-failure177`) predate the
DTM workflow and use a calibrated seed rather than a cold boot. They keep their own
identity and evidence limits and run on the shared course path.

```sh
.venv/bin/python -B research/target-test/native/validate_case.py export --case pichu-completion447 --output build/export-completion447
.venv/bin/python -B research/target-test/native/validate_case.py run --case pichu-completion447 --executable build/<iteration>/native-gate/scene-start-probe --asset-root research/target-test/local/extracted/files --output build/validate-completion447
```

`export` only decodes the pinned evidence. `run` executes the cold backend and
compares the typed core trace plus the legacy comparison suites (geometry, events,
callbacks, movement, projectile interaction, hitlag, route and terminal checks);
calling `validation_compare.compare` alone is not equivalent.
`retained_cases.load_case(id)` loads and pin-checks a case;
`retained_cases.compare_case(case, stdout, requested_horizon)` compares an executed
episode.

```sh
.venv/bin/python -B research/target-test/native/test_validation_contracts.py
.venv/bin/python -B research/target-test/native/gate.py --only validation_cases course_backend course_replay route447 failure
```
