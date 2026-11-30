"""Spike: an order searched a section at a time, each section searched again along itself.

A section is from where the route stood when the target before last broke to the break of the next target
(two breaks, so that the state that takes the target between is the search's to choose). It is searched
once, and then again from the same tick with its own route as a way known (frame_beam --ways), for as long
as that gains: a first search finds a way through a section and the search along it finds a good one.
"""
import json, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT, CASE, BUILD, VOCABULARY = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
ORDER, BEAM, AGAIN = [int(slot) for slot in sys.argv[5].split(',')], sys.argv[6], int(sys.argv[7])
OUT.mkdir(parents=True, exist_ok=True)


def search(name, count, route, tick, way):
    """(the route to the break of the order's `count`th target, the tick of that break, {stage: the tick a
    state first reached it}) or None."""
    out = OUT / f'{name}.json'
    start = ['--route', str(route), '--from-tick', str(tick)] if route and tick else []
    command = [str(ROOT / '.venv/bin/python'), '-B', str(ROOT / 'research/target-test/native/frame_beam.py'), '--case', str(CASE),
               '--build-dir', str(BUILD), '--arena', '28', '--beam', BEAM, '--vocabulary', str(VOCABULARY), '--frozen',
               '--tables', str(OUT / 'tables'), '--lift', '--steer', *start, '--order', ','.join(map(str, ORDER)),
               '--until', str(count), *(['--ways', str(way)] if way else []), '--output', str(out)]
    subprocess.run(command, stdout=open(out.with_suffix('.txt'), 'w'), stderr=subprocess.STDOUT)
    until, log = out.with_suffix('.until.json'), out.with_suffix('.log.jsonl')
    rows = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    stages = {row['stage']: row['tick'] for row in rows if row.get('event') == 'stage'}
    if not until.exists() or count not in stages:
        return None
    return until, len(json.loads(until.read_text())['pads']), stages


started, route, back, breaks = time.time(), None, 0, []
for count in range(1, len(ORDER) + 1):
    best = search(f's{count:02d}-0', count, route, back, None)
    if best is None:
        print(json.dumps({'section': count, 'gave up': True}), flush=True)
        break
    tried = [best[1]]
    # Again along itself, from the section's beginning and from where its own route first has the target
    # between down, turn about, until neither gains: searched from one tick alone, a section whose first
    # search took a late cycle of its target took the same cycle again.
    stale = 0
    for again in range(1, AGAIN + 1):
        late = best[2].get(count - 1) if count > 1 else None
        begin = (best[0], late) if again % 2 == 0 and late else (route, back)
        found = search(f's{count:02d}-{again}', count, *begin, best[0])
        tried.append(found and found[1])
        if found is not None and found[1] < best[1]:
            if begin[1] != back:
                # Begun part way: the stages before are as the route begun from had them.
                found = (found[0], found[1], {**best[2], **{stage: tick for stage, tick in found[2].items() if stage >= count}})
            best, stale = found, 0
        else:
            stale += 1
            if stale == 2 or (stale == 1 and not late):
                break
    # The next section begins where a state first had this section's first target down (the target before
    # the one it has just broken): by then within this route's own ticks.
    route, back = best[0], best[2].get(count - 1, back) if count > 1 else 0
    breaks.append(best[1])
    print(json.dumps({'section': count, 'target': ORDER[count - 1], 'tick': best[1], 'searches': tried, 'next from': back,
                      'minutes': round((time.time() - started) / 60, 1)}), flush=True)
print(json.dumps({'order': ORDER, 'breaks': breaks, 'minutes': round((time.time() - started) / 60, 1)}), flush=True)
