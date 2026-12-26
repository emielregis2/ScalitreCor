"""Fast mode regressions: synthetic examples and fake model (no network)."""
import collections,json,threading,unittest
import korekta_llm as K
from korekta import szybka as S, autonom as A
from unittest.mock import patch

def finding(id, line, status="POTWIERDZONY",action="POPRAWKA_LLM",detector="fleksja",typ="test",fragment=None,repeat=0):
    return {"id":id,"detektor":detector,"typ":typ,"status":status,"dzialanie":action,
            "pl":{"linia":line,"od":0,"do":len(fragment)} if fragment else None,
            "dowody":{"powtorzen":repeat}}

def job(id,line,elen,action,words):
    return {"linia_pl":line,"linie_en":[elen],"wyniki":[id],"dzialania":[action],"slow_pl":words}

class Model:
    def __init__(self):self.blok=threading.Lock();self.stat=collections.Counter();self.calls=[]
    def pytaj(self,model,system,data,limit):
        self.calls.append(data)
        if "do_korekty" in data:
            out=[]
            for x in data["do_korekty"]:
                if x["pl"]=="She was waiting for him in the garden.":
                    out.append([x["id"],x["pl"],"Czekała na niego w ogrodzie.","Z"])
                elif x["pl"]=="Oprzeł się o ścianę.":
                    out.append([x["id"],"Oprzeł","Oparł","F"])
            return json.dumps(out)
        if "pary" in data:
            return json.dumps([{"id":x["id"],**{v:"BLAD" if "Oprzeł" in x[v] or "She was waiting" in x[v] else "OK" for v in ("wariant_1","wariant_2")}} for x in data["pary"]])
        raise AssertionError("Unexpected call")

class Fast(unittest.TestCase):
    def test_confirmed_and_special(self):
        en=["He leaned against the wall.","She was waiting for him in the garden.","The dog slept.","I know."]
        pl=["Oprzeł się o ścianę.","She was waiting for him in the garden.","Pies spał.","Wiem."]
        f=[finding("a",1),finding("b",2,action="UZUPELNIENIE_LLM",detector="nieprzetlumaczone",typ="fragment_skopiowany_z_EN",fragment=pl[1]),finding("c",3,status="PODEJRZENIE"),finding("d",4,action="USTAL_NARRATORA")]
        d={"wyniki":f,"zadania_llm":[job(x["id"],i,i,x["dzialanie"],len(pl[i-1].split())) for i,x in enumerate(f,1)]}
        jobs,skipped=K.targets(d,en,pl)
        self.assertEqual(set(jobs),{1,2})
        self.assertEqual(jobs[2]["strict_spans"],[(0,len(pl[1]))])
        self.assertEqual(jobs[2]["dowody"][0]["oczekiwane"]["operacja"],"PRZETLUMACZ_FRAGMENT")
        fake=Model()
        result,decisions,failed,_=S.koryguj(fake,list(jobs.values()),"fake",["fake"])
        self.assertEqual(result["1"],"Oparł się o ścianę.")
        self.assertEqual(result["2"],"Czekała na niego w ogrodzie.")
        self.assertEqual(len([d for d in fake.calls if "do_korekty" in d]),1)
        self.assertFalse(failed)
    def test_packs_and_context(self):
        e=[]
        for i in range(10):
            e.append({"id":str(2*i+1),"en":"This is a test.","pl":"To jest test.","aktywny":True})
            e.append({"id":str(2*i+2),"en":"Context.","pl":"Kontekst.","aktywny":False})
        packs=S.plan_paczek(e)
        self.assertEqual([len(x) for x in packs],[4,4,2])
        fake=Model();S.koryguj(fake,e,"fake",["fake"])
        calls=[x for x in fake.calls if "do_korekty" in x]
        self.assertEqual(len(calls),3)
        self.assertTrue(all(int(x["id"])%2 for c in calls for x in c["do_korekty"]))
        self.assertTrue(all("kontekst_przed" in x for c in calls for x in c["do_korekty"]))
    def test_invalid_span_and_no_suspicions(self):
        p="She was waiting for him in the garden."
        f=finding("a",1,action="UZUPELNIENIE_LLM",detector="nieprzetlumaczone",typ="fragment_skopiowany_z_EN",fragment=p)
        d={"wyniki":[f],"zadania_llm":[job("a",1,1,"UZUPELNIENIE_LLM",8)]}
        self.assertFalse(K.targets(d,["Unrelated source."],[p])[0])
        f["status"]="PODEJRZENIE"
        self.assertFalse(K.targets(d,[p],[p])[0])
    def test_no_proof_no_judge(self):
        class Fake(Model):
            def pytaj(self,m,system,d,limit):
                self.calls.append(d)
                if "do_korekty" in d:return json.dumps([["1","dobry","ładny","Z"]])
                raise AssertionError("Judge must not be called for a proposal without evidence")
        e=[{"id":"1","en":"This is a good test.","pl":"To dobry test.","aktywny":True}]
        fake=Fake();out,_,_,_=S.koryguj(fake,e,"fake",["fake"])
        self.assertEqual(out["1"],e[0]["pl"])
        self.assertEqual(len(fake.calls),1)
    def test_strict_retry_single_request_and_no_salvage(self):
        class Fake(Model):
            def pytaj(self,m,system,d,limit):
                self.calls.append(d)
                assert "OSTATNIA PROBA FORMATU" in system
                assert len(d["do_korekty"])==1
                return "[] []"
        e=[{"id":str(i),"en":"This is a test.","pl":"To jest test.","aktywny":i!=2} for i in range(1,4)]
        fake=Fake();out,dec,fail,stats=S.koryguj(fake,e,"fake",["fake"],ostatnia_proba=True)
        self.assertEqual(len(fake.calls),2)
        self.assertEqual(out,{x["id"]:x["pl"] for x in e})
        self.assertEqual({x["id"] for x in fail},{"1","3"})
        self.assertTrue(all(x["terminal"] for x in fail))
        self.assertTrue(all(K.failure_code(x["powod"])=="MULTIPLE_JSON_VALUES" for x in fail))
        self.assertFalse(dec)

    def test_strict_valid_empty_and_wrong_id(self):
        class Fake(Model):
            def __init__(self,answer):super().__init__();self.answer=answer
            def pytaj(self,*args):self.calls.append(args);return self.answer
        e=[{"id":"1","en":"This is a test.","pl":"To jest test.","aktywny":True}]
        for answer,expected in [("[]",0),('[["2","test","tekst","F"]]',1),("[] comment",1),("[] []",1),("not JSON",1)]:
            fake=Fake(answer);out,dec,fail,_=S.koryguj(fake,e,"fake",["fake"],ostatnia_proba=True)
            self.assertEqual(len(fake.calls),1);self.assertEqual(len(fail),expected)
            self.assertEqual(out["1"],e[0]["pl"])

if __name__=="__main__":unittest.main(verbosity=2)
