# First target hit and route-timing discrepancy — 2026-09-12

A normal-input candidate now produces a verified first target hit at completed
tick150. Two fresh boots with0/100ms observation pauses match every retained
sample and damage-event field. The candidate's linear input-entry timing
prediction is rejected at tick126 and remains preserved. [Versioned evidence](experiments/first-target-validation-v1.json)
separates those findings; it does not qualify the supplied Lua replay or a full clear.

## Input source and measured hit

The supplied `pichubttinputs.lua` has39 commands/362 expanded entries and SHA-256
`773970c370aafc7a91be3fe8fde9c426540f6f561893b0d73d2cb810cde3f6b3`.
A preserved local copy is`local/gdb-r21/pichu-route-source-v1.lua`.
[Converter V1](scripts/make_pichu_route_v1.py) creates a new DTM from the accepted
neutral navigation movie, beginning at poll3900 and duplicating each command
entry into two movie polls. This is a candidate mapping, not a measured tick API.
All earlier movie bytes and the original source remain unchanged. The generated
movie SHA-256 is`8164467529e4244004aadc91190aae6eb4792ec67098fa6c333c6149165f4520`.
Its recipe remains marked as a candidate requiring alignment.

`first-target-01` and`first-target-02` each capture150 paired ticks. Every field of
the neutral prefix1–84 matches the accepted neutral control. At processing tick150,
`it_802D85F4` enters with remaining10; after returning from `Ground_801C4338`,
remaining is9. Both observations have raw scene counters149/149/149 and unchanged
match frame26. The following completed boundary has counters150/149/150 and nine
targets. The stage completion bit remains clear and outcome remains0.

The probe checks original callback words at802d85f4/802d8604. The original DOL and
[source contract](experiments/first-target-contract-v1.json) identify the actual
counter decrement inside `Ground_801C4338`. No target counter, fighter state or
stock was written by the probe. It stops after the first target's completed tick.

## Preserved timing counterexample

Candidate command entry42 is one tick of down-stick input. The linear estimate
places it at tick126, but both captures show neutral there and down at127.
The report contains each run's exact first raw request/reply pair, full raw bytes,
before/finish counters and expected entry for this discrepancy. The first retained
mismatch is`[41].raw_axes[1]`: expected−80, observed0, in the post84 prediction.

The first visible discrepancy does not locate where the timing difference began:
the preceding identical idle entries can hide it. Earlier accepted late-X input
also appeared one tick after its old estimate. That corroborates the need for an
explicit movie-poll/consumed-tick mapping; it does not prove a common mechanism.
No source durations, accepted movies or measured tick labels were shifted to hide
this result. Expansion toward a full clear stops at this discrepancy.

The observed DTM stimulus is repeatable through this first hit. Faithful timing
relative to the original Lua command stream remains unqualified. A native harness
should consume the measured raw input per gameplay tick, retaining the movie and
command schedule as provenance rather than treating movie poll index as tick index.

## Audit scope and useful transport detail

All raw queue selections/frozen reads, controller payloads, object links and
retained gameplay values are audited against explicit packet ranges. The two
callback ranges are excluded only from the legacy paired-view audit and audited
separately against their complete raw packets. Raw files and statuses are unchanged.
All sample and damage-event fields, including padding and float bits, match across
runs. Only packet offsets and host/UTC metadata are outside that repeat comparison.

The input audit verifies the consumed stick bytes, ADC directional button bits,
button histories/repeats and normalized pad float bits for this prefix. Its domain
is radius<=80, zero dead-zone subtraction, no diagonal-sector ties and zero analog
triggers. It is not a general circular-clamp or fighter-axis numerical model.

One auditor assumption was corrected using the SDK source: Dolphin sets analog
A/B in its pre-serial controller structure when those buttons are pressed, but
SDK default AnalogMode0x300 decodes analog A/B as zero. The captured raw PAD values
are zero. The audit now checks the consumed layer. The mode global was not sampled;
this is not runtime qualification of every serial mode or analog-trigger behavior.

## Reproduction and next gate

Run sequentially with unused names:

```powershell
& .\research\target-test\scripts\run_gdb_first_target_v1.ps1 -Trial target-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-candidate-v1.dtm -Count 180 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_first_target_v1.ps1 -Trial target-new-02 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-candidate-v1.dtm -Count 180 -PauseMs 100 -MaxSeconds 600 -StopWaitSeconds 120
```

```sh
.venv/bin/python -B research/target-test/scripts/audit_first_target_v1.py target-new-01
```

The report records the exact converter command and both executed runner commands.
The stable installation, default configuration/registry and source save checks
pass. External GPU cache writes and wildcard listener/broad existing Allow rules
remain limitations. No Windows Security title appeared in sampled checks; prompts
were untouched and no firewall changes were made. Both runtimes are closed.

Next, investigate the minimal tick126 input-mapping discrepancy with new read-only
transport diagnostics or a separately versioned marker movie. Record actual poll
consumption and input origin/serial mode when supported; do not assume a universal
2:1 ratio. Reconcile it before extending the candidate. A subsequent successful
completion trace must observe the final target decrement, stage completion flag,
next outcome poll, timer freeze and exported result, with repeat and observation
controls. Nine targets remaining is not evidence for that success path.
