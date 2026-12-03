# Fighter porting playbook

How to bring a fighter's gameplay into the native simulator and drive it to parity
with its recordings. The approach is eager: compile the fighter's original code in
bulk, then let full-reference comparison find what is wrong
([implementation rules](../native-plan.md#implementation-rules)). Architecture is in
the [native README](README.md); the iteration commands are in the
[divergence loop](divergence-loop.md).

Every fighter a normal selection reaches is registered in `definitions.FIGHTERS`,
each on its own Target Test course (Sheik on Zelda's, `definitions.SHARED_COURSES`),
costume 0, controller port 0. Zelda's selection also creates Sheik asleep beside her,
and Sheik's creates Zelda (`FighterRuntime.sub_fighter`). Family members (Pikachu and
Pichu, Mario and Dr. Mario, Fox and Falco, Captain Falcon and Ganondorf, Link and
Young Link, Marth and Roy) each list their shared units, extractions, builders and
article item units; the build compiles or extracts each once. This playbook applies
to new recordings for a registered fighter as much as to a new one.

Male Wireframe, Female Wireframe and Giga Bowser use an explicit normal course for
every setup. Their first tours and target-break cases use Mario’s course.
[Bonus fighter model and comparisons](bonus-fighters.md)

## 1. Get recordings

A fighter's evidence is its captured DTMs, each starting from the generated
force-character boot. A calibration fixes the pairing's start; a moveset tour
(`tour.py`) uses each move family the smoke branches cover (ground attacks, smash
attacks, aerials, specials in both air states, landing and wall/ledge cases), and a
search can supply a full course clear, so the frontier has the whole moveset to
drive. Capture and import each one as described in
[captures](dtm-validation.md); each import yields a qualified case.

## 2. Register the fighter

A new fighter needs data and its own code, not edits to shared code:

- **Definition** (`definitions.py`): its `FighterDefinition`, course and
  `FIGHTER_RUNTIME` entry: headers, its whole source units and extractions, init
  helpers it calls in another fighter's unit, effect archive/section/bank, stage
  package format, article modules and builders, the article-table slot count and
  one `ArticleDefinition` per article.
- **Source:** compile its directory (and any shared family directory, such as
  `ftPikachu` for Pichu or `ftMario` for Dr. Mario) whole, registering any 64-bit
  host patches in `whole_units.PATCHES`. Its `ftdata.c` rows then dispatch
  automatically.
- **Articles:** use the `generic` converter with the `native_generic_spawn` and
  `native_generic_animation` hooks (`article_generic.c`); the article survey shows
  whether a fighter's articles convert and why not. Add a `module:function` builder
  only for article-specific closures, as `build_thunder.py` does for Thunder.
- **Attributes:** the special-attribute struct is the one the kind's original
  `ftKindCalcIndiviParamTable` callback copies (`attribute_layout.py`); it must be
  word-typed for the finite check.
- **Cases:** its ratchet floors are its cases (`fighter_inventory.cases_for`, used by `frontier.py` and the inventory).
  Once a case reaches a passing stop (an explicit unsupported path, a terminal
  match, or for a bounded case a match of its whole interval), register its floor with `ratchet.py add --case-file <case.json>
  --comparison <comparison.json>` and raise it from passing gate runs. A diverging
  case fails the gate at any prefix, so it cannot hold a floor.
- **Reachability:** add dispositions for its own motion table to
  [`coverage/state-reachability.json`](coverage/state-reachability.json) (common-table
  dispositions already apply). Dispose element-triggered common states (Bury,
  DamageSong/Sleep, DamageBind, DamageIce and similar) for this fighter only after
  auditing its own attacks, articles and course hazards for the trigger.

Then build, check that startup reaches the first unsupported path rather than an
asset or setup rejection, and record its floor.

## 3. Port eagerly, then iterate

1. Use the frontier's bulk port list to bring in what the references need:
   `port_summary` lists the in-scope functions missing across reached states and
   across the whole motion table, grouped by module. Prefer compiling whole files
   over extracting functions.
2. Run the gate. Each case stops at its first divergence or unsupported path.
3. For an unsupported path, port the source behind it. For a divergence, inspect
   the original source at the failing field and phase; use a native diagnostic
   window ([divergence loop](divergence-loop.md#investigate-a-window)), and add an
   observation to the capture runner only when native evidence cannot settle it.
4. Fix at the source, rebuild, rerun the gate and `ratchet.py raise`.

```sh
.venv/bin/python -B research/target-test/native/gate.py --out-root build/<iteration>
.venv/bin/python -B research/target-test/native/frontier.py --fighter <name> --build-dir build/<iteration>/native-gate --output build/<iteration>/frontier-<name>.json
.venv/bin/python -B research/target-test/native/ratchet.py raise --report build/<iteration>/native-gate-runs/<timestamp>/opt-fighter_structure.json
```

### Recurring causes

Most divergences a fighter surfaces are assumptions that held for the fighters
registered before it. Fix the assumption generically so the next fighter inherits
the fix. The fighter preflight reports most of these classes before the first build,
and the `fighter-eager-port` skill's `references/hazards.md` gives the established
fix for each.

- **Missing code:** a function not yet compiled (an explicit trap), a leftover
  allowlist or a silently empty stub.
- **Numerics:** an unpatched fused multiply-add or non-original math routine. One-ulp
  differences become logic divergences hundreds of ticks later, often as a wall
  push. MWCC can inline a non-static function into its unit's later callers and
  contract only the inlined copies; contraction sites in inlined helpers are
  verified at the caller's field offsets. Quaternion joints reach paired-single SDK
  routines (`PSMTXQuat`) that need emulating; the skeleton diagnostic finds the first
  joint whose matrix differs.
- **Shared RNG order:** every draw shares one seed, so anything that changes the
  order of draws diverges, even with the draws themselves correct: ftData's
  SquatWait choice table, FtSFX voice tables, OnDeath at spawn, a sleeping
  sub-fighter's spawn, and the particle sort rendering performs, which orders the
  next frame's effect passes (`generators` diagnostic family).
- **Host layout:** MWCC `bool` is an int, so a decomp `bool` local, return or
  parameter that carries a number, damage or a bit mask needs the GameCube `int`
  type. Big-endian integers read through bit-field views need reversed
  declarations. A host pointer widens a union or attribute struct and moves its
  neighbours (item-variable unions, attribute structs that hold pointers, scalar
  views over a table at a GameCube offset). Decomp matching hacks can be host bugs:
  padded stand-in structs, stores aimed before a local array at the original's stack
  slot, null-GObj stack-padding reads, attribute reads through a `Fighter*` view.
  A header patch must reach every unit that includes the header, and a new override
  invalidates objects compiled against the original.
- **Asset layouts:** records an original reader can reach need a typed decode
  (`scene_plco.c`), not raw bytes through host structs. Arrays without a stored length
  take their extent from the archive's relocations. Archives can hold an unrelocated
  -1 where a pointer would be, which only the relocation table tells from
  corruption. Attribute blocks are converted a word at a time, so byte and halfword
  fields are restored afterwards, and every struct view of one block needs word-typed
  fields. Counts the earlier fighters fixed (idle motions, visibility models and
  variants, part counts versus costume joints, article slots, attribute sizes) come
  from the data or the original allocation, never from the registered fighters.
- **Startup:** the original spawn branches (Fall or grounded Wait), OnLoad and
  OnDeath writes (spawn offsets, scale, attribute pointers, bound accessory joints),
  bone-dynamics bits in motion rows, and costumes that lack a blink subroutine,
  texture animations or a material animation tree.
- **Articles and items:** an article table slot can hold a bare joint tree rather
  than an article; an article's item unit can call into another fighter's item unit
  (Ness's Yo-Yo on Link's hookshot chains); holding an article runs the shared
  pickup, hold, throw and item terrain code; a pull can spawn a general item; a
  freed item's storage is reused while a hitbox still lists it as a victim.
- **Courses:** each fighter brings its course. Courses animate targets, bind one
  collision joint from several map objects (the last binding wins), spawn flippers
  and stage-object items before the targets (so target serials need not start at 0),
  add and remove collision joints at run time, and index damaging-surface records
  by collision joint as well as line kind. Course bounds come from the registered
  data.
- **Completion time:** a capture that rejects on completion time can come from the
  expectation rather than the native: the result screen shows `99 * subframes / 59`
  centiseconds.

Scope boundaries apply throughout: taunts are excluded wholesale (only their input
checks are original and their entries trap), recordings never press the d-pad, and
none extends past the run's single death or completion
([scope](../native-plan.md#scope)). Whole units link without section GC, so a unit
whose rendering code needs display data symbols (`grmaterial.c`) is extracted
instead.

## 4. Close the fighter

A fighter is done when every state its recordings reach matches, every state in its
table has an implementation and evidence disposition or a justified exclusion, its
floors are in the gate, and the numeric audit passes without new allowlist entries.
Report unobserved branches and numeric limits explicitly; a finite corpus does not
prove every trajectory.

## Known blockers

- **Attribute structs:** Sandbag's special-attribute struct is undefined; it
  needs a word-typed struct before registration.
- **Articles:** the article survey (`test_article_survey.py`) lists each fighter's
  articles that the generic converter cannot take yet, with the reason.
- **Host layout:** header edits and big-endian bit-field reversals belong in
  `build_host_headers.HEADERS`, and unit edits in `whole_units.PATCHES`, never in
  per-fighter build code.
- **Asset layouts:** the fighter preflight reports layout differences from the
  registered fighters before the first build ([recurring causes](#recurring-causes)).
- **Shared touch points:** `convert_wait`/`convert_stage` default to Pichu's legacy
  package because the gate's Pichu component probes (`tick`, `course`, `neutral`,
  `integrated`, `dtm_cases`) run on it.
- **Forms and partners:** Zelda/Sheik transformation is excluded (a run keeps one
  fighter); the other form is a sleeping sub-fighter ([fighters](../fighters.md)).
  Sheik is selected with A held through stage load (`definitions.HELD_A_FORMS`).
  Popo runs alone; his partner states are excluded by the solo scope, and his
  code's partner checks run as original code with no Nana.
