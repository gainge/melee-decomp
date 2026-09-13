# R21 observation boundary design review

Source review against revision `800752fd81d8d6765fc2dc48584e3ded7f353289`.
This review specifies acceptance gates; it does not report a newly executed
instrumented build. The [Lua timing analysis](lua-timing-analysis.md) explains
why repeated poll observations cannot establish a completed gameplay boundary.

## Placement and record contract

Insert a preallocated record writer in `gm_801A4D34` immediately after both scene
counter updates and before `HSD_PerfSetCPUTime`. This executes once per consumed
queued tick, after `HSD_GObj_RunProcs`, before debug thread checks, scene-break
handling and rendering. Name the phase **post-GObj/post-counter, pre-render**;
it is not an entire rendered frame or proof that all later game mutations have
finished. Source: `src/melee/gm/gmscene.c:303–382`.

The scheduler resolves its deferred object/procedure removals and priority
changes within its callback loop before returning. This supports this particular
boundary, without claiming there are no other deferred subsystems.
Source: `src/sysdolphin/baselib/gobj.c:88–145`.

Use a bounded ring of fixed-width guest words. Include format/version, record
size, independent sequence, unconditional/eligible/render counters, scene mode,
match phase, and validity bits alongside copied gameplay values. Record input
state actually consumed/conditioned by this tick separately from the host's
requested controller tuple. Preserve integer float bits. Avoid allocations,
formatted output, file I/O, RNG calls or mutable gameplay helper calls in the
writer. Capturing current pointers is useful diagnostically but does not make
their numeric values portable identities.

Every slot needs an explicit in-progress/committed protocol. A reader checks the
slot marker, copies its payload, then checks the marker again; accept only an
unchanged committed sequence matching the requested slot. Inspect compiled PPC
stores to establish the compiler preserved invalidation → payload → commit
ordering; a plain phase flag or an assertion that C `volatile` means a complete
cross-thread publication protocol is insufficient. Ring metadata must also be
read coherently. Bound retries, detect overwrite and gaps, and reject unexplained
rewinds. Guest capture and Lua reading may occur at different times: the record
must contain the values rather than merely point to later-changing objects.

This establishes stability of the copied payload, not atomicity of every source
field against interrupt-driven activity. Treat raw pad queue/performance fields
as scheduling diagnostics unless their interrupt consistency is separately
established. The gameplay scheduler itself is stopped while its writer executes.
The eligible scene counter can remain unchanged on paused/ineligible ticks; use
the independent record sequence for transport continuity instead of deduplicating
by that counter. Rendering and later scene-exit export require separately named
records if those phases become part of the oracle.

## Link addresses and artifact identity

The generated `build/GALE01/ldscript.lcf:1–30` lays text, data, BSS and small-data
sections consecutively, aligned within a group beginning at `0x80003100`.
`__ArenaLo` is derived from the resulting small-data/stack layout. Additional
instructions and ring storage can therefore move globals, function pointers,
stack and heap locations. Do not use original absolute addresses from
`config/GALE01/symbols.txt` as instrumented addresses, even if names contain an
original hexadecimal address. A nonmatching instrumented DOL must have its own
hash and must never replace the matching baseline artifact.

Generate a Lua address module from the **actual instrumented ELF or linker map**.
`configure.py:77–79,228,266–268` supports `--map`;
`tools/project.py:875–922` creates `<name>.elf.MAP` for that link. Require a
unique resolved symbol and valid section/range/size for each exported address.
Local names may repeat: `config/GALE01/symbols.txt` contains several local
`vs_enter_data`/`vs_exit_data` symbols, so name-only lookup must reject ambiguity
or include the owning object. Prefer one uniquely named global record symbol
and self-describing header when Lua need only consume the record.

Bind generated addresses to the ELF/DOL hashes, instrumentation patch hash and
record schema. Hash/check the actual boot artifact before launch; a magic value
alone cannot verify the whole build. Compare baseline/instrumented symbol ranges
to document relocation. Guest structure offsets may remain unchanged, but assert
the record's actual compiler layout rather than assuming host packing or widths.
An extracted boot filesystem must pair the intended executable with the same
GALE01 assets and isolated save/configuration inputs.

## Savestates and comparison gates

Do not load the old baseline Pichu savestate into the instrumented build. A full
emulator state may restore executable RAM as well as stacks, pointers and mutable
data; it is not an initializer portable across these links. Start each build
through a fresh boot and normal scene initialization. New states must carry
their own executable, emulator, asset/configuration and schema identities.
Reject cross-build loads instead of trying to repair pointers.

A same-build restore also rewinds the record ring and sequence. Lua-side state
does not automatically rewind. Await the load callback, begin a new host epoch,
discard pending transport records, and distinguish restored historical records
from newly executed ticks. Repeat the same suffix before trusting branching.

Bounded gates, in order:

1. Build/disassembly/schema/address checks pass; boot identity is explicit.
2. Normal Target Test emits coherent records with expected fighter/stage validity,
   and all accepted sequences are continuous. Reject torn records, overwrite,
   unexplained rewind, invalid object lifetimes or ambiguous symbol mappings.
3. The same-build neutral suffix repeats exactly at these named boundaries.
   Add input-sensitive fixtures only after the observation-placement gate passes.
4. Test instrumentation off/on using otherwise equivalent builds and inputs.
   Distinguish a disabled writer in the same instrumented layout from the original
   matching build: the former controls writer overhead but not layout changes.
   Compare consumed input sequences, gameplay projections and eventual results;
   normalize diagnostic addresses explicitly and omit timing counters from
   gameplay equality. Poll-scheduled input requests alone are not equal tick input.
5. Validate fresh initialization, target/completion events and acknowledged
   same-build branching before measuring useful brute-force throughput.

If the unchanged baseline has no independently verified boundary, a neutral
poll-observation comparison is only supporting nonperturbation evidence. Do not
promote it to exact cross-build parity. Stop at the first failed gate and preserve
its artifacts; successful compilation or coherent records alone do not qualify
the full emulator oracle or a standalone simulator.

## Review of the first bounded implementation

Reviewed `scripts/instrumentation/boundary.inc`,
`scripts/lua/boundary_reader.lua` and `scripts/build_boundary_probe.py` after
the first runtime attempt. The run owner reports that direct DOL boot with
DefaultISO resumed baseline guest code; a locally patched ISO subsequently passed
the probe instruction check. That attempt stopped at callback ordinal 19752 with
sequence delta 4 during menu progression toward CSS. These runtime facts are
reported by the run owner, not independently rerun in this source review.

The writer uses one 64-word slot with a sequence increment of 2 per publication.
Its odd-before-write/even-after-write marker and duplicate trailing sequence,
checked before/after Lua copying, implement the intended torn-read rejection.
**Delta 4 means one intervening publication was not retained**, assuming normal
monotonic progression. The reader correctly raises an error rather than silently
claiming continuity. A single-slot buffer cannot supply a lossless trace when
several queued ticks run between polls. This result is a transport stop gate,
not evidence that the source placement is wrong or that gameplay diverged.
The reported attempt did not reach a qualified Pichu gameplay fixture.

Concrete requirements for the next bounded iteration:

- Replace the single slot with a bounded ring, coherent published head, and
  independently checked per-slot sequence/commit words. Drain all available
  sequences in order and distinguish an uncommitted slot from overwritten data.
  Size and measure capacity against actual burst/backlog observations; a larger
  buffer is not itself proof of no loss. Preserve hard failure on overflow.
- Extend the schema with match phase/outcome and explicit validity domains.
  The current words 27–29 capture match time but not phase, so they cannot
  independently establish active gameplay or an outcome transition. Words 29,
  32 and 33 are packed 32-bit reads spanning smaller fields; decode the intended
  halfwords explicitly and do not interpret unrelated adjacent bytes as counts.
- Strengthen fighter lifetime checks before claiming valid fighter data.
  `Player_GetEntity(0)` trusts `player->transformed[0]` as its pointer-array index
  (`src/melee/pl/player.c:1034–1041`); the writer tests only non-null GObj and
  `user_data`. That is weaker than the previous Lua map's bounds, transformed
  index and backlink checks. Normal gameplay mode alone does not establish all
  object lifetimes during initialization/teardown. Record invalidity instead of
  labeling every non-null pointer a valid Fighter.
- Define sequence zero/wrap and load epochs. The present reader rejects sequence
  zero, although u32 increment-by-2 eventually wraps to it. This is far beyond
  the bounded trial, but must be explicit for long-running tooling. `reset()`
  clears only its previous sequence; its next read can accept the last historical
  record restored by a savestate as if newly produced. Mark host epochs and
  restored anchors separately before testing suffix replay.
- Treat the check of one instruction at `tt_capture_boundary + 4` as a useful
  baseline-code tripwire, not a collision-resistant guest build identity. Two
  probe versions may share that instruction, and checking one word says nothing
  about later code. Verify a stable code span or explicit build fingerprint and
  the launched patched ISO/DOL hashes. Preserve the failed direct-boot evidence;
  initial boot settings alone do not prove the executable remains installed.
- Harden resume provenance before publishing reproducible build claims.
  `--resume` validates the baseline source against the repository and validates
  the two intended probe source files, but does not check the rest of the copied
  output source/configuration/tools for later changes. Its exact-prepared-build
  description is therefore stronger than its checks. Verify the full disposable
  tree against an allowlisted patch and record build configuration/tool hashes.
  Require a unique function symbol as well as the unique record symbol, and
  check record section, alignment and size against the ELF, not only its name.

The first writer also zeroes words 10–62 before rewriting much of that range.
This is understandable diagnostic scaffolding but increases guest work; neither
the source review nor the menu capture establishes nonperturbation. Preserve
compiled-store-order evidence and qualify overhead separately after transport
continuity passes. None of these follow-up requirements authorizes relaxing the
current gap stop or interpreting this attempt as gameplay/branching parity.
