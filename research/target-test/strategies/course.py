"""The unattended course loop: the strategy that found the registered records.

It searches orders of the ten targets tick by tick, refines what it finds and learns from
each round what the next should try (course-loop.md). It wants hours and as much memory as
it can have; `--minutes` is its budget and is worth setting high. It has tools and a folder
of its own, so this only starts it, sized to the machine, and passes on each better route.

Anything after `--` goes to frame_course.py as written: its settings, all of them, are there.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

PASSES_ON = 'frame_course.py'      # what a bare `--` is followed by goes to this tool
NATIVE = Path(__file__).resolve().parents[1] / 'native'


def arguments(parser):
    parser.add_argument('--memory', type=float, help='gigabytes for its states (default: 0.6 of what is free now)')


def search(lab, args, best):
    import route as R
    import tidy
    memory = args.memory or max(2.0, round(tidy.room() * 0.6, 1))
    # What a first search of this width was seen to hold: 1500 states a tick come to some 12 GB.
    width = max(200, min(1500, int(memory * 120) // 100 * 100))
    folder = args.output / 'course'
    command = [sys.executable, '-B', NATIVE / 'frame_course.py', '--case', lab.start.id, '--build-dir', lab.build, '--output', folder,
               '--arena', lab.workers, '--memory', memory, '--order-beam', width, '--beam', min(width, 1000), '--hours', args.minutes / 60,
               '--moves', 1, '--tries', 1, '--lift', '--steer', '--near', 0.06, '--idle', 4, '--deep', 2, '--stale', 0.01, '--apart', 0.33,
               '--first-jobs', 1 if lab.workers < 16 else 2]
    if best is not None:
        seed = args.output / 'seed.json'
        seed.write_text(json.dumps(R.Route(lab.start.id, tuple(best)).to_json()))
        command += ['--seed', seed]
    folder.mkdir(parents=True, exist_ok=True)
    print(f'its log is {folder}/loop.log', flush=True)
    with open(folder / 'loop.log', 'a') as log:
        loop = subprocess.Popen([*map(str, command), *args.rest], stdout=log, stderr=subprocess.STDOUT, preexec_fn=tidy.tethered)
    try:
        seen = {}
        while True:
            running = loop.poll() is None
            for path in sorted(folder.rglob('*.json')):
                stamp = path.stat().st_mtime_ns
                if seen.get(path) == stamp:
                    continue
                seen[path] = stamp
                try:
                    value = json.loads(path.read_text())
                except ValueError:
                    continue        # half written: its next stamp is read
                if isinstance(value, dict) and value.get('schema') == 'btt.route.v1' and value.get('pads'):
                    yield R.Route.from_json(value).pads
            if not running:
                if loop.returncode:
                    raise SystemExit(f'the course loop stopped: see {folder}/loop.log')
                return
            time.sleep(5)
    finally:
        if loop.poll() is None:
            loop.terminate()
            loop.wait()
