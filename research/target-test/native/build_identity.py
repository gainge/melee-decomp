"""Identify the source tree a native build came from.

A git revision alone does not identify an uncommitted build. Record whether
the build-relevant tree differs from HEAD and a hash of that difference:
the binary diff of tracked files plus the contents of untracked source files.
"""
import hashlib
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
PATHS = ('src', 'libs', 'include', 'research/target-test/native')
SOURCE_SUFFIXES = ('.c', '.h', '.inc', '.s', '.S', '.py', '.json')


def _git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, check=True).stdout


def tree_identity():
    revision = _git('rev-parse', 'HEAD').decode().strip()
    status = _git('status', '--porcelain', '--untracked-files=all', '--', *PATHS).decode()
    digest = hashlib.sha256(_git('diff', 'HEAD', '--binary', '--', *PATHS))
    untracked = sorted(line[3:] for line in status.splitlines()
                       if line.startswith('?? ') and line.endswith(SOURCE_SUFFIXES))
    for name in untracked:
        digest.update(b'\0untracked\0' + name.encode() + b'\0')
        digest.update(hashlib.sha256((ROOT / name).read_bytes()).digest())
    dirty = bool(status.strip())
    return {'revision': revision, 'dirty': dirty,
            'diff_sha256': digest.hexdigest() if dirty else None,
            'untracked_sources': untracked}
