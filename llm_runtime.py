"""Non-blocking caller-friendly checks; no LLM inference or model downloads."""
from pathlib import Path
import json
import os
import shutil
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
    except Exception:return False,("LLM nieaktywny: ScalitreCor uruchomi lokalne LM Studio podczas korekty." if find_cli() else "LM Studio niedost\u0119pne: korekta Python.")
    if model not in models:return False,"Wybrany model zostanie sprawdzony i uruchomiony podczas korekty."
    if not check_runtime(interpreter):
        return False,"LLM niedostępny: brak Python/Morfeusz2. Uruchom Instaluj_Diagnostyke.cmd."
    return True,"LLM dostępny: lokalne API, model i zależności."



def find_cli():
    home=Path.home()/".lmstudio"/"bin"
    for p in (home/"lms.exe",home/"lms"):
        if p.is_file():return str(p)
    return shutil.which("lms.exe") or shutil.which("lms")

def find_app():
    local=os.environ.get("LOCALAPPDATA")
    if not local:return None
    for p in (Path(local)/"Programs"/"LM Studio"/"LM Studio.exe",Path(local)/"LM Studio"/"LM Studio.exe"):
        if p.is_file():return str(p)
    return None

def cli_call(cli,args,timeout=20):
    p=subprocess.run([cli,*args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                     encoding="utf-8",errors="replace",timeout=timeout,
                     creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if p.returncode:raise RuntimeError("LM Studio CLI exit "+str(p.returncode))
    return p.stdout

def available_api():
    try:return local_models()
    except Exception:return None

def ensure_model(model,log=print):
    """Only invoked after Python has identified residual work. No downloads or inference."""
    if not model:return False,"Brak identyfikatora modelu."
    api=available_api()
    cli=find_cli()
    if not cli and api is None:
        app=find_app()
        if app:
            log("LM Studio: uruchamianie zainstalowanej aplikacji.")
            try:
                subprocess.Popen([app],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                for _ in range(10):
                    time.sleep(2)
                    cli=find_cli()
                    if cli:break
            except OSError:pass
    if not cli:
        return bool(api is not None and model in api),"Brak lokalnego CLI LM Studio." if api is None or model not in api else "Lokalny model dostepny."
    try:
        try:
            local=json.loads(cli_call(cli,["ls","--llm","--json"]))
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired):
            app=find_app()
            if not app:raise
            log("LM Studio: uruchamianie aplikacji lokalnej.")
            subprocess.Popen([app],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            # Allow the desktop service to initialize before another CLI query.
            local=None
            for _ in range(10):
                time.sleep(2)
                try:local=json.loads(cli_call(cli,["ls","--llm","--json"],timeout=8));break
                except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired):continue
            if local is None:raise RuntimeError("LM Studio nie odpowiada.")
        matches=[r for r in local if isinstance(r,dict) and r.get("modelKey")==model and r.get("type","llm")=="llm"]
        loaded=json.loads(cli_call(cli,["ps","--json"]))
        active=any(isinstance(r,dict) and model in (r.get("identifier"),r.get("modelKey"),r.get("id")) for r in loaded)
        if not active and len(matches)!=1:
            return False,"Wybrany model nie jest jednoznacznie dostepny lokalnie; nie pobieram modeli."
        if api is None:
            log("LM Studio: uruchamianie serwera lokalnego na 127.0.0.1:1234.")
            cli_call(cli,["server","start","--port","1234","--bind","127.0.0.1"],timeout=45)
        if not active:
            log("LM Studio: ladowanie lokalnego modelu "+model+"...")
            cli_call(cli,["load",model,"--identifier",model,"--yes"],timeout=240)
        for _ in range(15):
            api=available_api()
            if api is not None and model in api:
                log("LM Studio: model gotowy do korekty.")
                return True,"Lokalny model gotowy."
            time.sleep(1)
        return False,"Serwer nie udostepnia wybranego modelu."
    except (OSError,ValueError,TypeError,RuntimeError,subprocess.TimeoutExpired) as exc:
        # Keep the error concise; never expose command output or document material.
        return False,"Automatyczny start LM Studio nieudany ("+type(exc).__name__+")."
