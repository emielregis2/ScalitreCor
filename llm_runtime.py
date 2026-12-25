"""Non-blocking caller-friendly checks; no LLM inference or model downloads."""
from pathlib import Path
import json
import subprocess
import time
import urllib.request

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise RuntimeError("Redirect blocked")

def local_models():
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open("http://127.0.0.1:1234/v1/models",timeout=3) as response:
        return {x["id"] for x in json.load(response).get("data",[]) if isinstance(x.get("id"),str)}

_runtime_cache={}

def runtime_ready(interpreter):
    key=str(interpreter)
    cached=_runtime_cache.get(key)
    if cached and time.monotonic()-cached[0]<30:return cached[1]
    try:
        p=subprocess.run([str(interpreter),"-B","-c","import morfeusz2"],timeout=8,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        ready=p.returncode==0
    except (OSError,subprocess.TimeoutExpired):
        ready=False
    _runtime_cache[key]=(time.monotonic(),ready)
    return ready

def probe(model,interpreter,root,get_models=local_models,check_runtime=runtime_ready):
    if not model:return False,"Wpisz identyfikator modelu LM Studio."
    root=Path(root)
    if not all((root/f).is_file() for f in ("korekta_llm.py","korekta/autonom.py","korekta/bramka.py","korekta/szybka.py","korekta/deterministyczna.py")):
        return False,"Korekta niedostępna: brak modułu korekty."
    try: models=get_models()
    except Exception:return False,"LLM niedostępny: uruchom lokalny serwer LM Studio (port 1234)."
    if model not in models:return False,"LLM niedostępny: wybrany model nie jest dostępny w LM Studio."
    if not check_runtime(interpreter):
        return False,"LLM niedostępny: brak Python/Morfeusz2. Uruchom Instaluj_Diagnostyke.cmd."
    return True,"LLM dostępny: lokalne API, model i zależności."

