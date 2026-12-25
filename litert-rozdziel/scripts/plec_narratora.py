#!/usr/bin/env python3
"""plec_narratora.py - ujednolica rodzaj narratora 1. osoby w tlumaczeniach PL (WERSJA TESTOWA).

DeepL w opowiadaniach 1. osoby miesza rodzaj narratora (np. "powiedzialem" obok "wzielam").
Skrypt wybiera dominujacy rodzaj narratora w pliku (lub bierze --cel M|F) i poprawia formy
mniejszosciowe w NARRACJI oraz w cytatach, ktore wypowiada sam narrator (cytat + " - powiedzialem").
Zmienia: czasowniki 1. os. l.poj. (-lem/-lam, -lbym/-labym, wszedlem/weszlam, wzieolem...), oraz
przymiotniki/imieslowy po "jestem/bylem/bede/czuje sie/..." (gotowa -> gotowy, sama -> sam).
NIE zmienia: cytatow innych postaci, dialogow myslnikowych, linii z niepewnymi cudzyslowami,
liczby mnogiej (bylysmy), 3. osoby. Oryginal zostaje nietkniety; wynik: "<nazwa> zms pl.txt".

Uzycie: python plec_narratora.py KATALOG --pliki "Birthday Hugs;Mating" [--cel M|F] [--sucho]
"""
import argparse, collections, os, re, sys

LIT = "A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż"
WORD = re.compile("[%s]+" % LIT)
SZKIELET = re.compile("[%s]" % LIT)
RZ = set("ciałem ciepłem mydłem tyłem stołem źródłem światłem umysłem zespołem czołem ostrzałem zapałem kołem szałem pałem wałem dziełem szkłem rytuałem szczegółem materiałem kapitałem ideałem finałem kanałem upałem pomysłem".split())
PREF = {"we": "w", "ze": "z", "ode": "od", "pode": "pod", "obe": "ob", "roze": "roz", "nade": "nad"}
REV = {v: k for k, v in PREF.items()}
ADV = set("bardzo tak zbyt całkiem dość trochę wyjątkowo niesamowicie strasznie naprawdę już wciąż nadal zupełnie więc też chyba nigdy nie nagle jeszcze coraz szczerze niemal prawie szczególnie absolutnie wręcz po prostu zaledwie ani równie niezwykle okropnie cholernie pewnie".split())
EXC_M = {"sama": "sam", "rada": "rad", "ciekawa": "ciekaw", "twoja": "twój", "moja": "mój", "swoja": "swój"}
EXC_F = {v: k for k, v in EXC_M.items()}
COP_M = "jestem|byłem|będę|byłbym|czuję się|czułem się|poczułem się|wydaję się|wydawałem się|zostałem|stałem się|okazałem się|wyglądam|wyglądałem"
COP_F = "jestem|byłam|będę|byłabym|czuję się|czułam się|poczułam się|wydaję się|wydawałam się|zostałam|stałam się|okazałam się|wyglądam|wyglądałam"


def czytaj(p):
    for enc in ("utf-8", "cp1250"):
        try:
            return open(p, encoding=enc, newline="").read()
        except UnicodeDecodeError:
            pass
    raise SystemExit("nieznane kodowanie: " + p)


def case_like(src, new):
    if len(src) > 2 and src.isupper():
        return new.upper()
    if src[0].isupper():
        return new[0].upper() + new[1:]
    return new


def f2m(w):
    l = w.lower()
    for fem, mas in (("szłabym", "szedłbym"), ("szłam", "szedłem")):
        if l.endswith(fem):
            base = l[:-len(fem)]
            return PREF.get(base, base) + mas
    if l.endswith("łabym"):
        stem, suf = l[:-5], "łbym"
    elif l.endswith("łam"):
        stem, suf = l[:-3], "łem"
    else:
        return None
    if stem.endswith("ę"):
        stem = stem[:-1] + "ą"
    return stem + suf


def m2f(w, evid):
    l = w.lower()
    if l in RZ:
        return None
    for mas, fem in (("szedłbym", "szłabym"), ("szedłem", "szłam")):
        if l.endswith(mas):
            base = l[:-len(mas)]
            return REV.get(base, base) + fem
    if l.endswith("łbym"):
        stem, suf = l[:-4], "łabym"
    elif l.endswith("łem"):
        stem, suf = l[:-3], "łam"
    else:
        return None
    pewny = stem.endswith(("i", "y", "u", "ą", "ę", "ia"))
    if stem.endswith("ą"):
        stem = stem[:-1] + "ę"
    if not pewny and (stem + "łam") not in evid:
        return None
    return stem + suf


def adj_f2m(w):
    l = w.lower()
    if l in EXC_M:
        return EXC_M[l]
    if not l.endswith("a") or len(l) < 4:
        return None
    if l.endswith("ka"):
        return l[:-2] + "ki"
    if l.endswith("ga"):
        return l[:-2] + "gi"
    return l[:-1] + "y"


def adj_m2f(w):
    l = w.lower()
    if l in EXC_F:
        return EXC_F[l]
    if len(l) < 4:
        return None
    if l.endswith("ki"):
        return l[:-2] + "ka"
    if l.endswith("gi"):
        return l[:-2] + "ga"
    if l.endswith("y"):
        return l[:-1] + "a"
    return None


def popraw_przym(tekst, cel, licz):
    cops = COP_M if cel == "M" else COP_F
    rx = re.compile(r"(?i)\b(%s)((?:[ \t]+\S+){1,4})" % cops)
    conv = adj_f2m if cel == "M" else adj_m2f

    def rep(m):
        out = []; stop = False
        for t in re.findall(r"\s+|\S+", m.group(2)):
            if t.isspace() or stop:
                out.append(t); continue
            m2 = re.match("^([%s]+)(.*)$" % LIT, t)
            if not m2:
                stop = True; out.append(t); continue
            w, tail = m2.group(1), m2.group(2)
            if w.lower() in ADV:
                out.append(t)
                if tail:
                    stop = True
                continue
            if w[0].isupper():
                stop = True; out.append(t); continue
            n = conv(w)
            if n is None:
                stop = True; out.append(t); continue
            n = case_like(w, n)
            licz[(w, n)] += 1
            out.append(n + tail)
            if tail:
                stop = True
        return m.group(1) + "".join(out)
    return rx.sub(rep, tekst)


def segmenty(l, inq):
    segs = []; cur = []
    for c in l:
        if inq:
            cur.append(c)
            if c in '”“"':
                segs.append(("".join(cur), True)); cur = []; inq = False
        else:
            if c in '„“"':
                if cur:
                    segs.append(("".join(cur), False))
                cur = [c]; inq = True
            else:
                cur.append(c)
    if cur:
        segs.append(("".join(cur), inq))
    return segs, inq


def ma_stray(l, inq):
    for c in l:
        if inq:
            if c in '”“"':
                inq = False
        else:
            if c == '”':
                return True
            if c in '„“"':
                inq = True
    return False


def czy_myslnikowa(l):
    if any(c in l for c in '„”“"'):
        return False
    return l.lstrip().startswith("–") or " – " in l


TAG_PO = re.compile("^\\s*[–—-]\\s*([%s]+)" % LIT)
TAG_PRZED = re.compile("(?:łem|łam)\\b[^.!?„”“\"]{0,60}[:,]\\s*$", re.I)


def cytat_narratora(segs, i):
    s, q = segs[i]
    if not q or len(s) < 3 or s[0] not in '„“"' or s[-1] not in '”“"':
        return False
    if i + 1 < len(segs) and not segs[i + 1][1]:
        m = TAG_PO.match(segs[i + 1][0])
        if m and m.group(1).lower().endswith(("łem", "łam", "łbym", "łabym")):
            return True
    if i >= 1 and not segs[i - 1][1] and TAG_PRZED.search(segs[i - 1][0]):
        return True
    return False


def zlicz_formy(tekst, evid):
    """formy czasownikow 1. os. w narracji (poza cytatami): (m, f)"""
    m = f = 0; inq = False; carry = 0
    for l in tekst.split("\n"):
        segs, inq_end = segmenty(l, inq)
        for s, q in segs:
            if q:
                continue
            for w in WORD.findall(s):
                lw = w.lower()
                if lw.endswith(("łam", "łabym")):
                    f += 1
                elif lw.endswith(("łem", "łbym")) and lw not in RZ:
                    m += 1
        inq = inq_end; carry = carry + 1 if inq else 0
        if carry > 3:
            inq = False; carry = 0
    return m, f


def przetworz(tekst, cel, evid):
    linie = tekst.split("\n")
    wyn = []; zm = collections.Counter(); adj = collections.Counter()
    lzm = 0; nar_zm = 0; dash_min = 0; niep_min = 0; przyk = []
    inq = False; carry = 0
    mincel = (lambda w: w.lower().endswith(("łam", "łabym"))) if cel == "M" else (lambda w: w.lower().endswith(("łem", "łbym")))

    def konw(t):
        def sub(mt):
            w = mt.group(0)
            n = f2m(w) if cel == "M" else m2f(w, evid)
            if n is None:
                return w
            n = case_like(w, n)
            zm[(w, n)] += 1
            return n
        return popraw_przym(WORD.sub(sub, t), cel, adj)

    for nr, l in enumerate(linie, 1):
        segs, inq_end = segmenty(l, inq)
        dash = czy_myslnikowa(l)
        bezp = (not inq) and (not inq_end) and not ma_stray(l, inq)
        if dash or not bezp:
            if any(mincel(w) and w.lower() not in RZ for s, q in segs if not q for w in WORD.findall(s)):
                if dash:
                    dash_min += 1
                else:
                    niep_min += 1
            wyn.append(l)
        else:
            out = []; zm_l = False
            for i, (s, q) in enumerate(segs):
                if q and not cytat_narratora(segs, i):
                    out.append(s); continue
                n = konw(s)
                if n != s:
                    zm_l = True
                    if q:
                        nar_zm += 1
                out.append(n)
            nl = "".join(out)
            if zm_l:
                lzm += 1
                if len(przyk) < 6:
                    przyk.append((nr, l[:210], nl[:210]))
            wyn.append(nl)
        inq = inq_end; carry = carry + 1 if inq else 0
        if carry > 3:
            inq = False; carry = 0
    return "\n".join(wyn), zm, adj, lzm, nar_zm, dash_min, niep_min, przyk


def weryfikuj(t, nowy):
    la, lb = t.split("\n"), nowy.split("\n")
    assert len(la) == len(lb), "liczba linii"
    for x, y in zip(la, lb):
        assert SZKIELET.sub("", x) == SZKIELET.sub("", y), "zmieniono znaki inne niz litery: " + x[:60]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("katalog")
    ap.add_argument("--pliki", required=True, help="fragmenty nazw plikow (rozdzielone ;), np. 'Birthday Hugs;Mating'")
    ap.add_argument("--cel", choices=["M", "F"], help="wymus rodzaj narratora (domyslnie: dominujacy w pliku)")
    ap.add_argument("--sufiks", default="zms")
    ap.add_argument("--sucho", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    suf = " %s pl.txt" % a.sufiks
    wszystkie = sorted(f for f in os.listdir(a.katalog) if f.endswith(" pl.txt") and not f.endswith(suf))
    evid = set()
    for f in wszystkie:
        evid.update(w.lower() for w in WORD.findall(czytaj(os.path.join(a.katalog, f))) if w.lower().endswith("łam"))
    frag = [x.strip().lower() for x in a.pliki.split(";") if x.strip()]
    wybrane = [f for f in wszystkie if any(x in f.lower() for x in frag)]
    if not wybrane:
        raise SystemExit("brak plikow pasujacych do --pliki")
    for f in wybrane:
        p = os.path.join(a.katalog, f)
        t = czytaj(p)
        m, fm = zlicz_formy(t, evid)
        cel = a.cel or ("M" if m >= fm else "F")
        nowy, zm, adj, lzm, nar_zm, dash_min, niep_min, przyk = przetworz(t, cel, evid)
        weryfikuj(t, nowy)
        dst = os.path.join(a.katalog, f[:-len(" pl.txt")] + suf)
        print("=" * 70)
        print(f, "| narrator (dominujacy):", cel, "| formy w narracji M/F:", m, "/", fm)
        print("czasowniki zmienione:", sum(zm.values()), "| przymiotniki zmienione:", sum(adj.values()),
              "| linii zmienionych:", lzm, "| w tym cytaty narratora:", nar_zm)
        print("nie ruszane (z formami mniejszosci): dialog myslnikowy", dash_min, "| niepewny cytat", niep_min)
        print("najczestsze czasowniki:", [("%s->%s" % k, v) for k, v in zm.most_common(5)])
        print("przymiotniki:", [("%s->%s" % k, v) for k, v in adj.most_common(12)])
        if not a.sucho:
            with open(dst, "wb") as h:
                h.write(nowy.encode("utf-8"))
            print("zapisano:", os.path.basename(dst))
        for nr, x, y in przyk:
            print("  [%d] PRZED: %s" % (nr, x))
            print("       PO:    %s" % y)


if __name__ == "__main__":
    main()
