# Validation contracts

[`validation_contracts.py`](validation_contracts.py) is the executable definition of
the versioned JSON wire contracts used by DTM cases. `validate(document)` returns the document or raises `ContractError`; it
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
| `btt.origin.v2` | `id`, `kind`, `qualification`, `setup`, `initialization`, `boundary`, `artifacts`, `limits` | `setup` is selection, fighter, stage, costume, port. Kind `generated_cold_boot`: the seed observed before scene initialization, the clock and boot recipe, and the pinned movie, boot recipe, capture, game, runtime and configuration artifacts |
| `btt.input.v2` | `representation`, `coordinate`, `sampling`, `startup`, `records`, `consumption` | `observed_sdk_pad` on scene ticks: each tick's SDK sample with its production and movie provenance, plus the startup controller history |
| `btt.case.v2` | `id`, `origin`, `input`, `artifacts`, `requirements`, `endpoint`, `limits`, `expected_centiseconds` | Each requirement has `field`, `type` and an explicit sorted `ticks` array; sparse coverage stays sparse. `endpoint` is `bounded` or `terminal` with tick and outcome; a terminal case must require its outcome, and only a completion asserts a time |
| `btt.trace.v1` | `origin_id`, `phase`, `coordinate`, `observations` | Completed-scene-tick observations with typed fields: `u32`, `i32`, `bool`, `bytes`, `f32_bits`, `u32_array`, `f32_bits_array`. Float bits are eight hex digits |
| `btt.result.v1` | `case_id`, `status`, `matched_prefix`, `first_failure`, `provenance`, `limits` | Statuses listed below |

Result statuses: `matched_interval`, `matched_terminal`, `invalid_case`,
`initialization_mismatch`, `input_alignment_mismatch`, `gameplay_divergence`,
`unsupported_native_path`, `incomplete_reference`, `execution_failure` and
`protocol_failure`. A match has a null `first_failure`; otherwise it carries the
tick, phase, field, typed expected/actual values and detail. `matched_prefix` is the
continuously compared prefix from tick 1, and the first failure is the earliest
observed difference, not necessarily its cause.

## Checks

```sh
.venv/bin/python -B research/target-test/native/test_validation_contracts.py
.venv/bin/python -B research/target-test/native/gate.py --only dtm_cases iteration fighter_structure
```
