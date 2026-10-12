# Fighter porting playbook

How to bring a fighter's gameplay into the native simulator and drive it to parity
with its recordings. The approach is eager: compile the fighter's original code in
bulk, then let full-reference comparison find what is wrong
([implementation rules](../native-plan.md#implementation-rules)). Architecture is in
the [native README](README.md); the iteration commands are in the
[divergence loop](divergence-loop.md).

Registered today: Pichu, Mario, Pikachu, Dr. Mario, Fox, Falco, Luigi, Bowser, Peach, Yoshi, Donkey Kong, Captain Falcon, Ganondorf, Ness, Ice Climbers (Popo alone), Kirby, Samus, Zelda, Link, Young Link, Jigglypuff, Mewtwo, Game & Watch, Marth, Roy and Sheik, each on its own Target
Test course (Sheik on Zelda's, `definitions.SHARED_COURSES`), costume 0,
controller port 0. Zelda's selection also creates Sheik asleep beside her, and
Sheik's creates Zelda (`FighterRuntime.sub_fighter`). Family members (Pikachu and Pichu, Mario
and Dr. Mario, Fox and Falco, Ganondorf with Captain Falcon's, Young Link with Link's, Roy with Marth's) list their
shared units, extractions, builders and article item units in each registration;
the build compiles or extracts each once.

## 1. Get recordings

A fighter's evidence is its DTM recordings. Collect one full course clear plus
recordings that deliberately use each move family (ground attacks, smash attacks,
aerials, every special in both air states, landing and wall/ledge cases), so the
frontier has the whole moveset to drive. Record, capture and import each one as
described in [recordings and capture](dtm-validation.md); each import yields a
qualified case.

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
- **Cases:** add its cases to `frontier.CASES` and `fighter_inventory.INVENTORY_CASES`.
  Once a case reaches a passing stop (an explicit unsupported path or a terminal
  match), register its floor with `ratchet.py add --case-file <case.json>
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
   the original source at the failing field and phase; use `validate_case.py
   diagnose` for a native window, and request a Dolphin diagnostic capture only when
   native evidence cannot settle it.
4. Fix at the source, rebuild, rerun the gate and `ratchet.py raise`.

```sh
.venv/bin/python -B research/target-test/native/gate.py --out-root build/<iteration>
.venv/bin/python -B research/target-test/native/frontier.py --fighter <name> --build-dir build/<iteration>/native-gate --output build/<iteration>/frontier-<name>.json
.venv/bin/python -B research/target-test/native/ratchet.py raise --report build/<iteration>/native-gate-runs/<timestamp>/opt-fighter_structure.json
```

Causes found so far: a function not yet compiled (an explicit trap); a leftover
allowlist or a silently empty stub; an unpatched fused multiply-add or non-original
math routine (one-ulp differences that later become logic divergences); an asset
layout or per-kind assumption that held for the fighters registered so far (Pikachu's
null Wait choice table, OnLoad capability writes, OnDeath visibility groups); and a
big-endian integer read through a bit-field view, which decodes differently on the
host unless its declaration is reversed (`build_skeleton.py`, `melee/ft/types.h`).
A capture that rejects on completion time may be a converter error rather than a
wrong expectation: the result screen shows `99 * subframes / 59` centiseconds.
Records no recording had reached were still read as raw archive bytes through
host structs: FtSFX voice tables (whose `HSD_Randi` draw is shared RNG), shake
tables and the shield pose. Every ftData/PlCo record an original reader can
reach needs a typed decode in `scene_plco.c`; the native smoke finds the
missing ones before any capture. A capture that selects the wrong character
comes from the recording environment: record with only the runner's Gecko code
([dtm-validation.md](dtm-validation.md#1-record)).
Archive arrays without a stored length (fighter part animations, course hazard
records) take their extent from the archive's relocations: a run of pointers ends
at the next word another pointer targets. MWCC `bool` is an int, so a decomp
`bool` local that carries a count or damage needs widening on the host. Decomp
stack-padding reads through a null GObj (`GET_FIGHTER(0);`) are removed from every
whole unit. Taunts are excluded wholesale: only their input checks are original,
and their entries are explicit traps. Recordings never press the d-pad, and none
extends past the run's single death or completion; respawn is out of scope.
Courses differ as much as fighters do. A course can animate its targets, so target
observations read the position the original sampled rather than the parent joint's
current position. Several map objects can bind one collision joint, and the last
binding wins. A course can also spawn flippers (`definitions.COMMON_ITEMS`), whose
Article, colour rows and logic rows come from ItCo.dat and it_3F14.c rather than
the fighter. Each new fighter brings its course, so check the course assets
alongside the fighter's (the preflight reports flipper slots). Motion-variable structs that the original aliases word for word across
states (Bowser's Koopa Klaw and Whirling Fortress) need word-typed host headers.
Wait scripts are walked by the original command lengths, since a data word can be
zero. Visibility lookups can hold several variants per model, which motion
scripts switch in game. Contraction sites in inlined helpers are verified at the
caller's field offsets. Animation can turn on quaternion joints, which reach paired-single SDK routines
earlier fighters never ran (`PSMTXQuat` for Bowser). The skeleton diagnostic family
finds the first joint whose matrix differs.
A fighter that holds its own article (Peach's turnips) runs the shared pickup,
hold, throw and item terrain code, and reads the PlCo item throw table; a pull
can also spawn a general item, which is registered as a common item. Attribute
blocks are converted a word at a time, so their byte and halfword fields are
restored from the archive afterwards. MWCC's `bool` is an int, and item terrain collision
passes its wall and floor bit mask through `bool` locals and returns, so those
carry `s32` on the host. Several startup checks encoded the
registered fighters' data: four idle motions, per-motion bone dynamics, a
blended initial Fall, OnLoad reading motion lengths, a model-only effect bank
and a scaled course spawn joint.
A fighter can read one attribute block through several struct views (Yoshi's
`ftYoshiAttributes` and `ftYs_DatAttrs`). The converter's layout comes from the
one `LoadSpecialAttrs` copies, so a range that view leaves as a byte array must
convert as words, and every view needs word-typed fields on the host. Display
structures the native omits (the costume DObj list) can still be walked by
gameplay-adjacent code (Yoshi's shield-egg material timing); keep the bounds and
skip the display work with a host patch, which extractions now carry too. A host
header override added later must invalidate objects compiled against the
original header; the object cache keys on the generated include tree for that.
Archive layouts vary in ways the earlier fighters never showed: Donkey Kong has
no article table, a part-animation list that runs straight into the ftData root,
negative track start frames and bone-dynamics colliders. Decomp matching hacks can
be host bugs: a padded struct that stands in for a record with a pointer
(`lb_Collider`), and a store aimed before a local array at the original's stack
slot (`mpLib_80056C54`). The preflight flags the second kind. Captain Falcon
showed the costume can lack what every earlier fighter had: a blink subroutine,
texture animations and a material animation tree. The converters and decoders
take each count from the data, and symbol names from the source costume row.
Native bounds taken from the fighters and courses registered so far fail the
same way. Ganondorf's course is GrKind 0x41, animates many tracks on one map
object, has three damaging-surface hit records where Falco's has four, and
binds its targets under another map object; one of his visibility variants
names 67 DObjs. Size each bound from the registered data or the original
allocation (the 124-slot DObj list), and take an uncounted archive array's
length from its relocations.
A family member's helper that lives in the other member's main unit (Fox's
Blaster callbacks in `ftfox.c`, which Falco's Blaster calls) is listed as an
extraction by every member; otherwise it links as a trap for the one whose main
unit is not extracted. Motion-row flag words carry bone-dynamics bits beside
the kind: b4 (per-motion trees, Peach's idles) and b3 (none, Fox's Wait2).
Ness showed that ftData slot 10 is a SquatWait choice table (a shared RNG
draw), that an article's attributes can hold archive joints whose identity is
gameplay (the Yo-Yo's; the generic converter maps such structs field by field
from the 32-bit guest layout), and that an article's item unit can call into
another fighter's item unit (the Yo-Yo's string runs on Link's hookshot
ItemLink chains, which Link's hookshot article compiles whole). The preflight now
reports both the SquatWait choices and such article calls.
The Ice Climbers' course showed that a course can create its own stage-object
items before the targets (40 breakable blocks, `definitions.STAGE_ITEMS`), so
nothing may assume target creation serials start at 0; that map animation and
material tables are lists of sets, each with its own loop flag, whose tracks can
start before frame 0; and that an archive can hold an unrelocated -1 where a
pointer would be (the belay string's model), which only the relocation table
tells from corruption, so the package records it. An extraction now carries its
unit's own prototypes for functions defined in another unit (`ftnana.c`'s calls
into `ftnanaspecialhi.c`); a static helper is listed before its callers instead.
Whole units must link without section GC: the sanitized build keeps every
function, so a unit whose rendering code needs display data symbols
(`grmaterial.c`) is extracted instead.
Kirby showed that PlCo can reserve parts for accessory joints that the costume
tree lacks (copy hats; Link's and Young Link's equipment), so part indices and
costume joints are counted separately; that a fighter's string unit may be named
other than `*strings.c` (`ftkirbydata.c`); and that a main unit's extraction may
need its data tables and local types, which an extraction list now names
alongside functions.
Samus showed that a header patch must reach every unit that includes the header
(`build_skeleton.host_include_copy`); that fighter part slots past the skeleton
can be bound by an article (the Grapple Beam's `parts[0x8B]`); and that
rendering reorders the particle lists the effect passes walk (`particleSort`),
which moves shared RNG values with the draw stream unchanged
(`dtm-diagnostics-v5`, `generators` family).
Zelda showed that a selection can create a second fighter: Sheik spawns asleep
beside her and draws shared RNG, so the startup package and the scene carry a
sub-fighter (`references/hazards.md` §15 in the fighter-eager-port skill); that
an item command read raw by its handler still needs its opcode field decoded;
and that original code reports through `OSReport` on paths that carry on, which
course replays keep as console output.
Link showed that an article table slot can hold a bare joint that OnLoad
attaches to a reserved part (`FighterRuntime.joint_slots`; the attached part is
bound and takes no motion track); that an article's item unit compiled whole
supplies the helpers other articles extract from it; that MWCC can auto-inline a
non-static function into its unit's later callers and contract only the inlined
copies, so those callers need a static copy the contraction record covers; that
item attributes can point straight at an animation tree; and that decomp
matching hacks can read attributes through a `Fighter*` or store past a local,
which the preflight now reports.
Young Link showed that a course's flippers exercise article paths no other
course reaches: they hit an arrow stuck in a wall, whose wobble read a table at
its GameCube offset from a neighbouring state table (a scalar view over a table
at an offset, which the preflight now reports, scanning every item unit that
branches on the fighter's item kinds); and that a fighter's own thrown article
hitting it runs the fighter-on-fighter hit statistics.
Jigglypuff showed that an article table can hold non-article data (her hat
model, read only for a hatted costume), and that the attribute survey must
read archive words through the archive's data offset; it had read every
fighter's words 32 bytes early.
Mewtwo showed that the costume tree's shape varies (his first child joint is a
leaf, so a native check must follow a joint's real ancestor path rather than
assume a chain), and that a course's damaging-surface table can index records
by collision joint as well as line kind (eight records); the preflight now
compares the record count against the native capacity.
Game & Watch showed that a fighter can have no effect bank; that OnLoad can
change the fighter's z scale, which the joint and hurtbox matrices read; that a
spawn point can sit within the spawn floor query's reach, so the original
grounds the fighter and enters Wait instead of Fall (the startup checks follow
the branch the original takes); that item attributes can be untyped pointer
arrays (`void**`) and their structs can declare a one-entry placeholder for a
runtime-indexed table (the chef's `entries[1]`); that a host pointer in the
item-variable union can overwrite another variant's field (the preflight now
flags item-variable unions whose pointer fields change aliasing); and that an
article's state descriptor can hold an unrelocated -1 animation word.
Roy showed that fighter data can carry numbers through `bool` parameters: the
colour-animation script command's frame lifetime reached `ftCo_800BFFD0` as a
host `_Bool`, so a colour script that spawns effects (his sword flame) ran for
one frame. Compiled `bool` parameters that carry numbers now take the GameCube
`int` type, and the preflight flags script fields, arithmetic and indexed
values passed into `bool` parameters.
Sheik showed that a fighter can come from a selection with a held button:
holding A through stage load swaps Zelda to Sheik after the stage was chosen
(`fn_8016D8AC`), so her recordings extend a held-A boot movie and storage maps
the Zelda clock to her (`recording.HELD_A_FORMS`). Fighter code can read the
article table directly (her chain's arm poses are two bare joint trees in slots
4 and 5), which the preflight finds from those reads. An item pool's freed
storage goes to the next item while a hitbox still lists the old one as a
victim, as in the original; the observation names each victim by the
generation its hit bound.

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
- **Asset layouts:** see the native-plan roadmap's known blockers. The fighter
  preflight reports them per fighter before the first build.
- **Shared touch points:** `convert_wait`/`convert_stage` default to Pichu's legacy
  package because retained Pichu tests pin its bytes.
- **Forms and partners:** Zelda/Sheik transformation is excluded (a run keeps one
  fighter); the other form is a sleeping sub-fighter ([fighters](../fighters.md)).
  Sheik is selected with A held through stage load (`recording.HELD_A_FORMS`).
  Popo runs alone; his partner states are excluded by the solo scope, and his
  code's partner checks run as original code with no Nana.
