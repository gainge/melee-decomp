# Fighter porting playbook

How to bring a fighter's gameplay into the native simulator and drive it to parity
with its recordings. The approach is eager: compile the fighter's original code in
bulk, then let full-reference comparison find what is wrong
([implementation rules](../native-plan.md#implementation-rules)). Architecture is in
the [native README](README.md); the iteration commands are in the
[divergence loop](divergence-loop.md).

Registered today: Pichu and Mario, each on its own Target Test course, costume 0,
controller port 0.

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
- **Articles:** prefer the `generic` converter with the `native_generic_spawn` and
  `native_generic_animation` hooks (`article_generic.c`), which decode the original
  `Article` structs and item scripts; it admits item units that never read their
  special attributes. Otherwise write one module per article (converter, spawn hook
  and `Item_80268E5C` validator), plus a `module:function` builder only for
  article-specific closures, as `build_thunder.py` does for Thunder.
- **Attributes:** the special-attribute struct is the one the kind's original
  `ftKindCalcIndiviParamTable` callback copies (`attribute_layout.py`); it must be
  word-typed for the finite check.
- **Cases:** add its cases to `frontier.CASES`, `fighter_inventory.INVENTORY_CASES`
  and [`coverage/ratchet-floors.json`](coverage/ratchet-floors.json) with floor 0 and
  its observed stop, then raise from a passing gate run.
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
math routine (one-ulp differences that later become logic divergences); and an asset
layout assumption that held for one fighter only.

## 4. Close the fighter

A fighter is done when every state its recordings reach matches, every state in its
table has an implementation and evidence disposition or a justified exclusion, its
floors are in the gate, and the numeric audit passes without new allowlist entries.
Report unobserved branches and numeric limits explicitly; a finite corpus does not
prove every trajectory.

## Known blockers

- **Attribute structs:** Link, Young Link, Samus and Jigglypuff special-attribute
  structs contain host pointers, and Sandbag's is undefined. Each needs a
  word-typed struct before registration.
- **Texture callbacks:** only Kirby has `ftData_UnkCallbackPairs0` entries; port them
  at the `skeleton.c` texture boundary.
- **Articles:** host conversion is per article today; generic conversion is on the
  [roadmap](../native-plan.md#medium-term-cast-wide-eager-port). Mario's cape stops
  there.
- **Shared touch points:** `projectile_native.c` still holds Pichu's ground Thunder
  Jolt converter, and `convert_wait`/`convert_stage` default to Pichu's legacy
  package because retained Pichu tests pin its bytes.
- **Forms and partners:** Zelda/Sheik transformation and Popo's partner references
  need their own handling ([fighters](../fighters.md)).
