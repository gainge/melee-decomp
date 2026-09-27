# Cardinal HSD input conditioning

Control conditioning-03 and Trace conditioning-04/05 (0/100 ms) pass all 244
paired ticks. See the frozen [report](experiments/conditioning-validation-v1.json)
and [V15 index](experiments/reference-traces-v15.json). All 270 tooling tests pass.
V15 preserves 28 reports and 1,759 overlapping evidence hashes; the earlier
27 reports/1,617 hashes reverify. All five owned capture runtimes are closed.
R21 remains in progress.

The fixture preserves the original neutral navigation/prefix through 84, then
exercises 88 case labels representing 76 distinct raw inputs. Each main-stick
and C-stick axis receives 0, ±1, ±29, ±30, ±31, ±79, ±80, ±81 and signed extrema
(+127/−128), with the other axes centered. L/R separately receive 0, 1, 139, 140, 141, 255
and release. A B hold/release precedes the movement-producing cases.

## Source and observed behavior

Pinned `controller.c` applies radial clamp, directional ADC, normalization and
cross-direction handling before independently renewing each layer's history.
The captured settings are radial type 0, minimum 0, maximum 80, ADC threshold 30 and
angle 0; analog L/R minimum 0/maximum 140; normalized scales 80/140/255; repeat delay 45
and interval 8. The cardinal model avoids unqualified diagonal square-root/atan2
rounding and rejects other settings.

The model compares port 0 bytes 0–63 and error byte 65 exactly in master, copy and
game records: button, previous button, press/repeat/release, repeat count, four
clamped axes, four analog channels and eight normalized float32 values. It checks
65 bytes per layer per tick. Raw capture also retains every excluded byte and
all other ports. Port 0 cross_dir byte 64, padding 66–67, other-port semantics and
analog A/B boundary coverage are not promoted into this model.

B is consumed on 85–145 (61 ticks), released at 146, with repeats at 130/138 in all three
layers. The original recipe's candidate of 60 was 120 movie polls, not a guaranteed
60 consumed ticks. The final analog-R release appears at 241; capture continues
through 244 with Pichu alive and ten targets remaining.

All 82 ordered input-value runs are present. Repeated neutral signatures can
satisfy multiple zero/release labels; they do not uniquely identify individual
movie polls or separate identical labels. This fixture establishes ordered value
coverage and measured hold duration, not a universal movie-to-tick API.

## Repeat and observer evidence

Removing exactly 488 added serial/origin read exchanges from each Trace restores
the entire Control packet stream and all shared fields and packet associations.
The complete 0/100 ms Trace streams, retained fields, consumed-case coverage and
HSD model results also match exactly. Six corruption controls reject; two changes
to excluded fields remain raw differences despite partial-model equality.

Control03 and Trace04 ran through the legacy entry point. Trace05 used the newly
registered unchanged v3 runner through the stable launcher. The archived launcher,
support, registry and runner hashes, effective parameters and successful wrapper
completion are checked in the report. This combined launch-method/pause comparison
qualifies only the retained observations; shared observers remain a separate gap.

## Preserved failed candidates

- `conditioning-01`, runner/movie v1: death and stock loss at 203 after the vertical
  inputs launch Pichu away from the moving platform. All 203 complete paired records
  match the HSD model, but the long B hold ends before its first repeat boundary.
  Four later asynchronous diagnostic events remain in the raw file and are
  explicitly outside the complete paired-record prefix. This trial stays rejected.
- `conditioning-02`, runner/movie v2: moving the same B hold/release cases first
  preserves all 88 cases and avoids the early fall. All 240 paired records pass the
  model and survive, but only 81 of 82 ordered runs are present: analog R=255 is still
  held at 240 and the final release is missing. Runtime delivery success is not
  full matrix qualification.
- `conditioning-03`, runner v3/movie v2: the unchanged movie is captured through 244.
  All 240 earlier sample fields and the entire earlier packet stream remain an
  exact prefix. The final release and complete matrix are now present.

No executed runner, movie or earlier evidence was edited to obtain a pass.

## Reproduction

Use the repository `.venv` for Python. Builders refuse existing movie/recipe
outputs. The neutral calibration SHA256 is
`e971428038fd018cdbb9a23388311b963e966430a80ce48200c15095ef449035`;
the reordered movie SHA256 is
`5cdb83723f8b5875d74b781e79a3d95f3b69ef9cc7fe452a777c1cc9b94c1fac`.

```sh
.venv/bin/python -B research/target-test/scripts/make_conditioning_movie_v2.py --base research/target-test/local/gdb-r21/pichu-calibration-v3.dtm --output research/target-test/local/gdb-r21/pichu-conditioning-v2.dtm
```

For future captures, follow [the launcher guide](r21-launcher.md). Probe
`conditioning-v3` is registered. Choose fresh trial names, preview each invocation
with `-Plan`, then remove that flag to capture; run sequentially. From WSL:

```sh
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\r21-launch.ps1' -Probe conditioning-v3 -Trial conditioning-control-new -Connected -FixedRTC -Count 244 -Observation Control -Plan
```

For the two Trace arms, use fresh names, `-Observation Trace`,
`-RepeatControl conditioning-control-new`, and `-PauseMs 0` or `-PauseMs 100`.
The accepted trials cannot be overwritten. Audit each new Trace against its
Control with `scripts/audit_conditioning_v3.py TRIAL_NAME --control CONTROL_NAME`.

The runner requires the preserved short-horizon control. Trace adds only reads of
SDK serial mode/spec and controller origins at each raw input stop. These reads
must preserve the full shared stream and fields after exact removal. Shared
input/gameplay/stock observers are not removed by this comparison.

## Remaining input and phase gates

HSD conditioning is not the complete fighter input pipeline. Captured C-stick
values reach HSD, while fighter C-stick vectors stay zero in this Target Test
fixture, consistent with the pinned single-player branch in
`Fighter_Spaghetti_8006AD10`. The function also applies common fighter dead zones,
combines triggers and adds the LR button flag. These fighter fields repeat but
are not yet covered by this semantic model.

Original `PlCo.dat` (SHA256
`63841336337eb5a7366b06ccc60ea4bd37c3604ab56e19939d78b9aa9cdd234c`)
has `ftLoadCommonData` at body offset 0xecd8, pointing to common attributes at 0x9fc0.
The first five float32 words are
`3e8f5c29 3e8f5c29 3e800000 3e800000 3e99999a`: ordinary X/Y dead zones 0.28,
smash thresholds 0.25, analog dead zone 0.30. With captured HSD scales, cardinal
raw 22/23 and trigger 42/43 straddle the ordinary fighter thresholds. These are
asset/source-derived next cases, not yet runtime-qualified parameter bindings.

Next bind the live common input parameters and qualify fighter conversion/history
near those boundaries, including the Target Test C-stick gate. Then complete the
missing selected-gameplay scene/pre-GObj/occupied-priority phase records. Diagonal
math, input-error paths and broader observer/state coverage remain explicit gaps;
none of these results qualifies native simulation or full snapshot closure.
