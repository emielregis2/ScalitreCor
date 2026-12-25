#!/usr/bin/env python3
"""Detektor zapętleń i powtórzonych zdań w przekładzie EN→PL. Prototyp badawczy: tylko odczyt, niczego nie poprawia.

Porównuje powtórzenia w PL z powtórzeniami w EN, więc refreny i „no, no, no” z oryginału nie są zgłaszane.
Sygnały:
  CIAG    ta sama fraza 1–12 słów powtórzona obok siebie (3+ razy; frazy 4+ słów już od 2 razy)
  NGRAM   najczęstszy 4-gram PL występuje co najmniej o 2 razy częściej niż najczęstszy 4-gram EN (TNG: n=4, t=2)
  ZDANIE  to samo zdanie (4+ słów) powtórzone w obrębie 3 zdań, bez takiego powtórzenia w EN

Użycie:
  python petle.py test
  python petle.py plik EN.txt PL.txt        (pliki o równej liczbie niepustych linii; w wyniku tylko numery, bez treści)
  python petle.py plik EN.txt PL.txt --tresc
"""
import argparse, collections, re, sys


def slowa(t):
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)*", t.lower())


def ciag(s, maks=12):
    """Najsilniejszy ciąg: (powtórzenia, długość frazy, pozycja). Wybiera największą liczbę nadmiarowych słów."""
    naj = (1, 0, 0)
    for p in range(1, min(maks, len(s) // 2) + 1):
        zg = 0
        for i in range(p, len(s) + 1):
            if i < len(s) and s[i] == s[i - p]:
                zg += 1
                continue
            r = zg // p + 1
            if r >= 2 and (r - 1) * p > (naj[0] - 1) * naj[1]:
                naj = (r, p, i - zg - p)
            zg = 0
    return naj


def najdluzszy(s, maks=12):
    """Najwięcej powtórzeń obok siebie dla fraz dowolnej długości."""
    naj = 1
    for p in range(1, min(maks, len(s) // 2) + 1):
        zg = 0
        for i in range(p, len(s)):
            zg = zg + 1 if s[i] == s[i - p] else 0
            naj = max(naj, zg // p + 1)
    return naj


def top4(s):
    c = collections.Counter(zip(s, s[1:], s[2:], s[3:]))
    return max(c.values(), default=0)


def zdania(t):
    return [tuple(x) for x in (slowa(z) for z in re.split(r"(?<=[.!?…])[\"”»']*\s+", t)) if x]


def dublety(t, okno=3):
    z = zdania(t)
    return sum(1 for i, x in enumerate(z) if len(x) >= 4 and x in z[max(0, i - okno):i])


def sprawdz(en, pl):
    a, b = slowa(en), slowa(pl)
    w = []
    r, p, m = ciag(b)
    if (r >= 3 or (r == 2 and p >= 4)) and r > najdluzszy(a):
        w.append(("CIAG", r, " ".join(b[m:m + p])))
    d = top4(b) - top4(a)
    if d >= 2:
        w.append(("NGRAM", d, ""))
    d = dublety(pl) - dublety(en)
    if d > 0:
        w.append(("ZDANIE", d, ""))
    return w


def test():
    malpy = "because there are monkeys, " + "and then there are monkeys, " * 8 + "and then there are very tall lantern monkeys for us."
    przypadki = [
        ("Tall lantern monkeys for us.", malpy, True),
        ("mexico, brazil", "Meksyk, Brazylia, Brazylia, Brazylia, Brazylia", True),
        ("He closed the door and left.", "Zamknął drzwi i wyszedł. Zamknął drzwi i wyszedł.", True),
        ("He closed the door. She sat down. It was late.", "Zamknął za sobą drzwi. Usiadła. Zamknął za sobą drzwi. Było późno.", True),
        ("No, no, no!", "Nie, nie, nie!", False),
        ("I will go home. I will go home.", "Wrócę dziś do domu. Wrócę dziś do domu.", False),
        ("He came closer and closer.", "Podchodził coraz bliżej i bliżej.", False),
        ("She went right next to the wall.", "Szła tuż tuż przy ścianie.", False),
    ]
    zle = [x for x in przypadki if bool(sprawdz(x[0], x[1])) != x[2]]
    for x in zle:
        print("BŁĄD:", x, sprawdz(x[0], x[1]))
    print("test: %d/%d" % (len(przypadki) - len(zle), len(przypadki)))
    return 1 if zle else 0


def plik(a):
    def linie(p):
        with open(p, encoding="utf-8-sig") as f:
            return [(i, x.strip()) for i, x in enumerate(f, 1) if x.strip()]
    en, pl = linie(a.en), linie(a.pl)
    if len(en) != len(pl):
        print("Różna liczba niepustych linii: EN %d, PL %d. Najpierw dopasuj akapity." % (len(en), len(pl)))
        return 2
    n = 0
    for (_, e), (i, p) in zip(en, pl):
        for typ, ile, fr in sprawdz(e, p):
            n += 1
            print("linia %d: %s %d%s" % (i, typ, ile, " | " + fr if a.tresc and fr else ""))
    print("linii: %d, sygnałów: %d" % (len(pl), n))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Detektor zapętleń EN→PL (tylko odczyt)")
    sp = ap.add_subparsers(dest="co", required=True)
    sp.add_parser("test")
    q = sp.add_parser("plik")
    q.add_argument("en"); q.add_argument("pl"); q.add_argument("--tresc", action="store_true")
    a = ap.parse_args()
    return test() if a.co == "test" else plik(a)


if __name__ == "__main__":
    sys.exit(main())
