"""Reject installation, default-state, listener and background-isolation regressions."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from audit_gdb_inputs import BASE
from audit_stable_probe import audit


@unittest.skipUnless((BASE/'local/gdb-r21/stable-01/result.json').exists(), 'local stable fixture unavailable')
class StableProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'stable-01'
        source=BASE/'local/gdb-r21/stable-01'
        files=['result.json','rsp-events.json','input.dtm','executed-runner.ps1','executed-support.ps1',
               'installation-before.json','installation-after.json','external-before.json','external-after.json',
               'firewall-before.json','firewall-after.json','progress.jsonl','initial-config/Dolphin.ini','User/Config/Dolphin.ini']
        for name in files:
            target=self.path/name
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source/name,target)

    def mutate(self,name,fn):
        path=self.path/name
        value=json.loads(path.read_text())
        fn(value)
        path.write_text(json.dumps(value))

    def test_installation_change_rejected(self):
        audit(self.path)
        self.mutate('installation-after.json',lambda r:r.update({'unexpected.cache':'abcd'}))
        with self.assertRaisesRegex(ValueError,'installation modified'):
            audit(self.path)

    def test_default_config_write_rejected(self):
        self.mutate('external-after.json',lambda r:r['default_roaming_config'].update({'unexpected.ini':'abcd'}))
        with self.assertRaisesRegex(ValueError,'Default Dolphin'):
            audit(self.path)

    def test_other_listener_owner_rejected(self):
        self.mutate('result.json',lambda r:r['listener_before_connect'][0].update({'OwningProcess':r['process_id']+1}))
        with self.assertRaisesRegex(ValueError,'listener owner'):
            audit(self.path)

    def test_pause_on_focus_loss_rejected(self):
        p=self.path/'initial-config/Dolphin.ini'
        p.write_text(p.read_text().replace('PauseOnFocusLost = False','PauseOnFocusLost = True'))
        with self.assertRaisesRegex(ValueError,'Background'):
            audit(self.path)


if __name__=='__main__':
    unittest.main()
