# Native Target Test simulator

A headless Linux x86-64 build of Break the Targets that runs the original engine
source (`src/`, `libs/`) against real game assets. Goals, scope and roadmap live in
the [native plan](../native-plan.md); this page describes the simulator itself: how
it is built and checked, how it is structured, and the replay/search entry point the
long-term runner grows from. Current parity per recording is in
[`coverage/ratchet-floors.json`](coverage/ratchet-floors.json).

## Build and gate

Run from the repository root with GCC and the repository `.venv`. Assets come from
the ignored `research/target-test/local/extracted/files`
([baseline](../baseline.md#asset-extraction-reproduction)); outputs go under `build/`.

```sh
.venv/bin/python -B research/target-test/native/gate.py --out-root build/<iteration> --jobs 8   # both builds, all tests
.venv/bin/python -B research/target-test/native/gate.py --quick                         # optimized build, core subset
.venv/bin/python -B research/target-test/native/gate.py --only fighter_structure numeric_audit
.venv/bin/python -B research/target-test/native/gate.py --build-dir build/<iteration>/native-gate   # reuse a build
.venv/bin/python -B research/target-test/native/gate.py --list
```

`gate.py` builds `<out-root>/native-gate` and `native-gate-sanitize` (ASan/UBSan)
from the current tree with `build_skeleton.py`, then runs every test on the
optimized build and the engine tests on the sanitized one. A test that compares
builds runs once, on the optimized build with the sanitized one as its comparison;
a test that starts no engine process, or only drives engine paths other sanitized
tests already run (the search heuristics), runs on the optimized build alone. Reports
go to `<out-root>/native-gate-runs/<timestamp>/`, the newest 20 kept. A full run
takes about a minute on the devbox; `gate.py --list` names every test
([iteration cost](divergence-loop.md#iteration-cost)).

### Caches

Everything a build or comparison derives from the tree is cached under ignored
`build/native-iteration-cache` ([`iteration_cache.py`](iteration_cache.py)), keyed
by content so a fresh out-root per iteration costs nothing it has already paid for:

- **Digests** (`digests.json`): a file's SHA-256 is memoized by size and
  modification time, the trust a build system places in a file. Set
  `BTT_NO_DIGEST_CACHE=1` to hash every file on every use, for an audit.
- **Contraction verdicts** (`contraction/`): `fma_contraction.prepare` keys each
  unit by its preprocessed text (build directory and checkout root replaced by
  tokens) plus the rule and evidence-list identity, and stores whether it is
  rewritten and the rewritten copy. A hit needs no libclang parse. Misses run in
  worker processes (`prepare_all`); libclang parses serialize badly in threads.
- **Objects** (`objects/`): each successful compile is stored by its command
  (build directory and checkout root normalized) and reused when every recorded
  input, depfile headers included, still has the same digest. Generated inputs
  are identified by their location-independent text. Object code is identical
  across build directories; only debug line-table strings name the directory.
- **Asset packages and decoded references** (`assets/`, `references/`), keyed by
  converter options and input identities. A reference's identity covers the decoder's import closure
  (`dtm_native.module_closure`), not every script in the tree.

Ledger keys are repository-relative for files inside the checkout, so build
reports, cache manifests and case artifacts survive moving the checkout.
Corrupt entries fail explicitly; use `--cache-root` or a fresh cache root to
rebuild without deleting evidence. Entries are never pruned automatically.

### Checkout filesystem

Keep the checkout, its `.venv` and `build/` on a native Linux filesystem. A
network or 9p mount (a WSL `/mnt/c` checkout) makes each file open or stat cost
milliseconds; hashing 2,300 sources takes 29 s there and 0.13 s on ext4.
`research/target-test/local` may be a plain directory or a symlink elsewhere, since
artifact paths are canonicalized (`dtm_intake.canonical`). Host setup is in
[devbox.md](../devbox.md).

The gate covers:

- **Full-reference floors** (`fighter_structure`): every qualified DTM case on both
  builds against [`ratchet-floors.json`](coverage/ratchet-floors.json); see the
  [divergence loop](divergence-loop.md#fix-and-revalidate).
- **DTM machinery** (`dtm_cases`, `iteration`, `validation_cases`): intake and
  mapping rejection, streaming, first-failure stop, caches and contracts.
- **Component probes** (`tick`, `integrated`, `course`, `scene`, `neutral`,
  `transition`, `fighter`, `skeleton`, `wait`): Pichu's scene startup, stage and
  target constructors, Wait and Fall on tracked data
  (`experiments/pichu-initialization.json` and the assets), plus deliberate
  corrupted-asset rejection.
- **Cast-wide offline checks** (`command_decode`, `attribute_layout`,
  `article_survey`, `host_headers`): every fighter archive's action scripts decode,
  its typed attribute floats are finite, registered fighters' articles convert, and
  host header overrides decode as on the GameCube.
- **Numerics** (`numeric_audit`): every compiled original function's fused
  multiply-adds, square roots and math calls against the original objects.
- **Search and tooling** (`route`, `arena`, the search tools, `run_view`,
  `stage_view`, `search_dashboard` and others): determinism and behavior of the
  route API, the searches and the viewers, mostly on the optimized build alone.

A passing gate is silent on behavior no reference reaches. Build reports record the
git revision plus `tree` (`build_identity.py`): whether the tree was dirty and a hash
of the uncommitted diff. `test_native.py` (scalar animation component from
`build.py`) is outside the gate. Committed `*-checkpoint.json` files are frozen
records; write reports under `build/`.

## Architecture

The native code is a thin host layer around unmodified engine source. Original
gameplay code runs as written; adaptations sit at pointer width, asset
representation, numerics and output sinks, and anything unsupported fails
explicitly.

### Setup, fighters and courses

[`definitions.py`](definitions.py) owns the registered fighter and course identities:
CSS selection, internal fighter kind, costume, course and controller port are
distinct values, and only registered pairings load. `build_setup.py` generates the
setup registry plus `fighter_tables.c` and `fighter_runtime.c`
([`native_fighter.h`](native_fighter.h)) from the registered fighters' rows of the
original `ftdata.c` tables: OnLoad, OnDeath, special-attribute callbacks, ground and
air special tables, item visibility, motion states, the effect bank and the article
table. Shared code dispatches by kind, never by fighter name, and a registered
kind whose original entry is not compiled traps at its first call.
[`runtime_backend.py`](runtime_backend.py) supplies the same immutable
startup/status/effect package recipes to `CourseSession` and DTM validation;
`BTTSET1` prefixes each startup payload with the five setup coordinates.

Course geometry, map trees, animation, spline references and collision bindings
are decoded by `prepare_stage.py` and adapted by `course.c`; stage behavior runs the
original `grt*.c` callbacks.

### Whole translation units

[`whole_units.py`](whole_units.py) lists the original files compiled whole: the
command interpreter (`ftaction.c`, `lbcommand.c`), map collision (`mplib.c`,
`mpcoll.c`), fighter collision, common and ground code (`ftcoll.c`, `ftcommon.c`,
`ft_081B.c`), the common fighter engine units and every common action unit in
Pichu's motion table, the player, vector, collision-library and crowd units, the
joint helpers (`lb_00B0.c`) and item accessors (`it_26B1.c`) and the Melee/MSL math
units, plus each registered fighter's own, family and article units named in
`definitions.FIGHTER_RUNTIME`. Each compiles from its original text with only registered single-match patches (64-bit
pointer sites, guest-word layouts, output-only omissions, narrowed display or audio
couplings, explicit fused multiply-adds, diagnostics) or a registered whole-text
transform that asserts its own targets, with pointer/integer casts as errors.
Unresolved callees link to explicit traps; an unresolved original data symbol fails
the build. Code not yet compiled whole is extracted by the `build_*.py` closures.

### Assets

`prepare_*.py` and the loaders convert relocated big-endian archive data into typed
64-bit host records, checked against source layouts; original bytes remain only as
stream storage. Loaders check fighter-independent invariants (bounds, alignment,
topology, finiteness); no shared code pins one fighter's bytes. Attribute float
typing comes from the original C structs (`attribute_layout.py`): every float word
of the common, pickup, vector and special-attribute blocks must be finite.

### Virtual stages

A virtual stage ([`virtual_stage.py`](virtual_stage.py)) is a synthetic map run
by the unmodified engine: collision geometry in one or more collision joints, a
synthetic map object (a joint tree with animation set 0, the target and flipper
semantics, collision bindings) and a hazard table. Fighter physics, item
physics, target breaking, moving collision, target motion and hazard hits are
the original code on the original fighter and item data; only the map is
invented. They exist to give a geometry-general movement model a training
distribution the 25 real courses cannot supply. They are training data only:
nothing run on a virtual stage is captured in Dolphin or registered as a floor,
and `RouteSession` marks such sessions with `virtual_stage`.

The engine moves and hurts through machinery every target course already uses:
a collision joint bound to a model joint has its vertices recomputed each frame
from the joint's world matrix (`mpLib_80055E9C`), so a bound joint stores its
vertices in the joint's local frame and a translation track moves the platform;
a joint hidden by a visibility track disables its collision joint's lines
(`mpJointHide`, `mpJointUnhide`); a target is the Mato item parented to its
semantic joint and follows it; the course's touch-line callback answers a hit
record per line that `ftCo_800C0B20` applies on contact. The map's animation
frame is the server tick. Translation only: rotating or scaling platforms would
need the dynamic line group and are out of scope.

The map reaches the engine as the course's own does. `prepare_stage.py` writes
the stage's vertices, linked and flagged lines, global ranges and collision
joints (each joint's line ranges tiling its group in joint order, its vertex
range, its bounds) into the `BTTSTG5` block in place of the host course's,
followed by a `BTTVST2` trailer: the map object replacing the host's (the one
whose semantic mapping holds the targets: object 2 on 24 courses, object 1 on
Ganondorf's) as a joint tree in preorder (parent, flags, animation-joint flags,
rotation, scale, translation), its animation set 0 (one end frame; per track the
joint, channel, value and slope formats, start frame and the key stream
[`fobj.py`](fobj.py) writes), its semantic pairs (targets 199 to 208, flippers
252 to 259), its collision bindings (collision joint to model joint), up to
eight hit records with one record index per packaged line, and the world
positions object 0's spawn (slot 0) and optionally camera and blast-zone joints
(148 to 152) must take. The pairing's course archive remains the host for
everything else: object 0, the seven-joint object, the Mato article, the
GroundParam camera and blast zones, its stage callbacks and loop flags.
`skeleton.c` checks the joint partition after the geometry it applies to and
hands the trailer to `course.c`, whose `native_course_virtual_prepare` fills the
same `models`, `animations`, `aobjs`, `tracks`, semantic-pair and binding
tables for the replaced object that the archive parse fills, before the
original startup instantiates the tree, binds the collision joints, starts the
animation at frame 0, loads the map through `mpLibLoad` and spawns the targets
and flippers at the joints; the target constructor's identity checks (semantic
binding, live track count, bound collision joints) and the per-frame refresh
run unchanged. After startup it checks the live tree: every override and every
static semantic joint sits where its descriptors say, `Ground_801C33C0` reports
exactly the declared bindings and nothing else, and the touch-line callback
answers exactly the declared record for every line.

Three relaxations apply on virtual courses only. The host's touch-line callback
keys on its own joint indices and records, so after `Stage_802251E8` installs it
a native callback answering from the trailer's table replaces it. The host's
other objects bind no collision joints (Luigi's course binds joint 0 from
objects 1 and 2, which would move a synthetic joint with a host model joint).
The replaced object's material animation and render-joint list, display only,
go with it. Every other loader check stays active, and a real course's package
is byte-for-byte unchanged.

[`test_virtual_stage.py`](test_virtual_stage.py) is the correctness evidence: a
real course's own map extracted from its archive (`from_course`: collision
joints, tree, raw tracks, pairs, bindings, and the hazard lines its callback
answers, read from `src/melee/gr/grt*.c`) fed through the trailer replays its
registered recordings exactly, every observation line after startup identical
through completion: Fox's course (moving targets, burners; its whole-course
recording and the hazard-hit case `fox-fox11-18-hazard-01`), Pichu's (bound
moving platforms, targets under animated parents, nonzero start frames; its own
retained package predates the integrated stage path, so the real run takes
that path too and is checked against the case's ending), Young Link's (three
flippers, bound joints), Zelda's and Sheik's (a static tree). Generated stages
load as written: the server's geometry equals the generator's lines, moving
platforms and sweeping targets are where the codec says after fifty ticks, an
appearing platform's lines report disabled while hidden, a burner floor
damages and lifts the fighter, flippers are live items at their points, a
generated stage with sloped floors and ceilings loads as written, a fighter runs
up a 45-degree floor grounded, and a short search on an easy moving stage breaks
a target. Hosts whose target
semantics sit under transformed ancestors (Luigi's, Peach's, Yoshi's, Young
Link's courses) load, since the tree is synthesized.

The generator ([`Params`](virtual_stage.py)) places a ground with pits,
floating blocks (hazard blocks burn on every face with Fox's records),
pass-through platforms, moving platforms (a collision joint each, linear tracks
between two points over 120 to 600 frames), appearing platforms (a visibility
track), sweeping targets (eased loops like Fox's), flippers (free points) and
the spawn; each feature's count range switches it off, `STATIC` leaves them all
out, and `EASY_MOVING` is a trivially solvable stage with one moving platform.
Every edge of a solid takes its kind from its direction by the engine's rule
(`line_kind`): floors and ceilings up to 60 degrees from horizontal, walls
beyond, which is what `Geometry.validate` checks and what fighters walk.
`SLOPED` (and `SLOPED_STATIC`) adds hills, trapezoid bumps on the ground, and
sloped blocks (wedges, domes, solids with a sloped underside and slanted
parallelograms) with angles drawn from the seen courses' distribution; the
default parameters build no slopes, so earlier seeds generate the same stages.
Sloped solids are claimed as polygons, and a target over a slope sits its
height above the slope under it. Targets keep 24 units apart and 8 in x: they
spawn grounded on the floor below their joints and push each other apart there
before rising; they also keep 20 units free above them, a generator choice
(the seen courses seat some pocket targets 10 units under a ceiling). Moving blocks are solids on their own bound collision joints
(burning with probability 0.75), standing in for Luigi's and Mewtwo's moving
hazards, which `from_course` cannot read. Their swept boxes are claimed before
the platforms take the room, and their vertices are written after the static
joint's, as the package groups vertices by joint. Easy stages widen their target
band as placement attempts run out rather than failing a seed. Every generated
stage carries Fox's camera and blast-zone points (`FRAME`, slots 148 to 152:
`Ground_801C3A64` reads the camera origin and bounds and `Ground_801C3BB4` the
blast zone's corners less the camera offset), the frame the parameter ranges
were sized in. Without them a stage takes its host course's frame and kills at
different heights on different hosts (Ganondorf's course: bottom -75; Yoshi's:
-200). [`virtual_dataset.py`](virtual_dataset.py) generates with the features on
by default (`--static` for geometry only).

`VOIDS` (and `VOIDS_STATIC`) adds open space beneath targets, which the seen
courses have and the earlier presets never build (39% of seen targets have no
floor within 400 units below; every earlier generated target has one). It
cuts the ground into islands with one to three bottomless gaps, and keeps
only a small spawn island on two stages in five. It places 35% of targets in
free space over the voids (down to 90 below the ground) and 40% at 8 to 16
units off a wall or ceiling face (exempt from the headroom rule), rather than
above a surface. Island ends over a void are ledges with the usual
probability, and it builds fewer slopes than `SLOPED`. `PIECES` (and
`PIECES_STATIC`) is `VOIDS` on a wider stage with up to three stage elements
(below). `VOIDS2` and `PIECES2` (`voids2`, `pieces2`) keep flippers 40 units
from the spawn; dataset 04 used the first versions, where a flipper beside the
spawn can bump the idle fighter to its death before the target track is
recorded (an oracle error), and those presets stay as they were so its seeds
reproduce.

[`stage_stats.py`](stage_stats.py) measures the same target statistics on the
seen courses and on every preset: no floor within 400 below, 50 or more below
the spawn, pocketed, a solid within 15 to the side or 20 above, hidden from the
spawn, and the share of sloped lines. These measures, not one course's shape,
set the presets' rates. On 2026-10-21, `PIECES` is near the seen courses on
all of them except pockets (9% against 21%), which come from enclosure
elements. The older presets have no floorless targets and almost none beside a
wall or under a ceiling.

[`reachability.py`](reachability.py) is an optimistic Fox flood fill over a
grid of free-space cells, about half a second a stage:
- **Movement:** a floor restores a 146-unit rise budget. Rising and level air
  travel spend it, falling is free, and alternating walls refund a wall jump.
- **Moving parts:** moving platforms are floors at every phase and never block.
- **Breaking a target:** it is breakable from a reached cell within an
  attack's reach (through walls too, as hitboxes are) or level with it along a
  clear line (the blaster).

It is necessary, not sufficient. `--check SUITES` validates it against oracle
runs: every target an oracle broke must come out reachable.
[`test_reachability.py`](test_reachability.py) covers its known cases.

[`landings.py`](landings.py) splits a stage into landing zones:
- **Zones:** floor lines chained end to end (a slope into a flat run is one
  zone), pass-through platforms, and moving platforms.
- **Moves:** it reads an oracle run's grounded cells (`starts.json.gz`), links
  each cell to its nearest stored ancestor by pad prefix, and reports each zone
  change with its ticks, plus the zones never stood on (`links` lists every
  change with its two cells).

It is the unit for macro planning (which zones and targets, in what order) and
for meso skills (one zone to the next).

[`macro.py`](macro.py) is the macro planner over those zones (stdlib only):
- **Landing graph:** stations every 30 units along each zone the fill reaches,
  joined by runs and by air moves whose path is clear (around a zone's lip
  when an alcove opens sideways or a target sits under a floor). An air move
  needs the fill from its start zone to reach its landing (`pairwise_fill`,
  about half a second a zone), and a climb past the jump budget that the
  fill allows is priced as wall jumps. A search's observed moves
  (`observed_moves`, from `starts.json.gz` cells) are edges at the ticks it
  took.
- **Cost model:** `PhysicalCost` prices runs, rises, falls and drifts from
  `sim.Attributes` (`Physics.from_attributes`; Fox's calibration is the
  default). A learned estimator replaces it through the same `air`, `run`
  and `land_ticks`.
- **Target sites:** strike points within the fill's reach of each target in
  reached free space (standing when they stand on a zone), entered from any
  zone and left by a fall to any zone with the rise the entry left unspent;
  blaster shots that break their target a flight after the fighter is free;
  a site per phase of a moving target, valid while it is near that position.
- **Planning:** a backward Held-Karp DP over (broken mask, last site) is
  exact for this abstraction; `plan()` is its order from the spawn,
  `replan(x, y, mask, tick, ...)` and `next_target` read the same table from
  any state, and orders with a moving target are improved under exact waits.
  `evaluate_order` prices a fixed order.

`macro.py plan STAGE_FOLDER` prints a plan; `oracle-breaks` re-runs each
solved stage's oracle route for its break order and `validate` compares plans
with them (training suites only, unless `--heldout` labels a final
evaluation). The module docstring has the search-integration design.
[`test_macro.py`](test_macro.py) covers it without the engine.

[`stage_elements.py`](stage_elements.py) holds stage elements as data (knobs,
boxes that merge into outlines, sloped polygons, platforms, target and spawn
sockets, coordinates as arithmetic over knobs) so the viewer and the generator
read the same specs. A transform (mirror, rotation by any angle, scale per
axis) moves an element's outline, and every edge then takes the kind its new
direction implies by `line_kind`: the engine has no notion of a rotated piece,
only of lines whose kind follows their direction. A platform tilted past a
floor's angle is dropped (as a solid it would be a wall, closing the way it
offered), and sockets the new geometry breaks are
dropped with a note. `preview` builds a standalone stage around one element.
`generate` places pieces (`Params.elements`) after the ground and before every
other feature. Each piece is a random element with uniform knobs, mirrored half
the time and upright, quarter-turned or at any angle, at a spot clear of
everything so far. It claims its bounding box, so primitives keep their
clearance and other targets stay out. Its surviving target sockets take the
first target slots (exempt from the headroom rule: a pocket's target sits
under its ceiling), and a spawn socket becomes the spawn with probability
`element_spawn`. A share of stages (`element_free`, 30%) has no pieces, so
the distribution the policy already handles stays in the mix. Each piece draws
from its own stream, and `Geometry.pieces` records each piece's element,
knobs, transform, sockets and seated targets (in `stage.json`; the stage
suite's features list the pieces).
[`test_stage_elements.py`](test_stage_elements.py) checks that the default
`alcove` rebuilds Fox's alcove line for line, that every element validates
under random knobs and transforms, and that the presets compose stages whose
records match their targets. `test_virtual_stage.py` loads rotated elements,
a void stage and a composed stage on the engine.

[`stage_probes.py`](stage_probes.py) measures what the engine does with
geometry the generator does not build yet (narrow holes and roofs, hits through
walls, ceiling contact, ledge catches, chained wall jumps, riders, solids
appearing on the fighter, burner launches, slopes) for seven fighters; the
results and what they mean for stage elements are in
[stage-elements.md](../stage-elements.md#2-engine-facts-probed).

`jitter` perturbs a real course as `from_course` reads it (19 of the 25 courses;
Mario's, Falco's, Luigi's, Captain Falcon's, Mewtwo's and Game & Watch's
animations are not representable) and keeps the course's invariants:
- **Scale:** a per-axis scale (v2: 0.85 to 1.2) about the spawn, applied to
  unbound vertices, bound joints' local vertices, joint translations,
  translation tracks (through the `fobj` codec) and the course's own frame
  (`course_frame`). It is uniform under a rotating or scaling ancestor, where
  only that commutes.
- **Component shifts:** each static solid component shifts by up to 16 units
  if it keeps half its gap to the rest and does not crowd a target.
- **Target shifts:** static targets shift by up to 24 units without crossing
  a line or crowding a line or another target more than the course already
  does.
- **Spawn:** the spawn slides along its floor, up to 40 units.

The bounds are versioned (`JITTERS`). A seed's jitter reproduces only within
one version, so a stage suite records its version and refuses to resume under
another. v1 (0.9 to 1.1, 8, 10, 20) built the first datasets; v2 roughly
doubles the movement (median target shift 8 to 13 units across the sources).

Scaled values sit on a 1/64 grain and shifted ones are rounded to single
precision, so a jittered course loads exactly as written. An identity jitter
packages every representable course byte for byte (`test_learn_harness.py`).
Jitter sources and held-out courses are declared in
[`puzzles/learn-split-v1.json`](puzzles/learn-split-v1.json).

### Action scripts and transitions

Action scripts are decoded generically when the fighter archive loads.
`build_commands.py` derives each opcode's length and field layout from `ftaction.c`,
`lbcommand.c` and `lb/types.h`; data-dependent handlers are audited overrides.
`command_native.c` builds one 8-byte host cell per 4-byte archive word, so
goto/subroutine targets keep their identity, and keeps the original word for
handlers that read bits through another layout. Unknown opcodes, truncation,
overlap, out-of-archive targets and execution onto a non-command word fail.
Colour-overlay scripts decode the same way. Action transitions run the original
state machine; the native wrapper checks only host invariants and converts
motion-flag words generically, rejecting unknown bits.

### Effects and articles

Effects are generic over banks (`effect_generic.inc`): the common bank and each
fighter's bank load every generator descriptor, texture header and model table, and
models decode on first spawn. Original `efLib`/`efAsync`/particle/generator code runs
every step that consumes shared RNG or gameplay timing, including deferred and
attached effects; only display sinks are omitted. Articles dispatch through
`native_article_for_item`: each `ArticleDefinition` names its converter, spawn hook
and validator, and feeds the original item runtime. The `generic` converter
(`article_generic.c`) builds the typed records from the original `Article` structs:
common attributes, special attributes typed by the one struct the item unit reads
them through (size and float words from `attribute_layout.py`), hurt bones, per-state
animation joints and scripts, and the model's joint tree with bind matrices. Display
DObj and material descriptors are dropped. A hitbox bone a script names must exist in
the model's dynamic bone table. Item scripts are decoded by `command_native.c` from
a layout `build_commands.py` derives from the `itanimlist.c` handlers; each cell keeps
its guest word, which the whole `itanimlist.c` unit reads where handlers cast a cell
to bytes, halfwords or words. `test_article_survey.py` runs the converter on every
fighter archive's articles and reports why the others do not convert.

### Controller transport

DTM cases feed raw four-port SDK samples (`BTTRAW1`, `controller_raw.c`) into the
original HSD conditioning and history from the qualified queue boundary; fighter
input is never injected. Retained calibrated cases use the normalized course
transport: face buttons plus R (`COURSE_BUTTONS`), cardinal sticks and one qualified
diagonal (`course_diagonal`).

### Floating-point fidelity

MWCC contracts `a*b + c` into `fmadds`/`fmsubs`; the host compiles with
`-ffp-contract=off`, so each original fused instruction becomes an `fmaf`/`fma`.
On a host whose processor has the instruction the unsanitized build adds `-mfma`
(`math_runtime.fused`), which compiles each of those calls as the one instruction:
the same single rounding, without a call into libm that was a sixth of a tick.
[`fma_contraction.py`](fma_contraction.py) rewrites a preprocessed copy of each unit
(macro bodies and inline helpers included; `src/` is unchanged) using libclang's
typed AST: `P+Q`, `Q+P`, `P-Q`, `Q-P`, `X+=P`, `X-=P` with a floating product `P`,
fusing the left product when both operands are products. Only definitions listed in
[`coverage/fma-contraction.json`](coverage/fma-contraction.json) are rewritten.
`derive` builds that list: [`fma_sites.py`](fma_sites.py) traces each original fused
instruction's operand data flow, and every rewritten site must pair with a distinct
original instruction of the same kind and precision. Two-product sites that the
operands cannot discriminate take the left product and are recorded as
`rule-inferred`; of 399 two-product sites checked, 144 discriminated and none
contradicted the rule. MWCC often leaves eligible sums unfused: a definition's own
site that no original instruction fits at all is recorded in `unfused` and left as
written, while the rest are rewritten. A site that fits an instruction another site
claimed rejects the definition, because the trace does not track base pointers and
cannot tell which of the two was fused; such definitions take explicit `fmaf`
patches in `whole_units.py`, which the pairing assigns before rule sites. Listed
definitions carry body digests; a changed body fails the build until re-derived.

`msl_math.h` routes `sqrtf` to MSL's inline estimate-plus-three-Newton-steps sequence
(four steps for `sqrtf_accurate`), maps `__frsqrte` to the Gekko estimate, routes
`sinf`/`cosf`/`tanf` to the MSL port in `numeric_math.py`, `atan2f`/`acosf`/`asinf`/`atanf`
to Melee's `lbtrigf.c`, `expf`/`powf` to `lb_00CE.c`, and `fmodf` to the generated MSL
inline. [`math_runtime.py`](math_runtime.py) supplies this routing to every compile of
original source, including the standalone scripts.

[`numeric_audit.py`](numeric_audit.py) reruns each of those compiles as a
preprocessor pass and compares every compiled original function's native text with
the original object (`build/GALE01/obj`, Gekko-mode disassembly): fused
instructions, square-root sequences and the routine each math call reaches. A
callee counts toward its caller when MWCC inlined it: when the original object has
no symbol for it, or, as an alternative accepted only if it reproduces every
original count, when the original function does not call it (MWCC also expanded an
out-of-line function in place; textual calls include dead code MWCC removed).
[`coverage/numeric-allowlist.json`](coverage/numeric-allowlist.json) pins each known
mismatch with exact counts and a class: verified-equivalent artifacts or debt
(unfused sites MWCC's choices leave unexplained, SDK paired-single C alternatives,
unverified paired-single emulations, `PSVECMag`'s host square root). New, changed or
stale entries fail, so debt only shrinks.

## Replay and search API

[`route.py`](route.py) is the search runtime. A **route** is one port-1 DTM controller
record per scene tick, run from an **origin**: a qualified case's start state. The
origin's recording supplies every movie record before gameplay (the boot prefix and
load period, which fix the seed and controller history), and its capture supplies
the observed seed, the controller startup state and each port's calibrated origin.
Loading an origin re-derives every consumed sample of its own case, so a schedule or
conversion error stops there. `origin_for(setup)` picks the pairing's first
terminal case from the ratchet floors.

Routes run on the same raw SDK transport (`BTTRAW1`, `--dtm-course-probe`, up to
10,000 ticks) that DTM validation uses, and search works in DTM byte space, so every
route is producible by a controller and can be written into a capturable movie
(`Origin.movie_for`). `Origin.pad` builds a pad from the values the SDK reports and
rejects ones no controller byte produces. Ports 2-4 hold their first gameplay
records for the whole route.

- **`RouteSession.run`**: one cold run in a fresh process; `full=False` reads only
  how it ended. `seed=` and `setup=` (the same fighter on another course) replace
  the origin's; no capture starts from either, so such runs are native-only
  what-ifs.
- **`RouteServer`**: fork snapshots ([`route_server.c`](route_server.c)). The server
  holds a run at a completed scene-tick boundary; `step` advances it, `push` forks
  (the child carries on, the parent waits as the snapshot), `pop` returns to the
  snapshot, and `branch` is push, step, pop. `branches` sends a whole batch in one
  request: one fork per branch, each branch's stderr through its own pipe. The
  engine's state is process-wide globals, so a forked child is an exact copy
  without a state audit. A native stop inside a branch ends only that child and
  is reported as `RouteExecutionError`; the server is back at the snapshot.
  Replies carry tick, outcome, targets remaining, which broke (bit i for the
  target at stage joint 199+i) and in what order, timer, RNG seed, motion state
  and frame, jumps used, jump squat, whether the fighter stands on a platform,
  damage percent, whether input is disabled, wall contact and wall jumps,
  facing, live and own items, position, velocity and a state hash. The hash
  covers the fighter, every live item, the RNG seed and the broken targets, heap
  addresses included, so it compares only within one server's process tree;
  the server reads input into static storage so its own allocations never move
  the game's. It is read a word at a time (a byte at a time it cost a reply more
  than the tick before it). Unless opened with `observe=True` the server is quiet
  ([`quiet_output.c`](quiet_output.c)): every observation emitter still runs, with
  its arguments and consistency checks, so a quiet run stops where an observed one
  does, but nothing is formatted, which is about two thirds of a tick.
- **The route arena** ([`route_arena.c`](route_arena.c), [`arena.py`](arena.py);
  `--route-arena`) is the same run with a branch undone in place of forked. A search
  asks for tens of thousands of one-tick branches per tick of its own, from hundreds
  of parked states; every fork, exit and copy-on-write fault of every process
  descended from one server takes the same kernel locks, and more than half of a
  search's time went to the kernel. In the arena a state is an image, the content
  of each page of memory that differs from the origin's, held in a slot of memory
  that every worker shares. A worker (forked once, at the start) loads a slot, runs
  what is asked from it where it stands, asks the kernel which pages were written
  (userfaultfd write protection resolved in the kernel, read through
  `PAGEMAP_SCAN`) and copies those back; keeping a state is writing its pages to a
  slot. A tick writes about seventy pages of some twelve thousand, so an image is
  a megabyte or two and an undo some tens of microseconds. `Arena.run` takes
  requests of branches (`b'B'`), programs (`b'N'`) and keeps (`b'K'`, each a
  `Park`: a slot, its state, `close`) and deals them to whichever workers are
  free; replies are the binary state record. What makes it exact is that nothing
  the game can reach is left out: every private writable stretch of the process
  is tracked (file-backed data is first remade as anonymous memory, which is what
  the kernel can protect), the arena's own state is in mappings of its own and on
  a stack of its own, and after the origin is taken it calls nothing that
  allocates. Three things had to be learned the hard way, and the code says why
  each is there: the heap is grown once beforehand (the game allocates as it
  plays, and a break moved in a branch cannot be put back); a mapping of the
  arena's made next to one of the game's is listed by the kernel as one mapping,
  so what is tracked is the part that is not the arena's; and the arena runs
  without restartable sequences (`GLIBC_TUNABLES=glibc.pthread.rseq=0`, set by
  `arena.py`), whose area the kernel keeps in the thread's own memory and ends a
  process for changing. A native stop or a fault in a branch comes back to the
  worker and is reported as the branch's status. It needs Linux 6.7 or later on
  x86-64, and no sanitizer.
  [`test_arena.py`](test_arena.py) holds it to the fork server: kept states,
  branches, programs and their checkpoints agree field for field on four
  fighters, across workers and after stops.
- **`programs`** (on the server or on a snapshot) runs state-triggered moves
  ([`route_server.c`](route_server.c) 'N'; legacy 'M' remains accepted): each program is a list of `Step`s,
  each holding a pad at least `min` ticks, then until a condition on the
  fighter's state holds or `max` ticks (grounded, airborne, touching a wall,
  falling, actionable, motion changed, a target broke, near the floor below, free).
  `actionable` passes in free movement and wherever the attacks' interrupt flag
  is set, which every other motion leaves as the last attack did; `free` passes
  in free movement and in an attack's own interrupt window, and is the one to
  wait on for where a fighter can next act. The
  server checks the condition before every tick, so timing adapts to the fighter
  and course, and reports how long each step ran: the result is the end state and
  the exact pads held, an ordinary route. Conditions only read state; the floor
  check scans floor lines itself because `mpCheckFloor`'s bounding check writes
  joint flags the game's collision reads.
  `Program(steps, limit)` imposes a shared budget on actual elapsed ticks and
  aborts when a conditional prerequisite times out; plain lists retain the old
  continue-on-timeout behavior. Early matches leave time for subsequent actions.
  Results unpack as `(state, pads)` and also expose `durations`, `stop`
  (`complete`, `budget`, `timeout`, `terminal`) and `motions` (counts of actual
  motion entries, not requested inputs). Rebuild the server when updating the
  client: bounded programs use the new 'N' command.
- **`keep`** (on the server or on a snapshot) returns a **`Snapshot`**: a parked
  server process of its own, reached through a Unix socket, which can `branch`,
  `keep` and `step` any number of times until closed. This is random access: a
  search returns to any state it kept, not only the last pushed one. Each costs
  about 2 ms and 0.6 MB. `step(pads, binary=True)` asks for the binary state
  reply ('T': a status byte, then the JSON state's fields as one little-endian
  struct, `route.STATE_RECORD`), which decodes with one unpack instead of a JSON
  parse; its floats are the JSON reply's values (the server prints each with
  `%.9g` and reads it back), so the two replies decode to equal dicts and a
  state compares the same whichever reply produced it. A step is also split
  into `send_step` and `receive_step` (the snapshot stays locked between them)
  so a client can send every snapshot's request before reading any reply:
  the snapshots are separate processes and run at once without client threads.
- **[`search.py`](search.py)** is the archive search. Bins key a state by broken
  targets, coarse position, fighter state and movement category (free movement, a
  committed action by motion, damage, special fall, ledge) and keep the earliest
  arrival with its snapshot (capped and shed under memory pressure; evicted ones
  re-keep from their parent or the root). While input is disabled each tick is its
  own bin, so the start state alone suffices (`--seed-route`, `--seed-recorded` add
  routes).
  - *Picking:* a count of broken targets (mostly the deepest), then a bin by guided
    (early tick plus path distance from [`geometry.py`](geometry.py) at an estimated
    speed), flood (earliest arrivals) or novel (least-picked regions); picks shift
    from guided to flood and novel when progress stalls. A bin within reach of its
    next target is struck once (every attack direction, c-stick, special,
    short-hop aerial). A bin ahead of the best route's nearby states splices its
    remaining inputs.
  - *Proposals:* macros of jumps, attacks, specials, shields and stick holds over the
    [`techniques.py`](techniques.py) vocabulary, some opening with a state-triggered
    move; half the non-strike proposals are [`navigation.py`](navigation.py)
    movement options (broad batch, then refinement of the best families from the
    same snapshot), `--movement-limit` 120 ticks against 48 for macros. Nothing uses
    course coordinates or recorded inputs.
  - *Side pools:* fed by intermediate arrivals along every program (motion and
    contact changes, step boundaries, target breaks; at least 4 ticks apart, at most
    32 per program). The launch pool (`--launch-cap` 256, 32 per surface) protects
    grounded, input-enabled setups across surfaces and position/speed bins and takes
    a third of each round's picks. The approach pool (`--approach-cap` 256) holds
    contact, drift and jump-resource contexts near the next target and takes about a
    third of the rest. Pool prefixes replay through the native runner; snapshots
    share the memory cap.
  - *Learned guide:* raises the Dijkstra distance where a round's expansions make no
    headway (LRTA\*; barren cells cost a whole macro, spreading to guide neighbours)
    and scales pick weights by regional yield.
  - *Defaults and ablations:* movement options, launch pool, approach pool and the
    learned guide, each necessary for clean-start Fox alcove entry
    ([benchmark](../navigation-search.md#measurement-protocol));
    `--no-movement-options`, `--no-launch-pool`, `--no-approach-pool`,
    `--no-learn-guide` switch them off in search, puzzles and portfolio.
  - *Budgets and goals:* `--max-program-ticks` caps simulated branch work at round
    boundaries (a final round may overshoot; setup, guide and replay work are
    excluded) beside the wall-time cap. `--order` requires an opening order, judged
    on the server's break order; `--ceiling-frames` is reported, never a bound.
    `--prefix-route` with `--prefix-ticks` starts the search inside a route and
    `--goal` makes it a puzzle: the first state breaking that target is kept
    (`solved.json`) and later rounds look for an earlier one. `--first-solution`
    stops at the first success and suppresses the inline trimmer; `first.json`
    preserves that round's route and the report records whether supplied inputs
    produced it. With no `--goal`, success is all ten targets. Only completion time
    is scored. Archive bins retain the full jump-use count.
  - *Logging:* `--log-branches` writes every ordinary proposal and its arrivals,
    with the realized advantage, to `branches.jsonl.gz`. Each row names its cell and
    the cell's parent by id, and carries the guide's raw prior to the cell's next
    target (the estimate includes the learned correction, which changes as the run
    goes). The run also dumps `tree.json.gz` (`Search.dump_tree`,
    `btt.archive-tree.v2`): every archived and pooled cell with its ancestors, each
    with its parent id and the pads from the parent, so a cell's route is its chain
    of segments. Each cell also carries the state fields, motion kind, actionable
    flag and guide priors to every unbroken target that `features.py` reads,
    beside the guide's sampled lines and the target track. Every run ends with
    `archive.json` for `heatmap.py`.
  - *Virtual stages:* `--virtual-stage STAGE.json` searches a generated or jittered
    stage hosted by the case's pairing (native-only data, never evidence).
  - *Learned critic* (`--critic CHECKPOINT`, opt-in): adds a `learned` selection
    policy taking `--critic-share` (0.25) of archive picks from the others in
    proportion. The critic predicts each cell's value toward its next target from
    `features.critic` and prices it as the guided policy prices its estimate: a
    target critic by the cell's tick plus predicted ticks to the break; a pick
    critic by the estimate less the headway its best proposal is predicted to
    realize (advantage times the macro limit: a learned one-step lookahead).
    Predictions are
    memoised per cell and slot and computed in batches on the CPU (numpy), so the
    run stays reproducible for its seed. A checkpoint trained under another split
    or feature schema is refused, and attributes come from the real-course
    calibration only.
  - *Learned navigator* (`--policy POLICY.json`, opt-in; an `rl_train.py` policy
    exported by `rl_policy.py export`): `--policy-share` (0.25) of each pick's
    ordinary proposals are the policy's closed-loop rollouts from the cell's
    snapshot toward its next target, up to `--policy-limit` (240) ticks, the
    training horizon, rather than the macro limit. The search replays each
    rollout's pads as an ordinary proposal, so the pools, archive, branch log
    (rows tagged `policy`) and native-stop handling see it unchanged; the rollout's
    ticks are the proposal's cost. Observations come from the search's own track
    and guide, inference is numpy on the CPU and each rollout samples from its own
    stream drawn from the search's, so the run is reproducible for its seed. A
    policy plays in the action space it was trained in (`ActionsV2` or
    `ActionsV3`, by its checkpoint's schema).
  - *Macro prior* (`--macro-prior`, opt-in): with any required opening done, a
    cell's next target is the macro planner's ([`macro.py`](macro.py)) first
    target of the cheapest planned order of the rest from the cell's state,
    rather than the nearest unbroken target. The guide still prices the
    distance to it, so the plan steers selection without forcing an order;
    `--order` with the whole plan is the hard form, and a mispriced leg traps
    it. The planner is built once per run from the virtual stage (or the
    course with its frame) and the origin's calibrated attributes. A run
    stays reproducible for its seed.
  - *Meso skill* (`--meso-policy POLICY.json`, opt-in; an `rl_meso_train.py`
    export, task kind `meso`): `--meso-share` (0.25) of each pick's ordinary
    proposals, of the same count the `--policy` share is taken from, are the
    skill's closed-loop rollouts from the cell's snapshot toward a landing
    (`sim.Goal.landing`), ending on standing on it, in a terminal state or
    after `--meso-limit` ticks (default `rl_meso.HORIZON`, 300, the training
    horizon). The landing is the first one the macro planner's plan from the
    cell's state crosses to before its next break (`MacroPlanner.next_landing`):
    the plan chooses that break, as `--macro-prior` does, unless a required
    opening or a puzzle's goal fixes it. The planner is the one
    `--macro-prior` builds, built once either flag is on. A cell whose plan
    reaches its next break without landing first (a strike from where it
    stands, or an airborne chain), or whose next landing moves (the goal's
    segments are where it starts), gets no meso proposals: those slots stay
    ordinary macros, as the strike itself is the strike macros', the approach
    pool's and the target navigator's job, and a landing past the break
    would skip it. Proposals replay like the navigator's (rows tagged `meso`
    with the checkpoint and zone; rollout ticks are their cost), and the
    report carries `meso_*` counts (picks given a landing, picks whose plan
    strikes next, moving landings) and `meso_checkpoint`. Inference, random
    streams and refusals follow the navigator's, and a checkpoint of another
    task kind is refused by either flag.
- **[`envelopes.py`](envelopes.py)** measures a fighter's projectile reach. A probe
  fires every special over a fixed vocabulary (each stick direction, standing and at
  the top of a full hop, tapped, held, tapped twice for charge moves) facing each
  way, and records through the server's item report (`route_server.c` 'I') where
  spawned items can hit, as (ticks since the press, offset ahead, offset up) from
  where the variant began. Cached per origin and executable beside the attribute
  calibration; a fighter without projectiles has an empty envelope. Geometry is not
  modelled (projectiles die on walls, bounce or ignore geometry for part of their
  path), and a wall near the spawn truncates what the probe sees, so the search
  grows the envelope by probing from each surface the launch pool admits (one per
  round; `envelope_probes`, `envelope_ticks`). `--projectiles` seeds each target's
  guide field from envelope firing positions and tries covering specials once as
  strikes, held until the projectile is due; points arriving after the ordinary
  strike hold ends are admitted (`NEAR_TICKS`). The server's actual break decides.
  Off by default ([verdict](../navigation-search.md#mechanisms)).
- **Reach pricing** (`--reach-pricing`): prices a state by the best of its position
  and where its unspent resources (full hop when grounded, aerial jumps, wall jump,
  best special) can lift it, each lift costed as a climb from `sim.py`'s measured
  attributes (calibration schema v2 includes specials pressed at the top of a full
  hop). The apex-triggered menu also offers a special. Off by default.
- **[`families.py`](families.py)** (`--families`) draws each ordinary macro by family
  (opening, press, stick direction class relative to facing) and credits it with the
  headway its best arrival made against the guide beyond expectation. Families are
  resampled per (airborne, wall contact) class by a clipped exponential of decayed
  mean advantage with a floor, so none is excluded; online within one run, nothing
  authored. The report's `families` summary and `archive.json` hold the table. Off
  by default.
- **[`mined.py`](mined.py)** (`--mined PATH`, a library file or a directory of
  `<origin id>.json`) mines branch logs for proposals worth repeating and replays
  them. `mine` keeps a proposal whose realized advantage is in the top share of its
  state class, whose arrival broke a target, or that landed in free movement on a
  different floor; each segment holds the program with its conditions (so replay
  re-times on the new state), class, a geometry signature (`sim.py`'s sixteen rays
  quantized to thirds, plus a platform bit), family and provenance. Identical
  programs merge; at most `PER_CLASS` per class. A quarter of each pick's ordinary
  slots replay segments of the cell's class, signature matches first; replays are
  logged with a `mined` key, not credited to the families bandit, and counted
  (`mined_branches`, `mined_signature_hits`, `mined_class_misses`). Off by default;
  libraries do not transfer across fighters.
- **[`virtual_dataset.py`](virtual_dataset.py)** runs the search with the
  branch log on over generated virtual stages (every `--easy-every`th with the
  easy parameters) for a list of origins, each bounded by a branch-tick cap
  and a wall backstop and ended at its first completion, and writes the stage
  spec, report, archive dump, start states and branch log per stage with a
  manifest (`btt.virtual-dataset.v1`) at the top. Each run's deepest archived
  route is replayed cold on a fresh server and must reach the same observable
  state (the state hash carries heap addresses and differs across processes).
  Interrupted datasets resume. Training data only.
- **Learned navigation** (the plan agreed 2026-10-20, in
  [navigation-search.md](../navigation-search.md#learned-navigation)). The
  train/evaluation split is declared in
  [`puzzles/learn-split-v1.json`](puzzles/learn-split-v1.json): held-out courses,
  jitter sources, generator and jitter seed ranges, and held-out fighters.
  Every checkpoint and ledger row is stamped with the split's hash.
  - [`stage_suite.py`](stage_suite.py) `build` generates stages for a seed range
    (or jitters a declared source course, `--course`) and labels each with
    the default search as an oracle: first completion under a branch-tick cap,
    a second seed only on a miss, solvable "yes" or "unknown" (never
    "impossible"), and the branch ticks to completion as difficulty. Seeds
    must lie in the split's range, and `--search-flag=--log-branches` turns
    the oracle runs into a training dataset. `emit` writes a benchmark suite
    from held-out manifests' solved stages, stratified by kind
    (`static=24`, `default:moving=24`) in seed order. `relabel` runs a
    learned navigator's search (`--policy`) as a second oracle on a training
    suite's unsolved stages at the suite's own budget, into
    `relabel-<tag>-s<seed>/` beside the oracle runs, recording the policy's
    hash; a completion marks the stage solvable by that tag while
    `difficulty` stays the default oracle's. `improve` searches a training
    suite's solved stages for time instead of a first completion (discovery
    to the budget, then `--shortcut-passes` of refinement, a navigator
    proposing when `--policy` is given) into `improve-<tag>-s<seed>/`, and
    keeps each stage's `best_known` route (timer, frames, run, route file)
    across every run on it, so training can take the best route known.
    Held-out suites are refused by both.

    Large builds run one job per stage on a shared queue (dataset 04's
    `build_dataset04.sh`, which took a third off a fixed-lane layout in
    replay). Their supporting flags:
    - `--no-manifest`: concurrent jobs of one suite leave the manifest to a
      final `manifest` call.
    - `--defer-seeds`: runs the first oracle seed on every stage and records
      the others as `pending_seeds`.
    - `--resume-seeds`: runs the pending seeds afterwards, so a first pass is
      usable early.

    `--minutes` should leave the tick cap binding, or labels depend on
    machine load.
  - [`benchmark.py`](benchmark.py) runs arms (`--arm name=flags`) of
    `search.py` over a suite (`btt.bench-suite.v1`: items of origin plus
    optional virtual stage, goal and flags; seeds; budget), interleaving arms
    per seed and item. It resumes from the ledger and appends a row per run.
    The suites are `puzzles/bench-V-v1.json` (held-out virtual stages, the
    discriminator), `puzzles/bench-W-v1.json` (whole-course real pairings,
    run at phase gates), `puzzles/bench-WT-v1.json` (the same pairings with
    `objective: time`: discovery runs to the budget keeping the fastest
    completion, then `shortcut_passes` of refinement, and the row's
    `centiseconds` is the measure) and the frozen puzzle suite via
    `ledger.py import-puzzles`.
  - [`ledger.py`](ledger.py) is the append-only `experiments/ledger.jsonl`
    (`btt.ledger.v1`), with `compare` pairing arms per item and seed. An
    unsolved run is worse than any solved one, so the exact sign test covers
    every discordant pair; the Wilcoxon test and the bootstrap median cost
    ratio cover pairs both arms solved. Pairs that differ in budget,
    executable, split or objective are refused. `--measure centiseconds`
    pairs on route time (the best completion's in-game timer) instead of
    branch ticks: what a route cost to find and how fast it is are different
    questions, and the second is the one the references answer.
  - [`progress.py`](progress.py) is the gauge for the long learn jobs: given
    trainer run folders, `benchmark.py run` logs and `stage_suite.py` pass
    logs it prints each one's position (iterations, items or stages done),
    its recent rate and a rate-extrapolated remaining time, and whether the
    log is still being written, so a chain of jobs shows which step is live.
    Totals the logs do not carry come from `--iterations` and `--total`.
  - [`references.py`](references.py) keeps the standard a route is judged
    against, per pairing, in
    [`puzzles/route-references-v1.json`](puzzles/route-references-v1.json):
    `build` takes every qualified full-run case's timer at completion from
    the ratchet floors (`human` recordings, clean-start `native` routes and
    `human-derived` routes whose origin chain reaches a recording) and keeps
    the `external` records and tool-assisted times, which `import-csv` reads
    from the snapshot sheets in [`../resources/`](../resources/) (fighters
    by row, courses by column; partial runs and pairings not shown
    completable are kept as such) or which are entered by hand, each with
    its source (a `glitch` entry is shown, never the standard). `report` joins a
    suite's ledger rows to their runs' `best_centiseconds` and prints each
    arm's route time per pairing as a ratio to the standard (`--standard
    human|rta|tas`). Branch ticks say what a route cost to find; this says
    how fast it is.
  - [`features.py`](features.py) is the one definition of the features
    training and search share (stdlib only): the fighter block (also
    `sim.observation`'s), rays and the critic's input for a state toward one
    target.
  - [`rl_offline.py`](rl_offline.py) builds labelled rows from logged stage
    suites and fits and evaluates a critic ([`rl_model.py`](rl_model.py):
    JSON checkpoints, numpy inference for the search). `--kind pick` labels
    each expansion with the best advantage its proposals realized, one label
    per pick. `--kind target` labels tree cells with hindsight ticks to each
    target, from descendants whose first break was that target; it is
    sparse, since archive trees are wide and shallow and few cells lie on a
    breaking lineage.
  - [`rl_env.py`](rl_env.py) provides goal-conditioned episodes on stage
    worlds. Actions (`ActionsV2`) are a press, the full stick set and a wait
    of 1 to 18 ticks; a held jump continues, so chained holds make full hops
    for any jumpsquat. `ActionsV3` (`btt.actions.v3`) keeps every v2 entry at
    its index and appends what the search's proposals press and v2 cannot:
    air-dodge sticks at each integer angle of `navigation.py`'s maneuvers
    (1 to 90 degrees up, either side), the shield drop's sticks, and the
    special and the shield held for the wait as the jump is (194 sticks and
    12 presses against 21 and 10). A v2 decision is the same v3 decision, so
    v2 demonstrations stay valid and a v2 network widens by head rows. The reward is the tick cost plus guide-potential
    shaping. Episodes start before a break on the oracle's completing route,
    or from archive starts. Native stops reset their own episode and keep a
    reproducer. [`rl_train.py`](rl_train.py) is PPO with semi-Markov GAE over
    rotating training worlds, with greedy evaluation on held-out stages. A
    death costs the remaining horizon plus the potential's clipped range, so
    it is never cheaper than a failure that survives and bootstraps. A run
    trains in `--actions` v2 or v3 and may continue from an earlier checkpoint
    (`--warm-start`): one in a narrower space the run's extends is widened
    (`widen_state`, shared with the meso trainer), and the checkpoint records
    its provenance. Every save also exports `policy.json` for the search.
    Training stages are the suites' oracle-solved stages plus those a
    relabel run solved (`--oracle-only` leaves the latter out, for a
    control that separates new stages from extra training). The backward
    curriculum follows each stage's first completion, or with `--routes
    best` its best known route (`stage_suite.py improve`), so the policy
    learns toward fast routes rather than first ones.
    Learning dependencies (torch, numpy) are in
    [`../requirements-learn.txt`](../requirements-learn.txt); everything else
    stays stdlib-only.
  - [`rl_meso.py`](rl_meso.py) builds meso tasks. A task starts on one landing
    zone ([`landings.py`](landings.py)) and is reached on standing on another
    (`sim.Goal.landing`), in as few ticks as possible.
    - **Starts:** the stage's spawn moved onto the start landing, at the
      generator's spawn height. One stage world, cached per stage and start,
      serves every task from that landing.
    - **Goals:** every other static landing the reachability fill reaches,
      with its rise and run as curriculum features. Oracle moves label the
      pairs a search made, with the ticks to beat.
    - **Curriculum:** draws a rise band first, then tasks near the success
      boundary.
    - **Episodes:** run on `EnvBatch` with the zone goal's guide field for
      shaping.

    `ClimbScript` (jump, double jump, up-special, rising beside a landing's
    nearer end) is a baseline and a bootstrap prior only, as real routes climb
    faster with wall jumps, airdodges and wavelands. `rl_meso.py survey` runs
    it and random play on a few stages' tasks.
  - [`meso_demos.py`](meso_demos.py) builds demonstrations for the meso skill,
    a weak behaviour-cloning prior, as numpy shards with a manifest (format in
    its docstring).
    - **Oracle moves:** per zone pair of each training-split suite stage, the
      fastest archive links (`landings.links`) re-simulated from the parent
      cell to the first tick on the goal landing, decoded into the fewest
      decisions of the build's action space that reproduce the pads exactly
      and replayed to the same tick and state. Pads the space cannot express
      are dropped and counted. In ActionsV2 that loses 37% of tried moves
      (search air-dodge angles, a special held 2 to 3 ticks, air dodges on
      consecutive ticks), most of them high climbs; `--actions v3` writes
      `demos-02/` in ActionsV3, which keeps 10,155 of the 10,160 pairs (the
      other five start on their goal); 22 tried links still drop, each an
      attack held across ticks, and a later link of the pair is kept.
    - **Scripted climbs:** `ClimbScript` successes on generated training-range
      stages and on each oracle stage's pairs, which also compares the two.

    Held-out suites are refused; the output is training data, never evidence.
  - [`rl_meso_train.py`](rl_meso_train.py) trains the meso skill with
    `rl_train`'s PPO (network, rollouts, semi-Markov GAE, update and
    checkpoint) on `EnvBatch` episodes over meso tasks, with the horizon
    `rl_meso.HORIZON`.
    - **Pools:** training stages are generated from the training seed range
      at offset 700000, cycling the pieces, pieces-static, voids, default,
      static and easy presets seed by seed, plus optional v2 jitters of
      declared jitter sources. Evaluation stages come from held-out generator
      seeds from 900800 (suite V's seeds are refused), optional held-out
      jitters from 910800, and optional held-out stage-suite folders whose
      oracle runs label pairs with ticks. Task lists are cached per stage key
      under `local/search/meso/tasks/`, keyed by a fingerprint of the code
      that derives them, and derived in parallel.
    - **Start worlds:** a live set (24 by default) is open, the curriculum
      samples only its tasks, and a few are replaced every few iterations,
      opened on threads. A start whose fighter never stands after its entry
      (about one in twenty) or stands off the start landing leaves the
      rotation.
    - **Warm start and value:** training starts from a target-goal checkpoint
      (ppo-pilot-02 by default) with the same schemas. `--actions v3` trains
      in ActionsV3 and widens a v2 checkpoint: the trunk, value head and v2
      rows are copied, each new row starts from the nearest v2 row with its
      bias lowered so the new rows sharing that row together start at
      exp(-`--widen-penalty`) (1.0) of its probability, and the v2 actions keep
      their relative probabilities. v2 demonstration sets load into a v3 run as
      they are. `--value-warmup`
      fits only the value head first; the pilot's critic explains about 60%
      of meso return variance from the first iteration, so it is off by
      default.
    - **Demonstrations:** `--demos` reads `meso_demos.py` sets through their
      manifests (schemas checked) and adds a weighted cross-entropy on the
      demonstrated actions, its coefficient decaying linearly to zero over
      `--demo-decay` iterations, so the prior bootstraps without capping the
      policy.
    - **Evaluation:** on the held-out tasks (a fixed, band-stratified
      selection), per rise band: the greedy policy, the policy sampled at
      temperature 1 (as the search's proposer plays it), `ClimbScript` and
      seeded random play, with success, median ticks, a paired sign test of
      the greedy policy against the script and ratios to oracle ticks. The
      oracle started wherever its search stood on the landing, so its ratio
      is a reference rather than a bound. Reports are JSON beside the
      checkpoint; `evaluate --ledger` appends one ledger row per task and arm
      (cost in episode ticks, `task_kind: meso`) for `ledger.py compare`.
    - **Checkpoints:** `rl_train`'s format with `task_kind: 'meso'`, exported
      to `policy.json` for `rl_policy.NumpyPolicy` at every save, which
      `search.py --meso-policy` plays as a proposal source.

    Episodes on virtual stages are training data, never evidence.
  - [`rl_course.py`](rl_course.py) and [`rl_tour.py`](rl_tour.py) train on one
    real pairing and treat every training episode as a search trial
    ([design and results](../navigation-search.md#route-refinement)).
    Both score an episode in one currency, ticks until the course is complete,
    shaped by a potential that is zero at completion, and both observe the
    pairing directly (absolute position, tick, every target's offset, the
    motion id for an embedding), since a policy that overfits its course is
    the aim. Their actions are ActionsV3 without the C-stick, which
    single-player input clears.
    - **Course episodes** (`rl_course.py`, trained by
      [`rl_course_train.py`](rl_course_train.py)) fork from a completing route
      (a *lineage*) at a sampled tick and run to the last break, a death or a
      deadline set by the lineage's own remaining time. An episode that
      finishes sooner is, with the lineage's prefix, a faster whole route; the
      trainer cold-runs it and adopts it. The goal layer (on unless
      `--no-goals`) has the policy name the target it pursues, paid for in the
      same potential; `--frontier-share` adds early arrivals at each broken set
      as starts, ranked by the critic's time to finish.
    - **Tour segments** (`rl_tour.py`, trained by
      [`rl_tour_train.py`](rl_tour_train.py)) split the course at its breaks. A
      goal-conditioned controller is trained on single segments (an exact start
      state, a target, a 400-tick horizon), and a table keeps the earliest
      arrival per (broken set, last broken target, what the fighter has left
      to move with, the cell it stands in) with the pads that reach it.
      Segments start at table entries and replace them when sooner, so a route
      is a chain of entries and target order is decided by the subset dynamic
      program, with the simulator as each edge's cost. `--route` seeds the
      table with a route's break states; `--policy` starts the controller from
      either trainer's checkpoint. `--demo-share` starts that share of
      segments partway along a seed route's own segment, toward the target it
      broke: the controller learns a climb from its end backwards, from the
      route's states and never its inputs (five of twenty Ganondorf/Fox
      search routes decode whole into the action vocabulary). `--dig-share` starts that share
      at cells of archives each worker keeps for an entry and one or two
      goals the table names (the earliest state per cell of fighter state),
      which assembles a long segment across episodes. `--follow-share` lets an
      episode go on to further goals past a break, so a break is also worth
      how it leaves the fighter; `--order-share` runs whole orders from the
      origin as single episodes. `--require "A<B,..."` holds a run to orders
      that break A before B, so an order that is not yet the quickest gets
      a run of its own; `--hop-share` races a kept route between two places
      it stands. `--manifest`
      (a JSON list of `{"name", "case", "routes"}`) trains one controller on
      several courses, workers shared out among them and a table each; it
      then also observes the goal's offset, the guide's way round the
      geometry and rays to nearby surfaces (`sim.observation`) and carries an
      embedding per course, so a run on a new course can start from it.
    - Both write `policy.pt`, `log.jsonl` and `improvements.jsonl` under their
      `--output`; the course trainer writes `lineage-N.json` (`btt.route.v1`)
      and the tour `routes/NAME.json` and `tables/NAME.json` per course (and
      `lineage-0.json` for one course without geometry, which the course
      trainer can continue from). Episodes run in worker processes
      (`rl_course.Shards`), each with its own route server: about 26,000
      decisions a second with 28 workers on the devbox, half of the wall time
      being the update on CPU.
    - **Dig sweeps** ([`rl_tour_dig.py`](rl_tour_dig.py)) refine a kept route
      with a tour run's controller and no training. A dig is a window of the
      route (from one of its breaks through the next `--goals` targets of its
      order), and all `--workers` explore one archive of it: each keeps its own
      copy, makes a share of its decisions at random and trades cells with the
      rest every `--sync` seconds. The archive starts with the route's own
      states, the route is every worker's best (so a state that stands where
      it does, sooner, is tried with the rest replayed) and an episode that has
      the window's targets broken sooner than the route runs on through the
      rest of its order. A sweep takes the windows last to first, `--minutes`
      each, from the best route so far, and writes each better route to
      `--output` as it is found, with a `.log.jsonl` beside it: each window's
      line gives what its targets took the route and the dig, and a quicker
      stretch is written to `.made.json`. A window done sooner that leaves
      the route no better is offered the rest of the route behind short
      bridges, as is every state that stands where the route stands sooner
      than it does, before a dig is spent on carrying it to the end.
      `--window TICK:A,B` digs one stretch of your choosing, to ask what it
      could take. Use it where a
      tour run has stalled, then run [`trim.py`](trim.py) on what it writes (a
      stretch moved a tick earlier is the same cells to a dig and an edit to
      the trimmer); the route goes back into the run's manifest as a seed.
    - **The frame beam** ([`frame_beam.py`](frame_beam.py)) refines a kept
      route by trying every input on every tick, with no controller. It walks
      the route's ticks holding a frontier of states, each a parked snapshot;
      every state tries each pad worth trying for one tick, each fine cell of
      fighter state keeps the two children that lean furthest either way, and
      the frontier is cut
      to `--beam` states per stage of the route's order (how many of its
      leading targets are broken). Half the cut ranks by progress along the
      route's own way (`--follow`), a fifth by a state's ticks through its
      target and on to the next (`--through`) and the rest by guide distance,
      each judged from where a state can next act, with `--per` states kept
      per kind of movement so one idea's variants cannot fill the beam. The route's own
      states stay in the frontier, so the result is never later than the
      route; it is written to `--output` when sooner, with a `.log.jsonl`
      beside it giving the tick each stage was first reached against the
      route's. `--band 2` (or 3) lets a state make for any of the order's
      next two (three) targets: each target taken out of turn has a group of
      states with `--side` of the beam, ranked by their way to it, and the
      groups meet where the same targets are down, so one pass also asks of
      every two targets next to each other whether they should fall the
      other way round. A state that stands near where a known route stood
      some ticks later is run on that route's inputs as far as its next
      break and rides the route if they carry it there (`--trials 0`: it
      boards wherever it stands in the route's cell, untried). `--safe` of
      the beam (0.04) goes first to states on the ground, whatever else is
      nearer its target: every merit is a distance or a count of ticks, and
      over a pit the states that best them are the ones falling into it, so
      a stage keeps somewhere to try again from (a search of Samus's course
      lost all of a stage's states on its last crossing without it, twice
      of twice, and completed with it). `--lift` gives the guide the
      fighter's climb (its jumps from `sim.Attributes`, then the moves that rise,
      jumps off walls and launches from a wall that `climb_survey.py` measures
      from the engine, kept per fighter and executable, and its gravity): a
      target is priced by a way that
      climbs no higher above the last floor than that, striking only with the
      special unspent, and each state by what it can still climb: its jumps and
      special anywhere, the rise it is in only straight up, as far as is clear.
      The special's climb is how high it lifts the collision box's bottom, by
      which a fighter lands, measured at the start. The plain
      guide prices any climb at a fixed rate, and on Zelda's course it drew
      Ganondorf's states straight up from the box under the high targets,
      where they cannot be struck, and on Yoshi's course Mario had no way into
      the highest target's cup without the surveyed climbs. Off by default; the
      [course loop](../course-loop.md#recommended-settings) asks for it. `--steer` follows a state that cannot
      act in the air with the stick let go and held hard and half either
      way, where it is otherwise followed let go and hard toward its target.
      What a committed move is worth is where it comes out, and steered all
      the way it comes out anywhere between those two: Ganondorf's climbing
      special lands on the far edge of Zelda's middle platform, slides off
      and acts the next tick, by half a stick held for most of its rise, and
      stands thirty ticks landing a few units short. Unsteered, no state
      shows that landing until the tick before it (found on one side, where
      holding hard happened to end there; with `--steer` on the other,
      thirteen ticks sooner through the high targets, the search 1.7 times
      as long). `--floor x0,y0,x1,y1` puts a floor in an `--order` as a
      place to stand on (slot 16, the next 17): down for a state that stands
      on it with everything before it in the order down, and priced by the
      guide as a target is. Every merit is a way to a target, and a way
      that goes by a floor to have its jumps again is behind at each break
      on it. On Zelda's course the search does go by the floor under the
      fourth target when asked, by a special, which is no sooner; the
      records' way onto it by a double jump it has not found (see the
      evidence log). No search asks for a floor of itself yet. The kept
      states of a stage are each niche's best `--per` by each merit, then
      the best of those up to the beam; a niche is what a fighter is doing
      (its motion and frame, facing, jumps, which way it moves), the button
      it holds and its pad's latent rank, and with `--spread N` its place
      in cells N units wide. Where a stage's states are doing few things
      (a fall) `--per` and not the beam is how many are kept. How fast it
      falls is part of a niche (a fast fall is nearer any target below and
      took a niche of falls whole), and `--each N` keeps every niche's best
      N before any niche has more, where the beam is otherwise filled by
      merit from all of them: together they found the slow fall and double
      jump onto a floor that no beam had (about 300 seconds for 120 ticks at
      beam 1000, holding up to 5,700 states). `--soft` draws a share more at
      random by merit. `--arena N`
      keeps the frontier in a route arena of N workers instead of a process
      per state: the same search (the replies are the same records), about
      one and a half times as fast on sixteen cores, with one-tick branches
      five times as fast and the rollouts, which are the game's own ticks,
      now four fifths of the time. Along a whole route with a band that
      leaves the director's own scoring of a tick's children as the larger
      part of a tick, so with an arena `--scorers` processes (8) score them
      for the cut while the arena's workers are idle: the same scores, a
      third less time an expansion.
      `--order A,B,...` searches an order of the targets on the
      guide alone instead, from the origin or from `--from-tick` of a route,
      and writes whatever completes; a stage that outlasts `--patience` or
      loses every state ends the search with that said in its log, and the
      inputs of the first state through the last stage reached written beside
      `--output` as `.reached.json`. `--vocabulary FILE` keeps what a search learns about which
      pads can differ from which kind of state, on their own tick or a few
      ticks later (the stick on a squat's last tick is the jump's speed
      sideways, read a tick late): it is the fighter's, not the
      course's, and most of a first search's work. `--from-tick` and
      `--until` measure one stretch. A pass over a 790-tick route takes about
      fifteen minutes of the whole devbox and wants it to itself (a tour run
      beside it halves both). Use it on a tour run's route, then
      [`trim.py`](trim.py), and seed the run's manifest with the result.
    - **The order search** ([`frame_orders.py`](frame_orders.py)) tries other
      orders of a kept route's targets with the frame beam. A cost model
      prices every order (a pair of consecutive targets costs the fewest
      ticks a searched route has taken it, or until one has, the guide
      distance between them at the kept route's pace), ranks all of them,
      and the best not yet searched is searched next: the kept route's
      inputs up to where the two orders part, then the rest of the order on
      by the ways every route searched so far takes to each target
      (`frame_beam.py --order --ways`). Its control is the kept order
      searched the same way from the same tick; a search is given up at the
      first target it breaks too late to beat that, and an order ahead of
      its control is searched once more along its own route and becomes the
      kept route. A search given up for any reason teaches what it measured:
      the pairs it took (as a first search's), how long it had spent on the
      pair it stopped at (which bounds that pair until some search takes
      it, and every pair from the same target where the search ended no
      nearer the next than it began: it could not leave), and its inputs to
      the last stage it reached, which are a way for later searches and
      where an order that begins the same way is searched from. An untried
      pair from a target three of whose pairs are known is not hoped at
      under half the least of them: the fit prices a pair by how far apart
      its targets are, and a target in a pit is near nothing. `--tries` orders are searched, each some minutes of the
      whole devbox; `report.json` lists each with its estimate, its control
      and its ticks, and the ticks every pair has taken (`--resume` starts
      a later search from them); `best.json` is the kept route, to refine
      with the frame beam and compare with the refined route it began from.
      `--swaps` first tries each swap of two targets next to each other in
      the order on its own stretch (from the break before the pair until the
      target after it breaks, a few minutes each) and searches whole only a
      swap ahead of the route there: what finds one move that breaks two
      targets, which the model's sum over pairs cannot price. `--windows 3`
      asks the same of every three targets next to each other, each of their
      other orders on its own stretch. `--survey N` asks about pairs of
      targets no route has taken and no search has measured, nearest hoped
      first, each on its own stretch: from the soonest route's break of the
      first target until the second breaks, a minute or two. An untried
      pair is otherwise a fit to the pairs taken and, where a search was
      given up on it, what that search had spent, which nothing revises; a
      pair measured so costs what it took and owes nothing for being
      untried. `--joins N` then searches orders
      that join one searched route's way to a set of targets with another's
      way on from there: two routes with the same targets down, the same one
      last and from within twelve units of the same place are in one state
      of the course, and the order is hoped at the sooner's ticks to there
      and the other's from there on. It is searched from the break before
      the junction (how the last target is come to is part of the way on),
      whether or not the order was searched before, and again only for more
      than was hoped the last time. An order's ticks are those of the route
      it was begun from, and nothing else asks about it again when another
      route comes to stand where it stood sooner. `--moves N` then searches orders one
      move (a target put at another place) from the best `--bases` routes of
      different orders, ranked by the difference the model makes between
      the order and its base, and `--tries N` the model's own picks by
      estimate; `--arena N` runs every search in a route arena. `--seed`
      says the route is some coarser search's: a time to beat and a way to
      go by, with nothing learned from what its pairs took (they are
      several times what the beam makes of them, and would stand as the
      least each pair has taken) and no order begun from its breaks.
      `--known ROUTE...` are routes refined since they were searched, to
      learn from as from the route itself; `--beyond` leaves the orders one
      move from the best routes out of the model's picks, for a search with
      `--moves` running beside it, and `--claims DIR` is a folder shared by
      searches running side by side, in which the first to name an order has
      it and the others pass it over; `--stop FILE` ends a search before its
      next order once the file is there, and `--hopeful` makes its picks by
      what is hoped of each order, with nothing added for pairs untried.
    - **Stretch polish** ([`polish.py`](polish.py)) searches a refined route
      again a stretch at a time at settings too dear for every pass:
      `polish.py --case CASE --route ROUTE --output DIR --build-dir BUILD
      --vocabulary FILE [--jobs 3] -- --each 2 --steer --lift`. Each stretch
      runs from the break before one of the route's targets until the
      targets `--ahead` (2) past its own are down, and is judged there
      against the route; `--jobs` run at once, each reading the one
      vocabulary without writing it (`frame_beam --frozen`) and with a seed
      of its own, so a stretch searched again finds what it found. The `--confirm` stretches furthest ahead are searched
      on to the route's end, the soonest route kept, and the pass made
      again from it (a stretch judged before the tick the kept route was
      searched from is not screened again). On Zelda's course it took the
      loop's 717-tick route to 703, under the record, in a pass of under
      four hours.
    - **Route paring** ([`pare.py`](pare.py)) takes out of a route the inputs
      that do nothing: `pare.py --case CASE --route ROUTE --output FILE
      --build-dir BUILD`. Each tick's pad is replaced by something plainer
      (nothing, the pad before held on, its stick alone, its buttons alone)
      where every later state of the route stays as it was, the engine's
      own hash aside (the fighter's few ticks of stick history differ after
      any edit and show in nothing else). A searched route has the pad a
      search tried on every tick, most of them spent in something no pad
      changes: on Yoshi's course 419 input changes came to 207 in seven
      seconds, the pared route matching Dolphin through completion
      (`pared-yoshi-534-01`). It makes nothing sooner and no search cheaper
      (a trim of the pared route found what a trim of the route did); it is
      for reading a route and setting it beside a player's. The loop pares
      its best route as it ends (`pared.json`).
    - **The course loop** ([`frame_course.py`](frame_course.py)) is those
      tools in turn, unattended, from a seed route (or from the origin
      without one) to a refined one:
      `frame_course.py --case CASE [--seed ROUTE] --output DIR --build-dir
      BUILD --arena 32 --vocabulary FILE [--target TICKS] [--lift] [--steer]`. A round is the
      order search (the first from the seed; later ones three searches side
      by side on a third of the arena each and sharing their claims, each
      making joins (`--joins`, two) and moves while any is hoped better and then a pick (the least,
      through where the fighter stands, of the few orders least by their pairs' sum),
      and all making no further order once one has a
      route sooner than the best; one search leaves a third of its workers
      idle while its director cuts and two leave as much of the host; one
      that ends while the others go on has its share taken by another), then
      each of the round's routes that is sooner than
      the best or within `--near` of it trimmed, searched once more along
      itself at `--beam` with other orders' best routes as ways, and
      trimmed again (a route refined alone twice, the second pass keeping a
      stage's states longer, `--wide-delta`); the best route itself is
      passed again, first, while its own last pass gained; the next round
      resumes from every report with the refined routes as known. The order model has to hear what refining
      made of a route, and a round's routes have to be refined before they
      are set against a best route that has been: both were done by hand
      on Donkey Kong's course, and each was worth the result. It ends at
      `--target`, after `--idle` rounds that kept nothing, or at `--rounds`
      or `--hours`. Short of the target, `--deep N` then passes the best
      routes of the soonest N orders whole once more with every niche's
      best kept first (`--deep-each`, 2), two side by side, and `--polish N`
      after that polishes them a stretch at a time: dearer tiers, each on
      what the rounds made, asked for when a time is worth the hours.
      `course.json` is its account and `best.json` the route; a run that
      ends leaves those, its rounds' routes and one vocabulary
      ([`tidy.py`](tidy.py), which also names each search's scratch folder
      for its process, removes those of processes gone, and ends a loop's
      tools with the loop). Run again on the same folder it goes on from the next round;
      `frame_course.py status DIR` prints where a folder stands, the round
      under way included. How to run it: [course-loop.md](../course-loop.md).
      A route is a prediction until its capture matches
      ([`route_capture.py`](route_capture.py)).
- **[`sim.py`](sim.py)** is the simulation wrapper the floor graph and a future
  learned controller share: reset to a kept state, act, observe. A `World` holds one
  origin's context (server, root snapshot, target track, geometry guide, calibrated
  attributes); a `Start` is a parked snapshot episodes fork from (`world.start(pads)`,
  `start_recorded(tick)`, `start_archive(starts.json.gz, rng, n)` from a search's
  grounded cells); a `Sim` is one episode. Actions: one of 90 (nine stick directions
  times none, jump tap, jump hold, attack, special, shield and four c-stick presses)
  held `k` ticks (default 6) with a release tick inserted when the pad already held
  the button, or a movement-option program. `SimBatch.step_all` pipelines many sims
  on one thread (all requests sent, then replies read in order), using the binary
  state reply where available (`World.binary`). The observation is a fixed-order
  float vector (`OBSERVATION_NAMES`): fighter state (the motion id never appears
  raw), goal offset, bearing and guide distance and descent, 16 rays to the nearest
  solid line plus the nearest pass-through platform within 60 units, measured
  attributes and episode time. Attributes are measured, never tabled
  (`Attributes.calibrate`: hop heights, aerial jumps, fall speeds, air and run speed,
  wall-jump displacement, specials), cached per origin and executable under
  `local/search/sim/calibration/`. Every reached state replays from its pads
  (`Sim.route`, `World.verify`). `bench_sim.py` measures throughput; `probe_graph.py`
  is the fixed-option smoke test of floor reachability.
- **[`graph.py`](graph.py)** builds a pairing's floor graph with the search itself:
  nodes are enabled floor lines; one search per launch floor runs with
  `Search(floors=...)` (every other floor a goal) and records the first grounded,
  input-enabled landing on each with its pads; reached floors become launch floors,
  breadth first. Every edge is cold-run and its landing floor checked. The report
  (`btt.floor-graph.v1`, `local/search/graph/`) holds edges, launches, per-floor
  statistics and shortest paths from the spawn floor; `graph.py show` prints it.
  Moving floors are priced at their start-of-run positions. `--graph` prices targets
  through the floors and seeds replayable graph routes, and `--any-order` lets a
  puzzle goal break after other targets. Off by default: it does not help on Fox
  ([verdict](../navigation-search.md#mechanisms)).
- **[`puzzles.py`](puzzles.py)** measures movement on its own: a puzzle is an
  origin, a prefix of inputs and one target to break, scored by the ticks from
  the prefix to the break and the wall-clock and branches to find it. `build`
  cuts an origin's recording at each break (from the state after break i, break
  the target the human broke next, with the human's tick count as the reference;
  the recording supplies the start state and the bar, never inputs) and adds
  scratch puzzles (each target from a calibration origin's start, no
  reference). `run` takes a suite and the search's flags, stops each puzzle at
  its first solve (`--improve` keeps going) or its budget, and writes
  `results.jsonl`, each solving route, archive dump and heatmap under
  `local/search/puzzles/<name>/`; `compare` prints runs side by side.
  [`puzzles/fox.json`](puzzles/fox.json) is Fox's suite.
- **[`heatmap.py`](heatmap.py)** draws an archive dump: one panel per count of
  broken targets with the collision lines, the targets and every cell coloured
  by tick and sized by picks, and the learned guide corrections shaded, so a
  stall (a crowd of often-picked cells at the foot of a wall) is visible.
- **[`stage_view.py`](stage_view.py)** is the stage viewer: real courses,
  generated and jittered stages, stage files, stage elements (with live knobs
  through `stage_elements.preview`) and run directories, drawn in a browser with
  line kinds, solids, hazards, ledges, targets with their hurt sphere to scale
  (the course's Mato article, radius 6.6) and their clearance from walls and
  ceilings, the camera and blast-zone frame, stage pieces' bounds, the
  `reachability.py` fill, the animation loop on a tick slider, measuring and
  reach tools, archive, tree and start cells, trajectories and two-pane
  comparison. Its Suite tab (and `export OUT.html suite:FOLDER`) is a review
  gallery of a stage suite: each stage's oracle outcome, never-broken targets,
  pieces and fill verdict, opening into its oracle run. `stage_view.py serve
  [--build-dir B]` runs it on `http://localhost:8765/`; `export OUT.html SPEC... [--run DIR]` writes
  one self-contained page. Python evaluates the model and ships each frame's
  joint offsets, visibility and target positions, so the page only adds offsets:
  it never reimplements key-stream decoding or the loop rule, and
  `test_stage_view.py` holds both its Python and JavaScript reconstruction to
  `Geometry.expected_lines`. Routes carry pads only, so with `--build-dir` they
  are replayed natively for their trajectory. Held-out courses and seeds load
  like any other, under a held-out badge and banner. Courses whose animation
  `from_course` cannot express show their descriptor pose with a warning.
- **[`run_view.py`](run_view.py)** is the run viewer ([design](../run-viewer.md)):
  discovered routes catalogued as `btt.run.v1` runs (`register`, files under
  `research/target-test/runs/`), unregistered run directories scanned read-only
  (`--scan LABEL=DIR`), each replayed once per build through the route server
  (state, items, collision lines and the fighter's silhouette per tick, cached
  under `build/run-viewer/cache/`) and played back in a browser: hurt capsules,
  ECB and active hitboxes, pause, scrub, single-tick step, break jumps, the
  scene tick, match frame and in-game timer together, the pad of each tick, and a
  filterable table of runs by fighter, course, evidence status and time. The
  silhouette is the server's 'F' reply (`native_route_fighter`), read-only like
  'G' and 'I'; it applies each hurt capsule's bone transform itself because the
  game refreshes hurt positions only when a hitbox is near. `serve`
  listens on every interface (port 8766; `scripts/linux-host/btt-run-viewer.service`
  runs it as a user unit). It also serves the DTM conversion page (`/convert`,
  [conversions](../lua-exports.md#conversions)) and the
  [search dashboard](../search-dashboard.md) (`/search`). Replay output is native-only
  and labelled so; evidence statuses come from `local/routes`. `test_run_view.py` holds the envelope, the
  claims, the compression the page reconstructs (Python and node) and the API.
- **[`geometry.py`](geometry.py)** turns the server's collision lines (route_server.c
  'G': every line where it is now, moving joints included) into path distances to
  each target around the solid lines, climbing costing more than level travel,
  sampled along a neutral run so moving geometry gets fields of its own. It takes
  milliseconds and stores nothing.
- **[`techniques.py`](techniques.py)** builds techniques from the fighter's own state:
  short and full hops and wavedashes timed from its jump squat, air dodges in every
  vocabulary direction (wavelands down, climbs up), fast fall, double jump, shield
  drop on platforms (the stick inside the drop window the shield's spot dodge and
  roll checks leave) and wall jumps against a wall for fighters that can. Stick directions
  are the cardinals, the diagonals and shallow angles 10 to 30 degrees off
  horizontal.
- **[`portfolio.py`](portfolio.py)** varies the target order: one constrained search per
  opening, `--parallel` at a time sharing `--cores` workers. Successive halving
  keeps the better half and doubles their time each round; an arm resumes from its
  best route and its frontier (the earliest state at each count of broken targets,
  which every search writes), so one that has not completed keeps its progress.
  While its opening is incomplete, an arm's guidance aims at the next required
  target rather than the nearest.
- **`route.search`** ranks named routes by completion, then a live horizon, then failure;
  then targets remaining and original timer frames. Native stops are reported,
  never scored.
- **[`trim.py`](trim.py)** shortens a completing route: walking its ticks in order,
  it branches every edit at a tick (drop the next 1..k inputs, move an input change
  one tick earlier or later), keeps the one completing earliest if it beats the
  route, and repeats until a pass accepts nothing; `--techniques` also tries each
  technique the tick's state allows, with the rest of the route shifted by up to
  two ticks. Each worker holds a route server
  in lockstep and every candidate is scored before choosing, so the result does not
  depend on the worker count (`--workers`).
- **[`shortcuts.py`](shortcuts.py)** experimentally replaces longer movement
  windows between grounded locomotion landmarks. It proposes shorter neutral,
  run, partial-stick, brake and reversal inputs, then replays the preserved
  suffix. Endpoint position/velocity only allocate trials; they never establish
  state equivalence. The first requested `--goal` break must retain the original
  target order and occur sooner; without `--goal`, the objective is earlier
  course completion. Every accepted edit is cold-replayed, and subsequent passes
  retrace the changed route. Defaults: eight windows, 128 proposals per window,
  one pass, 240-tick maximum window and 96-tick maximum replacement. This initial
  proposal family repositions on the ground; it does not synthesize arbitrary
  aerial transfers or import segments from other branches yet. Reports separate
  replacement/suffix work, rejected continuations, and native-stop reproducers.
  Existing routes/reports are preserved. Example:

  ```sh
  .venv/bin/python -B research/target-test/native/shortcuts.py \
    --case CASE --route ROUTE --build-dir BUILD --goal 6 --workers 2 \
    --output build/<fresh-directory>/shortcut.json
  ```
  Search, puzzles and portfolio also accept `--shortcut-passes N` (default 0,
  disabled) to run this refinement after successful discovery, after releasing
  search snapshots. Tune it with `--shortcut-windows`, `--shortcut-candidates`,
  `--shortcut-max-span`, `--shortcut-max-length` and independent `--shortcut-seed`.
  A supplied puzzle/search prefix is protected exactly. Reports separate raw
  discovery quality/work/time from refinement quality/work/time, including replay
  work and native failures. Refinement has its own bounded proposal budget and
  is outside the discovery time/tick caps; `pipeline_seconds` in search includes
  session transitions as well. A native failure saves diagnostics and a reproducer
  and is raised instead of being treated as a rejected shortcut.
  Puzzles preserve `.first.json` and `.discovery.json` alongside the final route,
  `.trace.json` and `.shortcuts.json`. With refinement enabled, puzzle `ticks`
  means the final interval; `discovery_ticks` retains the raw best interval.
  Search retains its discovery outputs and writes `best-refined.json` or
  `solved-refined.json`; portfolio ranks and resumes from the refined completion.
- **[`reorder.py`](reorder.py)** varies a completed route's target order as
  segment puzzles: the route is cut at each break and, from that state, a
  search must break one of the next `--lookahead` later targets of the route
  first, seeded with the original route so the remainder can splice back once
  the pulled-forward target is broken. A candidate completing sooner replaces
  the route; passes repeat until none does. Every candidate is an ordinary
  `search.py` run under the given budget (`<output>/pass-<n>/<break>-t<slot>/`),
  the report lists them all, and the result is a prediction until captured.
- **[`route_capture.py`](route_capture.py)** validates a route against Dolphin
  without a human step. `submit` predicts the route natively, writes its movie,
  prepares its request (a completion requests its time, a failure the failure
  outcome, a live route a bounded interval) and captures it on the host's
  runtime; `finish` imports the case and compares the native run. `calibrate`
  makes a pairing's first capture
  ([calibrations](dtm-validation.md#calibrations-and-mismatch-pairings)), whose
  case becomes the pairing's origin. Records land in `local/routes/<name>/`.

```sh
E=build/<iteration>/native-gate
C=research/target-test/local/phase5/fox-search-01-case/case.json
.venv/bin/python -B research/target-test/native/route.py extract --case $C --output build/scratch/fox.json
.venv/bin/python -B research/target-test/native/route.py run --case $C --route build/scratch/fox.json --build-dir $E
.venv/bin/python -B research/target-test/native/route_capture.py submit --case $C --route build/scratch/fox.json --name fox-route-01 --build-dir $E
.venv/bin/python -B research/target-test/native/route_capture.py finish --name fox-route-01 --build-dir $E
```

**Throughput** ([`bench_route.py`](bench_route.py); 2026-10-12, Ryzen 7 7800X3D,
8 cores / 16 threads, WSL2, optimized build, Fox snapshot at tick 120, batches of
64 branches per worker): a cold start is 8.6 ms; a quiet tick about 0.035 ms and
a fork about 0.6 ms. One worker gives about 1,500 one-tick, 960 eight-tick, 270
sixty-tick or 45 six-hundred-tick branches per second; 16 workers about 12,300,
8,600, 2,170 and 440 (130,000 to 264,000 ticks/s for long branches). Scaling is
near linear to 4 workers and about 0.75 per thread beyond the 8 physical cores.
A server's resident set is about 13 MB.

In a search the forks do not scale like that, because its servers are all one
process tree (2026-11-15, Ryzen 9 9950X3D, 16 cores / 32 threads, native Linux):
with 500 parked states the machine spent 45 to 80 percent of its time in the
kernel, and a branch cost 0.4 ms of processor time alone and well over 1 ms in
a search. A frame-beam stretch of 133 ticks at 500 states took 284 s on fork
snapshots and 177 s in an arena of 32 workers: expanding went from 82 s to 16 s,
rollouts (a million of them, about seventy ticks each) from 146 s to 128 s, and
the director's own cut is 25 s. `-mfma` took a third off a tick (thirty-tick
rollouts from 1.7 ms to 1.1 ms on a loaded machine).

**Tick-to-poll schedule.** A tick consumes every second four-port poll group, except
that the emulated poll clock gains a group about every 500 ticks, and that tick
consumes the very next group. Every qualified capture places the gains at the same
absolute movie records (7780, 11776, 15780, 19776: 7780 + 4000k, less 4 for odd k),
whatever the course or load length (`route.consumed_offsets`). Later positions are
extrapolated; a wrong one rejects at import as an input-alignment mismatch.

[`course_replay.py`](course_replay.py) keeps the normalized course record type
(`ControllerRecord`) that the smoke and tours write branches in.

## Source map

| Area | Files |
|---|---|
| Host runtime | `host.c`, `host.h`, `package.h`, `runtime_setup.h`, `native_fighter.h` |
| Scene, fighter and skeleton boundaries | `skeleton.c` (gameplay entry point), `skeleton_services.c`, `scene_plco.c`, `wait_boundary.c`, `animation.c` |
| Course | `course.c`, `course_target.inc`, `status_native.c`, `startup_aux.c` |
| Input | `controller_native.c`, `controller_raw.c` |
| Scripts, effects, items | `command_native.c`, `overlay_native.inc`, `effect_native.c`, `effect_generic.inc`, `item_native.c`, `article_generic.c`, `projectile_native.c`, `hud_rng.c` |
| Build | `build_skeleton.py`, `whole_units.py`, `build_setup.py`, `build_commands.py`, `build_*.py` closures, `build_identity.py`, `iteration_cache.py` |
| Numerics | `math_runtime.py`, `msl_math.h`, `numeric_math.py`, `sdk_math.py`, `fma_contraction.py`, `fma_sites.py`, `numeric_audit.py`, `platform_numeric.py` |
| Assets | `prepare_*.py`, `attribute_layout.py`, `definitions.py`, `runtime_backend.py`, `virtual_stage.py`, `fobj.py` |
| DTM validation | `validate_case.py`, `dtm_intake.py`, `dtm_reference.py`, `trace_core.py`, `dtm_native.py`, `stream_validation.py`, `capture_identity.py`, `check_raw_controller.py`, `validation_contracts.py`, `validation_compare.py` |
| Worklists and ratchet | `ratchet.py`, `frontier.py`, `fighter_inventory.py`, `coverage/` |
| Routes and search | `route.py`, `route_server.c`, `route_arena.c`, `arena.py`, `quiet_output.c`, `route_capture.py`, `bench_route.py`, `search.py`, `mined.py`, `virtual_dataset.py`, `trim.py`, `shortcuts.py`, `techniques.py`, `geometry.py`, `portfolio.py`, `puzzles.py`, `heatmap.py`, `stage_view.py`, `run_view.py`, `rl_course.py`, `rl_course_train.py`, `rl_tour.py`, `rl_tour_train.py`, `rl_tour_dig.py`, `frame_beam.py`, `frame_orders.py`, `frame_course.py`, `polish.py`, `pare.py`, `climb_survey.py`, `shot_survey.py`, `tidy.py`, `searchctl.py`, `search_launch.py`, `search_status.py`; `course_replay.py` and `replay.py` (component probes' course runs) |

## Evidence

- **Floors:** [`coverage/ratchet-floors.json`](coverage/ratchet-floors.json) records each
  qualified case's matched prefix and expected stop, bound to case and reference hashes.
- **Qualified DTM cases** and their Dolphin references live in ignored `local/`
  ([local data](../local-data-manifest.md)).
- **Checkpoints:** the `*-checkpoint.json` files are frozen records of executable
  milestones as of their date. `phase3`/`phase4`/`phase5` record the DTM workflow
  foundation; the `wait-*` files record the incremental calibrated Pichu port
  (scene startup, stage, Wait, neutral, landing, input, target, failure, routes,
  replay and search). Later records supersede earlier stated limits. They carry
  results and asset/package identities, not source hashes; earlier provenance hashes
  are recoverable from commit `75306a3029c8f09605bc88f7fbea678f39757eea`
  ([archive](../archive.md)).
- **Coverage worklists:** `coverage/<fighter>.json` records each fighter's work items
  and their evidence. Their case citations name the Windows-era recordings, none of
  which is on a Linux host; the items have not been re-evidenced against the current
  floors. `coverage/phase5-guard-audit.json` (route-guard migration ledger) is
  historical.

## Known limits

- Support is exactly what the floors and matched route captures cover
  ([current state](../native-plan.md#current-state)). Moves and courses those cases
  do not reach have no Dolphin evidence.
- Contact and inventory geometry beyond the compared fields, joint matrices and
  sanitizer leak detection are not independently qualified.
- Snapshots are forked processes, or images in a route arena, which is held to
  the fork server by test and not by a state audit. A route's prediction is
  native-only until its capture matches.
- Menu, profile, OS timer and hardware polling equivalence are outside the model;
  input enters at a declared controller boundary.
