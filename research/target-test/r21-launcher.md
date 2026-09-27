# R21 Dolphin launcher

Use `scripts/r21-launch.ps1` for future authorized R21 Dolphin captures. It keeps
one command path while dispatching to registered, versioned capture runners.
The existing runners, trial layout, fixture checks, runtime isolation, cleanup,
and acceptance criteria remain authoritative. This tooling does not advance or
complete an R21 acceptance gate.

## Invocation from WSL

Use this exact executable, argument order, and Windows script path so the saved
approval prefix matches. Pass arguments directly; avoid wrapping the command in
another shell or a PowerShell command string.

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\r21-launch.ps1' -List
```

Preview a fresh trial, without starting Dolphin, taking the run lease, or writing
a launch record:

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\r21-launch.ps1' -Probe two-jolt-v1 -Trial two-jolt-launcher-example-01 -Count 300 -Connected -FixedRTC -Observation Control -Plan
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
be in `local/gdb-r21/launch-requests/`, for example:

```json
{"PauseMs":100,"Connected":true,"FixedRTC":false}
```

JSON keys cannot duplicate explicitly supplied command-line options, or contain
launcher options such as `Trial` or `Probe`. Supported runner parameter types are
string, int and switch, with literal defaults and ValidatePattern/Set/Range
constraints. There is no command-string or arbitrary-script-path option.

## Add a new probe version

The initial registry covers 28 existing runners using stable R21 support. The
conditioning runners were under active development when this launcher was added
and are intentionally excluded. Finish and review the intended version first,
then register its exact basename, for example:

```bash
.venv/bin/python -B research/target-test/scripts/register_r21_probe.py --runner run_gdb_conditioning_v3.ps1
```

Use the version actually finalized by the main thread. Registration records its
SHA256 in `scripts/r21-launch-probes.json`; this example produces probe ID
`conditioning-v3`. It never executes PowerShell or Dolphin. Re-registering an
unchanged runner is a no-op; changing an existing identity rejects. Preserve
registered/executed versions and create a new version for further changes.
Run `-Plan` after registration. New parameter types or validation attributes
require a reviewed launcher update; they are not silently evaluated as code.

Registration is executable-code trust delegation, not a security audit. The
runner hash detects subsequent runner changes; it does not pin every dependency
the runner can load. Existing runner support and installation checks still apply.

## Approval and coexistence

The intended saved approval prefix is the full command above through the
`r21-launch.ps1` argument to `-File`. Its trailing parameters may vary. Approve
that specific prefix in the normal permission UI, rather than PowerShell or
Python generally. Saving it allows future matching commands outside the sandbox
subject to any stricter policy. A one-command approval alone is not a persistent
rule. Rules match command arguments, not a script-content hash; review changes to
the launcher, its support/self-tests, and registered executable code accordingly.
See the [Codex rules documentation](https://learn.chatgpt.com/docs/agent-configuration/rules).

The exact launcher prefix above was approved and saved during the side-conversation
setup on 2026-09-13. Use that prefix for subsequent authorized captures; do not
request a new runner-specific prefix just because the probe or parameters change.

The launcher holds an exclusive file handle on
`local/dolphin-launcher/run.lock` throughout execution. It refuses an existing
Dolphin process, an occupied debugger port 55121, or an existing capture/archive
trial. Do not delete the lease file to force progress: the open handle is the lock,
and a closed file may remain normally. The launcher never stops another session.
Legacy direct runners do not acquire this lease; do not start them concurrently.
Let any active main-thread capture or pending legacy invocation finish before
switching to this launcher. Each runner retains its own bounded timeout/cleanup.

The separate `local/dolphin-launcher/<trial>/` archive contains launcher/support/
registry/runner copies, effective parameters and hashes in `request.json`, and
exit status in `completion.json`. Existing `local/gdb-r21/<trial>/` evidence is
left in the runner's original format. Runner exit codes propagate; wrapper
validation errors return 1. Launch records alone do not constitute accepted R21
evidence. A killed wrapper can leave an incomplete record; inspect ownership and
use a fresh trial, without overwriting it.

## Launcher checks, without Dolphin

```bash
/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\r21-launch.ps1' -SelfTest
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p test_r21_launcher_registry.py
```

PowerShell checks only parse/hash real runners; dispatch tests use synthetic
fixtures. Test artifacts go under ignored `local/dolphin-launcher-tests/` with a
unique directory each time. No Dolphin process or accepted trial is touched.

Setup validation on 2026-09-13 passed 60 Windows PowerShell checks (including
synthetic end-to-end dispatch, archive hashes, lease release and exit propagation),
five Python registry tests, and a real `two-jolt-v1 -Plan` preview. All 28 initial
registered runner parameter blocks and identities validated. No real Dolphin
capture was performed in this side conversation.
