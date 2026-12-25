"""Prepare just the DeepL batches implicated by the latest failed run.
No LLM or network. Import validates all batch markers before changing anything.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import zipfile
import rozdziel as rz

PACK = "_naprawa_deepl"
MANIFEST = "manifest.json"
MAX_TRANSLATION = 10_000_000

def digest(data):
    return hashlib.sha256(data).hexdigest()

def one_spis(d):
    p = d / (d.name + "_spis_scalenia.txt")
    if p.is_file():
        return p
    files = list(d.glob("*_spis_scalenia.txt"))
    if len(files) != 1:
        raise ValueError("Potrzebny jest jeden aktywny spis w katalogu glownym.")
    return files[0]

def safe_name(n):
    if not isinstance(n, str) or Path(n).name != n or "/" in n or "\\" in n or ":" in n or not n.lower().endswith(".txt"):
        raise ValueError("Niedozwolona nazwa pliku w spisie lub manifeście.")
    return n

def read_local(p):
    if not p.is_file() or p.is_symlink() or getattr(p,"is_junction",lambda:False)():
        raise ValueError(f"Brak zwyklego pliku: {p.name}")
    return p.read_bytes()

def ids_and_content(data):
    ids, content = [], []
    for line in data.decode("utf-8-sig").splitlines():
        m = rz.MARK.fullmatch(line)
        if m:
            if ids and not content[-1]:
                raise ValueError("Pusta sekcja znacznika.")
            ids.append(int(m.group(1)))
            content.append(False)
        elif ids and line.strip():
            content[-1] = True
        elif not ids and line.strip():
            raise ValueError("Tekst przed pierwszym znacznikiem.")
    if not ids or not all(content):
        raise ValueError("Brak znacznikow lub pusta sekcja.")
    return ids

def collect(d, spis):
    pliki,nazwy,w_pliku,podzielone = rz.parsuj_spis(str(spis))
    original,results,_ = rz.oczekiwane_pliki(nazwy,pliki,podzielone)
    wd=d/rz.STAGING
    if not (wd.is_dir() and any((wd/w).is_file() for w in results)):
        wd=d
    problems=[]
    st=d/rz.KONTROLA_STAN
    if st.is_file():
        x=json.loads(read_local(st).decode("utf-8"))
        if x.get("sha256_spisu") != digest(read_local(spis)):
            raise ValueError("Stan kontroli nie odpowiada spisowi; najpierw ROZDZIEL.")
        problems += x.get("problemy", [])+x.get("weryfikacja", [])
    else:
        ctx=d/(d.name+"_przebieg_rozdziel.json")
        if ctx.is_file():
            problems += json.loads(read_local(ctx).decode("utf-8")).get("uwagi", [])
    # Read-only verification catches remaining errors in old runs, too.
    problems += rz.zweryfikuj_wyniki(str(d),str(d/"org"),original,results,wd=str(wd))
    # Legacy run, possibly with missing report: unjoined planned lines remain in results.
    for o,w in zip(original,results):
        if o in rz.PLAN_DZIEL and (wd/w).is_file() and (d/o).is_file():
            en=sum(bool(l.strip()) for l in rz.czytaj(str(d/o)).splitlines())
            pl=sum(bool(l.strip()) for l in rz.czytaj(str(wd/w)).splitlines())
            if pl>en:
                problems.append(w+": niepotwierdzona rekonstrukcja linii")
    hits={o for o,w in zip(original,results) if any(w in msg for msg in problems)}
    batches={p for p,nums in w_pliku.items() if any(nazwy.get(n) in hits for n in nums)}
    for o,parts in podzielone:
        if o in hits:
            batches.update(parts)
    # Some errors identify the merged series rather than the result document.
    for n in list(pliki)+[c for _,parts in podzielone for c in parts]:
        if any(n[:-4]+" pl.txt" in msg for msg in problems):
            batches.add(n)
    if problems and not batches:
        raise ValueError("Nie udalo sie przypisac problemow do serii. Sprawdz raport.")
    return [(safe_name(p),w_pliku.get(p)) for p in list(pliki)+[c for _,parts in podzielone for c in parts] if p in batches]

def prepare(d):
    spis=one_spis(d)
    folder=d/PACK
    if folder.exists():
        raise ValueError("Pakiet juz istnieje. Wczytaj jego tlumaczenia lub przenies caly pakiet do archiwum przed nowym eksportem.")
    chosen=collect(d,spis)
    if not chosen:
        print("Brak rozpoznanych wadliwych serii do ponownego tlumaczenia.")
        return 0
    data=[]
    for n,expected in chosen:
        # Legacy standalone parts do not have numbered markers; do not import blindly.
        if expected is None:
            raise ValueError("Samodzielne starsze czesci wymagaja recznej kontroli; pakiet nie zostal zapisany.")
        raw=read_local(d/n)
        if ids_and_content(raw)!=expected:
            raise ValueError("Znaczniki zrodla nie zgadzaja sie ze spisem: "+n)
        pl=n[:-4]+" pl.txt"
        before=d/pl
        data.append((n,raw,{"name":n,"translation":pl,"source_sha256":digest(raw),
                           "old_sha256":digest(read_local(before)) if before.exists() else None,
                           "markers":expected}))
    temp=Path(tempfile.mkdtemp(prefix=".triplex_pack_",dir=d))
    try:
        for n,raw,_ in data:
            (temp/n).write_bytes(raw)
        (temp/MANIFEST).write_text(json.dumps({"spis":spis.name,"spis_sha256":digest(read_local(spis)),
                   "files":[x[2] for x in data]},ensure_ascii=False,indent=2),encoding="utf-8")
        os.rename(temp,folder)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    print(f"PAKIET NAPRAWCZY: {len(data)} serii do ponownego tlumaczenia w DeepL.")
    for n,_,_ in data:
        print("  "+n)
    print("Katalog: "+str(folder))
    print("Przetlumacz TYLKO wymienione pliki TXT, zapisz w tym samym katalogu z sufiksem ' pl.txt' lub w ZIP; potem w GUI wybierz Wczytaj poprawione; w trybie konsolowym po imporcie uruchom pelne rozdzielanie.")
    return 0

def translation_bytes(folder, name, inputs=None):
    choices=[]
    direct=folder/name
    if inputs is None and direct.exists():
        if direct.stat().st_size>MAX_TRANSLATION:
            raise ValueError("Za duzy plik: "+name)
        choices.append(read_local(direct))
    if inputs is not None:
        for path in inputs:
            if path.name == name:
                if path.stat().st_size>MAX_TRANSLATION:
                    raise ValueError("Za duzy plik: "+name)
                choices.append(read_local(path))
    for z in (folder.glob("*.zip") if inputs is None else [p for p in inputs if p.suffix.lower()==".zip"]):
        if not z.is_file() or z.is_symlink():
            raise ValueError("Niepoprawny plik ZIP: "+str(z))
        with zipfile.ZipFile(z) as ar:
            for info in ar.infolist():
                if not info.is_dir() and Path(info.filename.replace("\\","/")).name==name:
                    if info.file_size>MAX_TRANSLATION:
                        raise ValueError("Za duzy plik w ZIP: "+name)
                    choices.append(ar.read(info))
    if not choices:
        raise ValueError("Brak tlumaczenia "+name)
    if len({digest(x) for x in choices})!=1:
        raise ValueError("Rozne wersje tlumaczenia "+name)
    return choices[0]

def apply(d, inputs=None):
    folder=d/PACK
    if folder.is_symlink() or getattr(folder,"is_junction",lambda:False)():
        raise ValueError("Pakiet jest dowiazaniem.")
    m=json.loads(read_local(folder/MANIFEST).decode("utf-8"))
    spis=one_spis(d)
    if digest(read_local(spis))!=m["spis_sha256"] or spis.name!=m["spis"]:
        raise ValueError("Zmieniono spis po przygotowaniu pakietu; nie wczytuje.")
    pliki,nazwy,w_pliku,podzielone=rz.parsuj_spis(str(spis))
    rows=m["files"]
    if not rows or len({x["name"] for x in rows})!=len(rows):
        raise ValueError("Pusty lub powtorzony wpis manifestu.")
    planned=[]
    for row in rows:
        n,pl=safe_name(row["name"]),safe_name(row["translation"])
        if pl!=n[:-4]+" pl.txt" or n not in w_pliku or w_pliku[n]!=row["markers"]:
            raise ValueError("Niezgodny manifest.")
        raw=read_local(d/n)
        if digest(raw)!=row["source_sha256"] or ids_and_content(raw)!=row["markers"]:
            raise ValueError("Zmieniono zrodlo: "+n)
        dest=d/pl
        old=read_local(dest) if dest.exists() else None
        if (digest(old) if old is not None else None)!=row["old_sha256"]:
            raise ValueError("Zmieniono dotychczasowe tlumaczenie po eksporcie: "+pl)
        new=translation_bytes(folder,pl,inputs)
        if ids_and_content(new)!=row["markers"]:
            raise ValueError("Niepoprawna kolejnosc lub braki znacznikow: "+pl)
        planned.append((dest,old,new))
    backup=Path(tempfile.mkdtemp(prefix="_poprzednie_",dir=folder))
    for dest, old, new in planned:
        if old is not None:
            (backup/dest.name).write_bytes(old)
    changed=[]
    try:
        for dest,old,new in planned:
            fd,temp=tempfile.mkstemp(prefix=".triplex_import_",dir=d)
            try:
                with os.fdopen(fd,"wb") as fh:
                    fh.write(new); fh.flush(); os.fsync(fh.fileno())
                os.replace(temp,dest)
                changed.append((dest,old))
            finally:
                if os.path.exists(temp):
                    os.unlink(temp)
    except OSError:
        for dest,old in changed:
            if old is None:
                dest.unlink(missing_ok=True)
            else:
                shutil.copyfile(backup/dest.name,dest)
        raise
    print(f"Wczytano {len(planned)} serii po kontroli wszystkich znacznikow. Kopia poprzednich: {backup}")
    print("Pelne rozdzielanie zweryfikuje tresc i strukture; w GUI zostanie uruchomione automatycznie.")
    return 0

def main():
    a=argparse.ArgumentParser()
    a.add_argument("katalog")
    g=a.add_mutually_exclusive_group(required=True)
    g.add_argument("--przygotuj",action="store_true")
    g.add_argument("--wczytaj",action="store_true")
    x=a.parse_args()
    try:
        d=Path(x.katalog).resolve(strict=True)
        return prepare(d) if x.przygotuj else apply(d)
    except (OSError,ValueError,KeyError,TypeError,zipfile.BadZipFile) as exc:
        print("BLAD:",exc)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
