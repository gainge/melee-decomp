#!/usr/bin/env python3
"""Compare same-build neutral branches using copied ring records, not live polls."""
import argparse
import hashlib
import json
from pathlib import Path
import time
BASE=Path(__file__).resolve().parents[1]
RUN=BASE/'local/ring-r21/runtime/User/Research'

def send(action,args):
    path=RUN/'command.txt'
    old=path.read_text().split() if path.exists() else []
    seq=int(old[0])+1 if old else 1
    path.write_text(' '.join([str(seq),action,*map(str,args)])+'\n')
    return seq

def capture(slot,ticks,output):
    trace=RUN/'trace.jsonl';offset=trace.stat().st_size
    request=send('load',[slot]);start=time.monotonic()
    rows=[];boundaries=[];anchor=None;ack=None;buffer=b''
    try:
        with trace.open('rb') as f:
            f.seek(offset)
            while time.monotonic()-start<max(30,ticks/20):
                buffer+=f.read();lines=buffer.split(b'\n');buffer=lines.pop()
                for line in lines:
                    row=json.loads(line);rows.append(row)
                    if row.get('event')=='error':raise RuntimeError(row)
                    if row.get('event')=='restore_epoch' and row.get('command_id')==request:anchor=row
                    if row.get('event')=='loaded' and row.get('command_id')==request:ack=row
                    if row.get('event')=='boundary' and ack is not None:
                        assert anchor is not None
                        if row['epoch']!=anchor['epoch']:raise RuntimeError('Unexpected restore epoch')
                        w=row['words']
                        if [w[str(i)] for i in (7,8,31,32,34,35,50)] != [15,1,56,10,1,23,0]:
                            raise RuntimeError('Not an active initialized Pichu Target Test record')
                        previous=boundaries[-1]['words']['1'] if boundaries else anchor['sequence']
                        if (w['1']-previous)%4294967296!=2:raise RuntimeError('Missing committed record')
                        boundaries.append(row)
                        if len(boundaries)==ticks:return {'anchor':anchor,'ack':ack,'records':boundaries,'elapsed_seconds':time.monotonic()-start}
                if ack is None and time.monotonic()-start>5:raise RuntimeError('Restore acknowledgment missing')
                time.sleep(.01)
        raise RuntimeError('Branch capture timed out')
    finally:
        output.write_text(json.dumps({'request':request,'events':rows},separators=(',',':'))+'\n')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--slot',type=int,default=2);p.add_argument('--ticks',type=int,default=600)
    p.add_argument('--runs',type=int,default=3);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if not 1<=a.slot<=8 or a.ticks<1 or a.runs<2:p.error('Invalid slot/ticks/runs')
    a.output.mkdir(parents=True,exist_ok=False)
    summary={'status':'running','runs':[],'scope':'same-build neutral copied-record repeatability; not nonperturbation or complete snapshot closure'}
    reference=None
    try:
        send('input',['-',128,128,128,128]);time.sleep(.2)
        for i in range(a.runs):
            result=capture(a.slot,a.ticks,a.output/f'events-{i+1}.json')
            words=[r['words'] for r in result['records']]
            digest=hashlib.sha256(json.dumps(words,sort_keys=True).encode()).hexdigest()
            summary['runs'].append({'run':i+1,'sha256':digest,'records':len(words),'first_sequence':words[0]['1'],'first_match_frame':words[0]['27'],'anchor':result['anchor'],'elapsed_seconds':result['elapsed_seconds']})
            (a.output/f'run-{i+1}.json').write_text(json.dumps(result,separators=(',',':'))+'\n')
            print(json.dumps(summary['runs'][-1]),flush=True)
            if reference is not None and words!=reference:
                index=next(j for j,(x,y) in enumerate(zip(reference,words)) if x!=y)
                summary.update(status='divergence',first_difference={'index':index,'reference':reference[index],'candidate':words[index]});break
            reference=words
        else:summary['status']='same_build_neutral_repeatability_pass'
    except (RuntimeError,AssertionError) as exc:summary.update(status='rejected',error=str(exc))
    (a.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(summary['status'],flush=True)
    return 0 if summary['status']=='same_build_neutral_repeatability_pass' else 2
if __name__=='__main__':raise SystemExit(main())
