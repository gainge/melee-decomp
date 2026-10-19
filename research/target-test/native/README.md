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
.venv/bin/python -B research/target-test/native/gate.py --skip-build --build-dir build/<iteration>/native-gate
.venv/bin/python -B research/target-test/native/gate.py --list
```

`gate.py` builds `<out-root>/native-gate` and `native-gate-sanitize` (ASan/UBSan)
from the current tree with `build_skeleton.py`, then runs every test on both builds.
A test that compares builds runs once, on the optimized build with the sanitized one
as its comparison, so it covers both without a second sanitized run. Reports go to
`<out-root>/native-gate-runs/<timestamp>/`. A full run is 68 test runs. Timings
measured 2026-10-06 are in [divergence-loop.md](divergence-loop.md#iteration-cost);
the checkout's filesystem dominates them (see
[running from the WSL mount](#running-from-the-wsl-mount)).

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

### Running from the WSL mount

A checkout under `/mnt/c` is served by 9p, where each file open or stat costs
milliseconds; hashing 2,300 sources takes 29 s there and 0.13 s on ext4. The
caches above remove most repeated hashing, but every per-file stat, header read
and object write still pays the mount's latency. Keep the checkout, its `.venv`
and `build/` on the Linux filesystem; `research/target-test/local` may stay on
the Windows side (Dolphin writes there) behind a symlink, since artifact paths
are canonicalized (`dtm_intake.canonical`).

Reads through that symlink can fail with `OSError: [Errno 12] Cannot allocate
memory` while gigabytes are free. Each 9p read request (`msize=65536`) needs a
contiguous 64 KiB kernel buffer, and once a build has filled the page cache,
memory can be too fragmented to supply one (`dmesg`: `page allocation failure:
order:4` under `p9_client_read`). Fewer concurrent readers make this rarer, so
run the full gate with `--jobs 8`. A gate failure whose traceback ends in a file
read is this, not a regression: rerun the same builds with `--skip-build`.

The gate covers:

- **Full-reference floors** (`fighter_structure`): every qualified DTM case on both
  builds against [`ratchet-floors.json`](coverage/ratchet-floors.json); see the
  [divergence loop](divergence-loop.md#fix-and-revalidate).
- **DTM machinery** (`dtm_cases`, `iteration`, `validation_cases`): intake and
  mapping rejection, streaming, first-failure stop, caches and contracts.
- **Retained calibrated-seed comparisons**: the Pichu route through completion
  447, failure 177, fighter hits, first target, input, intro, landing and numeric
  fixtures, all through the shared course path against pinned
  [Dolphin captures](../reference/README.md), plus deliberate corrupted-asset
  rejection.
- **Cast-wide offline checks** (`command_decode`, `attribute_layout`,
  `article_survey`, `host_headers`): every fighter archive's action scripts decode,
  its typed attribute floats are finite, registered fighters' articles convert, and
  host header overrides decode as on the GameCube.
- **Numerics** (`numeric_audit`, `ground_numeric`, `quat_numeric`): every compiled
  original function's fused multiply-adds, square roots and math calls against the
  original objects, plus bit oracles for the emulated SDK routines.
- **Replay/search** (`course_replay`, `course_search`, `replay`, `target_search`):
  determinism (A/B/A) and branch scoring.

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

A virtual stage ([`virtual_stage.py`](virtual_stage.py)) is synthetic static
collision geometry, a spawn point and ten target positions run by the unmodified
engine: fighter physics, item physics and target breaking are the original code on
the original fighter and item data, and only the map is invented. They exist to
give a geometry-general movement model a training distribution the 25 real
courses cannot supply. They are training data only: nothing run on a virtual
stage is captured in Dolphin or registered as a floor, and `RouteSession` marks
such sessions with `virtual_stage`.

The map reaches the engine as the course's own geometry does. `prepare_stage.py`
writes the stage's vertices, linked and flagged lines, global ranges and one
collision joint into the `BTTSTG5` block in place of the host course's, followed
by a `BTTVST1` trailer: a count of `(slot, x, y, z)` world positions for the
host's semantic joints (slot 0 the spawn, 199 to 208 the targets, optionally 148
to 152 the camera and blast-zone points). The pairing's course archive remains
the host for everything else: its model trees, the Mato article, the GroundParam
camera and blast zones, its stage callbacks. `skeleton.c` parses the trailer
after the geometry it applies to and requires the virtual shape (one joint
whose ranges are the global ranges, which tile every line in the four static
groups, and whose bounds enclose every vertex), then `course.c`'s
`native_course_virtual_prepare` sets each named joint descriptor's translation
so that the chain's summed translations equal the requested position, with the
same ancestor-identity reasoning `prepare_stage.py` uses, before the original
startup instantiates the tree, loads the map through `mpLibLoad` and spawns the
targets at the joints. After startup it checks the live tree: each overridden
joint's world position equals the request exactly, no binding from the archive
or the host's `StageData` table reaches any collision joint, and the host's
touch-line callback answers no line (hazards key on the host's own joint
indices).

Two checks relax on virtual courses only. The host's collision joint bindings
are dropped: they name the host's joints and would bind the single virtual joint
to a host model joint, moving it with the host's animation; unbound, the original
load leaves it static. The host's joint animation is removed from each overridden
semantic joint: its frame-zero keys would replace the requested translation
(Fox's course moves targets 199 and 204), and moving targets are out of scope;
the constructor's live-track count check follows. Every other loader check stays
active, and a real course's package is byte-for-byte unchanged.

[`test_virtual_stage.py`](test_virtual_stage.py) is the correctness evidence: Zelda's
course (no bindings, no hazards, no animated semantic joints) fed through the
virtual path replays the Zelda and Sheik recordings exactly, every observation line
after startup identical through completion; Fox's course diverges only where its
moving targets must. Generated stages load as written (the server's geometry
equals the generator's lines, the targets are live items at the spec positions
once their first physics tick returns them to their joints, the fighter starts at
the spec spawn) and a short search on an easy one breaks targets.

Static geometry only, for now. Moving collision, hazards and moving targets were
spiked on 2026-10-18 (navigation-search.md, "Virtual stages with moving geometry,
moving targets and hazards"): the engine moves geometry by binding collision
joints to animated model joints, moves targets by animating their joints, and
hurts through the course's touch-line callback, which answers a hit record per
line. [`fobj.py`](fobj.py) is the codec for the engine's key-frame streams that
every moving element needs (every track of every course decodes and re-encodes;
gate `fobj`); the designed `BTTVST2` trailer carries a synthetic map object
(tree, tracks, semantic pairs, bindings, hazard table) in place of the host's.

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
  the game's. Unless opened with `observe=True` the server is quiet
  ([`quiet_output.c`](quiet_output.c)): every observation emitter still runs, with
  its arguments and consistency checks, so a quiet run stops where an observed one
  does, but nothing is formatted, which is about two thirds of a tick.
- **`programs`** (on the server or on a snapshot) runs state-triggered moves
  ([`route_server.c`](route_server.c) 'N'; legacy 'M' remains accepted): each program is a list of `Step`s,
  each holding a pad at least `min` ticks, then until a condition on the
  fighter's state holds or `max` ticks (grounded, airborne, touching a wall,
  falling, actionable, motion changed, a target broke, near the floor below). The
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
- **[`search.py`](search.py)** is the archive search. Bins key a state by its broken
  targets, coarse position and fighter state and its movement category (free
  movement, a committed action by its motion, damage, special fall, ledge), and
  keep the earliest state reaching each, with its snapshot (capped, and shed when
  memory runs short; evicted ones are kept again from their parent or the root).
  While input is disabled (the entry) each tick is its own bin, so a search needs
  no seed route: the start state alone is enough (`--seed-route` and
  `--seed-recorded` add routes). Each round picks a count of broken targets,
  mostly the deepest reached, then a bin by one of three policies: guided (an
  early tick plus travel time to the next target, by the path around the walls
  from [`geometry.py`](geometry.py), at a speed the search estimates from its own
  progress), flood (the earliest arrivals, each expanded about once) and novel
  (coarse regions picked least); when the deepest progress stalls, picks shift
  from guided toward flood and novel. A bin within reach of its next target is
  struck once: every attack direction, c-stick, special and short-hop aerial.
  Macros run as programs, and some open with a state-triggered move: a waveland
  air dodge near the floor, an action at a jump's apex, a wall jump on wall
  contact, or a grounded technique on landing, optionally first waiting until the
  fighter can act. Macros of jumps, attacks, specials, shields and stick holds over the
  technique vocabulary, some opening with a technique, branch from it. A bin ahead
  of the best route's nearby states splices the best route's remaining inputs.
  `--order` requires an opening (or a whole order), judged on the server's break
  order; `--ceiling-frames` is the time to beat, reported but never a bound (a
  first completion needs the deep exploration a bound would cut off).
  Half the non-strike proposals are movement options from
  [`navigation.py`](navigation.py): sustained running jumps, double jumps, wall
  jump chains and upward air dodges, compiled to programs whose steps wait on the
  fighter's own state. Half of each batch are broad samples and half refine the
  batch's best families from the same snapshot. Their `--movement-limit`
  defaults to 120 ticks; ordinary macros keep their 48-tick budget. The options
  use no course coordinates or recorded inputs.
  Two bounded side pools keep states the archive's earliest-arrival rule would
  discard, both fed by the intermediate arrivals the server observes along every
  program (motion and contact changes, step boundaries and target breaks, at
  least four ticks apart and at most 32 per program; the main archive keeps only
  end states and target progress). The launch pool (`--launch-cap`, default 256,
  at most 32 per surface) protects grounded, input-enabled setups on distinct
  surfaces and in distinct position/speed bins, and takes a third of each round's
  picks, cycling surfaces without a target-distance preference; surfaces come
  from sampled collision lines with a spatial fallback, an advisory association
  on moving stages. The approach pool (`--approach-cap`, default 256) separates
  contact, drift and jump-resource contexts near the next target, favours target
  proximity within each, and takes about a third of the remaining picks. Pool
  prefixes replay through the native runner; they are not injected states, and
  pool snapshots share the memory cap.
  The learned guide raises the Dijkstra distance where a round's expansions make
  no headway (a real-time heuristic update: a cell's estimate becomes at least
  the cheapest of its successors', and barren cells cost a whole macro, spreading
  to their guide neighbours), since the field prices a climb above a jump's
  reach as nearly free; it also scales every policy's pick weight by the
  region's yield of new cells per pick.
  These four mechanisms are the defaults because each is necessary for a
  clean-start Fox alcove entry on the [pruning benchmark](../navigation-search.md#pruning-benchmark-2026-10-14);
  `--no-movement-options`, `--no-launch-pool`, `--no-approach-pool` and
  `--no-learn-guide` switch them off for ablations, in search, puzzles and
  portfolio alike.
  Search and puzzle runs accept `--max-program-ticks` to cap simulated branch work at
  round boundaries, alongside the wall-time cap. A final round may exceed the
  tick budget; reports retain actual work. This excludes setup/guide/replay work.
  `--log-branches` writes every ordinary proposal and its arrivals, with the
  realized advantage, to `branches.jsonl.gz` in the output (puzzles: one per
  puzzle): the dataset for mined macros and learned proposers.
  Search's `--first-solution` stops discovery at the first successful round and
  suppresses the inline trimmer. With no `--goal`, success means all ten targets;
  with a goal, it means that target under the requested opening order. Its `first`
  report records discovery work and whether success came from supplied inputs.
  `first.json` preserves that round's successful route before later improvements;
  seeded success also writes the usual raw result even when no round executes.
  Archive bins retain the full jump-use count, including multi-jump fighters.
  Puzzle runs support the same flags and record execution counters, source and
  executable hashes, and per-frame traces of solving continuations. See the
  [navigation experiments](../navigation-search.md) for evidence and limitations.
  The wall-guidance campaign also supplied exact Mario cape-retirement failures.
  [`test_item_effects.py`](test_item_effects.py) retains them: supported items
  cancel pending effects with the original queue-clear routine, including when
  death cleanup precedes the effect flush. Cancellation must not spawn particles
  or consume shared RNG.
  Only completion time is scored. `--prefix-route` with `--prefix-ticks` starts
  the search that many inputs into a route, and `--goal` makes it a navigation
  puzzle: the first state breaking that target is kept (`solved.json`) and later
  rounds only look for an earlier one; the goal is the implied opening, judged
  on the breaks after the prefix. Every run ends with `archive.json`, the
  archive dump for `heatmap.py`.
- **[`envelopes.py`](envelopes.py)** measures a fighter's projectile reach. A
  calibration probe fires every special over a fixed vocabulary (each stick
  direction, standing and at the top of a full hop, tapped, held and tapped
  twice for charge moves) from the origin's standing state facing each way and
  records, through the server's item report (`route_server.c` 'I': kind,
  serial, position, velocity, facing, owner, air, state, enabled hitboxes),
  where the items it spawned go while they can hit, as (ticks since the press,
  offset ahead, offset up) from where the fighter began the variant; cached per
  origin and executable beside the attribute calibration. Nothing is authored
  per fighter: a fighter without projectiles has an empty envelope. Geometry is
  not modelled, since projectiles die on walls, bounce or ignore geometry for
  part of their path; the probe fires on the course itself, so a wall near the
  spawn truncates what it sees (Fox's lasers reach 104 units from the open
  side of his pit and die on the other wall). The search therefore grows the
  envelope as it goes: each surface the launch pool admits a grounded state on
  is probed once from that state (one surface a round, counted as
  `envelope_probes` and `envelope_ticks`), new trajectories reseed the guide
  and every cell may try projectile strikes again; the grown envelope is in
  `archive.json`. The search's `--projectiles` uses the envelope two ways: each target's guide field is also
  seeded from every position the target lies at an envelope offset from, at the
  flight's ticks times the guide speed, so a firing position is priced like an
  approach; and a cell whose offset to an unbroken target the envelope covers
  (within 10 units, beyond the ordinary strike radius) tries the covering
  specials once as strikes, each held until the projectile is due. The
  server's actual break decides and the learned guide prices misses up, as it
  does walls. Off by default until measured on the benchmark
  ([`puzzles/projectiles-v1.json`](puzzles/projectiles-v1.json)).
- **Reach pricing** (`--reach-pricing`): the guide prices a state by the best
  of its own position and the positions its unspent resources can still lift
  it to, each lift costed as a climb: a full hop when grounded, each aerial
  jump left, an unspent wall jump and the best special while the fighter is
  in free movement, all from `sim.py`'s measured attributes, which now include
  each special pressed at the top of a full hop (the height it gains and the
  sideways carry; calibration schema v2). The field alone prices a ledge above
  a wall as unreachable, so a state poised below it with jumps and a special
  left looked no better than one on the floor. The apex-triggered move's menu
  also offers a special (neutral, up, forward or down) beside the double jump,
  air dodge, fast fall and aerial. Off by default until measured.
- **[`families.py`](families.py)** resamples the search's ordinary macros by
  what they achieve. With `--families` each macro is drawn by family (its
  opening: plain, a technique class the state allows or a server-timed move;
  its press; its stick direction class relative to facing), and every proposal
  is credited with the headway its best arrival made against the guide beyond
  what the guide expected, in macros at the guide's travel speed (the
  quantity the learned guide compares). Families are then drawn by a clipped
  exponential of their decayed mean advantage per (airborne, wall contact)
  state class, floored so none is excluded: advantage-weighted regression's
  rule, applied online within one run to the search's own branches. Weights
  start neutral and nothing is authored per fighter or course; the report's
  `families` summary lists the best and worst arms and `archive.json` holds
  the table. Off by default until measured on the benchmark
  (`local/search/families/`).
- **[`mined.py`](mined.py)** turns branch logs into a library of macros worth
  proposing again and replays them (`--mined PATH`, a library file or a
  directory holding `<origin id>.json`, in search, puzzles and portfolio
  alike). `mine` keeps a logged proposal when its realized advantage is in the
  top share of its state class (airborne, wall contact, jumps used, motion
  category), when an arrival broke a target, or when an arrival landed in free
  movement on a floor other than the one under the cell; each kept row is a
  segment holding the program with its conditions (so a replay re-times itself
  on the new state), the class, a signature of the geometry around the cell
  (`sim.py`'s sixteen rays quantized to thirds of their range, plus a platform
  bit), the family if one was drawn, and its provenance, with identical
  programs merged and at most `PER_CLASS` segments per class by advantage.
  In the search a quarter of each pick's ordinary macro slots are drawn from
  the segments of the cell's class, those of the cell's signature first, the
  class alone otherwise, and the random generator where the class is unknown;
  replays are logged with a `mined` key, never credited to the families
  bandit, and counted as `mined_branches`, `mined_signature_hits` and
  `mined_class_misses`. The library is data the search produced, so a library
  mined on one pairing applies to any other; whether it helps is measured on
  the benchmark ([mined macros](../navigation-search.md#mined-macros-2026-10-18)).
  Off by default.
- **[`virtual_dataset.py`](virtual_dataset.py)** runs the search with the
  branch log on over generated virtual stages (every `--easy-every`th with the
  easy parameters) for a list of origins, each bounded by a branch-tick cap
  and a wall backstop and ended at its first completion, and writes the stage
  spec, report, archive dump, start states and branch log per stage with a
  manifest (`btt.virtual-dataset.v1`) at the top. Each run's deepest archived
  route is replayed cold on a fresh server and must reach the same observable
  state (the state hash carries heap addresses and differs across processes).
  Interrupted datasets resume. Training data only.
- **[`sim.py`](sim.py)** is the simulation wrapper the probed navigation graph
  and a learned local controller share: reset to a kept state, act, observe. A
  `World` holds one origin's context (server, root snapshot at an optional
  prefix, target track, geometry guide, calibrated attributes); a `Start` is a
  parked snapshot every episode forks from (`world.start(pads)`,
  `start_recorded(tick)`, `record(sim)`, `start_archive(starts.json.gz, rng, n)`
  from a search's grounded archive cells, which `search.py` writes beside
  `archive.json`); a `Sim` is one episode over one snapshot process. It steps a
  tick-level action, one of 90 (nine stick directions times none, jump tap,
  jump hold, attack, special, shield and four c-stick presses) held for `k`
  ticks (default 6), with one release tick inserted when the previous pad
  already held the button, or a movement-option program (`navigation.Maneuver`,
  any `route.Program`), which runs as the server does and then advances the
  episode by the pads it held. `SimBatch.step_all` steps many sims in one
  pipelined round on the calling thread: every request is sent, then each reply
  is read in order and its sim's bookkeeping and observation done while the
  later sims still run, with the binary state reply where the server has it
  (`World.binary`, probed once on a throwaway keep, since an older server stops
  on the command). Programs still run on a thread per sim. The
  observation is a fixed-order float vector (`OBSERVATION_NAMES`): the fighter
  (velocity, facing, air, jumps and wall jumps used and left, wall contact,
  input flags, animation frame, jump squat, percent, a one-hot of the motion
  category; the motion id never appears raw), the goal (offset, bearing, the
  guide distance from a Dijkstra field built with the goal as its only target
  and cached per goal cell, the descent direction), 16 rays from the body to the
  nearest solid line and, separately, the nearest pass-through platform within
  60 units, the fighter's measured attributes and the episode time. Attributes
  are measured, never tabled: `Attributes.calibrate` probes the engine from the
  standing state (short and full hop heights, aerial jump gain and count, fall
  and fast-fall speed, air and run speed, wall-jump displacement where a wall is
  within reach) and caches the result per origin and executable under
  `local/search/sim/calibration/`. Every reached state replays from the sim's
  pads (`Sim.route`, `World.verify` cold-runs it). `bench_sim.py` measures the
  wrapper's throughput; `probe_graph.py` probes floor-to-floor reachability by a
  fixed option grid from grounded launch states, the smoke test of the graph.
- **[`graph.py`](graph.py)** builds a pairing's floor graph with the search
  itself. Nodes are the course's enabled floor lines; from the floor the
  fighter stands on after its entry, one search per launch floor runs with
  `Search(floors=...)`: every other floor is a goal, the guide prices distance
  to the floors still unreached (each floor seeded along its length as a guide
  target of its own, the real targets left out), and the first grounded,
  input-enabled landing on each floor is recorded with its pads. Floors reached
  become launch floors from their landing states, breadth first. Every edge is
  cold-run and its landing floor checked on a fresh server; the report
  (`btt.floor-graph.v1`, under `local/search/graph/`) holds the edges with
  their pads, the launches, the per-floor search statistics and a
  shortest-path table from the spawn floor; `graph.py show` prints it. Moving
  floors are priced at their start-of-run positions and judged at their tick.
  A search or puzzle run can take a report with `--graph`: targets are then
  priced through the floors (graph ticks plus the field from the floor
  nearest the target, the field trusted only within the fighter's calibrated
  jump reach), and the graph's routes are seeded where the prefix lets them
  replay; `--any-order` lets a puzzle's goal break after other targets, as it
  does on those routes. Measured on Fox this guidance does not help (see the
  [navigation experiments](../navigation-search.md#next-work-and-acceptance)),
  so it is off by default.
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
- **`search`** ranks named routes by completion, then a live horizon, then failure;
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
    --case research/target-test/local/phase5/mario-on-fox-nav-cal-01-case/case.json \
    --route research/target-test/local/routes/mario-fox-wall-guide-entry-01/route.json \
    --build-dir build/nav-ground-death-01 --goal 6 --workers 2 \
    --output build/<fresh-directory>/mario-shortcut.json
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
  stores and prepares it (a completion requests its time, a failure the failure
  outcome, a live route a bounded interval) and queues the capture; `finish` waits,
  imports the case and compares the native run. `calibrate` makes a mismatch
  pairing's first capture ([mismatch pairings](dtm-validation.md#mismatch-pairings)),
  whose case becomes the pairing's origin. Records land in `local/routes/<name>/`.

```sh
E=build/<iteration>/native-gate
C=research/target-test/local/phase5/fox11-18-v5-case/case.json
.venv/bin/python -B research/target-test/native/route.py extract --case $C --output build/scratch/fox.json
.venv/bin/python -B research/target-test/native/route.py run --case $C --route build/scratch/fox.json --build-dir $E
.venv/bin/python -B research/target-test/native/route_capture.py submit --case $C --route build/scratch/fox.json --name fox-route-01 --build-dir $E --requester <agent>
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

**Tick-to-poll schedule.** A tick consumes every second four-port poll group, except
that the emulated poll clock gains a group about every 500 ticks, and that tick
consumes the very next group. Every qualified capture places the gains at the same
absolute movie records (7780, 11776, 15780, 19776: 7780 + 4000k, less 4 for odd k),
whatever the course or load length (`route.consumed_offsets`). Later positions are
extrapolated; a wrong one rejects at import as an input-alignment mismatch.

[`course_replay.py`](course_replay.py) and [`course_search.py`](course_search.py)
keep serving the retained calibrated-seed Pichu comparisons on their normalized
course transport (447 ticks, 256 records, main stick and A/B/X/Y/R only).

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
| DTM validation | `validate_case.py`, `dtm_intake.py`, `dtm_reference.py`, `dtm_native.py`, `stream_validation.py`, `divergence_diagnostics.py`, `capture_identity.py`, `check_raw_controller.py`, `validation_contracts.py`, `validation_compare.py` |
| Worklists and ratchet | `ratchet.py`, `frontier.py`, `fighter_inventory.py`, `coverage/` |
| Routes and search | `route.py`, `route_server.c`, `quiet_output.c`, `route_capture.py`, `bench_route.py`, `search.py`, `mined.py`, `virtual_dataset.py`, `trim.py`, `shortcuts.py`, `techniques.py`, `geometry.py`, `portfolio.py`, `puzzles.py`, `heatmap.py`; retained: `course_replay.py`, `course_search.py`, `course_fixtures.py`, `replay.py`, `target_search.py` |
| Retained calibrated cases | `retained_*.py` (fixture loading and comparisons), `test_*.py` |

## Evidence

- **Floors:** [`coverage/ratchet-floors.json`](coverage/ratchet-floors.json) records each
  qualified case's matched prefix and expected stop, bound to case and reference hashes.
- **Qualified DTM cases** and their Dolphin references live in ignored `local/`
  ([local data](../local-data-manifest.md)).
- **Retained calibrated-seed captures** (eleven, SHA-256 pinned) are read through
  [`reference/capture.py`](../reference/capture.py).
- **Checkpoints:** the `*-checkpoint.json` files are frozen records of executable
  milestones as of their date. `phase3`/`phase4`/`phase5` record the DTM workflow
  foundation; the `wait-*` files record the incremental calibrated Pichu port
  (scene startup, stage, Wait, neutral, landing, input, target, failure, routes,
  replay and search). Later records supersede earlier stated limits. They carry
  results and asset/package identities, not source hashes; earlier provenance hashes
  are recoverable from commit `75306a3029c8f09605bc88f7fbea678f39757eea`
  ([archive](../archive.md)).
- **Historical coverage:** `coverage/pichu.json` (phase 1 work items) and
  `coverage/phase5-guard-audit.json` (route-guard migration ledger) are superseded by
  the frontier worklist and reachability dispositions.

## Known limits

- Support is exactly what the floors and retained comparisons cover: one full-clear
  recording per registered fighter (two for Pichu), each through course completion
  on its own course. Moves those recordings do not reach have no Dolphin evidence
  ([recording checklist](../fighters.md#recording-checklist)).
- Contact and inventory geometry beyond the compared fields, joint matrices and
  sanitizer leak detection are not independently qualified.
- Snapshots are forked processes; there is no in-process reset or snapshot. A
  route's prediction is native-only until its capture matches.
- Menu, profile, OS timer and hardware polling equivalence are outside the model;
  input enters at a declared controller boundary.
