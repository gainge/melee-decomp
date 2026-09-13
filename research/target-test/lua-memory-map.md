# GALE01 Lua observation map

The read-only [Lua module](scripts/lua/memory_map.lua) maps this repository's
`800752fd81d8d6765fc2dc48584e3ded7f353289` build, expected DOL SHA-1
`08e0bf20134dfcb260699671004527b2d6bb1a45`. This is source-derived layout,
not a runtime qualification result. Verify game revision and readable values
before interpreting any pointer. Guest offsets do not depend on host ABI.

## Absolute anchors and fields

Addresses come from `config/GALE01/symbols.txt`; fields come from the source
anchors below. Sizes are guest bytes. `f32bits` means read using `ReadValue32`
and retain the exact bit pattern, not a decimal-to-float round trip.

| Base / domain | Offsets, widths and meaning | Source |
|---|---|---|
| `0x80479D30` routing | u8 +0 current major mode, +1 pending, +2 previous; +3 current minor, +4 previous, +5 next | `gm/gm_1A3F.c:26–44,219–247` |
| `0x80479D58` scene | u32 +0/+4/+8/+C counters; `0x80479D60` is +8 | `gm/gmscene.c:271–357`; `gm/types.h:849` |
| `0x8046B6A0` VS controller | u8 +0 phase, s8 +1 pauser, u8 +6 terminate, +7 singleplayer, +8 outcome, +E match_over; u32 +24 frames, +28 seconds; u16 +2C timer subframes | `gm/gmvs.c:61`; `gm/types.h:1252–1304` |
| Controller +`0x24C` | `MatchEnd` cache; u32 +8 frame count, u8 +4 outcome. Do not assume this cache is the final exported result | `gm/types.h:604`; `gm/gmvs.c:2099–2126` |
| `0x80490BE0` Target Test exit | `MatchExitInfo`; u8 +10 outcome and u32 +14 exported frame count, meaningful after VS exit has populated it | `gm/gmmultiman.c:19,38–62,321–379`; `gm/types.h:624` |
| `0x8049E6C8` stage | u32 +84 flags, +88 internal ground kind; s16 +6D2 initial targets and +6D4 remaining. Flag bit `0x20` set at final target decrement | `gr/types.h:59–110`; `gr/ground.c:2446–2488` |
| `0x80453080` player slots | stride E90, u32 +0 player state, +4 character kind, +8 player kind, u8 +C transformed index, pointer array +B0 | `pl/player.h:15–146`; `pl/player.c:1034–1042` |
| Selected GObj | pointer +2C is Fighter; require a non-null valid guest range and Fighter +0 backlink | `sysdolphin/baselib/gobj.h:13–32`; `ft/types.h:1127` |
| `0x804D5F94` RNG | pointer to active seed; dereference for u32 value. `0x804D5F90` is default seed storage, not proof of active target | `sysdolphin/baselib/random.c:3–16` |
| `0x804C1F78` pad library | u8 +0 qnum, +1 qread, +2 qwrite, +3 qcount; pointer +8 queue | `sysdolphin/baselib/controller.h:76–84` |
| `0x804C1FAC`, `0x804C21CC` pads | master/game arrays; stride44. Buttons u32+0, previous+4, edges+8/+10; raw-sized axes/analog bytes +18..1F; normalized floats +20..3C; cross byte+40, signed error+41 | `sysdolphin/baselib/controller.h:48–74` |
| `0x804A89B0` origin | PADStatus array; first port's signed stick bytes +2..5 | `dolphin/pad.h:63–75` under `extern/dolphin/include`; symbols `Origin` |
| `0x80407218`, `0x804D76F8` perf | CPU-time float bits at first address; 64-bit start time at second, low word +4 = `0x804D76FC` | `sysdolphin/baselib/perf.c:8–27` |

Paths beginning `gm/`, `gr/`, `pl/`, or `ft/` above are relative to `src/melee`;
`sysdolphin/` paths are relative to `src`. The Lua file supplies exact field
constants and guarded `player_fighter(slot)` and `rng_seed()` helpers. Its pointer
helper accepts only cached MEM1 `0x80000000..0x817FFFFF`; rejection reports an
unsupported/invalid pointer rather than extending the memory map speculatively.

Fighter offsets: kind u32 +4, motion/action ID u32 +10, animation ID +14;
facing f32 +2C; self velocity Vec3 +80, knockback +8C, attack-shield +98,
position Vec3 +B0, previous +BC, delta +C8; ground/air u32 +E0, ground velocity
f32 +EC; controller index u8 +61A; left-stick Vec2 history +620, C-stick history
+638, analog-trigger float history +650, held-button history u32 +65C, pressed
u32 +668, released u32 +66C; animation frame f32 +894. Histories have three
entries. Do not sum velocity components and label the result canonical movement
without following the physics path. Evidence: `src/melee/ft/types.h:1127–1160,
1237–1252,1295`.

For raw pad queue snapshots use the queue pointer, entry stride `0x30`, and port
stride `0xC`. PADStatus has u16 buttons at +0, signed axis bytes +2..5, analog
bytes +6..9, signed error +A. Read qnum dynamically and require read/write indices
in bounds and count <= qnum; zero-count entries are historical data. Both master
and game structs have already passed engine transformations: neither is a
replacement for the original injected controller tuple or queue bytes. See
`controller.c:60–105,351–390` and `controller.h:44–46`.

## Boundary and validity requirements

A valid address is not a valid object lifetime. In menus, after death, and during
scene transitions, fighter pointers may be absent or no longer current. First
check routing, initialized player state, transform index, GObj/Fighter ranges,
backlink and expected fighter kind. The helper intentionally does not claim that
these structural checks prove gameplay phase or snapshot coherence. Keep pointer
values as diagnostics and avoid comparing them as portable object identities.

Do not label an input callback's reads a completed gameplay tick merely because
the scene count advanced. Observe qread/qwrite/qcount, all counters and the helper
performance flags together during R21L. The existing -84 offset has not been
validated. Preserve unshifted counters and repeated callbacks. Performance fields
are diagnostic scheduling hints, not part of gameplay equality.

Completion needs the stage decrement, outcome transition, and exported result.
`gm_80166378` stores `gm_GetFrameCount()` into `MatchEnd.frame_count`
(`src/melee/gm/gm_1601.c:2945–2961`); Target Test exit consumes that exported
field (`gmmultiman.c:344–379`). A zero target count or the controller's cached
MatchEnd alone is not the finish-time oracle. Capture the outgoing match before
mode transitions invalidate player observations, then capture the exit record.

## Pichu setup and enum distinctions

Normal Target Test has major mode `0x0F`; minor 0 is CSS and minor 1 is gameplay
(`src/melee/gm/gmmultiman.c:38–62`). Normal menu entry is Stadium → Target Test
(`src/melee/mn/mnmain.c:2010–2034`). Stage selection follows the chosen fighter
in `gmmultiman.c:309–315`; stage-forcing Gecko codes are unnecessary.

The identifiers are **not interchangeable**: Pichu CSS character kind `0x18`,
Fighter kind `0x17`, external stage ID `0x31`, internal ground kind `0x38`.
Source: `ft/forward.h:116,155`, `gr/forward.h:115`, `gr/stage.c:365`, and the
existing [course manifest](manifests/courses.json). All ten target slots are
expected only once normal course initialization is complete.

The default icon table is not evidence that Pichu is unlocked. CSS updates its
icons using `gm_IsCKindUnlocked` (`mncharsel.c:4367`); this reads the saved unlock
bitmask (`gm_1601.c:2367–2379`; `gmmain_lib.c:917`). A fresh isolated memory card
cannot be assumed to offer Pichu. Record a copied, compatible unlocked save's hash
and settings, or obtain the unlock through normal play. Do not mutate unlock bits
or enable develop/stage-force cheats to silently satisfy the normal fixture.
No supplied user memory card has been assessed by this source-only packet.

If Pichu setup is unavailable, a normal accessible fighter can qualify basic
input/observation plumbing with the limitation reported; it cannot validate the
supplied Pichu route. Captain Falcon remains the separate provisional native-port
pilot. Input initialization, costume, port, RNG, rule settings and save identity
must accompany any initial savestate for a repeatable Pichu replay.
