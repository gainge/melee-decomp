# Strategies

A strategy is a Python file that looks for routes. `btt search` runs one:

```sh
./btt search mario@link                       # beam.py, the default
./btt search mario@link --strategy tweak --route build/btt/searches/.../best.json
./btt search mario@link --strategy my_idea.py --minutes 30
```

| Strategy | What it is |
|---|---|
| [`beam`](beam.py) | Tries everything from the best few hundred states, again and again. Short, plain, and a place to start |
| [`scout`](scout.py) | Finds an order: measures what each target costs from each other, carries out the likely orders and learns from what their legs took |
| [`stages`](stages.py) | A way round in stages of two to four targets, each searched wide by moves of several lengths and trimmed before the next |
| [`tweak`](tweak.py) | Shortens a route it is given by small random changes. Mostly done in a minute or two, and worth another go whenever something else has changed the route |
| [`rework`](rework.py) | Looks for a better way through one stretch of a route after another and fits the rest on. Goes on finding for longer |
| [`ticks`](ticks.py) | Tries every input on every tick along a route or an order it is given: the course loop's refiner, a stretch at a time |
| [`relay`](relay.py) | Several `ticks` at once, each on a stretch of a route, joined as they come in. For a route that `rework` has done with |
| [`course`](course.py) | The [course loop](../course-loop.md) that found the registered records. Hours, and much memory |

## Writing one

```python
def arguments(parser):                  # optional: flags of its own, by argparse
    parser.add_argument('--width', type=int, default=300)

def search(lab, args, best):
    ...
    yield pads                          # a route that got somewhere: a list of pads from the start
```

`lab` is the simulator ([`lab.py`](../native/lab.py) says what it can do), `args` its flags
(`args.output` is a folder of its own; one that starts another tool sets `PASSES_ON`, and what follows a bare
`--` is then in `args.rest` for it),
`best` the pads of the route given with `--route`, or None. Yield a route whenever one looks
better than the last, and go on: the clock (`--minutes`) or Ctrl-C ends the search wherever it
is. What it yields need not be right: the runner plays each route from
nothing, keeps it only if that says it is better (fewer targets left, then sooner), and saves
the best as `best.json`. So a strategy can be wrong, stopped or rewritten and lose nothing.

How a strategy orders targets, what moves it thinks worth trying and what it calls progress are
its own affair. Three things the existing ones learned:

- **Ask for many moves at once.** `lab.ask` deals them over every worker and answers in columns;
  one at a time is a hundred times slower, and so is a loop over the answers.
- **Ask, choose, then take.** Asking costs microseconds and no memory. A kept state costs a
  megabyte or two: free it when done.
- **Count alike states once.** Without that a beam fills with copies of one idea.

The simulator's Python is on the path, so anything in `native/` can be imported. A question that
is not a search needs no strategy: `./btt python FILE` runs any script with `lab` at hand
([agent guide](../agent-guide.md)).
