"""Acknowledged native streaming. Raw output is retained even on protocol failure."""
import json
import os
from pathlib import Path
import selectors
import subprocess
import time

from dtm_reference import fields
from retained_target import GROUP_KEYS
from validation_compare import IncrementalComparison

PROTOCOL = 'btt.native-stream.v1'
MAX_LINE = 4*1024*1024


def signal_name(number):
    import signal
    try:
        return '%d (%s)' % (number, signal.Signals(number).name)
    except ValueError:
        return str(number)


def run_stream(command, case, reference, output, provenance=(), timeout=300, diagnostic=None):
    comparator = IncrementalComparison(case, reference, provenance)
    if not comparator.ready:
        return dict(result=comparator.result, returncode=None, diagnostics=[], startup=[], timings={})
    environment={k:v for k,v in os.environ.items() if k not in ('BTT_DIAGNOSTIC_WINDOW','BTT_DIAGNOSTIC_MASK','BTT_DIAGNOSTIC_CONTEXT')}
    if diagnostic:
        environment.update(BTT_DIAGNOSTIC_WINDOW=diagnostic['window'],BTT_DIAGNOSTIC_MASK=str(diagnostic['mask']))
        if diagnostic.get('context'):
            environment.update(BTT_DIAGNOSTIC_CONTEXT='1')
    started = time.monotonic()
    comparison_seconds = 0.0
    startup, diagnostics, group = [], [], []
    seen_start = endpoint = stopped = False
    failure_event = None
    last_group = None
    native_timings = {}
    stderr = bytearray()
    process = None
    buffers = {'stdout': bytearray(), 'stderr': bytearray()}

    def fail(detail, tick=None):
        if comparator.ready:
            comparator.fail('protocol_failure', tick or comparator.last_tick+1,
                            'completed_scene_tick', 'protocol', detail=detail)

    protocol_error = None

    def line(raw):
        nonlocal seen_start, endpoint, stopped, group, failure_event, comparison_seconds, last_group
        if not raw.strip():
            return  # the native failure envelope may follow an interrupted record
        if protocol_error is not None:
            # After an unreadable record, read only a failure envelope.
            try:
                row = json.loads(raw)
            except ValueError:
                return
            if isinstance(row, dict) and row.get('stream') == PROTOCOL and row.get('event') == 'failure':
                failure_event = row
            return
        if stopped:
            fail('record after stop acknowledgment')
            return
        row = json.loads(raw, parse_int=lambda s: -0.0 if s == '-0' else int(s))
        if not isinstance(row, dict):
            raise ValueError('native record is not an object')
        if 'stream' in row:
            if row['stream'] != PROTOCOL:
                raise ValueError('unknown stream version')
            event = row.get('event')
            if event == 'startup':
                if seen_start or group or comparator.last_tick:
                    raise ValueError('duplicate/late startup')
                seen_start = True
            elif event == 'end':
                if not endpoint or row.get('tick') != comparator.last_tick:
                    raise ValueError('unexpected stream end')
                native_timings.update({k:row[k] for k in ('native_seconds','ack_wait_seconds')})
            elif event == 'failure':
                if failure_event is not None or endpoint:
                    raise ValueError('duplicate/late failure')
                if row.get('tick') != comparator.last_tick+1 and not (row.get('tick')==0 and not seen_start):
                    raise ValueError('incorrect failure coordinate')
                failure_event = row
            elif event == 'tick':
                tick = row.get('tick')
                if type(tick) is not int:
                    raise ValueError('tick must be an integer')
                native_timings.update({k:row[k] for k in ('native_seconds','ack_wait_seconds') if k in row})
                if not seen_start or endpoint or failure_event or len(group) != len(GROUP_KEYS):
                    raise ValueError('missing startup, incomplete tick, or tick after endpoint/failure')
                if group[0]['integrated_tick'] != tick:
                    raise ValueError('tick envelope differs from data')
                if type(row.get('terminal')) is not bool or type(row.get('endpoint')) is not bool:
                    raise ValueError('invalid endpoint flags')
                last_group = group
                begin = time.monotonic()
                matched = comparator.push(tick, fields(group, native=True))
                comparison_seconds += time.monotonic()-begin
                if matched:
                    terminal = row['terminal']
                    endpoint = row['endpoint']
                    expected_terminal = case['endpoint']['kind'] == 'terminal' and tick == case['endpoint']['tick']
                    markers = [r for r in diagnostics if r.get('course_terminal')]
                    if terminal != expected_terminal or endpoint != (tick == case['endpoint']['tick']):
                        fail('unexpected terminal/endpoint', tick)
                    elif terminal and (len(markers) != 1 or markers[0]['completed_ticks'] != tick or
                                       markers[0]['outcome'] != case['endpoint']['outcome']):
                        fail('missing/inconsistent terminal marker', tick)
                group = []
                if comparator.ready:
                    process.stdin.write(('continue %d\n' % tick).encode())
                else:
                    process.stdin.write(b'stop\n'); stopped = True
                process.stdin.flush()
            else:
                raise ValueError('unknown stream event')
        elif 'integrated_tick' in row:
            if not seen_start or group or endpoint:
                raise ValueError('unexpected tick data')
            group = [row]
        elif group and len(group) < len(GROUP_KEYS):
            if GROUP_KEYS[len(group)] not in row:
                raise ValueError('out-of-order tick fields')
            group.append(row)
        elif seen_start:
            diagnostics.append(row)
        else:
            startup.append(row)

    output = Path(output)
    with (output/'native.jsonl').open('wb') as stdout_file, (output/'stderr.txt').open('wb') as stderr_file:
        try:
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, bufsize=0,
                                       env=dict(environment, ASAN_OPTIONS='detect_leaks=0',
                                                UBSAN_OPTIONS='print_stacktrace=1'))
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ, 'stdout')
                selector.register(process.stderr, selectors.EVENT_READ, 'stderr')
                while selector.get_map():
                    if time.monotonic()-started > timeout:
                        if comparator.ready:
                            comparator.fail('execution_failure', comparator.last_tick+1,
                                            'processing_scene_tick', 'execution', detail='native execution timeout')
                        process.kill()
                    for selected, _ in selector.select(0.1):
                        name = selected.data
                        data = os.read(selected.fileobj.fileno(), 65536)
                        if not data:
                            selector.unregister(selected.fileobj)
                            if name == 'stdout' and buffers[name] and protocol_error is None:
                                protocol_error = 'truncated native JSON record'
                            continue
                        if name == 'stderr':
                            stderr_file.write(data); stderr.extend(data)
                            continue
                        stdout_file.write(data); buffers[name].extend(data)
                        while b'\n' in buffers[name]:
                            raw, _, tail = buffers[name].partition(b'\n'); buffers[name] = bytearray(tail)
                            try:
                                if len(raw) > MAX_LINE:
                                    raise ValueError('native record exceeds size limit')
                                line(raw)
                            except (ValueError, KeyError, TypeError, IndexError, OverflowError) as error:
                                # Keep draining both pipes: the process may be
                                # failing and its stderr and exit status decide
                                # what this record means.
                                if protocol_error is None:
                                    protocol_error = str(error)
                        if len(buffers[name]) > MAX_LINE and protocol_error is None:
                            protocol_error = 'native record exceeds size limit'
                            buffers[name] = bytearray()
        except OSError as error:
            if comparator.ready:
                comparator.fail('execution_failure', comparator.last_tick+1,
                                'processing_scene_tick', 'execution', detail=str(error))
        finally:
            if process is not None:
                if process.poll() is None:
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                process.wait()
                for pipe in (process.stdin, process.stdout, process.stderr):
                    pipe.close()
    returncode = process.returncode if process else None
    message = stderr.decode(errors='replace')
    status = ('native exit status %d' % returncode if returncode and returncode > 0 else
              'native terminated by signal %s' % signal_name(-returncode) if returncode and returncode < 0 else None)
    if comparator.ready and (failure_event or returncode):
        unsupported = failure_event and failure_event.get('unsupported') is True and returncode == 2
        notes = [status] if status else []
        if protocol_error:
            notes.append('a native record was interrupted (%s)' % protocol_error)
        comparator.fail('unsupported_native_path' if unsupported else 'execution_failure',
                        failure_event['tick'] if failure_event else comparator.last_tick+1, 'processing_scene_tick', 'execution',
                        detail=(message or 'native execution failed\n') + ''.join('harness: %s\n' % n for n in notes))
    elif comparator.ready and protocol_error:
        fail(protocol_error + ''.join('\n' + p for p in (status, message.strip()) if p))
    if comparator.ready and (not endpoint or group):
        fail('native EOF without complete endpoint')
    return dict(result=comparator.finish(), returncode=returncode, startup=startup,
                diagnostics=diagnostics, context=last_group,
                stop_reason='comparison' if stopped else 'native',
                timings={'execution_and_handshake_seconds': time.monotonic()-started,
                         'comparison_seconds': comparison_seconds, **native_timings})
