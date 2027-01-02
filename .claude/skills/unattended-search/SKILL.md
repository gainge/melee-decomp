---
name: unattended-search
description: Run an unattended Break the Targets route search for a fighter/course pairing (research/target-test) - the system finds the route by itself from nothing, with no agent or user steering its orders, routes or inputs - and take what it finds through Dolphin, the run viewer and Lua. Use ONLY when the user explicitly asks for an unattended (hands-off, untouched) search of a pairing, or asks to check on, resume or stop one begun this way. Do NOT use for agent-driven or collaborative route work - working out, steering, adjusting or refining a route with the user or by an agent's own judgment, trying a suggested order or technique, analysing a run - nor for a lone diagnostic search or for work on the search code itself. If it is unclear whether the user wants the search left alone, ask before using this.
---

# Unattended search of a pairing

The user names a fighter, a course and usually a time to beat. The course loop finds
a route; you set it up, keep it running, verify what it finds and report. You do not
help it find the route.

The tool for all of it is `research/target-test/native/unattended_search.py` (run with
`.venv/bin/python -B` from the repository root; `--help` on each command). Let it do
what it does: the time in ticks, the settings, the frozen code, the limit and the
route's way to Dolphin are the same for every pairing. The
[course loop runbook](../../../research/target-test/course-loop.md) is the authority
on the loop, its settings and their evidence.

## What unattended means

The result says what the system can do alone, so it is worth nothing if something
else had a hand in it.

- **The search starts from nothing and decides for itself.** Give it no order, route,
  seed, input, or hint of what a good route does, whether yours, the user's, or from
  a known run. Records are times to compare with.
- **Routes made or changed by hand stay out**, along with anything learned from them:
  never a seed, a way, a baseline or a vocabulary.
- **Setting up is not steering.** Modes, hours, and settings that follow from the
  course's own facts are chosen before the launch and apply to the whole course.
  Changing them during a run because of what its routes look like is steering.
- **If the user offers a route idea while it runs,** say that using it would end the
  unattended result, and ask whether to keep it for separate, agent-driven work. Do
  not blend the two.
- **Say what was touched.** A restart, a fix made between starts, or a user's hint
  behind a feature the search used goes into the run's notes and the report.

## 1. Settle the request

Work out what the user has already said, then ask for the rest in **one** prompt
(AskUserQuestion where there is one), with the default first and marked as
recommended. Do not ask again about anything they already gave.

| Choice | Default | Worth telling them |
|---|---|---|
| Time to beat | the RTA sheet's time | ask only if they gave none and the sheet has none, or theirs differs from it |
| IBG | off | times share the pairing's one record either way |
| C-stick | off on the fighter's own course, on for a mismatch | a fighter's first search with it learns its moves again, so it starts slower |
| Time limit | 6 hours | the search goes on to the limit even once the time is beaten |
| Anything else | nothing | rules or limits they want on this one |

`facts` gives you the sheet's times and the defaults to fill this in:

```sh
.venv/bin/python -B research/target-test/native/unattended_search.py facts --fighter bowser --course pichu-targets --time 7.70
```

## 2. Set up

Follow the repository's own guidelines for a run's setup
([before a run](../../../research/target-test/course-loop.md#before-a-run)). `facts`
shows what is missing for the modes chosen:

- `case` null: the pairing has no start in these modes yet. Make one.
- `running` not empty: another search has the host. Ask before stopping one you did
  not start for this request.
- Uncommitted changes to the harness: a search runs committed code. Commit your own;
  ask about anyone else's.

## 3. Launch

```sh
.venv/bin/python -B research/target-test/native/unattended_search.py launch --fighter F --course C-targets --time T --hours 6 --dry-run
```

Read the dry run, then launch without `--dry-run`. `left_to_choose` names what the
pairing has that the tool picks no setting for; read its row in the runbook's table,
and pass a setting after `--` if the evidence there supports it. Commit
`runs/records.json` if the launch added the time to it.

Tell the user it has started: the time to beat in frames, the modes, the limit, and
what it starts from.

## 4. Watch

Run `watch` in the background. It returns with one event, so start it again each time
until `ended`. Each event is given once, and is about as often as the user wants to
hear:

| Event | What to do |
|---|---|
| `searching` | The surveys worked and the search is moving. Nothing to say if you reported the launch |
| `first`, `gain` | One or two sentences: the time, and how far there is to go |
| `beaten` | [Take](#5-take-a-route) the route, then report it. The search goes on |
| `stalled` | Say so, and that it can be stopped early. It goes on to its limit unless the user says otherwise |
| `crash` | [Fix it](#faults) |
| `quiet` | Nothing new. Check `status` if the last few were all quiet, and only report if something is wrong |
| `ended` | [Close out](#6-close-out) |

Times from the search are the engine's predictions. Say so until Dolphin has matched
the route.

### Faults

Fix bugs as they come up, without asking: a crash, a survey that failed, a route that
does not match Dolphin. Find the cause before changing anything, fix it where it
lives, add the test that would have caught it, and commit.

A running search keeps the code it began with. If the fault spoils the run, `end` it
and launch again; if it cost one search of many, let the run go on. Tell the user
either way, with what it cost.

A change to how the search works (what it values, what it tries) is not a bug fix.
Note it for the report.

## 5. Take a route

```sh
.venv/bin/python -B research/target-test/native/unattended_search.py take --notes "..."
```

This pares the soonest route and captures it in Dolphin. Only if the capture matches
to the end does it register the run and export a verified Lua table. Do it when the
time is first beaten and once more at the end if there is a sooner route, not for
every gain. The notes say what the route is, how it was found, its order, and
anything that was touched.

- **Not `matched_terminal`:** the engine and the game differ. That is a fault to fix,
  and there is no result to report until it is.
- Commit the run file it names. The Lua table stays local.

## 6. Close out

1. `take` the soonest route if it has not been taken.
2. `end` the search: what it learned is kept for the fighter, and its copy of the
   code is removed.
3. Record the run in the
   [record log](../../../research/target-test/experiments/record-push-log.md): the
   result, the stages it came by, what was touched, and what is left. Commit. Pushing
   is the user's.
4. Report:
   - the time against the one to beat, and whether Dolphin matched it;
   - how unattended it was;
   - how the time came down, in a few lines;
   - where the route is still slow (`leg_audit.py`) and whether the search had
     stopped gaining;
   - where the run and its Lua are.

If the time was not beaten, lead with that and say how far off it is. More hours
(`resume --hours N`) or a change to the search are the user's to choose.
