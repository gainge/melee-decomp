#!/usr/bin/env python3
"""tidy.py: scratch folders are removed once their owners are gone, and only then; a helper told to end leaves its parent's."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import tidy


def forked():
    """A folder is not taken from its owner by a process forked from it, however that one ends."""
    folder = tidy.scratch()
    for end in (folder.cleanup, folder._finalizer, lambda: folder.__exit__(None, None, None)):
        child = os.fork()
        if not child:
            end()
            os._exit(0)
        os.waitpid(child, 0)
        assert Path(folder.name).is_dir()
    folder.cleanup()
    assert not Path(folder.name).exists()


def main():
    forked()
    with tempfile.TemporaryDirectory() as root:
        root = Path(root)
        gone = subprocess.Popen([sys.executable, '-c', 'pass'])
        gone.wait()
        for name in (f'{tidy.PREFIX}{gone.pid}-abc', f'{tidy.PREFIX}{os.getpid()}-abc', f'{tidy.PREFIX}unowned', f'{tidy.PREFIX}stale', 'other'):
            (root / name).mkdir()
            (root / name / 'startup.btt').write_text('x')
        old = time.time() - 2 * tidy.UNOWNED
        os.utime(root / f'{tidy.PREFIX}stale', (old, old))
        removed = tidy.sweep(root)
        left = sorted(path.name for path in root.iterdir())
        assert removed == 2 and left == sorted([f'{tidy.PREFIX}{os.getpid()}-abc', f'{tidy.PREFIX}unowned', 'other']), left
        # A tool tethered to the process that started it is asked to end when that process is gone.
        started = subprocess.run([sys.executable, '-c', 'import subprocess, tidy; '
                                  'print(subprocess.Popen(["sleep", "60"], preexec_fn=tidy.tethered).pid)'],
                                 capture_output=True, text=True, cwd=Path(__file__).parent, check=True)
        child = int(started.stdout)
        time.sleep(0.5)
        state = subprocess.run(['ps', '-o', 'stat=', '-p', str(child)], capture_output=True, text=True).stdout
        assert not tidy.alive(child) or state.startswith('Z'), 'ended with its parent'
        # One whose starter lives on runs to its own end, and the starter is not kept waiting past it.
        kept = subprocess.run([sys.executable, '-c', 'import subprocess, tidy; '
                               'print(subprocess.run(["sleep", "0.3"], preexec_fn=tidy.tethered).returncode)'],
                              capture_output=True, text=True, cwd=Path(__file__).parent, check=True, timeout=20)
        assert kept.stdout.strip() == '0', kept
        assert tidy.boot() == tidy.boot() != ''
        # A helper forked inside its parent's folder and told to end leaves the folder; the parent told to end takes it along.
        started = subprocess.run([sys.executable, '-c', """if True:
            import os, signal, tempfile, time, tidy
            tidy.mortal()
            with tempfile.TemporaryDirectory() as folder:
                helper = os.fork()
                if not helper:
                    time.sleep(60)
                time.sleep(0.2)
                os.kill(helper, signal.SIGTERM)
                code = os.waitstatus_to_exitcode(os.waitpid(helper, 0)[1])
                print(code, os.path.exists(folder), folder, flush=True)
                os.kill(os.getpid(), signal.SIGTERM)
                time.sleep(60)"""], capture_output=True, text=True, cwd=Path(__file__).parent)
        code, kept, folder = started.stdout.split()
        assert (code, kept, started.returncode) == ('143', 'True', 143) and not Path(folder).exists(), started
        assert tidy.room() > 0
    print(json.dumps({'passed': True, 'removed': removed}))


if __name__ == '__main__':
    main()
