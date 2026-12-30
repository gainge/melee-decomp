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
| [`tweak`](tweak.py) | Shortens a route it is given by small random changes |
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
(what follows a bare `--` is in `args.rest`, `args.output` is a folder of its own),
`best` the pads of the route given with `--route`, or None. Yield a route whenever one looks
better than the last, and go on: the clock (`--minutes`) or Ctrl-C ends the search wherever it
is. What it yields need not be right: the runner plays each route from
nothing, keeps it only if that says it is better (fewer targets left, then sooner), and saves
the best as `best.json`. So a strategy can be wrong, stopped or rewritten and lose nothing.

How a strategy orders targets, what moves it thinks worth trying and what it calls progress are
its own affair. Three things the existing ones learned:

- **Ask for many moves at once.** `lab.look_all` and `lab.keep_all` deal them over every worker;
  one at a time is a hundred times slower.
- **Look, choose, then keep.** Looking costs microseconds and no memory. A kept state costs a
  megabyte or two: free it when done.
- **Count alike states once.** Without that a beam fills with copies of one idea.

The simulator's Python is on the path, so anything in `native/` can be imported: distances round
walls (`geometry.Guide`), a fighter's measured movement (`sim.Attributes`), projectile surveys.
