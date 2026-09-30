# Research coordination

> Historical assessment/evidence: follow the [native implementation plan](native-plan.md)
> for work sequencing as of 2026-09-27. Unfinished reference gates do not block
> the port; the findings below retain their original revision and scope.
> The [current MVP scope](native-plan.md#scope) is unpaused human fighter gameplay
> and physics; ancillary features below create no implementation or acceptance requirements.

The durable orchestration layer is [tasks.json](tasks.json), not an agent server.
Task IDs and dependencies are stable; findings can change with new evidence.

1. Read root `AGENTS.md`, the index, packet inputs, and accepted prerequisite results.
2. Coordinator assigns at most three independent packets at once and names exact
   writable outputs. Shared source files remain read-only unless an experiment
   explicitly owns a disposable branch/worktree.
3. A worker records source revision, asset hashes where applicable, commands,
   observations, inferences, unresolved issues, and its acceptance/stop outcome.
   Direct include/call searches are dependency leads, not proof of reachability.
4. The coordinator reviews scope, evidence and conflicts, runs artifact checks,
   then changes packet status. An unresolved question becomes a bounded new
   packet or blocks the relevant acceptance criterion; it is not silently assumed.
5. Runtime experiments use independent Dolphin settings and ignored local data.
   Never overwrite a user's Dolphin configuration or imply synthetic probes ran
   in the original game. Do not commit extracted binaries or savestates.

## Evidence record format

For each material claim retain: stable claim/task ID; evidence kind (`source`,
`asset`, `host_experiment`, `reference_trace`, or `inference`); revision;
path/symbol/line or asset hash; method/command; observation; architectural
implication; confidence; and unresolved validation. Existing manifests carry
these fields in subsystem-specific structures rather than a forced universal
schema. Add the missing context in the accompanying report.

Source-backed means observed in the pinned code. Asset-backed means decoded from
a named/hash-identified file. Runtime-verified means reproduced in reference
traces. These labels are not interchangeable.

## Review checklist

- Are all 25 normal courses covered, with Sheik's extra mapping distinguished?
- Are solo Popo, alternate forms, input conditioning and result timing correct?
- Does a rendering-removal proposal preserve animation, RNG and lifecycle effects?
- Are code/data references valid for the pinned revision?
- Does a decoder validate bounds and identify unsupported formats?
- Are synthetic tests and source-model comparisons labeled honestly?
- Does the decision identify a next experiment and a rejection condition?
- Are `.venv` and ignored local artifacts used as requested?

## Resume order

R20 completed bounded attribute/motion metadata decoding. R15 reviewed the supplied
Lua resources, and R21L completed its partial transport qualification. R21 is in
progress: [the ring iteration](ring-validation.md) passes tested delivery,
neutral/jump restoration and Lua output-cadence checks. C-writer nonperturbation,
unchanged-build comparison, precise input scheduling and target completion remain
open. Complete those before expanding R24 animation parity, R22 presentation
removal, or R23 snapshot/throughput claims. Revisit the feasibility synthesis after
each runtime gate while retaining earlier failure evidence.

For external tool reviews, pin local binary/file hashes separately from upstream
source claims. Runtime-unverified API strings are not executed capability tests.
A completed review packet does not complete its proposed runtime experiment.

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
