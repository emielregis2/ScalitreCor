
"""Live model, synthetic text only. Kills only the subprocess created here."""
import hashlib,json,os,subprocess,sys,time,tempfile
from pathlib import Path
import korekta_llm as K
def main():
    root=Path(os.environ["LOCALAPPDATA"])/"ScalitreCorAI"
    root.mkdir(exist_ok=True)
    f=Path(tempfile.mkdtemp(prefix="test_3A_",dir=root));(f/"org").mkdir()
    en=["I put it into the pocket.","The ordinary day passed quietly. "*75,"It took 14 days.","The ordinary day passed quietly. "*75,"He stood in front of me.","The ordinary day passed quietly. "*75,"She found the key.","The ordinary day passed quietly. "*75]
    pl=["Wlozylem to do kiesze\u0144.","Zwyczajny dzien minal spokojnie. "*75,"Trwalo to 40 dni.","Zwyczajny dzien minal spokojnie. "*75,"Stal w mnie.","Zwyczajny dzien minal spokojnie. "*75,"Ona znalaz\u0142a klucz.","Zwyczajny dzien minal spokojnie. "*75]
    a=("\n".join(en)+"\n").encode();b=("\n".join(pl)+"\n").encode()
    e=f/"org"/"A.txt";p=f/"A pl.txt";e.write_bytes(a);p.write_bytes(b)
    sha=lambda x:hashlib.sha256(x).hexdigest()
    findings=[];jobs=[]
    for n in (1,3,5,7):
        i=str(n);findings.append({"id":i,"detektor":"fleksja","typ":"test","dzialanie":"POPRAWKA_LLM","status":"POTWIERDZONY"});jobs.append({"linia_pl":n,"linie_en":[n],"wyniki":[i],"dzialania":["POPRAWKA_LLM"],"slow_pl":len(pl[n-1].split())})
    doc={"nazwa":p.name,"kwalifikacja_llm":"KANDYDAT_DO_WERYFIKACJI","pliki":{"en":{"sciezka":"org/A.txt","sha256":sha(a)},"pl":{"sciezka":p.name,"sha256":sha(b)}},"podsumowanie":{"slow_pl":sum(len(x.split()) for x in pl)},"wyniki":findings,"zadania_llm":jobs}
    report={"program":K.SIGNATURE,"format":"1.0","stan":"DIAGNOSTYKA_ZAKONCZONA","podsumowanie":{"slow_pl":doc["podsumowanie"]["slow_pl"]},"dokumenty":[doc]}
    (f/K.REPORT).write_text(json.dumps(report),encoding="utf-8")
    cmd=[sys.executable,"-B","-u",str(Path(K.__file__).resolve()),str(f),"--threads","1","--audit"]
    print("SYNTHETIC_LIVE_TEST_DIR",f,flush=True)
    target=f/"core"/"A pl_core.txt"
    with (f/"test_przerwany.log").open("w",encoding="utf-8") as log:
        proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
        try:
            until=time.monotonic()+120
            found=None
            while time.monotonic()<until and proc.poll() is None:
                for j in (f/"org").glob("_Scalitre_llm_dziennik_*.jsonl"):
                    if j.stat().st_size:
                        try:
                            first=json.loads(j.read_text(encoding="utf-8").splitlines()[0])
                            if "k" in first and "t" in first:found=j;break
                        except (ValueError,IndexError):pass
                if found:break
                time.sleep(.1)
            assert found and proc.poll() is None,"process ended or no real cache entry"
            proc.kill();proc.wait(timeout=10)
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
    assert found.exists() and not target.exists(),"cache lost or premature CORE"
    print("REAL_PROCESS_KILLED_JOURNAL_RETAINED",flush=True)
    with (f/"test_wznowiony.log").open("w",encoding="utf-8") as log:
        proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
        try:rc=proc.wait(timeout=240)
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
    reports=sorted((f/"org").glob("raport_korekty_llm.json"))
    result=json.loads(reports[-1].read_text(encoding="utf-8"))
    hits=sum(x.get("engine_stats",{}).get("model",{}).get("z_dziennika",0) for x in result["documents"])
    print("REAL_RESUME","rc",rc,"hits",hits,"core",target.exists(),"changes",sum(x.get("changes",0) for x in result["documents"]),flush=True)
    assert hits>=1 and target.exists() and not found.exists(),"resume did not finish safely"
    assert p.read_bytes()==b and e.read_bytes()==a
    print("REAL_LIVE_RESUME_OK",flush=True)
if __name__=="__main__":main()

