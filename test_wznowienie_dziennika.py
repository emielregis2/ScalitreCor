
"""Journal-restore regression. Synthetic input, no real network or model."""
import io,json,tempfile,hashlib
from pathlib import Path
from unittest.mock import patch
import korekta_llm as K
from korekta import autonom as A, szybka as S
def test():
    with tempfile.TemporaryDirectory() as t:
        f=Path(t);(f/"org").mkdir()
        a=b"Hello world.\nA test.\nEnd.\n"
        b=b"Witaj.\nTo blad.\n"+b"slowo "*80+b"Koniec.\n"
        e=f/"org"/"A.txt";p=f/"A pl.txt";e.write_bytes(a);p.write_bytes(b)
        sha=lambda x:hashlib.sha256(x).hexdigest()
        doc={"nazwa":p.name,"kwalifikacja_llm":"KANDYDAT_DO_WERYFIKACJI","pliki":{"en":{"sciezka":"org/A.txt","sha256":sha(a)},"pl":{"sciezka":p.name,"sha256":sha(b)}},"podsumowanie":{"slow_pl":84,"slow_w_zadaniach":2},"wyniki":[{"id":"test","detektor":"fleksja","typ":"test","dzialanie":"POPRAWKA_LLM","status":"POTWIERDZONY"}],"zadania_llm":[{"linia_pl":2,"linie_en":[2],"wyniki":["test"],"dzialania":["POPRAWKA_LLM"],"slow_pl":2}]}
        (f/K.REPORT).write_text(json.dumps({"program":K.SIGNATURE,"format":"1.0","stan":"DIAGNOSTYKA_ZAKONCZONA","podsumowanie":{"slow_pl":84},"dokumenty":[doc]}),encoding="utf-8")
        class Opener:
            def open(self,*a,**k):return io.BytesIO(b'{"data":[{"id":"fake"}]}')
        class Client:
            def __init__(self,url,dziennik=None):self.path=dziennik;self.resumed=dziennik.exists()
        def engine(c,items,*a,**k):
            if not c.resumed:
                c.path.write_text('{"k":"synthetic","t":"cached"}\n',encoding="utf-8")
                raise OSError("fake disconnect")
            assert "cached" in c.path.read_text(encoding="utf-8")
            return {x["id"]:("To poprawka." if x["aktywny"] else x["pl"]) for x in items},[],[],{}
        with patch.object(K.llm_runtime,"ensure_model",return_value=(True,"fake")),patch("urllib.request.build_opener",return_value=Opener()),patch.object(A,"Klient",Client),patch.object(S,"koryguj",engine):
            assert K.run(f,"fake")==2
            assert not (f/"core"/"A pl_core.txt").exists()
            assert len(list((f/"org").glob("_Scalitre_llm_dziennik_*.jsonl")))==1
            assert K.run(f,"fake")==0
            assert (f/"core"/"A pl_core.txt").exists()
            assert not list((f/"org").glob("_Scalitre_llm_dziennik_*.jsonl"))
        assert p.read_bytes()==b and e.read_bytes()==a
    print("JOURNAL_RESUME_TEST_OK")
if __name__=="__main__":test()

