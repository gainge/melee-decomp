# Dolphin launcher and runtime (archived)

> **Archived 2026-11-07.** This was the Windows capture backend, kept for anyone
> working from a Windows machine. Its scripts were removed from the tree and are
> recoverable from commit `b3567fe6f785dedfcea549ce25a16d5028620b0f`
> (`research/target-test/scripts/`); see [Windows and WSL hosts](windows-wsl.md).
> Paths are as they were, with the Windows checkout shown as `C:\path\to\melee-decomp`.

This is the Windows capture backend: it needs the Windows checkout, the pinned
Windows Dolphin and a WSL Linux checkout on the same machine. A Linux host captures
with its own headless runtime instead ([devbox](../devbox.md#capture-runtime)).

All authorized Dolphin captures go through `scripts/dolphin-launch.ps1`, which
dispatches to registered, versioned capture runners on a pinned Dolphin
installation. Runners own their trial layout, fixture checks, isolation and cleanup.
Current runners: `dtm-gameplay-v5` for recordings ([recordings and capture](../native/dtm-validation.md)),
`dtm-gameplay-v6` for mismatch pairings (v5 plus the Force Stage gecko code, taking the
stage from the request; [mismatch pairings](../native/dtm-validation.md))
and `dtm-diagnostics-v1`..`v5` for diagnostic windows, selected by the case's request and families ([divergence loop](../native/divergence-loop.md#investigate-a-window)).
Older registered runners (`dtm-gameplay-v1`..`v4`, `random-css-startup-v1`,
`gecko-boot-v5`, `platform-numeric-v2`, `rng-bank7-v2`, `rng-failure-v1`) are kept
because executed evidence depends on them. Recording a DTM itself is manual Dolphin
work and does not use the launcher.

## Windows capture handoff

Native development uses the Linux checkout on the WSL filesystem; the launcher
below executes from the Windows checkout. Linux's `research/target-test/local`
symlink shares Windows assets, requests and results. Source files and the runner registry are
separate copies: Linux edits do not update Windows execution code.

Before capturing:

1. Prepare the request in Linux; register any new runner as described below.
2. Compare the Windows runner, registry and required support files with the
   reviewed Linux versions. If they differ, review destination changes and copy
   only the required updates, preserving existing registry entries and registered
   runners. Verify the destination runner's SHA-256 against the registry. Matching
   files need no transfer.
3. Use the invocation below with `-Plan`, then capture without it. Import the
   shared results and validate from Linux.

Record the Linux revision, transferred files, runner ID/hash and trial name with
the capture evidence. Preserve the shared `local` directory and pinned runtime;
let active captures finish before updating Windows execution files.

## Invocation from WSL

Use this exact executable, argument order and Windows script path so the saved
approval prefix matches, and pass arguments directly rather than through another
shell:

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\path\to\melee-decomp\research\target-test\scripts\dolphin-launch.ps1' -List
```

Always preview a fresh trial with `-Plan` first, then run the same command without it:

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\path\to\melee-decomp\research\target-test\scripts\dolphin-launch.ps1' -Probe dtm-gameplay-v5 -Trial movement-01-reference-01 -ParametersFile movement-01.json -Plan
```

`-Plan` checks runner identity, declared parameter types and constraints, trial
freshness and input presence without starting Dolphin or taking the run lease; it
does not run runner-specific fixture checks. Direct options include `Count`,
`PauseMs`, `Connected`, `FixedRTC`, `AdvanceMode`, `CPUCore`, `MovieName`,
`Observation`, `RepeatControl`, `MaxSeconds`, `StopWaitSeconds` and `FirstOnly`;
other declared runner parameters go in a `-ParametersFile` JSON object stored in
`local/captures/launch-requests/`. There is no command-string or arbitrary-script
option.

The saved approval prefix is the full command through the `dolphin-launch.ps1`
argument to `-File`; trailing parameters may vary. Approve that prefix, not
PowerShell or Python generally, and do not request a new prefix per probe.

## Add a runner version

Finish and review the runner, then register its exact basename:

```bash
.venv/bin/python -B research/target-test/scripts/register_probe.py --runner run_gdb_new_probe_v1.ps1
```

Registration records its SHA-256 in `scripts/launch-probes.json` (probe ID
`new-probe-v1`) without executing anything. Re-registering an unchanged runner is a
no-op and changing a registered identity rejects: preserve executed versions and
create a new version for further changes. Registration delegates trust to that code;
it is not a security audit.

## Capture queue

Agents in the Linux checkout (or any worktree) queue launcher runs instead of invoking
the launcher themselves, so parallel agents are serialized rather than refused by
the run lock, and nobody blocks a turn on a capture.
`scripts/dolphin_queue.py` keeps typed jobs (`btt.dolphin-job.v1`) in
`local/dolphin-queue/`, which both clones share through the `local` symlink. One
watcher drains them in submission order: it runs `-Plan` and then the capture with
this launcher, and writes the outcome back. Importing stays with the requesting agent.

```bash
.venv/bin/python -B research/target-test/scripts/dolphin_queue.py submit --probe dtm-gameplay-v5 --trial movement-01-reference-02 --parameters '{"CaseName":"movement-01"}' --requester <agent>
.venv/bin/python -B research/target-test/scripts/dolphin_queue.py wait movement-01-reference-02
.venv/bin/python -B research/target-test/scripts/dolphin_queue.py status
```

`validate_case.py diagnose` writes the matching `enqueue` command into
`commands.json`. `wait` exits 0 on done, 1 on failed, 2 on held, 3 on timeout and
4 on cancelled. It prints the job, including the `result.json` path, the launcher
exit codes and the plan/capture logs under `local/dolphin-queue/logs/<trial>/`.
Claude Code agents can instead run `wait` in the background or monitor it.

- **Authorization:** the watcher runs probes listed in
  `scripts/dolphin-queue-policy.json` (retired) unattended,
  and loads that list once at startup. Any other registered probe goes to `held/`
  until the user runs `dolphin_queue.py approve <trial>` interactively. Agents must
  not approve jobs or edit the policy.
- **Runner identity:** a job records the probe's registry entry from the submitter's
  committed `HEAD`, so uncommitted registrations are rejected at submit time. If the
  Windows checkout's registry differs, the watcher fast-forwards that checkout to
  `linux/research/target-test`, but only when it is clean and on that branch. If the
  entry still differs, the job fails. Land runner registrations on
  `research/target-test` before queueing them; worktree commits are never merged
  into the Windows checkout.
- **Trials:** a trial name can be queued once. Failed jobs are not retried; submit a
  fresh trial. A job left `running` by a stopped watcher becomes `failed` on the next
  start, because its launcher record may be incomplete.

The user starts the watcher in a WSL terminal and stops it with Ctrl-C:

```bash
.venv/bin/python -B research/target-test/scripts/dolphin_queue.py watch
```

`watcher.lock` admits one watcher. A lock whose process is gone is replaced
automatically. `heartbeat.json` shows the watcher's state and its auto-run list.
Self-tests use a fake launcher and run no Dolphin:
`.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p test_dolphin_queue.py`.

## Coexistence

The launcher holds an exclusive handle on `local/dolphin-launcher/run.lock` for the
whole run and refuses an existing Dolphin process, an occupied debugger port 55121
or an existing trial. It never stops another session; let any active capture finish
first, and never delete the lock file to force progress. Each run archives the
launcher, support and runner copies, effective parameters and hashes under
`local/dolphin-launcher/<trial>/`; capture evidence stays in `local/captures/<trial>/`.
A killed wrapper can leave an incomplete record: use a fresh trial and never
overwrite one.

## Pinned runtime

- **Executable:** `local/dolphin-stable/5.0-21460-7a9841c8/Dolphin.exe`, SHA-256
  `7a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2`, source revision
  `a9544510468740b77cf06ef28daaa65fe247fd32`. All 2,341 installation files are pinned
  in an adjacent manifest and verified before and after each run. Never move the
  directory: Windows firewall rules key on its path.
- **Per-trial isolation:** each trial gets a fresh `User` directory (`-u`), generated
  settings, a copy of the pinned memory card, its own working and temp directories,
  and snapshots of installation, cache/config and firewall state before and after.
  Driver caches outside `-u` (NVIDIA DXCache) are not isolated.
- **Settings:** `PauseOnFocusLost=False`, `BackgroundInput=True`, no auto-update, and
  `No Audio Output`. Captures run unfocused with the Windows Security prompt untouched.
- **Debugger:** the GDB stub listens on `0.0.0.0:55121` and accepts one client; the
  runner records the listener and owning process before connecting. Every capture
  stops at `0x801A4FF0`, after the scheduler and scene counters of each tick
  ([frame contract](../frame-contract.md#debugger-boundary-and-menucss-boot-path)).
- **Firewall:** do not delete rules, accept broad prompts or disable the firewall as
  part of routine runs; any change needs user approval with a scoped rule and rollback.
- **Stalls:** read the trial's `progress.jsonl` first; a `debugger_connected` entry
  followed by progress means the experiment, not a desktop prompt, is the problem.

## Self-checks without Dolphin

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\path\to\melee-decomp\research\target-test\scripts\dolphin-launch.ps1' -SelfTest
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p test_launcher_registry.py
```

These use synthetic fixtures under `local/dolphin-launcher-tests/`; no Dolphin
process or accepted trial is touched.

## DTM video export (Windows Dolphin, WSL FFmpeg)

`dtm-video-v2` plays a cold-boot Melee DTM in the pinned Windows Dolphin, dumps
lossless FFV1 AVI segments and optional DSP WAV audio, pauses at movie end, and
closes Dolphin normally to flush the files. WSL's existing `ffmpeg` and `ffprobe`
then produce a 640×480 H.264/AAC MP4. No Windows FFmpeg installation, PNG image
sequence, or screen recording is needed. Playback speed does not determine the
encoded video's timing; Dolphin timestamps its dump using emulated ticks.

The user can run the whole export from WSL:

```bash
.venv/bin/python -B research/target-test/scripts/dump_dtm_video.py check
.venv/bin/python -B research/target-test/scripts/dump_dtm_video.py run /path/to/movie.dtm --trial movie-video-01 --reference-trial original-reference-01
```

`run` stages the DTM by SHA-256, invokes the stable launcher with `-Plan` first,
then captures and encodes. `--reference-trial` names an existing observed capture
of the **same movie**. It copies that capture's initial config and Gecko codes,
including Force Stage/Force Character or RNG codes, while setting isolated dump
paths, enabling rendering and using the usual pinned initial memory card. It
rejects a reference that used a different initial card. Without this option, the
runner uses the usual Boot to Break the Targets code and the pinned initial card;
that default is suitable only for movies recorded with that setup. Movies that
start from a savestate and games other than GALE01 are not supported. This is a
rendered replay, not a new gameplay qualification.

Audio is included by default; use `--no-audio` for a silent export. Melee uses
Dolphin's DSP WAV; its unused DTK WAV is ignored. Dolphin can split video at
resolution changes: the encoder sorts segments by numeric index, normalizes each
to 640×480 with the correct aspect ratio, and joins them before muxing audio.
The final MP4 is decoded for verification. After success, raw AVI dumps, DSP/DTK
WAV files and intermediate MP4s are deleted automatically. The final MP4, DTM,
logs, settings, runner archives, source hashes and encoding metadata are retained.
Failed exports keep their dumps for diagnosis or retry. Add `--keep-dumps` to
`run` or `encode` to retain the media intermediates after success. No existing
trial or output video is overwritten.

Output: `local/captures/movie-video-01/video.mp4`. To encode an already completed
dump, retry a failed encoding without replaying Dolphin, or select a destination
for the initial MP4 encoding:

```bash
.venv/bin/python -B research/target-test/scripts/dump_dtm_video.py encode movie-video-01
.venv/bin/python -B research/target-test/scripts/dump_dtm_video.py encode movie-video-01 --output /path/to/movie.mp4
```

Re-encoding after a successful export requires having used `--keep-dumps`.
To clean up a previously successful export's retained media:

```bash
.venv/bin/python -B research/target-test/scripts/dump_dtm_video.py cleanup movie-video-01
```

Cleanup verifies the final MP4's recorded SHA-256 and decodes it before deleting
media. It records the removed paths, sizes and hashes in the encoding manifest,
and preserves the original capture result, including a recovered v1 rejection.

Agents use `prepare` instead of `run`. It stages the movie and prints the typed
queue submission and subsequent encode command. The normal queue rules apply:
registration must be committed before submission, and `dtm-video-v2` is **not**
on the unattended policy list, so the user must approve a queued job interactively.
Do not change the policy or approve the job as an agent. A user's direct `run`
invocation uses the launcher lease and refuses an existing Dolphin session.

Deployment requires `run_gdb_dtm_video_v2.ps1`, `dolphin_video_support.ps1` and the
updated `launch-probes.json` in the Windows checkout. Existing launcher, stable
support and `dtm_movie_observer_v1.cs` files must match the Linux copies. No pinned
runtime files or global Dolphin preferences are modified. Register the finalized
runner with `register_probe.py` as usual. Further changes after registration need
a new runner version.

Checks without Dolphin:

```bash
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p test_dump_dtm_video.py
```

`scripts/test_dolphin_video.ps1` checks settings generation and runner parsing in
Windows PowerShell without starting Dolphin. The Python tests exercise actual WSL
FFmpeg conversion of synthetic resolution-changing clips with audio, preservation
of existing output, and DTM staging. An actual Dolphin playback is still required
to validate a newly deployed runner end to end.

Settings and lifecycle were checked against the pinned Dolphin source:
[graphics settings](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/Config/GraphicsSettings.cpp),
[FFmpeg frame dumping](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/VideoCommon/FrameDumpFFMpeg.cpp),
[movie end/pause](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/Movie.cpp).

The executed `dtm-video-v1` runner is retained. It incorrectly required the
observed VI frame count to reach the DTM header's declared frame count. Dolphin's
actual movie-end condition is exhaustion of the input payload **or** exceeding
the recorded tick limit, so a valid replay can end below that frame count.
`dtm-video-v2` accepts the observed end of read-only playback and records the
header counts as diagnostics instead of treating them as an additional stop gate.

To recover a v1 trial rejected **only** by that check without replaying Dolphin:

```bash
.venv/bin/python -B research/target-test/scripts/dump_dtm_video.py encode fox-capture-01 --recover-frame-count
```

Recovery checks the recorded playback/end states, movie hash and before/after
installation inventories, then encodes and decodes the saved dumps. It preserves
the original rejected `result.json` and writes a separate encoding manifest with
the recovery reason. Other rejections and isolation failures remain rejected.
