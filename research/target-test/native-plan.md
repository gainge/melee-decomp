# Native Target Test plan

This file is authoritative for goals, scope, implementation rules and sequencing.
The [native README](native/README.md) documents what exists and how to run it; the
[fighter porting playbook](native/fighter-extension.md) is the working procedure.

## Goals

**Long term: a standalone Break the Targets runner.** A headless native build of the
original gameplay code that reproduces Dolphin bit for bit from controller input and
runs fast enough, with snapshot/branching and many workers, for high-throughput route
emulation and input search. Dolphin is the reference, never the search runtime.

**Current focus: the route-search runner, validated as needed.** Every registered
fighter matches its recording through course completion. Further evidence comes from
the runs the harness itself produces: agents write DTMs from native routes, capture
them, and fix the divergences they surface. A native route is a prediction until its
capture matches. Comprehensive moveset recording does not block runner or search
work; gaps are found where routes reach them. Fighter onboarding keeps the eager-port
flow: original logic in bulk, then an iterative cross-check against DTMs.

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
- **Pairings.** Any registered fighter on any of the 25 normal courses, including
  mismatches (one fighter on another's course). Capture forces the course with the
  Force Stage gecko code on the normal clock-selected boot; the native takes the
  pairing as its setup. `GrTSk.dat` (reachable only by forcing) is out of scope;
  the wireframe fighters follow, through the force-character code, once ported.
- **RNG outcomes.** Each pairing uses one canonical clock. An outcome a route needs
  may be forced by a registered gecko code in capture with a matching native
  override, or reached by searching inputs, delays or clock. A native override with
  no capture-side equivalent is search guidance, never evidence.
- **Dependency boundary:** retain auxiliary computations only when they affect
  supported gameplay state, timing or shared RNG, implementing only the behavior
  required by supported fighter and physics paths. Engine dependencies must not
  expand the scope; excluded features must not become milestones or acceptance
  criteria.

Scope was authorized 2026-09-27 and refined 2026-10-01 (HUD), 2026-10-10 (taunts,
d-pad input, single-run boundary, course flippers), 2026-10-11 (Zelda/Sheik
transformation) and 2026-10-12 (mismatch pairings, RNG outcomes, validation as
needed).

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
- **One simulation per process.** The engine uses process-wide globals, so
  snapshots are forked processes; an in-process reset or snapshot first needs
  mutable globals, allocation and asset-backed writes tracked.
- **Dolphin captures are targeted.** Capture a recording or generated route to
  establish its reference, a calibration run for a pairing's first use, and a
  diagnostic window only for a concrete discrepancy. The broad
  reference-capture campaign is retired ([archive.md](archive.md)).
- **Evidence is executed.** Record source revision, commands, support limits and
  observed results with each milestone; validation is executed, not a hash of the
  sources. Keep game assets and build outputs ignored; use the repository `.venv`.

## Verification workflow

1. **Record or generate:** a user plays a clock-injected boot movie, or an agent
   writes one from a native run (the qualified boot prefix plus per-tick raw inputs
   placed by the pairing's fitted tick-to-record mapping), and stores the four-port
   DTM with checked provenance.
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

Every fighter a normal selection reaches is registered: the 25 CSS selections (Ice
Climbers as Popo alone) plus Sheik, selected as Zelda with A held through stage load
and run on Zelda's course. Each has one qualified full-clear recording that matches
bit for bit through course completion. The floors in
[`ratchet-floors.json`](native/coverage/ratchet-floors.json) are authoritative; the
table restates them.

| Recording | Fighter | Matched ticks |
|---|---|---|
| `pichu/pichu11_95.dtm` | Pichu | 842 |
| `pichu/pichu21_90.dtm` | Pichu | 1439 |
| `mario/mario12_50.dtm` | Mario | 875 |
| `pikachu/pikachu18_67.dtm` | Pikachu | 1245 |
| `dr-mario/dr-mario20_23.dtm` | Dr. Mario | 1339 |
| `falco/falco14_40.dtm` | Falco | 989 |
| `luigi/luigi19_26.dtm` | Luigi | 1281 |
| `bowser/bowser15_33.dtm` | Bowser | 1045 |
| `peach/peach17_75.dtm` | Peach | 1190 |
| `yoshi/yoshi14_10.dtm` | Yoshi | 971 |
| `donkey-kong/donkey-kong11_08.dtm` | Donkey Kong | 790 |
| `captain-falcon/captain-falcon13_63.dtm` | Captain Falcon | 943 |
| `ganondorf/ganondorf6_15.dtm` | Ganondorf | 494 |
| `fox/fox11_18.dtm` | Fox | 796 |
| `ness/ness25_00.dtm` | Ness | 1625 |
| `ice-climbers/ice-climbers20_30.dtm` | Ice Climbers (Popo alone) | 1343 |
| `kirby/kirby17_70.dtm` | Kirby | 1187 |
| `samus/samus19_20.dtm` | Samus | 1277 |
| `zelda/zelda28_72.dtm` | Zelda | 1848 |
| `link/link17_33.dtm` | Link | 1165 |
| `young-link/young-link10_40.dtm` | Young Link | 749 |
| `jigglypuff/jigglypuff9_38.dtm` | Jigglypuff | 688 |
| `mewtwo/mewtwo22_92.dtm` | Mewtwo | 1500 |
| `game-and-watch/game-and-watch5_46.dtm` | Game & Watch | 453 |
| `marth/marth15_65.dtm` | Marth | 1064 |
| `roy/roy10_83.dtm` | Roy | 775 |
| `sheik/sheik9_25.dtm` | Sheik | 680 |

A course clear exercises only part of each moveset. The per-fighter list of moves no
recording reaches yet is in the [fighter reference](fighters.md#recording-checklist).

Foundation in place:

- **Evidence pipeline:** cold-boot DTM intake, registered Dolphin capture
  (`dtm-gameplay-v5`), streaming first-divergence comparison, and targeted
  diagnostic families (callbacks, collision, joints, RNG, skeleton, generators).
- **Shared fighter/course backend:** kind dispatch through the original `ftdata.c`
  tables; Zelda and Sheik each load the other as a sleeping sub-fighter. Fighter
  code, family code, articles and the common engine compile as whole original
  units where possible ([native README](native/README.md#whole-translation-units)).
- **Generic assets:** action, colour and item scripts, effects and every registered
  article decode from the original layouts, checked across all 33 fighter
  archives. Course flippers and the general items Peach can pull convert from
  ItCo.dat's common item table; the Ice Climbers' breakable blocks are stage-object
  items on ItCo.dat's character-range Article.
- **Host layout as data:** header overrides and big-endian bit-field reversals
  (`build_host_headers.py`), checked against the original layouts. Motion-table
  constants reach attack flags and move IDs through reversed bit-field views; other
  such unions are unaudited ([coverage as needed](#background-coverage-as-needed)).
- **Original numerics:** verified fused multiply-add contraction, MSL square roots,
  Melee trig and `fmodf`/`powf`/`expf`; `PSMTXQuat` and `PSVECNormalize` are
  bit-checked against Dolphin. Remaining differences are pinned per function in
  [`numeric-allowlist.json`](native/coverage/numeric-allowlist.json), which only
  shrinks.
- **Routes** ([route API](native/README.md#replay-and-search-api)): per-tick DTM
  controller records from a qualified case's start state, run on the raw SDK
  transport DTM validation uses, up to 10,000 ticks. Every recorded route
  reproduces its case's completion time natively. Fork snapshots
  (`RouteServer`) branch from any tick boundary; for all 27 origins, branches
  resumed at five points on recorded and altered routes print byte-identical
  observations to uninterrupted runs. `route_capture.py` writes a route as a
  four-port DTM and runs the capture, import and comparison loop unattended; a
  regenerated Fox recording and a new Fox route (30 idle ticks inserted, dying at
  tick 754 as predicted) both match Dolphin through their terminal tick.
  The route server is quiet (observation emitters run but nothing is formatted)
  and takes batched branches: on an 8-core host, 1,500 one-tick to 45
  six-hundred-tick branches per second per worker, and up to 264,000 ticks/s
  with 16 workers ([native README](native/README.md#replay-and-search-api)).
- **Mismatch pairings (native):** any registered fighter on any registered course
  (`setup_for(character, course)`); the smoke runs with `--course` as a native-only
  what-if from the fighter's own start state.
- **Native moveset smoke** (`.claude/skills/fighter-eager-port/scripts/smoke.py`):
  drives every special, attack, aerial, shield option and fall from each fighter's
  qualified start state on the route transport. It runs without a reference, so it surfaces unsupported paths and host
  faults in moves no recording reaches; it is not parity evidence.
- **Worklists:** ratchet floors, the frontier worklist, module scope and state
  reachability dispositions. Retained calibrated-seed comparisons run on the shared
  course path.

Phase checkpoints ([phase 3](native/phase3-checkpoint.json),
[phase 4](native/phase4-checkpoint.json), [phase 5](native/phase5-checkpoint.json))
preserve the bounded acceptance evidence of the foundation work.

## Roadmap

### Route-search runner

Routes, the raw transport, generated DTMs, quiet fork snapshots with batched
branches, a throughput measurement and native mismatch pairings are in place
([current state](#current-state)).

1. **Mismatch captures.** The `dtm-gameplay-v6` runner (v5 plus the Force Stage
   code, `041B659C 386000XX`, taking the stage from a v3 request) and
   `route_capture.py calibrate` capture a pairing's first neutral run, which fixes
   its seed and first gameplay record. Bowser and Fox on Pichu's course and Pichu
   on Luigi's match their 240-tick calibrations; the last surfaced and closed
   Pichu's knockback hooks. Pichu and Mario on Fox's course also match through
   tick 240 (`pichu-on-fox-nav-cal-01`, `mario-on-fox-nav-cal-01`), providing
   captured starts for the wall-guidance experiments. These neutral calibrations
   do not qualify their searched routes.
   Calibrate further pairings as routes need them. A
   native smoke of every fighter on every course reported: host undefined
   behaviour in `ftCo_Pass.c:45` (Game & Watch dropping through platforms, a `bool`
   holding 20) and `ftpurinspecialn.c:571` (Jigglypuff's Rollout reading past an
   object); bottom-death transitions on Pichu's course; Sheik's target damage
   observation on Luigi's course; Peach's retiring item effects and failure
   cleanup; Yoshi's and Link's unsupported motion graph IDs. The pending-effect
   retirement guard has since been corrected from exact Mario/Fox search
   failures: supported items use original queue cancellation without dispatching
   effects or consuming RNG. The remaining smoke paths were not rechecked in
   that correction; `test_item_effects.py` retains its three native reproducers.
2. **Throughput follow-ups.** Compare against Dolphin on the same corpus for the
   break-even per branch; name the build and package set in snapshot replies. If
   fork cost dominates short branches, an in-process reset and snapshot (covering
   scheduler and object lists, controller pipeline, fighter, stage, items, RNG and
   allocators) is the follow-up.
3. **Search.** Fox on Fox's course is the pilot. Inputs follow TAS rules: any
   controller state on any tick. Worker count is a parameter of every driver.
   - *Trimming* (`trim.py`): a local search that drops and shifts inputs of a
     completing route on fork-snapshot branches; the last pass of any search.
   - *State features*: the server's state reply names the broken targets, motion,
     jumps, facing, own items and a gameplay-state hash, so equal states merge
     and states can be binned.
   - *Kept snapshots*: parked server processes reached by socket, so a search
     returns to any archived state.
   - *Archive search* (`search.py`): bins keyed by broken targets and coarse
     fighter state hold the earliest state reaching them. Picks spread evenly over
     the count of broken targets and lean toward an early tick plus the travel
     time to the nearest unbroken target; random macros branch from the picked
     bin. A bin ahead of the best route's nearby states splices the best route's
     remaining inputs, which carries an improvement partway through to
     completion, and each new best is trimmed. The score is completion time alone.

   From Fox's recorded 11.18, trimming alone reaches 9.67, and a series of
   search runs (about an hour on 15 workers, while the driver was developed)
   reaches 7.45; every captured step (9.67, 8.46, 7.45)
   matches Dolphin through completion and is registered
   (`fox-fox11-18-trim-01`, `-search-01`, `-search-02`). One uninterrupted run
   from 11.18 with fixed settings (15 workers, seed 11, temperature 60) reaches
   7.53 in 18 minutes and nothing more in the remaining 42; it matches Dolphin
   (`fox-fox11-18-clean-01`). Techniques (`techniques.py`: hops, wavedashes,
   wavelands, fast fall, shield drop, timed from each fighter's own state and
   checked for every registered fighter) as search moves and trim edits, with
   route-order arms (`portfolio.py`), reach 7.31, which matches Dolphin
   (`fox-fox11-18-tech-01`). Arms with other openings reach six or seven targets
   but have not completed a route yet. From scratch (`fox-on-fox-cal-01`, a
   neutral calibration as the only start, no route), 20 minutes with the order
   of the best route required reach five targets. Guidance by paths around the
   walls (`geometry.py`), a travel speed estimated from search's own progress and
   strikes near a target let a target 3 or a target 6 opening (the top of the
   course) break its target from scratch. The ordered route still stalls at five:
   from the human route's own state in the pit, search climbs to target 4 in about
   390 ticks where the human takes 137, by specials rather than wall jumps; it
   finds wall jumps (and air dodges) but does not chain them. State-triggered
   moves (route programs: a waveland air dodge near the floor, an action at a
   jump's apex, a wall jump on contact, a technique on landing, timed by the
   server from the fighter's state) cut that climb to about 245 ticks, and with
   the ceiling as a measure rather than a bound, 20 minutes from the neutral
   start alone complete all ten targets in 12.41; the route matches Dolphin
   (`fox-scratch-01`). Fox's course has
   damaging hazard boxes (`grTFox_80220E5C`, collision joint 1); a native
   hazard hit, its knockback and the bottom death after it match Dolphin
   (`fox-fox11-18-hazard-01`), so search may use hazard boosts. Search runs into native
   gaps the regression cases never covered (Fox's forward smash asked for the
   absent angled animation and stopped), so a native record is a prediction
   until its capture matches; the best route is captured as it improves. Open:
   longer portfolio rounds, more characters and courses, character-specific
   moves, projectile credit before a target breaks, and the cost of restoring
   evicted bins.

   *Navigation puzzles* (`puzzles.py`) measure movement apart from whole
   routes, since the stalls above are movement failures (the guide prices a
   climb above a jump's reach as nearly free, so guided picks crowd the foot of
   a wall; a bin keeps its earliest arrival, often falling away from the wall,
   over a later state poised to jump off it) and a whole-route run takes an
   hour to show one of them. A puzzle is an origin, a prefix of inputs and one
   target to break, scored by the ticks from the prefix to the break and the
   time to find it. Fox's suite (`puzzles/fox.json`) cuts the 11.18 recording
   at each break, with the human's tick count as the bar (the recording gives
   the start state and the bar, never inputs), and adds each target from the
   `fox-on-fox-cal-01` start. Two search changes are measured on it:
   `--key-velocity` (heading, rise or fall and the spent wall jump in the bin
   key) and `--learn-guide` (a real-time heuristic update that raises the guide
   where expansion makes no headway, and region pick weights scaled by their
   yield). `heatmap.py` draws an archive dump over the course.

   The opt-in `--wall-aware-guide` corrects blocked-grid queries using visible
   connections to free cells and prevents through-wall target seeds. A two-seed,
   six-pairing ablation remains mixed; Fox/Fox's alcove is still unsolved under
   its short budgets. The clean-start Mario/Fox example chains jumps, a wall
   jump and an upward air dodge into the alcove, then hits with back air; it
   matches Dolphin through tick 708 (`mario-fox-wall-guide-entry-01`). A Pichu/Fox
   entry using up special matches through tick 659 (`pichu-fox-wall-guide-entry-01`).
   These bounded first-target cases and neutral calibrations are regression
   evidence, not full-course completions. See [navigation experiments](navigation-search.md)
   for all controls, remote-attack distinctions and remaining movement-resource
   work. No course coordinates or character-specific timings were added to search.

   First round (15 workers, seed 11, two minutes per recorded puzzle, three per
   scratch puzzle; ticks from the prefix to the first break, with the seconds
   to find it where it took more than a few):

   | puzzle (human ticks) | base | learn | velocity | both |
   |---|---|---|---|---|
   | after00 target 2 (118) | 161 | 172 | 169 | 143 |
   | after01 target 1 (23) | 26 | 26 | 26 | 26 |
   | after02 target 5 (22) | 32 | 36 | 51 | 36 |
   | after03 target 4, the pit (154) | 214 @45 s | 148 @100 s | none | 157 @100 s |
   | after04 target 3 (125) | 51 | 51 | 54 | 54 |
   | after05 target 6, the alcove (142) | none | none | none | none |
   | after06 target 7 (49) | 75 | 63 | 120 | 67 |
   | after07 target 8 (23) | 28 | 23 | 22 | 23 |
   | after08 target 9 (24) | 35 | 35 | 35 | 35 |
   | after09 target 0 (115) | 152 | 107 | 106 | 138 |
   | scratch targets solved of ten | 9 | 7 | 7 | 6 |

   The learned guide finds shorter breaks on the long puzzles (the pit under
   the human's count, target 0 and target 7) but reaches its first solve later,
   and the velocity key costs more than it gives (the archive grows by half and
   first solves come later or not at all), so neither flag is a default. Neither
   touches the two failures. Target 6 sits in an alcove open only from below
   (pillars at x 35 to 45 and 75 to 85, ceiling at y 130, a pass-through
   platform at y 105, the target at y 120): the human runs the floor at y 10,
   full hops at x 13 and double jumps at x 44 to land on the platform. The
   search reaches the air under the alcove only by Fire Fox, which ends in a
   helpless fall, and with a few thousand picks spread over more than ten
   thousand bins it expands the cells on the human's approach at most twice
   each. The lesson is that a target behind a
   precise jump is a problem of concentration, not of pricing: the guide prices
   the alcove correctly, but a random macro from a cell on the approach finds
   the jump with a probability too small for the picks that cell gets. That
   argues for the round-two items: state-triggered compound options (a double
   jump at a chosen position, a drift held until a height) so one macro covers
   the whole approach, and a probed navigation graph whose edges are such
   options, so that the guide prices reachability rather than distance. Scratch
   target 6 fails the same way from the neutral start, and in a 20-minute
   whole-route run from that start (seed 11, no order) the defaults reach eight
   targets with 6 among the two left, the learned guide six; neither completes,
   where the 12.41 run did, so whole-route outcomes vary by seed more than by
   either flag.

   Navigation follow-up (2026-10-13): the program fitter reserved conditional
   waits' maximum durations against a 48-tick budget and removed their follow-up
   actions before execution. Bounded server programs now account for actual
   elapsed ticks and stop on an unmet prerequisite. Experimental
   `--movement-options` adds sustained jump chains and local parameter refinement.
   The first recorded-prefix alcove run solved in 174 ticks after 12.1 seconds of
   search; another seed failed from both that prefix and the clean start within
   two minutes. This is not yet reliable alcove discovery. The
   [navigation document](navigation-search.md) tracks experiments, validation,
   and the remaining entrance-goal and arrival-state work.
   The 174-tick continuation matches Dolphin through tick 616 on optimized and
   sanitized builds; bounded case `fox-fox-nav-alcove-01` has floor 616.

   Grounded exploration follow-up (2026-10-13): experimental surface-balanced
   launch retention, persistent local refinement and dash/landing/waveland
   proposals discovered a clean-start Fox alcove break at scene tick 523,
   without Fire Fox. The single capture matches through that interval on both
   builds; `fox-fox-launch-pool-alcove-01` has floor 523. Fox solves one of two
   seeds with the combined switches versus zero of two in the controls; other
   pairings give mixed discovery/route-quality results. Keep the switches
   experimental. Search also exposed grounded death on moving Pichu-course
   floors: admit the original positional death transition without requiring
   airborne state. Native reproducers and all 43 registered cases pass on both
   builds. The [experiment](navigation-search.md#grounded-launch-allocation-and-travel-experiment-2026-10-13)
   preserves the ablation, repaired transfer runs and remaining allocation work.

   Isolation/refinement follow-up (2026-10-13): 32 native-only trials isolate
   ground travel, launch pooling, persistent elites and three additional leased
   refinements. Launch+ground alone finds Fox's jump/aerial-jump/air-dodge alcove
   entry (break 493); the leased arm finds break 456. Each solves one of two
   seeds, and Mario does not improve reliably; keep the switches experimental.
   A separate grounded-window prototype validates each replacement by replaying
   its preserved suffix, then cold-replaying the edited route. Three composed
   edits shorten the saved Mario first-target interval from 708 to 523 ticks;
   a Fox interval shortens 523 to 496. No new capture: these are native
   predictions. All 20 successful search routes and the shortcut outputs match
   optimized/sanitized builds, with no native stops. See the
   [experiment](navigation-search.md#ground-travel-isolation-refinement-budgets-and-shortcut-windows-2026-10-13)
   for limits and the proposed future segment-reuse integration.

   Automatic-refinement follow-up (2026-10-13): search, puzzles and portfolio
   now optionally run grounded-window refinement after discovery, preserving
   raw routes and protected prefixes and separating discovery/refinement work.
   Sixteen paired native trials reproduce the old discovery controls exactly;
   the discovered Fox alcove route shortens 456 to 416 ticks. A separate
   surface-diverse lease-admission policy enforces its quotas but does not
   improve discovery in this two-seed sample, so it remains opt-in. The
   [pipeline experiment](navigation-search.md#automatic-window-refinement-and-surface-admission-2026-10-13)
   records the bounded whole-course pilot and the larger-budget evaluation plan.
   Ten-minute, one-seed whole-course pilots reach eight targets with Fox and
   three with Mario; neither completes or reaches its ten-million-branch-tick
   cap. Both partial frontiers match optimized/sanitized cold replay, with no
   native stops. Larger archive throughput and discovery remain open work.
   No new Dolphin capture or change to native acceptance criteria.

   Pruning (2026-10-14): every navigation switch above was measured on one
   protocol (four spawn puzzles, target 6 first, eight seeds, two million branch
   ticks; replication on eight more seeds for the finalists). Movement options,
   the launch pool and the approach pool are each necessary for any clean-start
   Fox alcove entry, and the learned guide correction on top of them makes it
   reliable (12 of 16 seeds against 3 of 16); those four are now the search's
   defaults with `--no-*` ablation switches. The velocity key, wall-aware guide,
   ground options, persistent elites, leased and diverse refinements, checkpoints
   retention and the composable grammar measured no gain and were removed; the
   dated entries above record what they were. Mario on Fox's course stayed
   unsolved by everything at two million branch ticks (at most 4 of 16); the
   [budget sweep](navigation-search.md#mariofox-budget-sweep-2026-10-17)
   (2026-10-17) solves it on 7 of 8 seeds at ten million and 8 of 8 at fifty,
   under both the default and `--no-learn-guide` arms, so it was a budget
   artefact rather than a missing mechanism.
   Driver selection memoises each cell's guide estimate, since recomputing it
   for every live cell each round took a third of the driver's wall time. The
   [pruning benchmark](navigation-search.md#pruning-benchmark-2026-10-14) has
   the full table.

   Simulation wrapper (2026-10-14): `native/sim.py` gives the probed navigation
   graph and a future goal-conditioned controller one interface over the route
   server: a world per origin, parked start snapshots that episodes fork from,
   tick-level actions (90, held for k ticks) and movement-option programs, and a
   fixed-order fighter-neutral observation (state, goal offset and guide
   distance, rays against the collision lines, attributes measured by probing
   the engine). Throughput is Python-bound at about 3,500 observed decisions per
   second on 15 processes; a batched native step is the next lever. The first
   graph probe shows Fox's spawn exit needs search-grade allocation per edge,
   not a fixed option grid, so `native/graph.py` builds the graph with the
   search itself (`Search(floors=...)`: every other floor a goal, the first
   landing on each recorded with its pads). Fox's full floor graph: 18 of 18
   floors, 237 cold-verified edges, 36 million branch ticks in 16 minutes. The
   batched simulation step (`'T'` binary state reply, pipelined `SimBatch`)
   gives about 12,700 observed-off and 6,500 observed-on decisions per second
   on 15 processes. Using the graph to price targets or to seed the archive
   does not help the search on Fox's course, where the pruned search already
   solves all ten recorded puzzles and completes the course from spawn in
   minutes (22.03 s and 39.08 s on two seeds); graph routes are evidence for
   imitation. Mario on Fox's course, the pairing the target search could not
   crack, completes from spawn on both seeds tried (41.36 s and 36.72 s, in
   five and three minutes of search).
   Refinement of those routes with the existing tools (trim with techniques,
   shortcut passes, seeded search): Fox 22.03 to 15.28 s in about an hour,
   Mario 36.72 to 26.21 s in 70 minutes with one seeded search; trimming
   dominates the wall clock on long routes (16 and 47 minutes) and the
   shortcut passes accepted nothing on trimmed routes. Both refined routes
   match Dolphin through completion (2026-10-17): `fox-fox-whole-refined-01`
   has floor 1042 and `mario-mario-on-fox-whole-refined-01` floor 1698. The
   unrefined routes stay native predictions. Movies and per-target
   timelines are under `local/search/whole/dtm/`. See
   [navigation experiments](navigation-search.md#next-work-and-acceptance).

   Share immutable assets only after a write audit (Young Link's initialization
   writes through archive-backed attributes).
4. **RNG outcomes.** One canonical clock per pairing. Where a route wants an
   outcome its RNG does not give (a Luigi misfire), either a registered gecko code
   forces it in capture with a matching native override, or a viability search
   finds inputs, delays or a clock that reach it. A native override without a
   matching capture-side code is search guidance only, never evidence.

Deferred: forced-character capture for the wireframes (until they are ported), GPU,
reinforcement learning, distributed search and a numerical speedup target.

### Background: coverage as needed

These stay open and are worked when a divergence implicates them; none gates runner
or search work.

- **Moveset recordings.** Targeted DTMs for each fighter's
  [recording checklist](fighters.md#recording-checklist) remain useful: one full
  course clear plus recordings that deliberately use each move family give the
  frontier the whole moveset to drive.
- **Bit-field union audit.** Find every union that pairs an integer with bit-field
  views where the integer comes from source constants, archive data or another
  type's bytes, and list each in `build_host_headers.HEADERS`.
- **Capture request provenance.** Audit that every capture request pins its inputs
  by hash, so refactors cannot invalidate stored requests.
- **Numeric debt.** Extend the per-site contraction record to sites the trace cannot
  discriminate (base pointers are untracked); add bit oracles for `PSMTXConcat`/`PSMTXMultVec`
  (the skeleton diagnostic records their outputs for any joint); replace the remaining SDK
  C alternatives (`PSMTXRotAxisRad`, `PSVECCrossProduct`, `PSVECDotProduct`) with emulations
  of their paired-single originals; model `PSVECMag`. The allowlist only shrinks.
- **Element-triggered states.** Dispose element-triggered common states (Bury,
  DamageSong/Sleep, DamageBind, DamageIce and similar) per fighter only after
  auditing its attacks, articles and course ([fighter reference](fighters.md)).

Full per-fighter acceptance is: every state its recordings reach matches, every
state in its table has a disposition, and its floors are in the gate. A finite
corpus does not prove every trajectory; report unobserved branches and numeric
limits explicitly.

## Contracts

### Recording and validation artifacts

| Artifact | Required meaning |
|---|---|
| Boot movie | `marth_boot.dtm` (or the held-A `sheik_boot.dtm`) hash and its menu-release prefix length; clock-profile hashes; observed character/course setup evidence separate from predictions |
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

### Coverage contract

Implementation status (missing, partial, implemented, justified exclusion) and
evidence (unobserved, native-only, Dolphin-observed, matched for named cases,
divergent) are recorded separately. Compiled code is not validated code, and
observed actions are not complete branch coverage. Do not infer completeness from a
percentage of functions or linked symbols. State reachability dispositions cite
source entry points, or record a dated user scope decision, and any reference that
reaches a disposed state fails the run.
