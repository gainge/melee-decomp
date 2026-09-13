#!/usr/bin/env python3
"""Compare coarse scene-indexed observations from acknowledged Lua restores.

Does not establish internal callback phase or complete savestate state coverage.
Stops on first gameplay difference; keeps local traces for diagnosis.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

BASE = Path(__file__).resolve().parents[1]
RUN = BASE / 'local/lua-qualification/runtime/User/Research'
DIAGNOSTIC = {'cpu_time_bits', 'engine_time_lo', 'qread', 'qslots', 'fighter_error'}


def send(action, args):
    path = RUN / 'command.txt'
    old = path.read_text().split() if path.exists() else []
    seq = int(old[0]) + 1 if old else 1
    path.write_text(' '.join([str(seq), action, *map(str, args)]) + '\n')
    return seq


def gameplay(row):
    return {'scene': row['scene'], 'match_frame': row['match_frame'],
            'match_seconds': row['match_seconds'],
            'state': {k: v for k, v in row.get('state', {}).items() if k not in DIAGNOSTIC}}


def capture(slot, ticks, timeout):
    trace = RUN / 'trace.jsonl'
    offset = trace.stat().st_size
    seq = send('load', [slot])
    started = time.monotonic()
    ack = None
    samples = []
    first_scene = None
    buffer = b''
    with trace.open('rb') as stream:
        stream.seek(offset)
        while time.monotonic() - started < timeout:
            buffer += stream.read()
            lines = buffer.split(b'\n'); buffer = lines.pop()
            for line in lines:
                try:
                    row = json.loads(line)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
                if row.get('event') == 'error':
                    raise RuntimeError(f'Lua error: {row}')
                if row.get('event') == 'loaded' and row.get('command_id') == seq:
                    ack = dict(row, wall_seconds=time.monotonic() - started)
                if row.get('event') != 'sample' or ack is None:
                    continue
                if row.get('state', {}).get('major') != 15 or row.get('state', {}).get('minor') != 1:
                    raise RuntimeError('Restored fixture is not normal Target Test gameplay')
                if first_scene is None:
                    first_scene = row['scene']
                if row['scene'] < first_scene:
                    raise RuntimeError('Unexpected scene counter rewind during captured branch')
                samples.append(row)
                # Observe next scene so the preceding scene's last sample is final.
                if row['scene'] >= first_scene + ticks:
                    grouped = {}
                    counts = {}
                    variants = {}
                    for sample in samples:
                        scene = sample['scene']
                        if scene >= first_scene + ticks:
                            continue
                        state = gameplay(sample)
                        grouped[scene] = state
                        counts[scene] = counts.get(scene, 0) + 1
                        variants.setdefault(scene, set()).add(json.dumps(state, sort_keys=True))
                    expected = list(range(first_scene, first_scene + ticks))
                    if sorted(grouped) != expected:
                        raise RuntimeError('Missing scene counters in capture')
                    return {'load_ack': ack, 'first_scene': first_scene,
                            'elapsed_seconds': time.monotonic() - started,
                            'samples': samples, 'last_observations': [grouped[x] for x in expected],
                            'samples_per_scene': counts,
                            'distinct_gameplay_observations_per_scene': {k:len(v) for k,v in variants.items()}}
            if ack is None and time.monotonic() - started > 5:
                raise RuntimeError('No load acknowledgment within 5 seconds')
            time.sleep(0.01)
    raise RuntimeError('Capture timeout')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--slot', type=int, default=2)
    parser.add_argument('--ticks', type=int, default=600)
    parser.add_argument('--runs', type=int, default=3)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if not 1 <= args.slot <= 8 or args.ticks < 1 or args.runs < 2:
        parser.error('require slot 1..8, positive ticks and at least two runs')
    args.output.mkdir(parents=True, exist_ok=True)
    summary = {'status': 'running', 'boundary_validated': False,
               'scope': 'neutral input; last observation per scene counter; known to include next-tick partial state in current corpus',
               'slot': args.slot, 'ticks': args.ticks, 'requested_runs': args.runs, 'runs': []}
    try:
        send('input', ['-',128,128,128,128])
        time.sleep(0.1)
        baseline = None
        for index in range(args.runs):
            result = capture(args.slot, args.ticks, max(45,args.ticks/20))
            local = args.output / f'run-{index+1}.json'
            local.write_text(json.dumps(result, separators=(',', ':')) + '\n')
            observations = result['last_observations']
            digest = hashlib.sha256(json.dumps(observations, sort_keys=True).encode()).hexdigest()
            summary['runs'].append({'index':index+1,'first_scene':result['first_scene'],
                'sha256':digest,'elapsed_seconds':result['elapsed_seconds'],
                'load_ack_seconds':result['load_ack']['wall_seconds'],
                'sample_count':len(result['samples']),
                'multi_state_scenes':sum(n>1 for n in result['distinct_gameplay_observations_per_scene'].values())})
            print(json.dumps(summary['runs'][-1]), flush=True)
            if baseline is None:
                baseline = observations
            elif baseline != observations:
                mismatch = next(i for i,(a,b) in enumerate(zip(baseline,observations)) if a!=b)
                summary.update(status='divergence', first_difference={'index':mismatch,'baseline':baseline[mismatch],'candidate':observations[mismatch]})
                break
        else:
            summary['status'] = 'repeatability_only'
    except RuntimeError as exc:
        summary.update(status='rejected', error=str(exc))
    (args.output / 'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps({'status':summary['status'],'output':str(args.output)}),flush=True)
    return 0 if summary['status']=='repeatability_only' else 2


if __name__ == '__main__':
    raise SystemExit(main())
