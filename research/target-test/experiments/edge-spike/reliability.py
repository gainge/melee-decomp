"""Spike: how often two sections in a row come out well. From one state, the next target's section is
searched and then, from each of its TOP arrivals soonest to act, the section after; said for each trial are
the arrivals gone on from and the tick the second target broke from each."""
import json, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT, CASE, BUILD, VOCABULARY, START, TICK = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5]), sys.argv[6]
ORDER, COUNT, TRIALS, TOP, EXTRA = sys.argv[7], int(sys.argv[8]), int(sys.argv[9]), int(sys.argv[10]), sys.argv[11:]
OUT.mkdir(parents=True, exist_ok=True)


def search(name, count, route, tick, seed, more):
    out = OUT / f'{name}.json'
    command = [str(ROOT / '.venv/bin/python'), '-B', str(ROOT / 'research/target-test/native/frame_beam.py'), '--case', str(CASE),
               '--build-dir', str(BUILD), '--arena', '28', '--beam', '1000', '--vocabulary', str(VOCABULARY), '--frozen', '--seed', str(seed),
               '--tables', str(OUT / 'tables'), '--lift', '--steer', '--route', str(route), '--from-tick', str(tick), '--order', ORDER,
               '--until', str(count), '--until-more', str(more), *EXTRA, '--output', str(out)]
    subprocess.run(command, stdout=open(out.with_suffix('.txt'), 'w'), stderr=subprocess.STDOUT)
    index = out.with_suffix('.arrivals.json')
    return json.loads(index.read_text()) if index.exists() else []


started = time.time()
for trial in range(TRIALS):
    first = search(f't{trial}-a', COUNT, START, TICK, trial, 30)
    row = {'trial': trial, 'arrivals': [[entry['tick'], entry['acts'], entry['motion'], entry['place'], entry['air']] for entry in first[:5]], 'next': []}
    for number, entry in enumerate(first[:TOP]):
        second = search(f't{trial}-b{number}', COUNT + 1, OUT / entry['route'], entry['tick'], trial, 0)
        row['next'].append([entry['acts'], entry['motion'], min((other['tick'] for other in second), default=None)])
    row['minutes'] = round((time.time() - started) / 60, 1)
    print(json.dumps(row), flush=True)
