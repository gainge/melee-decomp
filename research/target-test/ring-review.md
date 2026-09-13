# R21 ring and gameplay capture review

Independent source review of the next iteration after the single-slot transport
failure. No emulator was run for this review. The existing
[boundary report](boundary-probe.md) and [design review](boundary-design-review.md)
remain the runtime evidence and acceptance gates. These recommendations do not
establish gameplay parity or instrumentation nonperturbation.

## Safe normal-Pichu capture

Use relocated C symbols/accessors in the writer; original absolute addresses from
the Lua map are invalid for an independently linked instrumented executable.
Keep record field widths explicit even when serializing every value into a u32.

| Domain | Source and field | Width / meaning |
| --- | --- | --- |
| Scene | `gm_GetCurrentGameMode()`, `gm_GetCurrentSceneIndex()` | Normal Target Test major 15, gameplay minor 1; necessary but insufficient for object validity |
| Match | `gmVs_GetSceneController()->state.unk_0`, offset 0 | u8 phase: 0 during match, 1 ending/frozen, 2 score calculation, 3 finished |
| Match | `state.pauser`, +1 | s8; preserve signed semantics |
| Match | `state.terminate_match`, +6; `is_singleplayer`, +7 | u8 flags |
| Match | `state.match_result`, +8 | u8 `MatchOutcome`; sticky until next match |
| Match | `state.match_over`, +0xE | u8 result-export guard; not synonymous with phase |
| Timer | `state.frame_count`, +0x24; `timer_seconds`, +0x28 | u32 |
| Timer | `state.unk_2C`, +0x2C | u16 subframes; do not include neighboring +0x2E halfword |
| Stage | `stage_info.flags`, +0x84; `grkind`, +0x88 | flags and ground kind; expected Pichu ground kind 56 |
| Targets | `stage_info.x6D2`, +0x6D2; `x6D4`, +0x6D4 | s16 initial and remaining; expected initialized count 10 |

Sources: [match types](../../src/melee/gm/types.h#L1252),
[match accessor](../../src/melee/gm/gmvs.c#L63),
[stage types](../../src/melee/gr/types.h#L59),
[target creation/decrement](../../src/melee/gr/ground.c#L2444).
Target destruction decrements `x6D4` and sets flags bit `0x20` at zero.
Outcome 6 is a bonus-stage-end category, not by itself proof of successful target
completion. Phase 0 can persist when LRA+Start ends the match. Capture phase,
outcome, termination and target fields together, and retain eventual scene-exit
result as a separate future gate. See [outcome enum](../../src/melee/gm/forward.h#L119).

For player 0, read `Player_GetPtrForSlot(0)` and inspect `transformed[0]` (+0xC)
before indexing `player_entity[2]` (+0xB0). Reject values greater than 1.
`Player_GetEntity(0)` itself does not validate this index. Player state (+0) and
character kind (+4) should be retained diagnostically; the declaration describes
state 2 as in-game, including dead. Pichu's CSS character kind is 24 while the
fighter kind is 23. Do not confuse them.
Sources: [player layout](../../src/melee/pl/player.h#L15),
[safe slot accessor](../../src/melee/pl/player.c#L101),
[unchecked entity accessor](../../src/melee/pl/player.c#L1034).

Before following pointers, check four-byte alignment and that the entire object
fits in MEM1 (`0x80000000 <= p`, `p + size <= 0x81800000`, without integer overflow).
Then check:

1. GObj size 0x38; classifier at +0 (u16) is `HSD_GOBJ_CLASS_FIGHTER` (4),
   `user_data_kind` at +7 (u8) is 4, and `user_data` at +0x2C passes Fighter bounds.
2. Fighter size follows the actual build's `sizeof(Fighter)`; its `gobj` at +0
   points back to that GObj and `player_id` at +0xC (u8) is 0.
3. Fighter kind +4 is Pichu for this fixture; controller index +0x61A (u8) identifies
   the conditioned pad slot. Capturing pad 0 is only equivalent when this is 0.

These are structural validity checks, not a proof that an arbitrary stale heap
address cannot resemble a Fighter. Record spawn number (+8) and pointer identity
as diagnostics, mark each validity domain separately, and qualify initialization,
death and scene exit independently. Invalidity must not look like a valid fighter
whose gameplay values happen to be zero. A transport-only menu trial can accept
an explicitly invalid fighter domain; an active-Pichu fixture must reject it.
Sources: [GObj layout](../../src/sysdolphin/baselib/gobj.h#L13),
[fighter construction](../../src/melee/ft/fighter.c#L846),
[fighter classifier](../../src/melee/ft/forward.h#L13),
[fighter layout](../../src/melee/ft/types.h#L1127).

## Small transport correctness fixtures

Exercise the actual Lua reader with a mocked guest-memory API, rather than only a
Python reimplementation of its arithmetic. These cases test meaningful failures
that the prior menu experiment could not cover:

| Fixture | Required result |
| --- | --- |
| Empty ring / duplicate head | No fabricated record; repeated poll yields nothing twice |
| Several publications between polls | Drain every retained sequence exactly once, in order |
| Physical slot wrap | A batch crossing the final slot drains continuously |
| Capacity boundary | Exactly capacity unread records succeeds; capacity+1 is explicit overflow, with expected/head/slot context |
| Torn head or slot | Odd/inconsistent markers or footer reject acceptance; bounded retry, never unbounded polling |
| Overwrite during copy | Mutation between marker reads rejects the copied payload; do not emit a partially accepted batch as fully continuous |
| Head advances during drain | A finite head snapshot drains its prefix safely; later records wait for the next pass |
| Unexpected rewind | Reject outside an acknowledged restore; do not silently rebase |
| Restore | New host epoch, coherent restored anchor, no historical restored entry mislabeled as new execution |
| Sequence limit | Explicitly tested supported rollover, or a hard stop before wrap; zero must not mean both empty and committed |

For modular sequence arithmetic, state the ambiguity horizon. With u32 even
sequence values advancing by two, signed-half-range ordering cannot disambiguate
arbitrarily long reader absences or unknown rewinds. An explicit bounded-run stop
before numeric wrap is acceptable for this experiment if tested and documented.
Physical ring wrap must still work; it occurs routinely and is a different case.

A load callback acknowledges a state load but does not prove that the first
subsequent Lua observation precedes every resumed gameplay tick. If the reader
anchors to that first observation, label it a host-observed anchor and test the
suffix after it. To claim the exact first post-restore tick, establish the saved
sequence inside the actual state or pause/coordinate capture and load so the
anchor is known; never infer it from the time the host requested SaveState.

## Bounded validation order

First reproduce fresh boot and menu navigation while measuring maximum backlog
and per-poll drain count, retaining explicit rejected context. Next require normal
Pichu scene/ground/fighter/controller validity and coherent active-match records.
Then qualify acknowledged same-build restore with equal consumed input and compare
neutral suffix gameplay projections, excluding transport sequence, host epochs,
diagnostic addresses and timing counters. Separate observation validity from
input-scheduling validity: equal host pulse requests do not prove equal consumed
inputs. Only then expand to input-sensitive branches, completion and separately
controlled nonperturbation comparisons. A lossless ring is a transport result,
not an accepted standalone simulation or throughput result.

## Independent audit of the executed ring fixtures

The following audit read preserved artifacts under ignored `local/ring-r21/` with
repository `.venv/bin/python`; it did not run the emulator. It recomputed hashes,
compared the complete 64-word arrays directly, checked every accepted sequence and
commit footer, and matched every neutral/branch artifact record to its source
trace row. Thus this section reports executed evidence, unlike the requirements
above. The hashes below identify the exact logs audited:

| Local trace | SHA-256 |
| --- | --- |
| `gameplay-and-restores.jsonl` | `33a313a4f1719a93f6b9a43e469f2639ee723d9346f973c18cfb75977222f63c` |
| `output-cadence.jsonl` | `8016b9611f4ba332037dbf08b56e07e187748e9b9f6d1d0b66a4d8acf25973a6` |

Gameplay/restores contains 13,925 boundary records and no error events. Counts
by host epoch 0 through 8 are 3,466; 602; 602; 2,794; 134; 134; 134; 134; 5,925.
Epoch 0 starts at sequence 2. Each restore epoch anchors at 5774 and its first
accepted record is 5776. Every subsequent record advances by exactly two within
its epoch; every header equals its even commit footer with TTB2/schema 2/64-word
length. The maximum reported drain batch is two. Extra records outside the
bounded comparison windows were included in the continuity audit.

Output-cadence contains 4,489 unique boundary records: 4,009 ordinary boundary
events plus 480 records embedded in the four deferred `trace_trial_end.records`
objects. The two immediate trial objects repeat already emitted records; their
240 entries match those ordinary events exactly and were not counted twice.
Epoch 0 through 6 counts are 224; 123; 122; 123; 123; 123; 3,651. All epochs obey
the same sequence/commit checks, there are no error events, and maximum batch is
two. The second fresh boot has only 224 records before an acknowledged same-build
load; it is not an independent fresh initialization of Target Test.

Every gameplay record in both logs has major/minor 15/1, ground kind 56, initial
and remaining target counts 10, fighter-valid flag 1, fighter kind 23, phase 0,
outcome 0, match-over 0 and transformed index 0. These values support a normal
active Pichu fixture. They do not exercise target destruction, match termination,
death/teardown or completion export.

Recomputed bounded comparisons agree with all three summary files:

| Fixture | Verified result |
| --- | --- |
| Neutral restores | Three directly equal arrays of 600 records, sequence 5776–6974 and match frames 625–1224 |
| A1/B1/B2/B3/A2 | Five 120-record arrays, sequence 5776–6014 and match frames 625–744; A1 equals A2, B1 equals B2 equals B3 |
| Immediate/deferred output | Six 120-record arrays at those same ranges; one immediate and two deferred per input directly equal, also matching their corresponding A/B arrays |

Neutral-600 hash is
`afc17d30cdda603f5d9a0185e1a98431a969fa4fe16590ec4df472bbfb78dfc4`.
Neutral-120 hash is
`550356d87ca89df7c7ab7490b7ab579827dae13b99b649674bb3cf716f19cc6a`;
held-X-120 hash is
`75a018fd401f27e305ef9cef32b0935d806981632cd8769cf2dea7fcfcfafe3b`.
These use SHA-256 of Python `json.dumps(words, sort_keys=True)` encoded as UTF-8.
The A/B fighter word ranges differ on all 120 ticks. Conditioned pad buttons are
0 throughout A and 1024 throughout B; B visits action IDs 14, 24, 25, 29 and 42,
while A remains at 14. This is an input-sensitive result rather than only equality
of a timer or static observation.

The summary claims are supported within their stated bounds. Retain these limits:

- Equality covers the copied schema, not all gameplay memory or complete snapshot
  closure. The reader's restore anchor is host-observed; exact first execution
  after load still needs the anchor qualification described above.
- The C writer and Lua memory capture remain enabled in both output modes.
  This tests output cadence only, not writer-off nonperturbation or parity with
  the original matching executable.
- The executed writer does not record controller index, pauser, termination flag,
  spawn number or player state. Its structural fighter checks are stronger than
  the initial prototype but do not satisfy every proposed validity-domain field.
  Pad 0 is the captured conditioned input; broader controller-routing validation
  remains open.
- Target counts are serialized by unsigned halfword reads in this build. All
  observed values are 10, so signedness does not alter these comparisons; negative
  or invalid target count semantics have not been qualified.
- Maximum observed batch two is evidence for these sessions, not a bound on
  future scheduling. Runtime continuity exercises physical slot wrap repeatedly;
  it does not itself exercise capacity overflow or numeric sequence wrap.
