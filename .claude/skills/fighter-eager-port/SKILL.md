---
name: fighter-eager-port
description: Eagerly port a Melee fighter's gameplay logic into the Break the Targets native harness (research/target-test) and drive it to bit-exact parity with the fighter's DTM recordings. Use this whenever the user wants to onboard, port, register or add a character to the native runner, continue a fighter's port, or chase a fighter's DTM divergence, even if they only say "do Fox next", "start on Dr. Mario", "port Ganondorf's moveset" or "I recorded new DTMs for Falco".
---

# Eager fighter port

Port one fighter's original gameplay code into the native Target Test harness in
bulk, then let full-reference comparison against the fighter's Dolphin-captured
DTMs find every mismatch. Fix each mismatch where its cause lives.

This skill is a working procedure. The repository documents stay authoritative,
so read them when a step points there:
- `research/target-test/native-plan.md`: goals, scope, implementation rules, roadmap.
- `research/target-test/native/fighter-extension.md`: the playbook.
- `research/target-test/native/divergence-loop.md` and `dtm-validation.md`: commands.
- `research/target-test/dolphin-launcher.md#capture-queue`: captures.

## What "done" means and why the approach matters

The long-term goal is a standalone runner for route search. That needs every
fighter's gameplay to reproduce Dolphin bit for bit, and it needs that to scale
across 25 characters.

What scales is fixing *shared* code. Most of a fighter is common engine code,
plus family code shared with a clone. Most divergences a new fighter surfaces are
assumptions that happened to hold for the fighters registered before it. When the
fix is generic, the next fighter inherits it. When the fix is a per-fighter
special case, the next fighter rediscovers the bug.

So the bias throughout is:
- Fix the assumption, not the symptom.
- Derive values from original tables and assets, not from literals.
- Never add native `if (kind == X)` logic unless it mirrors the original source.

**Scope.** In scope is unpaused human fighter gameplay and physics: input, action
and animation timing, movement, collision, targets, counts, completion/failure
and timing, plus supported fighter articles and course flippers
(`definitions.COURSE_ITEMS`). Out of scope: pause, CPU AI, general
items, taunts, d-pad input, respawn, rumble, the HUD and display or audio output.
A run is one stock from spawn to a score or a failure; death and the failure outcome
are core, rebirth states are `excluded_by_decision`. Recordings never press the
d-pad. Taunts are excluded wholesale: only their input checks stay original
(`build_skeleton.TAUNT_INPUTS`), their entries are explicit traps, and taunt states
are `excluded_by_decision` in `coverage/state-reachability.json`. Never register a
fighter's taunt unit. Auxiliary code stays only when it affects gameplay state,
timing or shared RNG. Read the Scope and HUD boundary sections of `native-plan.md`
before deciding that something is display-only.

A fighter is done when:
- every recording matches through its endpoint;
- each case's floor is raised in `coverage/ratchet-floors.json`;
- the full gate passes on both builds;
- `numeric_audit` passes with no new allowlist entries;
- every state in the fighter's table has an implementation and evidence
  disposition (or a justified exclusion) in `coverage/<fighter>.json`;
- you have reported the unreached moveset as a recording checklist.

## Ground rules

- **Where to work.** Use the Linux checkout on a native Linux filesystem and the
  repository `.venv` (`.venv/bin/python -B`). `research/target-test/local` (a
  plain directory, or on the WSL host a symlink to the Windows checkout) holds
  data that cannot be regenerated. Never delete anything there without asking.
  Host setup is in `research/target-test/devbox.md`.
- **Fresh outputs.** Every output directory must be new. Never edit a ledgered
  build input while a build runs.
- **Captures.** Use the capture queue only. The probes in
  `research/target-test/scripts/dolphin-queue-policy.json` (`dtm-gameplay-v5`/`v6`,
  `dtm-diagnostics-v1`/`v2`) run unattended. Any other probe, including
  `dtm-diagnostics-v3`, waits for the user's approval. A host with no qualified
  capture backend (see `devbox.md`) cannot capture: stop at the request and
  report it. The user runs
  the single watcher. Never approve jobs, edit the queue policy, start a watcher
  or remove `watcher.lock`. If a job doesn't progress, ask the user.
- **Commits.** Commit only when the user asks. Leave the tree ready to review and
  say what changed.
- **When to ask the user.** Ask about scope decisions: item interactions, a state
  disposition made by decision rather than proof, or anything that would expand
  the excluded features. Also ask when a recording's intent is unclear, for
  example whether it is a full clear and what time the result screen showed.
- **Forms, partners and copied moves.** Zelda/Sheik transformation, Popo's
  partner Nana, and Kirby's copy abilities (whose units the preflight lists as his
  own) reach beyond one fighter's solo play. Agree with the user what the course
  can actually reach before porting any of these paths. Transformation is
  excluded (a run keeps one fighter), but the other form is still created asleep
  beside the selected one and its spawn draws shared RNG, so it is a sub-fighter
  (`references/hazards.md` §15). Sheik is selected as Zelda with A held through
  stage load and runs on Zelda's course (`definitions.SHARED_COURSES`); her
  recordings extend `sheik_boot.dtm` (hazards §10).

## Workflow

Each phase ends with something you can check. Keep going until the fighter is
done or you are blocked on something only the user can provide (recordings,
approval of a probe that does not run unattended, or a scope decision). Don't
stop at the first divergence.

### 1. Preflight (static, before any build)

```sh
.venv/bin/python -B .claude/skills/fighter-eager-port/scripts/preflight.py --fighter <profile-key> --output build/<fighter>-preflight.json
```

The profile key is the random-CSS key (`pikachu`, `dr-mario`,
`captain-falcon`, ...) or a held-A form (`sheik`, `recording.HELD_A_FORMS`).
The preflight reports:

- **Registration values:** CSS selection, kind, code, source and motion table,
  plus the course stage IDs, archive and `StageData` source. The profile status
  says whether the clock prediction has been observed.
- **Effect bank** (`ftData_UnkBytePerCharacter`): its archive and table, and
  whether a registered fighter already uses it.
- **Units:** the fighter's own units and the family units its motion table and
  hooks dispatch into, each marked with the registered fighters that already
  compile it. These units are the overlap you inherit.
- **Cross-kind references** in both directions: functions it uses from other
  fighters' units, which become `init_helpers`, extractions or shared family
  units; and other fighters' units that use its functions, which a later clone
  port will need.
- **Known blockers** the project already tracks: special-attribute structs that
  are not word-typed, and partner or form kinds. Texture callbacks
  (`ftData_UnkCallbackPairs0`) are listed for extraction.
- **Sub-fighter:** the second kind the selection's `ftMapping_list` row creates
  beside this fighter (Zelda's Sheik), and whether `definitions.SUB_FIGHTERS`
  registers it.
- **Kind hooks** from every `ftdata.c` per-kind table.
- **Asset differences:** ftData root slots that are null where registered
  fighters have data, the Wait choices and the visibility groups. Each difference
  is a converter assumption about to break. `exceeds native limit` lines name the
  converter and decoder bounds this fighter's data breaks (for example, Zelda's
  four idle motions or Young Link's multi-variant visibility groups). Generalize
  those bounds before the first run. When you raise a limit, update its check in
  `preflight.py`.
- **Kind branches:** `Ft_Kind_<X>` branches (including partner kinds) in compiled
  shared units. These paths run for the first time with this fighter.
- **Host-layout hazards** in the fighter's units and `types.h`, evaluated after
  the registered host patches (`whole_units.PATCHES`,
  `build_host_headers.HEADERS`), so findings already fixed drop out.
- **Recordings** on disk.

Read the report before writing code, and plan fixes for its flags up front: each
one was a divergence in an earlier port. For what each flag means and the
established fix, read `references/hazards.md`.

If you are choosing which fighter to port next, run the preflight on the
candidates. Prefer one whose units are mostly already compiled by a registered
fighter, such as a clone of one: the onboarding cost is lowest, and its fixes
reach the most shared code.

### 2. Recordings → qualified cases

Follow `dtm-validation.md`.

1. **Store** each original DTM from `local/css-dtm/<key>/` with
   `scripts/recording.py --name <run>`. Recordings must be made with only the
   capture runner's Gecko code enabled ("Boot to Break the Targets"), from a
   `marth_boot.dtm` with the clock `inject_clock.py` writes (hazards §10).
   Storage rejects offset-sensitive clocks; ask the user to re-record.
2. **Register** the `FighterDefinition` and `CourseDefinition` (step 3a) first:
   `prepare` resolves the setup through them.
3. **Prepare** the capture request into `local/phase3/<run>-v5`. The capture
   runner reads requests only from `phase3`. Use `--expected-time` for a course
   clear (ask the user for the result-screen time if the filename doesn't make
   it clear) or `--bounded-ticks` otherwise.
4. **Capture.** Submit to the queue (`dolphin_queue.py submit --probe
   dtm-gameplay-v5 --trial <run>-reference-01 --parameters
   '{"CaseName":"<run>-v5"}' --requester <you>`), then `wait` in the background.
   A capture runs at about 2 ticks/s, so do step 3 meanwhile.
5. **Import** into a fresh `local/phase5/<run>-v5-case`. If the import rejects,
   read the reason and check `references/hazards.md` §10 before doubting the
   recording.

### 3. Register and port eagerly (no reference needed yet)

a. **`definitions.py`**
- Add the `FighterDefinition`, `CourseDefinition` and `FIGHTER_RUNTIME` entry,
  taking values from the preflight. The `FIGHTERS` key must be the profile key,
  and the course key must be `<key>-targets`: recording storage, the frontier,
  `setup_for` and the preflight all rely on those names.
- Set `integrated_stage_package=True`; Pichu's `False` is a legacy pin. A fighter
  that shares an effect bank also shares its `effect_section` tag.
- Follow Mario's pattern: the kind hooks not reached through the
  OnLoad/OnDeath/attribute rows become `extractions` from the fighter's main unit.
  That unit is extracted rather than compiled whole, because the build emits its
  motion table separately.
- List family units, extractions, item units and builders even when a
  registered member already lists them; the build deduplicates. Callbacks a
  fighter's own OnLoad or attribute row delegates to in a family member's unit
  are `init_helpers` (Pichu's, Ganondorf's).

b. **Articles.** Use the `generic` converter with `native_generic_spawn` and
`native_generic_animation`. Check `test_article_survey` for the fighter's
articles. A slot the preflight reports as a bare joint goes in
`FighterRuntime.joint_slots`, not `articles`, and `article_slots` must cover
every slot it reports fighter code reading. When OnLoad registers articles
under kinds read from special attributes (Link's), read the attribute words
from the archive to map each slot to its item kind. Fix a converter limit generically in `article_generic.c` or
`build_projectile.py`; never fork it for one fighter.

c. **Shared code.** Make each shared touch point accept this fighter:
- Shared guards and literals should derive their values from registered data.
- Aggregation points should deduplicate.
- Asset converters should accept the layouts the preflight flagged, once you
  have read the original consumer.
- Host-layout fixes are data: header edits and bit-field reversals go in
  `build_host_headers.HEADERS`, and unit edits in `whole_units.PATCHES`, each
  with a reason. Never write a per-fighter block in a build script.

d. **Eager closure.** Once the build links, run `frontier.py --fighter <name>
--build-dir <out-root>/native-gate --output <file>`. Its `port_summary.fighter_table` lists every in-scope original
function the fighter's whole motion table can reach that the build lacks. Port
it as whole translation units. If a function belongs to common engine code, add
it to the shared `whole_units.UNITS` sections so every fighter benefits. Compare
the list against a registered family member's (same build) to see what is truly
fighter-specific.

e. **Plumbing**
- Add the cases to `frontier.CASES` and `fighter_inventory.INVENTORY_CASES`.
- Write `coverage/<fighter>.json` (`btt.coverage.v1`, modelled on `mario.json`
  and `pikachu.json`). Source anchors must name symbols that exist.
- Add state-reachability dispositions only with a cited source proof. Dispose an
  element-triggered common state (Bury, DamageSong/Sleep, DamageBind, DamageIce)
  for this fighter only after auditing its attacks, articles and course for the
  trigger. Ask the user before disposing anything by decision.

f. **Build and check.** Run `gate.py --out-root build/<fighter>-NN --quick
--only fighter_structure article_survey numeric_audit`. The existing floors must
still pass before you look at the new fighter.

g. **Native smoke (no reference needed).** Build a sanitized copy
(`build_skeleton.py --out build/<fighter>-NN/native-gate-sanitize --sanitize`)
and run:

```sh
.venv/bin/python -B .claude/skills/fighter-eager-port/scripts/smoke.py --fighter <key> --build-dir build/<fighter>-NN/native-gate-sanitize
```

It drives every special, attack, aerial, shield option and fall from a cold
course start and reports each native stop. Fix every one before the first
reference, in shared code where possible. `--failed-from <report.json>` reruns
only the branches that stopped in an earlier `--output` report. Then sweep
every registered fighter in the foreground (about half a minute on a process
pool; `--jobs` sets its size), comparing against the previous sweep:

```sh
.venv/bin/python -B .claude/skills/fighter-eager-port/scripts/smoke.py --fighter all --build-dir build/<fighter>-NN/native-gate-sanitize --output build/<fighter>-NN/smoke.json --baseline <previous smoke.json>
```

A shared fix often clears another fighter's unreached move, and can also stop
one reaching a state it used to: `--baseline` lists every branch whose status,
targets, reached actions or item kinds changed (lost and gained), with a
per-fighter `changed` list in the summary. Account for each change before
moving on; only native errors fail the run. A branch
into an excluded path (Zelda's down special) must stop at its explicit trap;
list it in `EXPECTED_TRAPS`. Original debug-console reports (`OSReport`) are
printed with the branch, not counted as errors. Fighter-specific branches for
shared special code live in a family set (`CAPTAIN_FAMILY_BRANCHES`,
`FOX_FAMILY_BRANCHES`, `LINK_FAMILY_BRANCHES`), and branches for shared
common paths in a capability set (`MULTI_JUMP_BRANCHES` for fighters whose
OnLoad sets `can_multijump`); add a clone or a fighter with the capability to
its set, since its own course can reach paths the first member's did not.
Branches run from the fighter's qualified start state on the route transport
(`route.py`), which takes any stick angle, the C-stick, analog triggers and Z,
so an angled special input can be written as one.

A state no branch reaches is not necessarily a port bug. Read its entry
condition and check it against the course first: Ness's Yo-Yo charge needs
level floor under the Yo-Yo, and his spawn dip slopes up on both sides. A
temporary `fprintf` patch in `whole_units.PATCHES`, built with
`BTT_NO_FMA_CONTRACTION=1` into a scratch directory, shows the values the
condition reads; the replay harness treats any stderr as an error, so read
them from the `RouteExecutionError`. Remove the patch afterwards. It runs in
minutes, while a reference costs a capture and finds only what one recording
reaches.

### 4. Divergence loop

```sh
.venv/bin/python -B research/target-test/native/validate_case.py run --case-file research/target-test/local/phase5/<run>-v5-case/case.json --build-dir build/<fighter>-NN/native-gate --asset-root research/target-test/local/extracted/files --output build/<fighter>-run-NN
```

`--build-dir` rebuilds incrementally from the current tree. Use a new `NN` after
edits. Runs that share a `--build-dir` must run one after another: two at once
rebuild the same directory concurrently and break each other's build. For each stop:

1. **Read the stop:** status, tick, field and native message.
2. **Locate it.** Find the reference's action at that tick. Fighter-table states
   are `341 + index` into the fighter's motion table. Read the original source for
   the failing state and the state it came from.
3. **Get detail.** For a crash, rerun with `--sanitize --build-dir
   build/<fighter>-NN/native-gate-sanitize`. A sanitized build must never share
   a directory with the optimized one. It gives a source-level stack. For a value
   divergence, use `validate_case.py diagnose` (arguments in
   `divergence-loop.md`) for a native window. Request a Dolphin diagnostic only
   when native evidence cannot settle it. For a rounding difference that traces
   back to the ECB or joints, the `skeleton` family (`dtm-diagnostics-v4`, held
   for the user's approval) compares every joint and the ECB at each ECB load
   (`references/hazards.md` §8). For an RNG divergence, `diagnose --families rng
   --profile effects` records each draw's `caller_offset` (resolve it with `nm`
   and `addr2line` on the executable); a Dolphin capture records `caller_address`
   (resolve it against `config/GALE01/symbols.txt`). Matching the two draw lists
   names the extra or missing draw. When the callers match but are arranged
   differently, the effect lists are in a different order: the `generators`
   family (`dtm-diagnostics-v5`, held for approval) snapshots the generator and
   particle lists (`references/hazards.md` §8, effect list order). A shifted draw count can come from a gameplay
   difference several calls earlier: Peach's extra particle draws came from a
   turnip the native destroyed instead of bouncing.
4. **Find the root cause in the original's semantics,** not the symptom. A crash
   can start far from where it surfaces: Pikachu's read of a freed item came from
   a bit-field decoded three functions earlier. Check the per-tick reference
   fields (entity inventory and state, action, RNG) around the stop to see what
   the original did.
5. **Fix it where the assumption lives.** Match the cause to
   `references/hazards.md`. A new class gets a new entry there.
6. **Rebuild and rerun every registered fighter's cases** (`gate.py`). A shared
   fix can move another fighter's floor, so report which floors moved.

With several recordings, work the earliest stop first; the frontier orders the
cases. Once a case reaches a passing stop (an explicit unsupported path or a
terminal match), register it with `ratchet.py add --case-file <case.json>
--comparison <run>/comparison.json`. A divergence fails the gate at any prefix,
so a case can't be registered while it diverges. A terminal match on the
optimized build can still hide an out-of-bounds read (the Ice Climbers' course
read a second animation set past a one-entry table and matched), so run the
case once with `--sanitize` before registering it. After each improvement, run the
full gate (`gate.py --out-root build/<fighter>-NN --jobs 8`; when `local/` is on
the WSL 9p mount, fewer concurrent reads avoid the ENOMEM in `references/hazards.md` §10)
and `ratchet.py raise
--report <out-root>/native-gate-runs/<timestamp>/opt-fighter_structure.json`.

### 5. Close-out

- **Frontier.** Rerun `frontier.py`: no pending states. Compare its whole-table
  port list with a family member's.
- **Coverage.** Record the reached states (the per-tick actions of every case)
  in `coverage/<fighter>.json`, with the unreached ones in its limits.
- **Recording checklist.** Group the unreached move families: ground attacks,
  smashes, each aerial, each special on the ground and in the air (including
  charge, hit and self-hit variants), shield, ledge, wall, damage, idle. The
  user records from it.
- **Docs.** Update the current-state table and roadmap in `native-plan.md`, the
  registered list and "Causes found" in `fighter-extension.md`, and anything a
  fix made stale. Keep the docs about current state and rationale, without
  before/after narration.
- **This skill.** If the port taught something the next one needs (a new hazard
  class, a preflight check that would have caught it, a wrong step here), update
  `references/hazards.md`, `scripts/preflight.py` or this file. Each port
  should make the next one cheaper.

## Report to the user

Lead with the parity result: ticks matched, which recordings, gate status and
floors. Then list each divergence found, with its cause and the generic fix,
marking which fixes change behaviour for fighters already registered. Then the
port status: what's fighter-specific and what is shared engine work left on the
roadmap. Then the recording checklist. Finally, anything left uncommitted or
waiting on the user.
