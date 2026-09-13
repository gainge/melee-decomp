# R21 completed-boundary restore and suffix replay — 2026-09-12

## Accepted bounded result

Saving at completed tick100 now restores exactly to `801a4ff0`, and a post-save
X-input suffix replays twice with every retained field equal to uninterrupted
control. This resolves the specific direct-UI save phase failure documented in
[the previous transport experiment](state-transport-validation.md). R21 remains
**in progress**: this is one checkpoint and one bounded action suffix, not full
snapshot closure or observer qualification.

[The immutable report](experiments/phase-replay-validation-v1.json) records commands,
script/settings/executable/state/movie hashes, actual packet ranges, UI completion,
checkpoint and suffix comparisons, isolation diagnostics and firewall history.
All three new trial processes and their owned UI helpers are closed. Earlier
accepted evidence and scripts remain unchanged, including the rejected transport
attempts and their explanations.

| Trial | Captured work | Result |
|---|---|---|
| `phase-alignment-01` | Neutral100; save at predecessor; advance to next-tick start and load | Exact completed100 PC and every retained checkpoint field restored; neutral100 matches accepted prefix. |
| `state-edge-control-01` | Fresh uninterrupted140 with new movie | Raw X press126, hold127–135, release136; full packet/input/gameplay audit passes. |
| `state-edge-replay-01` | Prelude100; initial101–140; restore/replay101–140 twice | Both full retained checkpoints equal; initial and both replay suffixes match all140 control samples when paired with their shared prelude. |

The replay trial retains100 prelude rows and three distinct40-row suffix arrays
(220 observed rows). Reusing the same100-row prelude in each audit view is explicit;
it is not counted as three independent boots. No retained sample fields, padding
or pointers are excluded. The driver compares each replay row immediately and
stops at its first mismatch; comparison to the separate uninterrupted control is
performed by the post-run packet auditor.

## Exact phase and acknowledgement

The original DOL SHA-1 remains
`08e0bf20134dfcb260699671004527b2d6bb1a45`. Its instruction at `801a4fec` is
`90190008`, `stw r0,8(r25)`, the final eligible-counter store on this tested path.
The following `801a4ff0` instruction is the accepted `481d924d` call to
`HSD_PerfSetCPUTime`.

1. Stop at `801a4fec` on tick100 and verify instruction plus counters `(100,99,99)`.
2. Install the explicit `801a4ff0` breakpoint; invoke the owned Dolphin save menu.
   After five seconds it remains pending at the predecessor with no state file.
3. Send RSP `s`; verify the actual stop at `801a4ff0` and counters `(100,99,100)`.
   Wait for the helper's completion record and the final state/companion movie.
4. Read the declared checkpoint. Advance away, invoke load, release its queued
   work, acknowledge menu completion and read the checkpoint again.

The checkpoint includes the GDB `g` register payload, PC, counters, route, RNG,
full PadLib structure, all five raw-queue slots (240 bytes), all four ports of
master/copy/game pad layers, and every previously retained player/stage/target/
match/GObj/fighter/control field. Each read is matched to its actual RSP reply.
No guest memory or register writes are issued. This remains a declared retained
checkpoint, not an exhaustive serialization of every emulated register or byte.

The [pinned JIT implementation](https://github.com/dolphin-emu/dolphin/blob/a9544510468740b77cf06ef28daaa65fe247fd32/Source/Core/Core/PowerPC/Jit64/Jit.cpp)
enters compiled code in `SingleStep`; its compilation path limits block size to1
under the relevant stepping/debugging conditions. Reusing compiled code is a
plausible explanation for the earlier larger advance, but no cache trace was
collected to prove that cause. An assumed one-instruction/four-byte step is not
part of this protocol: explicit instruction, stop-PC and checkpoint comparisons
establish the observed boundary.

The [new phase runner](scripts/run_gdb_phase_alignment_v1.ps1) and
[replay runner](scripts/run_gdb_phase_suffix_v1.ps1) retain the stable installation,
fresh `-u`/save/movie/work/temp directories and background settings. They use the
unchanged [owned-window helper](scripts/r21_state_ui_v1.ps1). Every save/load helper
has a separate log in the replay trial; each generated undo movie is archived
before the next load. The source input, saved state and companion movie retain
their recorded hashes through both replays.

## Movie cursor and host bookkeeping

`pichu-state-edge-v1.dtm` changes only20 neutral records beginning at zero-based
poll3980 in the accepted navigation movie. The prior local mapping predicted
press125/release135. Actual consumed-input evidence instead gives **press126 and
release136** in the uninterrupted control and all three suffix captures. Keep
that one-tick discrepancy documented; do not alter the movie or relabel its raw
records to fit a scheduling estimate. The movie recipe remains a candidate recipe;
the report supplies its measured qualification.

The post-save edge, conditioned input/history audit and exact suffix equality
provide bounded evidence that replay resumes the correct input sequence. A
neutral-only suffix would be weaker evidence for movie-cursor restoration. Saved
Movie prefix inspection and companion hashes are also retained. Full decompressed
state payload hashes are not used as a gameplay oracle; all host/backend state
has not been decoded.

The host runner explicitly starts each suffix at logical tick101 and manages
breakpoints, reference rows, packet ranges, UI helper sequence numbers and evidence
buffers outside the emulator snapshot. It preserves all arms instead of rewinding
its evidence. The GDB connection stays open within a trial. No cross-process or
cross-build state interchange is accepted by this experiment.

## Firewall and isolation findings

The Windows-local client remains `127.0.0.1:55121`; the actual listener remains
`0.0.0.0:55121`. No firewall prompt was touched and no firewall changes were made
by these runners. No Windows Security title was seen in their sampled diagnostics;
this is not continuous screen observation.

A historical host change is now explicit: the last earlier transition snapshot
at `15:20:36.6821686Z` had Public inbound TCP/UDP **Block** rules for the stable
executable. Before the first state trial, at `15:32:42.2845059Z`, the corresponding
rules were **Allow**, with any local/remote address and any port. The actor and
exact change time are unobserved. Those Allow rules persisted across the subsequent
fresh processes, including the new phase/control/replay trials, unchanged within
each trial. This supports path-rule persistence across launches; it does not prove
that an allowance was necessary, because the earlier accepted captures already
progressed with Block rules and the prompt untouched.

These existing rules are broader than loopback debugger traffic, and the listener
is not loopback-bound. Do not treat this as a narrow firewall configuration or
change the rules automatically. System firewall changes still require explicit
approval. Default Dolphin configuration/registry, the original save and the
2,341-file stable installation remained unchanged; shared NVIDIA DXCache metadata
changes remain outside complete user-directory isolation.

## Reproduction and verification

Use fresh names and sequential launches from the Windows repository root:

```powershell
& .\research\target-test\scripts\run_gdb_phase_alignment_v1.ps1 -Trial phase-check-next -Connected -FixedRTC -CPUCore 1 -Count 100 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_stable_probe_v4.ps1 -Trial edge-control-next -Connected -FixedRTC -CPUCore 1 -MovieName pichu-state-edge-v1.dtm -Count 140 -MaxSeconds 600 -StopWaitSeconds 120
& .\research\target-test\scripts\run_gdb_phase_suffix_v1.ps1 -Trial edge-replay-next -Connected -FixedRTC -CPUCore 1 -MovieName pichu-state-edge-v1.dtm -Count 100 -MaxSeconds 600 -StopWaitSeconds 120
```

In the last command, `Count100` is the initialization/checkpoint budget; the runner
then captures three40-tick suffixes. The retained movie and pinned local runtime
are required; a clean checkout alone is insufficient. To reproduce the movie
bytes under a new name, use the unchanged `make_transition_movie.py` with the
accepted neutral base, `--poll 3980 --count 20`; the existing output must remain
untouched.

```sh
.venv/bin/python -B research/target-test/scripts/audit_phase_alignment_v1.py phase-alignment-01
.venv/bin/python -B research/target-test/scripts/audit_phase_suffix_v1.py state-edge-replay-01 state-edge-control-01
.venv/bin/python -B research/target-test/scripts/build_phase_replay_report_v1.py --output /tmp/r21-phase-replay-review.json
.venv/bin/python -B -m unittest discover -s research/target-test/scripts -p 'test_*.py' -q
.venv/bin/python -B research/target-test/scripts/validate_research.py
```

All63 tooling tests pass. New tests reject changed queue/register metadata, extra
checkpoint reads and incomplete queues. Audit views preserve original files and
explicitly select actual packet ranges, normalizing hexadecimal letter case when
matching bytes. The report builder refuses an existing output file. Use new
versions for changes to these now-pinned runners/auditors.

The session's sandbox changed to read-only during this follow-up. Windows launches,
new research files and temporary audit/test projections consequently needed sandbox
approval. This is separate from firewall approval; no system-firewall action was
requested or applied.

## Next bounded R21 step

Repeat the final replay runner from a fresh boot with `-PauseMs 100`, a fresh trial
name and the same movie. Audit both restores and all three suffixes against the
accepted uninterrupted control, then compare all retained checkpoint/suffix fields
with `state-edge-replay-01`. Preserve the shortest difference if it fails. This
will test the new replay setup under a separate process and observation-delay arm.

After that passes, add a newly versioned checkpoint during held X/airborne motion
(e.g. tick130), preserving the old checkpoint100 corpus. General snapshot closure,
target destruction/completion, observer nonperturbation, cross-core/build behavior,
standalone fidelity and throughput remain separate open gates. R22/R24 and the
provisional Captain Falcon native pilot are unchanged.

## Fresh repeat and held/observer follow-up

[Held replay validation](held-replay-validation.md) accepts a fresh100ms repeat of
checkpoint100 and a held-X/JumpF checkpoint130 with both restored suffixes matching
control. It preserves the prior UI-log race rejection and documents the tested
JSONL fix. [Observer validation](observer-validation.md) adds140 equal common-field
rows with one gameplay stop site versus five. These results do not complete
observer, arbitrary snapshot, successful target completion or simulator gates.
