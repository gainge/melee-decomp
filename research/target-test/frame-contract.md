# Target Test frame contract

> Historical source analysis and evidence. The [current MVP scope](native-plan.md#scope)
> is unpaused human fighter gameplay and physics. Pause, CPU AI, general item behavior
> and presentation fidelity below create no implementation or acceptance requirements.

Source baseline: `800752fd81d8d6765fc2dc48584e3ded7f353289`. All `path:line` references below refer to this commit. The sections above this line are static source inspection; runtime measurements are under [Measured reference facts](#measured-reference-facts). **Observed** means directly present in source, **inferred** means a consequence needing runtime confirmation, and **unresolved** means the dependency or timing boundary remains open.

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

These were the original specifications for instrumented execution; the initialization, completion and input-boundary measurements they called for are recorded under [Measured reference facts](#measured-reference-facts).

## Measured reference facts

These measurements come from original-DOL Dolphin captures of the calibrated Pichu
Target Test fixture (fighter kind 23, internal course 56, one human on controller 0,
ten targets), taken through a GDB stub with CPU core 1. The documents that first
reported them are retired; see [archive.md](archive.md) (recovery commit
`75306a3029c8f09605bc88f7fbea678f39757eea`). "Completed tick N" means the state at
the debugger boundary after processing tick N. The tick-to-poll relationship below is
specific to this fixture and is not a general movie-record-to-tick API.

### Startup, input and timer boundaries

- Initial gameplay: major/minor 15/1, player state 2, selected character kind 24,
  internal course 56, all ten targets present, fighter action 29. Eight consecutive
  completed-loop counters run (1,0,1) through (8,7,8) while the match frame counter
  stays zero: the fighter moves before the timer advances.
- A fresh consumed X press first affects fighter input and action at completed tick
  **85** (KneeBend `0x18`); JumpF (`0x19`) begins at **88**, where position and
  velocity first differ. The X press is consumed at 85, held 86-94 and released at 95.
- HUD activation is at **124** and the match timer first increments at **125**, 40
  ticks after control. `hud_enabled` is gameplay state despite its name: it gates
  the match frame counter and timer. The countdown callback clears fighter `x221D_b4`, which gates
  the input reset in the fighter input process; the scene callback (timer) runs before
  GObj processing, the fighter input process (priority 3) after it.
- An earlier X pulse (consumed 25-34, release 35) is conditioned in all three pad
  layers, but current fighter input is reset while the gate is set, so the action and
  movement match neutral for all 240 ticks. The third held-history slot keeps raw X.
- Neutral RNG is not constant: the first change is at tick 25, further changes occur
  through 43, and another at 235. Values repeat exactly across runs.
- Match frame count is 116 at tick 240 of the neutral trace and 36 at tick 160 of the
  X trace.

### Consumed polls versus ticks

- The emulator consumes movie polls, not Melee ticks. In the measured window, consecutive
  completed ticks consume movie polls two apart, with one exception. Selected identities
  (completed tick: zero-based poll): 85: 3900, 107: 3944, **108: 3945**, 126: 3981,
  127: 3983, 150: 4029. The **107 to 108 stride is one poll**; every other adjacent
  stride in 85-150 is two.
- That counterexample explains the first route mismatch: the linear prediction put the
  down stick at tick 126, and it arrived at 127 because command entry 23 was consumed
  twice. Removing zero-based idle poll 3945 (and appending one neutral record) yields the
  corrected route movie (`pichu-route-aligned-v1.dtm`, SHA-256
  `d4bf9f0099daabd6253ac24a4188e2d84ceeb7401d9645dae500e21df1d17836`).
- The Gecko-boot path (see [baseline.md](baseline.md#boot-paths)) measured 2 polls per
  tick and a 293-tick offset from the calibrated boot.
- Movie file semantics: 256-byte header, 8-byte controller records, consumed on
  controller polling. A generated four-neutral/four-X record pattern yields per-tick
  raw held 0,1,1,0 / master pressed 0,1,0,0 / released 0,0,0,1, repeating.

### Targets and route

- First target: at processing tick **150** `it_802D85F4` enters with remaining 10 and
  returns from `Ground_801C4338` with 9; raw scene counters are 149/149/149 and the
  match frame is 26. The next completed boundary has counters 150/149/150 and nine
  targets, stage completion bit clear, outcome 0.
- Target identities: T1 slot 199 at (40, -62) static; T2 slot 202 at (-45, -55) static,
  lower left; T3 slot 208 at x=-80 on a rising platform. The original candidate broke
  T1 at 150, missed T2 and broke T3 at 167; it then lost its stock at tick 276 (outcome 4
  at 277, exported match frame 152, eight targets remaining). The corrected route breaks
  T2 at 157 and T3 at 168.
- Full corrected route (`route-aligned-02/03`): all ten targets break. Break order by
  stage slot at completed tick: 199@150, 202@157, 208@168, 203@214, 207@244, 200@309,
  206@315, 201@425, 204@432, 205@446. The final decrement 1 to 0 sets stage flag `0x20`
  during processing 446 (raw counters 445/445/445); the completed-446 row still has
  outcome 0. The next scene callback returns outcome **6** and stores phase 1 / outcome 6
  before completed 447 (raw counters 446/446/446). The timer stops and exports match frame
  **322** (complete 8,840-byte result, identical at result generation and Target Test
  exit); VS-exit scene counters are 560/560/560, which are not the score.
- Natural failure (`terminal-trace-01/02`): completed 175 has counters 175/174/175, match
  frame 51, one stock; completed 176 shows DeadDown and zero stocks (frame 52); the outcome
  poll at raw counters 176/176/176 belongs to processing tick 177 and returns outcome 4;
  completed 177 has phase 1, outcome 4 and the timer did not advance. VS exit and Target
  Test exit both see counters 290/290/290 and exported frame 52. `MatchExitInfo` is `0x2288`
  bytes at `80490be0`, outcome at +0x10, frame count at +0x14; `Player.stocks` is at
  player+0x8E.
- Raw counters, completed-tick labels, render count and match timer are distinct; the
  scene callback runs before the processing tick's counter increment. Do not derive the
  score from a fixed counter offset.

### Debugger boundary and menu/CSS boot path

- The boundary used by every capture is **`0x801A4FF0`** in `gm_801A4D34`: after
  `HSD_GObj_RunProcs` and both scene-counter updates, before `HSD_PerfSetCPUTime`
  (original instruction `0x481D924D`). It is reached once per consumed tick, without
  patching the DOL. Debugger mode (`-d`) is required for instruction breakpoints. Render
  count is not a tick coordinate (several ticks can pass per render).
- Normal menu path to Target Test (original DOL): Main, 1-P, Regular Match, Classic,
  Stadium, Target Test; five actions at scene ticks 42, 142, 242, 342, 442 (main confirm
  `8022DB50`, 1-P confirm `8022D838`, 1-P down `8022DAB8`, Regular confirm `8022CC68`,
  Stadium confirm `8022C810`); Target Test OnLoad at `0x801B6808`. Scene ticks cannot be
  substituted for movie poll indices.
- First CSS state: CSS tick 1, cursor (-31, -21.5), selected icon 25 (none), cooldown 29,
  ready 0. CSS reads the copy pad array (`804C20BC`), separate from master `804C1FAC` and
  game `804C21CC`; Pichu is icon-array entry 18.

### Input conditioning (measured)

- Controller conditioning settings: radial clamp type 0, minimum 0, maximum 80, ADC
  threshold 30; analog L/R minimum 0 / maximum 140; normalization scales 80/140/255;
  repeat delay 45, interval 8. B held over 85-145 (61 ticks), released at 146, with repeats
  at 130 and 138 in all three layers.
- Fighter conversion uses the `PlCo.dat` common parameters (0.28 ordinary stick, 0.25 smash,
  0.30 analog trigger, 0.35 Z, 0.25 shield): raw 22/23 straddle 0.28 at scale 80, and raw 42
  equals the float32 0.30 threshold at scale 140 while 43 exceeds it. The C-stick is zeroed
  in Target Test.
- Primary hitbox flag: `HitCapsule +0x134` is a one-bit flag (byte mask `0x80`, word mask
  `80000000` in big-endian captures) in the primary fighter hitbox array; writer
  `rlwimi ... 4,24,24` at `80071574`, reader `rlwinm. ... 25,31,31` at `80078ea4`. All 45
  active observations across the route were zero.

### Source-derived observation anchors

Absolute addresses (GALE01, this source revision): routing `0x80479D30` (u8 +0 major, +3
minor); scene counters `0x80479D58`; VS controller/match block `0x8046B6A0` (phase +0, HUD
+5, outcome +8, frames +0x24, seconds +0x28, subframes +0x2C); stage `0x8049E6C8` (flags
+0x84, initial/remaining targets s16 +0x6D2/+0x6D4); player slots `0x80453080` (stride
`0xE90`); active RNG seed pointer `0x804D5F94`; pad library `0x804C1F78`; master/game pads
`0x804C1FAC` / `0x804C21CC`. These are unresolved for any relocated native build.

The [frame table and callback priorities above](#one-scene-tick-in-source-order) and the
[original experiment specifications](#bounded-next-experiments) are unchanged. The
capture campaign that produced these numbers is described in [archive.md](archive.md).
