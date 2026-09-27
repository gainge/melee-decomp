# Fighter input conversion qualification

Control fighter-input-01 and Trace fighter-input-02/03 (0/100 ms) pass through
180. All 96 direct conversion records per Trace match the source-derived model.
See the frozen [report](experiments/fighter-input-validation-v1.json) and
[V16 index](experiments/reference-traces-v16.json). All 280 tooling tests pass;
29 reports and 1,871 overlapping evidence hashes verify. All three owned
runtimes are closed. R21 remains in progress.

The fixture retains the neutral navigation/prefix through 84. Its 79 case labels
cover 66 distinct raw values and 74 ordered runs: signed main/C-stick values
21/22/23/24 around ordinary fighter dead zones; C-stick-only 29/30/80 values;
separate L/R values 0/1/41/42/43/44/139/140/141; mixed/equal trigger plateaus;
and B hold/release. Repeated neutral signatures do not identify unique movie
polls. All actual case coverage is checked from consumed queue entries.

## Conversion boundaries and model

All source interpretation uses commit
`800752fd81d8d6765fc2dc48584e3ded7f353289`. The original DOL SHA1 remains
`08e0bf20134dfcb260699671004527b2d6bb1a45`. Forty instruction words bind the
selected stops, parameter loads, mode gates and input stores. Optional inspection
uses Capstone 5.0.6 in the repository `.venv`, installed from
[requirements-disassembly.txt](requirements-disassembly.txt). The auditor itself
uses Python's standard library. Capstone does not decode the relevant `fcmpo`
words; the verifier checks their architectural opcode/register fields directly.

For each paired tick 85–180, Trace stops at `8006ad34` before skip gates and
history copying, then at `8006b120` after conversion and edge stores but before
input timers and action callbacks. The first stop binds r3 to the primary Pichu
fighter and r30 to its GObj; the second binds r31 to the same fighter. Both stops
verify the instruction word and every retained memory/register reply.

The model checks all 80 input bytes and 20 adjacent flag bytes. It selects the
previous-input source from `x221D_b3`, applies ordinary X/Y dead zones, suppresses
C-stick vectors for Target Test, combines the two analog triggers, applies their
dead zone, adds the combined LR button bit for a nonzero trigger, and computes
press/release from current and previous held buttons. Other input-history slots
must retain their exact bits.

The live `p_ftCommonData` pointer is read at `804d6554`; its first 28 bytes are
compared with the original `PlCo.dat` common parameter slice. The archive SHA256 is
`63841336337eb5a7366b06ccc60ea4bd37c3604ab56e19939d78b9aa9cdd234c`.
`ftLoadCommonData` at body offset `0xecd8` points to parameters at `0x9fc0`:

```
3e8f5c29 3e8f5c29 3e800000 3e800000 3e99999a 3eb33333 3e800000
```

These represent ordinary X/Y thresholds 0.28, smash thresholds 0.25, analog
dead zone 0.30, Z analog value 0.35 and shield threshold 0.25. Ordinary comparisons
clear values at or below the threshold. Raw 22/23 straddle 0.28 under the HSD
scale 80; raw 42 equals the float32 0.30 threshold under scale 140, while 43 exceeds
it. Runtime qualification requires the source-derived model to match actual
before/after fields; the asset slice alone is insufficient.

Primary-player flags and StaticPlayer kind establish the human input branch.
The Target Test route establishes the single-player C-stick gate even if debug
level changes. Single-button mode, skip gates, subfighters, hitlag accumulation
and digital L/R/Z overrides reject in this bounded model. Their captured gate
bytes remain in the full raw comparison.

## Observer contract and reproduction

Use [the stable launcher](r21-launcher.md), registered probe `fighter-input-v1`,
and a fresh trial name. Preview each call with `-Plan`, then remove it to capture.
Run sequentially; the launcher refuses an existing Dolphin session. The accepted
movie SHA256 is
`a34de4e29de1fdd8272600a98ce72dbf23a63eeccce02bfa94a2518ee1b78004`.
Movie/recipe builders refuse existing outputs.

```sh
.venv/bin/python -B research/target-test/scripts/make_fighter_input_movie_v1.py --base research/target-test/local/gdb-r21/pichu-calibration-v3.dtm --output research/target-test/local/gdb-r21/pichu-fighter-input-v1.dtm
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\r21-launch.ps1' -Probe fighter-input-v1 -Trial fighter-input-control-new -Connected -FixedRTC -Count 180 -Observation Control -Plan
```

For Trace, choose fresh names and use `-Observation Trace`,
`-RepeatControl fighter-input-control-new`, and `-PauseMs 0` or `-PauseMs 100`.
Audit with the repository `.venv` and `scripts/audit_fighter_input_v1.py TRIAL_NAME
--control CONTROL_NAME`; trial names resolve under `local/gdb-r21`.

Each Trace interior block must match its complete command/reply schema. Only then
can its breakpoint transitions and reads be replaced by the original Control's
three-exchange continuation. The resulting complete stream and shared fields
must match Control exactly. Both unmodified Trace streams and all retained fields
must also repeat with the observation delay. Launcher archives bind runner,
support, registry, effective parameters and successful wrapper completion.

## Observed result

All 79 labels, 66 distinct values and 74 ordered runs occur. The live common
parameter slice matches at every conversion stop. Both signs of stick 22 clear
to positive zero and 23 preserve the normalized float32 bits. Trigger 42 clears,
43 survives and sets the combined LR button bit; mixed/equal L/R cases agree.
C-stick values survive in HSD, including directional button bits, while fighter
C-stick vectors are zero. B press, hold and release agree with the measured
history. Saved history is selected once at tick 85; current history is selected
95 times. Later callbacks remain outside the model.

All 96 audited interior blocks per Trace account for a net 2,688 added exchanges.
Restoring their original three-exchange continuations yields the complete Control
stream and shared fields exactly. Both full Trace streams and all input, flag,
parameter and packet-association fields repeat exactly with 100 ms observation
pauses. Six corruption controls reject; an unused pause-gate change remains a
raw difference despite partial-model equality. All three stable-launcher archives
and successful wrapper completions are checked. The prior 28 reports and 1,759
overlapping evidence hashes remain unchanged.

## Remaining requirements

This tests the converter between two named stops. Input timers, later action
callbacks, cross-tick history writers, digital L/R/Z, CPU/subfighter inputs,
hitlag accumulation, skip/single-button modes and other game modes remain open.
The matching 28-byte asset slice does not establish whole-asset write closure.
Shared observers, diagonal/error input paths and complete uninstrumented parity
also remain separate requirements.

The next prioritized R21 step is selected gameplay snapshots after scene/pre-GObj
and each occupied scheduler priority. Callback names or input-only phase records
do not satisfy that contract. Native gameplay, animation matrices, arbitrary
snapshot closure and throughput remain later tasks.

Source/DOL preparation for that next experiment identifies candidate stops
`801a4e88` (`887e0020`, after the optional scene callback), `801a4fa0`
(`481ebd5d`, after the optional pre-GObj callback and before RunProcs), and
`80390e90` (`3bbd0004`, after the current priority's traversal, before increment).
These are inspected addresses, not executed phase qualification. The scene and
pre-GObj records must distinguish a skipped/null callback from one that ran.
Priority occupancy must be recorded at entry/visits: a head read after traversal
can miss a list emptied by deferred deletion. Keep empty/occupied and
visited/invoked distinctions, with selected gameplay records at each required
boundary; do not dereference retired process pointers at priority exit.
