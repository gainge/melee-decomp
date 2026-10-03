"""Prepare bounded read-only diagnostic captures and compare qualified sidecars."""
import json
from datetime import datetime
from pathlib import Path
import re

from dtm_intake import ROOT, artifact, require
from dtm_native import artifact_path, load_case_file
from dtm_reference import fields
from iteration_cache import digest

FAMILIES = ('callbacks', 'collision', 'joints', 'rng')
SYMBOLS = ('Fighter_procAnim', 'Fighter_procCollPos', 'Fighter_procCollResolve', 'HSD_Rand', 'HSD_Randf')


def capture_elapsed(capture):
    def parse(value):
        # .NET round-trip timestamps have seven fractional digits; Python3.10
        # accepts microseconds. Timing metadata does not enter gameplay parity.
        return datetime.fromisoformat(re.sub(r'(\.\d{6})\d+(?=Z|[+-])',r'\1',value).replace('Z','+00:00'))
    return (parse(capture['finished_utc'])-parse(capture['started_utc'])).total_seconds()


def hooks(families):
    # Keep enclosing callback context even when only RNG events are requested.
    symbols = SYMBOLS[:3] if families else ()
    symbols += SYMBOLS[3:] if 'rng' in families else ()
    text = (ROOT/'config/GALE01/symbols.txt').read_text()
    return [dict(symbol=name, address=re.search(r'^'+name+r' = .text:0x([0-9A-Fa-f]+);', text, re.M)[1].lower())
            for name in symbols]


def prepare(report_path, window, families, output):
    report_path=Path(report_path).resolve(); report=json.loads(report_path.read_text())
    case,reference=load_case_file(report['case_file'])
    require(re.fullmatch(r'[0-9]+:[0-9]+',window or ''),'--window must be START:END')
    start,end=map(int,window.split(':'))
    require(1<=start<=end<=case['endpoint']['tick'],'diagnostic window outside qualified reference')
    selected=families.split(',')
    require(selected and len(set(selected))==len(selected) and set(selected)<=set(FAMILIES),'unknown/duplicate diagnostic family')
    capture=artifact_path(next(a['path'] for a in case['artifacts'] if a['role']=='boundary_observations'))
    request=capture.parent/'capture-request.json'
    capture_request=json.loads(request.read_text())
    # Current DTM runner retains its established request-directory lookup.
    case_name=capture_request['id'].removeprefix(capture_request['character']+'-')
    output=Path(output).resolve(); require(not output.exists(),'preserve diagnostic output')
    output.mkdir(parents=True)
    document=dict(schema='btt.diagnostic-request.v1',case_id=case['id'],case_file=str(Path(report['case_file']).resolve()),
                  source_report=artifact('source_report',report_path),case_request_sha256=digest(request),
                  reference_capture=artifact('reference_capture',capture),window=[start,end],families=selected,
                  hooks=hooks(selected),entities=['selected_fighter'],joints=['root'],
                  limits=['Selected scheduler callbacks, floor summaries, fighter root and shared RNG draws only.',
                          'Raw matrices are observed without evaluating dirty transforms; no complete joint/contact coverage.'])
    path=output/'diagnostic-request.json';path.write_text(json.dumps(document,indent=2)+'\n')
    launch_name='diagnostic-'+digest(path)[:16]
    launch_dir=ROOT/'research/target-test/local/captures/launch-requests'; launch_dir.mkdir(parents=True,exist_ok=True)
    for name,data in [(launch_name+'.json',document),(launch_name+'-launch.json',dict(CaseName=case_name,Count=end,DiagnosticRequest=launch_name+'.json'))]:
        target=launch_dir/name
        text=json.dumps(data,indent=2)+'\n'
        require(not target.exists() or target.read_text()==text,'diagnostic launch identity collision')
        if not target.exists():target.write_text(text)
    from dtm_native import execute_file
    native=execute_file(report['case_file'], Path(report['command'][0]),Path(report['asset_root']),output/'native',
                        diagnostic=dict(window=f'{start}:{end}',mask=sum(1<<FAMILIES.index(f) for f in selected)))
    events=[e for e in native['diagnostics'] if 'diagnostic' in e]
    (output/'native-diagnostics.json').write_text(json.dumps(dict(schema='btt.diagnostic-trace.v1',request_sha256=digest(path),events=events,native_result=native['result']),indent=2)+'\n')
    launcher=['/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-ExecutionPolicy','Bypass',
              '-File',r'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\dolphin-launch.ps1',
              '-Probe','dtm-diagnostics-v1','-Trial',launch_name,'-ParametersFile',launch_name+'-launch.json']
    commands=dict(plan=launcher+['-Plan'],capture=launcher,
                  import_command=['.venv/bin/python','-B','research/target-test/native/validate_case.py','import-diagnostics',
                                  '--request',str(path),'--capture',str(ROOT/f'research/target-test/local/captures/{launch_name}/result.json'),
                                  '--output','<fresh-directory>'])
    (output/'commands.json').write_text(json.dumps(commands,indent=2)+'\n')
    return commands


def validate_events(events, request):
    previous=(0,0)
    active=set()
    for event in events:
        require(event.get('diagnostic')=='btt.diagnostic-event.v1','unknown diagnostic event')
        coordinate=(event['tick'],event['ordinal'])
        require(request['window'][0]<=event['tick']<=request['window'][1] and coordinate>previous,
                'diagnostic event outside window or out of order')
        require(event['family'] in request['families'] and event['phase'] in ('entry','exit','draw'),
                'unrequested diagnostic event')
        require(event['symbol'] in [h['symbol'] for h in request['hooks']],'unknown diagnostic symbol')
        identity=(event['tick'],event['family'],event['entity'],event['symbol'])
        if event['phase']=='entry':
            require(identity not in active,'duplicate diagnostic entry')
            active.add(identity)
        elif event['phase']=='exit':
            require(identity in active,'diagnostic exit without entry')
            active.remove(identity)
        if event['family']=='rng':
            require(event['phase']=='draw' and (event['seed_before']*214013+2531011)&0xffffffff==event['seed_after'],
                    'invalid RNG diagnostic transition')
        previous=coordinate
    require(not active,'incomplete diagnostic callback boundary')


def baseline_equal(name, actual, expected):
    if name=='raw':
        # PADStatus is 11 bytes plus one ABI padding byte per port.
        # Queue copies may retain different padding; these are not controller input.
        return len(actual)==len(expected)==96 and all(actual[24*p:24*p+22]==expected[24*p:24*p+22] for p in range(4))
    return actual==expected


def import_diagnostics(request_path,capture_path,output):
    request_path=Path(request_path).resolve(); capture_path=Path(capture_path).resolve()
    request=json.loads(request_path.read_text())
    require(request['schema']=='btt.diagnostic-request.v1','unknown diagnostic request')
    case,reference=load_case_file(request['case_file'])
    capture=json.loads(capture_path.read_text(encoding='utf-8-sig'))
    require(capture.get('status')=='observed' and capture.get('runtime_closed') and capture.get('stable_installation_unchanged'),
            'incomplete diagnostic capture')
    require(digest(capture_path.parent/'diagnostic-request.json')==digest(request_path)==capture['diagnostic_request_sha256'],
            'diagnostic request identity changed')
    baseline_path=artifact_path(request['reference_capture']['path'])
    require(digest(baseline_path)==request['reference_capture']['sha256'],'baseline capture changed')
    baseline=json.loads(baseline_path.read_text(encoding='utf-8-sig'))
    for name in ('movie_sha256','dolphin_sha256','game_md5','embedded_configuration','initial_save_sha256','capture_request_sha256'):
        require(capture[name]==baseline[name], 'diagnostic origin/runtime differs: '+name)
    registry=json.loads((ROOT/'research/target-test/scripts/launch-probes.json').read_text())
    require(capture['runner_version']=='dtm-diagnostics-v1' and
            registry['probes'][capture['runner_version']]['sha256']==capture['script_sha256']==digest(capture_path.parent/'executed-runner.ps1'),
            'diagnostic runner identity differs')
    for file,key in [('input.dtm','movie_sha256'),('executed-support.ps1','support_sha256'),('executed-observer.cs','observer_sha256')]:
        require(digest(capture_path.parent/file)==capture[key],'diagnostic artifact changed: '+file)
    end=request['window'][1]
    require(len(capture['samples'])==end,'incomplete diagnostic baseline interval')
    for tick,(actual,expected) in enumerate(zip(capture['samples'],baseline['samples']),1):
        require(actual['tick']==tick and fields(actual)==fields(expected),'instrumentation changed baseline at tick '+str(tick))
        for name in ('raw','master','copy','game','before','finish','movie_consumption','movie_after'):
            require(baseline_equal(name,actual[name],expected[name]),f'instrumentation changed {name} at tick {tick}')
    native_path=request_path.parent/'native-diagnostics.json'
    native=json.loads(native_path.read_text())
    require(native['schema']=='btt.diagnostic-trace.v1' and native['request_sha256']==digest(request_path),'native diagnostic request differs')
    expected=capture['diagnostic_events'];actual=native['events']
    validate_events(expected,request);validate_events(actual,request)
    failure=None
    for index in range(max(len(expected),len(actual))):
        e=expected[index] if index<len(expected) else None
        a=actual[index] if index<len(actual) else None
        if e!=a:
            failure=dict(index=index,expected=e,actual=a);break
    covered=sorted(set(e['family'] for e in expected))
    missing=sorted(set(request['families'])-set(covered))
    incomplete_native=bool(failure and failure['actual'] is None)
    result=dict(schema='btt.diagnostic-comparison.v1',baseline_preserved=True,
                status='incomplete_diagnostics' if missing or incomplete_native else 'diagnostic_divergence' if failure else 'matched_diagnostics',
                first_failure=failure,observed_families=covered,unobserved_families=missing,
                window=request['window'],limits=request['limits'],
                capture_started_utc=capture.get('started_utc'),capture_finished_utc=capture.get('finished_utc'),
                capture_seconds=capture_elapsed(capture),
                artifacts=[artifact('request',request_path),artifact('capture',capture_path),artifact('native',native_path)])
    output=Path(output);require(not output.exists(),'preserve diagnostic comparison');output.mkdir(parents=True)
    (output/'diagnostic-comparison.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def cli(args):
    try:
        if args.command=='diagnose':
            require(args.report is not None,'diagnose requires --report')
            result=prepare(args.report,args.window,args.families,args.output)
        else:
            require(args.request is not None and args.capture is not None,'import-diagnostics requires --request and --capture')
            result=import_diagnostics(args.request,args.capture,args.output)
        print(json.dumps(result,indent=2))
        return 0 if result.get('status','matched_diagnostics')=='matched_diagnostics' else 1
    except (ValueError,OSError,KeyError) as error:
        if not args.output.exists():args.output.mkdir(parents=True)
        (args.output/'rejection.json').write_text(json.dumps(dict(status='incomplete_diagnostics',detail=str(error)),indent=2)+'\n')
        print(str(error));return 1
