# Course reference

The 25 normal Break the Targets courses: identities, archives, the shared stage
machinery and the course-specific dynamics a runner must reproduce. All 25 normal
courses are registered in the simulator, each with its own fighter (Sheik on
Zelda's), and each has its fighter's moveset tour and three-target break matched
against Dolphin ([current state](native-plan.md#current-state)). Source
revision for the line anchors: `800752fd81d8d6765fc2dc48584e3ded7f353289`. Completion
and failure timing are in the [frame contract](frame-contract.md#target-hit-completion-and-result-timing).

## Coverage and identity

There are **26 source-mapped character/course combinations, of which 25 are normal CSS-selectable courses**. The Sheik-specific mapping requires forced or nonstandard character selection; normally Sheik starts on Zelda’s course. Stage selection uses the first matching entry of `lbl_803D5168` via [`gm_801647F8`](../../src/melee/gm/gm_1601.c#L2351), then indexes [`stage_id_map`](../../src/melee/gr/stage.c#L340). External stage IDs and internal `Gr_Kind` IDs differ: for example Mario is stage `0x21`, ground `0x28`. Never substitute one namespace for the other.

The executable source table contains trailing data `{ 0x48, 0x00 }, { 0 }` while the search tests `0x148`. That mismatch is an invalid-character investigation item; valid playable IDs find earlier entries. The inventory explicitly covers the 26 valid IDs and does not interpret the trailing duplicate as a 27th course or promise safe invalid-input behavior.

**Ice Climbers Target Test starts solo Popo:** [`gm_801B6428`](../../src/melee/gm/gmmultiman.c#L271) substitutes selected `CKind_PopoNana` (`0x0E`) with `ChKind_Popo` (`0x20`); stage lookup maps it back to `0x0E`. A Nana-dependent simulator pilot is therefore not representative of normal Target Test setup. Zelda and Sheik have separate source entries, but only Zelda has a CSS icon. Holding A during initialization swaps Zelda to Sheik after stage selection, preserving Zelda’s course. Mid-run transformation is out of scope ([scope](native-plan.md#scope)).

**Normal-course reachability evidence:** [`icons`](../../src/melee/mn/mncharsel.c#L161) contains 25 initialized character icons and Zelda at line 228, with no Sheik icon. Normal selection copies `icons[].char_kind` at line 2655; random selection uses `HSD_Randi(0x19)` at line 2032. [`gm_801B0730`](../../src/melee/gm/gm_1B03.c#L157) copies the selected character unchanged. [`gm_801B6428`](../../src/melee/gm/gmmultiman.c#L312) chooses the stage first; later [`fn_8016D8AC`](../../src/melee/gm/gmvs.c#L1598) swaps the player’s Zelda/Sheik kind when A is held, without updating the stage. A standard search corpus therefore needs 25 courses with Zelda/Sheik initial-form variants on Zelda’s course; keep `GrTSk.dat` separately as a nonstandard mapped case.

[The generated manifest](manifests/courses.json) includes the selected and runtime character IDs, both stage ID namespaces, source module, archive name, initialization callback, callback table, source complexity flags, source evidence per row, and explicit unknowns. These callback flags rank *source dependency complexity*, not geometric difficulty or measured runtime cost.

| Character kind | Stage / ground | Archive | Source dependency class |
|---|---|---|---|
| CKind_Captain | `0x22` / `0x29` | `GrTCa.dat` | shared stage pattern asset complexity unknown |
| CKind_Donkey | `0x24` / `0x2B` | `GrTDk.dat` | shared stage pattern asset complexity unknown |
| CKind_Fox | `0x27` / `0x2E` | `GrTFx.dat` | custom collision dynamics |
| CKind_GameWatch | `0x38` / `0x3F` | `GrTGw.dat` | shared stage pattern asset complexity unknown |
| CKind_Kirby | `0x29` / `0x30` | `GrTKb.dat` | shared stage pattern asset complexity unknown |
| CKind_Koopa | `0x2A` / `0x31` | `GrTKp.dat` | shared stage pattern asset complexity unknown |
| CKind_Link | `0x2B` / `0x32` | `GrTLk.dat` | shared stage pattern asset complexity unknown |
| CKind_Luigi | `0x2C` / `0x33` | `GrTLg.dat` | shared stage pattern asset complexity unknown |
| CKind_Mario | `0x21` / `0x28` | `GrTMr.dat` | fighter callback presentation coupling |
| CKind_Mars | `0x2D` / `0x34` | `GrTMs.dat` | shared stage pattern asset complexity unknown |
| CKind_Mewtwo | `0x2E` / `0x35` | `GrTMt.dat` | custom collision dynamics |
| CKind_Ness | `0x2F` / `0x36` | `GrTNs.dat` | shared stage pattern asset complexity unknown |
| CKind_Peach | `0x30` / `0x37` | `GrTPe.dat` | shared stage pattern asset complexity unknown |
| CKind_Pikachu | `0x32` / `0x39` | `GrTPk.dat` | shared stage pattern asset complexity unknown |
| CKind_PopoNana | `0x28` / `0x2F` | `GrTIc.dat` | custom material objects |
| CKind_Purin | `0x33` / `0x3A` | `GrTPr.dat` | custom dynamic collision |
| CKind_Samus | `0x34` / `0x3B` | `GrTSs.dat` | shared stage pattern asset complexity unknown |
| CKind_Yoshi | `0x36` / `0x3D` | `GrTYs.dat` | shared stage pattern asset complexity unknown |
| CKind_Zelda | `0x37` / `0x3E` | `GrTZd.dat` | shared stage pattern asset complexity unknown |
| CKind_Seak | `0x35` / `0x3C` | `GrTSk.dat` | shared stage pattern asset complexity unknown |
| CKind_Falco | `0x26` / `0x2D` | `GrTFc.dat` | custom collision dynamics |
| CKind_CLink | `0x23` / `0x2A` | `GrTCl.dat` | shared stage pattern asset complexity unknown |
| CKind_DrMario | `0x25` / `0x2C` | `GrTDr.dat` | shared stage pattern asset complexity unknown |
| CKind_Emblem | `0x39` / `0x40` | `GrTFe.dat` | shared stage pattern asset complexity unknown |
| CKind_Pichu | `0x31` / `0x38` | `GrTPc.dat` | shared stage pattern asset complexity unknown |
| CKind_Ganon | `0x3A` / `0x41` | `GrTGn.dat` | custom collision dynamics |

## Common stage and item dependencies

[`Ground_InitTargetStage`](../../src/melee/gr/inlines.h#L51) clears/sets stage flags, creates stage objects 0, 1, 2, initializes camera and death bounds, spawns targets, then spawns stage-anchored flippers. Five modules expand the equivalent initialization to load `yakumono_param`. [`Ground_SetupStageCallbacks`](../../src/melee/gr/inlines.h#L32) invokes initialization synchronously and registers object processing at priority 4; it also registers a draw callback. Removing that drawing registration does not establish that joint/animation processing can be removed.

- [`Ground_801C34AC`](../../src/melee/gr/ground.c#L1901) maps archive joint traversal indices to semantic joint slots in `stage_info.x280`. The mapping pairs and tree traversal semantics are essential; raw vertex extraction alone is insufficient.
- [`Ground_801C4210`](../../src/melee/gr/ground.c#L2443) scans semantic joint slots **199 through 219 inclusive**, spawns `It_Kind_Mato` at present joints, and stores both the successfully spawned count (`x6D2`) and remaining count (`x6D4`). Do not hardcode ten targets from general game knowledge: verify actual assets and successful allocation.
- [`it_8027B5B0`](../../src/melee/it/itzako.c#L53) initializes target position from the joint and stores its reference. [`itMato_UnkMotion0_Phys`](../../src/melee/it/kinds/itmato.c#L45) recomputes target position from that joint every physics callback. Animated targets need their upstream joint transform evaluation.
- [`Ground_801C42AC`](../../src/melee/gr/ground.c#L2466) scans slots `0xFC..0x103`, creating item kind `0x14` (`It_Kind_Flipper`) wherever a joint exists. This is a *shared capability*, not evidence that all 26 courses contain flippers. Asset inspection finds declared flipper slots in Luigi's (3), Bowser's (1), Marth's (4), Roy's (4) and Young Link's (3) courses. Runtime creation, spinning and fighter knockback match Dolphin on every flipper course: a Fox flipper-launch case on each (`fox-on-<course>-element-01`, `definitions.COMMON_ITEMS`).
- [`Ground_801C2FE0`](../../src/melee/gr/ground.c#L1676) refreshes collision joints using both source stage mappings and archive mappings. Every course contains this shared collision refresh pattern. Actual moving geometry requires animation evaluation even in short/simple stage modules.

### Source-confirmed exceptions

- **Jigglypuff:** [`grTPurin_80223388`](../../src/melee/gr/grtpurin.c#L127) checks mapped joints `0x37,0x39,0x3B,0x3D,0x3F,0x41,0x43` and adds/removes their collision joints depending on world `x < 130.0f`. It also supplies `yakumono_param->x0` for collision joints 0 and 1. This is a strong dynamic-collision regression case.
- **Ice Climbers:** [`stageGObj2_OnInit`](../../src/melee/gr/grticeclimber.c#L134) starts an additional animation and registers material objects using an explicit joint list through `grTIceClimber_80221288`. Each receives a hurt capsule with endpoints `(-1,0,0)` and `(1,0,0)`, scale 4. The break callback hides the associated joint, emits an effect, quake, and sound, then destroys the material item. Despite its name, `grMaterial_801C8CFC` creates gameplay item objects; it must not be removed wholesale as rendering code. Collision consequences beyond these observed calls require tracing item material behavior and the assets.
- **Fox, Falco:** custom collision dynamics are selected by line kind (floor, ceiling, right wall, left wall) for collision joint 0 from archive `yakumono_param` (respective stage files, final `DynamicsDesc*` callback).
- **Mewtwo:** [`grTMewtwo_802224B4`](../../src/melee/gr/grtmewtwo.c#L225) selects four line-kind-specific descriptors for each of collision joints 0 and 1.
- **Ganondorf:** [`grTGanon_802249B4`](../../src/melee/gr/grtganon.c#L160) selects ceiling/right-wall/left-wall descriptors for collision joint 0.
- **Mario:** [`lbl_8021FB50`](../../src/melee/gr/grtmario.c#L175) inspects current/previous fighter position, detects crossing a scaled `y=-120` plane, and emits particles/sound. This is presentation coupling through a fighter callback, not demonstrated gameplay force or damage. Any stub requires side-effect/RNG validation.
- **Other 19 courses:** inspected stage modules use the shared animation/collision pattern without the above source exceptions. This classification does **not** establish static targets, hazard absence, simple geometry, or equal performance.

## Asset inspection

The user-supplied filesystem was extracted locally during this research. [`course-assets.json`](manifests/course-assets.json) records SHA-256, sizes, public-symbol inventory, collision counts/ranges, map-object animation-table presence, and declared semantic target/flipper/spawn/camera slots for every source-mapped archive. Binary contents and coordinates are not tracked.

Reproduce with:

```sh
.venv/bin/python research/target-test/scripts/inspect_courses.py \
  --root research/target-test/local/extracted \
  --output research/target-test/manifests/course-assets.json
```

**Result: 26/26 decoded successfully.** Checks include DAT table bounds; vertex/line/joint array bounds; finite vertex/joint-bound values; valid line vertex/adjacency indices; valid collision-joint line and vertex ranges; semantic mapping pair bounds; and map-object descriptor bounds. Malformed-input probes also rejected a truncated header, out-of-body collision pointer, NaN vertex, and invalid line endpoint. This establishes internal consistency under the source layouts, not correct runtime reconstruction.

- **25 archives declare ten target semantic slots; `GrTSk.dat` declares three.** Sheik's file has only two collision vertices, one line, and one collision joint. The source reachability trace above resolves this apparent anomaly: `GrTSk.dat` is a forced/nonstandard mapping, while ordinary Sheik initialization preserves Zelda’s selected course. Thus all 25 normal course archives declare ten targets.
- All 26 contain `map_head` and `coll_data`; complete public-symbol lists are in the manifest. Presence of a `yakumono_param` symbol does not itself mean source uses custom collision dynamics.
- Declared flipper slots occur in Bowser (1), Luigi (3), Marth (4), Young Link (3), and Roy (4). Other archives have none in the scanned slot range. These are archive mapping counts; flipper creation is compared on Fox's element capture of each of these courses.
- Map objects 1 and 2 have non-null joint-animation tables in 24 archives. Zelda and Sheik have a table on object 1 only. Non-null tables do not establish which targets/platforms move, or whether a track changes a gameplay-relevant transform.
- Ice Climbers has 257 collision vertices, 235 lines, and 63 collision joints, the largest counts in this set. Jigglypuff has 101/92/15 and custom position-gated collision. Mr. Game & Watch has 15/10/4, Dr. Mario 40/35/6, and Ganondorf 34/27/10. Count alone is not a cost estimate: Ganondorf has custom collision descriptors, while character/projectile dependencies differ.

The `courses.json` fields remain explicitly source-only unknowns; combine them with `course-assets.json` for decoded observations. Target semantic IDs are identifiers, not target coordinates or a guarantee that all referenced joints resolve. Runtime geometry and events are qualified by the native simulator's course comparisons, not by this static inspection.

`scripts/inventory_courses.py --check` regenerates the source interpretation in memory
and compares it with [`manifests/courses.json`](manifests/courses.json); regenerate
without `--check` only after reviewing changed mappings.
