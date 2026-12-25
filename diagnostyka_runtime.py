from pathlib import Path
import os,sys
def python_diagnostyki():
    p=Path(sys.executable)
    if p.name.lower()=="pythonw.exe": p=p.with_name("python.exe")
    local=os.environ.get("LOCALAPPDATA")
    if local:
        v=Path(local)/"ScalitreCorAI"/"venv"/"Scripts"/"python.exe"
        if v.is_file(): return str(v)
    return str(p)
