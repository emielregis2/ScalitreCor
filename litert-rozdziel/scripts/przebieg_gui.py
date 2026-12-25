"""Orkiestracja naprawy DeepL dla interfejsu GUI. Bez sieci i bez LLM."""
import argparse
import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
import napraw_serie as ns
import rozdziel as rz

def archive(d):
    pack = d / ns.PACK
    if not pack.is_dir() or pack.is_symlink() or getattr(pack, "is_junction", lambda:False)():
        raise ValueError("Pakiet nie jest zwykłym katalogiem.")
    dest = d / ("_naprawa_deepl_archiwum_" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    pack.rename(dest)
    print("Zachowano poprzedni pakiet: " + str(dest))
    return dest

def valid_pack(d, spis, chosen):
    pack = d / ns.PACK
    if pack.is_symlink() or getattr(pack, "is_junction", lambda:False)():
        raise ValueError("Pakiet jest dowiązaniem.")
    try:
        m = json.loads(ns.read_local(pack / ns.MANIFEST).decode("utf-8"))
        if m["spis"] != spis.name or m["spis_sha256"] != ns.digest(ns.read_local(spis)):
            return False
        if len(m["files"]) != len(chosen) or {r["name"] for r in m["files"]} != {n for n,_ in chosen}:
            return False
        for row in m["files"]:
            n = ns.safe_name(row["name"])
            pl = ns.safe_name(row["translation"])
            if pl != n[:-4] + " pl.txt" or dict(chosen)[n] != row["markers"]:
                return False
            if ns.digest(ns.read_local(d/n)) != row["source_sha256"] or ns.digest(ns.read_local(pack/n)) != row["source_sha256"]:
                return False
            old = d/pl
            if (ns.digest(ns.read_local(old)) if old.exists() else None) != row["old_sha256"]:
                return False
        return True
    except (OSError,ValueError,TypeError,KeyError):
        return False

def ensure(d):
    spis = ns.one_spis(d)
    chosen = ns.collect(d, spis)
    if not chosen:
        print("NAPRAWA: nie wykryto serii do ponownego tłumaczenia.")
        return False
    if (d/ns.PACK).exists():
        if valid_pack(d, spis, chosen):
            print("PAKIET NAPRAWCZY: " + str(len(chosen)) + " serii (istniejący aktualny pakiet).")
            for n,_ in chosen:
                print("  " + n)
        else:
            archive(d)
            ns.prepare(d)
    else:
        ns.prepare(d)
    print("NAPRAWA: pakiet gotowy. Otwórz pakiet, przetłumacz wskazane pliki w DeepL, następnie wybierz „Wczytaj poprawione…”.")
    return True

def split(d, keep=True, overwrite=True, tolerancja=0.0):
    args = [sys.executable, "-u", str(Path(__file__).with_name("rozdziel.py")), str(d)]
    if keep:
        args.append("--zachowaj-techniczne")
    if not overwrite:
        args.append("--nie-nadpisuj")
    args += ["--tolerancja", str(tolerancja)]
    rc = subprocess.run(args).returncode
    if rc == 0:
        if (d/ns.PACK).is_dir():
            try:
                archive(d)
            except (OSError,ValueError) as exc:
                print("UWAGA: pozostawiono stary pakiet naprawczy: "+str(exc))
        print("RAPORT: rozdzielanie zakończone. Nie wykryto błędów blokujących.")
    elif rc == 2 and tolerancja:
        print("NAPRAWA: przekroczono próg lub wykryto błąd blokujący. Pliki techniczne pozostają; pakiet przygotujesz na żądanie.")
    elif rc == 2:
        try:
            spis = ns.one_spis(d)
            state = json.loads(ns.read_local(d/rz.KONTROLA_STAN).decode("utf-8"))
            if state.get("stan") == "blocked" and state.get("sha256_spisu") == ns.digest(ns.read_local(spis)):
                ensure(d)
            else:
                print("NAPRAWA: brak potwierdzonego stanu błędu do automatycznego eksportu.")
        except (OSError,ValueError,TypeError,KeyError) as exc:
            print("UWAGA: automatyczne przygotowanie pakietu nie powiodło się: " + str(exc))
    return rc

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("katalog")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--rozdziel", action="store_true")
    g.add_argument("--przygotuj", action="store_true")
    g.add_argument("--wczytaj", action="store_true")
    parser.add_argument("--zachowaj-techniczne",action="store_true")
    parser.add_argument("--nie-nadpisuj",action="store_true")
    parser.add_argument("--tolerancja", type=float, default=0.0)
    parser.add_argument("--pliki",nargs="+",type=Path)
    a = parser.parse_args()
    try:
        d=Path(a.katalog).resolve(strict=True)
        if a.przygotuj:
            ensure(d)
            return 0
        if a.wczytaj:
            if a.nie_nadpisuj:
                raise ValueError("Włącz nadpisywanie tłumaczeń, aby ponowić rozdzielanie.")
            if not (d/ns.PACK/ns.MANIFEST).is_file():
                raise ValueError("Brak pakietu naprawczego. Najpierw uruchom ROZDZIEL.")
            ns.apply(d, a.pliki)
            archive(d)
            print("NAPRAWA: import poprawny; automatycznie ponawiam ROZDZIEL i kontrolę.")
        return split(d,a.zachowaj_techniczne,not a.nie_nadpisuj,a.tolerancja)
    except (OSError,ValueError,KeyError,TypeError,ns.zipfile.BadZipFile) as exc:
        print("BŁĄD:", exc)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
