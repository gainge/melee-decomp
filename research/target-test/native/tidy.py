"""What keeps a host that searches for days as it was found: searches that end when they are told to
or when whoever started them has gone, and scratch folders that do not outlive their owners.

A search's scratch folder is in the system's temporary folder, which on the devbox is memory. A
search that is killed outright cleans nothing, and thirteen hundred such folders once held nine
gigabytes there, beside the searches still running, until the host ran out. So a folder is named
for the process that owns it, and any search that starts removes those whose owners are gone.
"""
import ctypes
import os
import shutil
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path

PREFIX = 'btt-route-'
UNOWNED = 86400.0       # seconds after which a scratch folder that names no owner is taken to have none


def publish(path, data):
    """Readers and resumed searches must see a whole checkpoint even if its writer is stopped."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(data.encode() if isinstance(data, str) else data)
            stream.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def mortal():
    """A request to end (SIGTERM) raised as an exit where the main thread stands, so that the scratch
    folders, the arena's memory and the processes this one started are let go as on any exit.

    A process forked from this one has the handler and, above its own work, the stack it was forked on. Raised there as it ends,
    the exit unwinds that stack and lets go what is its parent's: a search lost its scratch folder so, and the route with it.
    It ends at once and lets go nothing."""
    owner = os.getpid()
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM) if os.getpid() == owner else os._exit(128 + signal.SIGTERM))


def tethered():
    """For a tool started from a loop's main thread (as Popen's preexec_fn): it is asked to end when
    the loop is gone, however that went. A loop killed outright left its searches holding the host."""
    ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGTERM)      # PR_SET_PDEATHSIG


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def scratch():
    """A scratch folder named for this process (a tempfile.TemporaryDirectory), once the folders of
    processes that are gone have been removed."""
    sweep()
    return tempfile.TemporaryDirectory(prefix=f'{PREFIX}{os.getpid()}-')


def sweep(root=None):
    """Removes the scratch folders under `root` whose owners are gone: how many."""
    removed = 0
    for folder in Path(root or tempfile.gettempdir()).glob(PREFIX + '*'):
        owner = folder.name[len(PREFIX):].split('-')[0]
        try:
            gone = not alive(int(owner)) if owner.isdigit() and '-' in folder.name[len(PREFIX):] \
                else time.time() - folder.stat().st_mtime > UNOWNED
        except FileNotFoundError:
            continue
        if gone:
            shutil.rmtree(folder, ignore_errors=True)
            removed += 1
    return removed


def room():
    """Gigabytes of memory this process could still be given: what the host has free, or less under a
    ceiling on its control group (a search holding states until the host runs short never sees a
    ceiling set below the host's memory, and is killed at it)."""
    free = float('inf')
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):
            free = int(line.split()[1]) / (1 << 20)
    try:
        group = Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().split('::', 1)[1].strip().lstrip('/')
    except (OSError, IndexError):
        return free
    for folder in (group, *group.parents):
        try:
            ceiling, held = (folder / 'memory.max').read_text().strip(), int((folder / 'memory.current').read_text())
        except (OSError, ValueError):
            continue
        if ceiling != 'max':
            free = min(free, (int(ceiling) - held) / (1 << 30))
    return free
