#!/usr/bin/env python3
"""DIAGNOSTYKA: wspólny raport błędów przekładu EN→PL. Bez LLM, lokalnie, tylko odczyt plików wejściowych.

  python diagnostyka.py para ORYGINAL.txt "TLUMACZENIE pl.txt" --wyjscie KATALOG_RAPORTOW [--pamiec CHARACTER_MEMORY.json]
  python diagnostyka.py katalog KATALOG --wyjscie KATALOG_RAPORTOW [--procesy 4]
  python diagnostyka.py test

Opcje: --detektory fleksja,narrator   --bez-tresci (raport bez fragmentów tekstu)
Wywołanie z ROZDZIEL:
  from diagnostyka import diagnozuj_pliki
  raport = diagnozuj_pliki(sciezka_en, sciezka_pl)      # słownik zgodny z SCHEMAT_RAPORTU.json
Raport trafia zawsze poza katalog wejściowy. Wymaga: pip install morfeusz2.
"""
import argparse, copy, datetime, hashlib, json, os, re, sys, time, traceback
from collections import Counter, OrderedDict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rdzen
import d_angielski, d_pominiecia, d_narrator, d_liczby_nazwy, d_fleksja, d_dialogi, d_petle, d_reguly

WERSJA = "1.0"
DETEKTORY = OrderedDict((m.NAZWA, m) for m in (d_angielski, d_pominiecia, d_narrator, d_liczby_nazwy, d_fleksja, d_dialogi, d_petle, d_reguly))
DO_LLM = ("POPRAWKA_LLM", "UZUPELNIENIE_LLM", "USTAL_NARRATORA", "PONOWNE_TLUMACZENIE_AKAPITU")


def diagnozuj(en, pl, nazwa="", pamiec=None, detektory=None, zrodla=None):
    """Zwraca raport jednego dokumentu. Awaria jednego detektora nie przerywa pozostałych i jest widoczna w raporcie."""
    d = rdzen.Dokument(en, pl, nazwa, pamiec)
    stan = {}
    for n in detektory or DETEKTORY:
        przed, t0 = len(d.wyniki), time.perf_counter()
        try:
            DETEKTORY[n].wykryj(d)
            stan[n] = {"stan": "OK", "wynikow": len(d.wyniki) - przed, "sekund": round(time.perf_counter() - t0, 3), "blad": None}
        except Exception as e:
            del d.wyniki[przed:]
            stan[n] = {"stan": "NIEDOSTEPNY" if isinstance(e, rdzen.BrakMorfeusza) else "BLAD", "wynikow": 0, "sekund": round(time.perf_counter() - t0, 3),
                       "blad": "%s: %s (%s)" % (type(e).__name__, e, traceback.extract_tb(e.__traceback__)[-1].name)}
    W = sorted({w["id"]: w for w in d.wyniki}.values(), key=lambda w: (w["pl"]["linia"] if w["pl"] else w["en"][0]["linia"] if w["en"] else 0, w["pl"]["od"] if w["pl"] else 0, w["detektor"], w["id"]))
    slow = sum(len(rdzen.SLOWO.findall(x[1])) for x in d.pl)
    zad = zadania(d, W)
    slow_zad = sum(z["slow_pl"] for z in zad)
    return {"format": rdzen.WERSJA_FORMATU, "program": "diagnostyka " + WERSJA, "nazwa": nazwa, "pliki": zrodla or {}, "zawiera_tresc": True,
            "dopasowanie": {"linii_en": len(d.en), "linii_pl": len(d.pl), "pewne_pary": d.jakosc, "wymaga_uwagi": d.jakosc < 0.6 or not d.pl or not d.en},
            "detektory": stan,
            "podsumowanie": {"slow_pl": slow, "wynikow": len(W), "status": dict(Counter(w["status"] for w in W)), "sila": dict(Counter(w["sila"] for w in W if w["sila"])),
                             "typy": dict(Counter(w["detektor"] + "." + w["typ"] for w in W)), "zadan_llm": len(zad), "slow_w_zadaniach": slow_zad, "udzial_slow_w_zadaniach": round(slow_zad / max(1, slow), 4)},
            "wyniki": W, "zadania_llm": zad}


def zadania(d, W, kontekst=2):
    """Grupuje wyniki wg linii PL. Podejrzenia o niskiej sile nie tworzą zadań."""
    g = OrderedDict()
    for w in W:
        if w["dzialanie"] not in DO_LLM or w["sila"] == "niska":
            continue
        k = w["pl"]["linia"] if w["pl"] else -w["en"][0]["linia"]
        g.setdefault(k, []).append(w)
    nr = {x[0]: i for i, x in enumerate(d.pl)}
    z = []
    for k, ws in g.items():
        if k > 0:
            j = nr[k]
            en = d.en_linii(j)
            po = [d.pl[i][0] for i in range(max(0, j - kontekst), min(len(d.pl), j + kontekst + 1)) if i != j]
            slow = len(rdzen.SLOWO.findall(d.pl[j][1]))
        else:
            en, slow = [i for i, x in enumerate(d.en) if x[0] == -k], 0
            pop = ws[0]["dowody"].get("poprzednia_linia_pl")
            po = [pop] if pop else []
        z.append({"linia_pl": k if k > 0 else None, "linie_en": [d.en[i][0] for i in en], "kontekst_linie_pl": po, "slow_pl": slow, "zawiera_potwierdzony": any(w["status"] == "POTWIERDZONY" for w in ws),
                  "dzialania": sorted({w["dzialanie"] for w in ws}), "wyniki": [w["id"] for w in ws]})
    return z


def diagnozuj_pliki(en, pl, pamiec=None, detektory=None):
    te, ke, se = rdzen.czytaj(en)
    tp, kp, sp = rdzen.czytaj(pl)
    pam = json.loads(Path(pamiec).read_text(encoding="utf-8")) if isinstance(pamiec, (str, Path)) else pamiec
    return diagnozuj(te, tp, os.path.basename(str(pl)), pam, detektory, {"en": {"nazwa": os.path.basename(str(en)), "sha256": se, "kodowanie": ke}, "pl": {"nazwa": os.path.basename(str(pl)), "sha256": sp, "kodowanie": kp}})


def bez_tresci(r):
    """Kopia raportu bez fragmentów dokumentu. Zostają typy, linie, pozycje i liczby."""
    r = copy.deepcopy(r)
    r["zawiera_tresc"] = False
    r["nazwa"] = hashlib.sha256(r["nazwa"].encode()).hexdigest()[:12]
    for x in r["pliki"].values():
        x["nazwa"] = None
    for w in r["wyniki"]:
        w["powod"], w["sugestia"], w["dowody"] = "", None, {k: v for k, v in w["dowody"].items() if isinstance(v, (int, float)) or (k == "regula_id" and isinstance(v,str) and re.fullmatch(r"[A-Za-z0-9]{5,32}",v))}
        if w["pl"]:
            w["pl"]["fragment"] = None
        for e in w["en"]:
            e["tekst"] = None
    for x in r["detektory"].values():
        x["blad"] = x["blad"] and x["blad"].split(":")[0]
    return r


def pary(kat):
    """Pary „X.txt” + „X pl.txt”. Oryginał szukany jest najpierw w podkatalogu org, potem obok tłumaczenia."""
    P, brak = [], []
    for p in sorted(Path(kat).rglob("* pl.txt"), key=lambda x: str(x).lower()):
        if re.search(r"_all(_\d+)? pl\.txt$", p.name, re.I) or p.name.startswith("DO_PRZETLUMACZENIA"):
            continue          # pliki techniczne ROZDZIEL
        if "org" in [x.lower() for x in p.relative_to(kat).parts[:-1]]:
            continue
        o = p.name[:-7] + ".txt"
        e = next((x for x in (p.parent / "org" / o, p.parent / o) if x.is_file()), None)
        (P if e else brak).append((str(e), str(p)) if e else str(p))
    return P, brak


def _jeden(x):
    en, pl, pam, det = x
    try:
        return diagnozuj_pliki(en, pl, pam, det)
    except Exception as e:
        return {"nazwa": os.path.basename(pl), "blad": "%s: %s" % (type(e).__name__, e)}


def zapisz(p, dane):
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(dane, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, p)


def uruchom(P, brak, wyj, a):
    wyj = Path(wyj).resolve()
    for x in P:
        for f in x:
            k = Path(f).resolve().parent
            if wyj == k or k in wyj.parents:
                raise SystemExit("Katalog raportów nie może leżeć w katalogu z dokumentami: %s" % wyj)
    wyj.mkdir(parents=True, exist_ok=True)
    det = a.detektory.split(",") if a.detektory else None
    if det and set(det) - set(DETEKTORY):
        raise SystemExit("Nieznany detektor. Dostępne: " + ", ".join(DETEKTORY))
    zad = [(e, p, a.pamiec, det) for e, p in P]
    t0, S = time.perf_counter(), []
    if a.procesy > 1 and len(zad) > 1:
        ex = ProcessPoolExecutor(a.procesy)
        it = ex.map(_jeden, zad)
    else:
        ex, it = None, map(_jeden, zad)
    for n, (z, r) in enumerate(zip(zad, it), 1):
        kl = hashlib.sha256(os.path.abspath(z[1]).encode()).hexdigest()[:12]
        if "blad" in r:
            S.append({"raport": None, "nazwa": None if a.bez_tresci else r["nazwa"], "blad": r["blad"].split(":")[0] if a.bez_tresci else r["blad"]})
            print("%d/%d BŁĄD %s" % (n, len(zad), S[-1]["blad"]))
            continue
        if a.bez_tresci:
            r = bez_tresci(r)
        plik = "diagnostyka_%s.json" % kl
        zapisz(wyj / plik, r)
        S.append({"raport": plik, "nazwa": r["nazwa"], "dopasowanie": r["dopasowanie"], "podsumowanie": r["podsumowanie"], "niesprawne_detektory": [k for k, v in r["detektory"].items() if v["stan"] != "OK"], "blad": None})
        q = r["podsumowanie"]
        print("%d/%d wyników %d, potwierdzonych %d, zadań LLM %d (%.1f%% słów)" % (n, len(zad), q["wynikow"], q["status"].get("POTWIERDZONY", 0), q["zadan_llm"], 100 * q["udzial_slow_w_zadaniach"]))
    if ex:
        ex.shutdown()
    dobre = [x for x in S if not x["blad"]]
    typy, sl = Counter(), sum(x["podsumowanie"]["slow_pl"] for x in dobre)
    for x in dobre:
        typy.update(x["podsumowanie"]["typy"])
    zb = {"format": rdzen.WERSJA_FORMATU, "program": "diagnostyka " + WERSJA, "utworzono": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "sekund": round(time.perf_counter() - t0, 1),
          "dokumentow": len(P), "bez_oryginalu": len(brak) if a.bez_tresci else brak, "bledow": len(S) - len(dobre), "slow_pl": sl, "typy": dict(typy.most_common()),
          "status": dict(sum((Counter(x["podsumowanie"]["status"]) for x in dobre), Counter())), "slow_w_zadaniach": sum(x["podsumowanie"]["slow_w_zadaniach"] for x in dobre), "dokumenty": S}
    zapisz(wyj / "diagnostyka_zbiorcza.json", zb)
    print("Dokumentów: %d, bez oryginału: %d, błędów: %d. Raport: %s" % (len(P), len(brak), zb["bledow"], wyj / "diagnostyka_zbiorcza.json"))
    return 2 if zb["bledow"] or brak or any(x["niesprawne_detektory"] for x in dobre) else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="co", required=True)
    for c in ("para", "katalog"):
        q = sp.add_parser(c)
        if c == "para":
            q.add_argument("en"); q.add_argument("pl"); q.add_argument("--pamiec")
        else:
            q.add_argument("katalog"); q.set_defaults(pamiec=None)
        q.add_argument("--wyjscie", required=True); q.add_argument("--detektory"); q.add_argument("--bez-tresci", action="store_true", dest="bez_tresci")
        q.add_argument("--procesy", type=int, default=1)
    sp.add_parser("test")
    a = ap.parse_args()
    if a.co == "test":
        import testy
        return testy.uruchom()
    P, brak = ([(a.en, a.pl)], []) if a.co == "para" else pary(a.katalog)
    if not P:
        raise SystemExit("Nie znaleziono par EN–PL.")
    return uruchom(P, brak, a.wyjscie, a)


if __name__ == "__main__":
    sys.exit(main())
