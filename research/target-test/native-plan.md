# Native Target Test plan

This file is authoritative for goals, scope, implementation rules and sequencing.
The [native README](native/README.md) documents what exists and how to run it; the
[fighter porting playbook](native/fighter-extension.md) is the working procedure.

## Goals

**Long term: a standalone Break the Targets runner.** A headless native build of the
original gameplay code that reproduces Dolphin bit for bit from controller input and
runs fast enough, with snapshot/branching and many workers, for high-throughput route
emulation and input search. Dolphin is the reference, never the search runtime.

**Medium term (current focus): eager cast-wide fighter porting.** Port each fighter's
original logic in bulk, then let an iterative cross-check against DTM recordings, the
source of truth, surface every mismatch. The flow scales by data: a new fighter needs
recordings plus its own source and asset converters, not new tooling or a new
validation design.

## Scope

The MVP is **unpaused human fighter gameplay and game physics**.

- **Core:** input, action transitions, animation timing, movement, collision,
  targets, counts, completion/failure and timing. Item-system support is limited
  to targets, course flippers and supported fighter attacks/projectiles. Course
  flippers (`It_Kind_Flipper`, `definitions.COMMON_ITEMS`) are stage-fixed items the
  shared target-stage initialization spawns from course slots (`Ground_801C42AC`);
  they spin when hit and knock the fighter back, so a course that has them cannot
  be cleared without them. Their held and thrown paths are unreachable.
  A supported fighter article's whole lifecycle is core, including the shared
  hold, throw, drop and pickup code it runs: Peach pulls, throws and re-catches
  her turnips. General items are in scope only as the outcome of a supported
  article spawn: Peach's down special can pull a Bob-omb (`It_Kind_BombHei`), Mr.
  Saturn (`It_Kind_Dosei`) or Beam Sword (`It_Kind_Sword`) instead of a turnip,
  and those three items run their full original behavior. They are the only general
  items in scope, and only when a pull spawns them. Their Articles come from ItCo.dat
  like the flippers' (`definitions.COMMON_ITEMS`).
- **Excluded:** pause/unpause, CPU AI, general item behavior (including spawning
  and pickups), rumble, the HUD, and presentation-only audio, rendering, UI and
  bonus-stat output fidelity. Pausing adds no benefit to the input-search
  objective; rumble is controller feedback with no in-game effect; the HUD is a
  display-only feature (see [HUD boundary](#hud-boundary)).
- **A run is one stock, from spawn to a score or a failure.** The runner models a
  single self-contained run: the fighter spawns, and the run ends at its terminal
  tick, either completion (a score) or failure. Death and the failure outcome are
  core: the KO, the stock loss and the outcome timing must match. Respawn is out of
  scope; Target Test gives one stock, so a KO ends the run before rebirth. Rebirth
  states (`ftCo_MS_Rebirth`, `ftCo_MS_RebirthWait`) are `excluded_by_decision`, and
  nothing past the terminal tick is compared or built toward.
- **D-pad input is outside the runner's input domain.** Recordings and search
  branches do not press the d-pad. Its only human gameplay use is taunting (d-pad
  up; Fox/Falco's Arwing taunt on d-pad down, gated to Corneria/Venom); original
  input conditioning still runs, so the d-pad press counters in `Fighter.input`
  stay original and compared.
- **Taunts (`Appeal*`) are excluded wholesale.** A taunt is never part of a useful
  run. Only the taunt input checks stay original (`build_skeleton.TAUNT_INPUTS`):
  they run on every idle tick and gate the transitions after them. The common entry
  (`ftCo_800DEA28`) and the Fox/Falco Arwing entry (`ftFx_AppealS_Enter`) are
  explicit traps, so a recording that taunts stops there rather than diverging
  silently. Taunt states, kind-specific taunt units (`ftCo_AppealS.c`,
  `ftdrmarioappeals.c`, `ftfoxappeals.c`, `ftclinkappeals.c`) and taunt-only
  articles are never ported. The states are `excluded_by_decision` in
  `coverage/state-reachability.json`, so a reference that reaches one fails the
  frontier.
- **A run keeps one fighter.** Zelda/Sheik transformation is excluded: a run is
  Zelda from the CSS, or Sheik selected by holding A at stage load. The down
  special's input check stays original and its entries
  (`ftZd_SpecialLw_Enter`, `ftZd_SpecialAirLw_Enter`) are explicit traps; the
  transformation states are `excluded_by_decision`. The other form is still core
  as a sleeping sub-fighter: `Player_80031AD0` creates it beside the selected one,
  and its spawn draws shared RNG (`definitions.SUB_FIGHTERS`).
- **Dependency boundary:** retain auxiliary computations only when they affect
  supported gameplay state, timing or shared RNG, implementing only the behavior
  required by supported fighter and physics paths. Engine dependencies must not
  expand the scope; excluded features must not become milestones or acceptance
  criteria.

Scope was authorized 2026-09-27 and refined 2026-10-01 (HUD), 2026-10-10 (taunts,
d-pad input, single-run boundary, course flippers) and 2026-10-11 (Zelda/Sheik
transformation).

### HUD boundary

The HUD (`src/melee/if/`: status/percent display, stocks, timer display,
magnifier, name tags, startup/result banners) is **display-only**. Invest in it only
where an original HUD code path writes supported gameplay state, gates gameplay
timing or consumes shared RNG, and then model that effect with the narrowest
equivalent: a duration, a flag write, an RNG draw sequence. Do not mirror HUD object
lifecycles, layout, materials or animation beyond what that effect needs. HUD
fidelity is never a milestone or acceptance criterion. HUD-internal state (banner
frames, icon/digit state) is diagnostic; existing banner-frame assertions stand in
for the callback timing they produce, and new checks target the gameplay effect.
Unreached HUD branches fail explicitly rather than being mirrored in advance.

`if`-prefixed names do not establish display-only status, and some gameplay state
carries HUD names. Current gameplay couplings:

| HUD path | Gameplay effect | Native treatment |
|---|---|---|
| Startup/result banners (`if_2F6E.c`, `if_2F72.c`, `IfAll` entries 3/4/6/7) | Banner end callbacks enable fighter input (Go, tick 85) and set `hud_enabled` (tick 124); failure/completion entries sequence terminal timing | `status_native.c`/`prepare_status.py` keep JObj/AObj/FObj timing only. A duration-driven equivalent of the end callbacks is the preferred narrowing if this path needs further work |
| `VsSceneController.state.hud_enabled` | Despite its name, gates the match frame counter and timer (`gmvs.c` `fn_8016CD98`), pause eligibility, player stat accumulation and magnifier visibility | Gameplay state; retained and compared |
| Damage-digit shake, death and stock-loss animation (`ifstatus.c`, `ifstock.c`) | `HSD_Randf` draws on percent change and death; stock-loss particle consumes shared RNG | `hud_rng.c` keeps the RNG-consuming calculations on disconnected typed joints. Pichu self-damage makes this reachable. Do not extend lifecycle coverage beyond reached cases |
| Magnifier (`ifmagnify.c`) | `is_offscreen` drives offscreen magnifier damage in `fighter.c` (feeds percent and therefore digit-shake RNG) and fall-depth tracking | Query functions link against zero-initialized state; the render-side update that sets `is_offscreen` is not run. Open: establish whether Target Test enables magnifier damage (`Player_GetMoreFlagsBit3`); if it does, model the offscreen predicate without rendering or fail explicitly when it would become true |
| Camera quake (`Camera_RequestQuake`, `grLib_801C9CEC`) | None observed: the quake animates a camera-shake model with translation channels only and draws no RNG | Omitted as camera output in course/DTM runs. Revisit with the open magnifier question: if Target Test enables offscreen magnifier damage, confirm camera position (quake offset included) cannot change `is_offscreen` before relying on this omission |
| Name tags (`ifnametag.c` `un_802FD404`/`un_802FD428`), timer display cleanup (`iftime.c`) | None observed; called from retained original callbacks | Kept as trivial original bodies; no further investment |

### Dependency boundary

How each engine subsystem is treated. [`coverage/module-scope.json`](native/coverage/module-scope.json)
applies this per module for the porting worklist.

| Subsystem | Treatment | Why |
|---|---|---|
| Scheduler and object lifecycle (`gobj.c`, `gobjproc.c`) | Original code | Priority, insertion, deletion and process eligibility order gameplay ([frame contract](frame-contract.md)) |
| Fighter state, physics, map and attack collision (`ft/`, `mp/`, `lb/`) | Original code, whole translation units | Callbacks, articles and collision are the gameplay |
| Animation and transforms (AObj/FObj/JObj/RObj) | Original code for reachable paths | ECB, hitboxes and moving targets bind to joints; rendering removal does not remove skeleton evaluation |
| Items (`it/`) | Original runtime for targets and supported fighter articles | General items are excluded |
| Archive loading and allocation | Typed 64-bit host packages | `archive.c` stores 32-bit pointers and big-endian data; relocated data is converted and checked, never used in place |
| Controller sampling | Replaced transport; original conditioning and history | Raw PAD, HSD status and fighter input are distinct layers |
| Clock, retrace, DVD and OS services | Replaced under explicit deterministic contracts | `gmmain.c` seeds RNG from OS ticks; the seed is supplied as observed initialization data |
| Effects and particles (`ef/`, `particle`, `generator`) | Original code for every step that consumes shared RNG or gameplay timing; display output omitted | Effect scripts and generators draw from the shared RNG |
| Camera and HUD | Gameplay couplings only (see [HUD boundary](#hud-boundary)) | Fighter damage consults camera/magnify state |
| GPU and audio output | Omitted at checked sinks | Sound selection still draws RNG and is retained |
| Menus, saves and results UI | Bypassed; initialization and result semantics retained | Stage choice and Zelda/Sheik conversion precede the match |

## Implementation rules

- **Port eagerly.** Bring in a fighter's original gameplay code as whole translation
  units and decode its assets generically, rather than admitting one action at a
  time behind byte-exact allowlists. Explicit traps belong at excluded or
  unimplemented subsystem boundaries (rendering, audio, HUD display, CPU AI,
  hardware services), not around individual actions or command bytes. Bit-exact
  comparison of full qualified references then surfaces discrepancies: physics,
  action and shared-RNG state propagate most logic errors within a few ticks.
- **Iterate from the first failure.** Run the full references, investigate the
  first divergence or unsupported path, fix it at its source and revalidate, then
  raise the case's floor in `coverage/ratchet-floors.json` (see the
  [divergence loop](native/divergence-loop.md)). Use the reference frontier
  worklist to see which reached states and functions remain. Detailed reference
  tracing is driven by concrete uncertainty, not required before every port.
- **Compiled code remains unvalidated.** Behavior that no reference reaches, or whose
  effects do not reach compared fields, has no evidence regardless of how much
  code is ported; close those gaps with recordings that exercise the moveset and
  with additional observed fields, not by inferring coverage from linked symbols.
- **Fail explicitly.** Unsupported paths fail loudly; a silent stub is not evidence
  of supported gameplay. Malformed assets are rejected by generic checks.
- **Numerics are original.** Fused multiply-adds, MSL square roots and Melee trig
  follow the original objects; `numeric_audit` fails on any unaudited difference.
  Compiler-numeric differences otherwise appear as later logic divergences.
- **One simulation per process** until snapshot/restore is a milestone. Track
  mutable globals, allocation and asset-backed writes so it can follow.
- **Dolphin captures are targeted.** Capture a new recording to establish its
  reference, and a diagnostic window only for a concrete discrepancy. The broad
  reference-capture campaign is retired ([archive.md](archive.md)).
- **Evidence is executed.** Record source revision, commands, support limits and
  observed results with each milestone; validation is executed, not a hash of the
  sources. Keep game assets and build outputs ignored; use the repository `.venv`.

## Verification workflow

1. **Record:** a user plays a clock-injected boot movie in Dolphin and stores the
   four-port DTM with checked provenance.
2. **Capture:** a registered Dolphin runner records a qualified per-tick reference
   from the unmodified game.
3. **Validate:** native replays the same raw input and compares every required
   field each tick, stopping at the first divergence or unsupported path.
4. **Ratchet:** each case keeps a floor (matched prefix plus expected stop) that may
   only rise; the behavioral gate fails on any regression.
5. **Choose work:** the frontier worklist orders the states and missing functions
   the references reach beyond each floor.

Commands: [recordings and capture](native/dtm-validation.md), [divergence loop](native/divergence-loop.md),
[fighter playbook](native/fighter-extension.md).

## Current state

As of 2026-10-11 (current floors are always in
[`ratchet-floors.json`](native/coverage/ratchet-floors.json)):

| Recording | Fighter | Native parity | Next stop |
|---|---|---|---|
| `pichu/pichu11_95.dtm` | Pichu | All 842 ticks, through course completion | — |
| `pichu/pichu21_90.dtm` | Pichu | All 1439 ticks, through course completion | — |
| `mario/mario12_50.dtm` | Mario | All 875 ticks, through course completion | — |
| `pikachu/pikachu18_67.dtm` | Pikachu | All 1245 ticks, through course completion | — |
| `dr-mario/dr-mario20_23.dtm` | Dr. Mario | All 1339 ticks, through course completion | — |
| `falco/falco14_40.dtm` | Falco | All 989 ticks, through course completion | — |
| `luigi/luigi19_26.dtm` | Luigi | All 1281 ticks, through course completion | — |
| `bowser/bowser15_33.dtm` | Bowser | All 1045 ticks, through course completion | — |
| `peach/peach17_75.dtm` | Peach | All 1190 ticks, through course completion | — |
| `yoshi/yoshi14_10.dtm` | Yoshi | All 971 ticks, through course completion | — |
| `donkey-kong/donkey-kong11_08.dtm` | Donkey Kong | All 790 ticks, through course completion | — |
| `captain-falcon/captain-falcon13_63.dtm` | Captain Falcon | All 943 ticks, through course completion | — |
| `ganondorf/ganondorf6_15.dtm` | Ganondorf | All 494 ticks, through course completion | — |
| `fox/fox11_18.dtm` | Fox | All 796 ticks, through course completion | — |
| `ness/ness25_00.dtm` | Ness | All 1625 ticks, through course completion | — |
| `ice-climbers/ice-climbers20_30.dtm` | Ice Climbers (Popo alone) | All 1343 ticks, through course completion | — |
| `kirby/kirby17_70.dtm` | Kirby | All 1187 ticks, through course completion | — |
| `samus/samus19_20.dtm` | Samus | All 1277 ticks, through course completion | — |
| `zelda/zelda28_72.dtm` | Zelda | All 1848 ticks, through course completion | — |
| `link/link17_33.dtm` | Link | All 1165 ticks, through course completion | — |
| `young-link/young-link10_40.dtm` | Young Link | All 749 ticks, through course completion | — |
| `jigglypuff/jigglypuff9_38.dtm` | Jigglypuff | All 688 ticks, through course completion | — |
| `mewtwo/mewtwo22_92.dtm` | Mewtwo | All 1500 ticks, through course completion | — |
| `game-and-watch/game-and-watch5_46.dtm` | Game & Watch | All 453 ticks, through course completion | — |
| `marth/marth15_65.dtm` | Marth | All 1064 ticks, through course completion | — |
| `roy/roy10_83.dtm` | Roy | All 775 ticks, through course completion | — |
| `sheik/sheik9_25.dtm` | Sheik | All 680 ticks, through course completion | — |

Foundation in place:

- Cold-boot DTM intake, registered Dolphin capture (`dtm-gameplay-v5`, which adds
  per-tick facing, ground/air, percent, hitlag, jump and fast-fall fields),
  streaming first-divergence comparison and targeted diagnostics.
- Shared fighter/course backend with kind dispatch through the original `ftdata.c`
  tables; Pichu, Mario, Pikachu, Dr. Mario, Fox, Falco, Luigi, Bowser, Peach, Yoshi, Donkey Kong, Captain Falcon, Ganondorf, Ness, Ice Climbers (Popo alone), Kirby,
  Samus, Zelda, Link, Young Link, Jigglypuff, Mewtwo, Game & Watch, Marth, Roy and Sheik registered: every fighter a normal selection reaches. Zelda and Sheik each load the other as a sleeping sub-fighter. Course flippers and the general items Peach can pull convert from
  ItCo.dat's common item table with the generic article converter and run their whole
  item units; the Ice Climbers' breakable blocks are stage-object items
  (`definitions.STAGE_ITEMS`) on ItCo.dat's character-range Article.
- Whole-unit compilation of the command interpreter, map and fighter collision,
  common fighter engine code, every common action unit in Pichu's motion table, the
  player, vector, collision-library, crowd, joint-helper and item-accessor units, and
  the Pikachu/Pichu, Mario, Fox/Falco, Luigi, Bowser, Peach, Yoshi, Donkey Kong, Captain Falcon/Ganondorf, Ness, Popo, Kirby, Samus, Zelda, Link (with Young Link), Jigglypuff, Mewtwo, Game & Watch, Marth/Roy and Sheik specials (and Game & Watch's own jab, rapid jab, down tilt, side smash and aerials)
  (with Ness's bat and Yo-Yo smashes and Link's whole hookshot unit, which holds the shared ItemLink chain helpers), the
  stage animation and shared item-helper units (`granime.c`, `itzako.c`), with
  generic action-script, colour-script and effect decoding validated across all 33
  fighter archives. Every registered article converts generically from the original
  `Article` structs, with item scripts run by the whole `itanimlist.c` unit. All 83
  articles the cast's `OnLoad` callbacks register convert (`test_article_survey.py`).
- Host header overrides as data (`build_host_headers.py`): asserted text edits and
  big-endian bit-field reversals, checked against the original layouts by
  `test_host_headers.py`. Motion-table constants reach the attack flags
  (`Struct2070`) and move ID (`MotionState_x8`) through reversed bit-field views.
  Other such unions are unaudited.
- Original numerics: verified fused multiply-add contraction, MSL square roots,
  Melee trig, `fmodf`/`powf`/`expf`; 68 audited allowlist entries remain across six audited builds (23 unfused-site debt); `PSMTXQuat` and
  `PSVECNormalize` are bit-checked against Dolphin.
- A native moveset smoke (`.claude/skills/fighter-eager-port/scripts/smoke.py`)
  drives every special, attack, aerial, shield option and fall from a cold course
  start; every registered fighter completes it with no native stop. It found the
  shared defects below before any reference existed.
- Ratchet floors, frontier worklist, module scope and state reachability
  dispositions. All retained calibrated-seed comparisons run on the shared course path.

Phase checkpoints ([phase 3](native/phase3-checkpoint.json),
[phase 4](native/phase4-checkpoint.json), [phase 5](native/phase5-checkpoint.json))
preserve the bounded acceptance evidence of the foundation work.

## Roadmap

### Medium term: cast-wide eager port

1. **Close Pichu and Mario.** All three recordings match through completion. Mario's
   reaches 18 of his motion states; record targeted DTMs for the rest of his moveset
   (ground and aerial attacks, ground cape, Super Jump Punch, Mario Tornado, shield,
   ledge and damage cases). Pichu's recordings reach 31 of
   Pichu's motion states, and the frontier is exhausted. Record targeted DTMs that
   exercise the unrecorded moveset (ground attacks, smashes, side special, down
   special continuation and self-hit, shield, ledge and wall cases, idle) and close
   every reachable state with an implementation and evidence disposition or a
   justified exclusion. Remaining port targets sit in the item runtime, game-mode
   hooks, camera and effects.
2. **Generic article conversion.** Every registered article uses `article_generic.c`.
   The cast-wide survey has no remaining blockers: Game & Watch's articles, which
   read their attributes through several struct types and an untyped pointer
   array, convert generically. Shape animations are dropped with the rest of the DObj
   display output. Item-script opcodes 10, 12 and 16
   decode but no supported article runs them yet.
3. **Clone and family fighters.** Pikachu, the first family member onboarded,
   matched its course clear after registration data plus generic fixes the earlier
   fighters had not exercised: a null Wait choice table, per-kind OnLoad and OnDeath
   writes, an article shape animation, family deduplication of shared units,
   builders and articles, the result screen's centisecond rounding, and the
   bit-field union decoding above. Its recording reaches 33 states; record the
   unreached moveset (ground attacks, smashes, neutral/back/down aerials, side-special
   charge, grounded up-special, Thunder hitting Pikachu, shield, ledge, damage).
   Dr. Mario matched its course clear on the first native run. Its own surface
   was registration data plus the Megavitamin item unit. The rest of the work was
   shared:
   - asset layouts no earlier fighter had (classical-scale stage joints, bone
     dynamics, a fourth visibility lookup);
   - archive records still read raw through host structs (voice tables, shake
     tables, the shield pose);
   - the effect parameter queue's DOL adjacency, and effect services that
     unrecorded moves reach;
   - an audio guard listing earlier fighters' IDs.
   The smoke found all of them, and the fixes also cleared Mario's, Pikachu's and
   Pichu's unrecorded smashes, dash attack, shield, dodges and falls. Its recording
   reaches 24 states; record the unreached moveset (ground attacks, smashes, the
   remaining aerials, grounded side and up specials, Dr. Tornado, shield, grab,
   ledge, damage).
   Falco brought the whole Fox family in (Fox's four special units, the laser,
   blaster and Phantasm items) and matched its course clear. His course is the first
   with damaging surfaces and visibility-animated collision, so the recording took
   two hazard hits, and the first native knockback: damage application, wall
   reflection, wall tech and ceiling stops. The shared fixes were: typed course
   hazard records and fighter part animations (both decoded with lengths taken
   from archive relocations), an MWCC `bool` local that carries damage, a decomp
   null stack-padding read, Wait scripts with part animations, item state arrays
   longer than 8, unused motion rows, and whole-unit compilation of the damage
   path. Its recording reaches 36 states; record the unreached moveset (tilts,
   smashes, forward/up/down aerials, grounded Blaster and Phantasm, Fire Bird,
   Reflector, grab, ledge).
   Luigi has no family units, so his own surface was registration, his four special
   units and the fireball item; his whole-table port list equals Mario's. His
   course was the first with moving targets and flippers, and its map objects 1
   and 2 both bind collision joint 0. The shared fixes were:
   - course flippers as a course item class (`definitions.COMMON_ITEMS`), with their
     Article and the item colour table decoded from the whole ItCo body;
   - the colour script decoder holding one image per archive (PlCo and ItCo);
   - collision joints bound by several map objects keeping the last binding;
   - target observations that no longer assume static parents;
   - the Wait rumble command (Luigi's Wait2);
   - the character item registry sized to the original range;
   - the item stale-move update, the floor-velocity query, and the cliff-catch
     bonus statistic as a no-op;
   - frontier fixes: functions GCC inlines everywhere count as present, and demo-only
     kind tables are excluded by their readers.
   The recording reaches 30 states; record the unreached moveset (jab, tilts,
   smashes, dash attack, neutral aerial, grounded Fireball, Green Missile including
   a misfire, grounded Super Jump Punch, Luigi Cyclone, grab, dodges, ledge).
   Bowser has no family units; his own surface was registration, his four special
   units, the flame item and host widths for the Koopa Klaw and Whirling Fortress
   motion variables, which alias each other word for word. The shared fixes were:
   - Wait scripts walked by original command lengths and copied raw, so any
     command (Bowser's Wait2 effect and random sound) reaches the generic scene
     decoder;
   - visibility lookups with several variants per model, and in-game variant
     switches through `ftParts_80074B0C` (also needed by nine unregistered fighters);
   - the hurtbox decode sized to the original capsule array;
   - article attribute structs declared inside the item unit;
   - contraction evidence for inlined helpers traced at the caller's field
     offsets, which verified `Vec2_Interpolate` and retired the
     `mpCollInterpolateECB` debt.
   - quaternion joints: Bowser is the first fighter whose animation sets
     `JOBJ_USE_QUATERNION`, so `HSD_MtxSRTQuat` reached `PSMTXQuat`, whose SDK C
     stand-in rounds differently from the paired-single original. `sdk_math.py`
     now emulates the original lanes, including the Gekko `fres` estimate (table
     pinned from the reference Dolphin). The ECB, built from joint world
     positions, then matched; before, it differed by an ulp and surfaced 375 ticks
     later as a wall-push position.
   The skeleton diagnostic family (`dtm-diagnostics-v4`) found that cause: it
   records every fighter joint and the ECB at each joint-sourced ECB load, and
   `test_quat_numeric.py` keeps the captured matrices as a bit oracle. The
   recording matches through course completion and reaches 24 states; record the
   unreached moveset (grounded Fire Breath to fuel depletion, Koopa Klaw whiffs,
   Bowser Bomb, grounded Whirling Fortress, jab, the other tilts, smashes, dash
   attack, neutral and up aerials, shield, grab, dodges, ledge, a death).
   Peach has no family units: her surface was registration, her eight units, five
   articles, the three general items her down special can pull (Bob-omb, Mr.
   Saturn, Beam Sword) and the common parasol states. Her recording holds,
   throws, and re-catches turnips in mid air, so it runs the shared pickup, hold,
   throw and item terrain code. The shared fixes were:
   - startup and assets: four idle motions, up to 11 visibility models, the
     per-motion bone dynamics table, Wait and Fall rows with dynamics flags and
     blend frames (so the initial Fall blends on the animation skeleton), OnLoad
     motion-length lookups, joint render-pass flags, a model-only effect bank, a
     scaled course spawn joint, costume strings named `str_Pl*`;
   - typed decodes for the PlCo item throw and swing speed tables, and byte and halfword fields
     restored after word conversion of attribute blocks (this also corrects the
     reflector behaviour byte Mario and Falco carry);
   - item terrain collision compiled whole, with the collision mask kept in
     MWCC-int bools: the host `_Bool` turned every item wall hit into a landing
     (Peach's turnip was destroyed at its first wall bounce);
   - the throw's stale-move hand-off (`pl_8003E978`) and the catch helper as
     original code; attack-count statistics, which index past their table for
     Turn's flags, omitted as output-only;
   - contraction evidence folds constant arithmetic (`M_PI / 2`) the way MWCC's
     literal pool holds it.
   The recording reaches 30 states; record the unreached moveset (Toad with and
   without a counter, Peach Bomber, grounded Peach Parasol, the float aerials other
   than forward, the three forward smashes, jab, tilts, dash attack, the other
   aerials, turnip drops and ground pickups, shield, grab, dodges, ledge, a death).
   Yoshi has no family units either: registration, his guard and four special
   units, three articles (thrown egg, star, egg lay) and the shield egg. His
   opponent capture (`ftCo_CaptureYoshi`, `ftCo_YoshiEgg`) and the tongue's item
   swallow (`ityoshitongue.c`, which only enemy items allow) stay traps: a solo
   course reaches neither. The shared fixes were:
   - assets: fighter archives up to 512 KiB (`NATIVE_FIGHTER_ARCHIVE_MAX`;
     PlYs.dat is 287 KiB), type-0 FigaTrees (no `JOBJ_CLASSICAL_SCALE`, Yoshi's
     aerials and landings), a Wait blink subroutine that waits before returning,
     and an article whose state table names no animation (the egg lay);
   - attribute blocks: a whole-word byte array is the decomp's placeholder for
     untyped words and converts as words, since another view
     (`ftYs_DatAttrs`) reads the same range as floats; host header patches give
     `ftYs_DatAttrs` and the visibility-lookup view `S_UNK_YOSHI2` their
     GameCube layout, and word-type Yoshi's guard variables, which alias the
     common guard timers his shield states run (the recording's shield was too
     short to show it; the smoke's shield grab reads them);
   - the shield egg's material timing walks DObj indices of the omitted display
     list; an extraction from a unit that is not compiled whole now carries the
     unit's host patches, so it keeps the index bound and skips the material work;
   - top-level data definitions extract like functions (`ftYs_Unk1_803B75C0`);
   - contraction evidence: a constant product (`2 * M_PI`) folds instead of
     fusing, a compound assignment fuses in its operands' common type
     (`float += double * x` is a double `fmadd`), and the numeric audit prunes an
     inlined helper's branches on a literal argument, as MWCC does;
   - the object cache keys on generated include trees, so a new host header
     override invalidates objects that included the original header.
   The recording matches through course completion and reaches 28 states,
   including Egg Throw in the air and the egg shield; record the unreached
   moveset (Egg Roll on the ground and in the air with a wall bounce and a jump
   out, grounded Egg Throw with a charge, Yoshi Bomb on the ground and in the
   air, a whiffed Egg Lay, the other tilts, smashes, dash attack, down aerial,
   grab, dodges, ledge, a death).
   Donkey Kong has no family units and no articles: registration, his special
   units, his heavy-item carry units and the common Cargo units his motion table
   dispatches into. The carry and Cargo entries need an item or a grabbed
   opponent, so the victim-side Cargo helpers (`ftCo_Shouldered`, `ftCo_Thrown`)
   stay traps. The shared fixes were:
   - assets: a null article table for a fighter registered with no article
     slots; a part-animation list ends at the next public symbol too (Donkey
     Kong's last list abuts the ftData root); FigaTrack start frames are the
     original's signed `HSD_FObj.startframe`, so negative starts decode;
   - bone dynamics collider records (his tie avoids his body): `lb_00F9.c`'s
     padded `lb_Collider` is the fighter and item collider record, whose
     `HSD_JObj*` moves its position and stride on the host, so a host patch
     declares its fields; the startup hurtbox check verifies the bound colliders;
   - `mpLib_80056C54` and `lbColl_800077A0` store a square root through a pointer
     before a local array to hit the original's dead stack slot; on the host that
     write is out of bounds (Hand Slap's ground points reach the first), so host
     patches point it into the array;
   - observation: a hitbox placed in world space (`ftColl_8007B8A8`, Hand Slap)
     has no bone and reports bone index -1;
   - startup: the cargo-carry flag's attribute rescale is a no-op at scale 1.
   The recording matches through course completion and reaches 23 states,
   including Spinning Kong in the air and the air dodge; record the unreached
   moveset (Giant Punch charged, stored, cancelled and full on the ground and in
   the air, Headbutt on the ground and in the air, grounded Spinning Kong, Hand
   Slap, jab, forward and up tilt, smashes, dash attack, forward and down aerial
   landings, shield, grab, dodges, ledge, a death).
   Captain Falcon has no articles and his units are his four specials; the
   shared engine already covered his recording's moves, so the work was asset
   layout, all of it shared with Ganondorf:
   - his idles have no blink subroutine, his costume no texture animations
     (ftData x8 x8 is 0) and no material animation tree (the source costume row
     names it NULL); the Wait package, the texture decoder and the costume
     archive intercept take each from the data, and the costume symbol names
     come from the source costume row;
   - his costume strings are unprefixed file statics, which the generated
     fighter-data unit emits under his prefix.
   His own Swing4 rows need a held battering item, and Falcon Dive's catch and
   throw a grabbed fighter; both are disposed as unreachable. The recording
   matches through course completion and reaches 19 states, including the wall
   jump, but none of his specials; record the unreached moveset (Falcon Punch on
   the ground and in the air, angled; Raptor Boost on the ground and in the air
   into a target, which enters its lunge, and missing; Falcon Dive on the ground
   and in the air with a ledge grab; Falcon Kick on the ground, in the air,
   landing, ending in the air and rebounding off a wall; jab, tilts, smashes,
   dash attack, down aerial, crouch, shield, grab, dodges, air dodge, ledge, a
   death).
   Ganondorf runs Captain Falcon's specials with his own attributes, and his
   own unit holds only his motion table and kind hooks, so he adds no gameplay
   code. His course and assets set native bounds from data rather than from
   the earlier fighters:
   - the generated stage table is sized from the registered courses (his is
     GrKind 0x41);
   - course animation allows one track per joint animation type on each joint
     of a map object, since his course animates the most;
   - damaging-surface hit records are counted from the archive's relocations
     (three on his course, ceiling and walls; four on Falco's);
   - target joints may hang under any map object; the semantic mapping check
     pins each binding;
   - a visibility variant may name as many DObjs as the original DObj list
     holds (124; 32 for the metal list), and his body variant names 67.
   Family members that list a shared extraction (his damage callback is
   Captain Falcon's) get one copy. The recording matches through course
   completion and reaches 17 states, including Wizard's Foot into a damaging
   wall with the knockback and ground bounce; record the unreached moveset
   (Warlock Punch on the ground and in the air, angled; Gerudo Dragon on the
   ground and in the air into a target and missing; Dark Dive on the ground and
   in the air with a ledge grab; Wizard's Foot in the air, landing and ending in
   the air; dash, run, the rest of the jab, tilts, smashes, dash attack, the
   other aerials, shield, grab, dodges, air dodge, ledge, a death).
   Fox shares every special and item unit with Falco, so his port was
   registration. His own unit is extracted for its kind hooks and for the
   Blaster's held-gun check and damage callback (`ftFx_Init_800E5534`,
   `ftFx_Init_800E5588`), which Falco's Blaster calls too; Falco now runs them
   as original code instead of a trap. His second idle's motion row sets
   bone-dynamics bit b3 (no dynamics for the motion, `ftCo_8009E7B4`), which
   the Wait package and the initial Fall check carry beside Peach's b4. The
   recording matches through course completion and reaches 28 states,
   including the aerial Blaster, Fox Illusion run off an edge, the aerial
   Reflector with a turn and a jump cancel, and a wall jump; record the
   unreached moveset (grounded Blaster, aerial Fox Illusion, Fire Fox on the
   ground and in the air with a landing and a floor bound, the grounded
   Reflector with a turn, run, the rest of the jab, tilts, smashes, dash attack,
   neutral, forward and back aerials, shield, grab, dodges, ledge, a damaging
   surface, a death). The Reflector's hit states need a projectile, which no
   solo course supplies.
   Ness has no family units: his port was registration, his seven special and
   smash units and eleven articles. His data and course broke assumptions the
   earlier fighters held:
   - ftData slot 10 is his SquatWait choice table (SquatWait1/2 at 50:50; also
     Kirby's and Jigglypuff's), so SquatWait draws shared RNG for him;
     `scene_plco.c` decodes it into typed rows;
   - the Yo-Yo's special attributes hold archive joints and a material
     animation tree, and the Yo-Yo joint's identity drives the smash hitbox
     position, so the generic converter maps attribute structs that hold
     pointers field by field (guest layout from clang's 32-bit PowerPC
     target, `attribute_layout.relocated_layout`), converting joints and
     dropping display-only trees;
   - the Yo-Yo's string runs on ItemLink chains in Link's hookshot unit
     (`itlinkhookshot.c`, also Sheik's chain), which Link's hookshot article
     compiles whole (`definitions.ITEM_LINK_HELPERS` records the helpers);
   - a one-row ItemStateTable may elide its braces (the PK Fire pillar), and
     an item logic row may name only a state table (the PK Thunder trails);
   - his article table has 11 slots (`NATIVE_ARTICLE_SLOTS_MAX`);
   - his course's map object 2 lists a render joint depth (`x2C`/`x30`) that
     `Ground_GetStageGObj` walks; `course.c` decodes it;
   - the PK Thunder ball reads the stage kind and owns a camera subject, so
     `Stage_80225194` and `Camera_800290D4` are original code.
   The recording matches through course completion and reaches 25 states,
   including grounded and aerial PK Fire, the aerial PK Thunder (completing
   during its hold) and a ceiling stop. His spawn sits in an enclosed dip, so
   from a cold start the up smash's Yo-Yo is always over a slope (no charge)
   and PK Thunder meets terrain before it can be steered into him; record the
   unreached moveset (PK Flash on the ground and in the air, grounded PK
   Thunder, PK Thunder 2 into open air and a wall, PSI Magnet on the ground
   and in the air, the three smashes with charge, the rest of the jab, tilts,
   dash attack, neutral and down aerials, shield, grab, dodges, ledge, a long
   crouch, a death). PSI Magnet's hit states need an opponent's projectile, and
   its turn states have no entry in the original.
   Ice Climbers run as Popo alone: Target Test's setup selects `ChKind_Popo`,
   which creates no Nana, and the partner states are excluded by the user's
   solo scope (`coverage/state-reachability.json`). His motion table dispatches
   into two `ftNana` units, which define the partner variants of his side and up
   specials, so they compile with his own four. His course and data broke these
   assumptions:
   - the course's map object 2 makes each of 40 breakable ice blocks a
     stage-object item (`ityaku.c`, the character-range kind whose Article ItCo.dat
     provides), created before the targets, so target creation serials no longer
     start at 0; a hit hides the block's joint, which disables its collision;
   - a map object's joint and material animation tables are NULL-terminated lists
     with one loop flag per set (the course binds material set 1 to one joint), and
     a track may start before frame 0;
   - his OnLoad sets the spawn offset `fp->x40`;
   - the belay string's model word is an unrelocated -1, which only the archive's
     relocations distinguish from a corrupted pointer; the package marks it, and
     the native stops if the string is ever constructed (the original would
     dereference it; solo Belay never spawns it).
   The recording matches through course completion and reaches 25 states,
   including grounded and aerial Ice Shot, two blocks broken by neutral airs, and
   the aerial Squall Hammer the run completes in. Record the unreached moveset
   (grounded Squall Hammer and the aerial one past its start with B mashing, solo
   Belay on the ground and in the air, Blizzard on the ground and in the air, the
   jab, tilts, smashes, dash attack, the remaining aerials and landings, shield,
   grab, dodges, ledge, a death).
   Kirby runs his own moveset; his copy abilities need a swallowed fighter
   (Inhale's catch finds no fighter and no catchable item solo), so their 19
   units stay uncompiled and his capture, swallow and copy states are disposed
   `unreachable_requires_opponent`. His main unit is extracted whole except
   display and menu callbacks, including its copy tables (extractions now take
   data definitions and unit-local types), so his copy-hat bookkeeping runs
   original code. His data broke these assumptions:
   - PlCo reserves 13 of his 59 parts for copy-hat joints (`Fighter_804D6540`;
     Link and Young Link reserve one each); the costume tree has 46 joints. The
     native now keeps the part count and the costume joint count apart, and every
     part loop skips reserved parts;
   - his special attributes are 1060 bytes (`NATIVE_ATTRIBUTES_MAX`), his course
     map object has 167 joints, his part-animation lists start with an unrelocated
     -1, a low-poly visibility variant is empty, and his second item-touch point
     has radius 0;
   - his OnLoad points `fp->x2D0` at his multi-jump attributes and his OnDeath
     draws shared RNG at spawn;
   - his strings and copy tables live in `ftkirbydata.c`, which the shared build
     reads for archive names;
   - Stone reads a vector through a padded layout cast at its GameCube offset.
   His multi-jump turn (`ft_800CB6EC`) reached a known fused-arithmetic debt:
   MWCC fuses the inlined `HSD_JObjAddRotationY` add with its argument's product,
   which a source-level contraction cannot express, so the unit carries the fused
   form as a patch (the skeleton diagnostic showed the root yaw two ulps off,
   then a wall push one ulp off). That also verified Yoshi's jump functions, and
   the audit's acceptance of MWCC's one-level inlining of a self-recursive helper
   retired two more allowlist entries. The recording matches through course
   completion and reaches 28 states, including three midair jumps, the aerial
   Hammer, the aerial Final Cutter with its landing wave and a ledge catch and
   jump. Record the unreached moveset (grounded Hammer and Final Cutter, Inhale
   and Stone on the ground and in the air, five midair jumps, the jab, tilts,
   smashes, dash attacks, neutral and up aerials, shield, grab, dodges, a long
   crouch, a death).
   Samus runs her whole moveset natively (smoke: every Charge Shot state, both
   missiles, Screw Attack, Bomb, grab and the aerial Grapple Beam). Her port
   broke these assumptions:
   - a header patch reaches only units that include the patched tree; units
     compiled from `src/` resolved `#include "types.h"` beside themselves, so
     `ftCo_Escape.c`, `ftparts.c` and `ftanim.c` now compile through copies
     with those includes angled;
   - `escape {bool x0; bool x4;}` held her roll's intangibility flag inside a
     float on the host (now 4-byte words);
   - her Grapple Beam binds its tip to fighter part 0x8B, past the skeleton, and
     its attributes hold animation lists read through their first entry;
   - a costume row may name no material animation although the archive has one.
   - rendering sorts each particle list into display groups (`particleSort`),
     which decides the order the next frame's effect passes draw shared RNG in;
     the native runs that sort after each frame's procs. Found with the
     `generators` diagnostic family (`dtm-diagnostics-v5`), which snapshots the
     generator and particle lists at each effect pass;
   - the beam reads its owner's scale through the `Item` layout, which for a
     fighter owner is `x34_scale.y` only at the GameCube offset.
   The recording matches through course completion and reaches 28 states,
   including air missiles, aerial Bombs, an air dodge, a ceiling bump and the
   aerial Grapple Beam. Record the unreached moveset (Charge Shot charge, store,
   full and fire on the ground and in the air, grounded missiles, Screw Attack,
   a grounded Bomb, tilts, smashes, the other aerials, shield, grab, rolls,
   ledge, a death).
   Zelda runs her whole moveset natively except the excluded transformation
   (smoke: Nayru's Love, Din's Fire steered on the ground and in the air, and
   Farore's Wind in each direction). Her port broke these assumptions:
   - choosing Zelda creates Sheik asleep beside her (`ftMapping_list`,
     `Player_80031AD0`), and Sheik's spawn draws shared RNG. The startup package
     carries a sub-fighter section, and the scene keeps each fighter's decoded
     assets and spawn progress in its own `struct scene_fighter`;
   - an item command whose length depends on a sub-opcode (the sound command,
     opcode 16) got no host opcode field, so a script ended at it: Din's Fire's
     explosion never created its hitbox;
   - her course has zero-length collision lines, which the original
     `mpLibLoad` prunes;
   - original debug-console reports (`OSReport`, a gfx id with no effect case
     in her forward tilt) are tagged console output, not native errors.
   The recording matches through course completion and reaches 30 states,
   including grounded Din's Fire breaking targets with its explosion, the aerial
   Farore's Wind, the neutral, forward, back and up aerials, an air dodge, a
   platform drop and a ceiling bump. Record the unreached moveset (Nayru's Love,
   aerial Din's Fire, grounded and angled Farore's Wind, tilts, smashes, the down
   aerial, shield, grab, rolls, ledge, a death).
   Link's port broke these assumptions:
   - his OnLoad attaches an equipment joint from article slot 6 to a reserved
     PlCo part (`ftParts_800753D4`), so an article table slot can hold a bare
     joint (`FighterRuntime.joint_slots`) and a reserved part can be bound;
   - his hookshot needs the whole hookshot unit, where MWCC inlined the chain
     normalize (`it_802A3C98`) into every later caller and contracted those
     copies while the out-of-line symbol stays unfused; the callers use a
     static copy the contraction record covers;
   - two decomp matching hacks misbehave on the host: the aerial spin attack
     reads its landing lag through a `Fighter*` view of the special attributes,
     and a hookshot square root stores six floats past a local;
   - his sword swings sample the afterimage trail from his own sword
     attributes; only the kinds the original leaves undefined trap;
   - his special attributes held three pointer placeholders, now archive words.
   The recording matches through course completion and reaches 33 states,
   including the bow, boomerang, aerial spin attack, a bomb pull and upward
   throw, a self-hit knockdown by his bomb, shield and the Z-air hookshot. Record
   the unreached moveset (aerial bow to full charge, aerial boomerang catches and
   empty throws, the grounded spin attack, aerial bombs and throws, grab, both
   forward smash hits, tilts, the other aerials, rolls, ledge, a death).
   Young Link runs Link's special and item units with his own attributes and
   item kinds, so Link's fixes carried over and the recording matched on first
   registration. Native smoke on his course found two more:
   - an arrow stuck in a wall wobbles with angles the decomp reads at their
     GameCube offset from the arrow's state table, which holds pointers on the
     host; his course's flippers hit the stuck arrow, so its hurtbox matrix read
     a NaN angle (Link's arrow runs the same code);
   - his own thrown bomb hitting him runs the fighter-on-fighter hit statistics
     (`pl_80038144`), whose bonus-only callees are output-only stubs.
   The recording matches through course completion and reaches 23 states,
   including the bow on the ground and in the air, the boomerang, the aerial
   spin attack, bomb pulls on the ground and in the air, an aerial bomb throw
   and a wall jump. Record the unreached moveset (aerial bow to full charge,
   boomerang catches, the aerial empty throw, the hookshot, grab, ground
   attacks, smashes, aerials, shield, rolls, ledge, a death).
   Jigglypuff has no articles. Her special attributes declared two archive
   floats as pointers (now floats), and her course's map object adds or removes
   collision joints each frame by their position, which needed one more ground
   lookup (`Ground_801C32D4`); Sing reads a start-rules flag (`gm_8016B1D8`).
   With that lookup extracted the recording matches through course completion
   and reaches 20 states: four of her five midair jumps, the neutral, forward, back
   and down aerials, a hit from a damaging course surface, and the aerial Pound.
   Smoke reaches the rest of her specials except five Rollout states. Record the
   unreached moveset (Rollout charged fully and turned in the air, a grounded
   Rollout that runs out before hitting anything, Pound on the ground, Sing,
   Rest, ground attacks, smashes, the up aerial, shield, rolls, ledge, a death).
   Mewtwo's Disable and Shadow Ball convert generically. Two native
   assumptions broke: a startup check took costume joint 2 to be the root's
   grandchild (his first child joint is a leaf, so joint 2 is its sibling),
   and his course's damaging surfaces hold eight hit records, four per
   collision joint, past the native table's four. With both generalized the
   recording matches through course completion and reaches 35 states,
   including a fully charged grounded Shadow Ball, a partial aerial one, the
   aerial Teleport, all five aerials and hits from both joints' surfaces.
   Smoke reaches every special state except the grounded Teleport travel and
   end, which need solid floor (his spawn floor is a pass-through platform).
   Record the unreached moveset (Shadow Ball shield cancels and an aerial full
   charge, Confusion, Disable, a grounded Teleport from solid floor, ground
   attacks, smashes, shield, rolls, ledge, a death).
   Game & Watch's ten articles convert generically. He was the first fighter
   with no effect bank, whose OnLoad flattens him (a z scale other than 1,
   which the joint and hurtbox matrices read), whose articles read their
   first attribute word as an untyped pointer, and whose spawn point lies
   within the spawn floor query's reach, so he starts grounded in Wait
   rather than in Fall. The native startup checks now follow both of the
   original's spawn branches and his z scale. A host pointer in his
   articles' item-variable union overwrote the chef's sausage index; that
   field is now a GameCube-width word. With these the recording matches
   through course completion, reaching his jab, neutral air, forward air
   and the aerial Fire. Smoke reaches every special state except two Judge
   numbers on the ground and five in the air (a random draw) and Oil
   Panic's catch and shoot, which need an opponent's projectile. Record the
   unreached moveset (rapid jab, down tilt, side smash, back, up and down
   air, Chef, Judge several times, Oil Panic, the grounded Fire, ground
   attacks, smashes, shield, rolls, ledge, a death).
   Marth and Roy share Marth's special units, Roy with his own attributes,
   and neither has articles. Marth's recording matched through course
   completion at once. Roy's diverged at Blazer: the colour-animation script
   command passes its frame lifetime through a `bool` parameter, which the
   host narrowed to 1, so the colour script that spawns his sword flame
   every third frame stopped after the first. That parameter, and the other
   compiled `bool` parameters that carry numbers, now take their GameCube
   `int` type, and the preflight flags the class. Both recordings match
   through course completion. Smoke reaches every special state except the
   aerial full-charge Shield Breaker (a longer airborne charge than any jump
   gives), Roy's aerial fourth Dancing Blade swing (he lands first) and
   Counter's hit, which needs an opponent's attack. Record the unreached
   moveset (Shield Breaker released and fully charged, Dancing Blade's Hi, S
   and Lw chains on the ground and in the air, the grounded Dolphin
   Slash/Blazer, Counter, ground attacks, smashes, shield, rolls, ledge for
   Roy, a death).
   Sheik is selected as Zelda with A held through stage load: the original
   swaps the player's kind after it chose the stage, so she runs on Zelda's
   course with Zelda asleep beside her. Her recordings extend a second
   qualified boot movie, `sheik_boot.dtm`, and storage resolves the Zelda
   clock to her (`recording.HELD_A_FORMS`). Her chain poses her arm from two
   article-table slots that hold bare joint trees, not articles, which the
   preflight now finds from the fighter code that reads them. Her recording
   also showed that a freed target's storage is reused for the next item
   while her hitbox still lists it as a victim, as in the original (the item
   pool's free list); the native observation now names each victim by the
   generation its hit bound. The recording matches through course
   completion, reaching aerial Needle Storm, the aerial chain start, three
   aerials and a wall jump. Smoke reaches every special state except the
   excluded transformation. Record the unreached moveset (charged and stored
   Needle Storm on the ground and in the air, the chain on the ground and in
   the air, Vanish in several directions, ground attacks, smashes, the
   forward and down aerials, shield, rolls, a grab, ledge, a death).
   Every fighter a normal selection reaches is now registered; further
   fighter work is recordings that widen each moveset's matched coverage.
4. **Bit-field union audit.** Find every union that pairs an integer with bit-field
   views where the integer comes from source constants, archive data or another
   type's bytes, and list each in `build_host_headers.HEADERS`.
5. **Capture request provenance.** Audit that every capture request pins its inputs
   by hash, so refactors cannot invalidate stored requests.
6. **Numeric debt.** Extend the per-site contraction record to sites the trace cannot
   discriminate (base pointers are untracked); add bit oracles for `PSMTXConcat`/`PSMTXMultVec`
   (the skeleton diagnostic records their outputs for any joint); replace the remaining SDK
   C alternatives (`PSMTXRotAxisRad`, `PSVECCrossProduct`, `PSVECDotProduct`) with emulations
   of their paired-single originals; model `PSVECMag`. The allowlist only shrinks.
7. **Known per-fighter blockers.** Sandbag's special-attribute struct is
   undefined;
   element-triggered states
   are disposed per fighter only after auditing its attacks and course
   ([fighter reference](fighters.md)). The fighter preflight
   (`.claude/skills/fighter-eager-port/scripts/preflight.py`) reports these per
   fighter.

Per fighter, acceptance is: every state its recordings reach matches, every state in
its table has a disposition, and its floors are in the gate. A finite corpus does
not prove every trajectory; report unobserved branches and numeric limits explicitly.

Recording guidance for each new fighter: one full course clear plus recordings that
deliberately use each move family, so the frontier has the whole moveset to drive.

### Long term: standalone runner for route search

Sequenced after the medium-term flow has delivered a correct fighter and course:

1. **Same-process reset.** Run A, reset, run B, reset, run A with identical traces,
   replacing today's restore-by-cold-replay. The reset must cover the scheduler
   and object lists, controller pipeline and history, fighter and pose state,
   stage and map state, items, RNG seed storage and pointer, and allocators.
2. **Snapshot and restore** at a completed scene-tick boundary (after
   `HSD_GObj_RunProcs` and the scene counters, with no deferred mutation pending).
   Accept when resuming a snapshot taken at ticks 30, 60 and 120, and after article
   creation and target destruction, equals the uninterrupted run, including object
   ordering and RNG.
3. **Step API.** Initialize (build, assets, course, start conditions), step (one raw
   controller packet), observe, reset, snapshot, restore, destroy. Snapshots name
   their build and asset set and reject incompatible ones.
4. **Throughput measurement.** Same input corpus and start states for Dolphin and
   native; branch lengths of 1, 8, 60 and 600 ticks; 1, 2, 4 and all physical-core
   workers; median and p95 wall time, ticks/s, branches/s, restore, startup and
   resident memory; warm-up plus at least 30 timed batches; correctness runs kept
   separate from timed runs. Break-even per branch is restore plus N steps, native
   versus reference.
5. **Workers.** Isolated processes first; the engine uses process-wide globals.
   Share immutable assets only after a write audit (Young Link's initialization
   writes through archive-backed attributes).
6. **Search.** Extend `course_search.py` (named branches scored by targets remaining
   and the original timer) over snapshots instead of cold replay.
7. **More courses and start conditions.** The 25 normal courses
   ([course reference](courses.md)); custom stage dynamics on Fox, Falco,
   Ganondorf, Jigglypuff and Mewtwo courses and Ice Climbers material objects.

GPU, reinforcement learning, distributed search and a numerical speedup target are
deliberately deferred.

## Contracts

### Recording and validation artifacts

| Artifact | Required meaning |
|---|---|
| Boot movie | `marth_boot.dtm` hash and the Start-release prefix length; clock-profile hashes; observed character/course setup evidence separate from predictions |
| Recording submission | Original four-port cold-boot DTM with its hash, clock-selected character and prefix association (`provenance.json`); pending replay validation |
| Validation case | Immutable DTM and runtime-validated origin identities, required fields, requested interval and terminal expectations |
| Input timeline | Raw samples with port/poll coordinates, observed consumption boundaries and controller history; no assumed movie-frame or poll-to-tick equivalence |
| Reference trace | Versioned typed fields, explicit phases and counters, field/interval coverage and stable entity identities; raw pointers are not cross-runtime identities |
| Native result | Build/package identity, observed interval, matched prefix, outcome, first failure and reproduction command |
| Coverage record | Source-defined behavior, implementation status, observed cases/conditions and unresolved or excluded paths |

Compare supported gameplay integers, flags and float bits strictly. Tolerances may
explain a difference but never turn a mismatch into parity. Missing required fields
or intervals are incomplete evidence. Keep movie polls, scene ticks, eligible
gameplay ticks and match timer coordinates distinct.

Results distinguish matched bounded interval, matched terminal run, invalid case,
initialization mismatch, input alignment mismatch, gameplay divergence,
unsupported native path, incomplete reference, and execution or protocol failure.
A bounded match does not assert course completion. The first divergence is the
earliest difference in observed fields, not a claim about its underlying cause.

### Coverage

Implementation status (missing, partial, implemented, justified exclusion) and
evidence (unobserved, native-only, Dolphin-observed, matched for named cases,
divergent) are recorded separately. Compiled code is not validated code, and
observed actions are not complete branch coverage. Do not infer completeness from a
percentage of functions or linked symbols. State reachability dispositions cite
source entry points, or record a dated user scope decision, and any reference that
reaches a disposed state fails the run.
