# Stable Dolphin installation for R21 automation

The first stable-path trial (`stable-01`) reproduced all eight accepted paired
samples while the Windows firewall prompt was left untouched. The user confirmed
the prompt appeared and remained present; timestamped diagnostics independently
show Windows Security visible from debugger connection through completed capture,
with Dolphin unfocused. No firewall exception or UI action was needed to complete
this bounded run. Two fresh V4 boots (`stable-02`/`03`, with 0/100 ms
observation pauses) also
match every retained sample field exactly, both against the accepted fixture
and across all three stable runs. The stable installation is qualified for
continued bounded R21 experiments; see [machine-readable evidence](experiments/stable-dolphin-runtime-v1.json).

Use [the v4 runner](scripts/run_gdb_stable_probe_v4.ps1), with
[its versioned support file](scripts/r21_stable_support_v1.ps1). V3 is preserved
because it executed `stable-01`; V4 additionally disables automatic update checks.
The observed V3 “Update available” window did not prevent this run, but it is
unnecessary for a pinned research installation.

## Stable executable, fresh mutable state

The dedicated executable is:

```text
C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\local\dolphin-stable\5.0-21460-7a9841c8\Dolphin.exe
```

SHA-256: `7a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2`.
The [release record](https://dolphin-emu.org/download/release/5.0-21460/) identifies
source revision `a9544510468740b77cf06ef28daaa65fe247fd32`.
The runner creates this installation once from the supplied Dolphin folder,
excluding its `User` directory and `portable.txt`, then pins all 2,341 files in
an adjacent manifest. Every subsequent run verifies the entire installation
before launch and after its owned process closes. Missing manifests or changed
installation contents are failures, not permission to silently recreate them.

Each new trial under `local/gdb-r21/TRIAL` has:

- A fresh `User` directory explicitly selected with `-u`, generated settings and
  a new copy of the original pinned memory card.
- Its own `input.dtm`, `initial-config`, result, RSP packets and progress log.
- Separate working and temporary directories. Only the launched child inherits
  its trial `TEMP`/`TMP`; the launcher restores its environment immediately.
- Copies of the exact executed runner and support file, with hashes in the result.
- Installation, external-cache/config and firewall snapshots before/after.

The [pinned user-path source](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/UICommon/UICommon.cpp#L285)
selects an explicit user directory before the registry/portable/default-location
branches. [FileUtil](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Common/FileUtil.cpp#L836)
derives Dolphin configuration, cache, shader-cache, save and other user paths
from that root. Runtime hashes of the default roaming configuration and a
snapshot of Dolphin's registry selection supplement this source inspection.

This does **not** isolate every host write. NVIDIA DXCache metadata changed during
`stable-01`; the timing alone does not prove Dolphin was the sole writer.
The stable installation, default Dolphin configuration/registry and original
save were unchanged. External cache inspection is bounded to 5,000 files per
listed location and retains truncation/read errors. No process-level write trace,
driver-cache isolation or cold-host performance equivalence is claimed.

## Binding, firewall and focus

Windows reported this process's listener at **`0.0.0.0:55121`**, matching
[the pinned GDB stub's `INADDR_ANY`](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/PowerPC/GDBStub.cpp#L1062).
The client remains Windows-local at **`127.0.0.1:55121`**. These facts are distinct:
localhost connection does not make the listener loopback-only. The stub closes
its listening socket after accepting its single client. The runner captures the
listener address and owning PID **before** connecting and rejects another owner.

The firewall snapshot initially contained 70 enabled inbound Allow rules for
older Dolphin paths, and none for the new stable path. After `stable-01`, two
Public-profile Block rules (TCP and UDP, any port) existed for the stable path.
The probe executed only firewall queries, and the user reported leaving the
prompt untouched. The exact moment/cause of those rules' creation is unmeasured;
do not reinterpret them as an agent-applied or explicitly approved policy change.

[Microsoft documents](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall/rules)
that traditional application rules use the full executable path, that prompt
responses can create block rules, and that explicit block rules take precedence
over allow rules. A stable path permits a persistent rule to apply to future
processes. Broad allowances for earlier copied executable paths do not establish
an allowance for this one. Do not delete existing rules, click a broad Allow
prompt, or disable the firewall as part of routine R21 reproduction.

No system firewall change was needed for the tested local debugger
connection. Any later change requires user approval after an exact scoped rule,
conflict inspection and rollback have been prepared. A loopback-scoped allowance
would not override a conflicting explicit block; do not assume adding one fixes
an unmeasured problem. The exact same two block rules persisted across both later boots, with no
additional rule changes. Windows Security remained visible, so disappearance of
the original prompt or complete suppression of all future notifications is not
claimed. Local connection and capture succeeded with these block rules present.

The runner sets `Interface/PauseOnFocusLost=False` and
`Input/BackgroundInput=True`, using the
[pinned settings names](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/Config/MainSettings.cpp).
V4 sets `AutoUpdate/UpdateTrack` to the empty string, matching
[the updater's Never Auto-Update choice](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/DolphinQt/Updater.cpp#L96).
Foreground PID and relevant window titles are sampled at phase boundaries;
this does not reconstruct every focus change or user interaction.

## Reproduction and operational guidance

Use a new trial name every time. Run one probe at a time on port 55121. Never
close unrelated Dolphin processes or reuse an accepted trial directory.

```powershell
& .\research\target-test\scripts\run_gdb_stable_probe_v4.ps1 -Trial stable-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-calibration-v3.dtm -MaxSeconds 600 -StopWaitSeconds 120 -Count 8 -PauseMs 0
```

The executable stays at the stable path; the actual launch uses `-d -u` with the
new trial's user directory, original ISO and that trial's movie. Exact arguments
are retained in `result.json`. `progress.jsonl` is written immediately with UTC
timestamps for preparation, launch, listener observation, debugger connection,
scene navigation, each capture tick, cleanup and result publication. RSP sends
and replies also retain timestamps outside the sample comparison.

```sh
.venv/bin/python -B research/target-test/scripts/audit_stable_probe.py stable-01 stable-02 stable-03
```

An eight-tick equality result qualifies only this bounded setup comparison.
Longer observer controls, full snapshot closure, cross-core/build comparison,
completion and standalone simulation remain separate R21 gates. The resumed
[transition experiment](transition-validation.md) also passed: stable neutral240
matches all earlier extended neutral fields, and two stable action160 runs match
under 0/100 ms pauses. The longer rejected action attempt remains preserved.

## Future sessions

Keep this executable path stable. Reusing it means reusing only the installation,
never a prior trial's user directory or mutable files. If source files are gone,
the existing installation plus its manifest can still be used; the supplied
source Dolphin folder is needed only for first installation. The ISO, original
save and movie remain required. The runner refuses occupied port 55121, existing
trial names and changed installation/save hashes. Preserve failures for review.

In WSL, Windows launches may require the environment's escalation mechanism.
Prefer the scoped approval for the exact V4 script where available; it does not
authorize firewall administration. No dependency installation is needed for the
Python auditors, which use the repository `.venv`. Exact executed copies and
local assets are ignored by Git, so a new checkout alone is insufficient.

If a future prompt appears, first read `progress.jsonl`: successful
`debugger_connected` followed by scene/capture progress distinguishes an
obstructive desktop prompt from a blocked experiment. Do not infer that a prompt
needs an Allow click. For this corpus, the captured states matched while the
prompt was untouched and Dolphin lacked focus. Investigate any new timeout at
its recorded phase before changing firewall or guest-input settings.

## Subsequent save/load automation finding

[The modern state-transport experiment](state-transport-validation.md) reused this
same installation for three fresh neutral100 preludes, all equal to accepted
samples. Its owned-window UI Automation helper leaves firewall prompts untouched.
Save/load UI work waits while GDB owns the stop; releasing it with `s` can move the
snapshot away from the declared boundary. Transport V3 confirms a saved PC restore,
but exact-boundary snapshot/replay remains unqualified. Do not replace ordinary
V4 capture with that diagnostic runner or treat a menu return/file as snapshot
acknowledgement. The follow-up records Windows PowerShell helper/JSON pitfalls,
exact commands and the next phase-alignment experiment for future sessions.


## Exact-boundary replay and current firewall history

[The phase-aligned follow-up](phase-replay-validation.md) now restores completed100
and reproduces a post-save X suffix twice against a fresh uninterrupted control.
Use its versioned protocol for that bounded state experiment; ordinary capture
continues to use stable V4. The next validation is a fresh delayed replay boot.

Current firewall observations supersede the historical Block-rule description
only for later host state: Block at15:20:36Z became Public TCP/UDP Allow by15:32:42Z,
before the first state trial. These existing any-address/any-port rules persisted
across later launches; actor/time of change are unobserved, and the agent made no
firewall mutations. Earlier successful captures with Block rules remain accepted.
Rule persistence across a fixed executable path is observed; a need for allowance
is not established. The listener remains0.0.0.0:55121. Do not apply or remove
system rules automatically or assume these are narrow loopback rules.

## Validated state-UI logging follow-up

[Held replay validation](held-replay-validation.md) records a file-sharing race in
the old whole-array UI log and its validated append-only JSONL replacement. Use
new V3 held runner with its archived V2 owned UI helper and V1 logging module for
checkpoint130. Preserve accepted V4/phase100 runners; migrate them only through
a new version and fresh validation. This is an automation improvement, not
broader observer or simulator qualification. The fresh100ms checkpoint100 repeat
and held130 release replay both pass all retained fields.


## Reuse in future R21 sessions

The fixed installation is viable for bounded unattended research with fresh
per-trial user directories. Successful corrected-route captures now repeat across
fresh boots with0/100ms observation pauses; see [completion validation](route-completion-validation.md).
Use V4 for the accepted eight-tick/transition fixtures, the versioned aligned
runner for the corrected full route, and the endpoint runner only for its stated
observation control. Existing accepted versions and trial names remain immutable.

Before launching, read [the current handoff](r21-handoff.md), reconcile any existing
Dolphin process, and verify the indexed reports and their evidence hashes. A
listener query alone is insufficient because the debugger listener closes after
accepting a client. Keep the same2341-file installation manifest and executable
hash, with a fresh process, explicit `-u`, copied save, initial settings, movie,
working directory, temporary directory and evidence directory on every trial.
Archive the executed runner/support and retain timestamps for launch, listener,
debugger connection, navigation, capture, export and process closure.

Keep `PauseOnFocusLost=False`, `BackgroundInput=True` and an empty update track.
These settings and successful progress while unfocused support unattended use in
this configuration. Do not dismiss firewall prompts as part of the procedure.
No Windows Security title was detected in sampled checks for the two full-route
trials; that is not continuous proof of prompt absence. Earlier prompt-untouched
captures demonstrate that allowance was not necessary for those bounded runs.
Existing Public Allow rules persist for the stable path, but this does not prove
an allowance is necessary or that changing it would be harmless.

The Windows client remains127.0.0.1:55121; the owned listener actually binds
0.0.0.0:55121. Never describe it as loopback-only. Any system firewall change still
requires explicit approval, inspection of conflicting blocks and an exact rollback.
The source save, installation, default Dolphin configuration and registry checks
pass in the full-route repeats. NVIDIA DXCache metadata still changes outside
`-u`; this is neither full host-write isolation nor a cold-cache experiment.
Preserve these limitations when reusing the automation in another session.
