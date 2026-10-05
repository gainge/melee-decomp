# Cold-boot DTM validation

Phase 3 established immutable intake, registered Dolphin observation, movie-to-SDK queue
provenance, raw native controller transport, and case-file comparison. The
[checkpoint](phase3-checkpoint.json) records executed evidence. Full Pichu gameplay
parity remains later work.

| Recording | Dolphin terminal tick | Timer frames | Completion time | Native required fields |
|---|---:|---:|---:|---|
| `pichu11_95.dtm` | 842 | 717 | 11.95 | Match 1–95; unsupported rotation service at 96 |
| `pichu21_90.dtm` | 1439 | 1314 | 21.90 | Match 1–95; unsupported rotation service at 96 |

Original HSD master/copy/game conditioning matches all four ports for all 842 and
1439 ticks, respectively, in optimized and ASan/UBSan builds. That component
evidence does not imply fighter gameplay parity beyond tick 95. The native-only
capacity regression executes 512 ticks and 512 raw input records in both builds.

Phase 4 added the [first-divergence loop](divergence-loop.md). The table above
records the phase3 baseline. The rotation service is now included from original
source; both full cases reach the next unsupported walking action15 boundary
within tick96, retaining parity through95 at that checkpoint. Phase 5 subsequently
ported walking: both native prefixes now match through111 and stop at
`mpColl_8004A678_Floor` during112. Mario's full reference is also qualified
(875 ticks, 750 timer frames, 12.50 seconds). Native Mario now matches
continuously through165 in both builds, including fireball bounce, first target
removal and projectile retirement. Later native gameplay remains unqualified. See the [phase-5 checkpoint](phase5-checkpoint.json).

## Prepare and capture a recording

Run from the repository root, using `.venv`. First [store the original
recording](../recording-workflow.md). Preparation requires a fresh output directory:

```sh
.venv/bin/python -B research/target-test/native/validate_case.py prepare --provenance research/target-test/local/recordings/runs/pichu/pichu11-95/provenance.json --expected-time 11.95 --output research/target-test/local/phase3/pichu11-new
```

Those demonstration directories already exist locally; preserve them. For a new
recording choose a new lowercase, hyphenated request name under `local/phase3/`.
Preparation writes `capture-request.json` and a lossless decoded `movie.json`.
It verifies provenance and configuration but reports `pending_replay`.
`--max-records` defaults to 100000; `--max-ticks` defaults to 10000. The native DTM
entrypoint currently has a hard ceiling of 10000 scene ticks. `--bounded-ticks N`
can replace `--expected-time` to request an explicitly bounded reference.

New requests use schema v2 and the shared runner `dtm-gameplay-v5`. It checks
the observed fighter/course against the request's expected setup. Beyond v4's
fields it observes facing, ground/air state, ground and animation speed, percent,
hitlag frames, jump counts and command variables each tick; with v4's fp+221A
hitlag/fast-fall bits these become required fields of its cases
(`dtm_reference.fighter_state`). A re-capture must reproduce every earlier field
bit for bit (`capture_identity.py`) before `ratchet.py migrate` moves a floor to it. Its `CaseName` selects the prepared request
directory; use a launcher parameters file such as:

```json
{"CaseName":"pichu11-new"}
```

Save it in ignored `local/captures/launch-requests/`, for example as
`phase5-pichu11-new.json`. Run the stable launcher with a fresh trial name:

```sh
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\dolphin-launch.ps1' -Probe dtm-gameplay-v5 -Trial pichu11-reference-new -ParametersFile phase5-pichu11-new.json -Plan
```

Execute that same command without `-Plan`. Captures are serial, use isolated
mutable state, and preserve the supplied movie. Existing Dolphin sessions are
never stopped. `Count` bounds observation; ending there cannot satisfy a terminal
request. `Core` observation omits production instrumentation and is useful as a
control, but cannot qualify movie input mapping. Default `Input` observes both.
The registered v1/v2/v3 runners and old requests remain preserved. Use v3 for an
existing v1 request; v4 and v5 require a fresh v2 request. Definition and clock recipes
are pinned in immutable hash-addressed local files, so later source edits do not
invalidate qualified recordings.

## Import and run

Import only after capture finishes. The importer verifies identities, actual
setup, complete required observations, the input queue mapping, and the requested
outcome/time. Rejections produce `rejection.json`, never a passing case.

```sh
.venv/bin/python -B research/target-test/native/validate_case.py import-reference --request research/target-test/local/phase3/pichu11-95/capture-request.json --capture research/target-test/local/captures/phase3-pichu11-qualified-01/result.json --output build/pichu11-case-new
.venv/bin/python -B research/target-test/native/validate_case.py run --case-file build/pichu11-case-new/case.json --build-dir build/native-gate --asset-root research/target-test/local/extracted/files --output build/pichu11-native-new
```

The longer case uses the same commands with its request/capture paths. Both
currently return nonzero with `unsupported_native_path`, matched prefix111, and
first unsupported tick112. `comparison.json` contains executable/build/package
identities, failure details, and a reproduction command; `native.jsonl` retains
the observed prefix. The simulator uses the observed pre-scene seed `0x3f841031`.
It reproduces game initialization, without CSS navigation or emulator-state loading.

To intentionally validate just the established prefix, add `--bounded-ticks 111`
to `import-reference`, choosing a fresh output directory. This verifies the
original reference first, then derives an explicit bounded case. Running it
returns `matched_interval`. A truncated terminal capture cannot take this path
to qualification. Cached imported cases are checked against their source capture
and request on each run; editing their timelines by hand rejects.

Build and run the regression gate:

```sh
.venv/bin/python -B research/target-test/native/gate.py --only dtm_cases validation_cases course_backend course_replay route447 failure
```

The `dtm_cases` gate includes intake/mapping rejection tests, malformed native
transport, the native-only 512-tick case, and the qualified prefixes of both real
cases. An explicit later unsupported path is acceptable for phase 3; lost parity
in the qualified prefix, missing evidence, and protocol failures are not.

Controller-only comparison can run independently of fighter support:

```sh
.venv/bin/python -B research/target-test/native/check_raw_controller.py --capture research/target-test/local/captures/phase3-pichu21-qualified-01/result.json --output build/pichu21-controller-new --sanitize
```

## Evidence and transport boundaries

- Movie records, four-port poll groups, VI/header frames, scene ticks, and match
  timing are distinct. Historical recording provenance's `frames` means poll
  groups; new preparation exposes `poll_groups` and `header_frames` separately.
- The read-only host observer locates the pinned Dolphin `MovieManager` by its
  complete header, vector length/payload, and counters. It observes the real
  movie cursor; it neither changes the movie nor writes emulator memory.
- A guest breakpoint after `PADRead` (`0x80376a28`) associates SDK production with
  the movie cursor and calibrated origins. The importer validates spec5/analog
  mode3 conversion for all ports, follows queue writes/merges, and checks the
  selected entry at `HSD_PadRenewMasterStatus`. It never chooses a poll by searching
  for identical values. First-tick P1 comes from record 4568 although the cursor
  at consumption is 4576. Startup firmware origin requests remain in the original
  movie; an origin request at a sampled gameplay production currently rejects.
- Mode3 transmits full sticks/triggers but omits analog A/B. The packed DTM's
  connection and origin bits are transport metadata, not gameplay button bits.
- `btt.origin.v2` represents `clock_cold_boot` with observed pre-initialization RNG
  and pinned runtime/setup artifacts. Historical `btt.origin.v1` savestate
  requirements are unchanged. `btt.input.v2` records selected SDK samples and
  their production/movie provenance, plus startup controller history.
  `btt.case.v2` adds expected centiseconds. Trace/result contracts remain v1.
- The native `BTTRAW1` adapter feeds original HSD conditioning from the qualified
  selected-queue boundary. It preserves controller history; it does not inject
  fighter input or emulate the SI device. Queue/poll qualification lives in the
  reference importer. Legacy normalized transport and its limits remain intact.
- Required per-tick fields include the retained core/input80, floor index/flags/
  normal, stable item kind/creation serial/motion, item position/velocity/facing/
  scale, and target slots/positions. Raw pointers and structure padding are not
  comparison identities. Deep contacts, joint matrices, and unobserved fields
  remain outside these reference claims.
- Producer instrumentation preserves all 842 shorter-run gameplay/collision,
  RNG, counter, and controller observations against the earlier full capture;
  a separate 100-tick Core control also matches. Detailed tracing for later
  discrepancies belongs to phase 4.

`controller_raw.c` also isolates host endian/layout conversion. A longer idle
probe exposed an archive pointer being treated as host `WaitStruct` rows; the
startup adapter now checks and uses the already-decoded table. Unimplemented idle
variation flags still fail explicitly in both builds rather than triggering
misaligned access under UBSan.
