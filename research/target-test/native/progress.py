#!/usr/bin/env python3
"""A gauge for the long-running learn jobs: trainer runs, benchmark arms and
stage-suite passes write one JSON row per unit of work, so each log tells how
far along it is and how fast it is moving, and a chain of them tells which
step is live by which file is still changing.

Each path is a trainer run folder (or its `log.jsonl`), a `benchmark.py run`
log, or a `stage_suite.py` relabel/improve/build log. Totals the log does not
carry come from the command line (`--iterations`, `--total`) or from the suite
file a benchmark log names. The estimate is a rate extrapolation from the
recent rows, not a promise: searches stop early on completion, so a benchmark
arm's remaining time is bounded by its budget rather than predicted by it."""
import argparse
import json
from pathlib import Path
import time

RECENT = 50  # rows over which rates are averaged
LIVE_SECONDS = 600  # a log untouched this long is finished or stalled


def rows_of(path):
    out = []
    for line in path.read_text().splitlines():
        if line.startswith('{'):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def hms(seconds):
    if seconds is None:
        return '?'
    seconds = int(seconds)
    return f'{seconds // 3600}:{seconds % 3600 // 60:02d}'


def training(path, rows, iterations):
    done = [r for r in rows if 'iteration' in r and r['iteration'] >= 0]
    if not done:
        return 'training: no iterations yet'
    last = done[-1]
    recent = done[-RECENT:]
    per_iteration = last['decisions'] / (last['iteration'] + 1)
    dps = sum(r['decisions_per_second'] for r in recent) / len(recent)
    remaining = max(0, iterations - (last['iteration'] + 1))
    eta = remaining * per_iteration / dps if dps else None
    evals = [r['eval']['success'] for r in done if 'eval' in r]
    success = sum(r['success'] for r in recent) / len(recent)
    state = 'finished' if remaining == 0 else f'eta {hms(eta)}'
    text = (f'training: {last["iteration"] + 1}/{iterations} iterations ({100 * (last["iteration"] + 1) / iterations:.0f}%), '
            f'{last["decisions"] / 1e6:.2f}M decisions, {dps:.0f}/s, train success {success:.2f} (last {RECENT})')
    if evals:
        text += f', held-out eval {evals[-1]:.2f} ({len(evals)} evals, best {max(evals):.2f})'
    return f'{text}, {state}'


def benchmark(path, rows):
    done = [r for r in rows if 'item' in r and 'completed' in r]
    if not done:
        return 'benchmark: no results yet'
    command = next((r['command'] for r in rows if 'command' in r), '')
    total = suite_size(path, done[0]['suite'], command)
    completed = sum(1 for r in done if r['completed'])
    seconds = [r['seconds'] for r in done if 'seconds' in r]
    mean = sum(seconds) / len(seconds) if seconds else None
    remaining = (total - len(done)) if total else None
    eta = remaining * mean if (remaining is not None and mean is not None) else None
    where = f'{len(done)}/{total}' if total else f'{len(done)}/?'
    return (f'benchmark {done[0]["suite"]} arm {done[0]["arm"]}: {where} items, {completed} completed, '
            f'mean {mean:.0f} s/item' + (f', eta {hms(eta)} at that pace' if eta is not None else ''))


def suite_size(log_path, suite, command):
    """Items × seeds from the suite file a benchmark log's commands name, or the
    tracked `bench-<suite>-v1.json` beside this script."""
    candidates = []
    for token in command.split():
        if token.endswith('.json') and 'bench' in token:
            candidates.append(Path(token))
    candidates.append(Path(__file__).resolve().parent / 'puzzles' / f'bench-{suite}-v1.json')
    for candidate in candidates:
        if candidate.exists():
            data = json.loads(candidate.read_text())
            return len(data.get('items', [])) * len(data.get('seeds', [1]))
    return None


def stage_suite(path, rows, total):
    done = [r for r in rows if 'stage' in r]
    completed = sum(1 for r in done if r.get('completed'))
    summaries = [r for r in rows if 'stages' in r and 'solvable' in r]
    tail = f'; suite summaries {len(summaries)}' if summaries else ''
    where = f'{len(done)}/{total}' if total else f'{len(done)}'
    return f'stage suite: {where} stages searched, {completed} completed{tail}'


def describe(path, args):
    path = Path(path)
    log = path / 'log.jsonl' if path.is_dir() else path
    if not log.exists():
        return f'{path}: missing'
    rows = rows_of(log)
    age = time.time() - log.stat().st_mtime
    live = 'live' if age < LIVE_SECONDS else f'idle {hms(age)}'
    if any('iteration' in r for r in rows):
        text = training(log, rows, args.iterations)
    elif any('arm' in r and 'item' in r for r in rows):
        text = benchmark(log, rows)
    elif any('stage' in r for r in rows):
        text = stage_suite(log, rows, args.total)
    else:
        text = f'{len(rows)} rows, kind unknown'
    return f'{path.name:32} [{live}] {text}'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('paths', nargs='+', type=Path)
    parser.add_argument('--iterations', type=int, default=3000, help='a trainer run\'s --iterations')
    parser.add_argument('--total', type=int, help='stages a suite pass will search')
    args = parser.parse_args(argv)
    for path in args.paths:
        print(describe(path, args))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
