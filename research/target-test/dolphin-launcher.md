# Dolphin launcher

Use `scripts/dolphin-launch.ps1` for authorized Dolphin captures. It keeps one command
path while dispatching to registered, versioned capture runners. The runners' trial
layout, fixture checks, runtime isolation and cleanup remain authoritative. The registry
retains the five runners that survived the cleanup of the retired reference-capture
campaign ([archive.md](archive.md)): `random-css-startup-v1`, `gecko-boot-v5`,
`platform-numeric-v2`, `rng-bank7-v2` and `rng-failure-v1`. Phase 3 additionally
registers `dtm-gameplay-v1/v2/v3`; v1/v2 preserve executed development evidence, and
v3 retains the Pichu v1-request workflow. Phase 5 adds `dtm-gameplay-v4` for
setup-aware v2 requests through the same [four-port DTM capture workflow](native/dtm-validation.md);
`dtm-gameplay-v5` observes v4's fields unchanged plus per-tick fighter state for
first-divergence detection.

The [recording workflow](recording-workflow.md) is manual Dolphin work and does not use the
launcher. `random-css-startup-v1` supplied the targeted Pichu/Mario startup checks for the
clock-selected character profiles. The retired savestate-origin runners are summarized in
[archive.md](archive.md#retired-recording-origin-experiments).

## Invocation from WSL

Use this exact executable, argument order, and Windows script path so the saved
approval prefix matches. Pass arguments directly; avoid wrapping the command in
another shell or a PowerShell command string.

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\dolphin-launch.ps1' -List
```

Preview a fresh trial, without starting Dolphin, taking the run lease, or writing
a launch record:

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\dolphin-launch.ps1' -Probe random-css-startup-v1 -Trial css-launcher-example-01 -Connected -MovieName random-css-pichu-new.dtm -MaxSeconds 180 -Plan
```

For an authorized capture, remove `-Plan`. Choose the probe, movie, fresh trial,
and observation settings required by the current experiment; the example is not
an instruction to repeat an accepted capture. `-Plan` checks runner identity,
declared parameter types and constraints, trial freshness, movie presence, and
control-result presence. It does not execute runner-specific fixture/hash checks
or prove that Dolphin is available at a later launch time.

Direct options include `Count`, `PauseMs`, `Connected`, `FixedRTC`, `AdvanceMode`,
`CPUCore`, `MovieName`, `Observation`, `RepeatControl`, `MaxSeconds`,
`StopWaitSeconds`, and `FirstOnly`. Omitted options use the selected runner's
defaults; unsupported options reject. Use `-ParametersFile example.json` for
additional declared scalar parameters or explicit false switches. Its file must
be in `local/captures/launch-requests/`, for example:

```json
{"PauseMs":100,"Connected":true,"FixedRTC":false}
```

JSON keys cannot duplicate explicitly supplied command-line options, or contain
launcher options such as `Trial` or `Probe`. Supported runner parameter types are
string, int and switch, with literal defaults and ValidatePattern/Set/Range
constraints. There is no command-string or arbitrary-script-path option.

## Add a new probe version

Finish and review the intended runner version first, then register its exact
basename, for example:

```bash
.venv/bin/python -B research/target-test/scripts/register_probe.py --runner run_gdb_new_probe_v1.ps1
```

Use the version actually finalized by the main thread. Registration records its
SHA256 in `scripts/launch-probes.json`; this example produces probe ID
`new-probe-v1`. It never executes PowerShell or Dolphin. Re-registering an
unchanged runner is a no-op; changing an existing identity rejects. Preserve
registered/executed versions and create a new version for further changes.
Run `-Plan` after registration. New parameter types or validation attributes
require a reviewed launcher update; they are not silently evaluated as code.

Registration is executable-code trust delegation, not a security audit. The
runner hash detects subsequent runner changes; it does not pin every dependency
the runner can load. Existing runner support and installation checks still apply.

## Approval and coexistence

The intended saved approval prefix is the full command above through the
`dolphin-launch.ps1` argument to `-File`. Its trailing parameters may vary. Approve
that specific prefix in the normal permission UI, rather than PowerShell or
Python generally. Saving it allows future matching commands outside the sandbox
subject to any stricter policy. A one-command approval alone is not a persistent
rule. Rules match command arguments, not a script-content hash; review changes to
the launcher, its support/self-tests, and registered executable code accordingly.
See the [Codex rules documentation](https://learn.chatgpt.com/docs/agent-configuration/rules).

The launcher script was renamed from its earlier name during the cleanup described in
[archive.md](archive.md), so the prefix above needs a fresh saved approval; approvals
saved for the old script path do not apply. Once saved, use that prefix for subsequent
authorized captures; do not request a new runner-specific prefix just because the probe
or parameters change.

The launcher holds an exclusive file handle on
`local/dolphin-launcher/run.lock` throughout execution. It refuses an existing
Dolphin process, an occupied debugger port 55121, or an existing capture/archive
trial. Do not delete the lease file to force progress: the open handle is the lock,
and a closed file may remain normally. The launcher never stops another session.
Direct runner invocations do not acquire this lease; do not start them concurrently.
Let any active capture finish before switching to this launcher. Each runner retains its own bounded timeout/cleanup.

The separate `local/dolphin-launcher/<trial>/` archive contains launcher/support/
registry/runner copies, effective parameters and hashes in `request.json`, and
exit status in `completion.json`. Existing `local/captures/<trial>/` evidence is
left in the runner's original format. Runner exit codes propagate; wrapper
validation errors return 1. Launch records alone are not capture evidence. A killed wrapper can leave an incomplete record; inspect ownership and
use a fresh trial, without overwriting it.

## Launcher checks, without Dolphin

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\dolphin-launch.ps1' -SelfTest
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p test_launcher_registry.py
```

PowerShell checks only parse/hash real runners; dispatch tests use synthetic
fixtures. Test artifacts go under ignored `local/dolphin-launcher-tests/` with a
unique directory each time. No Dolphin process or accepted trial is touched.

The PowerShell self-test covers synthetic end-to-end dispatch, archive hashes, lease
release and exit propagation. No real Dolphin capture is part of these checks.
