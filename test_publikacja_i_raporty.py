"""Synthetic publication, retry and report-location regressions; no local model."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import korekta_llm as K
import raporty_lokalne as R
from test_retry_encoding import create_doc,setup_report,sha

class Publication(unittest.TestCase):
    def test_partial_then_retry(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);d,a,b=create_doc(p,"A","cp1250")
            setup_report(p,[d],[])
            def first(items):
                return {x["id"]:("Lepszy tekst." if x["id"]=="1" else x["pl"]) for x in items},[],[{"id":"2","powod":"OUTPUT_TRUNCATED"}],{}
            self.assertEqual(K.run(p,"fake",engine=first,publish=True),2)
            live=p/"A pl.txt";bak=p/"tech"/live.name
            self.assertEqual(bak.read_bytes(),b);self.assertEqual((p/"A.txt").read_bytes(),a)
            self.assertEqual(live.read_bytes(),b.replace(b"Zwykly",b"Lepszy"))
            r=json.loads((p/"org"/R.CORRECTION).read_bytes())
            self.assertEqual(r["documents"][0]["publication"],"PUBLISHED")
            self.assertEqual(len(K.retry_candidates(r)),1)
            def second(items):
                self.assertEqual([x["id"] for x in items if x["aktywny"]],["2"])
                return {x["id"]:("Poprawny tekst." if x["aktywny"] else x["pl"]) for x in items},[],[],{}
            self.assertEqual(K.run(p,"fake",engine=second,retry_only=True,publish=True),0)
            self.assertEqual(live.read_bytes(),b.replace(b"Zwykly",b"Lepszy").replace(b"Wadliwy",b"Poprawny"))
            self.assertEqual(bak.read_bytes(),b)
            self.assertEqual(len(list((p/"org").glob("raport_korekty_llm*.json"))),1)
            self.assertFalse(list(p.glob("raport_korekty_llm*.json")))
    def test_failure_then_resume_without_model(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);d,a,b=create_doc(p,"A");setup_report(p,[d],[])
            def engine(items):
                return {x["id"]:("Poprawny tekst." if x["aktywny"] else x["pl"]) for x in items},[],[],{}
            with patch.object(K,"replace_translation",side_effect=PermissionError("blocked")):
                self.assertEqual(K.run(p,"fake",engine=engine,publish=True),2)
            self.assertEqual((p/"A pl.txt").read_bytes(),b)
            def no_model(items):self.fail("must not call model")
            self.assertEqual(K.run(p,"fake",engine=no_model,retry_only=True,publish=True),0)
            self.assertEqual((p/"tech/A pl.txt").read_bytes(),b)
            self.assertNotEqual((p/"A pl.txt").read_bytes(),b)
    def test_external_change_blocks_publish(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);f=p/"A pl.txt";f.write_bytes(b"edited")
            with self.assertRaises(ValueError):K.replace_translation(p,f,b"original",b"original",b"new")
            self.assertEqual(f.read_bytes(),b"edited")
            self.assertFalse((p/"tech").exists())

if __name__=="__main__":unittest.main(verbosity=2)
