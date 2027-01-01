"""Execute a qualified cold-boot case with raw controller transport."""
import copy
import functools
import json
import errno
import os
from pathlib import Path
import re
import struct

from dtm_intake import ROOT, artifact, canonical, locate, read_json, require, verify
from dtm_reference import REFERENCE, build_case, IncompleteReference
import rng_steer
from runtime_backend import package_recipes
from validation_contracts import validate

HERE = Path(__file__).resolve().parent
MODULE_DIRS = (HERE, ROOT/'research/target-test/scripts')
_IMPORT = re.compile(r'^(?:from\s+(\w+)\s+import|import\s+(\w+))', re.M)


def artifact_path(path):
    return locate(path)


@functools.lru_cache(maxsize=None)
def module_closure(names):
    """Local modules the named modules import, transitively: the code that decodes a reference."""
    seen, queue = {}, list(names)
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        found = next((d/(name+'.py') for d in MODULE_DIRS if (d/(name+'.py')).is_file()), None)
        if found is None:
            continue
        seen[name] = found
        queue.extend(a or b for a, b in _IMPORT.findall(found.read_text()))
    return sorted(seen.values())


def normalized_paths(case):
    """The case with every artifact path in canonical form, for location-independent comparison."""
    case = copy.deepcopy(case)
    for entries in (case['artifacts'], case['origin']['artifacts']):
        for entry in entries:
            entry['path'] = canonical(entry['path'])
    return case


def load_case_file(path, cache_root=None, cache_info=None):
    path=Path(path).resolve()
    case=validate(json.loads(path.read_text()))
    require(case['schema']=='btt.case.v2','external cases require the cold-boot v2 contract')
    capture=next(a for a in case['artifacts'] if a['role']=='boundary_observations')
    capture_path=locate(capture['path'])
    clip=case['endpoint']['tick'] if case['id'].endswith('-through-'+str(case['endpoint']['tick'])) else None
    from iteration_cache import key, ledger, digest, portable, touch
    request_path=capture_path.parent/'capture-request.json'
    reference_path=path.parent/REFERENCE
    if not reference_path.is_file():
        raise IncompleteReference(f'{REFERENCE} is missing')
    dependencies=[path, request_path, capture_path, reference_path]
    def evidence_path(entry):
        return verify(entry) if entry['role']=='definitions' else locate(entry['path'])
    dependencies += [evidence_path(a) for a in case['artifacts']]
    dependencies += [capture_path.parent/name for name in ['input.dtm',*read_json(capture_path)['executed']]]
    # The decoded reference depends on the decoder's code, not on every script in the tree.
    dependencies += module_closure(('dtm_native', 'dtm_reference'))
    identity=ledger(dependencies)
    for entry in case['artifacts']:
        require(identity[portable(evidence_path(entry))]==entry['sha256'],
                'artifact hash mismatch: '+entry['role'])
    directory=Path(cache_root or ROOT/'build/native-iteration-cache')/'references'/key(identity)
    if cache_info is not None: cache_info['reference']=directory.exists()
    if directory.exists():
        manifest=json.loads((directory/'manifest.json').read_text())
        payload=directory/'qualified.json'
        require(manifest['identity']==identity and digest(payload)==manifest['sha256'],
                'corrupt qualified reference cache')
        cached=json.loads(payload.read_text())
        touch(directory)
        return validate(cached['case']),validate(cached['reference'])
    expected,reference=build_case(request_path,capture_path,clip)
    require(normalized_paths(case)==normalized_paths(expected),'case differs from qualified capture/request; prepare a new explicit case')
    actual=read_json(reference_path)
    if reference!=actual:
        raise IncompleteReference('reference trace changed or incomplete')
    import tempfile
    directory.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
        staged=Path(tmp)/'entry';staged.mkdir()
        payload=staged/'qualified.json'
        payload.write_text(json.dumps(dict(case=case,reference=reference)))
        (staged/'manifest.json').write_text(json.dumps(dict(identity=identity,sha256=digest(payload))))
        try: os.rename(staged,directory)
        except OSError as error:
            if error.errno not in (errno.EEXIST,errno.ENOTEMPTY): raise
            manifest=json.loads((directory/'manifest.json').read_text())
            require(manifest['identity']==identity and digest(directory/'qualified.json')==manifest['sha256'],
                    'corrupt concurrently prepared reference cache')
    return case,reference


def transport(case):
    inputs=case['input'];startup=inputs['startup'];rows=inputs['records']
    return (b'BTTRAW1\0'+struct.pack('>I',len(rows))+bytes.fromhex(startup['pad_lib'])+
            b''.join(bytes.fromhex(startup[k]) for k in ('master','copy','game'))+
            b''.join(bytes.fromhex(row['raw']) for row in rows))


def execute_file(case_path, executable, asset_root, output, cache_root=None, diagnostic=None):
    import time
    from iteration_cache import verify_build, package, ledger
    from stream_validation import run_stream
    started=time.monotonic()
    cache_info={}
    case,reference=load_case_file(case_path,cache_root,cache_info)
    reference_seconds=time.monotonic()-started
    output=Path(output).resolve();executable=Path(executable).resolve()
    asset_root=Path(asset_root).resolve()
    build_report=executable.parent/'build-report.json'
    verify_build(executable)
    require(not output.exists(),'preserve existing native result')
    output.mkdir(parents=True)
    timeline=output/'controller.raw';timeline.write_bytes(transport(case))
    cache_root=Path(cache_root or ROOT/'build/native-iteration-cache')
    started=time.monotonic()
    packages={};hits={}
    converters=ledger([*Path(__file__).parent.glob('prepare_*.py'),ROOT/'research/target-test/scripts/inspect_fighter_data.py',
                       Path(__file__).parent/'definitions.py', Path(__file__).parent/'runtime_backend.py'])
    setup, recipes = package_recipes(asset_root, case['origin']['setup'])
    for name, convert, assets in recipes:
        identity=dict(converters=converters, assets=ledger(asset_root/a for a in assets),
                      setup=setup, options='shared-course-v1')
        packages[name],hits[name]=package(cache_root,name,identity,convert)
    asset_seconds=time.monotonic()-started
    command=[str(executable),str(packages['startup']),str(case['endpoint']['tick']),
             '--dtm-course-probe','--controller-timeline='+str(timeline),
             '--status-package='+str(packages['status']),'--effect-package='+str(packages['effect']),
             '--seed='+str(case['origin']['initialization']['seed']),'--validation-stream']
    if case['origin']['initialization'].get('ibg'):
        command.append('--ibg')
    if case['origin']['initialization'].get('cstick'):
        command.append('--cstick')
    if case['origin']['initialization'].get('rng_codes'):
        command.append('--rng-codes')
        observed = next(a for a in case['artifacts'] if a['role'] == 'boundary_observations')
        rules = rng_steer.rules_in(read_json(locate(observed['path']))['gecko'])
        if rules:
            command.append('--rng-rules=' + ','.join(rules))
    (output/'command.json').write_text(json.dumps(command,indent=2)+'\n')
    provenance=[artifact('native_executable',executable),artifact('build_report',build_report),
                artifact('raw_transport',timeline),artifact('case',case_path),
                *[artifact(name+'_package',path) for name,path in packages.items()],
                *[artifact(name,Path(__file__).parent/name) for name in
                  ('dtm_native.py','dtm_reference.py','dtm_intake.py','validation_contracts.py',
                   'validation_compare.py','stream_validation.py','iteration_cache.py')]]
    report=run_stream(command,case,reference,output,provenance,diagnostic=diagnostic)
    failure=report['result']['first_failure']
    tick=failure['tick'] if failure else report['result']['matched_prefix']
    report.update(schema='btt.iteration-report.v1',command=command,setup=setup,
                  case_file=str(Path(case_path).resolve()),asset_root=str(asset_root),
                  input_context=[r for r in case['input']['consumption'] if r['scene_tick']==tick],
                  cache_hits=dict(hits,**cache_info),context_boundary=dict(tick=report['context'][0]['integrated_tick'],phase='completed_scene_tick') if report.get('context') else None,reference_artifacts=case['artifacts'],
                  reproduce=['.venv/bin/python','-B','research/target-test/native/validate_case.py','run',
                             '--case-file',str(Path(case_path).resolve()),'--build-dir',str(executable.parent),
                             '--asset-root',str(asset_root),'--output','<fresh-directory>'])
    build=json.loads(build_report.read_text())
    report['build_tree']=build.get('tree')
    if build.get('sanitized'):
        report['reproduce'].append('--sanitize')
    report['timings'].update(reference_load_seconds=reference_seconds,asset_preparation_seconds=asset_seconds,
                             capture_seconds=0.0)
    (output/'comparison.json').write_text(json.dumps(report,indent=2)+'\n')
    return report
