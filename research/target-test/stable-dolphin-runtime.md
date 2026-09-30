# Stable Dolphin runtime recipe

How the pinned Dolphin installation is set up and reused for automated captures. The
trial-by-trial qualification narrative (three matching eight-tick boots, firewall
observations over time, save/load UI automation) is retired; see [archive.md](archive.md)
and commit `75306a3029c8f09605bc88f7fbea678f39757eea`.

Launch captures through the [launcher](dolphin-launcher.md). The runners it dispatches to
are `scripts/run_gdb_random_css_startup_v1.ps1`, `run_gdb_gecko_boot_v5.ps1`,
`run_gdb_platform_numeric_v2.ps1`, `run_gdb_rng_bank7_v2.ps1` and
`run_gdb_rng_failure_v1.ps1`, all sharing `scripts/dolphin_support_v1.ps1`.

## Stable executable, fresh mutable state

The dedicated executable is:

```text
C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\local\dolphin-stable\5.0-21460-7a9841c8\Dolphin.exe
```

SHA-256: `7a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2`. The
[release record](https://dolphin-emu.org/download/release/5.0-21460/) identifies source
revision `a9544510468740b77cf06ef28daaa65fe247fd32`. The installation was created once
from the supplied Dolphin folder (excluding its `User` directory and `portable.txt`) and
all 2,341 files are pinned in an adjacent manifest. Every run verifies the installation
before launch and after its owned process closes; a missing manifest or changed content is
a failure, not permission to recreate it. Never move `local/dolphin-stable/`: Windows
firewall rules key on the executable path. The supplied source folder is needed only for
first installation.

Each trial directory under the captures root (`local/captures/<trial>`) has:

- A fresh `User` directory selected with `-u`, generated settings and a new copy of the
  pinned memory card.
- Its own `input.dtm`, `initial-config`, `result.json`, RSP packets and `progress.jsonl`.
- Separate working and temporary directories; only the launched child inherits the trial
  `TEMP`/`TMP`.
- Copies of the executed runner and support file with hashes in the result.
- Installation, external-cache/config and firewall snapshots before and after.

An explicit user directory is chosen before Dolphin's registry/portable/default-location
branches ([UICommon.cpp](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/UICommon/UICommon.cpp#L285)),
and [FileUtil](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Common/FileUtil.cpp#L836)
derives config, cache and save paths from it. This does not isolate every host write:
NVIDIA DXCache metadata outside `-u` changed during trials. No driver-cache isolation or
cold-host performance equivalence is claimed.

## Binding, firewall and focus

- The GDB stub listens on **`0.0.0.0:55121`** (pinned stub uses `INADDR_ANY`); the client
  connects to `127.0.0.1:55121`. A localhost connection does not make the listener
  loopback-only. The stub closes its listener after accepting its single client, so
  record the listener address and owning PID before connecting and reject another owner.
- Existing firewall state at the time: Public-profile Allow rules for the stable path
  (previously Block rules; who or what changed them is unobserved) plus 70 rules for older
  Dolphin paths. Captures succeeded with the Windows Security prompt untouched and Dolphin
  unfocused. Do not delete rules, click a broad Allow prompt or disable the firewall as
  part of routine runs; any change needs user approval with a prepared scoped rule,
  conflict check and rollback. A block rule takes precedence over an allow rule.
- The runners set `Interface/PauseOnFocusLost=False`, `Input/BackgroundInput=True` and an
  empty `AutoUpdate/UpdateTrack` (never auto-update). Audio is `No Audio Output`.
- If a run stalls, read `progress.jsonl` first: a successful `debugger_connected` followed
  by scene/capture progress means the experiment, not a desktop prompt, is the problem.

## Reproduction and operational guidance

Use a new trial name every time and run one probe at a time on port 55121. Never close
unrelated Dolphin processes or reuse an existing trial directory. Preview with `-Plan`,
then run without it, using the launcher prefix in [dolphin-launcher.md](dolphin-launcher.md) (for
example `-Probe random-css-startup-v1`). The launcher refuses an occupied port, existing
trial names, a live Dolphin process, and changed installation or save hashes. Preserve
failed trials for review.

Reusing the installation means reusing only its executable files, never a prior trial's
user directory. The ISO, original memory card and movies remain required and live under
ignored `local/` paths, so a fresh checkout alone is insufficient (see
[local-data-manifest.md](local-data-manifest.md)). In WSL, Windows launches may need the
environment's escalation; use the scoped launcher approval, which does not authorize
firewall administration. The Python tooling uses the repository `.venv`.
