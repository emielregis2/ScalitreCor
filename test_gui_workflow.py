from pathlib import Path
import tempfile, subprocess, sys, os, zipfile
import liter_gui as g

def run(script, folder, *args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    p = subprocess.run(g.command(script, folder, list(args)), capture_output=True, encoding="utf-8", env=env)
    print(p.stdout, p.stderr)
    assert p.returncode == 0, (script, p.returncode)

# Informational warnings must never turn a verified completion into a failure.
for stage,args,button in ((g.SCAL/"scal.py",[],"scal_btn"),(g.WORKFLOW,["--rozdziel"],"sep_btn"),(g.WORKFLOW,["--wczytaj"],"sep_btn"),(g.KOREKTA,[],"llm_btn")):
    stats={"script":str(stage),"args":args,"verified":True,"llm_complete":True,"warnings":["informational warning"]}
    prefix="" if button=="llm_btn" else "Card."
    assert g.stage_button_result(0,stats)==(button,prefix+"Success.TButton")
    for rc in (1,2):
        assert g.stage_button_result(rc,stats)==(button,prefix+"Error.TButton")
assert g.stage_button_result(0,{"script":str(g.WORKFLOW),"args":["--rozdziel"],"verified":False})==("sep_btn","Card.Error.TButton")
assert g.stage_button_result(0,{"script":str(g.KOREKTA),"args":[],"llm_complete":True,"llm_summary":{"publication_failed":1}})==("llm_btn","Error.TButton")
assert g.stage_button_result(0,{"script":str(g.DIAGNOSTYKA),"args":[]}) is None
print("STAGE_COLOR_TEST_OK")

with tempfile.TemporaryDirectory(prefix="liter_gui_test_") as tmp:
    t = Path(tmp)
    d = t / "TEST"
    d.mkdir()
    (d / "A.txt").write_text("I thought about the question.\n", encoding="utf-8")
    (d / "B.txt").write_text("This is an example.\n", encoding="utf-8")
    (d / "ignore.pdf").write_bytes(b"untouched")
    g.backup_folder(d, t / "backup.zip")
    with zipfile.ZipFile(t / "backup.zip") as z:
        assert set(z.namelist()) == {"A.txt", "B.txt"}
    run(g.SCAL / "scal.py", d)
    merged = d / "TEST_all.txt"
    assert merged.exists()
    assert "===== [[1" not in merged.read_text(encoding="utf-8")
    s = merged.read_text(encoding="utf-8")
    assert "[[1|A]]" in s and "[[2|B]]" in s
    (d / "TEST_all pl.txt").write_text(s.replace("I thought about the question.", "Zmyśliłam się.").replace("This is an example.", "To jest przykład."), encoding="utf-8")
    run(g.ROZDZIEL / "rozdziel.py", d, "--zachowaj-techniczne")
    assert "Zamyśliłam się." in (d / "A pl.txt").read_text(encoding="utf-8")
    assert "To jest przykład." in (d / "B pl.txt").read_text(encoding="utf-8")
    assert (d / "org" / "A.txt").exists()
    assert (d / "ignore.pdf").read_bytes() == b"untouched"
    print("GUI_WRAPPER_ROUNDTRIP_OK")
