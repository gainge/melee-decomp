"""Prepare bounded read-only diagnostic captures and compare qualified sidecars."""
import json
from datetime import datetime
from pathlib import Path
import re

from dtm_intake import ROOT, artifact, require
from dtm_native import artifact_path, load_case_file
from dtm_reference import fields
from iteration_cache import digest

FAMILIES = ('callbacks', 'collision', 'joints', 'rng', 'skeleton', 'generators')
# The skeleton family brackets each joint-sourced ECB load with the ECB and every
# joint of the fighter tree; dtm-diagnostics-v4 and later observe it.
SKELETON = 'mpColl_LoadECB_JObj'
# The generators family snapshots the generator and particle lists at entry to
# each effect pass of the effects profile. Their order decides which generator
# each shared draw feeds, and a reordering leaves the draw stream unchanged
# until emission timing moves; only dtm-diagnostics-v5 observes it.
SYMBOLS = ('Fighter_procAnim', 'Fighter_procCollPos', 'Fighter_procCollResolve', 'HSD_Rand', 'HSD_Randf')
# The effects profile also brackets the effect passes and records each RNG
# draw's caller, so particle-generator draws can be attributed.
CONTEXT = ('efLib_particles_proc_main', 'efLib_particles_proc_aux', 'hsd_8039EE24',
           'efAsync_QueueProcessDeferred')
CONTEXTS = {'fighter': (), 'effects': CONTEXT}
# Case capture-request schema -> profile -> (diagnostic request schema, probe).
# v2 capture requests need dtm-diagnostics-v3, which checks their expected_setup
# and observes the dtm-gameplay-v5 fighter state; v1 cases keep their runners.
ROUTES = {'btt.capture-request.v1': {'fighter': ('btt.diagnostic-request.v1', 'dtm-diagnostics-v1'),
                                     'effects': ('btt.diagnostic-request.v2', 'dtm-diagnostics-v2')},
          'btt.capture-request.v2': {profile: ('btt.diagnostic-request.v3', 'dtm-diagnostics-v3')
                                     for profile in CONTEXTS}}
SKELETON_ROUTE = ('btt.diagnostic-request.v4', 'dtm-diagnostics-v4')
GENERATORS_ROUTE = ('btt.diagnostic-request.v5', 'dtm-diagnostics-v5')
NATIVE_PREFIXES = ('native_scene_original_', 'native_original_')


def original_symbols():
    """(address, size, name) of every original function, sorted by address."""
    rows = []
    for match in re.finditer(r'^(\w+) = \.text:0x([0-9A-Fa-f]+); // type:function size:0x([0-9A-Fa-f]+)',
                             (ROOT/'config/GALE01/symbols.txt').read_text(), re.M):
        rows.append((int(match[2], 16), int(match[3], 16), match[1]))
    return sorted(rows)


def original_caller(address, table):
    value = int(address, 16)
    for start, size, name in table:
        if start <= value < start + size:
            return name
    raise ValueError('RNG caller outside original functions: ' + address)


def native_callers(executable, events):
    """Name the host function containing each draw's return address."""
    import subprocess
    listing = subprocess.run(['nm', '--defined-only', str(executable)], capture_output=True, text=True, check=True).stdout
    functions = sorted((int(f[0], 16), f[2]) for f in (line.split() for line in listing.splitlines())
                       if len(f) == 3 and f[1] in 'Tt')
    anchor = next(a for a, n in functions if n == 'native_diagnostic_rng')
    for event in events:
        if 'caller_offset' not in event:
            continue
        address = anchor + event.pop('caller_offset')
        name = max((f for f in functions if f[0] <= address), default=(0, None))[1]
        for prefix in NATIVE_PREFIXES:
            if name and name.startswith(prefix):
                name = name[len(prefix):]
        # GCC clones (part/isra/constprop) keep the original function's code.
        name = name and re.sub(r'\.(part|isra|constprop|cold)\.\d+$', '', name)
        event['caller'] = name
    return events


def capture_elapsed(capture):
    def parse(value):
        # .NET round-trip timestamps have seven fractional digits; Python3.10
        # accepts microseconds. Timing metadata does not enter gameplay parity.
        return datetime.fromisoformat(re.sub(r'(\.\d{6})\d+(?=Z|[+-])',r'\1',value).replace('Z','+00:00'))
    return (parse(capture['finished_utc'])-parse(capture['started_utc'])).total_seconds()


def hooks(families, context=()):
    # Keep enclosing callback context even when only RNG events are requested.
    symbols = SYMBOLS[:3] if families else ()
    symbols += SYMBOLS[3:] if 'rng' in families else ()
    symbols += (SKELETON,) if 'skeleton' in families else ()
    symbols += tuple(context)
    text = (ROOT/'config/GALE01/symbols.txt').read_text()
    return [dict(symbol=name, address=re.search(r'^'+name+r' = .text:0x([0-9A-Fa-f]+);', text, re.M)[1].lower())
            for name in symbols]


def request_profile(request):
    """(profile, probe) of a diagnostic request; v3 and v4 requests name their profile."""
    for schema,probe in (SKELETON_ROUTE,GENERATORS_ROUTE):
        if request.get('schema')==schema and request.get('profile') in CONTEXTS:
            return request['profile'],probe
    for routes in ROUTES.values():
        for profile,(schema,probe) in routes.items():
            if schema==request.get('schema') and (schema!='btt.diagnostic-request.v3' or request.get('profile')==profile):
                return profile,probe
    raise ValueError('unknown diagnostic request')


def runner_case_name(request, capture_request):
    """phase3 directory (-CaseName) holding this case's exact capture request.

    Re-recorded cases keep their request id (mario12-50-v5 is still
    mario-mario12-50), so the id alone can select an older request.
    """
    wanted=digest(request)
    names=[p.parent.name for p in sorted((ROOT/'research/target-test/local/phase3').glob('*/capture-request.json'))
           if digest(p)==wanted]
    preferred=capture_request['id'].removeprefix(capture_request['character']+'-')
    if preferred in names:
        return preferred
    require(len(names)==1,'case capture request has no unique phase3 directory')
    return names[0]


def prepare(report_path, window, families, output, profile='fighter'):
    report_path=Path(report_path).resolve(); report=json.loads(report_path.read_text())
    case,reference=load_case_file(report['case_file'])
    require(re.fullmatch(r'[0-9]+:[0-9]+',window or ''),'--window must be START:END')
    start,end=map(int,window.split(':'))
    require(1<=start<=end<=case['endpoint']['tick'],'diagnostic window outside qualified reference')
    selected=families.split(',')
    context=CONTEXTS[profile]
    require(selected and len(set(selected))==len(selected) and set(selected)<=set(FAMILIES),'unknown/duplicate diagnostic family')
    capture=artifact_path(next(a['path'] for a in case['artifacts'] if a['role']=='boundary_observations'))
    request=capture.parent/'capture-request.json'
    capture_request=json.loads(request.read_text())
    require(capture_request.get('schema') in ROUTES,'unknown case capture request')
    schema,probe=ROUTES[capture_request['schema']][profile]
    if 'skeleton' in selected:
        require(capture_request['schema']=='btt.capture-request.v2','skeleton diagnostics need a v2 case request')
        schema,probe=SKELETON_ROUTE
    if 'generators' in selected:
        require(capture_request['schema']=='btt.capture-request.v2' and profile=='effects',
                'generator diagnostics need a v2 case request and the effects profile')
        schema,probe=GENERATORS_ROUTE
    case_name=runner_case_name(request,capture_request)
    output=Path(output).resolve(); require(not output.exists(),'preserve diagnostic output')
    output.mkdir(parents=True)
    document=dict(schema=schema,case_id=case['id'],case_file=str(Path(report['case_file']).resolve()),
                  source_report=artifact('source_report',report_path),case_request_sha256=digest(request),
                  reference_capture=artifact('reference_capture',capture),window=[start,end],families=selected,
                  hooks=hooks(selected,context),entities=['selected_fighter'],
                  joints=['tree'] if 'skeleton' in selected else ['root'],
                  limits=['Selected scheduler callbacks, floor summaries, fighter joints and shared RNG draws only.',
                          'Raw matrices are observed without evaluating dirty transforms; no complete contact coverage.'])
    if schema in ('btt.diagnostic-request.v3','btt.diagnostic-request.v4','btt.diagnostic-request.v5'):
        document['profile']=profile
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
                        diagnostic=dict(window=f'{start}:{end}',mask=sum(1<<FAMILIES.index(f) for f in selected),context=bool(context)))
    events=[e for e in native['diagnostics'] if 'diagnostic' in e]
    if context:
        events=native_callers(Path(report['command'][0]),events)
    else:
        for event in events: event.pop('caller_offset',None)
    for event in events:
        if event.get('entity')=='context' and event['symbol'] not in context: raise ValueError('unrequested native context hook')
    events=[e for e in events if e.get('entity')!='context' or context]
    (output/'native-diagnostics.json').write_text(json.dumps(dict(schema='btt.diagnostic-trace.v1',request_sha256=digest(path),events=events,native_result=native['result']),indent=2)+'\n')
    launcher=['/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-ExecutionPolicy','Bypass',
              '-File',r'C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts\dolphin-launch.ps1',
              '-Probe',probe,'-Trial',launch_name,'-ParametersFile',launch_name+'-launch.json']
    commands=dict(plan=launcher+['-Plan'],capture=launcher,
                  enqueue=['.venv/bin/python','-B','research/target-test/scripts/dolphin_queue.py','submit',
                           '--probe',probe,'--trial',launch_name,'--parameters-file',launch_name+'-launch.json'],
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
        if event['family']=='generators':
            # Snapshots, not brackets: one per effect pass, with no exit.
            require(event['phase']=='entry','generator snapshots are entry events')
        elif event['phase']=='entry':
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


def baseline_fields_equal(actual, expected):
    # Newer runners observe more fighter state than older baselines (dtm-gameplay-v5
    # fields); the baseline decides which fields must be preserved.
    observed=fields(actual)
    return all(observed.get(name)==value for name,value in fields(expected).items())


def import_diagnostics(request_path,capture_path,output):
    request_path=Path(request_path).resolve(); capture_path=Path(capture_path).resolve()
    request=json.loads(request_path.read_text())
    profile,probe=request_profile(request)
    context=CONTEXTS[profile]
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
    require(capture['runner_version']==probe and
            registry['probes'][capture['runner_version']]['sha256']==capture['script_sha256']==digest(capture_path.parent/'executed-runner.ps1'),
            'diagnostic runner identity differs')
    for file,key in [('input.dtm','movie_sha256'),('executed-support.ps1','support_sha256'),('executed-observer.cs','observer_sha256')]:
        require(digest(capture_path.parent/file)==capture[key],'diagnostic artifact changed: '+file)
    end=request['window'][1]
    require(len(capture['samples'])==end,'incomplete diagnostic baseline interval')
    for tick,(actual,expected) in enumerate(zip(capture['samples'],baseline['samples']),1):
        require(actual['tick']==tick and baseline_fields_equal(actual,expected),'instrumentation changed baseline at tick '+str(tick))
        for name in ('raw','master','copy','game','before','finish','movie_consumption','movie_after'):
            require(baseline_equal(name,actual[name],expected[name]),f'instrumentation changed {name} at tick {tick}')
    native_path=request_path.parent/'native-diagnostics.json'
    native=json.loads(native_path.read_text())
    require(native['schema']=='btt.diagnostic-trace.v1' and native['request_sha256']==digest(request_path),'native diagnostic request differs')
    expected=capture['diagnostic_events'];actual=native['events']
    if context:
        table=original_symbols()
        for event in expected:
            if 'caller_address' in event: event['caller']=original_caller(event.pop('caller_address'),table)
    else:
        # dtm-diagnostics-v3 records callers for both profiles; native fighter runs omit them.
        for event in expected: event.pop('caller_address',None)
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
            result=prepare(args.report,args.window,args.families,args.output,getattr(args,'profile','fighter'))
        else:
            require(args.request is not None and args.capture is not None,'import-diagnostics requires --request and --capture')
            result=import_diagnostics(args.request,args.capture,args.output)
        print(json.dumps(result,indent=2))
        return 0 if result.get('status','matched_diagnostics')=='matched_diagnostics' else 1
    except (ValueError,OSError,KeyError) as error:
        if not args.output.exists():args.output.mkdir(parents=True)
        (args.output/'rejection.json').write_text(json.dumps(dict(status='incomplete_diagnostics',detail=str(error)),indent=2)+'\n')
        print(str(error));return 1
