import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import llm_runtime as R
import korekta_llm as K

class Test(unittest.TestCase):
    def test_auto_starts_only_local_model(self):
        calls=[]
        def command(cli,args,timeout=20):
            calls.append(args)
            if args[0]=='ls':return json.dumps([{'modelKey':'gemma','type':'llm'}])
            if args[0]=='ps':return '[]'
            return ''
        with patch.object(R,'find_cli',return_value='local-lms'),patch.object(R,'available_api',side_effect=[None,{'gemma'}]),patch.object(R,'cli_call',side_effect=command):
            self.assertTrue(R.ensure_model('gemma',lambda x:None)[0])
        self.assertIn(['server','start','--port','1234','--bind','127.0.0.1'],calls)
        self.assertIn(['load','gemma','--identifier','gemma','--yes'],calls)
        self.assertNotIn('get',[x[0] for x in calls])
    def test_no_model_no_start_or_download(self):
        calls=[]
        def command(cli,args,timeout=20):
            calls.append(args);return '[]'
        with patch.object(R,'find_cli',return_value='local-lms'),patch.object(R,'available_api',return_value=None),patch.object(R,'cli_call',side_effect=command):
            self.assertFalse(R.ensure_model('missing',lambda x:None)[0])
        self.assertEqual([x[0] for x in calls],['ls','ps'])
    def test_no_install(self):
        with patch.object(R,'find_cli',return_value=None),patch.object(R,'find_app',return_value=None),patch.object(R,'available_api',return_value=None),patch.object(R,'cli_call',side_effect=AssertionError):
            self.assertFalse(R.ensure_model('gemma')[0])
    def test_existing_model(self):
        def command(cli,args,timeout=20):
            if args[0]=='ls':return '[{"modelKey":"gemma"}]'
            if args[0]=='ps':return '[{"identifier":"gemma"}]'
            raise AssertionError(args)
        with patch.object(R,'find_cli',return_value='local-lms'),patch.object(R,'available_api',return_value={'gemma'}),patch.object(R,'cli_call',side_effect=command):
            self.assertTrue(R.ensure_model('gemma',lambda x:None)[0])
    def test_write_retries(self):
        import os
        with tempfile.TemporaryDirectory() as t:
            a,b=Path(t)/'temp',Path(t)/'report'
            a.write_text('new');b.write_text('old')
            counts=[]
            def replace(x,y):
                counts.append(1)
                if len(counts)<4:raise PermissionError('locked')
                os.replace(x,y)
            K.atomic_replace_retry(a,b,replace=replace,sleep=lambda x:None)
            self.assertEqual(len(counts),4);self.assertEqual(b.read_text(),'new')
    def test_permanent_lock_fallback(self):
        import os
        with tempfile.TemporaryDirectory() as t:
            a,b=Path(t)/'temp',Path(t)/'report.json'
            a.write_text('new');b.write_text('old')
            def replace(x,y):
                if y==b:raise PermissionError('locked')
                os.replace(x,y)
            with patch.object(K,'atomic_replace_retry',side_effect=replace):
                p=K.publish_report(a,b)
            self.assertNotEqual(p,b);self.assertEqual(p.read_text(),'new');self.assertEqual(b.read_text(),'old')
    def test_other_io_error_not_retried(self):
        with self.assertRaises(FileNotFoundError):
            K.atomic_replace_retry('missing','other',replace=lambda a,b:(_ for _ in ()).throw(FileNotFoundError()),sleep=lambda _:self.fail('retry'))
if __name__=='__main__':unittest.main(verbosity=2)
