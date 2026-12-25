from pathlib import Path
import tempfile, subprocess, sys, os, json
import liter_gui as g

def run(script, folder, *args, expected=0):
    env=dict(os.environ,PYTHONIOENCODING="utf-8",PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1")
    p=subprocess.run(g.command(script,folder,list(args)),capture_output=True,encoding="utf-8",env=env)
    print(p.stdout,p.stderr)
    assert p.returncode==expected,(script,p.returncode,expected)
    return p.stdout

with tempfile.TemporaryDirectory(prefix="triplex_regresja_") as tmp:
    d=Path(tmp)/"TEST_STRUKTURA"; d.mkdir()
    long=" ".join("This is an illustrative sentence number %d."%i for i in range(1,80))
    (d/"A.txt").write_text(long+"\n\nThe second paragraph ends here.\n",encoding="utf-8")
    (d/"B.txt").write_text("The example is intentionally artificial.\n",encoding="utf-8")
    run(g.SCAL/"scal.py",d)
    series=d/(d.name+"_all.txt"); pl=d/(d.name+"_all pl.txt")
    good=series.read_text(encoding="utf-8").replace("This is an illustrative sentence number", "To jest przykładowe zdanie numer").replace("The second paragraph ends here.", "Drugi akapit kończy się tutaj.").replace("The example is intentionally artificial.", "Przykład jest celowo sztuczny.")
    rows=good.splitlines()
    # Corrupt the line layout of the first document while retaining both markers.
    first=next(i for i,s in enumerate(rows) if "[[1|" in s)
    second=next(i for i,s in enumerate(rows) if "[[2|" in s)
    payload=[i for i in range(first+1,second) if rows[i].strip()]
    assert len(payload)>3
    bad="\n".join(s for i,s in enumerate(rows) if i not in set(payload[1:-1]))+"\n"
    pl.write_text(bad,encoding="utf-8")
    log=run(g.WORKFLOW,d,"--rozdziel","--zachowaj-techniczne",expected=2)
    assert "NIE zlozono dlugich linii" in log and "niepuste" in log
    marker=d/"_triplex_kontrola.json"
    assert json.loads(marker.read_text(encoding="utf-8"))["stan"]=="blocked"
    assert (d/"A.txt").exists()
    log=run(g.ROZDZIEL/"rozdziel.py",d,"--tylko-sprzatanie","--zachowaj-techniczne",expected=2)
    assert "BLOKADA STRUKTURY" in log and (d/"A.txt").exists()
    pack=d/"_naprawa_deepl"
    assert (pack/"manifest.json").is_file()
    first_manifest=(pack/"manifest.json").read_bytes()
    run(g.WORKFLOW,d,"--przygotuj")
    assert (pack/"manifest.json").read_bytes()==first_manifest
    assert (pack/series.name).exists()
    external=Path(tmp)/"DeepL"; external.mkdir()
    p=external/pl.name
    p.write_text("invalid translation",encoding="utf-8")
    old=pl.read_bytes()
    run(g.WORKFLOW,d,"--wczytaj","--zachowaj-techniczne","--pliki",str(p),expected=2)
    assert pl.read_bytes()==old
    p.write_text(bad,encoding="utf-8")
    run(g.WORKFLOW,d,"--wczytaj","--zachowaj-techniczne","--pliki",str(p),expected=2)
    assert (pack/"manifest.json").is_file()
    assert len(list(d.glob("_naprawa_deepl_archiwum_*")))==1
    assert (d/"A.txt").exists()
    p.write_text(good,encoding="utf-8")
    import zipfile
    z=external/"DeepL.zip"
    with zipfile.ZipFile(z,"w") as ar:
        ar.write(p,p.name)
    run(g.WORKFLOW,d,"--wczytaj","--zachowaj-techniczne","--pliki",str(z))
    assert not pack.exists()
    assert len(list(d.glob("_naprawa_deepl_archiwum_*")))==2
    assert (d/"org"/"A.txt").exists() and (d/"A pl.txt").exists()
    assert json.loads(marker.read_text(encoding="utf-8"))["stan"]=="ready"
    print("AUTOMATYCZNY CYKL NAPRAWY OK")
