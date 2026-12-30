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
- **Numerics** (`numeric_audit`, `sqrt`): every compiled original function's fused
  multiply-adds, square roots and math calls against the original objects, and the
  native square root against the original's steps on every float.
- **Work left out** (`chains`): no [dynamics chain](#work-left-out) that gameplay
  reads is skipped, for any fighter archive.
- **Search and tooling** (`route`, `arena`, the search tools, `run_view`,
  `stage_view`, `search_dashboard` and others): determinism and behavior of the
  route API, the searches and the viewers, mostly on the optimized build alone.

A passing gate is silent on behavior no reference reaches. Build reports record the
git revision plus `tree` (`build_identity.py`): whether the tree was dirty and a hash
of the uncommitted diff. `test_native.py` (scalar animation component from
`build.py`) is outside the gate. Committed `*-checkpoint.json` files are frozen
records; write reports under `build/`.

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

Keep the checkout, its `.venv` and `build/` on a native Linux filesystem: a build
hashes and stats thousands of files, and on a network or 9p mount each costs
milliseconds ([WSL notes](../archive/windows-wsl.md)). `research/target-test/local`
may be a plain directory or a symlink elsewhere, since artifact paths are
canonicalized (`dtm_intake.canonical`). Host setup is in [devbox.md](../devbox.md).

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

The map reaches the engine as a course's own does. `prepare_stage.py` writes the
stage's geometry into the `BTTSTG5` block in place of the host course's, followed
by a `BTTVST2` trailer: the replacement map object, its animation, semantic pairs,
collision bindings and hit records. The pairing's course archive stays the host for
everything else (object 0, the Mato article, the camera and blast zones, its stage
callbacks), and the original startup builds the tree, binds the collision joints
and spawns targets and flippers from the trailer's tables as it would from the
archive's. Moving and appearing platforms are bound collision joints with
translation and visibility tracks, machinery every target course already uses;
rotating or scaling platforms would need the dynamic line group and are out of
scope. Three relaxations apply on virtual courses only: a native touch-line
callback answers from the trailer's records, the host's other objects bind no
collision joints, and the replaced object's display-only material animation goes
with it. Every other loader check stays active, and a real course's package is
byte-for-byte unchanged. The module docstring has the trailer's conventions.

[`test_virtual_stage.py`](test_virtual_stage.py) is the exactness evidence: a real
course's own map, extracted from its archive (`from_course`) and fed through the
trailer, replays the course's qualified case exactly, every observation after
startup identical through its end, on courses with moving targets, burners, bound
moving platforms, flippers and static trees. Generated stages load as written and
behave as their specs say. The generator's presets (`Params`), course jitter, and
the reachability, landing and stage-element tools that build and label training
stages are listed under [learned navigation](#search-and-learning-tools).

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
input is never injected. The component probes' course runs use the normalized
course transport: face buttons plus R (`COURSE_BUTTONS`), cardinal sticks and one
qualified diagonal (`course_diagonal`).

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
definitions carry body digests; a changed body fails the build until re-derived. A
digest is of the body's tokens, which every preprocessor agrees on, or in older entries
of its text, which only the compiler that wrote it reproduces. System headers can still
expand a macro their own way: on a host the list has not met, `derive --extend` adds its
digests, and refuses if the host derives any other list.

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
conversion error stops there. `origin_for(setup)` takes the pairing's first
qualified full-run case, else its calibration case; `ibg=True` takes the pairing's
IBG origin instead, a start state of its own with its own seed
([IBG](../native-plan.md#optional-invincibility-bypass-glitch-ibg)).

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
  does, but nothing is formatted, which is about two thirds of a tick. The course
  tick's observation, the longest, runs its checks alone (`native_projectile_check`):
  a check added to its emitters belongs there too.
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
  allocates. Three details keep it exact, and the code says why each is there:
  the heap is grown once beforehand (the game allocates as it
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
  What tells which pages were written is the host's own part. The above is Linux's
  ([`route_arena_linux.inc`](route_arena_linux.inc)). On macOS
  ([`route_arena_apple.inc`](route_arena_apple.inc)) pages are write-protected and a
  fault opens one; the pages nearly every tick writes are left open and copied back
  whether written or not, because a fault costs more than the copy. The game's memory
  there is the executable's data and a heap of its own ([`heap.c`](heap.c)): the
  system's gives the same calls different addresses from one processor to the next, and
  a state's hash takes in addresses.
- **`programs`** (on the server or on a snapshot) runs state-triggered moves
  ([`route_server.c`](route_server.c) 'N'): each program is a list of `Step`s,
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
  `Program(steps, limit)` shares a budget of elapsed ticks and aborts when a
  conditional prerequisite times out; a plain list goes on past a step that timed
  out. Results unpack as `(state, pads)` and also expose `durations`, `stop`
  (`complete`, `budget`, `timeout`, `terminal`) and `motions` (counts of actual
  motion entries, not requested inputs).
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
- **`route.search`** ranks named routes by completion, then a live horizon, then
  failure; then targets remaining and original timer frames. Native stops are
  reported, never scored.

### Search and learning tools

The route API is the only way a tool reaches the engine, so every tool below
inherits its exactness: a route any of them finds replays cold to the same states,
and stays a prediction until [`route_capture.py`](route_capture.py) matches it in
Dolphin. Each module's docstring holds its design; verdicts and dated evidence are
in [route search](../navigation-search.md) and the
[evidence log](../experiments/navigation-history.md).

**Frame-level search** is how routes are found and refined
([design](../navigation-search.md#frame-level-search);
[course loop](../course-loop.md) to run it). Every pad worth trying is tried on
every tick, and the beam is cut by stage of the target order over niches of what
the fighter is doing, so one idea's variants cannot fill it. A pass reads the
fighter's vocabulary without writing it and breaks ties the same way in every
process, so a pass run again is the same pass; only the order searches learn.

| Tool | For |
|---|---|
| [`frame_course.py`](frame_course.py) | The unattended loop: order searches, trims and passes in rounds, then deep passes and polish; resumes from its folder |
| [`frame_orders.py`](frame_orders.py) | Which order of the targets is worth a route: a model of pair costs, fitted to what searches measured, picks each next order, join and move |
| [`frame_beam.py`](frame_beam.py) | An order or a route searched tick by tick (`--order`, `--band`, `--lift`, `--steer`, `--each`), in a route arena |
| [`trim.py`](trim.py) | Shortens a completing route by edits at each tick and the techniques its state allows; the result does not depend on the worker count |
| [`polish.py`](polish.py) | A refined route searched again a stretch at a time at dearer settings |
| [`pare.py`](pare.py) | Takes out the inputs that change nothing, for reading a route; it makes nothing sooner |
| [`climb_survey.py`](climb_survey.py), [`shot_survey.py`](shot_survey.py) | What a fighter can climb, and where its projectile breaks each target from, asked of the engine by placing the fighter: guidance, never evidence |
| [`geometry.py`](geometry.py), [`techniques.py`](techniques.py) | Path distances to each target around the collision lines (the guide), and techniques timed from the fighter's own state |
| [`tidy.py`](tidy.py) | Keeps the host as found: scratch folders named for their process, a loop's tools ended with it, vocabularies merged |

**Archive search.** [`search.py`](search.py) is a Go-Explore-style search over
kept snapshots. It makes coarse first routes that can seed the loop
(`--reach-pricing`) and is the benchmark harness's search; its mechanisms, most
off by default, and their verdicts are in
[route search](../navigation-search.md#mechanisms).

| Tool | For |
|---|---|
| `search.py` | Archive bins, guided, flood and novel picks, macro and movement-option proposals, launch and approach pools, a learned guide; opt-in learned critic, navigator, macro prior and meso skill (`--critic`, `--policy`, `--macro-prior`, `--meso-policy`) |
| [`navigation.py`](navigation.py) | Sustained movement options (jump chains with wall jumps and air dodges) as proposals |
| [`envelopes.py`](envelopes.py), [`families.py`](families.py), [`mined.py`](mined.py) | Projectile reach, a bandit over macro families, and proposals mined from branch logs; all off by default |
| [`sim.py`](sim.py), [`graph.py`](graph.py) | Reset, act and observe over kept states, with attributes measured and cached per origin and executable under `local/search/sim/calibration/`; a floor graph built by search |
| [`portfolio.py`](portfolio.py), [`reorder.py`](reorder.py) | Target orders varied by successive halving over openings, or as segment puzzles of a completed route |
| [`puzzles.py`](puzzles.py), [`heatmap.py`](heatmap.py) | Movement measured on one target from a cut recording; an archive dump drawn by tick and picks |
| [`shortcuts.py`](shortcuts.py) | Experimental replacement of grounded movement windows (`--shortcut-passes`, off by default) |

**Learned navigation** ([design and verdicts](../navigation-search.md#learned-navigation))
trains a movement model on [virtual stages](#virtual-stages) and jittered courses
and judges it on held-out ones. The split is
[`puzzles/learn-split-v1.json`](puzzles/learn-split-v1.json) (held-out courses,
jitter sources, seed ranges and fighters), and every checkpoint and ledger row
carries its hash. Learning dependencies are in
[`../requirements-learn.txt`](../requirements-learn.txt); everything else stays
stdlib-only. Episodes on virtual stages are training data, never evidence.

| Tool | For |
|---|---|
| [`virtual_dataset.py`](virtual_dataset.py), [`stage_suite.py`](stage_suite.py) | Search runs over generated stages as datasets; suites labelled by an oracle search (solvable or unknown, difficulty in branch ticks), with relabel and improve passes |
| [`benchmark.py`](benchmark.py), [`ledger.py`](ledger.py), [`progress.py`](progress.py) | Arms of `search.py` over a suite, the append-only ledger with paired tests, and a gauge for long jobs |
| [`features.py`](features.py), [`rl_offline.py`](rl_offline.py), [`rl_env.py`](rl_env.py), [`rl_train.py`](rl_train.py) | Shared features, an offline critic, goal-conditioned episodes and PPO over rotating training worlds |
| [`rl_meso.py`](rl_meso.py), [`meso_demos.py`](meso_demos.py), [`rl_meso_train.py`](rl_meso_train.py) | The meso skill, one landing zone to another, with demonstrations decoded from oracle moves |
| [`reachability.py`](reachability.py), [`landings.py`](landings.py), [`macro.py`](macro.py) | An optimistic flood fill (necessary, not sufficient), landing zones, and an exact macro planner over them |
| `virtual_stage.Params`, `jitter`, [`stage_elements.py`](stage_elements.py), [`stage_probes.py`](stage_probes.py), [`stage_stats.py`](stage_stats.py) | Generator presets, perturbed real courses, stage elements as data, engine facts for them ([stage-elements.md](../stage-elements.md)), and the target statistics that set the presets' rates |

**Policy-space refinement.** [`rl_course.py`](rl_course.py) and
[`rl_tour.py`](rl_tour.py) (trained by `rl_course_train.py` and `rl_tour_train.py`)
train on one real pairing and treat every episode as a search trial;
[`rl_tour_dig.py`](rl_tour_dig.py) refines a kept route with a tour controller and
no training. The frame-level search superseded them
([verdicts](../navigation-search.md#route-refinement)).

**Viewers, references and the dashboard.**

- **[`stage_view.py`](stage_view.py)** draws real courses, generated and jittered
  stages, stage elements and run directories in a browser (`serve` on port 8765,
  or `export` to one self-contained page). Python evaluates the model and ships
  each frame's joint offsets, visibility and target positions, so the page never
  reimplements key-stream decoding or the loop rule; `test_stage_view.py` holds
  both reconstructions to `Geometry.expected_lines`.
- **[`run_view.py`](run_view.py)** is the run viewer ([design](../run-viewer.md)):
  `btt.run.v1` runs replayed once per build through the route server and played
  back with hurt capsules, ECB, hitboxes, pads and timers. It also serves the DTM
  conversion page (`/convert`, [conversions](../lua-exports.md#conversions)) and
  the [search dashboard](../search-dashboard.md) (`/search`, `searchctl.py`,
  `search_launch.py`, `search_status.py`). Replay output is native-only and
  labelled so; evidence statuses come from `local/routes`.
- **[`references.py`](references.py)** keeps the standard a route is judged
  against, per pairing, in
  [`puzzles/route-references-v1.json`](puzzles/route-references-v1.json):
  registered cases' completion times and external records read from the snapshot
  sheets in [`../resources/`](../resources/), each with its source (`glitch`
  annotates an entry that counts like any other). `report` prints route times as a
  ratio to the standard, one line per mode against the same standard. Branch ticks
  say what a route cost to find; this says how fast it is.

### Capture

[`route_capture.py`](route_capture.py) validates a route against Dolphin without a
human step. `submit` predicts the route natively, writes its movie, prepares its
request (a completion requests its time, a failure the failure outcome, a live
route a bounded interval) and captures it on the host's runtime; `finish` imports
the case and compares the native run. `calibrate` makes a pairing's first capture
([calibrations](dtm-validation.md#calibrations-and-mismatch-pairings)), whose case
becomes the pairing's origin. Records land in `local/routes/<name>/`.

```sh
E=build/<iteration>/native-gate
C=research/target-test/local/phase5/fox-search-01-case/case.json
.venv/bin/python -B research/target-test/native/route.py extract --case $C --output build/scratch/fox.json
.venv/bin/python -B research/target-test/native/route.py run --case $C --route build/scratch/fox.json --build-dir $E
.venv/bin/python -B research/target-test/native/route_capture.py submit --case $C --route build/scratch/fox.json --name fox-route-01 --build-dir $E
.venv/bin/python -B research/target-test/native/route_capture.py finish --name fox-route-01 --build-dir $E
```

### Work left out

A tick does the original's work except where nothing in scope reads the result:

- **Dynamics chains** ([`chains_native.c`](chains_native.c)): the spring joints of
  capes, dresses, hair and tails are stepped only where gameplay can read them (a hurt
  capsule, a body-collision joint, a part code names or an item is held at). Fox's and
  Mewtwo's tails and Jigglypuff's tuft are kept. A position asked of a skipped chain
  stops the run, and `test_chains.py` checks each archive's script hitboxes against
  the rule. Chains of items and courses are untouched.
- **Body extents** (`ftCo_800A0DA4`), which only computer players read. The refresh of
  the hurt capsules in the same pass is kept: it leaves the joint matrices that Fox's
  and Mewtwo's tails restart from when a move hands them back to their chains.

Hold a change that should alter nothing to the build before it with
[`pairing_sweep.py`](pairing_sweep.py), over every fighter on every course: seeded
walks of each moveset, every state compared on every tick, observations byte for byte.
Registered runs and the floors are not enough. Leaving out that refresh passed both and
changed Mewtwo and Fox in three pairings.

```sh
.venv/bin/python -B research/target-test/native/pairing_sweep.py build/<before>/native-gate build/<after>/native-gate --output build/scratch/sweep.json
```

### Throughput

[`bench_route.py`](bench_route.py) measures cold starts, ticks, forks and batched
branches per worker (one measurement, from the earlier WSL2 host, is in the
[WSL notes](../archive/windows-wsl.md)). In a search the forks do not scale, because its servers are all one process tree (2026-11-15,
Ryzen 9 9950X3D, 16 cores / 32 threads, native Linux): with 500 parked states the
machine spent 45 to 80 percent of its time in the kernel, and a branch cost 0.4 ms
of processor time alone and well over 1 ms in a search. A frame-beam stretch of 133
ticks at 500 states took 284 s on fork snapshots and 177 s in an arena of 32
workers: expanding took 82 s and 16 s, rollouts (a million of them, about seventy
ticks each) 146 s and 128 s, and the director's own cut is 25 s. `-mfma` takes a
third off a tick (thirty-tick rollouts 1.7 ms against 1.1 ms on a loaded machine).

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
| Work left out | `chains_native.c`, `pairing_sweep.py` |
| Course | `course.c`, `course_target.inc`, `status_native.c`, `startup_aux.c` |
| Input | `controller_native.c`, `controller_raw.c` |
| Scripts, effects, items | `command_native.c`, `overlay_native.inc`, `effect_native.c`, `effect_generic.inc`, `item_native.c`, `article_generic.c`, `projectile_native.c`, `hud_rng.c` |
| Build | `build_skeleton.py`, `whole_units.py`, `build_setup.py`, `build_commands.py`, `build_*.py` closures, `build_identity.py`, `iteration_cache.py` |
| Numerics | `math_runtime.py`, `msl_math.h`, `numeric_math.py`, `sdk_math.py`, `fma_contraction.py`, `fma_sites.py`, `numeric_audit.py`, `platform_numeric.py` |
| Assets | `prepare_*.py`, `attribute_layout.py`, `definitions.py`, `runtime_backend.py`, `virtual_stage.py`, `fobj.py` |
| DTM validation | `validate_case.py`, `dtm_intake.py`, `dtm_reference.py`, `trace_core.py`, `dtm_native.py`, `stream_validation.py`, `capture_identity.py`, `check_raw_controller.py`, `validation_contracts.py`, `validation_compare.py` |
| Worklists and ratchet | `ratchet.py`, `frontier.py`, `fighter_inventory.py`, `coverage/` |
| Routes and capture | `route.py`, `route_server.c`, `route_arena.c`, `arena.py`, `quiet_output.c`, `route_capture.py`, `bench_route.py`; `course_replay.py` and `replay.py` (component probes' course runs) |
| Search, learning and viewers | The [tools above](#search-and-learning-tools) |

## Evidence

- **Floors:** [`coverage/ratchet-floors.json`](coverage/ratchet-floors.json) records each
  qualified case's matched prefix and expected stop, bound to case and reference hashes.
- **Qualified DTM cases** and their Dolphin references live in ignored `local/`
  ([local data](../local-data-manifest.md)).
- **Checkpoints:** the `*-checkpoint.json` files are frozen records of executable
  milestones as of their date. `phase1` to `phase5`, `checkpoint.json`,
  `fighter-checkpoint.json` and `skeleton-checkpoint.json` record the DTM workflow
  and port foundation; the `wait-*` files record the incremental calibrated Pichu port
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
