# What R21 currently supports for a headless harness

The reference corpus now supplies repeated consumed-input/gameplay traces, measured
natural-failure and successful-completion results, and matching endpoint controls.
It supports a harness fixture reader, input interface, comparison logic and failure
reports. It does not yet qualify a standalone gameplay engine.

[The versioned corpus index](experiments/reference-traces-v3.json) links15 reports
with their acceptance scopes, immutable hashes and retained rejections.
[The adapter contract](reference-adapter.md) describes capture and reproduction.

| Harness concern | Available evidence | Remaining gate |
| --- | --- | --- |
| Per-tick input | All controller layers; corrected route inputs85–446 match all362 intended entries | Movie polls are not a general tick API; broader input/lag coverage |
| Step boundary | Completed801a4ff0; scene callback precedes processing/counter increment | Broader callback, pause/lag and hitlag coverage |
| Startup/control clock | Effective X85, HUD124, timer125 on tested entry | Other characters/inputs/entry paths |
| Snapshot/replay | Exact retained checkpoints100/130 and matching suffixes | Full mutable-state ownership, arbitrary resets/branches and cross-core/build parity |
| Failure result | Death/stock176, outcome177, frozen/exported frame52; matching endpoint control | Other failure paths and simultaneous death/last-target precedence |
| Successful result | Ten mapped target callbacks; final target446, outcome447, frozen/exported frame322; two equal full traces and endpoint control | Other routes/characters; full uninstrumented equivalence |
| Comparison tooling | Exact packet/field/hash checks, preserved counterexamples;90 tests pass | Explicit pointer-neutral interchange and native/reference comparison |

[Completion validation](route-completion-validation.md) records the corrected
route and every target identity. The original failed movie remains preserved;
[poll mapping](poll-mapping-validation.md) and [geometry](route-geometry-validation.md)
explain the missed static target and test the separate timing intervention.

Use measured consumed inputs indexed by gameplay tick for a future `step`
interface. Keep input history in state and preserve integer/float bits. Use the
frozen match frame and outcome for results: successful score322 differs from
later scene exit counters560, just as failure score52 differs from exit counters290.

Current repeated comparisons retain pointers and padding. The next bounded R21
gate is an explicit identity projection of retained fields, with raw evidence
preserved and unresolved references rejected. This is not full mutable-state
closure. Endpoint controls remove gameplay-interior debugger stops but retain
navigation and common exit reads, so broader observation parity remains open.

R21 remains in progress. R22's native gameplay pilot and R24's animation/geometry
closure remain pending. The provisional native pilot is still Captain Falcon;
the Pichu reference fixtures do not change that decision. Presentation removal,
physics/collision fidelity and throughput claims require their own checks.
No simulator code or system firewall configuration was changed in this packet.
