# Missed static target and the timing intervention — 2026-09-12

A separately versioned movie restores the first three intended target breaks in a
bounded 180-tick comparison. [The evidence report](experiments/route-geometry-validation-v1.json)
preserves both input movies, geometry, every packet, commands and exact hashes.
The original failed movie and its [failure export](experiments/route-extent-validation-v1.json)
remain unchanged. The [full corrected route](route-completion-validation.md) now reaches successful
result export with passing fresh-repeat and endpoint controls.

## Target identity and observed sequence

T1/T2/T3 are the user's intended break order, not the stage's slot numbering.
Live item/GObj links and target joints independently resolve these stage slots:

| Intended target | Stage slot | Position/motion | Original candidate | Adjusted candidate |
| --- | --- | --- | --- | --- |
| T1 | 199 | (40, −62), static | Broken150 | Broken150 |
| T2 | 202 | (−45, −55), static lower-left | Still present180 | Broken157 |
| T3 | 208 | x=−80, rising platform | Broken167 at y≈−46.7653 | Broken168 at y≈−45.8715 |

This agrees with the user's observation that the failed forward air missed static
T2 and broke moving T3. The extended original candidate exhausted its stock at276,
returned outcome4 at277, and exported match frame152 with eight targets remaining.
That is a valid observed failure, not a successful route or proof of intended
command timing. The first two callback counts alone did not identify route order.

The geometry probe traverses the bounded live item list, checks object types and
backlinks, maps target joints to slots199–219, and retains raw item positions,
target hurt capsules, fighter hit capsules, facing and ground/air state. It samples
completed1 and85–180, plus each damaged target at callback entry. All180 shared
samples and both damage records match the original failed extent exactly.

## Timing comparison

[Repeated poll markers](poll-mapping-validation.md) identify a one-poll stride at
107→108. The original doubled-record schedule repeats source entry23 instead of
advancing to24; those idle entries hide the first visible difference until down
arrives127 rather than126.

The new movie removes precisely zero-based idle poll3945 and appends one neutral
record, preserving the header, total size and all remaining bytes in order. Its
SHA-256 is`d4bf9f0099daabd6253ac24a4188e2d84ceeb7401d9645dae500e21df1d17836`.
This is an explicit new timing hypothesis. Its runner checks the consumed button
and axis bytes against every intended source entry and stops on the first mismatch.

All intended inputs85–180 match in the adjusted capture. Every retained field
through125 equals the original. Down now arrives126; the forward-air action begins
one tick earlier, and the static target breaks157. The subsequent moving-target
break occurs168. The intervention supports a local timing explanation for the
missed static target. It does not prove every later movie poll/tick mapping, all
starting-state assumptions or a complete collision/hitlag model.

Raw completed hitbox and hurtbox snapshots are retained. Do not promote a simple
center-distance estimate to the game's full swept-collision predicate. Target hit
callbacks and counter changes establish which targets actually broke.

## Reproduction

Run sequentially with fresh names from the Windows repository root:

```powershell
& .\research\target-test\scripts\run_gdb_route_geometry_v1.ps1 -Trial geometry-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-candidate-v1.dtm -Count 180 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_route_geometry_v2.ps1 -Trial aligned-new-01 -Connected -FixedRTC -CPUCore 1 -MovieName pichu-route-aligned-v1.dtm -Count 180 -PauseMs 0 -MaxSeconds 600 -StopWaitSeconds 120
```

```sh
.venv/bin/python -B research/target-test/scripts/audit_route_geometry_v1.py geometry-new-01
.venv/bin/python -B research/target-test/scripts/audit_route_geometry_v2.py aligned-new-01
```

The [TASVideos DTM reference](https://tasvideos.org/EmulatorResources/Dolphin/DTM)
was checked against the pinned Dolphin `ControllerState` declaration. The 8-byte
layout and button/axis/connection/origin fields agree; record format alone does
not define a Melee gameplay tick. The pinned source and measured consumed queue
records remain the authority for this runtime.

Both short geometry trials are closed. No firewall prompt was touched or rule
changed; no Windows Security title appeared in sampled checks. Stable installation,
source save/default configuration checks pass. The existing wildcard listener and
external GPU cache metadata remain limitations. The full-route validation page records subsequent success and its remaining controls.
