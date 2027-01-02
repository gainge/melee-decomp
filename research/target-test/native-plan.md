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
fighter matches its ratchet floors ([current state](#current-state)). Further evidence comes from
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
  Force Stage gecko code on the generated force-character boot; the native takes the
  pairing as its setup. `GrTSk.dat` (reachable only by forcing) is out of scope;
  Male Wireframe, Female Wireframe and Giga Bowser require an explicit normal
  course. [Bonus fighter model and evidence](native/bonus-fighters.md).
- **RNG outcomes.** Each pairing uses one canonical clock. An outcome a route needs
  may be forced by a registered gecko code in capture with a matching native
  override, or reached by searching inputs, delays or clock. A native override with
  no capture-side equivalent is search guidance, never evidence. The registered codes
  are [steered RNG](#steered-rng), on by default for the fighters that have one. Their
  times count with every other time of the pairing and are labelled.
- **Invincibility Bypass Glitch (IBG).** A pairing may be captured and searched with
  the IBG gecko code `0416B074 38600000` on for the whole run, selected at cold boot
  and carried by the route's origin. Standard play stays the default. The code is
  admitted as evidence on its own terms: how the glitch is reached on a console is
  outside the project's needs. Rule-changing codes other than
  this and the next need their own decision. See [Optional IBG](#optional-invincibility-bypass-glitch-ibg).
- **The C-stick.** Single-player modes zero it. A pairing may be captured and searched with the
  code `0416B480 60000000`, which lets it through, chosen and carried as IBG is
  (admitted on 2027-01-01 at the user's request). Captures and calibrations have it off unless asked for. An
  [unattended search](course-loop.md#an-unattended-search) has it on where the fighter is on another's course and off on its own
  (the user's choice, 2027-01-02). See [Optional C-stick](#optional-c-stick).
- **Dependency boundary:** retain auxiliary computations only when they affect
  supported gameplay state, timing or shared RNG, implementing only the behavior
  required by supported fighter and physics paths. Engine dependencies must not
  expand the scope; excluded features must not become milestones or acceptance
  criteria.

Scope was authorized 2026-09-27 and refined 2026-10-01 (HUD), 2026-10-10 (taunts,
d-pad input, single-run boundary, course flippers), 2026-10-11 (Zelda/Sheik
transformation), 2026-10-12 (mismatch pairings, RNG outcomes, validation as
needed), 2026-11-26 (gecko-forced IBG) and 2026-12-21 (steered RNG).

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
| Dynamics chains (capes, dresses, hair, tails) | Original code where a hurt capsule or another gameplay reader rides on the chain; otherwise [skipped](native/README.md#work-left-out), and a read of it stops the run | Most are only drawn, but course flippers strike Fox's tail |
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
and run on Zelda's course. The three bonus fighters use Mario's course for their tours
and target-break regressions. The floors in
[`ratchet-floors.json`](native/coverage/ratchet-floors.json) are authoritative. Each
case is a generated-boot capture matched bit for bit through its whole interval, and
the set is shaped so each kind of risk has its own short case rather than every
fighter needing a full clear:

| Cases | What they cover |
|---|---|
| A moveset tour per fighter (`tour.py`), own course or Mario for bonus fighters | Each move family near the spawn; several end in a KO, the failure outcome |
| A three-target break per fighter (search frontier), same course as the tour | The fighter's own attacks and projectiles breaking targets, and the course near the spawn |
| Fox on each element course (mismatch pairings) | A hazard hit (Fox, Ganondorf, Jigglypuff), a flipper launch (Luigi, Bowser, Marth, Roy, Young Link), the custom collision dynamics (Falco, Mewtwo) |
| Searched full clears (Fox; Mario, Ganondorf and Pichu on others' courses) | Completion and its displayed time, shared by every fighter |
| Bonus-fighter KOs and Giga Bowser's element cases; IBG cases (Giga Bowser's flipper, Fox's burner) | The failure outcome for bonus fighters, and the IBG origin through a launch and stage-surface damage |

Completion and timing are shared code, so further full clears are search output
(times), not validation. How to find the moves no case reaches yet is in the
[fighter reference](fighters.md#moves-beyond-the-floors).

Foundation in place:

- **Evidence pipeline:** generated cold-boot DTMs, headless Dolphin capture on the
  host (`dtm-gameplay-linux-v4`), streaming first-divergence comparison, and native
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
  (`RouteServer`) branch from any tick boundary; for every qualified origin, branches
  resumed at five points on recorded and altered routes print byte-identical
  observations to uninterrupted runs. `route_capture.py` writes a route as a
  four-port DTM and runs the capture, import and comparison loop unattended; a
  regenerated Fox recording and a new Fox route (30 idle ticks inserted, dying at
  tick 754 as predicted) both match Dolphin through their terminal tick.
  The route server is quiet (observation emitters run but nothing is formatted)
  and takes batched branches: on an 8-core WSL2 host in 2026-10, 1,500 one-tick to 45
  six-hundred-tick branches per second per worker, and up to 264,000 ticks/s
  with 16 workers ([measurements](archive/windows-wsl.md#measurements-on-the-wsl-host);
  [route API](native/README.md#replay-and-search-api)).
- **Mismatch pairings (native):** any registered fighter on any registered course
  (`setup_for(character, course)`); the smoke runs with `--course` as a native-only
  what-if from the fighter's own start state.
- **Native moveset smoke** (`.claude/skills/fighter-eager-port/scripts/smoke.py`):
  drives every special, attack, aerial, shield option and fall from each fighter's
  qualified start state on the route transport. It runs without a reference, so it surfaces unsupported paths and host
  faults in moves no recording reaches; it is not parity evidence.
- **Worklists:** ratchet floors, the frontier worklist, module scope and state
  reachability dispositions.
- **Route discovery and use:** the unattended [course loop](course-loop.md) finds and
  refines routes; agents run it directly, and it can also be launched from the
  [search dashboard](search-dashboard.md). Its routes are captured and matched in Dolphin and registered in the
  [run viewer](run-viewer.md), which also prepares verified
  [Lua exports](lua-exports.md) and converts the user's DTMs. Results by pairing are in
  [route search](navigation-search.md) and the
  [evidence log](experiments/navigation-history.md).

Phase checkpoints ([phase 3](native/phase3-checkpoint.json),
[phase 4](native/phase4-checkpoint.json), [phase 5](native/phase5-checkpoint.json))
preserve the bounded acceptance evidence of the foundation work.

## Roadmap

### Route-search runner

Routes, the raw transport, generated DTMs, quiet fork snapshots with batched
branches, a throughput measurement and native mismatch pairings are in place
([current state](#current-state)).

1. **Mismatch captures.** The Force Stage code (`041B659C 386000XX`, taken from the
   request) on top of the generated boot, and `route_capture.py calibrate`, capture a
   pairing's first neutral run, which fixes its seed and first gameplay record. Bowser and Fox on Pichu's course and Pichu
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
   that correction. Its three native reproducers were Windows-host fixtures and
   were retired with that evidence on 2026-11-07.
2. **Throughput follow-ups.** Compare against Dolphin on the same corpus for the
   break-even per branch; name the build and package set in snapshot replies. If
   fork cost dominates short branches, an in-process reset and snapshot (covering
   scheduler and object lists, controller pipeline, fighter, stage, items, RNG and
   allocators) is the follow-up.
3. **Search.** Fox on Fox's course was the pilot; inputs follow TAS rules (any
   controller state on any tick) and worker count is a parameter of every driver.
   Current state, mechanism verdicts and next work are in
   [navigation search](navigation-search.md); the dated chronicle of how it got here
   is in the [evidence log](experiments/navigation-history.md#appendix-route-search-roadmap-chronicle-from-the-native-plan-as-of-2026-10-18).
   - *Archive search* (`search.py`): bins keyed by broken targets, coarse position,
     fighter state and movement category hold the earliest state reaching each, with a
     kept fork snapshot. Rounds pick a bin (guided by path distance around walls,
     flood, novel) and branch macros and state-triggered movement programs from it.
     Defaults: movement options, launch pool, approach pool and the learned guide.
   - *Refinement*: `trim.py` (drop and shift inputs of a completing route),
     `shortcuts.py` (grounded-window replacement), `reorder.py` (target-order
     segment puzzles). Refinement is the wall-clock cost on long routes.
   - *Measurement*: `puzzles.py` isolates movement from whole routes; the frozen
     four-puzzle benchmark is 8/8 on every seed at ten million branch ticks.
   - *Results*: from-spawn completions are captured and match Dolphin through
     completion for Fox (15.28 s refined), Mario on Fox's course, eight
     Ganondorf/Marth-course pairings and six stress pairings (Yoshi, Falco and
     Young Link courses). Fox's hand-seeded route reached 7.31 s
     (`fox-fox11-18-tech-01`); from-scratch discovery is 22-47 s before
     refinement. Hazard boosts are real (`fox-fox11-18-hazard-01`).
   - *Open*: Jigglypuff and Link leaving Young Link's tube, moving-stage pricing,
     a non-saturated whole-course benchmark, and route quality.

   Share immutable assets only after a write audit (Young Link's initialization
   writes through archive-backed attributes).
4. **RNG outcomes.** One canonical clock per pairing. Where a route wants an
   outcome its RNG does not give (a Luigi misfire), either a registered gecko code
   forces it in capture with a matching native override, or a viability search
   finds inputs, delays or a clock that reach it. A native override without a
   matching capture-side code is search guidance only, never evidence.

GPU, reinforcement learning, distributed search and a numerical speedup target remain deferred.

### Optional C-stick

**Implemented and capture-validated 2027-01-01.** The write takes out the jump at `0x8016B480` from `return true` over `return false` in `gm_IsCurrently1PMode_inline`, which is then never true. Six places call that copy of the rule;
`Fighter_procInput`, which zeroes a human's C-stick by it, is the only one of the game played (the others are the camera and the menus). `route_capture.py calibrate ... --cstick`, with or without `--ibg`; the origin carries it
(`cstick`), as an export's codes do.

What it is worth: an attack or a throw with no press of A. The game refuses an item out of the air to a press of A, or Z, within 40 ticks of the last (`ftCo_800D705C`, `x1C` of `PlCo.dat`), so by the C-stick
[Peach](peach.md#catching-and-picking-up) takes one back sooner, and her main stick is free for a drift or a fast fall. On the last tick of a hit's freeze the C-stick is the nudge (ASDI) and the main stick the launch's angle (DI).

Evidence: 870 ticks of throws, smashes, aerials, a boost throw and a catch 33 ticks after an attack (`diag-peach-cstick-01`), and a Bob-omb's hit with the two sticks opposed (`diag-peach-cstick-asdi-01`), both matched in Dolphin and held by ratchet floors.

### Optional Invincibility Bypass Glitch (IBG)

**Implemented and capture-validated 2026-11-26.** Select IBG once, at cold boot, for the fighter/course pairing being searched. Standard play stays the default. Routes that need the gecko code are acceptable evidence for isolated Target Test runs. The console setup for the glitch is convoluted and outside this project's needs, so the code is the mode's definition ([Scope](#scope)). The captured origin carries this choice through discovery, refinement, replay and capture. Each mode has its own starting state because the code list affects the boot RNG. [Route and origin](native/route.py)

#### What the Gecko code changes

On GALE01 1.02 the write `0416B074 38600000` replaces `li r3,1` with `li r3,0` at `0x8016B074` (original DOL file offset `0x167C54`). This is the sole true return in `gm_8016B014`. The rule normally checks `x4_2`, a second game-mode flag and player states in slots 1–5. The patch makes that return false too. Its only gameplay caller in the decomp is the common damage reaction `ftCo_8008DCE0`. [Symbol map](../../config/GALE01/symbols.txt#L8596) · [Match rule](../../src/melee/gm/gmvs.c#L152) · [Damage reaction](../../src/melee/ft/kinds/ftCommon/ftCo_Damage.c#L407)

On a qualifying hit the original reaction sets `x2221_b0`, clears `x1990`, sets whole-fighter hit status `x198C` to 2 (intangible), and sets `x2221_b1`. The next motion change that clears this protection calls `ftColl_8007B760` with `p_ftCommonData->x134`, **90** in the local `PlCo.dat`. The fighter's animation process counts that timer down. IBG skips the initial grant and therefore the follow-on timer from that grant. Hitlag, knockback, other sources of intangibility and each hazard's rules for hitting again still run through the original code. [Grant and timer](../../src/melee/ft/ftcoll.c#L2785) · [Motion change](../../src/melee/ft/fighter.c#L1009) · [Countdown](../../src/melee/ft/fighter.c#L1466) · [Item hit check](../../src/melee/ft/ftcoll.c#L1996)

Damaging stage surfaces such as Fox's burners have a second constraint. The stage collision pass checks combined hit status, then the surface handler requires `bury_timer_1 == 0` and reloads it from `PlCo.dat` offset `0x5DC` (30). A burner route and a flipper route can therefore have different intervals between boosts with IBG enabled. The flipper timings below belong to that movie. [Stage collision pass](../../src/melee/ft/ftcoll.c#L2946) · [Surface damage and cooldown](../../src/melee/ft/kinds/ftCommon/ftCo_Bury.c#L167)

#### Dolphin spike, 2026-11-26

Two diagnostic cold boots replayed the existing 198-tick `giga-bowser-bowser-element-01` DTM. Both used the same movie, pairing codes and clock, and consumed identical port-1 samples on every scene tick. Reading the instruction at gameplay start returned `38600001` for standard and `38600000` for IBG. Original route and movie: `local/routes/giga-bowser-bowser-element-01/` · Local probe and per-tick results: `local/ibg-spike/2026-11-26/`

| Observation | Standard | IBG |
|---|---|---|
| RNG before course setup | `0x5AF86E3F` | `0x5B023A36` |
| First flipper hit, tick 124 | 1%, 3 frames of hitlag, `x198C = 2`, both flags set | 1%, 3 frames of hitlag, `x198C = 0`, both flags clear |
| Later hits through tick 198 | Stayed at 1% | 2% at 131, 3% at 145, 4% at 159 |
| Tick 149 | `x1990 = 90` on leaving the damage motion | `x1990 = 0` |

Position first differed at tick 132. Each native comparison uses its own mode's captured seed and controller history.

The seeds differ under the same movie and clock, and the RNG differs from tick 1. The likely cause is the code handler's cost shifting boot timing, which is unverified. Two cold boots must reproduce the seed before accepting an IBG calibration. Raw pad bytes 23 and 35 are the tail padding of the second and third 12-byte `PADStatus` entries. The game copies whole entries into the queue and consumes only the named fields through byte 10. The native controller decoder reads those same fields. [SDK layout](../../libs/dolphin/include/dolphin/pad.h#L62) · [Controller consumer](../../src/sysdolphin/baselib/controller.c#L346) · [Native controller](native/controller_raw.c#L84)

#### Native validation

The Giga Bowser flipper cases reproduce the table above through all 198 ticks in the optimized and sanitized builds. The standard capture also reproduces the older runner's observations. A refined IBG route changed 103 input samples, retained all four hits in fork and arena replay, and matched its own Dolphin capture. Standard comparison: `local/routes/giga-bowser-bowser-standard-flipper-01/validation.json` · IBG comparison: `local/routes/giga-bowser-bowser-ibg-flipper-01/validation.json` · Refined route: `local/routes/giga-bowser-bowser-ibg-pared-01/validation.json`

Fox's burner route covers stage-surface damage. At tick 486 Fox took 10% and entered nine frames of hitlag with both damage-protection flags clear. The capture matched through the stock loss at tick 541. The flipper pair and burner case have regression floors. These cases establish hazard behavior. The speed benefit for whole-course routes remains unmeasured. Burner comparison: `local/routes/fox-fox-ibg-burner-01/validation.json` · [Floors](native/coverage/ratchet-floors.json) · [Calibration and use](native/dtm-validation.md#calibrations-and-mismatch-pairings)

A from-scratch search on Fox's IBG calibration broke target slot 1 at tick 166. A separate Dolphin boot consumed the route's inputs and matched every observed tick. Discovery route comparison: `local/routes/fox-fox-ibg-discovery-slot1-01/validation.json`

#### Mode ownership

The origin defines the rules for one run. Standard requests retain their existing representation. IBG requests and qualified origins carry `ibg: true`. Capture derives the exact Gecko list for the pairing, verifies the executed list and checks the live instruction. A mismatch adds Force Stage and can also select IBG. Each calibration has its own case ID and uses the pairing's canonical clock. [Code selection](native/dtm_intake.py) · [Case qualification](native/dtm_reference.py) · [Origin contract](native/validation_contracts.py)

The native executable consumes the mode before scene initialization. The successful return of the extracted `gm_8016B014` reads that startup choice. Forks and arena workers inherit it, which keeps mode selection out of the tick protocol. The same startup option applies during independent case validation. [Native extraction](native/build_skeleton.py#L1458) · [Session command](native/route.py) · [Case validation](native/dtm_native.py)

Discovery, refinement and capture submission take the route's origin through the usual `--case` interface. Resuming a search requires a matching origin for its measured results. IBG times are as valid as standard ones, so the viewer and reference reports compare both modes with one record per pairing and annotate IBG runs and glitch-set records. Lua route exports carry the pairing's codes into playback. [Search and resume](native/frame_course.py) · [Timing references](native/references.py) · [Capture submission](native/route_capture.py) · [Lua export](native/lua_export.py)

### Steered RNG

Some moves draw their outcome from the shared RNG: whether Green Missile misfires, how
high a needle leaves. A steered origin boots with its fighter's gecko code, which lets
an input pick the outcome, so a search can use the move for what it can do instead of
for what one seed gives. [`rng_steer.py`](native/rng_steer.py) is the registry: the codes, the
native patches and the inputs that ask for each outcome come from it.

| Fighter | Roll | Input, on the tick of the draw |
|---|---|---|
| Sheik | needle height, 9 | C-stick X 1 to 9, lowest to highest |
| Luigi | Green Missile, 2 | C-stick X 1 misfire, 2 none |
| Bowser, Giga Bowser | flame, 22 | C-stick X 1 to 11 slowest, 12 to 22 fastest, each from the shallowest angle to the steepest |
| Ice Climbers | Blizzard puff, 11 | C-stick X 1 to 11, lowest to highest; a puff every five ticks, each its own roll |
| Mr. Game & Watch | Chef, 3 to 5 | C-stick X *k*: the *k*-th arc not among the last two thrown |
| Peach | pull, 3 items | control stick X to the right of neutral: Bob-omb to 0.3, Mr. Saturn to 0.4, Beam Sword beyond |

**Peach's thrown items survive landing.** The game destroys a thrown item as it first lands one
time in four. A steered Peach origin carries a second code that makes the draw and passes over
that outcome, so a route holds without the code from any seed whose draws there come out
otherwise. The fourth throw of one item still ends it, which is no roll.

**A hit does not take what she holds.** The game knocks a light item out of a fighter's hand as many times in 60 as
the hit does damage: a Bob-omb's 25% takes it five times in twelve. A steered Peach origin carries a third code
that makes the draw and never drops, so a [bomb-boost](peach.md#bomb-boost) keeps the item she has begun to pull.

**A start keeps the rules it was captured with.** These two codes are rules (`rng_steer.RULES`): nothing asks for them. A rule
added moves the boot seed, so an origin takes its rules from its own capture, plays by them natively (`--rng-rules`) and
hands them to every capture and export made from it. Lookups of a pairing's start, and the search dashboard, take only a start with
every rule there now is; an older one is reached by its name, for the runs that came from it.

**The draw is still made.** A code hooks the instruction after the draw's call and
replaces the result, so every later draw is the one it would have been.

**The channel is C-stick X, 1 to 22 of 80, with Y at 0.** Target Test zeroes a human's
C-stick before the fighter reads it, and the camera reads only its Y. Twenty-two is
under the fighter's own C-stick deadzone (0.28), so steering stays invisible to the fighter with
the C-stick let through in 1P, and a C-stick attack or ASDI (0.7) steers nothing. Any
other value leaves the game's own roll. Peach keeps the control-stick code recordings are
already made with.

**What can be asked for.** Every outcome of a discrete roll. Of a continuous one, both
extremes, exactly, and an even spread between; each value is one the game can draw.

**Modes.** An origin carries `rng_codes`, as it carries `ibg`, and the two combine. A code
moves the boot seed, so a steered pairing has its own calibration, which boots twice.
Calibrations and dashboard searches are steered by default for a fighter with a code
(`rng_steer.default`); `--no-rng-codes` asks for the plain origin.

**Whether a seed exists.** The RNG has 32 bits of state, and a route that needs more luck than
that has probably no seed behind it. A misfire is 3 bits, a needle 3.2, one chosen item of Peach's 8 to
10. `pare.py` drops the steering a route does not need.

**An origin of a chosen seed** is how such a route is played without the codes. `route_capture.py calibrate --seed`
boots with [Set RNG Seed](lua-exports.md#rng-seed), and the case carries that seed with `seed_set`. The code
writes after the boundary where a boot's own seed is observed, so what shows that it took is the comparison: every tick's RNG
is held against a native run begun from the same seed. Such an origin belongs to the runs that need its seed. Lookups of a
pairing's start and the search dashboard pass it over, so no search begins from a seed picked for a route.

**Left out:** Shadow Ball's wobble (drawn again every 12 ticks of flight, while the fighter acts), Judge
(the hammers differ little in what they reach), and rolls that change nothing a target
sees (Megavitamin colours, turnip faces, Pikachu's Quick Attack sparks). Peach's forward
smash is a candidate not yet built.

**Evidence.** Fourteen captures ask for every outcome of every roll above and match Dolphin on every
tick, one of them with IBG; they are floors (`rng-*` in [the ratchet](native/coverage/ratchet-floors.json)).
How a search uses the codes: [course loop](course-loop.md#steered-rng).

### Background: coverage as needed

These stay open and are worked when a divergence implicates them; none gates runner
or search work.

- **Moveset recordings.** Targeted DTMs for each fighter's
  [moves beyond the floors](fighters.md#moves-beyond-the-floors) remain useful: one full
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
| Boot movie | Generated by `scripts/boot_movie.py` (hash-pinned as the request's boot recipe) with the gecko codes that select the character and course; observed character/course setup evidence separate from the request |
| Capture request | Four-port cold-boot DTM with its hash, the runtime identity, expected setup and endpoint (`btt.capture-request.v4`); pending replay validation |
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
