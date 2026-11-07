"""Asset-free first-divergence protocol and cache fault tests."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import iteration_cache
from iteration_cache import package, compiler_cache
from stream_validation import run_stream, PROTOCOL
from retained_target import GROUP_KEYS
from test_validation_contracts import documents
from validation_compare import IncrementalComparison


ROTATION_MAIN = r"""
int main(void){
    HSD_JObj root={0},child={0},independent={0};
    Vec4 rotation={-0.0f,1.25f,-2.0f,0.75f};
    root.flags=JOBJ_USE_QUATERNION;root.child=&child;child.next=&independent;
    independent.flags=JOBJ_MTX_INDEP_PARENT;
    ftParts_JObjSetRotation(&root,&rotation);
    if(memcmp(&root.rotate,&rotation,sizeof(rotation))||(root.flags&JOBJ_USE_QUATERNION))return 1;
    if(!(root.flags&JOBJ_MTX_DIRTY)||!(child.flags&JOBJ_MTX_DIRTY)||(independent.flags&JOBJ_MTX_DIRTY))return 2;
    root.flags=JOBJ_USE_QUATERNION|JOBJ_MTX_INDEP_SRT;child.flags=0;
    ftParts_JObjSetRotation(&root,&rotation);
    if((root.flags&JOBJ_MTX_DIRTY)||(child.flags&JOBJ_MTX_DIRTY)||(root.flags&JOBJ_USE_QUATERNION))return 3;
    return 0;
}
"""


def compile_commands(out, sanitized=False):
    """Original rotation/dirty-flag code with the original math routing (numeric_audit.py)."""
    import fma_contraction
    import math_runtime
    from dtm_intake import ROOT
    from sdk_math import definition
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    source = '#include <stdlib.h>\n#include <string.h>\n#include <sysdolphin/baselib/jobj.h>\n'
    source += 'void __assert(const char* f,u32 n,const char* m){abort();}\n'
    for path, name in (('src/sysdolphin/baselib/jobj.c', 'HSD_JObjSetMtxDirtySub'),
                       ('src/sysdolphin/baselib/jobj.c', 'HSD_JObjClearFlags'),
                       ('src/melee/ft/ftparts.c', 'ftParts_JObjSetRotation')):
        body, line = definition((ROOT / path).read_text(), name)
        source += f'#line {line} "{path}"\n{body}\n'
    source += '#line 1 "rotation_main.c"\n' + ROTATION_MAIN
    code = out / 'rotation.c'
    code.write_text(source)
    command = ['gcc', '-std=gnu11', '-DMELEE_NATIVE', '-include', str(ROOT / 'research/target-test/native/host.h'),
               *math_runtime.flags(out), '-I' + str(ROOT / 'src'), '-I' + str(ROOT / 'libs/dolphin/include'),
               '-I' + str(ROOT / 'libs/doldecomp/include'), '-O1' if sanitized else '-O2']
    if sanitized:
        command += ['-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-fno-pie', '-no-pie']
    return [fma_contraction.prepare(command + [str(code), '-o', str(out / 'rotation')], out)]


class Iteration(unittest.TestCase):
    def test_comparator_first_difference_and_missing_reference(self):
        case, ref, native = documents()
        comparison=IncrementalComparison(case,ref)
        self.assertTrue(comparison.push(1,native['observations'][0]['fields']))
        row=deepcopy(native['observations'][1]['fields']);row['x']['value']='80000000'
        self.assertFalse(comparison.push(2,row))
        self.assertEqual(comparison.result['matched_prefix'],1)
        self.assertEqual(comparison.result['first_failure']['expected']['value'],'00000000')
        self.assertFalse(comparison.push(3,row))
        del ref['observations'][1]['fields']['x']
        self.assertEqual(IncrementalComparison(case,ref).result['status'],'incomplete_reference')

    def stream(self, mode):
        case,ref,_=documents()
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            script=out/'child.py'
            script.write_text('''import json,sys,time
from pathlib import Path
mode=sys.argv[1]
def emit(row): print(json.dumps(row),flush=True)
P="btt.native-stream.v1"
if mode=='timeout':time.sleep(30)
emit(dict(stream=P,event='startup'))
for tick in (1,2):
    if mode=='unsupported' and tick==2:
        emit(dict(stream=P,event='failure',tick=tick,unsupported=True))
        print('unsupported synthetic callback',file=sys.stderr);sys.exit(2)
    if mode=='crash' and tick==2:sys.exit(3)
    if mode=='missing' and tick==2:sys.exit(0)
    if mode=='malformed' and tick==2:print('{broken',flush=True);sys.exit(0)
    if mode.startswith(('interrupted','signal')) and tick==2:
        sys.stdout.write('{"integrated_tick":2,"fields":{"x"');sys.stdout.flush()
        print('native: synthetic observation overflow',file=sys.stderr,flush=True)
        if mode=='signal':
            import os,signal;os.kill(os.getpid(),signal.SIGABRT)
        print(('' if mode=='interrupted_inline' else '\\n')+json.dumps(dict(stream=P,event='failure',tick=tick,unsupported=False)),flush=True)
        sys.exit(2)
    row=dict(integrated_tick=tick,fields=dict(x=dict(type='f32_bits',value='80000000' if mode=='mismatch' and tick==1 else '00000000'),outcome=dict(type='u32',value=6 if tick==2 else 0)))
    emit(row)
    for key in '''+repr(GROUP_KEYS[1:])+''':emit({key:True})
    if tick==2 and mode!='no_terminal':emit(dict(course_terminal=True,completed_ticks=2,outcome=6))
    emit(dict(stream=P,event='tick',tick=tick,terminal=tick==2,endpoint=tick==2))
    reply=sys.stdin.readline()
    if reply=='stop\\n':sys.exit(0)
    if reply!=f'continue {tick}\\n':sys.exit(4)
    Path(sys.argv[2]).write_text(str(tick))
''')
            with patch('stream_validation.fields',lambda group,native:group[0]['fields']):
                result=run_stream([sys.executable,str(script),mode,str(out/'ack')],case,ref,out,timeout=.3 if mode=='timeout' else 5)
            acknowledgment=(out/'ack').read_text() if (out/'ack').exists() else None
            self.stderr=(out/'stderr.txt').read_text()
            return result,acknowledgment

    def test_handshake_pass(self):
        result,ack=self.stream('pass')
        self.assertEqual(result['result']['status'],'matched_terminal')
        self.assertEqual(ack,'2')

    def test_mismatch_stops_before_next_tick(self):
        result,ack=self.stream('mismatch')
        self.assertEqual(result['result']['first_failure']['tick'],1)
        self.assertEqual(result['result']['matched_prefix'],0)
        self.assertIsNone(ack)
        self.assertEqual(result['returncode'],0)

    def test_fault_categories(self):
        for mode,status in [('unsupported','unsupported_native_path'),('crash','execution_failure'),
                            ('missing','protocol_failure'),('malformed','protocol_failure'),
                            ('no_terminal','protocol_failure'),('timeout','execution_failure')]:
            with self.subTest(mode=mode):
                result,_=self.stream(mode)
                self.assertEqual(result['result']['status'],status)
                self.assertEqual(result['result']['matched_prefix'],0 if mode=='timeout' else 1)

    def test_interrupted_record_keeps_native_failure(self):
        # A native failure while a record is half printed is an execution
        # failure; its message and exit status/signal must survive.
        for mode,status in [('interrupted','native exit status 2'),('interrupted_inline','native exit status 2'),
                            ('signal','native terminated by signal 6 (SIGABRT)')]:
            with self.subTest(mode=mode):
                result,_=self.stream(mode)
                failure=result['result']['first_failure']
                self.assertEqual(result['result']['status'],'execution_failure')
                self.assertEqual(result['result']['matched_prefix'],1)
                self.assertEqual(failure['tick'],2)
                self.assertIn('native: synthetic observation overflow',failure['detail'])
                self.assertIn(status,failure['detail'])
                self.assertIn('interrupted',failure['detail'])
                self.assertIn('synthetic observation overflow',self.stderr)

    def test_dotnet_capture_timing(self):
        from divergence_diagnostics import capture_elapsed
        self.assertEqual(capture_elapsed(dict(started_utc='2026-10-03T15:05:10.5836357Z',
                                             finished_utc='2026-10-03T15:07:10.5836357Z')),120)

    def test_diagnostic_padding_and_incomplete_events(self):
        from divergence_diagnostics import baseline_equal,validate_events
        self.assertTrue(baseline_equal('raw','00'*48,('00'*11+'ff')*4))
        self.assertFalse(baseline_equal('raw','00'*48,'01'+'00'*47))
        request=dict(window=[1,1],families=['callbacks'],hooks=[dict(symbol='Fighter_procAnim')])
        event=dict(diagnostic='btt.diagnostic-event.v1',tick=1,ordinal=1,family='callbacks',
                   phase='entry',symbol='Fighter_procAnim',entity='fighter:0')
        with self.assertRaisesRegex(ValueError,'incomplete'):
            validate_events([event],request)
        validate_events([event,dict(event,phase='exit',ordinal=2)],request)

    def test_diagnostic_routes_follow_case_request(self):
        import divergence_diagnostics as d
        self.assertEqual(d.ROUTES['btt.capture-request.v1'],
                         dict(fighter=('btt.diagnostic-request.v1','dtm-diagnostics-v1'),
                              effects=('btt.diagnostic-request.v2','dtm-diagnostics-v2')))
        self.assertEqual(d.request_profile(dict(schema='btt.diagnostic-request.v1')),('fighter','dtm-diagnostics-v1'))
        self.assertEqual(d.request_profile(dict(schema='btt.diagnostic-request.v2')),('effects','dtm-diagnostics-v2'))
        for profile in ('fighter','effects'):
            self.assertEqual(d.ROUTES['btt.capture-request.v2'][profile],('btt.diagnostic-request.v3','dtm-diagnostics-v3'))
            self.assertEqual(d.request_profile(dict(schema='btt.diagnostic-request.v3',profile=profile)),
                             (profile,'dtm-diagnostics-v3'))
        for request in (dict(schema='btt.diagnostic-request.v3'),dict(schema='btt.diagnostic-request.v3',profile='joints'),
                        dict(schema='unknown')):
            with self.subTest(request=request),self.assertRaisesRegex(ValueError,'unknown diagnostic request'):
                d.request_profile(request)

    def test_diagnostic_case_name_matches_request_identity(self):
        import divergence_diagnostics as d
        with tempfile.TemporaryDirectory() as tmp:
            phase3=Path(tmp)/'research/target-test/local/phase3'
            def write(name,text):
                (phase3/name).mkdir(parents=True)
                path=phase3/name/'capture-request.json';path.write_text(text)
                return path
            identity=dict(id='mario-mario12-50',character='mario')
            original=write('mario12-50','original');rerecorded=write('mario12-50-v5','rerecorded')
            orphan=Path(tmp)/'orphan.json';orphan.write_text('orphan')
            with patch.object(d,'ROOT',Path(tmp)):
                self.assertEqual(d.runner_case_name(original,identity),'mario12-50')
                self.assertEqual(d.runner_case_name(rerecorded,identity),'mario12-50-v5')
                write('mario12-50-copy','rerecorded')
                for request in (rerecorded,orphan):
                    with self.subTest(request=request.name),self.assertRaisesRegex(ValueError,'unique'):
                        d.runner_case_name(request,identity)

    def test_diagnostic_baseline_decides_compared_fields(self):
        import divergence_diagnostics as d
        with patch.object(d,'fields',dict):
            self.assertTrue(d.baseline_fields_equal(dict(position=1,facing=2),dict(position=1)))
            self.assertFalse(d.baseline_fields_equal(dict(position=1),dict(position=1,facing=2)))
            self.assertFalse(d.baseline_fields_equal(dict(position=1,facing=3),dict(position=1,facing=2)))

    def test_incremental_compiler_invalidates_headers_and_flags(self):
        import shutil
        from build import run
        compiler=shutil.which('gcc')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'unit.c';header=root/'value.h';obj=root/'unit.o'
            source.write_text('#include "value.h"\nint value(void){return VALUE;}\n')
            header.write_text('#define VALUE 1\n')
            command=[compiler,'-O2','-c',str(source),'-o',str(obj)]
            def invoke(cmd):return compiler_cache(run,compiler)(cmd)
            self.assertFalse(invoke(command)['cache_hit'])
            self.assertTrue(invoke(command)['cache_hit'])
            header.write_text('#define VALUE 2\n')
            self.assertFalse(invoke(command)['cache_hit'])
            changed=command[:];changed[1]='-O1'
            self.assertFalse(invoke(changed)['cache_hit'])
            obj.write_bytes(b'corrupt')
            self.assertFalse(invoke(changed)['cache_hit'])

    def test_original_rotation_flags_and_dirty_propagation(self):
        import os,subprocess
        with tempfile.TemporaryDirectory() as tmp:
            for sanitized in (False,True):
                command,=compile_commands(Path(tmp)/('san' if sanitized else 'opt'),sanitized)
                built=subprocess.run(command,capture_output=True,text=True)
                self.assertEqual(built.returncode,0,built.stderr)
                run=subprocess.run([command[command.index('-o')+1]],capture_output=True,text=True,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=0'))
                self.assertEqual(run.returncode,0,run.stderr)

    def test_digest_memo_follows_content(self):
        import os,time
        from iteration_cache import digest
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'file';path.write_bytes(b'one')
            first=digest(path)
            self.assertEqual(digest(path),first)
            time.sleep(0.01);path.write_bytes(b'two')
            self.assertNotEqual(digest(path),first)
            # Same size and content as the first version: the digest is the first one again.
            time.sleep(0.01);path.write_bytes(b'one')
            self.assertEqual(digest(path),first)
            with patch.dict(os.environ,{'BTT_NO_DIGEST_CACHE':'1'}):
                self.assertEqual(digest(path),first)

    def test_portable_ledger_keys_and_canonical_artifact_paths(self):
        from dtm_intake import ROOT,canonical,locate
        from iteration_cache import absolute,portable
        inside=ROOT/'research/target-test/native/iteration_cache.py'
        self.assertEqual(portable(inside),'research/target-test/native/iteration_cache.py')
        self.assertEqual(absolute(portable(inside)),inside)
        self.assertTrue(Path(portable('/tmp')).is_absolute())
        moved='/elsewhere/checkout/research/target-test/local/recordings/run/input.dtm'
        self.assertEqual(canonical(moved),'research/target-test/local/recordings/run/input.dtm')
        self.assertEqual(locate(moved),ROOT/'research/target-test/local/recordings/run/input.dtm')
        self.assertEqual(canonical(r'C:\Users\x\melee-decomp\research\target-test\local\a.dtm'),
                         'research/target-test/local/a.dtm')
        self.assertEqual(canonical('C:/Users/x/game.iso'),'/mnt/c/Users/x/game.iso')
        self.assertEqual(canonical(str(inside)),portable(inside))

    def test_shared_object_store_reuses_objects_across_build_directories(self):
        import shutil
        from build import run
        compiler=shutil.which('gcc')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'unit.c';source.write_text('int value(void){return 1;}\n')
            results=[]
            for name in ('a','b'):
                out=root/name;out.mkdir()
                command=[compiler,'-O2','-c',str(source),'-o',str(out/'unit.o')]
                results.append(compiler_cache(run,compiler,out=out,cache_root=root/'cache')(command))
            self.assertFalse(results[0]['cache_hit'])
            self.assertTrue(results[1]['cache_hit'])
            self.assertEqual((root/'a/unit.o').read_bytes(),(root/'b/unit.o').read_bytes())
            source.write_text('int value(void){return 2;}\n')
            self.assertFalse(compiler_cache(run,compiler,out=root/'b',cache_root=root/'cache')(command)['cache_hit'])

    def test_contraction_verdict_cache_skips_reparse(self):
        import fma_contraction
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ('a','b'):
                out=root/name
                command,=compile_commands(out,False)
                # compile_commands already prepared once; prepare again under a private cache root.
                raw=[arg if not arg.endswith('.i') else str(out/'rotation.c') for arg in command]
                fma_contraction.prepare(raw,out,cache_root=root/'cache')
                with patch.object(fma_contraction,'Unit',side_effect=AssertionError('reparsed a cached unit')):
                    again=fma_contraction.prepare(raw,out,cache_root=root/'cache')
                self.assertEqual([Path(a).name for a in again],[Path(a).name for a in command])

    def test_concurrent_cache_publication(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        barrier=threading.Barrier(2)
        def converter():
            barrier.wait(timeout=5)
            return b'identical',{}
        with tempfile.TemporaryDirectory() as tmp:
            with ThreadPoolExecutor(2) as workers:
                futures=[workers.submit(package,tmp,'asset',{'source':'same'},converter) for _ in range(2)]
                paths=[f.result()[0] for f in futures]
            self.assertEqual(paths[0],paths[1])
            self.assertEqual(paths[0].read_bytes(),b'identical')

    def test_asset_cache_reuse_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            converter=lambda:(b'package',{})
            path,hit=package(tmp,'wait',{'source':'a'},converter)
            self.assertFalse(hit)
            _,hit=package(tmp,'wait',{'source':'a'},lambda: self.fail('converter reran'))
            self.assertTrue(hit)
            other,_=package(tmp,'wait',{'source':'b'},converter)
            self.assertNotEqual(path,other)
            path.write_bytes(b'corrupt')
            with self.assertRaisesRegex(ValueError,'corrupt'):
                package(tmp,'wait',{'source':'a'},converter)



class CacheBoundTests(unittest.TestCase):
    def test_prune_evicts_least_recently_used_outside_the_grace_window(self):
        with tempfile.TemporaryDirectory() as folder:
            root, now = Path(folder), time.time()
            for index, age in enumerate((7200, 5400, 3600, 60)):
                entry = root / 'objects' / f'entry{index}'
                entry.mkdir(parents=True)
                (entry / 'object').write_bytes(b'x' * 1000)
                os.utime(entry, (now - age, now - age))
            self.assertEqual(iteration_cache.prune(root, max_bytes=2500), (4000, 2000, 2))
            self.assertEqual(sorted(p.name for p in (root / 'objects').iterdir()), ['entry2', 'entry3'])
            # Under its cap the cache is left alone, and a fresh entry survives any cap.
            self.assertEqual(iteration_cache.prune(root, max_bytes=10_000), (2000, 2000, 0))
            self.assertEqual(iteration_cache.prune(root, max_bytes=0)[2], 1)
            self.assertEqual([p.name for p in (root / 'objects').iterdir()], ['entry3'])

if __name__=='__main__':unittest.main()
