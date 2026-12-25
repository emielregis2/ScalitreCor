"""Nieprzetłumaczone fragmenty angielskie (N06)."""
import re
from rdzen import SLOWO, morf

NAZWA = "nieprzetlumaczone"
# Częste angielskie słowa, które nie są polskimi wyrazami. Pominięto m.in. to, a, i, on, do, no, my, by, he, but, was, list.
FUNKCYJNE = set("""the and of with were you your yours she they them their this that these those what which who whom whose when where why how is are am be been being
not his her hers him me mine it its have has had having for from into onto about would could should can cannot will shall may might must did does done doing if then than
there here because while until after before again very just only some any every each other another more most much many few little our ours us we said says say
went going gone come came coming get got getting make made know knew think thought want wanted like looked looking right back down up out off over under through
don't didn't doesn't can't couldn't won't wouldn't isn't wasn't aren't weren't i'm i've i'll i'd you're you've you'll he's she's it's we're they're that's what's let's""".split())
MOCNE = FUNKCYJNE - set("me may us can we if how up on it for not over like some any must back down out off more made i'd is are am be her".split())


def ciagi(pl, en):
    """Najdłuższe wspólne ciągi wyrazów PL i EN (bez względu na wielkość liter)."""
    a = [(x.group().lower().replace("’", "'"), x.start(), x.end()) for x in SLOWO.finditer(pl)]
    b = [x.group().lower().replace("’", "'") for x in SLOWO.finditer(en)]
    gdzie = {}
    for i, w in enumerate(b):
        gdzie.setdefault(w, []).append(i)
    i = 0
    while i < len(a):
        naj = 0
        for j in gdzie.get(a[i][0], ()):
            k = 0
            while i + k < len(a) and j + k < len(b) and a[i + k][0] == b[j + k]:
                k += 1
            naj = max(naj, k)
        if naj:
            yield a[i:i + naj]
            i += naj
        else:
            i += 1


def wykryj(d):
    for j, (_, t, _) in enumerate(d.pl):
        en = d.en_linii(j)
        zajete = []
        for c in ciagi(t, "\n".join(d.en[i][1] for i in en)):
            sl = [x[0] for x in c]
            od, do = c[0][1], c[-1][2]
            mocne = sum(w in MOCNE for w in sl)
            funk = sum(w in FUNKCYJNE for w in sl)
            obce = sum(not morf(w) for w in sl)
            if len(sl) < 2 or not (mocne or (funk and obce >= 2)):
                continue
            frag = t[od:do]
            duze = sum(x[:1].isupper() for x in SLOWO.findall(frag))
            tytul = duze >= max(2, 0.6 * len(sl)) and not frag.isupper()
            cyt = od > 0 and t[od - 1] in "\"„“'‘«»(" and do < len(t) and t[do:do + 2].strip(".,!?…")[:1] in ("\"", "”", "“", "'", "’", "»", "«", ")")
            zajete.append((od, do))
            if len(sl) >= 4 and mocne >= 1 and funk >= 2 and not tytul and not cyt:
                d.wynik(NAZWA, "fragment_skopiowany_z_EN", "N06", "POTWIERDZONY", "Ciąg %d wyrazów jest identyczny z oryginałem angielskim" % len(sl),
                        (j, od, do), en, waga="duza", dzialanie="UZUPELNIENIE_LLM", dowody={"wyrazow": len(sl)})
            elif len(sl) >= 3 or mocne:
                p = "tytuł lub nazwa" if tytul else "cytat, piosenka lub nazwa w cudzysłowie" if cyt else "krótki ciąg"
                d.wynik(NAZWA, "mozliwy_fragment_EN", "N06", "PODEJRZENIE", "Angielskie wyrazy w przekładzie; możliwe wyjaśnienie: " + p,
                        (j, od, do), en, "niska" if tytul or cyt else "wysoka", dzialanie="TYLKO_INFORMACJA" if tytul or cyt else "UZUPELNIENIE_LLM", dowody={"wyrazow": len(sl)})
        # ciąg angielskich słów, którego nie ma w dopasowanym EN (np. błędne dopasowanie albo tekst dodany)
        sl = [(x.group().lower().replace("’", "'"), x.start(), x.end()) for x in SLOWO.finditer(t)]
        i = 0
        while i < len(sl):
            k = i
            while k < len(sl) and (sl[k][0] in FUNKCYJNE or not morf(sl[k][0])) and re.fullmatch(r"[a-z']+", sl[k][0]):
                k += 1
            od, do = sl[i][1], sl[max(i, k - 1)][2]
            if k - i >= 4 and sum(x[0] in MOCNE for x in sl[i:k]) >= 2 and not any(a < do and od < b for a, b in zajete):
                d.wynik(NAZWA, "angielski_poza_dopasowaniem", "N06", "PODEJRZENIE", "Ciąg angielskich słów, którego nie ma w dopasowanej linii EN", (j, od, do), en, "srednia", dzialanie="UZUPELNIENIE_LLM")
            i = max(k, i + 1)
