# Recordings and reference capture

A recording becomes evidence in five steps: record it in Dolphin, store it with
checked provenance, prepare a capture request, capture its Dolphin reference, and
import a qualified case that native runs compare against. Adding recordings is how
coverage grows, for an existing fighter or a new one. A recording is either played
by a user or generated from a native route
([generated routes](#generated-routes)); both take the same steps from storage on. Run everything from the
repository root in WSL with the repository `.venv`; every output location must be
new, and originals are never modified.

## 1. Record

A recording is a full four-port cold-boot DTM that extends
`local/css-dtm/marth_boot.dtm` with the clock of the chosen character.

- `marth_boot.dtm` was recorded on the project's Dolphin build (1,405 frames, four
  ports): the P1 stick moves the CSS cursor to random select, A selects (frames
  727-728), Start is held on frames 778-795, and the rest is neutral through stage
  load.
- [`experiments/random-css-boot-profiles-qualified-v1.json`](../experiments/random-css-boot-profiles-qualified-v1.json)
  maps each of the 25 random-selectable characters to the DTM clock that makes random
  selection resolve to it. The file marks Mario and Pichu as observed and the rest
  as predicted; every capture verifies the observed fighter and course against its
  request, so each registered fighter's qualified reference also confirms its clock.
  Sheik is Zelda's form, not a separate selection: holding A
  through stage load swaps a human Zelda to Sheik after the stage is chosen
  (`fn_8016D8AC`), so a Sheik run is on Zelda's course. Record Sheik from
  `local/css-dtm/sheik_boot.dtm`, which is `marth_boot.dtm` with the selection
  A held through stage load, with Zelda's clock; storage then records the run
  as Sheik's (`recording.HELD_A_FORMS`).

```sh
.venv/bin/python -B research/target-test/scripts/inject_clock.py research/target-test/local/css-dtm/marth_boot.dtm --character pichu
```

This writes `css_boot_char.dtm` beside the input, changing only the header clock.
Keep original recordings in `local/css-dtm/<character>/` (profile key, e.g. `pichu`, `captain-falcon`).
Play it in Dolphin, make a savestate once the stage starts loading, record the run
from there and export the full movie. The saved DTM keeps the boot prefix.

Record with only the capture runner's Gecko code (`$Boot to Break the Targets`,
`041BFA20 3860000F`) enabled. The boot seed is the tick count early in `main()`
(`gmmain.c`), and Dolphin's code handler runs in emulated time: extra codes start
the game 261 ticks later than the capture does. That changes the random state the
whole run is played with, and near an icon boundary it changes the selected
character (`dr-mario20_20` at clock 1790713926 picked Dr. Mario with the extra
codes and Roy without them). `inject_clock.py` writes, and storage accepts, only
clocks that select one character for every offset in that range; a recording made
with other codes enabled can still desync wherever gameplay depends on random
outcomes.

## 2. Store

```sh
.venv/bin/python -B research/target-test/scripts/recording.py /path/to/pichu-run.dtm --name movement-01
```

The recording is copied to `local/recordings/runs/<character>/<name>/` with a
`provenance.json` (hashes, clock, frame count, prefix length). Storage checks the
game, the four-port layout, the absence of reset/disc events, that the clock selects
exactly one qualified character, and that every port matches a qualified boot
movie through its last menu-button release: `marth_boot.dtm` through the Start
release (frame 796), or `sheik_boot.dtm` through the held A's release (frame 1148). This is provenance checking, not gameplay
validation; the character and course are confirmed by the capture.

## 3. Prepare a capture request

```sh
.venv/bin/python -B research/target-test/native/validate_case.py prepare --provenance research/target-test/local/recordings/runs/pichu/movement-01/provenance.json --expected-time 11.95 --output research/target-test/local/phase3/movement-01
```

Preparation writes `capture-request.json` (schema v2, with the expected setup) and a
lossless decoded `movie.json`, and reports `pending_replay`. Definition and clock
recipes are archived in hash-addressed files so later source edits do not invalidate
the request. `--expected-time` asks for a completion at that displayed time;
`--expect-failure` asks for the failure outcome (the stock lost, no time); and
`--bounded-ticks N` asks for an explicitly bounded reference that asserts no
outcome. `--max-ticks` defaults to 10000, the native ceiling. Prepare requests
under `local/phase3/`: the capture runners take `CaseName` as a directory there.
Qualified cases are imported under `local/phase5/`.

## 4. Capture

New requests use the `dtm-gameplay-v5` runner through the
[stable launcher](../dolphin-launcher.md), the Windows capture backend; a host
without it has no capture path until the Linux backend is qualified
([devbox](../devbox.md#linux-capture-backend)). Save a parameters file such as
`{"CaseName":"movement-01"}` in ignored `local/captures/launch-requests/`, then plan
and run with a fresh trial name:

```sh
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\dolphin-launch.ps1' -Probe dtm-gameplay-v5 -Trial movement-01-reference-01 -ParametersFile movement-01.json -Plan
```

Execute the same command without `-Plan`. Captures are serial and isolated, never
stop another Dolphin session, and verify the observed fighter and course against
the request. v5 records, per tick, the core fields (input, action, animation,
position, velocity, RNG, timers, targets, floor and entity state) plus facing,
ground/air state, ground and animation speed, percent, hitlag frames, jump counts and
the hitlag/fast-fall bits; command variables are captured but not compared.
Older runners (v1-v4) and their requests stay registered for their existing evidence.

## 5. Import and run

Import only after the capture finishes. The importer verifies identities, the actual
setup, complete required observations, the movie-to-input mapping and the requested
outcome and time; a rejection writes `rejection.json` and never a case.

```sh
.venv/bin/python -B research/target-test/native/validate_case.py import-reference --request research/target-test/local/phase3/movement-01/capture-request.json --capture research/target-test/local/captures/movement-01-reference-01/result.json --output research/target-test/local/phase5/movement-01-case
.venv/bin/python -B research/target-test/native/validate_case.py run --case-file research/target-test/local/phase5/movement-01-case/case.json --build-dir build/<iteration>/native-gate --asset-root research/target-test/local/extracted/files --output build/movement-01-native
```

Imported cases are checked against their capture and request on every run, so
hand-edited timelines reject. To make the case a regression, register it as in the
[playbook](fighter-extension.md#2-register-the-fighter); it then joins the gate
through its floor entry.

**Re-capturing with a newer runner:** a runner that adds fields must reproduce every
earlier field bit for bit. `capture_identity.py` compares the two captures, and
`ratchet.py migrate` moves a floor to the new case only then, keeping its floor and
stop.

**Controller-only comparison**, independent of fighter support:

```sh
.venv/bin/python -B research/target-test/native/check_raw_controller.py --capture research/target-test/local/captures/<trial>/result.json --output build/<name>-controller --sanitize
```

## Generated routes

An agent validates a native route with
[`route_capture.py`](route_capture.py) ([route API](README.md#replay-and-search-api)):
`submit` writes the route's movie from its origin case, stores it with
`recording.py` (the clock and boot prefix are the origin's, so storage accepts it),
prepares the request from the native prediction and queues the
`dtm-gameplay-v5` capture; `finish` imports the case and runs the comparison. A
generated movie copies its origin recording through the last record before
gameplay, then writes each tick's pad into the poll groups up to the next consumed
one, with a neutral tail. Because the consumed records equal the route's pads, a
capture compares the route exactly; a misplaced record rejects at import.

A generated case is evidence like a recorded one. Register it with `ratchet.py add`
when it covers something the floors do not, or as the regression for a fix it
surfaced.

## Mismatch pairings

A mismatch pairing runs a fighter on another fighter's course. Capture keeps the
character's clock-selected boot and adds the Force Stage gecko code
(`041B659C 386000XX`), which replaces `gm_801B6428`'s stage lookup (`gm_801647F8`)
with the external stage ID `XX` after the CSS has chosen the character. Preparing
with `course=` (or `route_capture.py`, which does it from the route's origin)
writes a `btt.capture-request.v3` request whose `expected_setup` names the forced
course and whose `force_stage` is its external ID; only the `dtm-gameplay-v6`
runner accepts v3, and import checks the capture forced that stage. Normal
pairings keep v2 requests and v5, whose boot timing their recordings share.

The extra code runs in emulated time, so a pairing's seed and first gameplay
record differ from its character's own course. A pairing's first capture is
therefore a calibration (`route_capture.py calibrate --character C --course K
--name N --requester R`): the character's qualified recording through its last menu
release, then neutral input, captured for a bounded interval. Its case is the
pairing's origin (`route.origin_for` finds it), and its native comparison is the
pairing's first parity check. Routes on the pairing then start from it.

## Transport boundaries

- Movie records, four-port poll groups, VI/header frames, scene ticks and match
  timing are distinct coordinates. Provenance's historical `frames` field counts poll
  groups.
- The read-only host observer locates the pinned Dolphin `MovieManager` and observes
  the real movie cursor without writing emulator memory. A guest breakpoint after
  `PADRead` (`0x80376a28`) associates SDK production with the cursor; the importer
  validates analog mode 3 conversion for all ports, follows queue writes and merges,
  and checks the entry selected at `HSD_PadRenewMasterStatus`. It never picks a poll
  by searching for identical values.
- Mode 3 transmits full sticks and triggers but omits analog A/B; the DTM's connection
  and origin bits are transport metadata, not buttons.
- Native `BTTRAW1` transport feeds original HSD conditioning from the qualified queue
  boundary and preserves controller history; it never injects fighter input.
- `btt.origin.v2` describes a clock cold boot with observed pre-initialization RNG and
  pinned runtime/setup artifacts; `btt.input.v2` records selected SDK samples with
  their production and movie provenance; `btt.case.v2` adds expected centiseconds
  ([contracts](validation.md)).
- Raw pointers and structure padding are never comparison identities.
