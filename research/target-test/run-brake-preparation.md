# Run and RunBrake fixture preparation

The accepted route contains four short Dash windows: tick 86, ticks 178–184,
ticks 261–266 and tick 395. It contains no Run or RunBrake. The reproducible
[preparation record](experiments/run-brake-preparation-v1.json) pins that route
evidence and the source requirements. This is preparation, not a runtime pass.

The Dash IASA branch checks `cmd_vars[0]` before its Run-entry check. Run entry
also requires main-stick X multiplied by facing to reach the live common-data
threshold at `+0x58`. Continuing a direction for a guessed duration cannot prove
that these conditions were reached. RunBrake has a separate input check, its
own action timer, command flags and friction/animation recovery.

The current movement reader omits the four command variables at fighter
`+0x2200` and leaves Dash/Run/RunBrake motion variables raw-only. A future runner
must capture the command variables and relevant live thresholds, and a versioned
view must decode the union only for its actual action. Preserve existing runners,
accepted views and the two rejected/corrected ground-walk fixture versions.

A candidate needs enough live supporting-floor distance for the complete Dash
window, observed Run, RunBrake and recovery to Wait. Authored local floor widths
do not establish current world-space distance to an edge. Select a starting
position and direction using captured geometry, then measure actual consumed
input, actions, grounded movement and survival. A fall or continued Dash must
reject the intended coverage.

Acceptance requires a complete independent Control comparison and a fresh
delayed Trace repeat, with packet-bound movement/ECB values and corruption
controls. Platform Pass remains separate and requires an eligible live floor
and valid input/timer state. R21 remains in progress.
