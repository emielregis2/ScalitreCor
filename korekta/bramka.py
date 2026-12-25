#!/usr/bin/env python3
"""Bramka poprawek LLM dla ScalitreCor. Zastępuje zasadę „jeden zły wpis odrzuca całą paczkę”.

Każdą poprawkę ocenia osobno:
  AUTO          ten sam wyraz w innej formie nieczasownikowej; można zapisać
  DO_AKCEPTACJI możliwa poprawka sensu, stylu, czasownika lub wyrazu; pokaż człowiekowi
  ODRZUCONA     zły cytat, konflikt, uszkodzony cudzysłów, zmiana zapisu dialogu

Użycie w kodzie:
    from bramka import ocen_odpowiedz, zastosuj
    decyzje, niesprawdzone = ocen_odpowiedz(odpowiedz_json, [{"id": "1", "pl": "..."}])
    teksty = zastosuj(elementy, decyzje, stany={"AUTO"})

Test i odtworzenie zapisanych przebiegów (niczego nie zmienia):
    python bramka.py test
    python bramka.py pilot Ernest_pilot_report_v2.json
    python bramka.py zestaw gemma26-suite100.json

Format wejścia jest zgodny z document_pilot.py: {"reviewed": [...], "changes": [{"id", "old", "new"}]}.
Wymaga: pip install morfeusz2.
"""
import argparse, collections, difflib, json, re
from pathlib import Path
import morfeusz2

M = morfeusz2.Morfeusz(generate=False)
SLOWO = re.compile(r"[^\W_]+")
CZAS = {"fin", "praet", "impt", "inf", "bedzie", "aglt", "cond", "imps", "winien", "pcon", "pant"}
STANY = ("AUTO", "DO_AKCEPTACJI", "ODRZUCONA")

def analiza(w):
    """Lematy, klasy gramatyczne i liczby wyrazu; None, gdy SGJP go nie zna."""
    r = M.analyse(w)
    if not r or any(x[2][2] == "ign" for x in r):
        return None
    lem = {x[2][1].split(":")[0].lower() for x in r}
    kl = {x[2][2].split(":")[0] for x in r}
    licz = {p for x in r for c in x[2][2].split(":") for p in c.split(".") if p in ("sg", "pl")}
    return lem, kl, licz

def cudzyslowy_ok(t):
    stos = []
    for z in t:
        if z in "„»":
            if stos and stos[-1] == z: return False
            stos.append(z)
        elif z in "”«":
            if not stos or stos[-1] + z not in ("„”", "»«"): return False
            stos.pop()
    return not stos

def zapis(t):
    p = t.lstrip()
    return "pauza" if p[:1] in "–—-" and p else "cudzyslow" if p[:1] in "„»\"" and p else "brak"

def ocen_poprawke(stary, start, old, new):
    """Zwraca (stan, powod) dla jednej poprawki w całym segmencie."""
    po = stary[:start] + new + stary[start + len(old):]
    if not po.strip(): return "ODRZUCONA", "pusty segment"
    if stary.count("\n") != po.count("\n"): return "ODRZUCONA", "zmiana podziału na linie"
    if zapis(old) != zapis(new) and "brak" not in (zapis(old), zapis(new)):
        return "ODRZUCONA", "zmiana zapisu dialogu"
    if cudzyslowy_ok(stary) and not cudzyslowy_ok(po): return "ODRZUCONA", "uszkodzony lub zagnieżdżony cudzysłów"
    if "\ufffd" in new: return "ODRZUCONA", "uszkodzony znak"
    a, b = SLOWO.findall(old), SLOWO.findall(new)
    if [x.lower() for x in a] == [x.lower() for x in b]: return "DO_AKCEPTACJI", "interpunkcja lub wielkość liter"
    if len(a) != len(b): return "DO_AKCEPTACJI", "zmiana liczby wyrazów"
    for x, y in zip(a, b):
        if x.lower() == y.lower(): continue
        p, q = analiza(x), analiza(y)
        if q is None: return "DO_AKCEPTACJI", f"nowy wyraz nieznany SGJP: {y}"
        if p is None: return "DO_AKCEPTACJI", f"poprawiany wyraz nieznany SGJP: {x}"
        if not p[0] & q[0]: return "DO_AKCEPTACJI", f"inny wyraz: {x} → {y}"
        if (p[1] | q[1]) & CZAS: return "DO_AKCEPTACJI", f"zmiana czasownika: {x} → {y}"
        if p[2] and q[2] and not p[2] & q[2]: return "DO_AKCEPTACJI", f"zmiana liczby: {x} → {y}"
    return "AUTO", "zmiana formy tego samego wyrazu"

def ocen_odpowiedz(odp, elementy):
    """Błędny wpis nie unieważnia pozostałych. Zwraca decyzje i identyfikatory bez potwierdzonego przeglądu."""
    ids = [e["id"] for e in elementy]
    if len(set(ids)) != len(ids): raise ValueError("powtórzone identyfikatory wejścia")
    if not isinstance(odp, dict) or not isinstance(odp.get("changes"), list): return [], ids
    prz = odp.get("reviewed"); prz = prz if isinstance(prz, list) else []
    teksty = {e["id"]: e["pl"] for e in elementy}; out, zajete = [], collections.defaultdict(list)
    for c in odp["changes"]:
        d = {"poprawka": c, "stan": "ODRZUCONA", "powod": ""}; out.append(d)
        if not isinstance(c, dict) or not all(isinstance(c.get(k), str) for k in ("id", "old", "new")): d["powod"] = "błędne pola"; continue
        k, old, new = c["id"], c["old"], c["new"]
        if k not in teksty: d["powod"] = "nieznany segment"; continue
        if old == new: d["powod"] = "brak zmiany (old = new)"; continue
        t = teksty[k]; s = t.find(old) if old else -1
        if s < 0: d["powod"] = "cytatu nie ma w PL"; continue
        if t.find(old, s + 1) >= 0: d["powod"] = "cytat występuje więcej niż raz"; continue
        if any(s < y and x < s + len(old) for x, y in zajete[k]): d["powod"] = "nakłada się na inną poprawkę"; continue
        d["stan"], d["powod"] = ocen_poprawke(t, s, old, new)
        if d["stan"] != "ODRZUCONA": zajete[k].append((s, s + len(old))); d["start"] = s
    return out, [i for i in ids if i not in prz]

def zastosuj(elementy, decyzje, stany=("AUTO",)):
    t = {e["id"]: e["pl"] for e in elementy}
    for d in sorted((d for d in decyzje if d["stan"] in stany and "start" in d), key=lambda d: d["start"], reverse=True):
        c = d["poprawka"]; s = d["start"]; x = t[c["id"]]
        t[c["id"]] = x[:s] + c["new"] + x[s + len(c["old"]):]
    return t

def test():
    el = [{"id": "a", "pl": "Miał mięsista młot i była gotowa."}, {"id": "b", "pl": "„Tak” – powiedział. „Tak, »już« idę”."}]
    odp = {"reviewed": ["a"], "changes": [
        {"id": "a", "old": "mięsista", "new": "mięsisty"}, {"id": "a", "old": "była", "new": "był"}, {"id": "a", "old": "młot", "new": "młot"},
        {"id": "z", "old": "x", "new": "y"}, {"id": "b", "old": "Tak", "new": "Nie"}, {"id": "b", "old": "»już«", "new": "„już”"}, {"id": "b", "old": "idę", "new": "biegnę"}]}
    d, brak = ocen_odpowiedz(odp, el)
    assert [x["stan"] for x in d] == ["AUTO", "DO_AKCEPTACJI", "ODRZUCONA", "ODRZUCONA", "ODRZUCONA", "ODRZUCONA", "DO_AKCEPTACJI"], d
    assert brak == ["b"] and zastosuj(el, d)["a"].startswith("Miał mięsisty młot i była") and zastosuj(el, d)["b"] == el[1]["pl"]
    assert ocen_odpowiedz("to nie JSON", el) == ([], ["a", "b"])
    assert ocen_poprawke("– Tak!", 0, "– Tak!", "„Tak!”")[0] == "ODRZUCONA"
    print("BRAMKA_TEST_OK")

def pilot(p):
    r = json.loads(Path(p).read_text(encoding="utf-8")); licz = collections.Counter()
    for x in r["records"]:
        for c in x.get("patches", []):
            s, w = ocen_poprawke(c["old"], 0, c["old"], c["new"]); licz[s] += 1
            print(f"{x['id']:>3} {s:14} {re.sub(r':.*', '', w)}")
    print(dict(licz)); print("Uwaga: raport nie zawiera całych segmentów, więc ocena dotyczy samego fragmentu.")

def zestaw(p):
    """Odtwarza różnice PL → wynik modelu. Pakietów odrzuconych nie da się odtworzyć, bo nie zapisano odpowiedzi."""
    r = json.loads(Path(p).read_text(encoding="utf-8"))["results"]; licz = collections.Counter()
    for c in r:
        if c["category"] == "rejected" or c["corrected"] == c["pl"]: continue
        a, b = c["pl"].split(" "), c["corrected"].split(" "); stany = []
        for op, i, j, k, l in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op == "equal": continue
            old, new = " ".join(a[i:j]), " ".join(b[k:l])
            stany.append("DO_AKCEPTACJI" if not old or not new else ocen_poprawke(c["pl"], len(" ".join(a[:i])) + (i > 0), old, new)[0])
        s = max(stany, key=STANY.index); licz[(c["category"], s)] += 1
    for k, n in sorted(licz.items()): print(*k, n)
    print("odrzucone próbki:", sum(c["category"] == "rejected" for c in r))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["test", "pilot", "zestaw"]); ap.add_argument("plik", nargs="?")
    a = ap.parse_args()
    if a.cmd != "test" and not a.plik: ap.error("podaj plik JSON")
    test() if a.cmd == "test" else (pilot if a.cmd == "pilot" else zestaw)(a.plik)
