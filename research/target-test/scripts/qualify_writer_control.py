#!/usr/bin/env python3
"""Same-layout C-writer on/off/on comparison at guest-accepted START/END boundaries."""
import argparse
import hashlib
import json
from pathlib import Path
import time
BASE=Path(__file__).resolve().parents[1]
RUN=BASE/'local/writer-r21/runtime/User/Research'

def send(action,args):
    path=RUN/'command.txt';prior=path.read_text().split()
    serial=int(prior[0])+1 if prior else 1
    path.write_text(' '.join([str(serial),action,*map(str,args)])+'\n')
    return serial

def projection(words):
    # Request serial in commit markers is protocol metadata, not game state.
    return {key:value for key,value in words.items() if key not in ('1','63')}

def domain(words,button,terminal=False):
    expected={7:15,8:1,31:56,32:10,33:10,34:1,35:23,50:0,51:0,52:0,54:0,55:0,57:0,60:2,61:24,62:0}
    if terminal:expected.update({50:1,51:4})
    for key,value in expected.items():
        if words[str(key)]!=value:raise RuntimeError(f'Invalid Pichu domain word {key}: {words[str(key)]}, expected {value}')
    if words['28']!=words['27']//60 or words['29']!=words['27']%60:raise RuntimeError('Timer width/identity mismatch')
    if words['10'] not in ([0] if button=='-' else [0,1024]):raise RuntimeError('Unexpected conditioned buttons')

def capture(mode,button,horizon,slot,path,terminal=False):
    trace=RUN/'trace.jsonl';offset=trace.stat().st_size
    serial=send('writer',[mode,button,slot,horizon]);start=time.monotonic();buffer=b'';events=[]
    try:
        with trace.open('rb') as f:
            f.seek(offset)
            while time.monotonic()-start<max(20,horizon/20):
                buffer+=f.read();lines=buffer.split(b'\n');buffer=lines.pop()
                for line in lines:
                    row=json.loads(line);events.append(row)
                    if row.get('event')=='error':raise RuntimeError(row)
                    if row.get('event')=='writer_end' and row.get('command_id')==serial:
                        domain(row['start'],button)
                        domain(row['finish'],button,terminal)
                        if (row['finish']['4']-row['start']['4'])%4294967296!=horizon:raise RuntimeError('Endpoint tick mismatch')
                        if row['finish']['6']-row['start']['6']!=horizon:raise RuntimeError('Eligible timer did not advance each tick')
                        elapsed=row['finish']['27']-row['start']['27']
                        if (not terminal and elapsed!=horizon) or (terminal and not 0<elapsed<horizon):raise RuntimeError('Gameplay timer outside selected endpoint contract')
                        if row['interiors']!=horizon-1:raise RuntimeError('Wrong interior count')
                        return row
                time.sleep(.01)
        raise RuntimeError('Writer trial timed out')
    finally:path.write_text(json.dumps(events,separators=(',',':'))+'\n')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--slot',type=int,default=2);p.add_argument('--horizons',default='1,8,60,120,600')
    p.add_argument('--terminal-game-over',action='store_true',help='Separate X/120 endpoint comparison requiring phase 1/outcome 4; does not relax the active-gameplay suite')
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    horizons=[int(x) for x in a.horizons.split(',')]
    if a.terminal_game_over:horizons=[120]
    if not 1<=a.slot<=8 or any(x<1 or x>600 for x in horizons):p.error('Invalid slot or horizons')
    a.output.mkdir(parents=True,exist_ok=False)
    summary={'status':'running','scope':'same executable/layout, common START/END and control hook; only N-1 interior ring captures differ','runs':[]}
    summary['endpoint_contract']='game_over_X_120' if a.terminal_game_over else 'active_gameplay'
    starts={}
    try:
        number=0
        for button in (('X',) if a.terminal_game_over else ('-','X')):
            for horizon in horizons:
                reference=None
                for arm,mode in [('A1','on'),('B','off'),('A2','on')]:
                    number+=1
                    row=capture(mode,button,horizon,a.slot,a.output/f'events-{number:02d}.json',a.terminal_game_over)
                    start=projection(row['start']);finish=projection(row['finish'])
                    info={'run':number,'input':button,'horizon':horizon,'arm':arm,'mode':mode,'request':row['command_id'],'epoch':row['epoch'],'start_frame':start['27'],'end_frame':finish['27'],'start_sha256':hashlib.sha256(json.dumps(start,sort_keys=True).encode()).hexdigest(),'end_sha256':hashlib.sha256(json.dumps(finish,sort_keys=True).encode()).hexdigest(),'interiors':row['interiors'],'ring_before':row['ring_before'],'ring_after':row['ring_after']}
                    summary['runs'].append(info);print(json.dumps(info),flush=True)
                    if button in starts and start!=starts[button]:
                        summary.update(status='start_divergence',first_difference={'run':number,'reference':starts[button],'candidate':start});raise StopIteration
                    starts[button]=start
                    if reference is not None and finish!=reference:
                        summary.update(status='endpoint_divergence',first_difference={'run':number,'reference':reference,'candidate':finish});raise StopIteration
                    reference=finish
        summary['status']='bounded_interior_writer_comparison_pass'
    except StopIteration:pass
    except RuntimeError as exc:summary.update(status='rejected',error=str(exc))
    finally:
        send('input',['-',128,128,128,128])
        (a.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(summary['status'],flush=True)
    return 0 if summary['status']=='bounded_interior_writer_comparison_pass' else 2
if __name__=='__main__':raise SystemExit(main())
