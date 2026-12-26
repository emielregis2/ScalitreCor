"""ScalitreCor: pojedynczy raport w katalogu roboczym, bez modyfikacji EN/PL."""
from pathlib import Path
import argparse,collections,datetime,hashlib,json,os,re,sys,tempfile,time
from concurrent.futures import ProcessPoolExecutor
os.environ.setdefault("NUMBA_NUM_THREADS","1")
if os.environ.get("LOCALAPPDATA"):
    os.environ.setdefault("NUMBA_CACHE_DIR",str(Path(os.environ["LOCALAPPDATA"])/"ScalitreCorAI"/"numba_cache"))
import diagnostyka as D
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import raporty_lokalne as R
REPORT="raport_diagnostyczny.json"
SIGNATURE="ScalitreCor.DIAGNOSTYKA"
def ordinary(p):
    return not p.is_symlink() and not getattr(p,"is_junction",lambda:False)()
def sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def pairs(folder):
    P=[]; missing=[]; org=folder/"org"
    if org.exists() and (not org.is_dir() or not ordinary(org)): raise ValueError("org nie jest zwykłym katalogiem")
    for p in sorted(folder.glob("* pl.txt"),key=lambda x:x.name.casefold()):
        if re.search(r"_all(_\d+)? pl\.txt$",p.name,re.I) or p.name.startswith("DO_PRZETLUMACZENIA"): continue
        if not ordinary(p) or not p.is_file(): missing.append(p.name);continue
        n=p.name[:-7]+".txt";e=next((x for x in (org/n,folder/n) if x.is_file() and ordinary(x)),None)
        if e is None: missing.append(p.name)
        else: P.append((e,p))
    return P,missing
def worker(args):
    e,p=args
    try:
        r=D.diagnozuj_pliki(e,p);ident=r["nazwa"];files=r["pliki"]
        r=D.bez_tresci(r);r["nazwa"]=ident;r["pliki"]=files
        r["pliki"]["en"]["sciezka"]=("org/" if Path(e).parent==Path(p).parent/"org" else "")+Path(e).name
        r["pliki"]["pl"]["sciezka"]=Path(p).name
        failed=any(x["stan"]!="OK" for x in r["detektory"].values())
        r["kwalifikacja_llm"]="WSTRZYMANE" if failed or r["dopasowanie"]["wymaga_uwagi"] else "KANDYDAT_DO_WERYFIKACJI"
        return r
    except Exception as ex:return {"nazwa":Path(p).name,"blad":type(ex).__name__,"kwalifikacja_llm":"WSTRZYMANE"}
def auto_workers():
    n=2
    if os.name=="nt":
        try:
            import ctypes
            class M(ctypes.Structure):
                _fields_=[("length",ctypes.c_ulong),("load",ctypes.c_ulong)]+[(k,ctypes.c_ulonglong) for k in ("total","avail","page","pageavail","virtual","virtualavail","extended")]
            m=M();m.length=ctypes.sizeof(M)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) and m.total>=48*1024**3:n=4
        except Exception:pass
    return max(1,min(n,os.cpu_count() or 1))
def atomic_report(folder,data):
    report_dir=R.org(folder,create=True)
    target=report_dir/REPORT
    if target.exists() or target.is_symlink():
        if not ordinary(target) or not target.is_file():raise ValueError("Raport nie jest zwykłym plikiem")
        try:old=json.loads(target.read_text(encoding="utf-8"))
        except (OSError,ValueError):raise ValueError("Nieznany raport; nie nadpisuję")
        if old.get("program")!=SIGNATURE:raise ValueError("Raport nie należy do ScalitreCor; nie nadpisuję")
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",newline="\n",dir=report_dir,prefix=".raport_diagnostyczny_",suffix=".tmp",delete=False) as f:
            tmp=Path(f.name);json.dump(data,f,ensure_ascii=False,indent=1);f.write("\n");f.flush();os.fsync(f.fileno())
        os.replace(tmp,target)
    finally:
        if tmp is not None and tmp.exists():tmp.unlink()
    legacy=folder/REPORT
    if R.known(legacy,SIGNATURE):
        try:legacy.unlink()
        except OSError:pass
    return target
def run(folder,processes=None):
    folder=Path(folder).resolve(strict=True)
    if not folder.is_dir():raise ValueError("Wskaż katalog")
    P,missing=pairs(folder)
    if not P:raise ValueError("Brak par EN–PL")
    initial={str(f):sha(f) for pair in P for f in pair};start=time.perf_counter();rows=[];n=processes or auto_workers()
    if not 1<=n<=4:raise ValueError("Liczba procesów: 1–4")
    args=[(str(e),str(p)) for e,p in P]
    def collect(it):
        for i,r in enumerate(it,1):
            rows.append(r);q=r.get("podsumowanie",{})
            print(f"DIAGNOSTYKA {i}/{len(P)}: {q.get('wynikow',0)} zgłoszeń, {q.get('zadan_llm',0)} zadań",flush=True)
    if n>1 and len(P)>1:
        with ProcessPoolExecutor(max_workers=n) as ex:collect(ex.map(worker,args))
    else:collect(map(worker,args))
    if any(not Path(f).is_file() or sha(Path(f))!=h for f,h in initial.items()):raise RuntimeError("Wejście zmieniło się; nie zapisuję raportu")
    good=[r for r in rows if "podsumowanie" in r];counts=collections.Counter();types=collections.Counter()
    for r in good:counts.update(r["podsumowanie"]["status"]);types.update(r["podsumowanie"]["typy"])
    words=sum(r["podsumowanie"]["slow_pl"] for r in good);tasks=sum(r["podsumowanie"]["slow_w_zadaniach"] for r in good)
    passed=[r for r in good if r["kwalifikacja_llm"]=="KANDYDAT_DO_WERYFIKACJI"]
    errors=len(rows)-len(good)+sum(any(x["stan"]!="OK" for x in r["detektory"].values()) for r in good)
    result={"program":SIGNATURE,"format":"1.0","utworzono":datetime.datetime.now().astimezone().isoformat(timespec="seconds"),"sekund":round(time.perf_counter()-start,2),"zawiera_tresc":False,"stan":"NIEPELNY" if errors or missing else "DIAGNOSTYKA_ZAKONCZONA","uwaga":"Zgłoszenia są hipotezami. Nie ma automatycznej korekty CORE.","procesy":n,"podsumowanie":{"dokumentow":len(rows),"bez_oryginalu":len(missing),"bledy_techniczne":errors,"wymaga_uwagi":len(rows)-len(passed),"slow_pl":words,"slow_w_zadaniach":tasks,"udzial_slow_w_zadaniach":round(tasks/max(1,words),4),"slow_w_kandydatach_do_weryfikacji":sum(r["podsumowanie"]["slow_w_zadaniach"] for r in passed),"status":dict(counts),"typy":dict(types)},"brakujace_pary":missing,"dokumenty":rows}
    out=atomic_report(folder,result)
    print(f"DIAGNOSTYKA: {len(rows)} dokumentów | zgłoszenia: {sum(counts.values())} | do analizy: {tasks/max(1,words)*100:.2f}% słów | wstrzymane dokumenty: {len(rows)-len(passed)}")
    if errors or missing:print(f"UWAGA: diagnostyka niepełna: błędy techniczne {errors}, brakujące pary {len(missing)}")
    print("DIAGNOSTYKA: raport "+str(out))
    return 2 if errors or missing else 0
def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("katalog");a.add_argument("--procesy",type=int)
    x=a.parse_args()
    try:return run(x.katalog,x.procesy)
    except (OSError,ValueError,RuntimeError) as e:
        print("UWAGA: diagnostyka nie powstała: "+str(e));return 2
if __name__=="__main__":sys.exit(main())
