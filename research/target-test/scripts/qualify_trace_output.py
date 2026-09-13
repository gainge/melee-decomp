#!/usr/bin/env python3
"""Compare immediate versus deferred Lua output for restored neutral/jump branches."""
import hashlib
import json
from pathlib import Path
import time
from qualify_ring_repeats import RUN,send
BASE=Path(__file__).resolve().parents[1]

def trial(mode,button,output):
    trace=RUN/'trace.jsonl';offset=trace.stat().st_size
    request=send('trial',[mode,button,2,120]);start=time.monotonic();buf=b'';events=[]
    try:
        with trace.open('rb') as f:
            f.seek(offset)
            while time.monotonic()-start<15:
                buf+=f.read();lines=buf.split(b'\n');buf=lines.pop()
                for line in lines:
                    row=json.loads(line);events.append(row)
                    if row.get('event')=='error':raise RuntimeError(row)
                    if row.get('event')=='trace_trial_end' and row.get('command_id')==request:
                        records=[row['records'][str(i)] for i in range(1,121)]
                        words=[r['words'] for r in records]
                        if any([w[str(i)] for i in (7,8,31,32,34,35,50)]!=[15,1,56,10,1,23,0] for w in words):raise RuntimeError('Invalid active Pichu trial')
                        if any((y['1']-x['1'])%4294967296!=2 for x,y in zip(words,words[1:])):raise RuntimeError('Trial sequence gap')
                        return words
                time.sleep(.01)
        raise RuntimeError('Trace trial timeout')
    finally:output.write_text(json.dumps(events,separators=(',',':'))+'\n')

def main():
    output=BASE/'local/ring-r21/output-cadence';output.mkdir(exist_ok=False)
    summary={'status':'running','scope':'Lua immediate versus deferred output; C writer and Lua capture remain enabled in both modes','runs':[]};references={}
    try:
        for i,(button,mode) in enumerate([('-', 'immediate'),('-', 'deferred'),('-', 'deferred'),('X','immediate'),('X','deferred'),('X','deferred')],1):
            words=trial(mode,button,output/f'events-{i}.json')
            row={'run':i,'input':button,'mode':mode,'sha256':hashlib.sha256(json.dumps(words,sort_keys=True).encode()).hexdigest(),'first_sequence':words[0]['1'],'first_match_frame':words[0]['27']}
            summary['runs'].append(row);print(json.dumps(row),flush=True)
            if button in references and references[button]!=words:
                index=next(j for j,(x,y) in enumerate(zip(references[button],words)) if x!=y)
                summary.update(status='divergence',first_difference={'run':i,'index':index,'reference':references[button][index],'candidate':words[index]});break
            references[button]=words
        else:summary['status']='output_cadence_comparison_pass'
    except RuntimeError as exc:summary.update(status='rejected',error=str(exc))
    finally:
        send('input',['-',128,128,128,128])
        (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(summary['status'],flush=True)
    return 0 if summary['status']=='output_cadence_comparison_pass' else 2
if __name__=='__main__':raise SystemExit(main())
