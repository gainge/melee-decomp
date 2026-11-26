#!/usr/bin/env python3
"""The experiment ledger: one machine-readable row per benchmark run.

Prose tables in the evidence log cannot be re-sliced, and a saturated suite
reads every mechanism as a wash; the ledger keeps every run of every arm on
every suite as an append-only JSON line (`btt.ledger.v1`), so arms are
compared after the fact by pairing rows on (suite, item, seed). Rows carry
what a comparison must hold fixed (budget, executable, split, checkpoint) so
`compare` refuses pairs that differ in them instead of mixing them silently.

Comparison is paired per item and seed. A run's cost is its branch ticks to
first completion (or first goal break), and a run that never completed is
worse than any that did: the sign test runs over every pair whose costs
differ, so unsolved seeds count against an arm rather than dropping out. The
Wilcoxon signed-rank test and the bootstrap median ratio use only the pairs
both arms completed, where costs are finite. Nothing here draws randomness
except the bootstrap, which is seeded.

A row also carries the route's time on the in-game timer (`centiseconds`,
the best completion's) and the run's objective: `first` when discovery ended
at the first completion, `time` when it ran to its budget for the fastest
one and refined it. `compare --measure centiseconds` pairs on route time
instead of branch ticks; rows recorded before the field was kept read it
from their run's report. Objectives never pair: a first-completion route and
a route searched for time are not the same measurement.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import subprocess

from dtm_intake import ROOT, require

SCHEMA = 'btt.ledger.v1'
LEDGER = ROOT / 'research/target-test/experiments/ledger.jsonl'
SPLIT = ROOT / 'research/target-test/native/puzzles/learn-split-v1.json'
# Fields a paired comparison holds fixed: pairs that differ in any are refused.
# What a row measures: a search's branch ticks to completion by default, or an
# episode's ticks on a meso task (rl_meso_train.py); costs of different kinds
# never pair.
HELD_FIXED = ('max_program_ticks', 'executable_sha256', 'split_sha256', 'task_kind', 'cost_unit', 'objective', 'ibg')
KIND_DEFAULTS = {'task_kind': 'search', 'cost_unit': 'branch_ticks', 'objective': 'first', 'ibg': False}
MEASURES = ('cost', 'centiseconds')
REQUIRED = ('suite', 'arm', 'item', 'seed', 'completed', 'cost', 'program_ticks', 'branches', 'seconds')


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def split_sha256():
    return file_sha256(SPLIT)


def git_commit():
    try:
        return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def row_from_report(report, *, suite, arm, item, flags, run, split=None, checkpoint=None, training_cost=None,
                    objective='first'):
    """A ledger row from a search.py report.json."""
    first = report.get('first') or {}
    goal = report.get('goal') is not None
    completed = (report.get('solved_tick') if goal else report.get('best_tick')) is not None and bool(first)
    levels = {int(k): v for k, v in (report.get('levels') or {}).items()}
    return {
        'suite': suite, 'arm': arm, 'item': item, 'seed': report['seed'], 'flags': list(flags),
        'origin': report.get('origin'), **({'ibg': True} if report.get('ibg') else {}), 'goal': report.get('goal'),
        'virtual_stage': (report.get('settings') or {}).get('virtual_stage'),
        'completed': completed,
        'cost': first.get('program_ticks') if completed else None,
        'first_branches': first.get('branches') if completed else None,
        'first_seconds': first.get('seconds') if completed else None,
        'first_tick': first.get('tick') if completed else None,
        'first_frames': first.get('frames') if completed else None,
        'centiseconds': report.get('best_centiseconds') if completed else None,
        'objective': objective,
        'targets': max(levels, default=0),
        'program_ticks': report['program_ticks'], 'branches': report['branches'], 'rounds': report.get('rounds'),
        'seconds': report['seconds'], 'native_stops': report.get('native_stop_count', 0),
        'failures': report.get('failures'), 'max_program_ticks': report.get('max_program_ticks'),
        'minutes': (report.get('settings') or {}).get('minutes'), 'workers': report.get('workers'),
        'executable_sha256': report.get('executable_sha256'), 'split_sha256': split or split_sha256(),
        'checkpoint_sha256': checkpoint, 'training_cost': training_cost, 'run': str(run),
    }


def append(row, ledger=LEDGER):
    missing = [k for k in REQUIRED if k not in row]
    require(not missing, f'ledger row lacks {missing}')
    row = dict(KIND_DEFAULTS, **row, schema=SCHEMA, recorded=datetime.now(timezone.utc).isoformat(timespec='seconds'),
               commit=row.get('commit') or git_commit())
    ledger = Path(ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open('a') as out:
        out.write(json.dumps(row, sort_keys=True) + '\n')
    return row


def load(ledger=LEDGER):
    ledger = Path(ledger)
    if not ledger.exists():
        return []
    rows = [json.loads(line) for line in ledger.read_text().splitlines() if line.strip()]
    require(all(r.get('schema') == SCHEMA for r in rows), f'{ledger} holds rows of another schema')
    return rows


def recorded_runs(ledger=LEDGER):
    """The run directories the ledger already holds, so drivers resume."""
    return {r['run'] for r in load(ledger)}


def latest(rows):
    """One row per (suite, arm, item, seed): the last recorded."""
    found = {}
    for row in rows:
        found[(row['suite'], row['arm'], row['item'], row['seed'])] = row
    return found


# Statistics -------------------------------------------------------------

def sign_test(wins, losses):
    """Two-sided exact binomial p over discordant pairs (null: p = 1/2)."""
    n = wins + losses
    if n == 0:
        return 1.0
    k = min(wins, losses)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def wilcoxon(differences):
    """Two-sided Wilcoxon signed-rank p for paired differences (zeros dropped,
    ties given mean ranks); exact by enumerating rank sums up to 25 pairs,
    the normal approximation with tie correction above."""
    d = [x for x in differences if x != 0]
    n = len(d)
    if n == 0:
        return 1.0, 0.0
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(d[order[j + 1]]) == abs(d[order[i]]):
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    w_plus = sum(r for r, x in zip(ranks, d) if x > 0)
    total = n * (n + 1) / 2
    if n <= 25 and all(r == int(r) for r in ranks):
        # Distribution of the positive rank sum under the null (integer ranks).
        counts = [1] + [0] * int(total)
        for r in range(1, n + 1):
            for s in range(int(total), r - 1, -1):
                counts[s] += counts[s - r]
        low = min(w_plus, total - w_plus)
        tail = sum(counts[:int(low) + 1]) / 2 ** n
        return min(1.0, 2 * tail), w_plus
    ties = {}
    for r in ranks:
        ties[r] = ties.get(r, 0) + 1
    variance = n * (n + 1) * (2 * n + 1) / 24 - sum(t ** 3 - t for t in ties.values()) / 48
    z = (w_plus - total / 2) / math.sqrt(variance) if variance > 0 else 0.0
    return min(1.0, math.erfc(abs(z) / math.sqrt(2))), w_plus


def bootstrap_median_ratio(a, b, samples=10_000, seed=0):
    """Median of b/a over paired finite costs with a 95% percentile interval
    (b cheaper than a reads below 1)."""
    ratios = [y / x for x, y in zip(a, b) if x > 0]
    if not ratios:
        return None
    rng = random.Random(seed)
    medians = sorted(statistics.median(rng.choices(ratios, k=len(ratios))) for _ in range(samples))
    return {'median': statistics.median(ratios), 'low': medians[int(0.025 * samples)],
            'high': medians[int(0.975 * samples) - 1]}


def route_centiseconds(row):
    """A completed row's route time: its field, or its run's report for rows
    recorded before the field was kept."""
    if not row['completed']:
        return None
    if row.get('centiseconds') is not None:
        return row['centiseconds']
    report = Path(row['run']) / 'report.json'
    if not report.is_file():
        report = ROOT / row['run'] / 'report.json'
    return json.loads(report.read_text()).get('best_centiseconds') if report.is_file() else None


def compare(rows, suite, arm_a, arm_b, items=None, measure='cost'):
    """Arm B against arm A on one suite, paired on (item, seed), by branch
    ticks (`cost`) or route time (`centiseconds`)."""
    require(measure in MEASURES, f'unknown measure {measure!r}')
    found = latest(r for r in rows if r['suite'] == suite)
    keys = sorted({(item, seed) for (_, arm, item, seed) in found if arm == arm_a})
    pairs = []
    for item, seed in keys:
        if items is not None and item not in items:
            continue
        a, b = found.get((suite, arm_a, item, seed)), found.get((suite, arm_b, item, seed))
        if a is None or b is None:
            continue
        differs = [k for k in HELD_FIXED if a.get(k, KIND_DEFAULTS.get(k)) != b.get(k, KIND_DEFAULTS.get(k))]
        require(not differs, f'{item} seed {seed}: arms differ in {differs}; not comparable')
        pairs.append((item, seed, a, b))
    inf = math.inf
    value = (lambda r: r['cost']) if measure == 'cost' else route_centiseconds
    if measure != 'cost':
        missing = [(item, seed) for item, seed, a, b in pairs if a['completed'] and value(a) is None or
                   b['completed'] and value(b) is None]
        require(not missing, f'no route time for {missing[:3]}')
    cost = lambda r: value(r) if r['completed'] else inf
    wins = sum(cost(b) < cost(a) for *_, a, b in pairs)
    losses = sum(cost(b) > cost(a) for *_, a, b in pairs)
    both = [(value(a), value(b)) for *_, a, b in pairs if a['completed'] and b['completed']]
    w_p, w_plus = wilcoxon([math.log(y) - math.log(x) for x, y in both if x > 0 and y > 0])
    per_item = {}
    for item, seed, a, b in pairs:
        entry = per_item.setdefault(item, {'pairs': 0, 'a_completed': 0, 'b_completed': 0, 'b_better': 0,
                                           'b_worse': 0, 'a_costs': [], 'b_costs': []})
        entry['pairs'] += 1
        entry['a_completed'] += a['completed']
        entry['b_completed'] += b['completed']
        entry['b_better'] += cost(b) < cost(a)
        entry['b_worse'] += cost(b) > cost(a)
        if a['completed']:
            entry['a_costs'].append(value(a))
        if b['completed']:
            entry['b_costs'].append(value(b))
    for entry in per_item.values():
        entry['a_median'] = statistics.median(entry.pop('a_costs')) if entry['a_costs'] else None
        entry['b_median'] = statistics.median(entry.pop('b_costs')) if entry['b_costs'] else None
    return {'suite': suite, 'a': arm_a, 'b': arm_b, 'measure': measure, 'pairs': len(pairs),
            'a_completed': sum(a['completed'] for *_, a, _ in pairs),
            'b_completed': sum(b['completed'] for *_, b in pairs),
            'b_better': wins, 'b_worse': losses, 'sign_p': sign_test(wins, losses),
            'both_completed': len(both), 'wilcoxon_log_ratio_p': w_p,
            'median_ratio_b_over_a': bootstrap_median_ratio([x for x, _ in both], [y for _, y in both]),
            'b_native_stops': sum(b['native_stops'] for *_, b in pairs),
            'a_native_stops': sum(a['native_stops'] for *_, a, _ in pairs),
            'per_item': per_item}


def import_puzzles(run_dir, suite, arm, flags, seed, max_program_ticks, executable_sha256=None, ledger=LEDGER):
    """Rows for a puzzles.py run (results.jsonl), so the frozen puzzle suite
    shares the ledger. Puzzle rows record neither seed nor budget (the run
    name carries them), and their runs end at the first solution, so the cost
    is the run's branch ticks."""
    run_dir = Path(run_dir)
    out = []
    held = recorded_runs(ledger)
    for line in (run_dir / 'results.jsonl').read_text().splitlines():
        r = json.loads(line)
        run = f"{run_dir}#{r['puzzle']}"
        if run in held:
            continue
        completed = r['ticks'] is not None
        out.append(append({'suite': suite, 'arm': arm, 'item': r['puzzle'], 'seed': seed, 'flags': list(flags),
                           'completed': completed, 'cost': r['program_ticks'] if completed else None,
                           'first_tick': (r.get('first') or {}).get('ticks'), 'targets': None,
                           'program_ticks': r['program_ticks'], 'branches': r['branches'], 'seconds': r['seconds'],
                           'native_stops': r.get('native_stops', 0), 'max_program_ticks': max_program_ticks,
                           'executable_sha256': executable_sha256 or r.get('executable_sha256'),
                           'split_sha256': split_sha256(), 'checkpoint_sha256': None, 'training_cost': None,
                           'run': run}, ledger))
    return out


def print_comparison(result):
    time = result.get('measure') == 'centiseconds'
    better, worse, what = ('faster', 'slower', 'route time') if time else ('cheaper', 'dearer', 'cost')
    print(f"suite {result['suite']}: {result['b']} vs {result['a']} over {result['pairs']} pairs, by {what}")
    print(f"  completed {result['a']} {result['a_completed']}, {result['b']} {result['b_completed']}; "
          f"{result['b']} {better} {result['b_better']}, {worse} {result['b_worse']} (sign p {result['sign_p']:.3g})")
    ratio = result['median_ratio_b_over_a']
    if ratio:
        print(f"  both completed {result['both_completed']}: median {what} ratio {ratio['median']:.3f} "
              f"[{ratio['low']:.3f}, {ratio['high']:.3f}], Wilcoxon p {result['wilcoxon_log_ratio_p']:.3g}")
    print(f"  native stops {result['a']} {result['a_native_stops']}, {result['b']} {result['b_native_stops']}")
    width = max([len(i) for i in result['per_item']] + [4])
    print(f"  {'item':{width}} pairs  done A/B  better/worse  median A / B")
    for item, e in sorted(result['per_item'].items()):
        print(f"  {item:{width}} {e['pairs']:5}  {e['a_completed']:>3}/{e['b_completed']:<3}   "
              f"{e['b_better']:>3}/{e['b_worse']:<3}      {e['a_median']} / {e['b_median']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--ledger', type=Path, default=LEDGER)
    sub = parser.add_subparsers(dest='command', required=True)
    cmp_ = sub.add_parser('compare', help='arm B against arm A on one suite, paired per item and seed')
    cmp_.add_argument('--suite', required=True)
    cmp_.add_argument('a')
    cmp_.add_argument('b')
    cmp_.add_argument('--measure', choices=MEASURES, default='cost', help='branch ticks (cost) or route time')
    cmp_.add_argument('--json', action='store_true')
    lst = sub.add_parser('list', help='per (suite, arm): rows, completions, median cost')
    lst.add_argument('--suite')
    imp = sub.add_parser('import-puzzles', help='rows for a puzzles.py run directory')
    imp.add_argument('run_dir', type=Path)
    imp.add_argument('--suite', required=True)
    imp.add_argument('--arm', required=True)
    imp.add_argument('--flags', default='', help='the arm flags, space separated')
    imp.add_argument('--seed', type=int, required=True)
    imp.add_argument('--max-program-ticks', type=int, required=True)
    imp.add_argument('--executable-sha256')
    args = parser.parse_args()
    rows = load(args.ledger)
    if args.command == 'compare':
        result = compare(rows, args.suite, args.a, args.b, measure=args.measure)
        print(json.dumps(result, indent=1) if args.json else '', end='\n' if args.json else '')
        if not args.json:
            print_comparison(result)
    elif args.command == 'list':
        groups = {}
        for row in latest(rows).values():
            if args.suite and row['suite'] != args.suite:
                continue
            groups.setdefault((row['suite'], row['arm']), []).append(row)
        for (suite, arm), group in sorted(groups.items()):
            costs = [r['cost'] for r in group if r['completed']]
            print(f"{suite:12} {arm:24} rows {len(group):4}  completed {len(costs):4}  "
                  f"median cost {statistics.median(costs) if costs else '-'}")
    else:
        added = import_puzzles(args.run_dir, args.suite, args.arm, args.flags.split(), args.seed,
                               args.max_program_ticks, args.executable_sha256, ledger=args.ledger)
        print(json.dumps({'imported': len(added)}))


if __name__ == '__main__':
    main()
