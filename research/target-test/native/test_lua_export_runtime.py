#!/usr/bin/env python3
"""Explicit, low-priority Lua runtime qualification; never canonical evidence."""
import argparse
import json
from pathlib import Path
import time

import lua_export as E
import route as R
import run_view as V


def cases(folder):
    folder.mkdir(parents=True, exist_ok=True)
    paths = {'ganondorf-fox': V.RUNS / 'ganondorf/fox-targets/gx-combined-838-01.json'}
    for course in ('captain-falcon', 'ice-climbers', 'kirby', 'pikachu'):
        paths['ganondorf-' + course] = sorted((V.RUNS / f'ganondorf/{course}-targets').glob('tour-*.json'))[0]

    def add(name, origin, pads):
        path = folder / (name + '.json')
        path.write_text(json.dumps(R.Route(origin.id, pads).to_json()))
        paths[name] = path

    for name, identifier in [('historical-own', 'ganondorf-ganondorf-break-01'), ('historical-sheik', 'sheik-sheik-break-01')]:
        origin = V.load_origin(identifier)
        add(name, origin, origin.recorded.pads)
    for name, identifier in [('own-course', 'ganondorf-ganondorf-cal-01'), ('sheik', 'sheik-sheik-cal-01')]:
        origin = V.load_origin(identifier)
        add(name, origin, (origin.neutral(),) * 125 + (origin.pad(stick=(-80, 0)),) * 600)
    origin = V.load_origin('ganondorf-gx-cal-01')
    neutral = origin.neutral()
    add('unfinished', origin, (neutral,) * 300)
    add('startup-boundary', origin, (neutral,) * 84)
    add('long-horizon', origin, (neutral,) * 2200)
    add('failure', origin, (neutral,) * 125 + (origin.pad(stick=(-80, 0)),) * 900)
    # A direction held through the countdown into gameplay: the first gameplay tick
    # sees no new deflection, so only a table that plays the held ticks reproduces it.
    held = origin.pad(stick=(80, 0))
    add('pre-run', origin, (neutral,) * 76 + (held,) * 8 + (held,) * 200 + (neutral,) * 100)
    route = R.Route.from_json(V.route_of(paths['ganondorf-fox']))
    pads = []
    for pad in route.pads:
        flags, left, right, *axes = R.RECORD.unpack(pad.record)
        pads.append(R.Pad(R.RECORD.pack(flags & ~R.BUTTONS['L'], left, right, *axes)))
    add('analog-only', origin, pads)
    pads = []
    for pad in route.pads:
        flags, left, right, *axes = R.RECORD.unpack(pad.record)
        pads.append(R.Pad(R.RECORD.pack(flags, left, right, *(130 if a == 128 else a for a in axes))))
    add('dead-zone', origin, pads)
    add('terminal-boundary', origin, route.pads[:-1])
    origin = V.load_origin('peach-peach-cal-01')
    add('rng-pull', origin, (origin.neutral(),) * 125 + (origin.pad(('B',), stick=(0, -80)),) + (origin.neutral(),) * 300)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--only', nargs='*')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    paths = cases(args.out / 'routes')
    if args.only:
        paths = {name: paths[name] for name in args.only}
    jobs = {name: E.prepare(path, start=False) for name, path in paths.items()}
    E.write_json(args.out / 'jobs.json', jobs)
    E.wake()
    previous = {}
    deadline = time.monotonic() + E.JOB_SECONDS * len(jobs)
    while True:
        current = {name: E.status(value['id']) for name, value in jobs.items()}
        for name, value in current.items():
            if previous.get(name) != value['state']:
                print(name, value['state'], value['message'], flush=True)
                previous[name] = value['state']
        E.write_json(args.out / 'results.json', current)
        if not any(value['state'] in E.ACTIVE for value in current.values()):
            break
        if time.monotonic() > deadline:
            raise TimeoutError('qualification exceeded its bounded queue budget')
        time.sleep(2)
    for name, value in current.items():
        if value['state'] == 'ready':
            (args.out / (name + '.lua')).write_bytes(E.download(value['id']))
        else:
            try:
                E.download(value['id'])
            except ValueError:
                continue
            raise AssertionError(f'{name}: unverified attachment was available')
    compatible = set(current) - {'historical-own', 'historical-sheik', 'startup-boundary'}
    failures = [name for name in compatible if current[name]['state'] != 'ready']
    E.write_json(args.out / 'qualification.json', {'passed': not failures, 'unexpected_failures': failures,
                 'runtime': E.L.runtime()[1]['identity'], 'results': current})
    if failures:
        raise AssertionError('qualification failed: ' + ', '.join(failures))


if __name__ == '__main__':
    main()
