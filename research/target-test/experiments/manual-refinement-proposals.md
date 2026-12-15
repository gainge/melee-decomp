# Proposals from the manual Ganondorf/Mewtwo (IBG) refinement

On 2026-12-15 the user asked for a hand-steered refinement of the loop's IBG record on Ganondorf/Mewtwo
(393 ticks, 4.46, [E22](record-push-log.md#e22-ganondorf-on-mewtwos-ibg-from-nothing-e18s-recipe-started-2026-12-14-0840)).
Driving `frame_beam.py` and small hand enumerations reached **373 ticks (4.13)**, matched in Dolphin
(`manual-ganondorf-mewtwo-ibg-248-01`; the 254/250 steps are registered beside it). Those runs are
tagged `agent-steered` and are diagnosis, not loop results: they must never seed or guide an
unattended search (see [course-loop.md](../course-loop.md#when-it-plateaus)).

Almost every gain used moves the search already makes. What was missing was where a search started,
what guided it, and one input its vocabulary lacks. The proposals below are directions to explore,
each with the evidence behind it and a way to measure it. This pairing is a ready benchmark: an
unattended run from nothing, with no manual run as a way, should approach 373 if the changes work.

## 1. Check passes for anchoring to their ways

**Evidence.** Three full passes from different openings (3 broken at 98, 102 and 109) rejoined the 393's
own states from 6@206 to the end, while both kept the 393 as a way. Once a stretch search had found a
different line, a full pass guided by that line instead reached 375. The start point also changed, so
the way's share of the effect is not isolated. `--descend-both` already guards the descent's base
against a slow way; passes and polish have no such guard.

**Experiment.** A way ablation on refining passes: the same pass run once with each way left out. If
breaks diverge from the incumbent's and finish sooner, a pass should also run without the ways that
are slower than the incumbent at the stretch being searched.

## 2. Stretches from states off the incumbent, then a pass from earlier

**Evidence.** The 379 came from a stretch searched from a state the incumbent never held. 4 broke at
209 on a varied opening, against the incumbent's 216. Judged to six targets, it broke 1@266 and 0+7
with one nair at 294 (incumbent: 1@278, 7@306, 0@320). Searched to the end, it gave 379. A full pass
from 145 with the 379 as a way then gave 375, with an earlier part re-shaped for the new later part:
6 and 4 two ticks later, 1 and 0+7 three and five sooner. `polish.py` starts every stretch on the
incumbent and searches forward only, so it can reach neither step.

**Experiment.** Two additions to polish. Stretch starts drawn from frontier states near the
incumbent's break ticks, not only its own states. After a kept gain, one pass from an earlier break
with the new route as a way. Milestones are the incumbent's break ticks, chosen by the system.

## 3. Audit the vocabulary for technique inputs

**Evidence.** A shield drop through the platform (shield, then shield with the stick at (0, −55) the
next tick) saved 2 ticks and matched in Dolphin. `frame_beam`'s pads combine five button sets with the
standard and half sticks, so the notch, and therefore the drop, cannot be made. The runbook already
records that each of Ganondorf's earlier plateaus was an input the search could not make or keep.

**Experiment.** List the techniques that need a particular stick notch or a sequence of ticks (shield
drop, platform drop, airdodge and waveland angles, smash turn into shield). Check each against the
vocabulary from a state where it applies, and add only what is missing, gated to the states it
applies in (for example, a shield drop only on a pass-through platform), so branching stays flat.

## 4. Many starts over a bigger beam

**Evidence.** On the stretch to target 1, larger beams (3000), `--per 4`, `--steers 5`, `--band 3` and
another seed all landed 4–9 ticks behind the incumbent's 263. Full passes from nearby prefixes ended at
399 and at 375. Outcomes here depend more on the start than on beam size, as polish's own note on
reproducibility also found.

**Experiment.** At equal CPU, compare one long pass with a tournament of short `--until N` screens
from a pool of start states (incumbent milestones, frontier neighbours, the windows of proposal 5),
the best few carried to the end. The screens took about 35 s each in this session.

## 5. Exhaustive short windows at transitions

**Evidence.** Breadth-first enumeration over a dozen pads for 4–8 ticks, deduplicated by state hash,
found the earliest platform drop at the start (86), the NIL timing onto the spawn platform and the
earliest pass through the lower platform (322), each in seconds. These are exact answers a beam reaches
only by chance.

**Experiment.** A refinement pass that brute-forces short windows around landings, platform drops and
turns on the incumbent, then hands the best window states to proposal 4's tournament. Deduplication
must include hidden input history (the last stick for SDI and smash detection, recent L/R for
L-cancels): a beam keyed on state alone lost every SDI line in this session.

## 6. Flag wasted ticks automatically

**Evidence.** The user found two of the gains by watching playback: a Wait tick at 122, and a landing
followed by a dash off the platform's edge before the drop. Both are visible in the state stream.

**Experiment.** A route report that lists idle and Wait ticks, landing lag, turn ticks and stretches
spent walking or dashing to an edge, to aim proposal 5's windows.

## 7. Report the kept route's breaks

**Evidence.** Stage rows in `frame_beam`'s log count any lineage, and a stage row was again read as
the kept route's break in this session, as in E17. The rule "walk the route first" exists, but the
tool still invites the misreading.

**Proposal.** The `end` event lists the kept route's break ticks, as `path.py` would.
