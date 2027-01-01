# Captures and qualified cases

A movie becomes evidence in three steps: prepare a capture request, capture its
Dolphin reference on the host's runtime, and import a qualified case that native
runs compare against. Every movie starts with the generated force-character boot
([boot path](../devbox.md#boot-path)); what follows it is either neutral input (a
pairing's calibration) or a native route ([generated routes](#generated-routes)).
Adding captures is how coverage grows, for an existing fighter or a new one. Run
everything from the repository root with the repository `.venv`; every output
location must be new, and captured artifacts are never modified.

`route_capture.py` runs all three steps for a route or a calibration
([below](#generated-routes)); the steps here are what it does, and how to run one
by hand.

## 1. Prepare a capture request

`dtm_intake.prepare_generated` writes `local/phase3/<name>/capture-request.json`
(`btt.capture-request.v4`): the movie, its boot recipe (`scripts/boot_movie.py`)
and the definitions (archived by hash so later source edits do not invalidate the
request), the runtime identity, the expected setup and the gecko codes that boot
it. The endpoint is a completion at an expected displayed time, the failure
outcome (the stock lost, no time) or an explicitly bounded interval that asserts no
outcome; the tick ceiling is 10000, the native one.

## 2. Capture

```sh
.venv/bin/python -B research/target-test/scripts/capture_gameplay.py --request research/target-test/local/phase3/<name>/capture-request.json --trial <name>-reference-01
```

The runner (`dtm-gameplay-linux-v4`, with captures of v1 to v3 still importable) boots the movie in an isolated trial and
stops at the first original outcome or the request's tick budget. It records, per
tick, the core fields (input, action, animation, position, velocity, RNG, timers,
targets, floor and entity state) plus facing, ground/air state, ground and
animation speed, percent, hitlag frames, jump counts and the hitlag/fast-fall
bits. Version 3 checks the match-rule instruction at gameplay start and compares the
damage-protection flags, whole-fighter hit status and protection timer every tick.
Command variables are captured but not compared. The trial
(`local/captures/<trial>/`) holds `result.json.gz`, the movie and the runner
sources it executed, whose hashes the result records. Trials are independent, so
captures run concurrently.

## 3. Import and run

The importer verifies identities (runtime, executed sources, game image, gecko
codes), the actual setup, complete required observations, the movie-to-input
mapping and the requested outcome and time; a rejection writes `rejection.json`
and never a case.

```sh
.venv/bin/python -B research/target-test/native/validate_case.py import-reference --request research/target-test/local/phase3/<name>/capture-request.json --capture research/target-test/local/captures/<name>-reference-01/result.json.gz --output research/target-test/local/phase5/<name>-case
.venv/bin/python -B research/target-test/native/validate_case.py run --case-file research/target-test/local/phase5/<name>-case/case.json --build-dir build/<iteration>/native-gate --asset-root research/target-test/local/extracted/files --output build/<name>-native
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
.venv/bin/python -B research/target-test/native/check_raw_controller.py --capture research/target-test/local/captures/<trial>/result.json.gz --output build/<name>-controller --sanitize
```

## Generated routes

An agent validates a native route with
[`route_capture.py`](route_capture.py) ([route API](README.md#replay-and-search-api)):
`submit --case <origin case> --route <route.json> --name <name> --build-dir <dir>`
predicts the route natively, writes its movie from the origin case, prepares the
request from the prediction's endpoint and captures it; `finish --name <name>
--build-dir <dir>` imports the case and runs the comparison, and reports whether
the capture consumed the route's own pads. A generated movie copies its origin's
movie through the last record before gameplay, then writes each tick's pad into
the poll groups up to the next consumed one, with a neutral tail. Because the
consumed records equal the route's pads, a capture compares the route exactly; a
misplaced record rejects at import.

A generated case is evidence like any other. Register it with `ratchet.py add`
when it covers something the floors do not, or as the regression for a fix it
surfaced.

## Calibrations and mismatch pairings

A pairing's first capture is a calibration (`route_capture.py calibrate
--character C --course K --name N`): the generated boot, then neutral input,
captured for a bounded interval. Its case is the pairing's origin
(`route.origin_for` finds it), and its native comparison is the pairing's first
parity check. Routes on the pairing then start from it.

A mismatch pairing runs a fighter on another fighter's course. Its boot adds the
Force Stage gecko code (`041B659C 386000XX`), which replaces `gm_801B6428`'s stage
lookup (`gm_801647F8`) with the external stage ID `XX` after the CSS has chosen the
character. Its request's `expected_setup` names the forced course and its
`force_stage` the external ID, and import checks the capture forced that stage.
The extra code runs in emulated time, so a pairing's seed and first gameplay
record differ from its character's own course; that is why each pairing has its
own calibration.

To search a pairing with Invincibility Bypass Glitch, give the calibration a fresh
name and add `--ibg`. For example, from the repository root:

```sh
.venv/bin/python -B research/target-test/native/route_capture.py calibrate \
    --character giga-bowser --course bowser-targets --name giga-bowser-ibg-cal-02 --ibg
.venv/bin/python -B research/target-test/native/route_capture.py finish \
    --name giga-bowser-ibg-cal-02 --build-dir build/ibg/native-gate
```

A fighter with a [steered RNG](../native-plan.md#steered-rng) code is calibrated with it;
`--no-rng-codes` leaves it out. `--seed 0x...` calibrates an [origin of a chosen RNG seed](../native-plan.md#steered-rng), for
a route whose rolls need it.

Such a calibration boots Dolphin twice because changing the code list can change the RNG seed.
Use the resulting `local/phase5/<name>-case/case.json` as `--case` for discovery and
refinement. Each job uses that origin throughout. Capture submission and verified Lua
route export derive the code from it. The viewer labels IBG runs and ranks them within
their mode. The separate `/convert` workflow accepts standard origins for user DTM uploads.

## Transport boundaries

- Movie records, four-port poll groups, VI/header frames, scene ticks and match
  timing are distinct coordinates.
- The read-only host observer locates the runtime's `MovieManager` and observes
  the real movie cursor without writing emulator memory. A guest breakpoint after
  `PADRead` (`0x80376a28`) associates SDK production with the cursor; the importer
  validates analog mode 3 conversion for all ports, follows queue writes and merges,
  and checks the entry selected at `HSD_PadRenewMasterStatus`. It never picks a poll
  by searching for identical values.
- Mode 3 transmits full sticks and triggers but omits analog A/B; the DTM's connection
  and origin bits are transport metadata, not buttons.
- Native `BTTRAW1` transport feeds original HSD conditioning from the qualified queue
  boundary and preserves controller history; it never injects fighter input.
- `btt.origin.v2` describes a generated cold boot with observed pre-initialization
  RNG and pinned runtime/setup artifacts; `btt.input.v2` records selected SDK samples with
  their production and movie provenance; `btt.case.v2` adds expected centiseconds
  ([contracts](validation.md)).
- Raw pointers and structure padding are never comparison identities.
