# Native port: executable checkpoints

## MVP scope

The host work follows the [bounded native plan](../native-plan.md#scope):
**unpaused human fighter gameplay and game physics**, including input, action and
animation timing, movement, collision, targets, counts, completion/failure and
timing. Item-system support is limited to targets and supported fighter
attacks/projectiles.

Pause/unpause, CPU AI, general item behavior (including spawning and pickups),
rumble and presentation-only audio, rendering, UI and bonus-stat output fidelity
are excluded. Pausing adds no benefit to the input-search objective; rumble is
controller feedback with no in-game effect. Retain auxiliary computations only
when they affect supported gameplay state, timing or shared RNG, implementing
only the behavior required by supported fighter and physics paths. Engine
dependencies must not expand the scope; excluded features must not become
milestones or acceptance criteria.

## Current state

The integrated probe runs retained controller fixtures after original Pichu
course, target and fighter startup. Real collision enters Landing at 25 and Wait at 55;
original intro/OnStart, input enable, HUD and timer boundaries remain 85,
124 and 125. A controller timeline presses X at 126, holds it through 135
and releases it at 136. Original input handling enters KneeBend at 126 and
JumpF at 129. Three maps, ten targets and the fighter advance together.
Supported float bits, action, animation, RNG, all 80 input bytes and timing
match both retained input references under the calibrated seed fixture.
The [first-target checkpoint](wait-integrated-target-checkpoint.json)
records identical 150-tick output from optimized and ASan/UBSan builds. Original
projectile collision and Mato callbacks remove target slot 199 and the jolt,
leaving nine targets. Core gameplay fields and shared RNG match four retained
references through150; 606 initialized interaction fields match the paired
projectile captures at148–150. Fourteen malformed-data checks and 22 focused regressions pass. Original
damage-digit shake calculations retain shared RNG with disconnected output joints;
display fidelity remains excluded.

[One-stock failure](wait-integrated-failure-checkpoint.json) matches both retained
references through177, including shared RNG: natural death176, failure177 and a
stable native boundary178. Both builds pass six guards and the earlier regressions.
[Bounded target search](wait-target-search-checkpoint.json) branches at89 between
B90 and noB, leaving nine/ten targets at150. Three A/B/A rounds, reverse ordering,
23 API guards and seven motion-data guards pass in both builds. B90 retains its
oracle qualification; noB has native supported-path and determinism checks only.
The [course replay/search MVP](wait-course-replay-search-checkpoint.json)
extends the [retained full course](wait-integrated-route447-checkpoint.json) with
terminal-aware cold replay and finite input branching. Original Pichu gameplay
breaks all ten targets and completes at tick 447 with timer 322. A known bottom-death
branch fails at 177 with timer 52, even when the requested horizon is 447;
a live request through 176 returns exactly 176 ticks. Both builds match four
successful-route core/RNG references, paired failure references, movement through
446, ten target callbacks and 97 geometry boundaries through 180. Later projectile
contact/inventory geometry remains unobserved. Full movesets, other courses and
worker scaling remain future work; unsupported paths fail explicitly.

[course_replay.py](course_replay.py) binds immutable input-prefix tokens to the
session, seed, binary/packages and raw prefix. Restore starts a fresh process;
terminal tokens trim unapplied inputs and reject continuation. Existing input140
and target150 APIs keep their limits. [course_search.py](course_search.py) ranks
completed, live bounded and failed outcomes by targets and original timer, with
an order-independent name tie-break; native errors receive no score. Three A/B/A
rounds and reverse-order searches pass on optimized and ASan/UBSan builds, along
with 30 protocol checks, 32 session guards per build and earlier regressions.

Median full cold completion447 requests take ~466ms optimized/~565ms
sanitized; failure177 requests take ~342ms/~427ms. These include runtime hashes,
token checks, initialization, replay, output and parsing under shared qualification
load with concurrent owned checks. Root focused checks ran later. These are
whole-request costs, without an engine-only throughput or scaling claim.

Run the reviewable JSON family with the qualified executable; reports must be fresh:

```sh
.venv/bin/python -B research/target-test/native/course_search.py --executable build/native-course-replay/scene-start-probe --asset-root research/target-test/local/extracted/files --family research/target-test/native/course_search_example.json --report build/course-search-example.json
```

The example selects completion over natural failure. Python callers can supply
`ControllerRecord` values to `CourseSession.run`, checkpoint a live result and
evaluate named `Branch` suffixes with `search`. Transport admits port 0, A/B/X/Y/R,
canonical cardinal 80-step main-stick values and the previously supported (51,61)
diagonal, with other axes neutral; gameplay support remains bounded by native guards.

Preserve qualified build directories and checkpoint archives. For a fresh reconstruction:

```sh
.venv/bin/python -B research/target-test/native/build_skeleton.py --out build/native-course-replay-rebuild
.venv/bin/python -B research/target-test/native/build_skeleton.py --out build/native-course-replay-rebuild-sanitize --sanitize
.venv/bin/python -B research/target-test/native/test_integrated_course_backend.py --executable build/native-course-replay-rebuild/scene-start-probe --asset-root research/target-test/local/extracted/files --stdout-dir build/native-course-replay-rebuild/backend-oracle-outputs --report build/native-course-replay-rebuild/integrated-course-backend-validation.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python -B research/target-test/native/test_integrated_course_backend.py --executable build/native-course-replay-rebuild-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --stdout-dir build/native-course-replay-rebuild-sanitize/backend-oracle-outputs --report build/native-course-replay-rebuild-sanitize/integrated-course-backend-validation.json
.venv/bin/python -B research/target-test/native/test_course_replay.py --executable build/native-course-replay-rebuild/scene-start-probe --compare-executable build/native-course-replay-rebuild-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --rounds 3 --report build/course-replay-rebuild-validation.json
.venv/bin/python -B research/target-test/native/test_course_search.py --executable build/native-course-replay-rebuild/scene-start-probe --compare-executable build/native-course-replay-rebuild-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --rounds 3 --report build/course-search-rebuild-validation.json
```

## Input-prefix replay branching

[wait-target-search-checkpoint.json](wait-target-search-checkpoint.json) also
rechecks input replay: three A/B/A rounds and 30 rejection checks per build.
[replay.py](replay.py) restores an
immutable seed/input token in a fresh process and verifies every prefix frame.
Neutral through125 and JumpF through140 retain oracle qualification; the extra
neutral branch126–140 has determinism checks only. No engine-memory snapshot or
same-process reset is claimed. Build sources are attested once at session creation;
full executable, wrapper and package hashes are checked on every request. Median
140-tick JumpF requests are ~105ms optimized/~185ms sanitized, including cold
startup, output and parsing during concurrent qualification checks. The [prior runtime record](wait-replay-runtime-checkpoint.json)
and [earlier replay record](wait-replay-checkpoint.json) remain preserved.

```sh
.venv/bin/python research/target-test/native/test_replay.py --executable build/native-route447/scene-start-probe --asset-root research/target-test/local/extracted/files --compare-executable build/native-route447-sanitize/scene-start-probe
```

## Controller-driven KneeBend, JumpF and X release

[wait-integrated-input-checkpoint.json](wait-integrated-input-checkpoint.json)
records optimized and ASan/UBSan checks: two seeds, 140 complete ticks, 30
malformed-input/asset and boundary checks, an empty neutral timeline, and
18 focused regressions including strict neutral 125 and numeric 60 ticks.
The calibrated run matches `state-edge-control-01` and every held replay
arm bit-for-bit for supported fields. No new Dolphin capture was needed.

The timeline writes port 0 Game/CopyStatus before original scene OnFrame
and GObj procedures. Fighter input conditioning and history stay original;
no fighter state is injected. `BTTINP1\0` packages contain a little-endian
u32 count followed by ordered 36-byte records: tick, port, buttons (u32),
then six f32 axes. The last record remains held. This slice accepts X and
neutral axes only, with press/release transported to original input code.

Original KneeBend and Jump physics/collision use real AJ graphs: row 15's
source Landing figatree has 210 tracks/30 frames; JumpF has 117/45. JumpF's
real command script executes SFX 74, wait-to-frame 2, GFX 0x402 and END.
Real typed SFX scalars retain the Jump voice sentinel 0x83D60, which the
original voice helper naturally skips. Bounded bank-0 SFX translation
retains its no-RNG branch; playback stays omitted. The attached EfCo
bank-0 generator 89 and original particle script preserve emission,
random size and live-child cleanup RNG, including draws after emission
stops. Texture and particle drawing stay omitted.

The last state is JumpF frame 11 at `(-15.4299479,-24.3948708,0)`, Y velocity
`1.39000034`, RNG `bd4b79b2`, match frame/subframe 16. Airborne collision
retains the last floor index 3 with environment flags 0. The transport is
a declared controller boundary, without hardware/movie polling equivalence;
short-hop, double-jump and other moves are not accepted by this evidence.
All 45 earlier checkpoints and 39 registered runners remain preserved.

```sh
.venv/bin/python research/target-test/native/test_integrated_input.py --asset-root research/target-test/local/extracted/files --report build/native-skeleton/integrated-input-validation.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_integrated_input.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/integrated-input-validation.json
```

## Earlier intro, OnStart, Go and timer activation


[wait-integrated-intro-checkpoint.json](wait-integrated-intro-checkpoint.json)
records optimized and ASan/UBSan checks: two seeds, 125 complete ticks, two
new texture-operand guards, the explicit 125-tick bound and 16 focused
regressions, including the unchanged strict 60-tick numeric regression.
Both retained reference runs match all supported fields: float bits, action,
RNG, all 80 input bytes, input-disabled/HUD flags, phase/outcome, match frames,
timer seconds/subframes and gameplay counters. The calibrated seed does not
establish menu/profile or input polling equivalence; headless render counter
zero remains excluded.

Original status AObj completion and GObj insertion/free determine the timing.
Go runs its first frame in the intro completion pass. Ground priority 10 runs
at 85; Pichu's original 81-entry NULL-descriptor Zako owner first runs at 86,
executes its stage-point/bounds loop and consumes no RNG. It runs 40 times
through 125. Procedure counts are 129 through 84, 131 through 124 and 130 at
125 after Go is freed. Source OnFrame precedes procedures, giving the first
timer increment one tick after HUD activation.

Wait's first subroutine at 75 uses the bounded texture output adapter;
command timers/returns and the original fighter dirty bit remain. Pichu's
source callback-pair row is NULL. The cheap original neutral pauser getter
reads shared zero PadCopyStatus; this is an unpaused fixture, with no pause
behavior acceptance or presentation work. No new Dolphin capture was needed;
all 44 earlier checkpoint files and 39 registered runners remain preserved.

```sh
.venv/bin/python research/target-test/native/test_integrated_intro.py --asset-root research/target-test/local/extracted/files --report build/native-skeleton/integrated-intro-validation.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_integrated_intro.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/integrated-intro-validation.json
```

## Earlier moving-platform numeric parity

[wait-platform-numeric-checkpoint.json](wait-platform-numeric-checkpoint.json)
records optimized and ASan/UBSan checks: two seeds, 60 complete ticks, 25 retained
malformed-data guards, two finite trig-range guards and 14 focused regressions.
Both builds match the supported 60-tick core fields against `transition-01`
and `stable-neutral-01`; the calibrated seed remains a fixture, not menu/profile
initialization parity. Headless render counter zero remains excluded.

One registered original-DOL capture reads 27 completed ticks and nine numeric
snapshots. Tick 24 exposes the host-libm/original-MSL matrix difference; tick 25
exposes Hermite's three float FMAs and SDK matrix-vector grouping. Original MSL
trig, the proven Hermite FMA order and `PSMTXMultVec` multiply/FMA/add order are
restored. All joint/parent SRT, matrices, flags, AObj/FObj state, track bytes and
floor vertices at ticks 24–27 now match; tick 26 carry returns
`41c33088/c236ad40`. Concat and remap remain unchanged. The source-backed
collision-point guard follows PS order; original gameplay writes remain intact.

Runner v1 rejected the changed roaming save before launch. Preserved v2 uses a
pristine retained card with the exact historical hash, verifies fixture/external
save and stable-installation preservation, and writes no gameplay/input state.
Both runner identities and all 43 earlier checkpoint files remain preserved.
No broader PS/MSL equivalence, throughput, input-enabled search or completed
match startup is claimed by that checkpoint; its landing mode still rejects tick 85.

```sh
.venv/bin/python research/target-test/native/test_platform_numeric.py --asset-root research/target-test/local/extracted/files --report build/native-skeleton/platform-numeric-validation.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_platform_numeric.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/platform-numeric-validation.json
```

## Earlier integrated floor contact, Landing and Wait

[wait-integrated-landing-checkpoint.json](wait-integrated-landing-checkpoint.json)
records two 60-tick runs and 25 malformed-data rejections in optimized and
ASan/UBSan builds. Original floor collision, ground conversion, Landing entry
and its callbacks run; original Landing completion enters Wait. The real
46-node motion graphs contain 210 Landing and 107 Wait1 tracks, ending at
30/180 frames. Wait1's six-frame blend and timer script start naturally;
ticks 55–60 cover blend frames 0–5. No direct Wait call or fabricated floor hit
replaces the landing path. Grounded IK reads real `x58` data and takes its
natural zero-flags branch; active foot solving remains unsupported.

Landing opcode 55 queues effect `0x407`. Original command RNG, deferred flush,
generator emission, particle bytecode and deletion retain shared RNG timing.
Real `EfCoData.dat` generator 60 has four emission passes and a callback-free
44-byte script; texture 11 has no palette flag, and all four AppSRT hook
identities are checked. Texture/render output stays absent. A bounded source
pool setup retains the two original priority-15 procedures, making 129 calls
per full pass including the existing fighter-light scheduling footprint.
SFX 70 preserves its original no-RNG mapping/guard behind a playback sink;
rumble keeps player/state guards and omits feedback output.

Seed `749031168` is an explicit inverse-12-draw fixture, not menu/profile parity.
It matches all 60 captured action, animation, self-velocity and RNG states,
ending at `0x28f780a2`. Position matches through tick 25; tick 26 X is
`41c3308a` versus guest `41c33088`. The report retains every mismatch plus the
first carry's previous/current matrices, vertices and difference vector.
Source FMA remap and experimental PS-order matrix operations did not resolve
that X difference and were not retained. The moving-platform checkpoint above supersedes that recorded
position limit. Input-enabled search remains pending. Intro completion, OnStart, Go, input
enable and timer activation are later work; this probe rejects tick 85.

```sh
.venv/bin/python research/target-test/native/test_integrated_landing.py --asset-root research/target-test/local/extracted/files --report build/native-skeleton/integrated-landing-validation.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_integrated_landing.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/integrated-landing-validation.json
```

## Earlier integrated neutral ticks and startup timing

[wait-integrated-neutral-checkpoint.json](wait-integrated-neutral-checkpoint.json)
records two seeded eight-tick runs, the exact procedure order, live map/target
state and the tick-25 floor boundary. Each complete pass invokes 126 core
procedures plus the existing fighter light object's retained scheduling
footprint. Its output-only callback accounts for the 127th call; stage light
output objects remain omitted.

The first tick leaves Fall action 29/frame 1 at Y `-16.1760025`, with vertical
velocity `-0.109999999`, floor `-1` and original scene counters `[1,0,1]`.
The two gameplay counters match the retained loops; the headless render counter
stays zero. Shared scene readiness/pause masks and guarded counter writes are
retained. The deterministic step adapter declares both input periods due;
host OS queues and alarms remain pending. No additional RNG draw occurs during
the 24 returned ticks.

Typed `IfAll.usd` entries 3/4 retain their actual JObj/AObj/FObj streams and
85/40-frame endpoints. Original status callbacks and completion checks run
alongside gameplay; entry 3's start callback runs naturally on tick 1. DObj,
material and audio playback output stay omitted. This checkpoint does not reach
input enable, Pichu OnStart, Go completion or HUD/timer activation, and makes no
complete match-startup or broader frame-exact claim. Bonus-stat output updates
are omitted; original player position/facing and core gameplay state remain.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/test_integrated_tick.py --asset-root research/target-test/local/extracted/files --report build/native-skeleton/integrated-neutral-validation.json
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_integrated_tick.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/integrated-neutral-validation.json
```

Optimized and ASan/UBSan checks pass, including 17 malformed timing-graph cases
and the existing integrated-startup, course, fighter, neutral and transition
regressions. Historical checkpoints remain unchanged. The latest evidence
contains source, supporting-header and nine asset hashes and exact commands.

## Integrated stage, Item and fighter startup

[wait-integrated-startup-checkpoint.json](wait-integrated-startup-checkpoint.json)
records the retained gameplay order from `fn_8016E730`: original stage asset/reset
helpers, Item startup, stage OnInit and all ten Mato constructors, six-slot
player/fighter creation, then original Pichu OnLoad. The host driver invokes
those source bodies; the whole scene presentation body has not run. The unified
path uses original `mpLibLoad` allocations and a real collision refresh procedure,
with no duplicate manual stage preload or rule reset.

Typed `GroundParam`/`StageParam` retain the source camera offsets and blast bounds.
The full 118-entry character Article pointer array preserves real initial NULL
Pichu slots and subsequent OnLoad registrations. The reached RandomPokemon
Article/state array/model/hurt capsule are typed for the original ALDYakuAll
state-1 script assignment; that script and other guarded Article graphs remain
unexecuted.

Original trophy metadata/flag/selection helpers run on real `TyDatai.usd` with an
explicit cold runtime Toy BSS and no-profile save fixture. Selection naturally
returns `-1` with no RNG draw. Source profile/category writes still execute.
Original `PdPm.dat` player-common loading also runs. Source public roots,
sentinels, scalar sizes and relocation identities are validated.

Seed 1 takes ten target-facing draws through `3750785579`, then the two original
CPU draws `373929026` and `1844513277`. A diagnostic observer records seeds after
original RNG writes. The input period preserves source float operations and the
original `lb_80019880` store: 675000 ticks under a declared 162 MHz GameCube bus
clock. Active OS queue/alarm sampling remains pending.

Fog/background, stage light output objects/procedures, material shadow rendering and
particle/quake/toy output graphs are narrowly omitted after source review. Trophy
selection is retained because it can affect RNG. A nonempty trophy display graph
fails explicitly. Camera subject ownership remains valid through the existing
bounded pool adapter. No startup input-enable callback, scheduler tick, target
damage/destruction or result processing has run.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/test_integrated.py --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-integrated-startup-checkpoint.json
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_integrated.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/integrated-startup-validation.json
```

Optimized and ASan/UBSan checks pass: two seed cases and 17 malformed startup
cases, plus course, fighter, neutral and transition regressions in both builds.
The checkpoint records 198 current source hashes, compiler-derived supporting
header hashes and eight asset hashes. All 40 prior checkpoints are preserved.

Earlier [target-constructor evidence](wait-target-constructor-checkpoint.json)
and [initial Fall evidence](wait-startup-fall-checkpoint.json) retain their separate
pre-init boundaries. This integrated checkpoint preserves both and closes their
stage/item/fighter ownership gap.

## Earlier Wait checkpoints

The [Wait callback](wait-checkpoint.json) and
[Wait motion](wait-motion-checkpoint.json) records preserve the earlier callback
boundary, then original random selection and real Wait2/3 motion binding. The
motion-only path explicitly omits command execution. Seed 1 chooses Wait1 at
sample 181 and stops at its unsupported six-frame blend; seeds 600018 and
100003 select Wait2 and Wait3. At the motion checkpoint, the transition probe
stopped at `ftCommon_8007ECD4`. The current transition probe proceeds further.

## Wait transition and command checkpoint

The transition probe now runs the original player check, ground bookkeeping,
color reset, attack and stale-move counters, and Wait action-table lookup.
Pichu's real Wait command scripts (52/40/40 bytes) and their two relocated
32-byte subroutines are packaged, validated, and converted to typed host
command cells. The original `ftParts_8007482C` interpolation
loader creates a second 46-joint tree from Pichu's converted costume descriptor;
`ftParts_8007462C` maps every part to that tree. The relocated `PlPc.dat`
character part descriptor points to archive offset zero and names part 17.
Real `PlCo.dat` part maps and original joint copy/quaternion routines let the
six-frame Wait1 blend execute through `ftAnim_8006EBE8` and
`ftAnim_8006E9B4`. The original `ftAction_80073240` executes Wait1's first
timer command, `Fighter_ChangeMotionState` returns, and all five Wait callbacks
are installed. One Wait animation callback runs in the existing component
scheduler; fighter physics and collision callbacks are not stepped.

`--command-frames=160` separately replays the original command interpreter
with manual frame values. It follows the relocated subroutine pointers and
timer/return commands, makes 32 bounded texture output calls, and reaches the
script terminator at frame 159. Each original 4-byte command occupies one
8-byte host `CmdUnion` cell, so original `NEXT_CMD` advances one logical word.
Only the verified texture indices 0/1 and frames 0/1/2 use a headless output
sink; it retains the original state bit. Unknown commands and active color
overlays fail explicitly. This command replay is not a gameplay tick.

An active headless player has rumble disabled. Only three observed sound-stop
commands use a bounded headless output sink; original fighter sound
bookkeeping still executes. Empty color overlays follow the original
`ftCo_800C0408` body with a guarded host branch; active overlays fail.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/prepare_wait.py --root research/target-test/local/extracted/files --output build/native-skeleton/pichu-wait-action.bin
.venv/bin/python research/target-test/native/test_wait.py --asset-root research/target-test/local/extracted/files --report build/native-skeleton/wait-action-validation.json
.venv/bin/python research/target-test/native/test_transition.py --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-validation.json
build/native-skeleton/wait-transition-probe build/native-skeleton/pichu-wait-action.bin 1 --transition-probe --command-frames=160
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_wait.py --executable build/native-skeleton-sanitize/skeleton --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/wait-action-validation.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-validation.json
```

Optimized and sanitized transition and command replay probes pass; Wait
selection tests pass 3/3 each. See
[wait-command-checkpoint.json](wait-command-checkpoint.json) for checkpoint hashes
and results and [wait-blend-checkpoint.json](wait-blend-checkpoint.json) for the
earlier boundary.

## Earlier scheduled neutral frame boundary

`--transition-probe --neutral-probe` registers original fighter procedures at
animation/input/update/map priorities 1/3/4/6 and links the original Wait
input, physics and collision callbacks. The animation procedure returns after
running Wait animation, typed commands, grounded player nudge and bookkeeping.
Input polling reads a zeroed neutral pad, Target Test route state, and real
`PlCo.dat` magnify, nudge, input and activity fields. The first unsupported
service is `ftCo_Jump_GetInput` while sampling jump counters in
`Fighter_procInput`. Wait IASA, physics, collision and a complete gameplay tick
have not executed. Real spawn/course initialization is still required before
ground collision can run. Controller rumble, presentation audio and texture
output remain narrow headless sinks; gameplay-changing bookkeeping stays active.

Both builds reached that explicit boundary with exit code 2. The
[earlier neutral checkpoint](wait-neutral-checkpoint.json) preserves its
package hash, source hashes, field provenance and command.

## Earlier Wait input and physics boundary

That probe loaded real Pichu `PlCo.dat` tap-jump, smash, turn, walk,
squat and escape thresholds and binds the original Pichu Special callbacks.
Original `Fighter_procInput`, including every neutral Wait IASA check,
returned. `Fighter_procUpdate` entered Wait physics and stopped at
`mpColl_8004CA6C` with no initialized collision floor. The
[input and physics checkpoint](wait-input-physics-checkpoint.json) records
that earlier executable boundary and its source hashes.

## Earlier Pichu stage boundary

That package verified `GrTPc.dat` map object 0's semantic spawn slot 0
and converts its world position `(24.591602, -16.066002, 0)`, camera/death
joint positions, 88 collision vertices, 87 lines and 12 joints into typed host
data. Its source SHA-256 is
`28e5f51396feca0d19e06f4628cc1a1bea85fbf3c9279c0848b33fcefc40ea82`.
Stage camera and blast fields follow the original `Ground_801C39C0` and
`Ground_801C3BB4` equations; original `Stage_GetBlastZone*Offset`,
`Stage_CalcUnkCamY` and `ftCo_800D3158` run during the neutral frame.

That component set fighter position to the verified spawn and executed the
original `mpColl_80041EE4` initializer used by `ft_80081B38`. This makes the
initial floor index `-1` and flags `0`, so original `mpColl_8004CA6C` returns
friction `1` before any floor is bound. Full `ft_80081B38` fighter spawn and
ECB source setup have not run. Original Wait physics, ground speed, wind,
blast checks and `Fighter_procUpdate` complete. `Fighter_procMap` enters Wait
collision and stopped explicitly at `mpColl_8004B4B0`; runtime map joint binding,
transformed collision vertices and ECB loading are still required. No floor
line or ground success is assumed, and a full neutral tick has not completed.
The host gate used by original `mpGetSpeed` accepts its initial `-1` floor
case and rejects any bound floor until runtime collision lines are installed.

The [stage boundary checkpoint](wait-stage-boundary-checkpoint.json) records
asset and source hashes, exact spawn and stage values, and results.

## Earlier moving stage collision boundary

That package also carried map object 2's 21 joint descriptors, 18
animation tracks, ten GrTPc collision joint bindings, and all five global
collision line ranges. The headless probe loads and evaluates that model at
frame zero, built the 88 runtime vertices, 87 enabled lines, and 12 runtime
joints, then calls original `mpLib_800552B0` for each moving binding. Its
frame-zero vertex and bound transforms followed `mpLib_80055E9C`; that
checkpoint had not run the original island and dynamics work. Original
`ft_80081B38` initialized the fighter ECB, and Wait collision executed `mpColl_8004B4B0`,
including `mpColl_LoadECB_JObj`. The next explicit stop is
`mpColl_80043754`, before collision stepping and course island checks. No
floor hit or full neutral tick is claimed.

The [collision runtime
checkpoint](wait-collision-runtime-checkpoint.json) records asset and source
hashes, exact commands, results, and the remaining subsystem limit.

## Original island and first collision sweep

The current component uses original `mpIsland_8005A728` to build course
segments and original `mpLib_80055E9C` plus `mpLib_80057424` to refresh all ten
moving collision joints at animation frame zero. Original Wait collision then
steps the ECB through left wall, right wall, ceiling and floor queries and
completes `mpCollEnd`. With this component's manually grounded Wait at the
asset-backed spawn, the floor remains unbound (`index = -1`), so original
`ft_80084280` reaches `ftCo_Fall_Enter`. A typed host boundary verifies the
unbound floor and stops there. This does not establish the game's initial
Target Test action: full player and scene spawn has not run. The Fall state and
its motion package are the next gameplay dependency; no full neutral tick has
completed.
The island source has one host ABI adjustment: its three fixed 0x2C segment
allocations use `sizeof(mp_UnkStruct0)` because native pointers enlarge that
structure. ASan found the fixed allocation overwrote its 64-bit instance.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/test_neutral.py --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-island-collision-checkpoint.json
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/island-collision-validation.json
```

The [island collision checkpoint](wait-island-collision-checkpoint.json)
records commands, asset and source hashes, observed branch and limits.

## Fighter pose checkpoint

The current Pichu executable reads `PlPc.dat` character attributes and selected
`PlCo.dat` common values alongside the default costume and Wait1. It installs the
full `ftCo_DatAttrs` scalar block, sets ground Wait/Wait1 identifiers, and runs the
original `ftPartSetRotY`, `ftCommon_GetModelScale`, and
`Fighter_UpdateModelScale` implementations on the loaded joint tree. With the
default player scale of 1 and right facing, the model scale is 0.5 and starting
shield health is 60. `--face-left` selects the opposite facing. This is an idle
**pose**, not an executed action-state transition or neutral gameplay tick.

From the repository root:

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/prepare_fighter.py --root research/target-test/local/extracted/files --output build/native-skeleton/pichu-fighter.bin
build/native-skeleton/skeleton build/native-skeleton/pichu-fighter.bin 181
build/native-skeleton/skeleton build/native-skeleton/pichu-fighter.bin 181 --face-left
.venv/bin/python research/target-test/native/test_fighter.py --asset-root research/target-test/local/extracted/files --report build/native-skeleton/fighter-validation.json
```

The optimized and sanitized builds pass three fighter tests each. The 181-sample
right/left digests are `262c869fb1c0a845` and `22402ac6e788f400`; all 8,326
matrices are produced in either facing and engine object counters return to zero.
The tests check the root matrix's facing and scale effect, reject malformed fighter
attributes, and repeat the real asset run in a fresh process. See
[fighter-checkpoint.json](fighter-checkpoint.json) for source/asset hashes and
reproduction results. Sanitizer commands follow the skeleton section below.

The host package converts the original character attribute words to 64-bit-host
storage and carries only common shield health, stick deadzone, and Flat Zone scale
fields needed to define this boundary. Player scale is fixed at 1, the fighter is
grounded at the origin, and Flat Zone is not loaded. Wait callbacks, action tables,
spawn/player state, course collision, input, targets and snapshot/restore are
unsupported. Dolphin has not verified these model-space matrices.

## Earlier skeleton checkpoint

The current Linux x86-64 component loads Pichu's default costume skeleton, binds
Wait1 through the original fighter animation routine, and advances AObj/FObj
animation and JObj matrices through the original GObj scheduler. These are
**costume-space transforms**: fighter scale, facing, position and gameplay
initialization are still pending. See the [bounded plan](../native-plan.md).

## Run the skeleton

From the repository root, with GCC and the project virtual environment:

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/prepare_skeleton.py --root research/target-test/local/extracted/files --output build/native-skeleton/pichu-wait1.bin
build/native-skeleton/skeleton build/native-skeleton/pichu-wait1.bin 181
.venv/bin/python research/target-test/native/test_skeleton.py --asset-root research/target-test/local/extracted/files --reference-joints research/target-test/local/reference-projection-v2/joint-bindings-01.json --report build/native-skeleton/validation.json
```

`--trace` on the executable emits each joint's 3x4 matrix as exact float bits.
Sampling starts at animation frame zero. Python uses only the standard library.
Omit both asset/reference options to run synthetic tests without local game data;
omit just `--reference-joints` if the existing Dolphin projection is unavailable.

For address/undefined-behavior/leak checks:

```sh
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_skeleton.py --executable build/native-skeleton-sanitize/skeleton --asset-root research/target-test/local/extracted/files --reference-joints research/target-test/local/reference-projection-v2/joint-bindings-01.json --report build/native-skeleton-sanitize/validation.json
.venv/bin/python research/target-test/native/test_fighter.py --executable build/native-skeleton-sanitize/skeleton --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/fighter-validation.json
.venv/bin/python research/target-test/native/test_wait.py --executable build/native-skeleton-sanitize/skeleton --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/wait-validation.json
```

LeakSanitizer needs execution outside a ptrace-based sandbox. Build outputs,
converted assets and detailed compile/link reports stay in ignored `build/`.

## What this establishes

Pichu's 46 joints and 107 tracks run for 181 samples, yielding 8,326 matrices.
Fresh process repeats and optimized/sanitized traces agree; engine allocation
counters return to zero. Six tests pass in each build, covering hierarchy updates,
rotation/nonuniform scaling, per-joint track binding and 14 rejected packages.
Loaded links match all 97 existing original-DOL topology snapshots. Those snapshots
contain no matrix oracle: **Dolphin matrix parity remains unverified**. Source/asset
identities and results are in [skeleton-checkpoint.json](skeleton-checkpoint.json).

The converter builds typed 64-bit descriptors from `PlPcNr.dat`, verifies Pichu's
part count and absence of reserved parts in `PlCo.dat`, and preserves original
compressed animation bytes. It carries 39 inverse-bind matrices and deliberately
omits display references. IK, constraints, shared joint instances, quaternion
joints and nonordinary animation channels are rejected. This is one asset path,
not a general DAT loader.

Original JObj/AObj loading and `ftAnim_8006F4C8` execute on the host. A zeroed Fighter
struct supplies only the verified parts binding context; it is not an initialized
fighter. Original SDK C math alternatives replace Gekko assembly; translation
matrix construction is the one small host implementation. Host floating-point
math is not claimed bit-identical to Gekko paired-single arithmetic. Build-time
function selection retains original bodies/source locations; the parts helper is
selected separately to avoid retaining unrelated rendering vtables under ASan.

The host layer owns backing allocations and bootstraps bare scheduler objects.
Render/constraint services accept only null objects; non-null calls and drawing
fail explicitly. Existing `MELEE_NATIVE` host types and defined-arithmetic decoder
fixes remain isolated from the non-native source paths. No GameCube rebuild or
throughput measurement was performed for this checkpoint.

## Earlier scalar checkpoint

The standalone scalar component still runs Pichu and Falcon Wait1:

```sh
.venv/bin/python research/target-test/native/build.py
.venv/bin/python research/target-test/native/prepare_assets.py --root research/target-test/local/extracted/files --fighter pichu --output build/native-target-test/pichu-wait1.bin
build/native-target-test/animation build/native-target-test/pichu-wait1.bin 181
.venv/bin/python research/target-test/native/test_native.py --asset-root research/target-test/local/extracted/files --report build/native-target-test/validation.json
.venv/bin/python research/target-test/native/build.py --sanitize --out build/native-target-test-sanitize
.venv/bin/python research/target-test/native/test_native.py --executable build/native-target-test-sanitize/animation --asset-root research/target-test/local/extracted/files --report build/native-target-test-sanitize/validation.json
```

All nine scalar tests still pass in both builds after sharing the package reader
and scheduler bootstrap. Pichu's 19,367 updates and Falcon's 7,564 retain their
original digests. [checkpoint.json](checkpoint.json) preserves that first
checkpoint's historical source hashes; current hashes are in the skeleton record.
The scalar executable emits callbacks only and does not implement AObj looping.

## Target Test scene startup checkpoint

`scene-start-probe` enters the original six-slot Target Test player setup with
Pichu in slot 0. The source-backed host setup copies the gameplay rule values
from `gm_801B6428`, including external stage ID `0x31`; the game's internal
Pichu stage kind is `0x38`. Original `fn_8016DCC0`, `Player_InitAllPlayers`,
all six `fn_8016D8AC` calls, and `Player_80036DA4` execute. Original
`Fighter_800679B0` executes a typed host adaptation of `ft_800852B0`.
It resets all 33 original zero-initialized costume arrays, `gFtDataList`,
the two count-table data pointers, and the six fighter init records. Counts and
storage sizes come from original definitions; compile-time and runtime checks
guard the table layout and reset result. This adaptation replaces the original
GameCube 32-bit adjacent-array pointer arithmetic with named typed arrays.
Original `Fighter_LoadCommonData` now reads the real `PlCo.dat`
`ftLoadCommonData` table. The host converts its 23 relocated slots to 64-bit
pointers, fully decodes slot 0's 0x818-byte `ftCommonData` (including byte-order
safe colors), and retains asset-backed opaque bytes for slots 1–22. No consumer
of those opaque structures runs in this checkpoint. Original `ft_8008549C`
clears the fighter data counters. First-init lighting keeps the original GObj
classifier, plink, and proc priority; its render callback and two material-only
initializers are omitted at the host boundary. The scene now loads a live
two-node spawn JObj from GrTPc.dat's `map_head` semantic pair (traversal 6,
slot 0) and binds `stage_info.x280[0]`. This source-backed pre-init binding
stands in for `Ground_801C34AC`; full Stage initialization has not run.
Original `Stage_80224E64`, `Ground_801C2D24`, and `lb_8000B1CC` resolve
world spawn `(24.5916023, -16.0660019, 0)`. Original `Player_80032768`
copies it into both player poses. `Fighter_Create` now runs original
`ftData_8008572C`, which requests the real `PlPc.dat` / `ftDataPichu` archive
through a bounded 64-bit host loader. The package carries the full 232,960-byte
archive body, the public root at `0x9600`, and all 24 root pointer slots with
relocation checks. The loader writes the typed root through
`gFtDataList[Pichu]`. It converts the attribute, pickup offset, and Vec2
records for their next consumer; other pointers retain their real archive
targets and are not dereferenced in this probe. Original
`Fighter_UnkInitLoad_80068914` now runs its original player getters against
the six-slot scene state. The original `ftCo_800D0FA0` body copies the typed
PlPc attributes, pickup offsets, and Vec2 into the fighter; host assertions
compare those copies and getter results with their source records. Original
initialization then stores the full common and Pichu character action table
initializers copied from source. The Pichu kind mapping is checked against
`ftdata.c`; no action callback runs in this probe. Original
`Fighter_UnkInitLoad_80068914` completes its remaining writes and input timer
reset. `ftData.xC` and `.x10` retain real PlPc addresses as opaque pointers;
their records are not read. A narrow host sink validates Pichu's source effect
bank index 7 and omits particle data loading, which has no gameplay, timing,
scheduler, or RNG writes. Original `ftData_80085820` now loads costume 0 from
the real 165,824-byte `PlPcNr.dat` archive. Its two requested public outputs
are the typed 46-joint `PlyPichu5K_Share_joint` tree and a 46-node,
source-checked `PlyPichu5K_Share_matanim_joint` topology. The original costume joint,
material animation, and archive storage receives those outputs. Original
`HSD_JObjLoadJoint` builds 46 runtime JObjs; host checks compare their flags,
rotation, scale, translation, and topology with source descriptors. The
default PObj class setters are omitted only for the absent DObj display trees.
Original `ftParts_80073758` now runs `hsdChangeClass` on the root and installs
the original ftJObj `make_pmtx` method. Original `HSD_GObjObject_80390A70`
attaches that root to the fighter GObj. The host checks the class identity,
method pointer, and a source-backed translated joint matrix (joint 2, y
4.5995779). For a bounded method check, it temporarily sets fighter z scale
to 1, calls `make_pmtx`, and restores the prior value. The fresh host
allocation has z scale 0 before `Fighter_80068E64` runs; that original call now
sets it to 1 for Target Test. The nondefault z-scale method branch remains
unchecked. The ordinary
base position-matrix branch uses the source `MTXConcat`; billboard matrices
fail explicitly. The GObj JObj kind uses source registration order 2 in this
pre-init scene. Original `ftData_80085B10` now makes two distinct 0x8000-byte
fighter allocations, stores Pichu's source count of 320, and calls original
`ftData_80085A14`. The host converts all 320 real PlPc motion rows to native
pointer width and supplies the full 1,045,312-byte `PlPcAJ.dat` through the
source-selected `lbFile_800168A0` request. All 267 nonzero figatree lengths
and offsets are checked against that archive before original pointer repair;
their `x14` fields then equal archive base plus source offset. The 53
zero-length rows keep null `x14`. The raw archive remains available for later
animation consumers; only the Wait segments have been typed by the existing
component decoder. Original `ftParts_80074E58` now uses Pichu's real PlCo
slot-4 table and its 46-joint/54-part maps. It allocates 140 native
`FighterBone` records and 124 native DObj pointers, then the original
`ftParts_GetBoneIndex` marks gameplay bone flags. Host checks compare all 46
initialized flag records and reject missing required map entries; TransN2 and
literal part `0x35` refer to the same source entry, joint 45. These map
indices fall inside the loaded 46-joint costume tree. PlCo slot 5 has a
nonrelocated null Pichu row, so original `ftParts_8007506C` skips no joints.
Original `ftParts_SetupParts` and `ftParts_80074194` now bind all 46 live
JObjs. Host checks compare every joint pointer, source ID, depth, and final
flag record. The raw PlPcNr root has one relocated DObj descriptor at
`0x8b4c`; the typed tree deliberately omits display refs, so DObj count zero
describes this bounded host model only. A nonnull material branch in the
source-extracted helper fails explicitly. Source reads of DObj list data in
fighter code are Yoshi/Kirby cases; `flags2_b6` feeds ftmetal, and no fighter
read of DObj list count was found. The source-extracted original
`ftAnim_80070308` now runs with the typed material animation topology. Its
JObj animation input is null, so all 46 joint AObjs remain absent and SRT
does not change. The texture initializer preserves Pichu's count 2 and
costume-0 indices 2/4, while omitting DObj TObj enumeration and rate writes
for the absent typed display tree. Original `ftCo_800C884C` allocates 32
native DObj pointer slots. Its metal helper registers 46 HSD_ID aliases from
the real PlPc metal joint tree to live costume parts. The source metal tree
has one root DObj reference, omitted with the display-only second loop;
`x203C.count` stays zero. The source second loop loads DObjs and MObjs and
sets display flags; Pichu gameplay code has no read of `x203C` or
`flags2_b5`, while Kirby display code reads `x203C`. Neither initializer
changes gameplay RNG or scheduler order. Original `Fighter_80068E64` then
sets z scale to 1. The real PlPc x8 visibility table is now converted into
four costume rows with four model records each, including null slots and
shared lookup identity. Original `ftParts_800749CC`, `ftParts_8007487C`,
and `ftParts_80074ACC` run. The narrow DObj flag sink validates source
lookup groups and indices, then preserves each `cleared` state transition;
the typed display lists remain empty. Host checks confirm model count 4,
costume-0 lookup selection, four `prev`/`idx` values of -1, dirty flag clear,
and `cleared` bits false/false/false/true/true. PlPc `ftDataPichu.x2C` is a
relocated pointer to a 20-byte, all-zero `ftDynamics` record at `0x26c0`;
its nested pointer slots are nonrelocated nulls. The typed host record keeps
that source value. Original `ftCo_8009CF84` executes the natural zero-loop
branch, setting `dynamics_num=0`; its dynamic-bone helpers do not run.
Checks confirm that all 46 live part flags and joint transforms stay intact.
The following local LObj creation stores only `x588` for lighting and
teardown, so a narrow output sink leaves that pointer null. The scene link
previously supplied a zero-filled `ftData_OnLoad` table and silently skipped
Pichu's nonnull callback. A source-checked Pichu slot now executes original
`ftPc_Init_OnLoad` and original `ftPk_Init_OnLoadForPichu`. The full 0xf8-byte
PlPc extended attribute record at `0x35b8` is converted to native scalar
words; original `PUSH_ATTRS` copies it into the fighter's allocated backup
and redirects `dat_attrs`. The callback sets walljump and makes three
original `it_8026B3F8` registrations. The PlPc article pointers at `0x955c`,
`0x95a4`, and `0x95dc` retain archive identity; source kinds are 82, 91,
and 92. A bounded 50-slot native registry preserves these writes; the three
source `ItCo.usd` slots are initially null. Other item initialization is
still pending. Pichu's
source-nonnull OnDeath slot also traps; its OnAbsorb and user-removal slots
are source null. The next explicit stop is `ftData_80085E50`, the general
motion lookup for Fighter_Create. No initial action
or floor state is established. The retained R21 first sample
has the same x and a y value about 0.11 lower after its first Fall step; that
later sample is not spawn.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-pichu-onload-checkpoint.json
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/pichu-onload-validation.json
.venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/neutral-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/neutral-regression.json
.venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-regression.json
```

Both focused runs stop at `ftData_80085E50` with exit code 2; the test
rejects corrupt GrTPc spawn JObj, PlCo pointer, PlPc pointer, invalid PlPc
ground friction, corrupt PlPcNr joint translation or display reference, a
PlPc figatree offset outside AJ, an unmapped required Pichu bone, and damaged
material/metal trees, a damaged PlPc visibility pointer, and a changed
Pichu dynamics record, extended article kind, and article pointer. It also
verifies the poisoned fighter-table reset. Optimized and ASan/UBSan neutral
and transition regressions pass.
Source, asset, and package hashes are in
[wait-pichu-onload-checkpoint.json](wait-pichu-onload-checkpoint.json). Earlier
[dynamics](wait-dynamics-checkpoint.json),
[visibility](wait-visibility-checkpoint.json),
[animation/metal](wait-animation-metal-checkpoint.json),
[part tree](wait-part-tree-checkpoint.json),
[parts](wait-parts-checkpoint.json),
[motion archive](wait-motion-archive-checkpoint.json),
[ftJObj](wait-ftjobj-checkpoint.json),
[costume](wait-costume-checkpoint.json),
[action-table](wait-action-table-checkpoint.json),
[fighter attributes](wait-fighter-attrs-checkpoint.json),
[fighter load](wait-fighter-load-checkpoint.json),
[spawn](wait-spawn-checkpoint.json),
[PlCo](wait-plco-checkpoint.json),
[fighter-table](wait-fighter-table-checkpoint.json) and
[scene-start](wait-scene-start-checkpoint.json) checkpoints remain preserved.
The separate `Fighter_Create` link diagnostic still has unresolved symbols;
it does not describe the executed startup path. Full scene and fighter link
diagnostics are in
`build/native-skeleton/build-report.json`. This paragraph records the earlier
OnLoad boundary; the current motion checkpoint follows. Target results and
snapshot/restore remain pending.

## Pichu startup motion lookup checkpoint

Original `Fighter_Create_Inline2` now calls original `ftData_80085E50` for
motion IDs 35, 7, 8, 9, and 37. Original `ftData_80086060` takes Pichu's
source null-owner branch; `ftData_80085E50` copies each real PlPcAJ segment
into the fighter's 0x8000-byte allocation, and original
`lbAnim_8001E8F8` stores durations 30, 30, 30, 30, and 7. The host adapts
64-bit motion-row layout and parses source-backed FigaTree headers; the full
node/track graphs remain raw and are not yet executable as general animation.
That checkpoint stopped at `ftColl_8007B320`, before Pichu hurtbox records
and joint binding were typed. `Fighter_Create` remains incomplete; the scene
probe has not established the initial action or floor state.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-startup-motion-checkpoint.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/startup-motion-validation.json
.venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/neutral-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/neutral-regression.json
.venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-regression.json
```

All six focused tests pass in optimized and ASan/UBSan builds. The scene
test rejects a damaged FigaTree frame header and stops at `ftColl_8007B320`
with exit code 2. Exact segment identities, source/asset hashes, and scope
limits are in [wait-startup-motion-checkpoint.json](wait-startup-motion-checkpoint.json).

## Pichu startup hurtbox checkpoint

PlPc `ftDataPichu.x30` points to a 14-record hurtbox descriptor. The host
converts all 40-byte records, checks finite offsets and positive scales, and
checks each bone ID against the 46 live costume JObjs. These IDs index the
joint traversal stored in `fp->parts`; the PlCo semantic part map is separate.
Original `ftColl_8007B320` now runs and installs all 14 enabled capsules,
including their joint pointers, offsets, scale, height, and grab flags. The
source zero-dynamics record leaves `fp->x166C` at zero. A damaged bone ID is
rejected. That checkpoint stopped at `Camera_80029020`, before its subject
pool was initialized. No initial action or floor state is claimed.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-startup-hurtbox-checkpoint.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/startup-hurtbox-validation.json
.venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/neutral-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/neutral-regression.json
.venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-regression.json
```

The optimized and ASan/UBSan scene, neutral, and transition checks pass.
Source/asset hashes, all 14 source records, and the exact stop are in
[wait-startup-hurtbox-checkpoint.json](wait-startup-hurtbox-checkpoint.json).

## Pichu startup camera subject checkpoint

The gmvs Target Test route calls `Camera_Init(70)` before fighter creation.
The scene host prepares its source-layout free list of 70 typed `CmSubject`
records, then original `Camera_80029020`, `Camera_80029044`, and
`Camera_80028F5C` allocate and initialize the first subject. Checks cover
its active/free-list links, state, positions, timer, and extents. A narrow
`lbShadow_8000ED54` output sink checks that `Fighter_Create` stored this
subject in `fp->x890_cameraBox`, preserves the source fighter shadow flags,
and leaves the rendering handle null. The rest of `Camera_Init` and camera
render/update work have not run. The scene advances through original fighter
procedure registrations into `Fighter_Spawn`; that checkpoint stopped at
`Player_LoadPlayerCoords`, before reading player pose and transformed index.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-startup-camera-checkpoint.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/startup-camera-validation.json
.venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/neutral-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/neutral-regression.json
.venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-regression.json
```

All six focused checks pass in optimized and ASan/UBSan builds. The scene
test also rejects a 69-subject pool. Exact source hashes and limits are in
[wait-startup-camera-checkpoint.json](wait-startup-camera-checkpoint.json).

## Original Pichu spawn reset checkpoint

Original `Player_LoadPlayerCoords` reads the scene-created pose at transformed
index 0; original setup retains indices 0/1 and stores the GrTPc spawn in both
poses. Original six-slot facing setup yields +1 for the sole active player.
Original `ftCommon_800804EC` uses the initialized `x40=0` offset, so the full
original `Fighter_UnkInitReset_80067C98` writes current and previous position
`(24.5916023, -16.0660019, 0)`. Original damage, shield, timer, and other reset
writes are checked against player/common data. That checkpoint stopped at
`ftCo_800D105C`, before its attribute scaling and modifiers ran.
An injected pose index 4 fails before the original getter accesses its array.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-startup-reset-checkpoint.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/startup-reset-validation.json
.venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/neutral-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/neutral-regression.json
.venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-regression.json
```

Optimized and ASan/UBSan scene, neutral, and transition tests pass. Source and
asset hashes, spawn writes, and support limits are in
[wait-startup-reset-checkpoint.json](wait-startup-reset-checkpoint.json).

## Pichu spawn attribute checkpoint

Original `ftCo_800D105C` now runs with the source scene's scale 1, no held
modifier item, no metal/gravity modifier, and null auxiliary attributes.
The source-checked Pichu `ftKindCalcIndiviParamTable` row is nonnull and
dispatches original `ftPc_Init_LoadSpecialAttrs` / `ftPk_Init_LoadSpecialAttrs`.
Checks cover the full common, pickup, Vec2, and 0xf8-byte special attribute
copies. An isolated scale-2 callback test checks that only the six height
floats scale; the scene fighter remains unchanged. Other main modifier
branches stop explicitly before using their unsupported data.

Original bury, velocity, attack-ID, and damage-state reset bodies also run.
The original audio reset body retains its state writes while narrow guards
omit 14 channel outputs and two zero-handle releases. At this checkpoint, the scene stopped
at a scene-only wrapper before `ft_80081B38` read raw PlPc x44 data. The
following ECB checkpoint advances that scene path.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-startup-attrs-checkpoint.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/startup-attrs-validation.json
.venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/neutral-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/neutral-regression.json
.venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-regression.json
```

Optimized and ASan/UBSan scene, neutral, and transition checks pass, including
rejection of a NaN height attribute. Source/asset hashes and exact limits are
in [wait-startup-attrs-checkpoint.json](wait-startup-attrs-checkpoint.json).

## Pichu spawn ECB and floor-search checkpoint

PlPc x44 is converted from its relocated 28-byte record at `0x7268`: six
traversal bones `[20,25,9,39,33,4]`, ECB offset 0, and ledge extents `[9,6,6]`.
Original `ft_80081B38` binds the six live JObjs, weight and extents; checks cover
the default ECB and copies, source pointers, collision flags and skip IDs.
Original `ft_80081938` also writes the damage rectangle.

Original `ft_80082A68` / `mpColl_800471F8` load the JObj ECB and run the original
substeps and air wall/ceiling/floor queries against the prepared real GrTPc
geometry. The actual search returns false, floor index `-1`, and no environment
flags. Original `ftCommon_8007D5D4` sets airborne state, one used jump and a
10-frame locked ECB; the fighter remains at `(24.5916023,-16.0660019,0)`.
This uses the existing typed stage pre-init and frame-0 map animation/matrices;
full `Stage_Init` has not run. Unexercised collision branches still trap.

At this checkpoint, the next checked boundary was `ftCamera_80076064`, before untyped
PlPc x3C camera extents and stage fixed zoom are read. The allocated x890
subject remains valid. Initial action selection and a full scene tick remain
pending; this result does not establish initial Fall animation/physics.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-startup-ecb-checkpoint.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/startup-ecb-validation.json
.venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/neutral-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/neutral-regression.json
.venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-regression.json
```

Both builds and all six checks pass. Bone 46, NaN and negative ledge extents
are rejected. Exact source/asset hashes and limits are recorded in
[wait-startup-ecb-checkpoint.json](wait-startup-ecb-checkpoint.json); earlier
checkpoint files are preserved.

## Pichu spawn transformation and reset checkpoint

`ftCamera_80076064` only writes camera subject fields; it has no fighter,
allocation, scheduling or RNG writes, and GrTPc/Pikachu/Young Link Target Test
stage sources do not consume camera subjects. A GrTPc-only output sink retains
the valid active x890 pointer without typing unused camera extents or zoom.

Original transformation/model-scale bodies run in `Fighter_Spawn`. Natural
Z scale 1 leaves x44 unchanged; original scale calculation sets the live root
SRT to scale `[0.5,0.5,0.5]`, and the resulting matrix is checked at the real
spawn position. Non-default
Z scale remains unsupported. Original color/modifier resets run, disable four
hitboxes and enable all 14 real hurtboxes. The source-checked Pichu OnDeath
callback executes four original visibility bookkeeping writes, leaving previous
indices `[0,-1,-1,-1]` and the pending visibility flag.

Original CPU setup also runs for the human player: its auxiliary floor ray uses
real geometry, and both source `HSD_Randf` draws remain. A bounded emitted-state
record captures the ray separately from fighter floor state and records exact
seed progression `1 -> 2745024 -> 3357800067`. The CPU ray hits line 3 at
y=-45.7688751; fighter floor remains `-1`. Original empty effects-queue clear
then runs. The next checked
boundary is `ft_8007C17C`, before opaque PlPc x34 bone/scale reads for the thrown
hitbox. Initial action and a complete scene tick remain pending.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-startup-spawn-resets-checkpoint.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/startup-spawn-resets-validation.json
.venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/neutral-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/neutral-regression.json
.venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-regression.json
```

Both builds and all six checks pass, including infinite model-scale rejection.
Exact emitted state, source/asset hashes and limits are recorded in
[wait-startup-spawn-resets-checkpoint.json](wait-startup-spawn-resets-checkpoint.json).
Earlier checkpoints remain preserved.

## Pichu spawn collision and initial Fall request checkpoint

PlPc x34 supplies bone 4/scale 2; x38 supplies two real collision-point records
on bones 16 and 0. Typed scalar conversion preserves their relocated archive
identities. Original `ft_8007C17C`, `lbColl_80008440`, `ft_8007C224` and
`ft_8007C630` run. Assertions compare live joint matrices, transformed
current/previous positions, capsule state, offsets, scales and reset flags.
Original `Fighter_Spawn` then returns.

Original `ftCommon_8007D92C` selects Fall for the observed airborne state.
Its transition writes action 29/submotion 20. Exact source flags `0x40000017`
are converted to host loop/kind bitfields, and original zero-dynamics setup
runs. An explicit wrapper stops at `ftData_80085CD8` before the raw Fall AJ
graph or commands are consumed. Fall callbacks, post-transition air-drift
clamps and move variables have not run. The Fall request matches retained
initialization evidence; this probe has not produced its first gameplay frame.
Existing stage pre-init and output omissions remain bounded as documented above.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-startup-collision-checkpoint.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/startup-collision-validation.json
.venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/neutral-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/neutral-regression.json
.venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-regression.json
```

Both builds and all six checks pass. Bad bones, negative scale/extent and NaN
records are rejected. Exact bytes, asset/source hashes, emitted state and the
intentional boundary are in
[wait-startup-collision-checkpoint.json](wait-startup-collision-checkpoint.json).

## Initial Fall graph and completed creation checkpoint

The real PlPcAJ Fall segment supplies an eight-frame FigaTree with 46 signed
node counts and 113 tracks. Typed conversion preserves every scalar and
relocated stream identity; encoded stream bytes remain unchanged in the
original x59C copy. Original `ftData_80085CD8` takes its cache-miss branch,
copies the segment, calls the bounded typed archive parser/public lookup and
writes x590/x5A4. Other cache/motion branches remain unsupported.

Original animation binding/evaluation runs at frame 0. Every live FObj is
checked against its source track; AObj loop, duration and rate are checked.
An independent check decodes the first three constant source streams and
verifies node 2 translation `[0.609375,7.3583984375,-1.0404052734]`.
The real Fall script is one four-byte END word. Its typed host cell executes
through the original interpreter, clearing the command pointer with timer
`-1` and frame count `0`.

Original Fall transition installs all five action callbacks; its entry tail,
input reset and `Fighter_Create` return. Original `Player_80031AD0` assigns
the entity and player state 2, and six-slot `fn_8016E2BC` returns. The bounded
scene probe exits successfully after those checks. It has not run any action
callback, full `Stage_Init` or a gameplay frame. Final RNG still equals the
two original CPU draws; self velocity remains zero at frame 0.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-startup-fall-checkpoint.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/startup-fall-validation.json
.venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/neutral-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/neutral-regression.json
.venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-regression.json
```

Both builds and all six checks pass. Malformed node graphs, track
bounds/formats/relocations/streams, Fall flags and commands are rejected.
Results and source/asset hashes are recorded in
[wait-startup-fall-checkpoint.json](wait-startup-fall-checkpoint.json).

## Earlier target-stage helpers and first target boundary

The [earlier course checkpoint](wait-course-init-checkpoint.json) ran original
Pichu stage helpers with all three map/animation trees, live semantic joints,
collision bindings and frame-0 tracks. It stopped before the Mato constructor
with zero created/counted targets and one facing draw (`1 -> 2745024`).
Both builds passed its eleven corruption cases and two seed checks. That
record preserves the original boundary, hashes and emitted state.

## Earlier Mato constructors and completed target setup

The [target constructor checkpoint](wait-target-constructor-checkpoint.json)
runs original `Item_80266F70`, `Item_80266FCC` and `it_8026D018` before
Pichu OnInit. Real `ItCo.usd` common fields, its first 48,144 archive bytes
and 1,234 relocation slots are packaged. Shared gmvs rule storage retains
`item_freq=-1`, so the original random-item scheduler branch consumes no RNG.
A narrow signed getter adaptation preserves the original DOL's signed-byte
return (`lbz; extsb; blr` at `0x8016AE80`); its exact words and pinned DOL
hash are recorded in the checkpoint.

The real GrTPc Mato Article supplies typed attributes/bitfields, one model
JObj, one hurt capsule with scale 6.6, a NULL state descriptor and NULL
dynamics. The full original constructor creates ten item GObjs, runs the
original collision floor rays and Mato reset callback, installs state 0
with animation -1 and a NULL command cursor, and registers priorities
0/1/4/5/9/11/12/13/14/16. Original `it_8027B5B0` binds each live semantic
parent; original `Ground_801C4210` writes both count fields to 10. Pichu
OnInit returns. Seed 1 follows ten source facing draws to 3750785579, with
initial facings `[-1,1,-1,1,1,-1,-1,-1,-1,1]`; Mato then sets facing to zero.

One Mato display descriptor is omitted. Original joint, hurtbox and collision
setup stays active; absent DObjs naturally bypass material traversal. The
empty effects queue uses the existing guarded source fast path. Unsupported
item kinds/states/animation graphs fail explicitly. Common non-Mato Article
arrays remain opaque identities; replace the character registry with typed
pointer-array storage before combining Item_Init and Pichu OnLoad writes.
Full Stage_Init, on_start, scheduled target movement/damage/results and a
scene tick have not run. The fighter probe remains separate.

```sh
.venv/bin/python research/target-test/native/build_skeleton.py
.venv/bin/python research/target-test/native/build_skeleton.py --sanitize --out build/native-skeleton-sanitize
.venv/bin/python research/target-test/native/test_course.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report research/target-test/native/wait-target-constructor-checkpoint.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_course.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/target-constructor-validation.json
.venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/scene-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_scene.py --executable build/native-skeleton-sanitize/scene-start-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/scene-regression.json
.venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/neutral-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_neutral.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/neutral-regression.json
.venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton/transition-regression.json
ASAN_OPTIONS=detect_leaks=0 .venv/bin/python research/target-test/native/test_transition.py --executable build/native-skeleton-sanitize/wait-transition-probe --asset-root research/target-test/local/extracted/files --report build/native-skeleton-sanitize/transition-regression.json
```

Both builds and all eight focused checks pass. The course test rejects 27
malformed mapping, animation, item attribute/model/hurt/state and common-data
cases, and checks all ten RNG draws for two seeds. That checkpoint records
178 source/header hashes, asset hashes, commands, state and limits;
prior checkpoints remain preserved.
