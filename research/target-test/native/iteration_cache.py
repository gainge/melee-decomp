"""Content-verified native build and immutable preparation caches.

Identities are content digests. Ledger keys are portable: a file inside the
checkout is keyed by its repository-relative path, so identities survive a
checkout move and a build directory's location is not part of a compile's
identity. Digests are memoized by (size, mtime_ns): a file whose size and
modification time are unchanged is trusted to have unchanged content, which
is the same trust a build system places in it; BTT_NO_DIGEST_CACHE=1 hashes
every file every time.
"""
import atexit
import errno
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[3]
CACHE_ROOT = ROOT / 'build/native-iteration-cache'
OUT_TOKEN = '@OUT@'
ROOT_TOKEN = '@ROOT@'

_lock = threading.Lock()
_memo = {}          # absolute path -> (size, mtime_ns, sha256)
_persisted = None   # loaded on first use; new entries are flushed at exit
_dirty = False


# The cache is content-addressed and immutable, so entries never go stale; it is
# bounded by size instead, evicting the least recently used entries (a hit
# refreshes an entry's mtime) once it passes the cap. BTT_CACHE_MAX_GB sets the
# cap; entries used within GRACE_SECONDS are kept so a concurrent run never loses
# an entry it just resolved.
STORES = ('objects', 'assets', 'contraction', 'references')
MAX_BYTES = int(float(os.environ.get('BTT_CACHE_MAX_GB', '8')) * 2**30)
GRACE_SECONDS = 1800


def touch(path):
    """Mark a cache entry used, for eviction order."""
    try:
        os.utime(path)
    except OSError:
        pass


def _entry_bytes(path):
    if path.is_dir():
        return sum(f.stat().st_size for f in path.rglob('*') if f.is_file())
    return path.stat().st_size


def prune(cache_root=None, max_bytes=None, grace=GRACE_SECONDS):
    """Evict least recently used entries until the cache is under 80% of its
    cap; returns (bytes before, bytes after, entries removed)."""
    import time
    root = Path(cache_root or CACHE_ROOT)
    max_bytes = MAX_BYTES if max_bytes is None else max_bytes
    entries = []
    for store in STORES:
        if (root / store).is_dir():
            for entry in (root / store).iterdir():
                try:
                    entries.append((entry.stat().st_mtime, _entry_bytes(entry), entry))
                except OSError:
                    continue
    total = before = sum(size for _, size, _ in entries)
    removed = 0
    if total > max_bytes:
        now = time.time()
        for mtime, size, entry in sorted(entries):
            if total <= 0.8 * max_bytes:
                break
            if now - mtime < grace:
                continue
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
            total -= size
            removed += 1
    return before, total, removed


def _hash_file(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def _store():
    global _persisted
    if _persisted is None:
        _persisted = {}
        if not os.environ.get('BTT_NO_DIGEST_CACHE'):
            try:
                _persisted = json.loads((CACHE_ROOT / 'digests.json').read_text())
            except (OSError, ValueError):
                _persisted = {}
            atexit.register(_flush)
    return _persisted


def _flush():
    if not _dirty or os.environ.get('BTT_NO_DIGEST_CACHE'):
        return
    with _lock:
        merged = {}
        try:
            merged = json.loads((CACHE_ROOT / 'digests.json').read_text())
        except (OSError, ValueError):
            pass
        merged.update(_persisted)
        try:
            CACHE_ROOT.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile('w', dir=CACHE_ROOT, delete=False) as stream:
                json.dump(merged, stream)
            os.replace(stream.name, CACHE_ROOT / 'digests.json')
        except OSError:
            pass


def digest(path):
    """SHA-256 of a file, memoized per process and across processes by size and mtime."""
    global _dirty
    absolute = os.path.abspath(str(path))
    stat = os.stat(absolute)
    stamp = (stat.st_size, stat.st_mtime_ns)
    with _lock:
        entry = _memo.get(absolute)
        if entry is None and not os.environ.get('BTT_NO_DIGEST_CACHE'):
            stored = _store().get(absolute)
            if stored and tuple(stored[:2]) == stamp:
                entry = (*stamp, stored[2])
        if entry is not None and entry[:2] == stamp:
            return entry[2]
    value = _hash_file(absolute)
    with _lock:
        _memo[absolute] = (*stamp, value)
        if not os.environ.get('BTT_NO_DIGEST_CACHE'):
            _store()[absolute] = [*stamp, value]
            _dirty = True
    return value


def key(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def portable(path):
    """Ledger key: repository-relative inside the checkout, else the resolved absolute path."""
    absolute = Path(os.path.abspath(str(path)))
    # Resolving walks every component, and local/ links into the Windows mount
    # where each lstat is slow, so resolve only when the plain form misses.
    for candidate in (lambda: absolute, absolute.resolve):
        candidate = candidate()
        for root in (ROOT, ROOT.resolve()):
            try:
                return candidate.relative_to(root).as_posix()
            except ValueError:
                continue
    return str(absolute.resolve())


def absolute(key_):
    """The file a ledger key names in this checkout."""
    return Path(key_) if os.path.isabs(key_) else ROOT / key_


def ledger(paths):
    return {portable(p): digest(p) for p in sorted(set(map(str, paths)))}


def current(entries):
    try:
        return bool(entries) and all(digest(absolute(k)) == h for k, h in entries.items())
    except OSError:
        return False


def source_ledger():
    # Conservative generator/source closure, including headers absent from old depfiles.
    paths = []
    for root in (ROOT/'src', ROOT/'libs/dolphin/include', ROOT/'libs/doldecomp/include', Path(__file__).parent):
        paths.extend(p for p in root.rglob('*') if p.suffix in ('.c', '.h', '.inc', '.s') or
                     (p.suffix=='.py' and (p.name.startswith('build') or p.name in ('sdk_math.py','numeric_math.py','iteration_cache.py','definitions.py'))))
    return ledger(paths)


_verified = {}


def verify_build(executable):
    """The build report of an executable whose source ledger still matches the tree.

    Checked once per process per build report: a test process runs several cases
    against one build and the tree does not change underneath it.
    """
    executable = Path(executable).resolve()
    report_path = executable.parent/'build-report.json'
    report = json.loads(report_path.read_text())
    token = (str(executable), digest(report_path), digest(executable))
    if _verified.get(token) is None:
        if not current(report.get('iteration_sources', {})):
            raise ValueError('stale or unverifiable native build; run with --build-dir to rebuild')
        if report.get('iteration_executables', {}).get(str(executable)) != token[2]:
            raise ValueError('native executable differs from its build ledger')
        _verified[token] = True
    return report


def normalize_text(text, out=None):
    """Replace the build directory and checkout root with location-independent tokens."""
    pairs = [(str(Path(out).resolve()), OUT_TOKEN)] if out else []
    pairs += [(str(ROOT.resolve()), ROOT_TOKEN), (str(ROOT), ROOT_TOKEN)]
    for literal, token in pairs:
        text = text.replace(literal, token)
    return text


def denormalize_text(text, out=None):
    if out:
        text = text.replace(OUT_TOKEN, str(Path(out).resolve()))
    return text.replace(ROOT_TOKEN, str(ROOT.resolve()))


def publish(directory, stage):
    """Atomically publish a staged cache entry; a concurrent identical entry wins."""
    directory = Path(directory)
    directory.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(stage, directory)
    except OSError as error:
        if error.errno not in (errno.EEXIST, errno.ENOTEMPTY):
            raise
        return False
    return True


def compiler_cache(run, compiler, out=None, cache_root=None):
    """Cache successful compiler invocations only; unsuccessful link probes always run.

    With `cache_root`, objects are also kept in a shared store keyed by the
    command with the build directory and checkout root normalized, so a fresh
    build directory reuses objects compiled from identical inputs anywhere.
    """
    from toolchain import binary
    compiler_identity = digest(binary(compiler))
    out = Path(out).resolve() if out else None
    store = Path(cache_root) / 'objects' if cache_root else None

    def portable_input(path):
        path = Path(os.path.abspath(str(path)))
        if out and path.is_relative_to(out):
            return OUT_TOKEN + '/' + path.relative_to(out).as_posix()
        return portable(path)

    def locate(key_):
        if key_.startswith(OUT_TOKEN + '/'):
            return out / key_[len(OUT_TOKEN) + 1:]
        return absolute(key_)

    def input_digest(path):
        # Generated inputs name the build directory in line markers; identify them by
        # their location-independent text so another build directory can reuse the object.
        path = Path(path)
        if out and Path(os.path.abspath(str(path))).is_relative_to(out):
            text = path.read_text(encoding='utf-8', errors='surrogateescape')
            return hashlib.sha256(normalize_text(text, out).encode('utf-8', 'surrogateescape')).hexdigest()
        return digest(path)

    def inputs_current(entries):
        try:
            return bool(entries) and all(input_digest(locate(p)) == h for p, h in entries.items())
        except OSError:
            return False

    shadow_digests = {}

    def generated_includes(command):
        # A header generated into the build directory (host-include overrides)
        # can shadow one an object recorded from an earlier search order; the
        # recorded inputs alone would still verify, so key on the whole tree.
        digests = []
        for arg in command:
            if not arg.startswith('-I') or not out:
                continue
            directory = Path(os.path.abspath(arg[2:]))
            if not directory.is_relative_to(out) or not directory.is_dir():
                continue
            if directory not in shadow_digests:
                shadow_digests[directory] = key(sorted(
                    (path.relative_to(directory).as_posix(), input_digest(path))
                    for path in directory.rglob('*') if path.is_file()))
            digests.append(shadow_digests[directory])
        return digests

    def cached(command):
        command = list(map(str, command))
        if not command or command[0] != compiler or '-o' not in command:
            return run(command)
        output = Path(command[command.index('-o')+1])
        signature = key([[normalize_text(arg, out) for arg in command], compiler_identity,
                         generated_includes(command)])
        manifest = output.with_name(output.name+'.cache.json')
        stored = store / signature if store else None
        for candidate in [m for m in (manifest, stored and stored / 'manifest.json') if m]:
            try:
                old = json.loads(candidate.read_text())
                if old['key'] != signature or not inputs_current(old['inputs']):
                    continue
                if not (output.is_file() and digest(output) == old['output']):
                    if candidate is manifest or not (stored / 'object').is_file():
                        continue
                    if digest(stored / 'object') != old['output']:
                        continue
                    shutil.copyfile(stored / 'object', output)
                if candidate is not manifest:
                    manifest.write_text(json.dumps(old))
                if stored is not None:
                    touch(stored)
                return dict(command=command, returncode=0, stdout='', stderr='', cache_hit=True)
            except (OSError, ValueError, KeyError):
                continue
        actual = command[:]
        depfile = output.with_suffix('.d')
        if '-c' in command and not any(s.endswith(('.s', '.S')) for s in command):
            actual += ['-MMD', '-MF', str(depfile)]
        result = run(actual)
        result['cache_hit'] = False
        if result['returncode'] == 0:
            inputs = [s for s in command[1:] if Path(s).is_file() and Path(s) != output]
            # A preprocessed .i input (contracted copy) has no header dependencies.
            if '-MMD' in actual and depfile.is_file():
                deps = depfile.read_text().replace('\\\n', ' ').split(':', 1)[1]
                inputs += shlex.split(deps)
            record = dict(key=signature, inputs={portable_input(p): input_digest(p) for p in inputs},
                          output=digest(output))
            manifest.write_text(json.dumps(record))
            if store and '-c' in command:
                store.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=store) as tmp:
                    stage = Path(tmp) / 'entry'
                    stage.mkdir()
                    shutil.copyfile(output, stage / 'object')
                    (stage / 'manifest.json').write_text(json.dumps(record))
                    if not publish(stored, stage):
                        # An entry with this signature exists but did not verify: replace it.
                        shutil.rmtree(stored, ignore_errors=True)
                        publish(stored, stage)
        return result
    return cached


def package(cache_root, name, identity, convert):
    directory = Path(cache_root)/'assets'/key([name, identity])
    payload = directory/(name+'.btt')
    if directory.exists():
        manifest = json.loads((directory/'manifest.json').read_text())
        if manifest['identity'] != identity or digest(payload) != manifest['sha256']:
            raise ValueError('corrupt prepared-asset cache: '+str(directory))
        touch(directory)
        return payload, True
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
        staged = Path(tmp)/'entry'; staged.mkdir()
        data = convert()[0]
        (staged/payload.name).write_bytes(data)
        (staged/'manifest.json').write_text(json.dumps(dict(identity=identity, sha256=hashlib.sha256(data).hexdigest())))
        if not publish(directory, staged):
            return package(cache_root, name, identity, convert)
    return payload, False
