from pathlib import Path
import tempfile, subprocess, os, json
import liter_gui as g

def run(script, folder, *args, expected=0):
    env=dict(os.environ,PYTHONIOENCODING="utf-8",PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1")
    r=subprocess.run(g.command(script,folder,list(args)),capture_output=True,encoding="utf-8",env=env)
    assert r.returncode==expected,(r.returncode,expected,r.stdout,r.stderr)
    return r.stdout

with tempfile.TemporaryDirectory(prefix="triplex_tolerancja_") as tmp:
    for label,n,missing,mode,rc in [
        ("Ponizej",200,1,"normal",0),
        ("Granica",100,1,"normal",2),
        ("Powyzej",200,3,"normal",2),
        ("Znacznik",200,0,"marker",2),
        ("Pusty",200,0,"empty",2),
        ("Petla",200,0,"loop",0),
        ("Zgodny",100,0,"normal",0),
        ("Uklad",200,1,"layout",0),
    ]:
        d=Path(tmp)/label; d.mkdir()
        en=[f"This is a distinct example paragraph number {i:04d} for quality control." for i in range(n)]
        if mode=="layout": en[20]=" ".join(f"This is a long example sentence number {i}." for i in range(80))
        orig="\n\n".join(en)+"\n"
        (d/"A.txt").write_text(orig,encoding="utf-8")
        (d/"B.txt").write_text("Another distinct example.\n",encoding="utf-8")
        run(g.SCAL/"scal.py",d)
        series=d/(d.name+"_all.txt"); pl=d/(d.name+"_all pl.txt")
        rows=series.read_text(encoding="utf-8").splitlines()
        a=next(i for i,s in enumerate(rows) if "[[1|" in s)
        b=next(i for i,s in enumerate(rows) if "[[2|" in s)
        payload=[i for i in range(a+1,b) if rows[i].strip()]
        if mode=="marker": rows[b]=""
        elif mode=="empty":
            for i in payload: rows[i]=""
        elif mode=="loop": rows[payload[10]]+=" "+" ".join(["powtórzenie"]*20)
        elif mode=="layout":
            i=next(i for i in payload if "long example sentence" in rows[i]); del rows[i]
        else:
            for i in sorted(payload[10:10+missing],reverse=True): del rows[i:i+2]
        text="\n".join(rows)+"\n"
        text=text.replace("This is a distinct example paragraph number","To przykładowy osobny akapit numer").replace("for quality control.","dla kontroli jakości.").replace("Another distinct example.","Inny odrębny przykład.").replace("This is a long example sentence number","To długie przykładowe zdanie numer")
        pl.write_text(text,encoding="utf-8")
        log=run(g.WORKFLOW,d,"--rozdziel","--tolerancja","1",expected=rc)
        assert not (d/"_naprawa_deepl").exists()
        if rc==0:
            assert (d/"org"/"A.txt").read_text(encoding="utf-8")==orig
            assert not series.exists() and not pl.exists()
            assert (d/"A pl.txt").exists()
            reports=list((d/"org").glob("Raport rozbieznosci *.md")); assert len(reports)==1
            if label=="Petla": assert "linie z pętlą: 1" in reports[0].read_text(encoding="utf-8")
            if label=="Uklad": assert "NIE zlozono dlugich linii" in reports[0].read_text(encoding="utf-8")
        else:
            assert (d/"A.txt").exists() and series.exists() and pl.exists()
            assert len(list(d.glob("Raport rozbieznosci *.md")))==1
        print(label,"OK",rc)
