#!/usr/bin/env python3
"""Bounded neutral/jump/neutral and repeated-jump restore checks, same build only."""
import argparse
import hashlib
import json
from pathlib import Path
import time
from qualify_ring_repeats import capture,send

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--slot',type=int,default=2);p.add_argument('--ticks',type=int,default=120)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.ticks<1 or not 1<=a.slot<=8:p.error('Invalid ticks/slot')
    a.output.mkdir(parents=True,exist_ok=False)
    plan=[('A1','-'),('B1','X'),('B2','X'),('B3','X'),('A2','-')]
    summary={'status':'running','scope':'constant neutral or X, same savestate/build, 120 ticks by default; no complete snapshot or nonperturbation claim','runs':[]}
    sequences={}
    try:
        for name,button in plan:
            send('input',[button,128,128,128,128]);time.sleep(.2)
            result=capture(a.slot,a.ticks,a.output/(name+'-events.json'))
            (a.output/(name+'.json')).write_text(json.dumps(result,separators=(',',':'))+'\n')
            words=[r['words'] for r in result['records']];sequences[name]=words
            row={'name':name,'input':button,'sha256':hashlib.sha256(json.dumps(words,sort_keys=True).encode()).hexdigest(),'anchor':result['anchor'],'first_match_frame':words[0]['27'],'records':len(words),'conditioned_buttons':sorted({w['10'] for w in words}),'actions':sorted({w['36'] for w in words})}
            summary['runs'].append(row);print(json.dumps(row),flush=True)
            expected='A1' if name=='A2' else 'B1' if name in ('B2','B3') else None
            if expected and words!=sequences[expected]:
                index=next(i for i,(x,y) in enumerate(zip(sequences[expected],words)) if x!=y)
                summary.update(status='divergence',first_difference={'run':name,'reference':expected,'index':index,'reference_words':sequences[expected][index],'candidate_words':words[index]});break
        else:
            # Input difference alone is insufficient; fighter state must respond.
            changed=[i for i,(x,y) in enumerate(zip(sequences['A1'],sequences['B1'])) if any(x[str(k)]!=y[str(k)] for k in (36,37,38,39,40,41,42,43))]
            if not changed:raise RuntimeError('X branch did not change captured fighter state')
            summary.update(status='same_build_ABA_and_jump_repeatability_pass',fighter_difference_count=len(changed),first_fighter_difference=changed[0])
    except (RuntimeError,AssertionError) as exc:summary.update(status='rejected',error=str(exc))
    finally:
        send('input',['-',128,128,128,128])
        (a.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(summary['status'],flush=True)
    return 0 if summary['status']=='same_build_ABA_and_jump_repeatability_pass' else 2
if __name__=='__main__':raise SystemExit(main())
