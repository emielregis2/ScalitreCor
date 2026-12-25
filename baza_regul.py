"""Trwała lokalna baza reguł. JSON jest jedynym aktywnym źródłem; TXT zachowano jako archiwum."""
from pathlib import Path
import json,re,uuid,datetime,os,tempfile,hashlib,copy
ROOT=Path(__file__).resolve().parent
DB=ROOT/"baza_regul.json"
CLASSES={"A":"Bezwarunkowa","B":"Kontekstowa","C":"Rodzaj","D":"Aspekt","E":"Styl użytkownika","F":"Do weryfikacji"}
MODES={"auto":"Automatyczna zamiana","context":"Diagnostyka – kontekst"}
def now():return datetime.datetime.now().astimezone().isoformat(timespec="seconds")
def txt_pairs(path):
    out=[]
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        t=line.split("#",1)[0].strip()
        if "=>" in t:
            a,b=(x.strip() for x in t.split("=>",1))
            if a and b:out.append((a,b))
    return out
def load(path=DB):
    p=Path(path);raw=p.read_bytes();j=json.loads(raw)
    if j.get("format")!=1 or not isinstance(j.get("reguly"),list) or not isinstance(j.get("historia"),list):raise ValueError("Niepoprawna baza reguł")
    if len({r["id"] for r in j["reguly"]})!=len(j["reguly"]):raise ValueError("Powtórzone identyfikatory")
    for r in j["reguly"]:validate(r)
    return j,hashlib.sha256(raw).hexdigest()
def validate(r):
    for k in ("zle","dobrze"):
        a=r[k]
        if not isinstance(a,str) or not a.strip() or any(x in a for x in ("\n","\r","=>","#")):raise ValueError("Forma musi być niepusta, jednoliniowa, bez => ani #")
    if r["zle"].casefold()==r["dobrze"].casefold():raise ValueError("Formy są identyczne")
    if r["klasa"] not in CLASSES or r["tryb"] not in MODES or type(r["aktywna"]) is not bool:raise ValueError("Nieprawidłowa klasa, tryb lub status")
    if not isinstance(r.get("uwaga",""),str):raise ValueError("Nieprawidłowa uwaga")
def active_pairs(path=DB):
    j,_=load(path)
    return [(r["zle"],r["dobrze"]) for r in j["reguly"] if r["aktywna"] and r["tryb"]=="auto"]
def contextual(path=DB):
    j,_=load(path);return [r for r in j["reguly"] if r["aktywna"] and r["tryb"]=="context"]
def warnings(rows,r):
    a=r["zle"].casefold();b=r["dobrze"].casefold()
    out=[]
    for x in rows:
        if x["id"]==r["id"]:continue
        if x["zle"].casefold()==a:raise ValueError("Reguła z taką formą błędną już istnieje")
        if x["aktywna"] and (x["zle"].casefold()==b or x["dobrze"].casefold()==a):out.append("Możliwy łańcuch zamian: "+x["zle"]+" → "+x["dobrze"])
    return out
def commit(path,expected,r):
    path=Path(path);j,h=load(path)
    if h!=expected:raise ValueError("Baza zmieniła się od otwarcia. Odśwież i spróbuj ponownie.")
    validate(r);warnings(j["reguly"],r)
    idx=next((i for i,x in enumerate(j["reguly"]) if x["id"]==r["id"]),None)
    before=copy.deepcopy(j["reguly"][idx]) if idx is not None else None
    if before==r:return h
    if idx is None:j["reguly"].append(copy.deepcopy(r))
    else:j["reguly"][idx]=copy.deepcopy(r)
    j["historia"].append({"data":now(),"operacja":"dodano" if before is None else "zmieniono","id":r["id"],"przed":before,"po":r})
    return _write(path,expected,j)

def _write(path,expected,j):
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,prefix=".baza_regul_",suffix=".tmp",delete=False) as f:
            tmp=Path(f.name);json.dump(j,f,ensure_ascii=False,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
        if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:raise ValueError("Baza zmieniła się podczas zapisu")
        os.replace(tmp,path)
    finally:
        if tmp is not None and tmp.exists():tmp.unlink()
    return load(path)[1]
def new_rule():
    return {"id":uuid.uuid4().hex,"zle":"","dobrze":"","klasa":"F","tryb":"context","aktywna":True,"uwaga":"","legacy":False}
def pattern(s):return re.compile(r"(?<![^\W\d_])"+re.escape(s)+r"(?![^\W\d_])",re.I)
def preview(r,text):
    count=0
    def sub(m):
        nonlocal count
        count+=1;s=m.group();d=r["dobrze"]
        if len(s)>1 and s.isupper():return d.upper()
        if s[0].isupper():return d[0].upper()+d[1:]
        return d
    return pattern(r["zle"]).sub(sub,text),count


def import_preview(source, rows):
    """Import known dictionary formats without overwriting existing rules."""
    source=Path(source)
    raw=[]
    if source.suffix.lower()==".json":
        incoming,_=load(source)
        raw=[(x["zle"],x["dobrze"],x.get("uwaga","")) for x in incoming["reguly"]]
    else:
        for i,line in enumerate(source.read_text(encoding="utf-8-sig").splitlines(),1):
            t=line.split("#",1)[0].strip()
            if not t:continue
            if t.count("=>")!=1:
                raise ValueError(f"Wiersz {i}: oczekiwano formatu b\u0142\u0119dna => poprawna")
            a,b=(x.strip() for x in t.split("=>",1))
            raw.append((a,b,f"Import: {source.name}"))
    seen={x["zle"].casefold():x["dobrze"].casefold() for x in rows}
    added=[];duplicates=0;conflicts=[]
    for a,b,note in raw:
        r=new_rule();r.update(zle=a,dobrze=b,uwaga=note)
        validate(r)
        k=a.casefold();v=b.casefold()
        if k in seen:
            if seen[k]==v:duplicates+=1
            else:conflicts.append(a)
            continue
        seen[k]=v;added.append(r)
    return added,duplicates,conflicts

def commit_import(path, expected, rows):
    path=Path(path);j,h=load(path)
    if h!=expected:raise ValueError("Baza zmieni\u0142a si\u0119 od otwarcia. Od\u015bwie\u017c i spr\u00f3buj ponownie.")
    for r in rows:
        validate(r)
        if r["tryb"]!="context":raise ValueError("Import wymaga weryfikacji kontekstowej")
        warnings(j["reguly"],r)
        j["reguly"].append(copy.deepcopy(r))
        j["historia"].append({"data":now(),"operacja":"import","id":r["id"],"przed":None,"po":r})
    return _write(path,expected,j) if rows else h
