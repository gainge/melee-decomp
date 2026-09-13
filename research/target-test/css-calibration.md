# R21 character-select boundary calibration

The original executable now has audited Pichu selection and Start acceptance,
followed by [initial gameplay boundary capture](pichu-initialization.md).
The same movie succeeds when the probe allows enough wall-clock time.

It also has an audited first Target Test CSS snapshot.
Two untagged runs (`css-02`/`css-03`) produce identical recorded snapshot fields:
CSS tick 1, scheduler counters 0, port 0 connected, cursor (-31, -21.5),
selected icon 25 (none), cooldown 29, ready 0 and pending scene change 0.
This establishes an observable CSS starting state, not Pichu gameplay or a
portable restore fixture.

[The evidence](experiments/css-calibration.json),
[probe](scripts/run_gdb_css_probe.ps1) and
[auditor](scripts/audit_css_probe.py) retain original instruction bytes,
controller records, cursor/model data, pointer backlinks, door state and flags.
All 35 tooling tests passed, including rejection of false readiness, wrong
controller-source data and broken cursor backlinks.

## Source contract

The readiness callback [fn_80262F44](../../src/melee/mn/mncharsel.c#L3621)
sets the one-player ready flag according to cursor state and selected icon.
At `80263250` (`880db652`), readiness has been calculated and the callback is
about to test cooldown. The proposed later site `80263264` (`880db657`) is
after the cooldown/Start tests, before the ready test; `80263334` (`80010034`)
is its epilogue. All three sites were captured in `css-05`. Earlier
60-second-wait trials timed out before the decision, including a trial that
pre-armed the interior Start site. Those timeouts did not demonstrate rejection
or absent input.

CSS uses [HSD_PadCopyStatus](../../src/melee/mn/mncharsel.c#L2409) at `804C20BC`,
separate from master `804C1FAC` and game `804C21CC`. The probe reads all three
272-byte arrays. Copy input is [renewed independently](../../src/sysdolphin/baselib/controller.c#L475),
so earlier master/game coverage does not substitute for validating this layer.
At the first readiness site, GPR7 agrees with the selected copy-buffer trigger.

The [cursor data](../../src/melee/mn/mncharsel.c#L758) comes from the pointer
table at `804A0BC0`; its GObj userdata backlink is checked. The model pointer
table is `804A0BD0`, and [door records](../../src/melee/mn/types.h#L403) begin at
`803F0DFC`. Flags at `804D6CEC` contain the CSS tick counter, ports, cooldown,
number of doors, pending scene change and ready state. Icon indices are distinct
from character kinds: Pichu is icon-array entry 18 in
[the source table](../../src/melee/mn/mncharsel.c#L242), but that static entry
alone does not establish its current unlocked state or a selected fighter.

## Input alignment and observation scope

`css-01` removed the earlier scene-entry checkpoints and timed out in menu
major 1. Without intermediate stops its first wait covered the whole boot/menu
route, unlike the reset waits in `css-02`. The later measured timings show why
this is not evidence that changing checkpoints broke navigation. Checkpoint
setup and wait budgets still belong in the fixture; cross-setup route equality
has not been established.

`css-04` applies explicit C-stick markers to each 100-record movie block. For
poll record i, unsigned X is `148 + (floor(i/100) mod 40)` and Y is
`128 + 20*floor(i/4000)`. Captured clamp settings are type 0, shift 1, max 80,
min 0. Observed conditioned C-stick (40, 0) identifies records 2000–2099 at the
first CSS snapshot, before the candidate's movement at record 2200. It does not
identify one exact poll or establish a constant polls-per-CSS-tick ratio.

Markers alter conditioned controller bits and are only a calibration aid.
[CSS movement](../../src/melee/mn/mncharsel.c#L452) uses the main stick, and the
observed initial cursor/selection agrees with the untagged snapshots. Do not
compare the tagged input arrays as a nonperturbation arm.

All trials configure modern Dolphin JIT, one CPU thread, fixed RTC, original
DOL and isolated unlocked-save copy. Interpreter/JIT parity, arbitrary input
scheduling, save/restore closure and standalone throughput remain unqualified.

## Reproduction

```sh
.venv/bin/python -B research/target-test/scripts/audit_css_probe.py css-02 css-03 css-04 css-05
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
```

Exact executed scripts, movies, packet logs and initial settings remain in
ignored local storage. The experiment JSON preserves script/input hashes and
the marker recipe. The default probe has 60-second individual waits and a
180-second navigation deadline; explicitly configured longer-wait trials must
record their own limits and progress instead of treating timeout as a gameplay
outcome. Launch/copy and bounded cleanup are outside the navigation deadline.

## Start decision and timeout correction

`css-05` retains the untagged movie and pre-armed Start site, but allows a
120-second individual wait within a 300-second navigation deadline. At CSS tick
763 the cursor is approximately (-24.800001, 3.299997), door icon is 18, ready
is 1 and CopyStatus contains a fresh Start press. The same-tick epilogue sets
pending scene change from 0 to 1 and cooldown from 0 to 255. No menu or CSS
input schedule change was needed.

Host capture timestamps span **66.54 seconds** from first readiness to Start,
longer than the old 60-second wait. This interval includes observation overhead
and running the menu/cursor sequence; it is not a headless throughput benchmark.
The previous CSS initialization blocker was an insufficient probe wait budget
for this observed route. Do not preserve it as a proven selection failure or
infer debugger perturbation from timeouts with different wait reset points.

[Initial Pichu gameplay](pichu-initialization.md) uses the same cold-boot movie
with the measured wait allowance. Exact gameplay input consumption, longer
observer controls and a modern-runtime restore fixture are subsequent gates.
