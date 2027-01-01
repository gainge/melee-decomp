"""Capture requests for generated-boot movies, and the shared artifact rules.
Preparation is not replay qualification."""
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
from definitions import FIGHTERS, course_on, forced_course, setup_for
import rng_steer

ROOT = Path(__file__).resolve().parents[3]
MAX_RECORDS = 100_000
MAX_TICKS = 10_000
REVISION = 'a9544510468740b77cf06ef28daaa65fe247fd32'
HEADER_BYTES = 256
RECORD = struct.Struct('<H6B')
PORTS = 4
CLOCK_OFFSET = 129


def require(ok, message):
    if not ok:
        raise ValueError(message)


def slug(value):
    require(re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', value or ''),
            'Name must use lowercase letters, digits and single hyphens')
    return value


def header(data):
    require(len(data) >= HEADER_BYTES + 8 and (len(data) - HEADER_BYTES) % 8 == 0, 'Incomplete GameCube DTM')
    require(data[:10] == b'DTM\x1aGALE01' and data[10] == 0, 'Expected GALE01 GameCube DTM')
    require(data[11] == 15, 'Expected all four controller ports enabled')
    require(data[12] == 0, 'Expected a cold-boot recording; savestate-start DTMs are not supported')
    count = struct.unpack_from('<Q', data, 21)[0]
    require(count == (len(data) - HEADER_BYTES) // 8, 'DTM input count does not match its payload')
    require(count % PORTS == 0, 'Expected complete four-port poll groups')
    # Reset and disc-change flags would move the game off the booted path.
    require(not any(r[0] & 0x3000 for r in RECORD.iter_unpack(data[HEADER_BYTES:])),
            'Console reset/disc changes are not supported')
    return {'input_polls': count, 'frames': count // PORTS,
            'clock': struct.unpack_from('<Q', data, CLOCK_OFFSET)[0]}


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
    repository-relative; anything else keeps its absolute path. Recorded
    hashes still decide whether the file a key names is the artifact.
    """
    text = str(path)
    marker = text.find('research/target-test/')
    # A recorded key is already repository-relative, whatever the working directory.
    if marker == 0:
        return text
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
    if entry['role'] == 'definitions':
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
    info = header(data)
    require(type(max_records) is int and 0 < max_records <= 10_000_000, 'invalid record limit')
    require(info['input_polls'] <= max_records, 'movie exceeds configured record limit')
    require(data[137] == 1, 'cold-boot intake requires embedded movie configuration')
    require(data[209:229].hex() == REVISION, 'unrecognized Dolphin movie revision')
    require(data[153] == 0 and data[161] == 0, 'bongos/GBA controllers are unsupported')
    require(not any(data[163:169]), 'unrecognized reserved configuration bytes')
    records = []
    for index, values in enumerate(RECORD.iter_unpack(data[256:])):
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


GENERATED_ROLES = {'movie', 'boot_recipe', 'definitions'}


# What an origin may be booted with beyond its pairing's codes: each a mode of its own, chosen at cold boot and carried by the origin.
MODES = ('ibg', 'cstick', 'rng_codes')


def gecko_for(character, course=None, *, ibg=False, rng_codes=False, rng_seed=None, rules=None, cstick=False):
    """The codes a generated-boot capture of `character` (on `course`) runs:
    Boot to Break the Targets, unlock-all, Force Character and, for a mismatch
    pairing, Force Stage. IBG adds the registered match-rule write, `cstick` the one that
    lets the C-stick through in single-player modes, steered RNG
    the character's own code and rules (all there are, or those of the keys `rules`), and a
    chosen seed the code that sets it (rng_steer.py)."""
    import dolphin_linux as dl
    css = {'ice-climbers': 0x0E, 'sheik': 0x12}.get(character, FIGHTERS[character].selection)
    codes = [dl.BOOT_TO_BTT, dl.UNLOCK_ALL, dl.force_character(css)]
    forced = forced_course(character, course)
    if forced:
        codes.append(dl.force_stage(forced.external_kind))
    require(type(ibg) is bool, 'invalid IBG mode')
    if ibg:
        codes.append(dl.IBG)
    require(type(cstick) is bool, 'invalid C-stick mode')
    if cstick:
        codes.append(dl.CSTICK)
    require(type(rng_codes) is bool, 'invalid steered-RNG mode')
    if rng_codes:
        codes += [rng_steer.code_for(character), *rng_steer.rules_for(character, rules)]
    return [{'name': name, 'lines': lines} for name, lines in codes] + ([rng_steer.seed_code(rng_seed)] if rng_seed is not None else [])


def endpoint_for(expected_time=None, bounded_ticks=None, expect_failure=False, max_ticks=MAX_TICKS):
    require([expected_time is not None, bounded_ticks is not None, expect_failure].count(True) == 1,
            'choose an expected completion time, an expected failure or an explicit bounded interval')
    if bounded_ticks is not None:
        require(type(bounded_ticks) is int and 0 < bounded_ticks <= max_ticks, 'invalid bounded interval')
    return {'kind': 'bounded' if bounded_ticks is not None else 'terminal',
            'expected_centiseconds': centiseconds(expected_time) if expected_time is not None else None,
            'tick': bounded_ticks, 'outcome': 6 if expected_time is not None else 4 if expect_failure else None}


def prepare_generated(movie, character, name, output, course=None, runtime_identity=None, expected_time=None,
                      bounded_ticks=None, expect_failure=False, max_records=MAX_RECORDS, max_ticks=MAX_TICKS, ibg=False,
                      rng_codes=False, rng_seed=None, rules=None, cstick=False):
    """A capture request (schema v4) for a movie that begins with the generated
    boot (scripts/boot_movie.py), captured on a Linux runtime with gecko codes
    choosing the character and, for a mismatch pairing, the course."""
    import dolphin_linux as dl
    slug(name)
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
               'expected_setup': setup_for(character, course),
               'gecko': gecko_for(character, course, ibg=ibg, rng_codes=rng_codes, rng_seed=rng_seed, rules=rules, cstick=cstick)}
    if ibg:
        request['ibg'] = True
    if cstick:
        request['cstick'] = True
    if rng_codes:
        request['rng_codes'] = True
    if rng_seed is not None:
        request['rng_seed'] = rng_seed
    forced = forced_course(character, course)
    if forced:
        request['force_stage'] = forced.external_kind
    for entry in request['artifacts']:
        if entry['role'] == 'definitions':
            entry['path'] = canonical(verify(entry))
    write_bundle(output, {'capture-request.json': request})
    return request


def load_generated_request(request):
    fields = set('schema id status character endpoint limits runtime artifacts movie expected_setup gecko'.split())
    if 'ibg' in request:
        require(request['ibg'] is True, 'invalid IBG mode')
        fields.add('ibg')
    if 'cstick' in request:
        require(request['cstick'] is True, 'invalid C-stick mode')
        fields.add('cstick')
    if 'rng_codes' in request:
        require(request['rng_codes'] is True, 'invalid steered-RNG mode')
        fields.add('rng_codes')
    if 'rng_seed' in request:
        fields.add('rng_seed')      # (seed_code refuses one that is no seed)
    require(set(request) in (fields, fields | {'force_stage'}), 'invalid capture request fields')
    require(request['status'] == 'pending_replay' and request['character'] in FIGHTERS, 'unsupported capture envelope')
    roles = {entry['role']: entry for entry in request['artifacts']}
    require(len(roles) == len(request['artifacts']) and set(roles) == GENERATED_ROLES, 'invalid capture artifact roles')
    for entry in request['artifacts']:
        verify(entry)
    course = course_on(request['expected_setup'].get('stage')) if type(request['expected_setup']) is dict else None
    require(course is not None and request['expected_setup'] == setup_for(request['character'], course.name),
            'incompatible expected setup')
    mismatch = forced_course(request['character'], course.name) is not None
    require(request.get('force_stage') == (course.external_kind if mismatch else None), 'incompatible forced stage')
    require(request['gecko'] == gecko_for(request['character'], course.name if mismatch else None, ibg=request.get('ibg', False),
                                          rng_codes=request.get('rng_codes', False), rng_seed=request.get('rng_seed'),
                                          rules=rng_steer.rules_in(request['gecko']), cstick=request.get('cstick', False)),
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
    require(type(request) is dict and request.get('schema') == 'btt.capture-request.v4', 'unknown capture request')
    return load_generated_request(request)
