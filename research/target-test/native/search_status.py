"""Read the evidence a search has written while its workers are still writing it."""
from collections import OrderedDict
from functools import lru_cache
import json
import os
from pathlib import Path
import threading
import time

HERE = Path(__file__).resolve().parent


@lru_cache(maxsize=1024)
def _document(path, stamp, size):
    return json.loads(path.read_text())


def document(path):
    try:
        st = path.stat()
        return _document(path, st.st_mtime_ns, st.st_size)
    except (OSError, ValueError):
        return {}


_streams = OrderedDict()
_lock = threading.Lock()


def events(path):
    """Keep the most recent event of each kind. A partial last line belongs to the next poll."""
    with _lock:
        try:
            st = path.stat()
            inode, offset, rows = _streams.pop(path, (None, 0, {}))
            if st.st_ino != inode or st.st_size < offset:
                offset, rows = 0, {}
            with path.open('rb') as stream:
                stream.seek(offset)
                for line in stream:
                    if not line.endswith(b'\n'):
                        break
                    offset += len(line)
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict):
                        key = row.get('event', 'progress')
                        rows[key] = row
                        if key in ('acts', 'stage'):
                            rows['last_stage'] = row
            _streams[path] = st.st_ino, offset, rows
            if len(_streams) > 256:
                _streams.popitem(last=False)
            return dict(rows, updated=st.st_mtime)
        except OSError:
            return {}


def tail(path, limit=8192):
    try:
        with path.open('rb') as stream:
            stream.seek(max(0, path.stat().st_size - limit))
            return stream.read(limit).decode(errors='replace')
    except OSError:
        return ''


def course(out):
    state = document(out / 'course.json')
    rounds = state.get('rounds', [])
    folders = sorted(p for p in out.glob('round-*') if p.name[6:].isdigit())
    active = folders[-1] if folders and int(folders[-1].name[6:]) not in {r['round'] for r in rounds} else None
    workers = []
    if active:
        for worker in sorted(p for p in active.iterdir() if p.is_dir() and p.name != 'claims'):
            logs = sorted(worker.glob('*.log.jsonl'), key=lambda p:p.stat().st_mtime)
            log = logs[-1] if logs else None
            workers.append(dict(name=worker.name, searched=document(worker / 'report.json').get('searched', []),
                                log=log.name if log else None, progress=events(log) if log else {}))
    refining = []
    for path in sorted(out.glob('refined-*.log.jsonl')):
        if time.time() - path.stat().st_mtime >= 600:
            continue
        progress = events(path)
        if 'end' in progress:
            continue
        updates = (progress.get(key, {}) for key in ('tick', 'last_stage', 'rides'))
        tick = max(row.get('depth', row.get('tick', 0)) for row in updates)
        refining.append(dict(log=path.name, tick=tick, seed_ticks=progress.get('start', {}).get('ticks'),
                             stage=progress.get('last_stage', {}).get('stage')))
    return dict(best=state.get('best'), ticks=state.get('ticks'), rounds=rounds, origin=state.get('origin'),
                round=active.name if active else None, stopped=bool(active and (active / 'stop').exists()),
                workers=workers, refining=refining, polished=state.get('polished', []))


def option(args, flag):
    for i, word in enumerate(args):
        if word == flag and i + 1 < len(args):
            return args[i + 1]
        if word.startswith(flag + '='):
            return word[len(flag) + 1:]
    return None


def processes(tools):
    """Identify the Python entry point and group its descendants by their outermost search."""
    table = {}
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            stat = (proc / 'stat').read_text().rsplit(')', 1)[1].split()
            args = (proc / 'cmdline').read_bytes().decode(errors='replace').rstrip('\0').split('\0')
            script = None
            if args and 'python' in Path(args[0]).name:
                script = next((a for a in args[1:] if not a.startswith('-')), '')
            tool = None
            if script and Path(script).stem in tools:
                entry = (proc / 'cwd' / script).resolve() if not script.startswith('/') else Path(script)
                if entry.parent.parts[-3:] == ('research', 'target-test', 'native') and entry.suffix == '.py':
                    tool = entry.stem
            table[int(proc.name)] = (int(stat[1]), tool, args, int(stat[11]) + int(stat[12]), int(stat[21]), int(stat[19]))
        except (OSError, ValueError, IndexError):
            continue
    groups = {}
    for pid, (_, _, _, cpu, rss, _) in table.items():
        top, stream, p = None, None, pid
        while p in table:
            parent, tool = table[p][:2]
            if tool:
                top = p
                if stream is None or table[stream][2] == table[p][2]:
                    stream = p
            if parent == p:
                break
            p = parent
        if top is None:
            continue
        _, tool, args, _, _, start = table[top]
        if top not in groups:
            try:
                cg = Path(f'/proc/{top}/cgroup').read_text()
            except OSError:
                cg = ''
            groups[top] = dict(pid=top, tool=tool, processes=0, cpu_ticks=0, rss_bytes=0, start=start,
                               managed='btt-search-job-' in cg, unit=cg.strip().rsplit('/', 1)[-1],
                               args=args, streams={})
        group = groups[top]
        group['processes'] += 1
        if stream not in group['streams']:
            args = table[stream][2]
            group['streams'][stream] = dict(pid=stream, tool=table[stream][1], arena=option(args, '--arena'),
                                            workers=option(args, '--workers'), output=option(args, '--output'),
                                            processes=0, arena_workers=0, route_servers=0, cpu_ticks=0, rss_bytes=0)
        branch = group['streams'][stream]
        branch['processes'] += 1
        parent, _, arguments = table[pid][:3]
        # An arena director forks each native worker with its own argv.
        if '--route-arena' in arguments and parent in table and '--route-arena' in table[parent][2]:
            branch['arena_workers'] += 1
        if '--route-server' in arguments or '--route-server-observe' in arguments:
            branch['route_servers'] += 1
        branch['cpu_ticks'] += cpu
        branch['rss_bytes'] += rss * os.sysconf('SC_PAGE_SIZE')
        group['cpu_ticks'] += cpu
        group['rss_bytes'] += rss * os.sysconf('SC_PAGE_SIZE')
    for group in groups.values():
        group['streams'] = list(group['streams'].values())
    return list(groups.values())


def host():
    mem = {r.split(':')[0]: int(r.split()[1]) * 1024 for r in Path('/proc/meminfo').read_text().splitlines() if r.startswith(('MemTotal:', 'MemAvailable:'))}
    return dict(cores=os.cpu_count(), load=os.getloadavg(), clock_ticks=os.sysconf('SC_CLK_TCK'), available=mem['MemAvailable'], total=mem['MemTotal'])
