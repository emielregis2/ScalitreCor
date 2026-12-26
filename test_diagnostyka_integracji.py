from pathlib import Path
import tempfile,subprocess,sys,json,hashlib,os
import liter_gui as g
def run(script,folder,*args,ok=0):
    p=subprocess.run(g.command(script,folder,list(args)),capture_output=True,encoding="utf-8",env={**os.environ,"PYTHONUTF8":"1","PYTHONDONTWRITEBYTECODE":"1"})
    if p.returncode!=ok: raise AssertionError((p.returncode,p.stdout[-1000:],p.stderr[-1000:]))
    return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
with tempfile.TemporaryDirectory(prefix="scalitrecor_test_") as tmp:
    d=Path(tmp)/"WORK";d.mkdir()
    (d/"A.txt").write_text("I counted 17 books.\nThe sun shines.\n",encoding="utf-8")
    (d/"B.txt").write_text("The cat sat on the mat.\n",encoding="utf-8")
    run(g.SCAL/"scal.py",d)
    t=(d/"WORK_all.txt").read_text(encoding="utf-8")
    t=t.replace("I counted 17 books.","Policzyłem 19 książek.").replace("The sun shines.","Słońce świeci.").replace("The cat sat on the mat.","Kot siedział na macie.")
    (d/"WORK_all pl.txt").write_text(t,encoding="utf-8")
    run(g.ROZDZIEL/"rozdziel.py",d,"--tolerancja","1")
    report=d/"org"/"raport_diagnostyczny.json"
    assert report.is_file(),"No automatic report"
    j=json.loads(report.read_text(encoding="utf-8"))
    assert j["program"]=="ScalitreCor.DIAGNOSTYKA" and not j["zawiera_tresc"] and j["podsumowanie"]["dokumentow"]==2
    assert j["stan"]=="DIAGNOSTYKA_ZAKONCZONA",j["podsumowanie"]
    paths=list(d.glob("* pl.txt"))+list((d/"org").glob("*.txt"))
    h={str(p):sha(p) for p in paths}
    run(g.DIAGNOSTYKA,d,"--procesy","1")
    assert h=={str(p):sha(p) for p in paths}
    j=json.loads(report.read_text(encoding="utf-8"))
    assert all(r["pliki"]["en"]["sciezka"].startswith("org/") and r["pliki"]["pl"]["nazwa"] for r in j["dokumenty"])
    assert not (d/"core").exists() and not (d/"_scalitre").exists()
    assert not list((d/"org").glob(".raport_diagnostyczny_*.tmp"))
    assert "Policzyłem" not in report.read_text(encoding="utf-8")
    report.write_text("unrelated file",encoding="utf-8")
    run(g.DIAGNOSTYKA,d,"--procesy","1",ok=2)
    assert report.read_text(encoding="utf-8")=="unrelated file"
    assert h=={str(p):sha(p) for p in paths}
print("SCALITRECOR_DIAGNOSTYKA_INTEGRATION_OK")