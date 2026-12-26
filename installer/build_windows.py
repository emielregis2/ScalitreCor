"""Build an offline Windows x64 ZIP from the verified local Python environment."""
from pathlib import Path
import importlib.metadata as md
import hashlib, os, platform, shutil, subprocess, sys, tempfile, zipfile

VERSION = "2026.12.26.6-pre"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parent / "Instalacja"
DEPS = ("morfeusz2", "numpy", "numba", "llvmlite")
def run(args, **kw):
    subprocess.run([str(x) for x in args], check=True, **kw)
def filehash(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
def main():
    if os.name != "nt" or sys.version_info[:2] != (3,12) or platform.machine().upper() not in ("AMD64","X86_64"):
        raise SystemExit("Required: Windows x64 Python 3.12")
    OUT.mkdir(exist_ok=True)
    name = f"ScalitreCor_{VERSION}_Windows_x64.zip"
    final = OUT / name
    if final.exists():
        raise SystemExit(f"Refusing to overwrite: {final}")
    with tempfile.TemporaryDirectory(prefix="ScalitreCor_build_") as tmp:
        stage = Path(tmp)/"package"
        stage.mkdir()
        app = stage/"ScalitreCor"/"Program"
        runtime = stage/"ScalitreCor"/"runtime"
        app.mkdir(parents=True)
        runtime.mkdir()
        files = subprocess.check_output(["git","ls-files","-z"], cwd=ROOT).decode("utf-8").split("\0")
        for rel in filter(None,files):
            if rel.startswith("installer/") or rel in (".gitignore",".gitattributes"):
                continue
            src=ROOT/rel
            dst=app/rel
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,dst)
        for f in ("Instaluj.cmd","Instaluj.ps1","CZYTAJ.txt"):
            shutil.copy2(ROOT/"installer"/f,stage/f)
        base=Path(sys.base_prefix)
        for f in ("python.exe","pythonw.exe","python3.dll","python312.dll","vcruntime140.dll","vcruntime140_1.dll","LICENSE.txt","NEWS.txt"):
            shutil.copy2(base/f,runtime/f)
        for d in ("DLLs","tcl","Lib"):
            shutil.copytree(base/d,runtime/d,ignore=shutil.ignore_patterns("__pycache__","site-packages","test","tests","idle_test"))
        target=runtime/"Lib"/"site-packages"
        target.mkdir()
        site=Path(sys.prefix)/"Lib"/"site-packages"
        for name_dep in DEPS:
            dist=md.distribution(name_dep)
            print(name_dep,dist.version,flush=True)
            for entry in dist.files or []:
                source=Path(dist.locate_file(entry)).resolve()
                if not source.is_file() or not source.is_relative_to(site.resolve()) or "__pycache__" in source.parts:
                    continue
                dest=target/source.relative_to(site.resolve())
                dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(source,dest)
        python=runtime/"python.exe"
        env=dict(os.environ,LOCALAPPDATA=str(Path(tmp)/"isolated"),PYTHONNOUSERSITE="1",PYTHONDONTWRITEBYTECODE="1",PYTHONUTF8="1",NUMBA_CACHE_DIR=str(Path(tmp)/"numba"))
        for k in ("PYTHONHOME","PYTHONPATH","VIRTUAL_ENV"):
            env.pop(k,None)
        print("Checking portable runtime and GUI libraries",flush=True)
        code="import sys,pathlib,tkinter,morfeusz2,numpy,numba; p=pathlib.Path(sys.prefix); assert p==pathlib.Path(sys.executable).parent; assert all(pathlib.Path(m.__file__).is_relative_to(p) for m in (morfeusz2,numpy,numba)); print(tkinter.Tcl().eval('info patchlevel')); assert morfeusz2.Morfeusz().analyse('test'); print('PORTABLE_RUNTIME_OK')"
        run([python,"-I","-B","-c",code],env=env,cwd=stage)
        run([python,"-B",app/"test_gui_workflow.py"],env=env,cwd=app)
        run([python,"-B",app/"test_publikacja_i_raporty.py"],env=env,cwd=app)
        run([python,"-B",app/"test_retry_encoding.py"],env=env,cwd=app)
        run([python,"-B",app/"test_autostart.py"],env=env,cwd=app)
        run([python,"-B",app/"diagnostyka"/"diagnostyka.py","test"],env=env,cwd=app)
        print("Testing installer in isolated directory",flush=True)
        run(["powershell.exe","-NoProfile","-ExecutionPolicy","Bypass","-File",stage/"Instaluj.ps1","-TestRoot",Path(tmp)/"install-test"],env=env,cwd=stage)
        assert (Path(tmp)/"install-test"/"Desktop"/"ScalitreCor.lnk").exists()
        # Test upgrade, including a locally added dictionary rule.
        migration=Path(tmp)/"upgrade-test"
        old=migration/"Apps"/"2026.12.25.8e-pre"/"Program"/"baza_regul.json"
        old.parent.mkdir(parents=True)
        import json
        db=json.loads((app/"baza_regul.json").read_bytes())
        db["reguly"].append({"id":"upgrade_test_unique","zle":"prubnytest","dobrze":"probnytest","klasa":"A","tryb":"auto","aktywna":True,"uwaga":"test","legacy":False})
        old.write_text(json.dumps(db,ensure_ascii=False),encoding="utf-8")
        run(["powershell.exe","-NoProfile","-ExecutionPolicy","Bypass","-File",stage/"Instaluj.ps1","-TestRoot",migration],env=env,cwd=stage)
        assert old.read_bytes()==(migration/"Apps"/VERSION/"Program"/"baza_regul.json").read_bytes()
        print("UPGRADE_DICTIONARY_OK",flush=True)
        print("INSTALLER_OK",flush=True)
        assert filehash(app/"korekta"/"autonom.py") == filehash(ROOT/"korekta"/"autonom.py")
        assert filehash(app/"korekta_llm.py") == filehash(ROOT/"korekta_llm.py")
        zpath=Path(tmp)/name
        print("Compressing local package",flush=True)
        with zipfile.ZipFile(zpath,"w",zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for file in sorted(stage.rglob("*")):
                if file.is_file() and "__pycache__" not in file.parts and file.suffix not in (".nbc",".nbi",".pyc"):
                    z.write(file,file.relative_to(stage))
        with zipfile.ZipFile(zpath) as z:
            assert z.testzip() is None
            assert "Instaluj.cmd" in z.namelist()
        tempout=final.with_suffix(".zip.tmp")
        shutil.copy2(zpath,tempout)
        assert filehash(tempout)==filehash(zpath)
        tempout.rename(final)
        final.with_suffix(".zip.sha256").write_text(filehash(final)+"  "+name+"\n",encoding="ascii")
        print("PACKAGE_OK",final,final.stat().st_size,filehash(final),flush=True)
if __name__ == "__main__":
    main()
