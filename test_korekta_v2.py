"""Regression test: local correction safety; no live corpus or LLM. Wersja Program/test_korekta_v2.py dla autonom_v2.py 2.3."""
import collections,hashlib,json,tempfile,threading
from pathlib import Path
import korekta_llm as K
from korekta import autonom as A

def sha(b):return hashlib.sha256(b).hexdigest()

def test_parser():
    for value in ('{"wariant_1":"OK","wariant_1":"BLAD","wariant_2":"OK"}','{"wariant_1":"BLAD","wariant_2":"OK"} 0','{"wariant_1":"BLAD","wariant_2":"OK"} true','{"wariant_1":"BLAD","wariant_2":"OK"} {}','{"x":NaN}'):
        try:A.z_json(value)
        except ValueError:pass
        else:raise AssertionError("ambiguous response accepted")
    ok='{"wariant_1":"BLAD","wariant_2":"OK"}'
    assert A.z_json(ok+"\nUwaga: poprawka.",True)["wariant_2"]=="OK"
    try:A.z_json(ok+"\nUwaga: poprawka.")
    except ValueError:pass
    else:raise AssertionError("judge suffix accepted")
    class Fake(A.Klient):
        def __init__(self,bad):self.blok=threading.Lock();self.stat=collections.Counter();self.calls=0;self.bad=bad
        def pytaj(self,m,sys,d,limit):
            self.calls+=1
            if self.calls<=self.bad:return '[1,0]'
            return json.dumps([{"id":p["id"],**{k:"BLAD" if p[k]=="wrong" else "OK" for k in ("wariant_1","wariant_2")}} for p in d["pary"]])
    def judge(k):
        w={"id":"1","id_poprawki":"Z1","po":"right","stan":"SEDZIA"}
        A.osadz(k,["fake"],[w],lambda _:{"en":"x","kontekst_en":[],"stary":"wrong"});return w["stan"]
    k=Fake(1);assert judge(k)=="ZAPISZ" and k.calls==3 and k.stat["sedzia_ponowienia"]==1
    k=Fake(99);assert judge(k)=="ZOSTAW" and k.calls==2 and k.stat["sedzia_zly_format"]==2
def test_runner():
    with tempfile.TemporaryDirectory() as t:
        f=Path(t);(f/"org").mkdir()
        a=b"Hello world.\r\nA test.\r\nEnd.\r\n";b=b"Witaj.\r\nTo blad.\r\n"+b"slowo "*80+b"Koniec.\r\n"
        docs=[]
        for name in ("A","B","C"):
            e=f/"org"/f"{name}.txt";p=f/f"{name} pl.txt";e.write_bytes(a);p.write_bytes(b)
            doc={"nazwa":p.name,"kwalifikacja_llm":"KANDYDAT_DO_WERYFIKACJI","pliki":{"en":{"sciezka":"org/"+e.name,"sha256":sha(a)},"pl":{"sciezka":p.name,"sha256":sha(b)}},"podsumowanie":{"slow_pl":84,"slow_w_zadaniach":2},"wyniki":[{"id":"test","detektor":"fleksja","typ":"test","dzialanie":"POPRAWKA_LLM","status":"POTWIERDZONY"}],"zadania_llm":[{"linia_pl":2,"linie_en":[2],"wyniki":["test"],"dzialania":["POPRAWKA_LLM"],"slow_pl":2}]}
            docs.append(doc)
        docs[2]["kwalifikacja_llm"]="WSTRZYMANE";docs[2]["podsumowanie"]["slow_w_zadaniach"]=30
        (f/"org"/"B.txt").unlink()
        report={"program":K.SIGNATURE,"format":"1.0","stan":"NIEPELNY","podsumowanie":{"slow_pl":252,"slow_w_zadaniach":34},"dokumenty":docs,"brakujace_pary":["D pl.txt"]}
        (f/K.REPORT).write_text(json.dumps(report),encoding="utf-8")
        scope=K.report_scope(report);assert scope["requested"]==4 and scope["pct"]<5
        def fake(items):
            assert [x["id"] for x in items if x["aktywny"]]==["2"]
            assert next(x for x in items if x["aktywny"])["en"]=="A test."
            out={x["id"]:x["pl"] for x in items};out["2"]="To poprawka."
            return out,[{"id":"2","typ":"F","stan":"ZAPISZ"}],[],{}
        assert K.run(f,"fake",0.5,engine=fake)==2 and not (f/"core").exists()
        assert K.run(f,"fake",5,engine=fake)==2
        core=f/"core"/"A pl_core.txt";assert core.read_bytes()==b"Witaj.\r\nTo poprawka.\r\n"+b"slowo "*80+b"Koniec.\r\n"
        assert not (f/"core"/"B pl_core.txt").exists()
        assert all((f/f"{n} pl.txt").read_bytes()==b for n in ("A","B","C"))
        assert (f/"org"/"A.txt").read_bytes()==a
        assert K.run(f,"fake",5,engine=lambda _:(_ for _ in ()).throw(AssertionError("existing file processed")))==2
        assert core.read_bytes()==b"Witaj.\r\nTo poprawka.\r\n"+b"slowo "*80+b"Koniec.\r\n"
        (f/"org"/"B.txt").write_bytes(a+b"stale")
        assert K.run(f,"fake",5,engine=fake)==2
        assert not (f/"core"/"B pl_core.txt").exists()
        assert any(z.get("reason")=="INVALID_OR_STALE_PAIR" for q in (f/"org").glob("raport_korekty_llm.json") for z in json.loads(q.read_text())["documents"])
if __name__=="__main__":
    test_parser();test_runner();print("V2_INTEGRATION_TEST_OK")

