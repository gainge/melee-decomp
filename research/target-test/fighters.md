# Fighter reference

Cast-wide facts for porting fighters into the native simulator. The procedure is the
[porting playbook](native/fighter-extension.md); this page records what is specific to
Target Test and to each fighter. Source revision for the line anchors:
`800752fd81d8d6765fc2dc48584e3ded7f353289`.

## Target Test specifics

- **25 normal course selections.** The CSS has 25 icons, including Zelda but no Sheik
  (`src/melee/mn/mncharsel.c:228`, `:2032`); a confirmed selection copies the icon's
  character kind unchanged (`src/melee/gm/gm_1B03.c:164`).
- **Ice Climbers run solo Popo.** `gm_801B6428` rewrites selection `0x0E` to solo Popo
  `0x20` before setup (`src/melee/gm/gmmultiman.c:301`), and the solo mapping has no
  secondary fighter (`src/melee/pl/player.c:77`). Nana is not a Target Test entity, but
  Popo's code still references partner paths, which need faithful null-partner handling
  where reached.
- **Zelda and Sheik share Zelda's course.** The stage is chosen first
  (`gmmultiman.c:312`); holding A swaps human Zelda to Sheik later, in `fn_8016D8AC`
  (`src/melee/gm/gmvs.c:1598`), without changing the stage. `GrTSk.dat` is reachable
  only through a forced, nonstandard mapping. Both forms exist from spawn:
  `Player_80031AD0` creates the other form asleep beside the active one
  (`ftMapping_list`, `src/melee/pl/player.c`), and its spawn draws shared RNG, so the
  native creates it too (`definitions.SUB_FIGHTERS`). Transformation swaps entity
  identities and copies position, velocity and input history
  (`src/melee/ft/ftcommon.c:1260`, `ftCommon_8007EFC8`); it is out of scope, since a
  run keeps one fighter.
- **The C-stick is zeroed** for human players in Target Test (`gmvs.c:333`).
- **No opponent and no general items.** Grab, throw, capture and opponent-applied
  states, and general-item states, are disposed in
  [`state-reachability.json`](native/coverage/state-reachability.json) with source
  citations.

## Roster

The mechanisms each fighter brings. Clone families share code but not attributes or
motion data: Mario/Dr. Mario, Pikachu/Pichu, Fox/Falco, Link/Young Link, Captain
Falcon/Ganondorf and Marth/Roy. A mechanism listed here is not evidence that a
recording reaches it; see [moves beyond the floors](#moves-beyond-the-floors).

| Selection | Mechanisms to retain or investigate | Source entry point |
|---|---|---|
| Captain Falcon | Special-move velocity and item-contact branches; special side code is also reused by Ganondorf. | [ftCa_Init_OnLoadForGanon](../../src/melee/ft/kinds/ftCaptain/ftcaptain.c#L347) |
| Donkey Kong | Charged special and character-specific carry/throw states; the carry and Cargo states need an item or a grabbed fighter and are disposed as unreachable solo. | [ftDk_Init_OnLoad](../../src/melee/ft/kinds/ftDonkey/ftdonkey.c#L625) |
| Fox | Blaster articles, illusion, reflector and recovery direction; article kinds are partly asset-selected. | [ftFx_Init_OnLoadForFalco](../../src/melee/ft/kinds/ftFox/ftfox.c#L481) |
| Mr. Game & Watch | Numerous attack-attached item objects, Chef/Judge RNG and bucket state; item subsystem is needed even for some ordinary attacks. | [ftGw_Init_OnLoad](../../src/melee/ft/kinds/ftGameWatch/ftgamewatch.c#L522) |
| Kirby | Multijump, cutter and stone/hammer states; copy abilities need a swallowed fighter, so their states are disposed `unreachable_requires_opponent` and their units are not compiled. | [ftKb_Init_OnLoad](../../src/melee/ft/kinds/ftKirby/ftkirby.c#L2564) |
| Bowser | Flame article generation consumes RNG; special movement and shell states. | [ftKp_Init_OnLoadForGKoopa](../../src/melee/ft/kinds/ftKoopa/ftkoopa.c#L333) |
| Link | Bow/arrow, boomerang, bomb and tether dependencies; OnLoad item identifiers come from special attributes. | [ftLk_Init_OnLoadForCLink](../../src/melee/ft/kinds/ftLink/ftlink.c#L323) |
| Luigi | Green Missile misfire consumes RNG; fireball and cyclone state. | [ftLg_Init_OnLoad](../../src/melee/ft/kinds/ftLuigi/ftluigi.c#L288) |
| Mario | Fireball, cape object and tornado charge; shared Mario-family code does not imply identical clone attributes. | [ftMr_Init_OnLoadForDrMario](../../src/melee/ft/kinds/ftMario/ftmario.c#L168) |
| Marth | Sword attacks and multistage specials; Roy shares code but has separate motion/attribute data. | [ftMs_Init_OnLoadForRoy](../../src/melee/ft/kinds/ftMars/ftmars.c#L452) |
| Mewtwo | Shadow Ball and Disable articles, teleport and aerial movement state. | [ftMt_Init_OnLoad](../../src/melee/ft/kinds/ftMewtwo/ftmewtwo.c#L287) |
| Ness | PK Thunder chain/control and self-hit recovery; PK Fire/Flash, bat and yoyo articles. | [ftNs_Init_OnLoad](../../src/melee/ft/kinds/ftNess/ftness.c#L462) |
| Peach | Float, parasol and turnip/item creation; RNG includes pull selection and forward-smash selection. | [ftPe_Init_OnLoad](../../src/melee/ft/kinds/ftPeach/ftpeach.c#L438) |
| Pikachu | Thunder/jolt articles and direction-dependent recovery; even recovery particle placement consumes RNG. | [ftPk_Init_OnLoadForPichu](../../src/melee/ft/kinds/ftPikachu/ftpikachu.c#L339) |
| Ice Climbers (solo Popo in Target Test) | Standard Target Test rewrites the Ice Climbers selection to solo Popo: Nana is excluded from the normal active-entity requirement. Popo code still references Nana/shared partner paths, requiring reachability or faithful null-partner handling. | [ftPp_Init_OnLoadForNana](../../src/melee/ft/kinds/ftPopo/ftpopo.c#L359) |
| Jigglypuff | Multijump and rollout movement; special-state transitions and animation-driven hitboxes. | [ftPr_Init_OnLoad](../../src/melee/ft/kinds/ftPurin/ftpurin.c#L547) |
| Samus | Bomb, Charge Shot, Missile and grapple-beam articles; tether/recovery and charge state. | [ftSs_Init_OnLoad](../../src/melee/ft/kinds/ftSamus/ftsamus.c#L272) |
| Yoshi | Egg throw/lay and stars; double-jump and egg-roll special state. | [ftYs_Init_OnLoad](../../src/melee/ft/kinds/ftYoshi/ftyoshi.c#L447) |
| Zelda | Din's Fire and teleport; Sheik is created asleep beside her. Transformation is out of scope. | [ftZd_Init_OnLoad](../../src/melee/ft/kinds/ftZelda/ftzelda.c#L260) |
| Sheik (held A on Zelda's course) | Needle inventory/throw RNG, chain and vanish articles; Zelda is created asleep beside her. Transformation is out of scope. | [ftSk_Init_OnLoad](../../src/melee/ft/kinds/ftSeak/ftseak.c#L329) |
| Falco | Fox-family code and own attributes; own Phantasm registration and asset-selected blaster article kinds. | [ftFc_Init_OnLoad](../../src/melee/ft/kinds/ftFalco/ftfalco.c#L468) |
| Young Link | Link-family code and own attributes; aerial timing is initialized from animation length, and additional milk article is registered. | [ftCl_Init_OnLoad](../../src/melee/ft/kinds/ftCLink/ftclink.c#L317) |
| Dr. Mario | Mario-family code and own attributes; vitamin article/selection and cape behavior. | [ftDr_Init_OnLoad](../../src/melee/ft/kinds/ftDrMario/ftdrmario.c#L182) |
| Roy | Marth-family code and separate attributes/motion table; sword hitboxes remain animation-joint driven. | [ftFe_Init_OnLoad](../../src/melee/ft/kinds/ftEmblem/ftemblem.c#L436) |
| Pichu | Pikachu-family code with kind-dependent branches and own attributes; self-damage and article variants require independent traces. | [ftPc_Init_OnLoad](../../src/melee/ft/kinds/ftPichu/ftpichu.c#L340) |
| Ganondorf | Captain-family code with separate attributes/motion table; independent special movement validation is required. | [ftGn_Init_OnLoad](../../src/melee/ft/kinds/ftGanon/ftganon.c#L334) |
| Male Wireframe | Common actions with Boy attributes, animations and hitboxes. Requires an explicit course. | [ftBo_Init_OnLoad](../../src/melee/ft/kinds/ftZakoBoy/ftboy.c) |
| Female Wireframe | Common actions with Girl attributes, animations and hitboxes. Requires an explicit course. | [ftGl_Init_OnLoad](../../src/melee/ft/kinds/ftZakoGirl/ftgirl.c) |
| Giga Bowser | Giga-specific motion table, armor and attributes, with Koopa special callbacks and a flame article. Requires an explicit course. | [ftGk_Init_OnLoad](../../src/melee/ft/kinds/ftGigaKoopa/ftgkoopa.c) |

## Luigi Cyclone starting charge

For GALE01 v1.02, enable this code before loading Luigi to guarantee a charged
first Cyclone on any course.

```ini
$Luigi - Start with Cyclone Charged
C2142368 00000002
90C702D4 38000000
9007222C 00000000
```

The hook runs in `ftLg_Init_OnLoad` at `0x80142368`. It replays the original
`stw r6,0x2D4(r7)` that installs Luigi's attributes, then runs `li r0,0` and
`stw r0,0x222C(r7)`. Here `r7` points to Luigi's fighter data. Zero means
aerial B taps can give lift during the move's mash window. The aerial animation
sets the word to one when it spends the charge. The Cyclone's air-to-ground
transition clears it again. Fighter creation normally inherits the word from
the allocated block, which allows charge to carry across a retry.
[Fighter creation](../../src/melee/ft/fighter.c#L856) ·
[Cyclone callbacks](../../src/melee/ft/kinds/ftLuigi/ftluigispeciallw.c#L130)

The standard generated boot on Luigi's own course at clock `946684800` already
started charged in a headless Dolphin check. With the same jump and B taps,
both the standard and patched boots reached `ftCommon_Ascend` on the first
aerial Cyclone and then spent the charge. In a separate debugger check, setting
the incoming word to one immediately before the hook left it at one on the
standard boot. The patched boot cleared it, took the mash-rise path and spent
the charge. The code is not admitted: like every rule-changing code other than IBG, it
needs the user's scope decision before a route may use it. Admitted, it would need a
separate origin qualified with the code enabled and the native charge word
initialized to zero at fighter load. [Route and origin contract](native-plan.md#scope)

## Shared RNG and determinism hazards

RNG is not limited to obvious random moves, and every consumer shares one seed
(`src/sysdolphin/baselib/random.c:14`). Luigi's misfire (`ftluigispecials.c:52`),
Peach's turnip pull and forward smash (`ftpeachspeciallw.c:44`, `:90`;
`ftpeachattacks4.c:27`), Game & Watch's Chef and Judge (`ftgamewatchspecialn.c:71`;
`ftgamewatchspecials.c:147`), Bowser's flame (`ftkoopaspecialn.c:42`) and Sheik's
needles draw RNG directly; Pikachu and Pichu's recovery draws two floats for particle
placement (`ftpikachuspecialhi.c:199`). Effect, particle and HUD code consumes the same
stream, which is why the simulator keeps those RNG-consuming paths and omits only
display output. The rolls a search can ask for are [steered RNG](native-plan.md#steered-rng). Young Link's initialization writes an animation-derived timing value
through archive-backed attributes (`ftclink.c:324`), so attribute data is not
automatically immutable.

## Asset coverage

All 228 source-named fighter archives (core, costume, motion containers) for the 26
playable kinds are present in the supplied filesystem; the `Pl*AJ.dat` files are
containers of per-motion archives, not single DAT archives. The gate decodes every
motion script of all 33 fighter archives (`command_decode`) and checks every typed
attribute float (`attribute_layout`). Every registered fighter's special-attribute
struct is word-typed, through `build_host_headers.HEADERS` where the decomp
declares pointers or bytes; Sandbag's is undefined, which only matters if it is
ever registered. The machine-readable inventory is
[`manifests/fighters.json`](manifests/fighters.json).

## Moves beyond the floors

What each fighter's floors reach is its moveset tour's kept branches
(`local/routes/tours/<fighter>-tour-*.tour.json`, `kept` and `dropped`), its
three-target break and any matched route capture; `frontier.py` orders what no case
reaches yet ([choose the next slice](native/divergence-loop.md#choose-the-next-slice)).
A move none of them reaches has no Dolphin evidence. Some states no solo run can reach
at all, and the moveset smoke (native only, no reference) missed a few:

| Fighter | Not reachable solo, or smoke notes |
|---|---|
| Bowser | Koopa Klaw holding states need an opponent |
| Yoshi | Opponent capture and the tongue's item swallow stay traps |
| Donkey Kong | Cargo victim helpers stay traps |
| Captain Falcon | Falcon Dive catch/throw and the item-swing forward smash are disposed |
| Ganondorf | As Captain Falcon |
| Fox | Reflector hit states need a projectile |
| Falco | Reflector hit states need a projectile |
| Ness | His spawn dip puts a cold-start up smash over a slope and PK Thunder into terrain; PSI Magnet hit states are disposed and its turn states have no entry |
| Ice Climbers | Nana's states are excluded; the belay string never spawns solo |
| Kirby | Capture, swallow and copy states need an opponent |
| Samus | Smoke reaches every special state |
| Zelda | Transformation is excluded |
| Sheik | Transformation is excluded |
| Jigglypuff | Smoke misses five Rollout states |
| Mewtwo | His spawn floor is a pass-through platform, so a grounded Teleport needs other floor |
| Mr. Game & Watch | Oil Panic's catch and shoot need a projectile; Judge numbers are a random draw |
| Marth | Counter's hit needs an opponent's attack; smoke misses the aerial full-charge Shield Breaker |
| Roy | As Marth; smoke also misses the aerial fourth Dancing Blade swing |

Reflector, Counter and Oil Panic hit states are noted as unreachable in each
fighter's coverage file (`native/coverage/<fighter>.json`) but have no disposition in
[`state-reachability.json`](native/coverage/state-reachability.json).
