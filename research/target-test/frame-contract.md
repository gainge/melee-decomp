# Target Test frame contract

> Historical source analysis and evidence. The [current MVP scope](native-plan.md#scope)
> is unpaused human fighter gameplay and physics. Pause, CPU AI, general item behavior
> and presentation fidelity below create no implementation or acceptance requirements.

Source baseline: `800752fd81d8d6765fc2dc48584e3ded7f353289`. All `path:line` references below refer to this commit. Investigation is static source inspection; no gameplay execution, trace capture, or timing equivalence has been demonstrated. **Observed** means directly present in source, **inferred** means a consequence needing runtime confirmation, and **unresolved** means the dependency or timing boundary remains open.

## Initialization and the first controllable frame

**Observed:** Target Test is a mode using the shared VS scene, not a separate gameplay engine. `src/melee/gm/gmmultiman.c:37` defines the CSS and `GS_VS` states; `src/melee/gm/gmscdata.c:80` binds the latter to `gm_Scene_Vs_OnFrame`, `gm_Scene_Vs_OnEnter`, and `gm_Scene_Vs_OnExit`.

`gm_801B6428` (`src/melee/gm/gmmultiman.c:278`) configures a single human, count-up timer, stock/death rules, pause override, and character-dependent stage. It sets `x4_2`, `x5_1`, `x4_3`, and `x3_7`; these unnamed flags must retain their source semantics. `gm_801647F8` (`src/melee/gm/gm_1601.c:2351`) searches the stage mapping table, aliases character ID `0x20` to `0xE`, and contains a fallback return of `0x148`. However, the inspected table terminator does not match that sentinel, so safe unmatched behavior is unverified. A future harness must validate selection before calling this lookup.

Scene infrastructure initializes a scheduler with priorities through `0x18` and a pointer to the scene process mask (`src/melee/gm/gmscene.c:221`). VS entry invokes `fn_8016E730` (`src/melee/gm/gmvs.c:2002`), whose observed sequence includes:

1. Install `db_RunEveryFrame` as the pre-process callback and configure tick duration from `GM_FPS` and game speed.
2. Initialize camera/controller, effects, players, common fighter state, and map collision; invoke stage initialization.
3. Initialize item systems; run further stage setup, fighter setup through `fn_8016E2BC`, and final stage setup.
4. Initialize HUD/effects, invoke optional match-start callback, and register `fn_8016C7D0` at priority 20.

`fn_8016DCC0` (`gmvs.c:1685`) clears `VsSceneState`, copies rules, and initializes timer state. `gm_Scene_Vs_OnEnter` (`gmvs.c:2061`) additionally creates status/countdown callbacks and timers. Its completion callback `fn_8016B7F8` performs fighter/stage operations and creates another status callback ending in `fn_8016B784`, which enables `hud_enabled` (`gmvs.c:485`, `:502`); timer advancement checks that flag (`gmvs.c:1249`). **Unresolved:** the exact countdown callback timing and tick on which fighter input first affects gameplay have not been fully traced. Do not equate scene entry, first scheduler invocation, HUD activation, and first controllable frame.

The shared target-stage helper (`src/melee/gr/inlines.h:51`) creates stage objects 0–2 and calls `Ground_801C39C0`, `Ground_801C3BB4`, `Ground_801C4210`, and `Ground_801C42AC`. Some stages use custom initialization, so this helper is not the sole entry path. Target spawning reads populated joint slots 199–219, creates `It_Kind_Mato`, and stores both initial and remaining counts (`src/melee/gr/ground.c:2446`). Target locations therefore depend on loaded stage data and joint setup, not just constants in stage C files.

## One scene tick, in source order

`gm_801A4D34` (`src/melee/gm/gmscene.c:271`) flushes the input queue, then processes every available raw-pad queue entry before rendering. A rendered frame is therefore not the correct universal unit for a simulation step.

| Order | Observed operation | Evidence |
|---|---|---|
| 1 | Renew master PAD status for one queued sample | `gmscene.c:304`; `src/melee/lb/lb_0195.c:130` |
| 2 | Evaluate debug pause/frame-step and establish eligibility | `gmscene.c:305` |
| 3 | Advance two timing accumulators; when channel 0 is eligible renew game/copy PAD status | `gmscene.c:314`; `lb_0195.c:135` |
| 4 | If eligible, evaluate controller map and invoke scene `on_frame` | `gmscene.c:315` |
| 5 | Recompute scheduler process mask from pause flags and channel eligibility | `gmscene.c:323` |
| 6 | Audio service and optional pre-GObj callback | `gmscene.c:343` |
| 7 | Run ordered GObj processes | `gmscene.c:347` |
| 8 | Increment scene tick counter and eligible-game-tick counter separately; inspect scene exit request | `gmscene.c:348` |
| 9 | After the queued batch, run render work and increment render counter | `gmscene.c:372` |

**Observed:** the VS scene callback dispatches on `controller.state.unk_0` (`src/melee/gm/gmvs.c:1553`). During active play it calls `fn_8016CFE0`, which performs match outcome checks and advances the match timer only in the no-outcome branch (`gmvs.c:1401`). This happens before the current tick's GObj processing.

The scheduler traverses increasing priority, then a linked list (`src/sysdolphin/baselib/gobj.c:88`). Process-mask bits select by GObj `p_link`; process flags can also suppress invocation. It tracks a modulo-three visitation marker and handles deferred object removal, process removal, and priority changes. Within-priority order follows queue construction, GObj links, and insertion history (`src/sysdolphin/baselib/gobjproc.c:10`), not an arbitrary sort by object kind.

### Gameplay callbacks

Fighter registration is explicit at `src/melee/ft/fighter.c:897`. Item registration is explicit at `src/melee/it/item.c:954`.

| Priority | Fighter callback | Item callback |
|---|---|---|
| 0 | `Fighter_8006A1BC` (includes hitlag counters) | `Item_802693E4` |
| 1 | `Fighter_8006A360` (includes animation and motion callback) | `Item_80269528` |
| 2 | `Fighter_8006ABA0` (CPU handling) | — |
| 3 | `Fighter_Spaghetti_8006AD10` (input/history and input callback) | — |
| 4 | `Fighter_procUpdate` (physics) | `Item_802697D4` |
| 5 | — | `Item_80269978` |
| 6 | `Fighter_procMap` (environment collision callback) | — |
| 7 | `Fighter_8006C5F4` | — |
| 8 | `Fighter_CallAcessoryCallbacks_8006C624` | — |
| 9 | `Fighter_8006C80C` | `Item_80269A9C` |
| 11 | — | `Item_80269B60` |
| 12 | `Fighter_UnkProcessGrab_8006CA5C` | `Item_80269BE4` |
| 13 | `Fighter_8006CB94` | `Item_80269C5C` |
| 14 | `Fighter_ProcessHit_8006D1EC` | `Item_8026A294` |
| 16 | `Fighter_8006D9AC` | `Item_8026A788` |
| 18 | `Fighter_UnkCallCameraCallback_8006D9EC` | — |
| 22 | `Fighter_8006DA4C` | — |

This is a registration table, not a complete callback trace: stage, camera, HUD, effects, and other objects also occupy priorities. Names without semantic annotation remain intentionally unresolved.

## Input semantics

**Observed:** master status passes through controller clamping (`src/sysdolphin/baselib/controller.c:199`, `:351`). Game and copy status independently derive trigger/release/repeat from current and previous buttons (`controller.c:470`, `:509`). `gm_EvaluateAllControllerInputs` reads copy status, adds menu-style combinations and aggregate controller entries (`src/melee/gm/gm_1A36.c:106`).

Fighters read normalized sticks and analog triggers from **game** status, maintain several generations of input history, apply fighter dead zones, and invoke the motion state's input callback (`src/melee/ft/fighter.c:1777`, `:1824`, `:2133`). The human C-stick branch explicitly zeros C-stick values in Target Test because `gm_IsCurrently1PMode_inline` includes `GM_TARGET_TEST` (`src/melee/gm/gmvs.c:333`). Injecting arbitrary normalized values directly into `Fighter.input` would bypass real mode restrictions and edge/history behavior.

**Proposed boundary:** a diagnostic step consumes one queued raw PAD sample using original conditioning, then executes the complete scene-tick sequence. Maintain a separate gameplay-tick counter and report whether gameplay ran. A later convenience API may advance to the next eligible gameplay tick, but must preserve intervening input/history and mask behavior. Start with fixed normal speed and deterministic four-port raw statuses; do not expose float inputs as an allegedly hardware-equivalent interface.

## Target hit, completion, and result timing

**Observed chain:**

1. The target item logic table installs `it_802D85F4` as `dmg_received` (`src/melee/it/it_3F2F.c:2259`; field ordering in `src/melee/it/kinds/types.h:26`).
2. Item priority 14 calls `OnTakeDamageThink` when accumulated knockback or received damage is nonzero (`src/melee/it/item.c:1769`). That helper invokes the damage callback (`item.c:1712`).
3. `it_802D85F4` calls `Ground_801C4338` and returns true (`src/melee/it/kinds/itmato.c:60`). The item callback wrapper then selects destruction and calls `Item_8026A8EC` (`item.c:1702`). Thus the counter decrement is a damage callback effect, not a generic target-destruction hook.
4. `Ground_801C4338` decrements remaining count and sets stage flag `0x20` at zero (`src/melee/gr/ground.c:2482`). `Ground_801C1D84` returns flags masked with `0x330` (`ground.c:1015`).
5. `gm_GetMatchOutcome` returns the bonus-stage-end outcome when this mask is nonzero, after termination, timer, FFA, and team checks (`src/melee/gm/gmvs.c:881`). FFA checks return single-player game over when `x4_2` is set and P1 stocks are zero (`gmvs.c:737`).
6. `fn_8016CFE0` observes the outcome before scheduler execution, runs end handling, sets pause bit 4, and changes scene match state to 1; it skips timer advancement on this branch (`gmvs.c:1401`).
7. Result generation copies `gm_GetFrameCount()` into `MatchEnd.frame_count` (`src/melee/gm/gm_1601.c:2961`). VS exit exports the result (`gmvs.c:2099`); Target Test's state exit updates records using completion counts and result frame count (`src/melee/gm/gmmultiman.c:322`).

**Inferred:** a last-target damage callback during scheduler tick N becomes visible to the normal scene outcome poll on the next eligible scene tick. The match timer advances before the damaging scheduler pass, then stops once completion is observed. This is not yet a measured claim about displayed hundredths, countdown offset, or exact first controllable frame.

**Observed edge precedence:** if stock exhaustion and target completion are both already visible at `gm_GetMatchOutcome`, the FFA game-over check precedes stage completion. **Unresolved:** when death/stock changes become visible relative to last-target damage in actual simultaneous cases; collision producer ordering and same-priority ordering need traces.

## Bounded next experiments

1. **Initialization trace:** one configured fighter/stage, neutral input for 240 raw ticks from VS entry. Log HUD flag transitions, scheduler mask, three scene counters, match timer, motion state and input callback invocation. Deliver exact first input-effective boundary; fail if no consistent boundary is identifiable across three identical runs.
2. **Ordered callback trace:** capture one grounded neutral tick and one attack/projectile tick, recording priority, `p_link`, object creation ordinal, callback symbol and deferred mutations. Resolve fighter/item/stage ordering and verify insertion/deletion handling; do not assume table order across object classes.
3. **Completion trace:** use a known valid input sequence that breaks at least one target and a separate completion sequence when available. Trace collision production, item damage callback, count/flag transition, next scene poll, timer freeze and exported `MatchEnd`. If no completion sequence is available, retain the gap rather than treating a manually forced counter as an end-to-end test.
4. **Input probes:** neutral/press/hold/release and raw stick threshold values, plus C-stick-only samples, each repeated with the same initialization. Compare raw/master/game/copy/fighter inputs. Add hitlag cases for supported attacks after baseline is repeatable. Pause/resume testing is outside the [current MVP scope](native-plan.md#scope).

These are specifications for later instrumented execution. None has been run as part of this document.

## Executed timer/control follow-up — 2026-09-12

[The transition corpus](transition-validation.md) now measures input-effective
X/KneeBend at completed tick85, JumpF at88, HUD activation at124 and first timer
increment at125 for the tested normal Pichu route. Four neutral240 traces match
all sampled fields; two action160 traces also match under 0/100 ms observation
pauses. These distinct boundaries supersede earlier statements that control and
timer activation were unobserved. First-tick CSS Start history remains preserved.
[Stable-path qualification](stable-dolphin-runtime.md) supplies the reusable
runtime setup; full observer, restore, completion and standalone gates stay open.

## Natural failure and first-target follow-up — 2026-09-12

[Natural-failure validation](terminal-validation.md) measures death/stock at
completed176, outcome during processing177 (raw counters still176 before
increment), frozen/exported match frame52 and later exit counters290. Equal full
results across trace0/100ms and zero-interior-stop arms support this bounded failure
path. [First-target validation](first-target-validation.md) observes callback10→9
at processing150/raw counters149, with two equal paired traces. The linear route
entry prediction is rejected at126 and preserved; successful full-clear timing and
broader observer/state/physics gates remain open.


## Corrected successful route follow-up — 2026-09-12

[The measured poll mapping](poll-mapping-validation.md) and [target geometry](route-geometry-validation.md)
explain the earlier missed static target. A versioned timing intervention now
produces two equal full traces: all ten targets break, the final flag is set during
processing446/raw counters445, outcome6 is stored during processing447/raw
counters446, and the match timer freezes/exports322. Both complete8840-byte result
objects and all retained fields match under fresh0/100ms observation arms. See
[completion validation](route-completion-validation.md) for subsequent observer
controls and exact commands. This supersedes earlier statements that successful
result timing was unobserved; broader state/observer/physics gates remain open.
