"""Verify actual GUI worker: backups survive failure, disappear after verified success."""
import queue,tempfile,zipfile
from pathlib import Path
from types import SimpleNamespace
import liter_gui as g
with tempfile.TemporaryDirectory(prefix="scalitre_test_") as tmp:
    root=Path(tmp); d=root/"WORK"; d.mkdir()
    ui=SimpleNamespace(events=queue.Queue())
    def work(script,args,expected=0):
        ui.events=queue.Queue()
        g.App.worker(ui,script,d,args,True)
        events=list(ui.events.queue)
        rc,stats=events[-1][1]
        assert rc==expected,events
        return stats
    (d/"A.txt").write_text("This example has one line.\n",encoding="utf-8")
    (d/"B.txt").write_text("This is a second example.\n",encoding="utf-8")
    (d/"user.zip").write_bytes(b"unrelated user file")
    work(g.SCAL/"scal.py",[])
    s=(d/"WORK_all.txt").read_text(encoding="utf-8")
    assert len(list(d.glob("_Scalitre_*.log")))==1
    assert len(list(d.glob("_Scalitre_*.zip")))==1
    with zipfile.ZipFile(next(d.glob("_Scalitre_*.zip"))) as ar:
        assert ar.testzip() is None
        assert not any(n.startswith("_Scalitre_") for n in ar.namelist())
    pl=d/"WORK_all pl.txt"
    pl.write_text("invalid",encoding="utf-8")
    work(g.WORKFLOW,["--rozdziel","--tolerancja","1"],expected=2)
    assert len(list(d.glob("_Scalitre_*.zip")))==2 and len(list(d.glob("_Scalitre_*.log")))==2
    assert (d/"A.txt").exists()
    pl.write_text(s.replace("This example has one line.","Ten przykład ma jedną linię.").replace("This is a second example.","To drugi przykład."),encoding="utf-8")
    (d/"A pl.txt").write_text("Stare tłumaczenie.\n",encoding="utf-8")
    stats=work(g.WORKFLOW,["--rozdziel","--tolerancja","1"])
    assert stats["verified"]
    assert not list(d.glob("_Scalitre_*"))
    assert not (d/"_scalitre").exists()
    assert not (d/"_triplex_kontrola.json").exists()
    assert (d/"org"/"A.txt").is_file()
    assert "Ten przykład" in (d/"A pl.txt").read_text(encoding="utf-8")
    assert (d/"user.zip").read_bytes()==b"unrelated user file"
    assert list((d/"org").glob("Raport rozbieznosci *.md"))
    assert set(root.iterdir())=={d}
    assert not (d/"WORK_all.txt").exists()
    print("SCALITRE_STORAGE_AND_CLEANUP_OK")
