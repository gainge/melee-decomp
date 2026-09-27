# Silent host audio validation — 2026-09-13

`null-audio-01` completed a fresh isolated 240-tick neutral trial. Every retained
sample field equals `stable-neutral-01`, including raw/conditioned input histories,
fighter state, RNG, pointers and padding. HUD activation remains tick 124 and the
first timer increment remains tick 125. The owned runtime is closed.
The [report](experiments/null-audio-validation-v1.json) preserves the packet audit,
settings, runtime/source identities and evidence hashes. All 100 tooling tests pass.

## Exact setting for the pinned build

Use this value in a new trial's `Dolphin.ini`:

```ini
[DSP]
Backend = No Audio Output
```

The queued suggestion `Backend = Null` is not the recognized value in Dolphin
5.0-21460. At its pinned source revision
`a9544510468740b77cf06ef28daaa65fe247fd32`,
[`MainSettings.h`](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/Config/MainSettings.h)
defines the null backend name as `No Audio Output`.
[`AudioCommon.cpp`](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/AudioCommon/AudioCommon.cpp)
maps that name to `NullSound`; an unknown name falls back to Cubeb on Windows.
This bad-spelling outcome is a source finding, not a deliberately executed trial.

Both initial and persisted trial configuration retain `No Audio Output`. Audio
file logging contains both sound-stream shutdown messages and no unknown-backend,
initialization-fallback or stream-error message. This is source-backed selection
evidence; the runtime C++ object type and acoustic output were not directly measured.

The new [runner](scripts/run_gdb_null_audio_v1.ps1) preserves the original V4
capture logic. It adds the backend setting, audio diagnostic logging and an
existing-Dolphin-process check. Apart from the new backend and trial card path,
the complete initial Dolphin configuration matches the accepted control.
`DSPHLE`, `DSPThread` and `EnableJIT` remain equivalent to the control. Silent
host output does not remove emulated DSP processing.

## Bounded acceptance and reproduction

This validates one fresh neutral240 capture with the combined backend/logging
change. It has no terminal result to compare. Non-neutral actions, full-route
results and fresh pause repeats with this setting remain outside the evidence.
Use the new runner for this supported capture; migrate other runners only in new
versions with equivalent fixture comparisons. The old runners, fixtures, save and
2,341-file stable installation remain unchanged.

```powershell
& .\research\target-test\scripts\run_gdb_null_audio_v1.ps1 -Trial null-audio-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-calibration-v3.dtm -Count 240 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
```

```sh
.venv/bin/python -B research/target-test/scripts/audit_null_audio_v1.py null-audio-new-01
.venv/bin/python -B research/target-test/scripts/build_null_audio_report_v1.py null-audio-new-01 --output /tmp/null-audio-report-new.json
```

Use a fresh trial/report name and reconcile existing Dolphin processes first.
No prompt or firewall rule was changed. The actual listener remained
`0.0.0.0:55121` with a Windows-local client. Existing Public Allow rules stayed
unchanged, and NVIDIA DXCache metadata changed as in earlier trials. Default
Dolphin configuration and registry were unchanged. This is not a performance,
full observer-parity or full-state qualification; R21 remains in progress.

## Later full-route comparison

Two [primary-joint capture trials](joint-bindings-validation.md) now complete the
successful route with `No Audio Output`, audio logging and added joint reads.
All original retained fields, packet exchanges and full result exports match the
accepted route, and the new joint records repeat at 0/100 ms pauses. This extends
silent-output evidence to that combined intervention; it does not isolate each
change or establish throughput. The neutral240 report above remains unchanged.
