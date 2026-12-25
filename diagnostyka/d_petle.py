"""Pętle i powtórzone zdania (N05). Używa funkcji z petle.py."""
import petle
from rdzen import SLOWO

NAZWA = "petle"


def wykryj(d):
    for g, (a, b, _) in enumerate(d.grupy):
        te = d.ten(g)
        for j in b:
            t = d.pl[j][1]
            for typ, ile, fr in petle.sprawdz(te, t):
                od, do = 0, len(t)
                if fr:
                    sl, f = [(x.group().lower(), x.start(), x.end()) for x in petle_slowa(t)], fr.split()
                    p = len(f)
                    for i in range(len(sl) - p * ile + 1):
                        if [x[0] for x in sl[i:i + p * ile]] == f * ile:
                            od, do = sl[i][1], sl[i + p * ile - 1][2]
                            break
                pewny = typ == "CIAG" and (ile >= 4 or (ile == 3 and len(fr.split()) >= 2)) and bool(a)
                if typ == "NGRAM" and any(x["detektor"] == NAZWA and x["pl"] and x["pl"]["linia"] == d.pl[j][0] for x in d.wyniki):
                    continue
                d.wynik(NAZWA, {"CIAG": "petla_frazy", "NGRAM": "nadmiar_powtorzen", "ZDANIE": "powtorzone_zdanie"}[typ], "N05", "POTWIERDZONY" if pewny else "PODEJRZENIE",
                        "Powtórzenie, którego nie ma w EN (%d)" % ile, (j, od, do), a, None if pewny else "wysoka" if typ == "CIAG" and (ile >= 3 or len(fr.split()) >= 4) else "srednia", "duza", "PONOWNE_TLUMACZENIE_AKAPITU" if pewny and ile >= 4 else "POPRAWKA_LLM", dowody={"powtorzen": ile})


def petle_slowa(t):
    import re
    return re.finditer(r"[^\W_]+(?:['’][^\W_]+)*", t)
