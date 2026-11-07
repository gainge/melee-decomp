"""Immutable four-port recording intake. Preparation is not replay qualification."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
from decimal import Decimal, InvalidOperation

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import recording
from definitions import CAPTURE_ONLY, COURSES, FIGHTERS, course_on, setup_for

ROOT = recording.ROOT
MAX_RECORDS = 100_000
MAX_TICKS = 10_000
REVISION = 'a9544510468740b77cf06ef28daaa65fe247fd32'
DOLPHIN_SHA256 = '7a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            digest.update(block)
    return digest.hexdigest()


def canonical(path):
    """Location-independent form of an artifact path.

    Files inside the checkout, including those recorded by an earlier checkout
    at another location (any path containing `research/target-test/`), are keyed
    repository-relative; Windows drive paths map to their WSL mount; anything
    else keeps its absolute path. Recorded hashes still decide whether the
    file a key names is the artifact.
    """
    text = str(path)
    match = re.match(r'^([A-Za-z]):[\\/](.*)', text)
    if match:
        text = '/mnt/' + match[1].lower() + '/' + match[2].replace('\\', '/')
    marker = text.replace('\\', '/').find('research/target-test/')
    # A recorded key is already repository-relative, whatever the working directory.
    if marker == 0:
        return text.replace('\\', '/')
    candidate = Path(text)
    # Resolve only when the plain form misses (see iteration_cache.portable).
    forms = (lambda: Path(os.path.abspath(text)), lambda: candidate.resolve() if candidate.exists() else candidate)
    for root in (ROOT, ROOT.resolve()):
        for form in forms:
            try:
                return form().relative_to(root).as_posix()
            except ValueError:
                continue
    if marker >= 0:
        return text[marker:]
    return str(Path(os.path.abspath(text)))


def locate(path):
    """The file a recorded artifact path names in this checkout."""
    key = canonical(path)
    return Path(key) if os.path.isabs(key) else ROOT / key


def artifact(role, path):
    return {'role': role, 'path': canonical(path), 'sha256': file_sha(locate(path))}


def verify(entry):
    path = locate(entry['path'])
    # Capture recipes are immutable by content, not by the current checkout.
    # Archive only bytes matching the recorded hash. Native definition edits
    # must not force another Dolphin capture of unchanged observed gameplay.
    if entry['role'] in ('definitions', 'clock_recipe'):
        frozen = ROOT/'research/target-test/local/qualified-recipes'/entry['sha256']
        if frozen.exists():
            require(file_sha(frozen) == entry['sha256'], 'corrupt frozen capture recipe')
            return frozen
        require(path.is_file() and file_sha(path) == entry['sha256'],
                'capture recipe missing or changed before archival: ' + entry['role'])
        frozen.parent.mkdir(parents=True, exist_ok=True)
        try:
            with frozen.open('xb') as stream:
                stream.write(path.read_bytes())
        except FileExistsError:
            pass
        require(file_sha(frozen) == entry['sha256'], 'capture recipe changed during archival')
        return frozen
    require(path.is_file() and file_sha(path) == entry['sha256'],
            f"artifact changed or missing: {entry['role']}: {path}")
    return path


def centiseconds(text):
    try:
        value = Decimal(text) * 100
        require(value.is_finite() and value > 0 and value == value.to_integral_value(),
                'expected time must be positive with at most two decimal places')
        return int(value)
    except InvalidOperation as error:
        raise ValueError('invalid expected time') from error


def decode(data, max_records=MAX_RECORDS):
    info = recording.header(data)
    require(type(max_records) is int and 0 < max_records <= 10_000_000, 'invalid record limit')
    require(info['input_polls'] <= max_records, 'movie exceeds configured record limit')
    require(data[137] == 1, 'cold-boot intake requires embedded movie configuration')
    require(data[209:229].hex() == REVISION, 'unrecognized Dolphin movie revision')
    require(data[153] == 0 and data[161] == 0, 'bongos/GBA controllers are unsupported')
    require(not any(data[163:169]), 'unrecognized reserved configuration bytes')
    records = []
    for index, values in enumerate(recording.RECORD.iter_unpack(data[256:])):
        flags, left, right, x, y, cx, cy = values
        # These are emulator samples, not signed SDK PADStatus values. Origin
        # subtraction, SI quantization and errors are observed during capture.
        records.append({'index': index, 'packed': data[256+8*index:264+8*index].hex(),
                        'buttons': flags & 0xfff, 'connected': bool(flags & 0x4000),
                        'get_origin': bool(flags & 0x8000), 'main': [x, y],
                        'cstick': [cx, cy], 'triggers': [left, right]})
    return {'schema': 'btt.movie.v1', 'record_count': info['input_polls'],
            'poll_groups': info['input_polls'] // 4,
            'header_frames': struct.unpack_from('<Q', data, 13)[0],
            'header_lag_frames': struct.unpack_from('<Q', data, 29)[0],
            'header_ticks': struct.unpack_from('<Q', data, 237)[0],
            'clock': info['clock'], 'game_md5': data[113:129].hex(),
            'revision': data[209:229].hex(), 'configuration_hex': data[137:169].hex(),
            'records': records}


def gzip_bytes(data):
    """Deterministic gzip (no name, mtime 0), so a document's hash depends only
    on its content. Per-tick captures and traces compress about 30:1."""
    return gzip.compress(data, compresslevel=6, mtime=0)


def read_json(path):
    """A JSON document, gzip-compressed when its name ends in .gz."""
    data = Path(path).read_bytes()
    return json.loads((gzip.decompress(data) if str(path).endswith('.gz') else data).decode('utf-8-sig'))


def write_bundle(output, documents, copies=()):
    """Write documents into a fresh directory at once; a name ending in .gz is
    stored compressed."""
    output = Path(output).resolve()
    require(not output.exists(), 'preserve existing output; choose a fresh directory')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.prepare-', dir=output.parent) as folder:
        stage = Path(folder)
        for name, doc in documents.items():
            text = (json.dumps(doc, indent=None if name.endswith('.gz') else 2) + '\n').encode()
            (stage / name).write_bytes(gzip_bytes(text) if name.endswith('.gz') else text)
        for name, data in copies:
            (stage / name).write_bytes(data)
        stage.rename(output)


def prepare(provenance, output, expected_time=None, bounded_ticks=None,
            max_records=MAX_RECORDS, max_ticks=MAX_TICKS, expect_failure=False, course=None):
    """`course` (a COURSES name other than the character's own) prepares a
    mismatch request (schema v3) that the capture reaches by forcing the stage."""
    provenance = Path(provenance).resolve()
    stored = json.loads(provenance.read_text())
    movie = (provenance.parent / stored['recording']['path']).resolve()
    require(movie.parent == provenance.parent, 'recording path escapes stored run')
    data = movie.read_bytes()
    require(sha(data) == stored['recording']['sha256'], 'stored movie hash mismatch')
    boot_path = recording.boot_for(data)
    boot = boot_path.read_bytes()
    character, info, prefix = recording.validate(data, boot)
    require(stored['boot_sha256'] == sha(boot), 'boot hash mismatch')
    require(data[113:129] == boot[113:129], 'recording game image identity differs from boot')
    require(data[137:169] == boot[137:169], 'recording configuration differs from qualified boot envelope')
    for key, expected in [('character', character), ('clock', info['clock']),
                          ('input_polls', info['input_polls']), ('boot_prefix_polls', prefix)]:
        require(stored[key] == expected, f'provenance {key} mismatch')
    require(data[256:256+(prefix+4)*8] == boot[256:256+(prefix+4)*8],
            'movie changed the first Start-release poll group')
    require(character in FIGHTERS or character in CAPTURE_ONLY, 'unregistered fighter definition')
    require(type(max_ticks) is int and 0 < max_ticks <= 1_000_000, 'invalid tick limit')
    require([expected_time is not None, bounded_ticks is not None, expect_failure].count(True) == 1,
            'choose an expected completion time, an expected failure or an explicit bounded interval')
    if bounded_ticks is not None:
        require(type(bounded_ticks) is int and 0 < bounded_ticks <= max_ticks, 'invalid bounded interval')
    decoded = decode(data, max_records)
    request = {'schema': 'btt.capture-request.v1', 'id': f"{character}-{stored['name']}",
               'status': 'pending_replay', 'character': character,
               'endpoint': {'kind': 'bounded' if bounded_ticks is not None else 'terminal',
                            'expected_centiseconds': centiseconds(expected_time) if expected_time is not None else None,
                            'tick': bounded_ticks,
                            'outcome': 6 if expected_time is not None else 4 if expect_failure else None},
               'limits': {'max_records': max_records, 'max_ticks': max_ticks},
               'runtime_sha256': DOLPHIN_SHA256,
               'artifacts': [artifact('movie', movie), artifact('provenance', provenance),
                             artifact('boot_movie', boot_path),
                             artifact('clock_profiles', recording.PROFILES)],
               'movie': {k: v for k, v in decoded.items() if k != 'records'}}
    request.update(schema='btt.capture-request.v2', expected_setup=setup_for(character))
    if course is not None and setup_for(character, course) != setup_for(character):
        require(character not in CAPTURE_ONLY, 'capture-only fighters have no mismatch pairings')
        request.update(schema='btt.capture-request.v3', expected_setup=setup_for(character, course),
                       force_stage=COURSES[course].external_kind)
    request['artifacts'] += [artifact('definitions', Path(__file__).parent/'definitions.py'),
                             artifact('clock_recipe', SCRIPTS/'inject_clock.py')]
    for entry in request['artifacts']:
        if entry['role'] in ('definitions', 'clock_recipe'):
            entry['path'] = canonical(verify(entry))
    write_bundle(output, {'capture-request.json': request, 'movie.json': decoded})
    return request


GENERATED_ROLES = {'movie', 'boot_recipe', 'definitions'}


def gecko_for(character, course=None):
    """The codes a generated-boot capture of `character` (on `course`) runs:
    Boot to Break the Targets, unlock-all, Force Character and, for a mismatch
    pairing, Force Stage."""
    import dolphin_linux as dl
    css = {'ice-climbers': 0x0E, 'sheik': 0x12}.get(character, FIGHTERS[character].selection)
    codes = [dl.BOOT_TO_BTT, dl.UNLOCK_ALL, dl.force_character(css)]
    if course is not None and setup_for(character, course) != setup_for(character):
        codes.append(dl.force_stage(COURSES[course].external_kind))
    return [{'name': name, 'lines': lines} for name, lines in codes]


def endpoint_for(expected_time=None, bounded_ticks=None, expect_failure=False, max_ticks=MAX_TICKS):
    require([expected_time is not None, bounded_ticks is not None, expect_failure].count(True) == 1,
            'choose an expected completion time, an expected failure or an explicit bounded interval')
    if bounded_ticks is not None:
        require(type(bounded_ticks) is int and 0 < bounded_ticks <= max_ticks, 'invalid bounded interval')
    return {'kind': 'bounded' if bounded_ticks is not None else 'terminal',
            'expected_centiseconds': centiseconds(expected_time) if expected_time is not None else None,
            'tick': bounded_ticks, 'outcome': 6 if expected_time is not None else 4 if expect_failure else None}


def prepare_generated(movie, character, name, output, course=None, runtime_identity=None, expected_time=None,
                      bounded_ticks=None, expect_failure=False, max_records=MAX_RECORDS, max_ticks=MAX_TICKS):
    """A capture request (schema v4) for a movie that begins with the generated
    boot (scripts/boot_movie.py), captured on a Linux runtime with gecko codes
    choosing the character and, for a mismatch pairing, the course."""
    import dolphin_linux as dl
    recording.slug(name)
    require(character in FIGHTERS, 'unregistered fighter definition')
    movie = Path(movie).resolve()
    data = movie.read_bytes()
    decoded = decode(data, max_records)
    runtime = dl.runtime(runtime_identity)
    request = {'schema': 'btt.capture-request.v4', 'id': f'{character}-{name}', 'status': 'pending_replay',
               'character': character,
               'endpoint': endpoint_for(expected_time, bounded_ticks, expect_failure, max_ticks),
               'limits': {'max_records': max_records, 'max_ticks': max_ticks},
               'runtime': {'identity': runtime['identity'], 'manifest_sha256': runtime['manifest_sha256']},
               'artifacts': [artifact('movie', movie), artifact('boot_recipe', SCRIPTS / 'boot_movie.py'),
                             artifact('definitions', Path(__file__).parent / 'definitions.py')],
               'movie': {k: v for k, v in decoded.items() if k != 'records'},
               'expected_setup': setup_for(character, course) if course else setup_for(character),
               'gecko': gecko_for(character, course)}
    if course is not None and request['expected_setup'] != setup_for(character):
        request['force_stage'] = COURSES[course].external_kind
    for entry in request['artifacts']:
        if entry['role'] == 'definitions':
            entry['path'] = canonical(verify(entry))
    write_bundle(output, {'capture-request.json': request})
    return request


def load_generated_request(request):
    fields = set('schema id status character endpoint limits runtime artifacts movie expected_setup gecko'.split())
    require(set(request) in (fields, fields | {'force_stage'}), 'invalid capture request fields')
    require(request['status'] == 'pending_replay' and request['character'] in FIGHTERS, 'unsupported capture envelope')
    roles = {entry['role']: entry for entry in request['artifacts']}
    require(len(roles) == len(request['artifacts']) and set(roles) == GENERATED_ROLES, 'invalid capture artifact roles')
    for entry in request['artifacts']:
        verify(entry)
    course = course_on(request['expected_setup'].get('stage')) if type(request['expected_setup']) is dict else None
    require(course is not None and request['expected_setup'] == setup_for(request['character'], course.name),
            'incompatible expected setup')
    mismatch = request['expected_setup'] != setup_for(request['character'])
    require(request.get('force_stage') == (course.external_kind if mismatch else None), 'incompatible forced stage')
    require(request['gecko'] == gecko_for(request['character'], course.name if mismatch else None),
            'gecko codes differ from the codes this pairing boots with')
    data = locate(roles['movie']['path']).read_bytes()
    decoded = decode(data, request['limits']['max_records'])
    require(request['movie'] == {k: v for k, v in decoded.items() if k != 'records'}, 'request movie metadata differs from bytes')
    endpoint = request['endpoint']
    require(endpoint == endpoint_for(**({'bounded_ticks': endpoint['tick']} if endpoint['kind'] == 'bounded' else
                                       {'expect_failure': True} if endpoint['outcome'] == 4 else
                                       {'expected_time': f"{endpoint['expected_centiseconds'] / 100:.2f}"}),
                                    max_ticks=request['limits']['max_ticks']), 'invalid requested endpoint')
    return request


def load_request(path):
    request = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    schema = request.get('schema') if type(request) is dict else None
    if schema == 'btt.capture-request.v4':
        return load_generated_request(request)
    extra = {'btt.capture-request.v2': ' expected_setup', 'btt.capture-request.v3': ' expected_setup force_stage'}
    require(type(request) is dict and set(request)==set(
        ('schema id status character endpoint limits runtime_sha256 artifacts movie' +
         extra.get(schema, '')).split()), 'invalid capture request fields')
    require(schema in ('btt.capture-request.v1', 'btt.capture-request.v2', 'btt.capture-request.v3'),
            'unknown capture request')
    require(request['status']=='pending_replay' and (request['character'] in FIGHTERS or request['character'] in CAPTURE_ONLY) and
            request['runtime_sha256']==DOLPHIN_SHA256,'unsupported capture envelope')
    require(set(request['limits'])=={'max_ticks','max_records'} and
            type(request['limits']['max_ticks']) is int and 0<request['limits']['max_ticks']<=1000000,
            'invalid capture limits')
    roles={entry['role']:entry for entry in request['artifacts']}
    require(len(roles)==len(request['artifacts']) and set(roles)==({'movie','provenance','boot_movie','clock_profiles'} |
                ({'definitions','clock_recipe'} if schema!='btt.capture-request.v1' else set())),
            'invalid capture artifact roles')
    for entry in request['artifacts']:
        verify(entry)
    if schema=='btt.capture-request.v2':
        require(request['expected_setup']==setup_for(request['character']), 'incompatible expected setup')
    elif schema=='btt.capture-request.v3':
        course=course_on(request['expected_setup'].get('stage')) if type(request['expected_setup']) is dict else None
        require(course is not None and request['expected_setup']==setup_for(request['character'], course.name) and
                request['expected_setup']!=setup_for(request['character']) and
                request['force_stage']==course.external_kind, 'incompatible mismatch setup')
    else:
        require(request['character']=='pichu', 'legacy capture request only qualified Pichu')
    data=locate(roles['movie']['path']).read_bytes()
    decoded=decode(data,request['limits']['max_records'])
    require(request['movie']=={k:v for k,v in decoded.items() if k!='records'}, 'request movie metadata differs from bytes')
    boot=locate(roles['boot_movie']['path']).read_bytes()
    character,info,prefix=recording.validate(data,boot)
    provenance=json.loads(locate(roles['provenance']['path']).read_text())
    require(character==request['character'] and request['id']==f"{character}-{provenance['name']}" and
            provenance['clock']==info['clock'] and provenance['boot_prefix_polls']==prefix and
            provenance['recording']['sha256']==sha(data) and provenance['boot_sha256']==sha(boot),
            'request/provenance origin mismatch')
    require(data[113:129]==boot[113:129] and data[137:169]==boot[137:169] and
            data[256:256+(prefix+4)*8]==boot[256:256+(prefix+4)*8], 'incompatible boot prefix/configuration')
    endpoint=request['endpoint']
    require(set(endpoint)=={'kind','expected_centiseconds','tick','outcome'}, 'invalid requested endpoint')
    if endpoint['kind']=='terminal':
        # A completion asserts its displayed time; a failure (the stock lost) has none.
        completion=endpoint['outcome']==6
        require(endpoint['tick'] is None and endpoint['outcome'] in (4,6) and
                (type(endpoint['expected_centiseconds']) is int and endpoint['expected_centiseconds']>0
                 if completion else endpoint['expected_centiseconds'] is None),
                'invalid terminal expectation')
    else:
        require(endpoint['kind']=='bounded' and endpoint['outcome'] is None and endpoint['expected_centiseconds'] is None and
                type(endpoint['tick']) is int and 0<endpoint['tick']<=request['limits']['max_ticks'], 'invalid bounded expectation')
    return request
