from pathlib import Path
import tempfile,subprocess,sys,os,json
p=Path(sys.argv[1])
with tempfile.TemporaryDirectory() as t:
    d=Path(t)/"WORK";d.mkdir()
    (d/"A.txt").write_text("The cat is asleep.\n",encoding="utf-8")
    env=dict(os.environ,LOCALAPPDATA=str(Path(t)/"NoAI"),SCALITRE_FAST_ALIGN="0",PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1")
    def run(script,*args):
        return subprocess.run([sys.executable,"-B",str(script),str(d),*args],capture_output=True,encoding="utf-8",env=env)
    a=run(p/"litert/scripts/scal.py");assert a.returncode==0
    s=(d/"WORK_all.txt").read_text(encoding="utf-8").replace("The cat is asleep.","Kot śpi.")
    (d/"WORK_all pl.txt").write_text(s,encoding="utf-8")
    b=run(p/"litert-rozdziel/scripts/rozdziel.py","--tolerancja","1")
    assert b.returncode==0,(b.returncode,b.stdout[-500:],b.stderr[-500:])
    assert (d/"org/A.txt").exists() and (d/"A pl.txt").exists()
    j=json.loads((d/"org"/"raport_diagnostyczny.json").read_text(encoding="utf-8"))
    assert j["stan"]=="NIEPELNY" and j["podsumowanie"]["bledy_techniczne"]>0
    assert j["dokumenty"][0]["kwalifikacja_llm"]=="WSTRZYMANE"
print("BASIC_OFFLINE_WITHOUT_MORFEUSZ_NUMBA_OK")