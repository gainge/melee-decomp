# Dolphin launcher and runtime

All authorized Dolphin captures go through `scripts/dolphin-launch.ps1`, which
dispatches to registered, versioned capture runners on a pinned Dolphin
installation. Runners own their trial layout, fixture checks, isolation and cleanup.
Current runners: `dtm-gameplay-v5` for recordings ([recordings and capture](native/dtm-validation.md))
and `dtm-diagnostics-v1/v2` for diagnostic windows ([divergence loop](native/divergence-loop.md#investigate-a-window)).
Older registered runners (`dtm-gameplay-v1`..`v4`, `random-css-startup-v1`,
`gecko-boot-v5`, `platform-numeric-v2`, `rng-bank7-v2`, `rng-failure-v1`) are kept
because executed evidence depends on them. Recording a DTM itself is manual Dolphin
work and does not use the launcher.

## Invocation from WSL

Use this exact executable, argument order and Windows script path so the saved
approval prefix matches, and pass arguments directly rather than through another
shell:

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\dolphin-launch.ps1' -List
```

Always preview a fresh trial with `-Plan` first, then run the same command without it:

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\dolphin-launch.ps1' -Probe dtm-gameplay-v5 -Trial movement-01-reference-01 -ParametersFile movement-01.json -Plan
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
  ([frame contract](frame-contract.md#debugger-boundary-and-menucss-boot-path)).
- **Firewall:** do not delete rules, accept broad prompts or disable the firewall as
  part of routine runs; any change needs user approval with a scoped rule and rollback.
- **Stalls:** read the trial's `progress.jsonl` first; a `debugger_connected` entry
  followed by progress means the experiment, not a desktop prompt, is the problem.

## Self-checks without Dolphin

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\dolphin-launch.ps1' -SelfTest
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p test_launcher_registry.py
```

These use synthetic fixtures under `local/dolphin-launcher-tests/`; no Dolphin
process or accepted trial is touched.
