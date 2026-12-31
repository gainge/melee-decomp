#!/usr/bin/env python3
"""Behavioral gate: rebuild the native harness from the current tree and run the
retained Dolphin-capture comparisons against the fresh build.

The harness compiles src/ with host GCC, so a match-preserving cleanup can still
change native behavior. The gate replaces source hashing: behavior is checked
against frozen captures, A/B/A determinism and (in the default tier) an
ASan/UBSan build.

Everything is written under --out-root (ignored build/ by default); nothing is
written into tracked paths. Each run gets its own timestamped report directory.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import iteration_cache
import toolchain

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ASSET_ROOT = ROOT / 'research/target-test/local/extracted/files'
STALE_MARKER = 'may predate the source tree'
KEEP_RUNS = 20          # newest report directories kept under <out-root>/native-gate-runs
SKIP_MARKER = 'skip:'   # a test without its fixture prints this and exits 0


def skip_reason(output):
    """The reason a passing test gave for skipping its checks, if it did."""
    return next((line.strip()[len(SKIP_MARKER):].strip() for line in output.splitlines()
                 if line.strip().startswith(SKIP_MARKER)), None)
TAIL_LINES = 40

PROBE = 'scene-start-probe'
TRANSITION = 'wait-transition-probe'
SKELETON = 'skeleton'


@dataclass(frozen=True)
class Test:
    name: str
    script: str
    # Flags record which optional arguments the script accepts.
    exe: str = PROBE
    report: bool = True
    stdout: bool = False
    rounds: bool = False
    compare: bool = False
    backend_dir: bool = False
    output_dir: bool = False
    sanitize_flag: bool = False
    quick: bool = False
    # Whether the sanitized tier runs it: a test that starts no engine process,
    # or only drives engine paths other tests already run sanitized (search
    # heuristics over the route server), gains nothing from a second run.
    sanitized: bool = True
    note: str = ''


TESTS = [
    Test('fighter_structure', 'test_fighter_structure.py', compare=True,
         note='setup isolation, shared assets, full-reference floors (coverage/ratchet-floors.json) and the stage-dispatch guard'),
    Test('iteration', 'test_iteration_gate.py', compare=True, note='acknowledged DTM streaming, first failure and verified caching'),
    Test('command_decode', 'test_command_decode.py', exe='command-decode-test', quick=True,
         note='every fighter archive motion script decodes with the native decoder; skips without assets'),
    Test('chains', 'test_chains.py',
         note="no dynamics chain gameplay reads is skipped: every fighter archive's script hitboxes, hurt capsules and body-collision parts against the native verdicts of each registered fighter, and a run that asks a skipped chain for a position stops; skips without assets"),
    Test('sqrt', 'test_sqrt.py', sanitized=False,
         note="the native square root is the original's estimate and Newton steps on all 2^32 floats"),
    Test('article_survey', 'test_article_survey.py', exe='article-survey-test', quick=True,
         note='every fighter archive article converts with the generic converter or is reported; registered fighters must convert; skips without assets'),
    Test('host_headers', 'test_host_headers.py', sanitized=False, quick=True,
         note='host header overrides apply, and reversed bit-field structs decode integers as on the GameCube'),
    Test('attribute_layout', 'test_attribute_layout.py', sanitized=False, quick=True,
         note='every fighter archive attribute float word, typed by its C struct, is finite; skips without assets'),
    Test('dtm_cases', 'test_dtm_cases.py', compare=True,
         note='cold-boot intake/mapping contracts, raw 512-tick capacity and rejection checks'),
    Test('fixed_start', 'test_fixed_start.py', quick=True,
         note='starts made without a capture: names and refusals, and every registered fighter begins on every course and answers its controller; skips without assets'),
    Test('runs', 'replay_runs.py',
         note='every registered run replays to its claimed result from a fixed start, and every tick agrees with coverage/run-digests.json; needs the assets and no capture'),
    Test('lab', 'test_lab.py', sanitized=False, report=False,
         note='the search API, the example strategies and the btt command: states branched from are those a cold run reaches, beam breaks targets, tweak shortens a run, wrong starts are refused in words; needs the assets and no capture'),
    Test('route', 'test_route.py',
         note='every qualified case as a route origin: recorded route ends as its case does, generated movies and pads round-trip; skips without cases'),
    Test('route_server', 'test_route_server.py',
         note='fork-snapshot branches print exactly what cold runs print after the snapshot tick; a native stop in a branch keeps the snapshot; kept snapshots branch as the server does; skips without cases'),
    Test('arena', 'test_arena.py', sanitized=False,
         note="the route arena: states kept as images are the fork server's at the same ticks whichever way and worker reached them, branches and programs from a slot end as the server's forks do (native stops included) and leave the slot as it was; skips without cases"),
    Test('trim', 'test_trim.py', sanitized=False,
         note="route trimming on the end of Fox's recorded route: completes sooner, cold run agrees, worker count does not change the edits; skips without cases"),
    Test('shortcuts', 'test_shortcuts.py', sanitized=False,
         note='grounded-window Mario shortcut preserves target order, rejects failed suffixes, and cold-replays; bounded native-only regression'),
    Test('shortcut_pipeline', 'test_shortcut_pipeline.py', sanitized=False, report=False, output_dir=True,
         note='optional discovery refinement preserves first routes and prefixes, handles completion and accounts for native failures'),
    Test('techniques', 'test_techniques.py',
         note="every fighter's hops leave the ground after its own jump squat, wavedashes land on the dodge tick, shield drops fall through platforms; skips without cases"),
    Test('navigation', 'test_navigation.py',
         note='movement options execute jumps and air dodges, motion telemetry matches frame replay, local refinement is reproducible, intermediate arrivals replay'),
    Test('sim', 'test_sim.py',
         note='simulation wrapper: deterministic tick and program steps replay by pads, forked episodes are independent, observations are well-formed, calibrated attributes order as physics does; skips without cases'),
    Test('envelopes', 'test_envelopes.py',
         note="projectile envelopes: synthetic reach seeding and covering, then Fox's measured envelope has lasers beyond strike range, its covering strike replays and breaks nothing it should not; skips without cases"),
    Test('families', 'test_families.py', sanitized=False,
         note="advantage-weighted proposal families: direction classes, technique classes, bandit weights; a short family-weighted Fox search credits families reproducibly; skips without cases"),
    Test('mined', 'test_mined.py', sanitized=False,
         note="mined macros: state classes, signatures, the mining rules on a synthetic log and library draws; a short logged Fox search mines a library that a second search replays reproducibly; skips without cases"),
    Test('graph', 'test_graph.py', sanitized=False,
         note="floor goals and the floor graph: a search toward every other floor from partway through Fox's recorded run is reproducible, its landing replays onto its floor and is verified and priced as an edge, one to a wrong floor is refused, and a short graph build writes a readable report; skips without cases"),
    Test('climbing', 'test_climbing.py', sanitized=False, quick=True,
         note='climbing distances made in arrays are those of the rules followed one state at a time, to the bit; no game assets needed'),
    Test('geometry', 'test_geometry.py', sanitized=False, quick=True,
         note='synthetic wall, floor, ceiling and platform guidance; no game assets needed'),
    Test('rng_steer', 'test_rng_steer.py', sanitized=False, quick=True,
         note='steered RNG codes hook the instruction after their draw and end with it, stay under the C-stick deadzone, and are exactly what a steered capture request carries; the DOL check skips without assets'),
    Test('intercept', 'test_intercept.py', sanitized=False, quick=True,
         note='a target that moves is met where it will be: met ahead, waited for, chased, shot at its place when the shot arrives; no game assets needed'),
    Test('throw_plan', 'test_throw_plan.py', sanitized=False, quick=True,
         note='a course reckoned from the throws surveyed: two far targets by the one throw that breaks both; no game assets needed'),
    Test('shot_survey', 'test_shot_survey.py', sanitized=False, quick=True,
         note='a course swept by blocks breaks what firing from every place of it does; no game assets needed'),
    Test('order_descent', 'test_order_descent.py', sanitized=False, quick=True,
         note="the descent's queues: the soonest each state of the course was had by any logged search, and the base's first targets down sooner by another order asked first; no game assets needed"),
    Test('fobj', 'test_fobj.py', sanitized=False, quick=True,
         note="joint animation key streams: every track of every course archive decodes and re-encodes to the same keys, Fox's moving target keys, synthetic float tracks sample where their points say; course archives optional"),
    Test('virtual_stage', 'test_virtual_stage.py',
         note="virtual stages: Fox's (moving targets, hazards), Pichu's (bound moving platforms), Young Link's (flippers), Zelda's and Sheik's recordings replay exactly through the trailer, generated moving, sloped and void stages (targets with no floor beneath), composed pieces and rotated stage elements load as written, a fighter runs up a 45-degree floor, and an easy moving stage is searched; skips without cases"),
    Test('stage_elements', 'test_stage_elements.py', sanitized=False, quick=True,
         note="stage elements without the engine: box unions merge into outlines (holes too), transforms keep areas, the default alcove rebuilds Fox's line for line, and every element under random knobs, mirrors, rotations and scales validates with each edge of the kind its direction implies, and the pieces and voids presets compose valid stages whose piece records match their targets and spawn"),
    Test('landings', 'test_landings.py', sanitized=False, quick=True,
         note="landing zones and search moves: slopes chain into flat runs as one zone, platforms and blocks are their own, positions find their zone, cells link to their stored ancestors by pad prefix and zone changes come out with their ticks; no game assets needed"),
    Test('macro', 'test_macro.py', sanitized=False, quick=True,
         note="the macro planner: the cost model's jump budget and tiers, a small stage (platform, a ledge only the rising special reaches, a pit target, a moving one) planned through all ten targets no slower than random orders, the DP equal to the best order of a re-plan's last three targets from an airborne state, an observed move becoming an edge, a target past every reach left out and a moving target's phase windows; no game assets needed"),
    Test('reachability', 'test_reachability.py', sanitized=False, quick=True,
         note="the optimistic reachability fill: Fox's course reachable everywhere, a thin sealed cell only through its shell and a thick one not at all, a target above the rise budget out of reach, and under 3 s a generated stage; course archives optional"),
    Test('stage_view', 'test_stage_view.py', sanitized=False, quick=True,
         note="stage viewer: the page's offsets (Python and, under node, JavaScript) rebuild expected_lines and target positions on every frame of generated stages and animated courses, split labels, overlays, the stage_elements contract, the server's API and path guard and the self-contained export; no build needed"),
    Test('search_dashboard', 'test_search_dashboard.py', sanitized=False, quick=True,
         note='dashboard launch validation, queue recovery, route snapshots and evidence with a temporary job store'),
    Test('run_view', 'test_run_view.py', sanitized=False, quick=True,
         note="run viewer: the btt.run.v1 envelope (make, validate, write, list), claims from every report shape (a horizon has no time), scanned run directories, pad decoding, line-change compression (Python and, under node, JavaScript), motion names from the decomp enums, the server's API and path guard, and on the build a short replay of an origin's recording with its cached document; replay skips without cases"),
    Test('learn_harness', 'test_learn_harness.py', sanitized=False, quick=True,
         note="learned-navigation harness without the engine: ledger statistics and censored pairing, report rows, the held-out suite emitter and split ranges, and the generator's frame, headroom, joint grouping and moving blocks"),
    Test('meso', 'test_meso.py',
         note="meso tasks on the engine: landings become tasks whose moved spawn stands the fighter on the start landing, a zone goal is reached exactly on standing on its landing, the scripted climb makes a 90-unit climb reproducibly, and an EnvBatch over the curriculum steps, resets and returns every world; skips without the qualified Fox case"),
    Test('meso_demos', 'test_meso_demos.py', sanitized=False,
         note="meso demonstrations on the engine: ActionsV2 and ActionsV3 decoding reproduce pads exactly and name what they cannot express (v3 recovers analog airdodges, chained dodges, held specials and shield drops), an oracle move lands before its archived child, decodes and replays to the same tick and state while a held special is dropped and counted, the scripted episode is rl_meso.rollout's own, shards round-trip and held-out suites are refused; skips without the qualified Fox case or numpy"),
    Test('meso_train', 'test_meso_train.py', sanitized=False,
         note="meso training on the engine: v2-to-v3 widening keeps v2 action probabilities in proportion, a v3 run warm-starts from v2 and exports, a v2 trainer refuses v3 checkpoints and demos, task lists derive in parallel and reload from their cache, demonstration shards load (a wrong width is refused), PPO with a value warm-up, start-world rotation and a decaying demonstration loss runs on three tiny stages and the demonstration loss falls, the checkpoint (task_kind meso) reloads, warm-starts and exports to an agreeing numpy policy, and the evaluation report holds every task's policy, script and random outcomes with per-band and oracle summaries; skips without torch, numpy or the qualified Fox case"),
    Test('rl_train', 'test_rl_train.py', sanitized=False,
         note="the target navigator's trainer through its command line: a stage-suite folder built by the oracle search on an easy generated stage, a tiny ActionsV2 run that evaluates every iteration and exports, and an ActionsV3 run warm-started from it that widens the heads, logs the provenance, evaluates with the wide action set, saves the v3 schema and exports a policy the search loads as a v3 target navigator; skips without torch, numpy or the qualified Fox case"),
    Test('rl_course', 'test_rl_course.py', sanitized=False,
         note="whole-course episodes along Fox's recorded clear: the course action vocabulary, the potential with and without a named goal, naming a goal (no time, paid in potential, held until its target breaks), lineage forks equal to cold prefixes before and after a replacement, frontier arrivals that replay to their keys and start episodes there, episode returns with the goal layer on and off (a completion's is its time and starting potential, above every failure's), routes that beat their lineage cold-running, and worker shards stepping, adopting and ranking; skips without numpy or the qualified Fox case"),
    Test('rl_tour', 'test_rl_tour.py', sanitized=False,
         note="tour segments and their table along Fox's recorded clear: a route's break states replay to their keys, the table keeps the earliest arrival per key, restores a displaced arrival when its successor proves barren, bounds the rest by the quickest segments seen and leaves alone entries that cannot beat the best route, segment returns are their rewards' sum (a success's is its time and potentials, a failure pays its horizon), offered arrivals are sooner than known and replay to their own state, demonstration segments start on their route toward the target it broke next, and worker shards step segments as two courses of one controller and take assignments; skips without numpy or the qualified Fox case"),
    Test('rl_tour_dig', 'test_rl_tour_dig.py', sanitized=False,
         note="a route's windows dug by several workers along Fox's recorded clear: windows run from the origin and from each break through the next targets of the route's order (targets broken on one tick share one), a dig seeded with its route holds the route's states in every stage with pads that replay to them, and two workers trading cells over a few windows write a route that completes no later than the one given; skips without numpy, torch or the qualified Fox case"),
    Test('frame_beam', 'test_frame_beam.py', sanitized=False,
         note="the frame-level beam search: a vocabulary's choices are the pads whose children have ever differed and only split with more expansions, an exchange with several snapshots pairs every reply with its request however the bytes arrive, the fine cell ignores the frame of motions where it changes nothing, and from the last break of Fox's recorded clear the search writes a route that completes no later than the one given and keeps what it learned of the fighter; skips the engine part without the qualified Fox case"),
    Test('frame_orders', 'test_frame_orders.py', sanitized=False,
         note="the frame-level search of orders: the ranking of orders by the cost model is the brute-force one and passes over orders searched, a pair of targets costs the fewest ticks a searched route took it and its guide distance at the pace until then, and along Fox's recorded clear the search asks the beam (a stand-in here) for the order the model likes best from where it leaves the kept order, with the kept order from the same tick as its control, and keeps it only when ahead of that; skips the engine part without the qualified Fox case; a route given as a seed teaches nothing and begins no order from its breaks, a known route teaches as the route does, and picks beyond the moves leave the orders one move away alone"),
    Test('pare', 'test_pare.py', sanitized=False,
         note="route paring: what may stand in a pad's place is plainer than it, and Fox's recorded clear with inputs that do nothing written over it comes back without them, every state of every tick and the finish as recorded; skips the engine part without the qualified Fox case"),
    Test('tidy', 'test_tidy.py', sanitized=False, quick=True,
         note="scratch folders named for their process are removed once it is gone and not before, and a tool tethered to its starter ends with it; no game assets needed"),
    Test('frame_course', 'test_frame_course.py', sanitized=False,
         note="the unattended loop round the order search, the trimmer and the frame beam, each a stand-in: the first round is the model's picks from the seed on the whole arena, later rounds three searches on a third each (joins, moves, and the picks beyond them) resumed from every report with the refined routes as known, a round's routes sooner than the best or near it are trimmed, passed over with other orders' routes as ways and trimmed again, it ends after rounds that keep nothing or at its target, and run again on its folder goes on from the next round; short of a target it then passes the soonest orders' routes whole with every niche's best kept first, once each, and a run that ends leaves one vocabulary, its searches' copies put together"),
    Test('unattended_search', 'test_unattended_search.py', sanitized=False, quick=True,
         note="what stands round an unattended search: a time to beat is the most frames that show less, the settings chosen for a course are ones the loop takes, "
              "and a watch says each thing of a loop's folder once; no game assets needed"),
    Test('learn', 'test_learn.py', sanitized=False,
         note="learned navigation on the engine: archive-tree pads replay to their logged states, a critic-guided, a policy-proposing and a meso-proposing search (rollouts toward the macro planner's next landing, rows tagged meso) are each reproducible for their seed, a checkpoint of another task kind or action set is refused, ActionsV2 hold and release edges, fixed-seed episodes step identically and replay cold; skips without cases or numpy"),
    Test('search', 'test_search.py', sanitized=False,
         note="archive search from Fox's recorded route: reproducible for its seed, archived routes replay to their states, the best route's cold run completes as reported; skips without cases"),
    Test('puzzles', 'test_puzzles.py', sanitized=False,
         note="navigation puzzles cut from Fox's recording: a prefixed, goal-bound search is reproducible with and without the pools and its solving route replays; skips without cases"),
    Test('tick', 'test_integrated_tick.py'),
    Test('integrated', 'test_integrated.py'),
    Test('numeric_audit', 'test_numeric_audit.py', sanitized=False, quick=True,
         note='original fused/sqrt/trig numerics per compiled function vs coverage/numeric-allowlist.json'),
    Test('course', 'test_course.py'),
    Test('scene', 'test_scene.py'),
    Test('neutral', 'test_neutral.py', exe=TRANSITION),
    Test('transition', 'test_transition.py', exe=TRANSITION, report=False),
    Test('fighter', 'test_fighter.py', exe=SKELETON, report=False, note='component'),
    Test('skeleton', 'test_skeleton.py', exe=SKELETON, report=False, note='component'),
    Test('wait', 'test_wait.py', exe=SKELETON, report=False, note='component'),
]
BY_NAME = {t.name: t for t in TESTS}


def command(test, build, reports, variant, quick, other_build):
    cmd = [sys.executable, '-B', str(HERE / test.script),
           '--executable', str(build / test.exe), '--asset-root', str(ASSET_ROOT)]
    base = reports / f'{variant}-{test.name}'
    if test.report:
        cmd += ['--report', str(base.with_suffix('.json'))]
    if test.stdout:
        cmd += ['--stdout', str(base.with_suffix('.stdout'))]
    if test.backend_dir:
        cmd += ['--stdout-dir', str(base) + '-raw']
    if test.output_dir:
        cmd += ['--output-dir', str(base)]
    if test.rounds:
        cmd += ['--rounds', '1' if quick else '3']
    if test.compare and other_build is not None:
        cmd += ['--compare-executable', str(other_build / test.exe)]
    if test.sanitize_flag and variant == 'sanitize':
        cmd += ['--sanitize']
    return cmd


def run_test(test, cmd, log_path, env):
    start = time.monotonic()
    proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    elapsed = time.monotonic() - start
    output = proc.stdout + proc.stderr
    log_path.write_text(output)
    return proc.returncode, elapsed, output


def build(out, sanitize, cc):
    cmd = [sys.executable, '-B', str(HERE / 'build_skeleton.py'), '--out', str(out), '--cc', cc]
    if sanitize:
        cmd.append('--sanitize')
    start = time.monotonic()
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return proc.returncode, time.monotonic() - start, proc.stdout + proc.stderr


def tail(text):
    return '\n'.join('      ' + line for line in text.rstrip().splitlines()[-TAIL_LINES:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--quick', action='store_true',
                        help='optimized build only, reduced test set and rounds')
    parser.add_argument('--list', action='store_true', help='list tests and exit')
    parser.add_argument('--only', nargs='+', metavar='NAME', help='run only these tests')
    parser.add_argument('--skip-build', action='store_true',
                        help='reuse --build-dir (optimized) and its "-sanitize" sibling')
    parser.add_argument('--build-dir', type=Path,
                        help='optimized build directory to reuse with --skip-build; '
                             'a sibling <dir>-sanitize is used for the sanitized tier when present')
    parser.add_argument('--out-root', type=Path, default=ROOT / 'build',
                        help='builds go to <out-root>/native-gate[-sanitize]; '
                             'reports to <out-root>/native-gate-runs/<timestamp>/')
    parser.add_argument('--jobs', type=int, default=os.cpu_count() or 1,
                        help='parallel tests (default: cpu count)')
    parser.add_argument('--no-sanitize', action='store_true', help='skip the sanitized tier')
    parser.add_argument('--cc', default=toolchain.DEFAULT_CC)
    args = parser.parse_args()

    if args.list:
        for t in TESTS:
            print(f'{t.name:18s} {"quick " if t.quick else "      "}{t.script}  {t.note}')
        return 0
    names = args.only or [t.name for t in TESTS if t.quick or not args.quick]
    unknown = [n for n in names if n not in BY_NAME]
    if unknown:
        parser.error(f'unknown test(s): {", ".join(unknown)} (see --list)')
    tests = [BY_NAME[n] for n in names]
    if not ASSET_ROOT.is_dir():
        parser.error(f'asset root missing: {ASSET_ROOT}')
    if args.skip_build and not args.build_dir:
        parser.error('--skip-build requires --build-dir')
    # A named build is reused; otherwise the gate would build elsewhere and
    # leave the named one untested.
    args.skip_build = args.skip_build or args.build_dir is not None

    out_root = args.out_root.resolve()
    opt_dir = (args.build_dir.resolve() if args.skip_build else out_root / 'native-gate')
    san_dir = opt_dir.with_name(opt_dir.name + '-sanitize')
    use_san = not args.quick and not args.no_sanitize
    if args.skip_build and use_san and not san_dir.is_dir():
        print(f'note: {san_dir} absent; sanitized tier skipped')
        use_san = False
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    reports = out_root / 'native-gate-runs' / stamp
    reports.mkdir(parents=True)
    for old in sorted((out_root / 'native-gate-runs').iterdir())[:-KEEP_RUNS]:
        shutil.rmtree(old, ignore_errors=True)
    before, after, removed = iteration_cache.prune()
    if removed:
        print(f'iteration cache: {before / 2**30:.1f} GiB over its cap; evicted {removed} entries '
              f'to {after / 2**30:.1f} GiB')

    failures = []
    build_times = {}
    if not args.skip_build:
        jobs = [('optimized', opt_dir, False)] + ([('sanitize', san_dir, True)] if use_san else [])
        print(f'building {", ".join(j[0] for j in jobs)} from current tree ...', flush=True)
        with ThreadPoolExecutor(len(jobs)) as pool:
            futures = {pool.submit(build, d, s, args.cc): (n, d) for n, d, s in jobs}
            for future in as_completed(futures):
                name, directory = futures[future]
                code, elapsed, output = future.result()
                build_times[name] = elapsed
                (reports / f'build-{name}.log').write_text(output)
                status = 'ok' if code == 0 else 'FAIL'
                print(f'  build {name:10s} {status}  {elapsed:6.1f}s  {directory}')
                if code:
                    failures.append(f'build {name}')
                    print(tail(output))
        if failures:
            print(f'\nGATE FAIL: {", ".join(failures)}')
            return 1

    env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0',
               UBSAN_OPTIONS='print_stacktrace=1')
    variants = [('optimized', opt_dir, san_dir if use_san else None)]
    if use_san:
        variants.append(('sanitize', san_dir, None))
    work = []
    for variant, directory, other in variants:
        for t in tests:
            tag = 'opt' if variant == 'optimized' else 'sanitize'
            # The optimized run already executes a compare test on the sanitized
            # build and checks the two builds agree; its other checks do not
            # depend on the executable.
            if tag == 'sanitize' and (t.compare or not t.sanitized):
                continue
            work.append((t, tag, command(t, directory, reports, tag, args.quick, other)))

    print(f'running {len(work)} test runs, {args.jobs} parallel; reports: {reports}', flush=True)
    results = []
    wall = time.monotonic()
    with ThreadPoolExecutor(args.jobs) as pool:
        futures = {pool.submit(run_test, t, cmd, reports / f'{tag}-{t.name}.log', env): (t, tag)
                   for t, tag, cmd in work}
        for future in as_completed(futures):
            t, tag = futures[future]
            code, elapsed, output = future.result()
            results.append((t, tag, code, elapsed, output))
            reason = skip_reason(output) if code == 0 else None
            status = 'FAIL' if code else 'SKIP' if reason else 'PASS'
            print(f'  {status}  {tag:8s} {t.name:18s} {elapsed:6.1f}s' + (f'  ({reason})' if reason else ''),
                  flush=True)
            if code:
                failures.append(f'{tag}:{t.name}')
                print(tail(output), flush=True)
    wall = time.monotonic() - wall

    stale = sorted({f'{tag}:{t.name}' for t, tag, _, _, out in results if STALE_MARKER in out})
    if stale:
        print(f'note: stale-source RuntimeWarning emitted by {", ".join(stale)}; '
              'the executable may predate the tree (rebuild)')
    skipped = sorted(f'{tag}:{t.name}' for t, tag, code, _, out in results if code == 0 and skip_reason(out))
    passed = len(results) - len([r for r in results if r[2]]) - len(skipped)
    print(f'\nbuild: ' + (', '.join(f'{k} {v:.1f}s' for k, v in build_times.items()) or 'skipped')
          + f'; tests: {wall:.1f}s wall; {passed}/{len(results)} passed, {len(skipped)} skipped')
    if failures:
        print(f'GATE FAIL: {", ".join(sorted(failures))}')
        return 1
    # Skips are not failures (a fixture may be absent on this host), but a pass
    # must not hide them.
    print('GATE PASS' + (f' with {len(skipped)} skipped: {", ".join(skipped)}' if skipped else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
