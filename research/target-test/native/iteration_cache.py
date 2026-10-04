"""Content-verified native build and immutable preparation caches."""
import hashlib
import errno
import json
import os
from pathlib import Path
import shlex
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]


def digest(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):
            result.update(chunk)
    return result.hexdigest()


def key(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def ledger(paths):
    return {str(Path(p).resolve()): digest(p) for p in sorted(set(map(str, paths)))}


def current(entries):
    return bool(entries) and all(Path(p).is_file() and digest(p) == h for p, h in entries.items())


def source_ledger():
    # Conservative generator/source closure, including headers absent from old depfiles.
    paths = []
    for root in (ROOT/'src', ROOT/'libs/dolphin/include', ROOT/'libs/doldecomp/include', Path(__file__).parent):
        paths.extend(p for p in root.rglob('*') if p.suffix in ('.c', '.h', '.inc', '.s') or
                     (p.suffix=='.py' and (p.name.startswith('build') or p.name in ('sdk_math.py','numeric_math.py','iteration_cache.py','definitions.py'))))
    return ledger(paths)


def verify_build(executable):
    executable = Path(executable).resolve()
    report = json.loads((executable.parent/'build-report.json').read_text())
    if not current(report.get('iteration_sources', {})):
        raise ValueError('stale or unverifiable native build; run with --build-dir to rebuild')
    if report.get('iteration_executables', {}).get(str(executable)) != digest(executable):
        raise ValueError('native executable differs from its build ledger')
    return report


def compiler_cache(run, compiler):
    """Cache successful compiler invocations only; unsuccessful link probes always run."""
    compiler_identity = digest(compiler)
    seen_hashes = {}
    def build_digest(path):
        path=str(Path(path).resolve())
        if '/build/' in path:
            return digest(path)
        if path not in seen_hashes:
            seen_hashes[path]=digest(path)
        return seen_hashes[path]
    def build_current(entries):
        try:return bool(entries) and all(build_digest(p)==h for p,h in entries.items())
        except OSError:return False

    def cached(command):
        command = list(map(str, command))
        if not command or command[0] != compiler or '-o' not in command:
            return run(command)
        output = Path(command[command.index('-o')+1])
        manifest = output.with_name(output.name+'.cache.json')
        signature = key([command, compiler_identity])
        try:
            old = json.loads(manifest.read_text())
            if (old['key'] == signature and build_current(old['inputs']) and
                    output.is_file() and digest(output) == old['output']):
                return dict(command=command, returncode=0, stdout='', stderr='', cache_hit=True)
        except (OSError, ValueError, KeyError):
            pass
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
            manifest.write_text(json.dumps(dict(key=signature, inputs={str(Path(p).resolve()):build_digest(p) for p in inputs}, output=digest(output))))
        return result
    return cached


def package(cache_root, name, identity, convert):
    directory = Path(cache_root)/'assets'/key([name, identity])
    payload = directory/(name+'.btt')
    if directory.exists():
        manifest = json.loads((directory/'manifest.json').read_text())
        if manifest['identity'] != identity or digest(payload) != manifest['sha256']:
            raise ValueError('corrupt prepared-asset cache: '+str(directory))
        return payload, True
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
        staged = Path(tmp)/'entry'; staged.mkdir()
        data = convert()[0]
        (staged/payload.name).write_bytes(data)
        (staged/'manifest.json').write_text(json.dumps(dict(identity=identity, sha256=hashlib.sha256(data).hexdigest())))
        try:
            os.rename(staged, directory)
        except OSError as error:
            if error.errno not in (errno.EEXIST,errno.ENOTEMPTY): raise
            return package(cache_root, name, identity, convert)
    return payload, False
