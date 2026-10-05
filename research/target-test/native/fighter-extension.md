# Fighter and course extension workflow

Phase 5 implements a shared fighter/course backend and a bounded Mario port.
The acceptance slice is continuous cold-boot gameplay through tick165, including
Mario's first fireball target removal. Optimized and ASan/UBSan acceptance and
the full 64-run regression gate pass. [phase5-checkpoint.json](phase5-checkpoint.json)
records the accepted evidence. This is not a full Mario moveset or full-cast claim.

## Boundaries and compatibility

`definitions.py` owns the registered fighter/course identities. CSS selection,
active internal fighter, costume, course and controller port are distinct.
`build_setup.py` generates the executable's setup and asset registries from those
definitions. Only normal Pichu and Mario Target Test pairings, costume0/P1, are
registered. There is no transformation implementation or arbitrary cross-course
support.

`runtime_backend.py` supplies the same immutable startup/status/effect recipes to
`CourseSession` and DTM validation. `BTTSET1` identifies all five setup coordinates
before the typed startup payload. Unknown combinations fail before gameplay.
`CourseSession(..., setup=setup_for('pichu'))` is equivalent to omitting `setup`.
Existing replay bounds, normalized input restrictions and token semantics remain.
Raw four-port DTM transport stays separate from normalized replay input.

Asset preparation and replay provenance include the selected setup. Unwrapped Pichu
packages remain readable. Every gameplay run, including each retained Dolphin
comparison, uses the shared course path (`--integrated-course-probe` or
`--dtm-course-probe`) with the course status and effect packages
(`retained_target.course_payloads`). The `retained_*` modules own fixture loading and
assertions; production comparison does not import test modules.

Course and DTM runs enable every supported subsystem; there are no per-route modes or
capability switches. `NativeCapabilities` holds only diagnostic storage bounds. The
controller timeline's course contract is the face buttons plus R (`COURSE_BUTTONS`)
and the single qualified stick diagonal (`course_diagonal`). The migration ledger in
`coverage/phase5-guard-audit.json` records earlier guard text. Unsupported reached
branches still fail explicitly.

## Shared code and fighter-specific data

The integrated loaders use actual archive topology and counts: Mario has61
joints,303 motion rows and two idle choices; Pichu has46 joints,320 rows and three
choices. The same motion decoder and original animation, blend, input, movement,
IK and collision routines execute both fighters. Shared loaders check only
fighter-independent invariants (bounds, alignment, topology, finiteness of typed
fields); no shared code pins one fighter's asset bytes.

`prepare_stage.py` and `course.c` decode course geometry, map trees, animation,
spline references and collision bindings. `BTTCOR2` carries semantic mapping and
stage parameter offsets; `BTTSTG5` uses the integrated course graph without the
legacy Pichu moving-model section. Legacy Pichu payloads remain supported. Stage
behavior dispatches to the original `grtmario.c` or `grtpichu.c` callbacks.

Shared code dispatches by kind, never by fighter name. `build_setup.py` generates
`fighter_tables.c` (the registered fighters' rows of the original `ftdata.c`
special, item-visibility and motion-state callback tables) and `fighter_runtime.c`
(`native_fighter.h`: the original OnLoad, OnDeath and individual-attribute
callbacks, the special-attribute size, effect bank and the article table).
`build_skeleton.py` derives archive, costume, motion-archive and motion-state
tables from the same `ftdata.c` rows. Fighter lifecycle and special-action
callbacks therefore come from the selected fighter's source; a registered kind
whose original entry is not compiled traps at its first call.

Articles dispatch through `native_article_for_item`: each `ArticleDefinition`
names its converter, spawn hook, `Item_80268E5C` validator and observation level,
and `build_projectile.py` builds the item GX/logic rows from its original item
unit and `it_3F2F.c` label. `projectile_mario.c` converts Mario's fireball article to host types and
feeds the shared original item runtime. Its movement, terrain bounce, damage,
target removal and retirement use source callbacks. Cape registration does not
implement cape behavior. Drawing-only models/materials and audio output are omitted
at checked boundaries; sound-selection RNG remains intact.

In course mode, effects are generic over banks (`effect_generic.inc`): the common bank
and each fighter's effect bank load every generator descriptor, texture header and
model table from the archive, and models decode lazily on first spawn. Original
`efLib`/`efAsync`/particle/generator code runs every step that consumes shared RNG or
gameplay timing, including deferred spawns and attached effects; only display sinks
are omitted. Colour overlays decode every `Fighter_804D653C` row generically
(`command_native.c`): opcodes 10–20 use their own layouts and 21–23 forward to the
fighter command layouts, and an unknown opcode fails decoding.

## Qualify and validate a recording

Use recording storage and the same `validate_case.py` commands for both fighters.
New capture requests use `btt.capture-request.v2`, pin an expected setup, and
archive the definition/clock recipe by hash. Old v1 Pichu requests retain their
meaning. The immutable `dtm-gameplay-v4` runner verifies observed setup against
the request. Preserve old runners/captures; use the stable launcher with `-Plan`
first, serial captures and fresh output destinations.

The clock injector compensates for marth_boot's measured tick offset. Intake
recognizes that recipe and historical profile clocks, rejects ambiguity, and
still treats character selection as a prediction until replay. The Mario movie's
clock is1790713927; its original bytes are preserved.

The supplied Mario recording has a qualified full reference: terminal scene
tick875,750 timer frames,12.50 seconds. Native acceptance ends at165: fireball
creation at142, target count10→9 and fireball retirement at165. Required fields
include bit-exact fighter and entity state, input, RNG, floor summaries, course
identity and timers. Native damage-log observation attributes6 damage to Mario's
fireball and target slot200. Detailed contact geometry is native-only evidence;
it is not independently qualified by the core Dolphin capture.

```sh
.venv/bin/python -B research/target-test/native/validate_case.py run --case-file research/target-test/local/phase5/mario-through165-case/case.json --build-dir build/native-phase5 --asset-root research/target-test/local/extracted/files --output build/mario-validation-new
.venv/bin/python -B research/target-test/native/validate_case.py inspect --report build/mario-validation-new/comparison.json
```

## Port the next slice

1. Add or review its definition and source motion table. Keep course behavior in
   its definition and original stage callbacks; reuse the simulation loop.
2. Decode assets with shared converters and typed host boundaries. Audit every
   pointer, graph, count, flag word and bytecode operation before extending an
   accepted format. Reject unsupported features rather than substituting another
   fighter's data. Add compatibility evidence for existing payloads.
3. Port lifecycle callbacks, scripts and reached source dependencies. Distinguish
   article registration from implemented creation, movement, collision and
   retirement. Keep gameplay and shared RNG effects; omit display/audio output.
4. Use a qualified case and cached first-divergence reports to expand a continuous
   prefix. Request targeted Dolphin evidence only for a concrete discrepancy or
   missing field. Record implementation and evidence status separately.
5. Rebuild from the current tree with `gate.py` into a fresh out-root and run the
   ratchet, frontier worklist (`--build-dir <out-root>/native-gate`) and comparisons
   against that same build ([build standard](divergence-loop.md#fix-and-revalidate)).
   Require optimized and ASan/UBSan parity and relevant existing regressions.
   Preserve unsupported branches and state the exact conditions exercised. End the
   iteration by recording the longer prefix with `ratchet.py raise`.

```sh
.venv/bin/python -B research/target-test/native/prepare_fighter.py --root research/target-test/local/extracted/files --fighter mario --output build/mario-fighter-component.btt
.venv/bin/python -B research/target-test/native/fighter_inventory.py --fighter mario --with-cases --output build/mario-inventory-new.json
.venv/bin/python -B research/target-test/native/gate.py --out-root build/<iteration>
.venv/bin/python -B research/target-test/native/frontier.py --fighter mario --build-dir build/<iteration>/native-gate --output build/<iteration>/frontier-mario.json
.venv/bin/python -B research/target-test/native/ratchet.py raise --report build/<iteration>/native-gate-runs/<timestamp>/opt-fighter_structure.json
```

## Onboard a fighter

A new fighter needs data and its own code, not edits to shared code:

- `definitions.py`: its `FighterDefinition`, course, and `FIGHTER_RUNTIME` entry —
  headers, its whole source units and extractions,
  init helpers it calls in another fighter's unit, effect archive/section/bank,
  stage package format, article modules and builders, the article-table slot
  count and one `ArticleDefinition` per article.
- Its original source compiled whole or extracted, with any 64-bit host patches
  registered in `whole_units.PATCHES`.
- One article module per supported article: converter, spawn and `Item_80268E5C`
  validator, plus a `module:function` builder only for article-specific closures
  (as `build_thunder.py` does for Thunder).
- Case registration: `frontier.CASES`, `fighter_inventory.INVENTORY_CASES`, floors
  and reachability (below).

The special-attribute struct is the one the kind's original
`ftKindCalcIndiviParamTable` callback copies (`attribute_layout.py`). Every float
word of it and of the common, pickup and vector blocks must be finite at load; the
float-vs-integer typing comes from those C structs, and `test_attribute_layout.py`
applies the same check to every cast archive. Link, Young Link, Samus and Purin's
structs contain host pointers and Sandbag's is undefined; those need a word-typed
struct before they can be registered.

Remaining shared touch points: `projectile_native.c` holds Pichu's ground Thunder
Jolt converter beside the shared item observation code; only Kirby has
`ftData_UnkCallbackPairs0` entries, so a fighter with texture callbacks must port
them at the `skeleton.c` texture boundary; and `convert_wait`/`convert_stage`
default to Pichu's legacy package because the retained Pichu tests pin its bytes.

1. Register its definition and a qualified full-reference case (see above), then add
   the case to [`coverage/ratchet-floors.json`](coverage/ratchet-floors.json) with a
   floor of 0 and its observed stop, and raise it from a passing gate run.
2. Add reachability dispositions for the fighter's own motion table to
   [`coverage/state-reachability.json`](coverage/state-reachability.json). Common-table
   dispositions apply to every fighter; fighter-specific states start open.
3. Dispose element- or effect-triggered common states (Bury, DamageSong/Sleep,
   DamageBind, DamageIce and similar) for that fighter only after auditing its own
   attacks, articles and course hazards for the trigger. One fighter's audit does
   not dispose them for another.

`fighter_structure` checks setup rejection, shared asset preparation and the
[full-reference floors](divergence-loop.md#fix-and-revalidate) of both Pichu
recordings and the Mario recording, including Mario's native fireball-hit attribution
at165. It retains per-case comparison reports and raw native observations. A new
qualified case joins the gate by adding its floor entry. The full gate also protects
historical component boundaries and retained routes.

pichu11-95 matches its full reference through the terminal tick842. pichu21-90 matches
through574 and stops on tick575 at the unported `ftCo_LandingFallSpecial_Enter`. Mario matches through175 and stops at the cape article's
`it_802B2560` on tick176. Mario's later moves, new setups,
transformations and unobserved branches remain future work. A matched finite
prefix does not establish general trajectory or full-moveset coverage.

## Command scripts and action transitions

Action scripts are decoded generically when the fighter archive loads.
`build_commands.py` derives each opcode's length and the per-word field layouts from
`ftaction.c`, `lbcommand.c` and the command structs in `lb/types.h`; handlers whose
cursor movement depends on data or on a random word are listed as audited overrides.
`command_native.c` builds a cell image parallel to the archive body (one 8-byte host
cell per 4-byte word), so goto/subroutine targets keep their identity, and keeps each
original word in the cell's upper half for handlers that read bits through another
layout. Unknown opcodes, truncation, overlapping commands, targets outside the archive
and execution or seeking onto a non-command word fail explicitly; an unrelocated zero
target is the original NULL. `test_command_decode.py` (gate `command_decode`) decodes
every motion row of all extracted fighter archives with this decoder and checks every
goto/subroutine target against the archive relocation table.

Action transitions run the original state machine. The native wrapper checks only
host-representation invariants (fighter identity, finite start/speed/blend, the
installed callbacks and animation tree) and converts motion-flag words generically.
Animation trees are parsed per animation segment. The command interpreter and all
handlers compile whole from `ftaction.c` and `lbcommand.c`.

## Floating-point fidelity

The host compiles with `-ffp-contract=off`, but MWCC contracts `a*b + c` into
`fmadds`/`fmsubs`. Each original fused instruction becomes an `fmaf`/`fma` on its
source expression. Hand-written cases are registered patches; the rest come from
`fma_contraction.py`.

`fma_contraction.py` rewrites the preprocessed unit, so macro bodies and header
inline helpers are covered, using libclang's typed AST
(`research/target-test/requirements.txt`). The rule is `P+Q`, `Q+P`, `P-Q`, `Q-P`,
`X+=P` and `X-=P` with a floating product `P`. When both operands are products, the
left product is fused. The add's type picks `fmaf` or `fma`. The build compiles a
contracted `.i` copy of each unit, and `src/` is unchanged. Only definitions in
`coverage/fma-contraction.json` are rewritten.

`fma_contraction.py derive` builds that list. `fma_sites.py` traces each original
fused instruction's operand data flow: constants from read-only sections, field
offsets, stack spills and integer conversions. Every rewritten site, including those
from inlined helpers, must pair with a distinct original instruction of the same
kind and precision whose operands fit. A two-product site where the other product
also fits is ambiguous. The list is derived with `--accept-ambiguous`: such sites
take the left product and are recorded per site as `rule-inferred` evidence, apart
from site-verified ones. Of 299 two-product sites checked, 101 discriminated and all
fused the left product; none contradicted the rule. Original code often leaves an eligible sum
unfused, so a definition owning an unmatched site is not rewritten.

Each listed definition carries a digest of its preprocessed body. A changed body
fails the build until the list is re-derived.

MWCC expands MSL's `extern inline sqrtf` inline everywhere (`frsqrte`, three double
Newton steps, `frsp`), and the out-of-line weak `sqrtf__Ff` has the same body.
`msl_math.h` routes `sqrtf` to that sequence for every skeleton unit. The generated
`host-include/placeholder.h` routes `sqrtf_accurate` to its four-step variant. It
also maps `__frsqrte` to the Gekko estimate (`native_frsqrte_estimate`). Hand-written
MSL refinements therefore run as written, and contraction fuses their Newton steps
like any other site. The audit counts any refinement as one estimate plus its fused
steps, whichever form the native code takes. `C_VECMag` stands in for paired-single
`PSVECMag` and keeps the host square root.

Original trig is not libm either. `msl_math.h` routes `sinf`, `cosf` and `tanf` to the
MSL `trigf.c`/`math_1.c` port in `numeric_math.py`. It routes `atan2f`, `acosf`,
`asinf` and `atanf` to Melee's `lbtrigf.c`, compiled whole with its fused steps and
its single-precision `frsqrte`/`frsp` refinements. `expf` and `powf` are Melee's
`lb_00CE.c` series. `fmodf` is MSL's `math.h` inline, generated in `sdk_math.py`: its
quotient goes through `__cvt_dbl_usll`'s saturating truncation and `__cvt_sll_flt`,
and the result is one `fnmsubs`. Every call site calls the same routine the
original object calls.

`math_runtime.py` supplies the routing header, the generated placeholder and the
routine definitions. Every compile of original source uses it: the skeleton
build, `build.py`, `check_raw_controller.py`, `test_ground_numeric.py` and the
`test_iteration.py` rotation probe. Each standalone script exposes
`compile_commands(out)`.

`numeric_audit.py` (gate test `numeric_audit`) reruns each of those compiles as a
preprocessor pass. For every compiled function whose source is original code, it
compares the native text with the split original object (`build/GALE01/obj`,
disassembled in Gekko mode). The comparison covers fused instructions against
`fmaf`, MSL and estimate square-root sequences against their routed helpers, and
math calls against the routine each original call reaches. Helpers MWCC inlined
are counted in their callers. A script that force-includes `host.h` without being
registered fails the test.

`coverage/numeric-allowlist.json` accepts known mismatches per (build, origin,
function). Each entry pins the exact original-versus-native counts and names a
documented class. Verified-equivalent classes cover count-only artifacts: the MSL
trig reduction loop and the bit-checked `PSVECNormalize` emulation. Debt classes
cover unpatched fused multiply-adds, unmodeled
SDK paired-single C alternatives,
paired-single emulations without a bit oracle (`PSMTXConcat`, `PSMTXMultVec`),
and `PSVECMag`'s host square root. A new or
changed mismatch fails, and so does an entry that no longer matches. Fixing a
function means deleting its entry, so debt only shrinks.

## Whole translation units

`whole_units.py` lists the original files compiled whole: the command interpreter,
map collision (`mplib.c`, `mpcoll.c`), fighter collision/common/ground code
(`ftcoll.c`, `ftcommon.c`, `ft_081B.c`), the common actions the references reach, the
Pikachu/Pichu specials and Mario's side special. Each compiles from its original
text with only the registered single-match patches (64-bit pointer sites, guest-word
layouts, original fused multiply-adds, output-only omissions and diagnostics), with
pointer/integer casts as errors. Definitions previously extracted into helpers are
removed automatically; a removed helper definition that differs from the original
fails the build unless its patch is registered. Unresolved callees link to explicit
traps; an unresolved original data symbol fails the build, with no exceptions.
Original data the reached code names is defined natively (`HSD_GObj_CameraKind`,
the All-Star block, the crowd-audio pointer), and the general-item and item-material
table selections in `item.c` fail explicitly instead of reading those tables. `fighter_tables.c` carries the registered fighters'
entries of the per-kind `ftdata.c` tables those units read. Malformed assets are
rejected by generic checks only, never byte-exact package pins. Examples are effect
descriptors whose texture group falls outside their bank, motion rows with flag bits
outside every decoded field (checked when rows are decoded), unknown command opcodes,
and graph, track and hitbox bounds.
