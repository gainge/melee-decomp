# Working out a route with the simulator

For an agent (or a person) with a course, a fighter and an idea. The simulator plays the game
tens of thousands of times faster than a console, so most questions about a route are cheaper to
ask than to argue. This page says what can be asked, what it costs and what to know. How to go
about it is yours to decide.

## What there is

**From the shell**, each a second or two; `--json` for the values.

| Command | Answers |
|---|---|
| `./btt map START [ROUTE...]` | Where the targets, floors and moving floors are, and a picture to look at, with routes drawn on it |
| `./btt legs START` | What each target costs from each other by itself, and the orders that adds up to least for: a rough first idea. A minute or two the first time |
| `./btt fighter START` | How high and far the fighter's plain moves go, how long they hold it |
| `./btt show ROUTE` | What a route does: each break, the ticks to it, how many the fighter stood still or could not act, each action. A start names its registered run |
| `./btt replay ROUTE` | What a route comes to |
| `./btt slack ROUTE` | Which stretches a fresh search does sooner, and by how much. One to three minutes: what to do first with a route to better |
| `./btt splice A B... --out FILE` | The soonest route to be had by going from one of these on to another, at any tick where they are nearly alike |
| `./btt search START --strategy S` | A search that runs by itself ([strategies](strategies/README.md)) |
| `./btt python FILE` | A script of yours on the search API; `-` reads it from stdin |

**From Python**, `Lab` ([`lab.py`](native/lab.py), whose docstrings are the reference). Costs are
from an M2 Pro with eight workers.

| Question | Call | Cost |
|---|---|---|
| What would each of these moves come to, from each of these states? | `ask` | 70,000 four-tick moves a second |
| And then what? | `follow` | the same |
| How do I get to a state that is so? | `reach` | 1 to 7 seconds |
| From where would this move break that target? | `where` | 2 to 3 seconds with a projectile, less with a short `follow` |
| What do all the plain attacks break, and from where? | `hits` | 5 seconds for a course |
| What does this motion come to at every timing, or every angle? | `ask` with `timings`, `sticks` | 0.3 seconds for 300 long ones |
| If the fighter were here, could it...? | `place`, `put` | as `ask` |
| Can the fighter still land from here, or is it lost? | `short` | microseconds, after 0.7 s once for a fighter |
| How far is it, round the walls? | `distance`, `way` | microseconds, after 0.1 s the first time |
| What did this route do, tick by tick? Where does this shot go? | `trace`, `flight` | 0.1 seconds |
| What does each target cost from each other? Which orders are likely? | `legs`, `orders` | half a minute once for a pairing, then nothing |
| What does this whole order come to? | `reach` with `toward=tour(order)` | 10 to 20 seconds |
| Can the same be done sooner? | `trim` | a second or two for a stretch |
| Which of these orders, or these ways to begin? | `compare` | a `reach` to each leg they do not share |
| Does the rest of that route still work from here? | `graft` | 0.1 seconds |
| Can this motion be made to do it, or sooner? | `evolve`, with a score of yours | as long as it is given, 10 seconds |
| It does not quite: can its inputs be made to fit, or a way be found into it? | `along`, `join` | 1 to 20 seconds |
| What is the best of these routes, joined? | `splice` | a second or two |
| Can I go on from here later? | `save`, `load` | nothing: a script begins where the last one ended |

A cost goes by the ticks played, not by the moves: a sixty-tick move is fifteen four-tick ones.

```python
from lab import Lab

with Lab('fox@mario') as lab:
    spots = lab.where(9, [lab.pad(('B',))])             # 9 is a laser away from the far side of a gap
    up = lab.reach(lab.begin, 1, done=lambda e: e.broke(1) & e.standing)
    shot = lab.reach(up, 9, toward=lab.way(9, spots={9: spots}))
    print(shot)                                         # the ways it found, or why there were none
    lab.save('nine', shot or up)
```

`reach` is one search among those that could be written on `ask` and `take`, and every part of it
is an argument: what is wanted, what looks nearer, the moves, the width, what counts as alike.
`way` (what looks nearer) and `pick` (which states go on) are there for a search of your own;
[`beam.py`](strategies/beam.py) is ten lines on them. Moves that are all of one length are quickest: where lengths
differ, states end on every tick and each tick is a step of its own. A narrow one (`width=60`) answers in
a second or so, badly but in proportion, which is enough for `compare` to tell a few orders or openings apart before one is
searched wide. A wider search or an earlier start mostly ends sooner, not always: keep what you had.

## What to know of the game

- **The controller works before the clock.** `lab.begin` is tick 84; the match timer starts at
  tick 125. What is done in the forty ticks between is free, and good runs break a target in them.
  A time is the ticks after 125, sixty to the second.
- **A place on the way is worth naming.** Breaking the target and being where the next leg wants the fighter, on a ledge or past
  an edge, is a `done` (`lambda e: e.broke(8) & (e.x > 119)`), and has bettered routes that no wider search did.
- **Try each attack on a target, not only the plain one.** Which may be cancelled into a jump, which reaches through a wall, which
  breaks two at once: `hits` says from where, and what follows soonest is the one to have.
- **How it recovers is most of a leg.** Look at what follows a break (`show ROUTE --ticks A B`): a landing cuts short a shot's
  lag and gives the jumps back, a wall to jump from or a special along the floor may save a long way round, and none of it is in the
  measures (`way`, `climb` and `short` know no walls or ledges). A search goes where the measure falls, so give it the platform to land on
  as a leg of its own. The largest gains here came of such a plan, and then of polishing it.
- **Ask at a speed.** An attack rising or falling reaches where the same one at rest does not: `hits(rising=1)` (a full jump's speed)
  and `hits(rising=-2)` as well as `hits()`.
- **`trim` for longer is often worth more than a wider search**, on many ends at once, and the soonest end is not always the one that joins.
- **A stick held through a landing's lag comes out of it as a walk**, one pressed afresh as a dash.
- **What one search finds joins with what another did.** Several stretches at once, each on a worker or two, and `splice` or
  `graft` for the joins, make more of a computer than one search along the whole route.
- **A strategy left to run beats an idle processor.** Once there is a whole route, `rework` on it with a worker or two
  goes on finding ticks while you think about the next idea, and an idea that beats it is a route to rework in turn.
- **A run ends when the last target breaks.** The fighter need not survive it, so a target that
  can be reached and not come back from costs least at the end.
- **Falling is death below the course**, and there is one life. `way` holds a state that can no longer land for
  worse than one with a target more to break, and a `reach` for a goal goes on until it finds an end that can. A `done` of your
  own asks for it itself: `done=lambda e: e.broke(8) & (lab.short(e) == 0)`.
- **Jumps come back on the ground.** Two states at the same break differ in what can follow: one
  that stands, or has a jump left, may be worth several ticks. Hence `reach` returns many, and
  takes several to start from; carry more than one from leg to leg.
- **Two to four targets make a good stage.** Search them together, wide, by moves of two lengths, `trim` what is found, and go on from
  many of its ends: that is what `stages` does with an order you give it, and has come in a fifth sooner than either one search of a whole order
  (`lab.reach(lab.begin, range(10), toward=lab.tour(order))`, quicker to tell orders apart) or a search to each target by itself. A width of
  200 answers a question; one of 1000 has been worth most of a second in a route. The table under it (`legs`) is measured from rest: correct a copy by what your own runs took.
- **The soonest leg is not the soonest route.** Each target taken as soon as can be may leave the
  fighter at the wrong end for the next. Asking for two or three together (`reach(s, [8, 5, 1])`), or for a
  break that ends on the way to the next (`way(8, then=5)`), has found much that single legs did not.
- **The C-stick does nothing** in a single-player mode: aerials are A and the stick. A start that lets it through
  (`fox@mario:cstick`) takes it from `pad`, and `presses` has no move with it: add the ones you mean.
- **A target stops a shot** like a wall does until it is broken: `where(3, move, after=...)` a state with the one in front
  gone finds places that asking at the start does not.
- **Facing matters** to a projectile and to most attacks, and turning takes a tilt of the stick.
- **A landing holds the fighter**, for longest after a special or an air dodge.
- **Some courses move.** `map` gives lifts a timetable, and `map` and `where` answer for a tick (`--tick`,
  `after=`); a platform that is right for a shot now is elsewhere a second later.

## When something does not come

A reach that fails says why, and shows the state that came nearest. What that has usually meant:

- **The end was wrong for what follows**: a target broken in a fall with nothing left. Ask for more
  of the end (`done=`), or put that target elsewhere in the order.
- **Every end had spent its jumps.** `jumps_used` is 0 on the ground, 1 off it, and one more for each jump in the air:
  `done=lambda e: e.broke(8) & (e.jumps_used < 2)`. (`Ends.names` lists all that can be asked of a state.)
- **The target is broken from elsewhere**: through a wall, or by a shot. `where` finds the places and `spots=` has
  `way` go to them.
- **It turns on a tick or an angle.** A shot from a jump, a steered special, a run and two jumps to an aerial: say the motion and ask it at
  every timing, thousands in a second. `ends = lab.ask(s, lab.timings((jump, 1), (drift, range(30)), (shoot, 1), (lab.neutral, 40)))`,
  and `ends[ends.broke(3)]` are those that did. What comes of it is as good a start for a `reach` as any.
- **It has to dive.** Where the way goes under the course a state counts as lost: `way(..., land=False)`.
- **The moves lack an input.** No width finds what no move does. `presses` is plain: it has no
  tether, no smash, no steered special, and changes its mind every four ticks. Other lengths come to
  other ways, `presses(3)` and `presses(5)` as well as 2, and are worth trying before a wider search; or add the pads you mean.
- **The measure leads the wrong way.** `way` goes round walls and knows nothing of what a fighter can
  climb. Name a place on the way, or give `toward=` yourself.
- **It got part of the way.** `nearest` is that state, and says what it has left: `lab.play(r.nearest.pads)` goes on
  from it.
- **It ran short of room or time.** `why` says so. `Lab(slots=...)` is the room, `seconds=` a limit that keeps the ends
  it found and where it was (`lab.again(r.front)` goes on from there), where killing a script loses all of it.
- **It was not possible from there.** `place` the fighter where it would have to be and ask if it
  works from any such place, before looking for a way to it.

## What a result is

- `check` (or `./btt replay`) says what a route comes to, from nothing. It is a **prediction** until
  Dolphin has played it: say so with the time. "Unsupported" stops are places the simulator does not
  model; a route through one has no score.
- States from `place` and `put` answer questions and cannot be part of a route.
- A route you directed is worth keeping and is said to be **directed**: how to register one, and why it is
  kept apart from what the unattended search finds, is in [route search](navigation-search.md#objective-and-acceptance-bar)
  and the `run-register` skill.
- A registered run may be a yardstick (`./btt show START`), a thing to better, or a thing to leave
  alone; say which it was.

A processor's worth of work is what one search takes. Two at once share it: give each `Lab` its
`workers`, and each command that has them `--workers`: they take every processor otherwise. Keep the process id of what you start (`$!`), to stop that
and nothing else.
