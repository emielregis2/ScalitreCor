"""Zapis dialogów (R03): zgubione, niedomknięte i pomieszane znaki wypowiedzi. Konwencji dokumentu detektor nie narzuca."""
import re
from collections import Counter

NAZWA = "dialogi"
CUDZ = "\"„”“«»"
WYP_EN = re.compile(r"[“\"]([^“”\"]*[^\s“”\"])[”\"]")
WYP_PL = re.compile(r"„([^„”“\"]+)[”“\"]|“([^“”]+)”|\"([^\"]+)\"|»([^«»]+)«|«([^«»]+)»")
MOWIL = re.compile(r"[!?.…,](?:[”\"“»«]|\s+(?:[–—-]|--))\s+(Powiedział|Zapytał|Spytał|Odpowiedział|Odparł|Szepnął|Szepnęł|Krzyknął|Krzyknęł|Mruknął|Mruknęł|Jęknął|Jęknęł|Dodał|Rzucił|Zawołał|Stwierdził)\w*")
EN_MOWIL = re.compile(r"[!?.…,][”\"]\s+(?:(?:he|she|I|they|we)\s+)?(?:said|asked|replied|answered|whispered|yelled|cried|murmured|moaned|added|called|stated)\b")


def otwarte(t):
    """0 = cudzysłowy zamknięte; inaczej opis problemu."""
    stos = []
    for c in t:
        if c == '"':
            if stos and stos[-1] in '"„':
                stos.pop()
            else:
                stos.append(c)
        elif c == "„" or (c == "“" and not (stos and stos[-1] == "„")):
            stos.append(c)
        elif c in "”“":
            if not stos:
                return "zamknięcie bez otwarcia"
            stos.pop()
    if t.count("«") != t.count("»"):
        return "nieparzyste cudzysłowy ostrokątne"
    return "otwarcie bez zamknięcia" if stos else ""


def wypowiedzi_en(t):
    return [x.group(1) for x in WYP_EN.finditer(t) if re.search(r"[.,!?…—–-]$", x.group(1))]


def pauzowa(t):
    return bool(re.match(r"\s*(?:[–—]|--?\s)", t))


def wykryj(d):
    styl = Counter()
    przec, mies = [], []
    for g, (a, b, _) in enumerate(d.grupy):
        if not a or not b:
            continue
        te, tp = d.ten(g), d.tpl(g)
        en_ok, W = not otwarte(te), wypowiedzi_en(te)
        for j in b:
            t = d.pl[j][1]
            styl["pauza" if pauzowa(t) else "„”" if "„" in t else "\"" if "\"" in t else "“”" if "“" in t else "«»" if "«" in t or "»" in t else "brak"] += 1
            przec += [(j, x.start(), x.end()) for x in re.finditer(r",[”\"»“](?=\s+[a-ząćęłńóśźż])", t)]
            if len({c for c in t if c in "\"„«»"} - {"»" if "«" in t else ""}) > 1:
                mies.append(j)
            for x in MOWIL.finditer(t):
                if EN_MOWIL.search(te):
                    d.wynik(NAZWA, "wielka_litera_po_wypowiedzi", "R03", "PODEJRZENIE", "Opis wypowiedzi zaczyna się wielką literą, a w EN jest ciągiem dalszym zdania", (j, x.start(1), x.start(1) + len(x.group(1))), a, "wysoka", "mala")
        if len(b) == 1:
            t, j = tp, b[0]
            zak = (j, 0, len(t))
            p = otwarte(t)
            if p and en_ok and not pauzowa(t):
                sasiad = any(0 <= k < len(d.pl) and otwarte(d.pl[k][1]) for k in (j - 1, j + 1))
                if d.pewna(g) and not sasiad:
                    d.wynik(NAZWA, "niedomkniety_cudzyslow", "R03", "POTWIERDZONY", "Cudzysłowy w EN są sparowane, a w PL nie: " + p, zak, a, waga="duza")
                else:
                    d.wynik(NAZWA, "niedomkniety_cudzyslow", "R03", "PODEJRZENIE", "Cudzysłowy w PL nie są sparowane (%s), ale wypowiedź może przechodzić między liniami albo dopasowanie jest niepewne" % p, zak, a, "srednia")
                continue
        if not W or not en_ok:
            continue
        n = len(WYP_PL.findall(tp)) + sum(pauzowa(d.pl[j][1]) for j in b)
        zak = (b[0], 0, len(d.pl[b[0]][1]))
        if n == 0:
            slow = max(len(x.split()) for x in W)
            if d.pewna(g) and re.match(r"\s*[“\"]", te) and slow >= 3 and sum(map(len, W)) >= 0.4 * len(te):
                d.wynik(NAZWA, "brak_oznaczenia_wypowiedzi", "R03", "POTWIERDZONY", "EN zaczyna się wypowiedzią w cudzysłowie, a PL nie ma cudzysłowu ani pauzy", zak, a, waga="duza", dowody={"wypowiedzi_en": len(W)})
            else:
                d.wynik(NAZWA, "brak_oznaczenia_wypowiedzi", "R03", "PODEJRZENIE", "EN zawiera wypowiedź, a PL nie ma cudzysłowu ani pauzy", zak, a, "wysoka" if slow >= 5 else "srednia" if slow >= 3 else "niska", "duza" if slow >= 3 else "mala", dowody={"wypowiedzi_en": len(W)})
        elif not any(pauzowa(d.pl[j][1]) for j in b) and n < len(WYP_EN.findall(te)):
            d.wynik(NAZWA, "mniej_wypowiedzi_niz_w_EN", "R03", "PODEJRZENIE", "W EN jest %d fragmentów w cudzysłowie, a w PL %d" % (len(WYP_EN.findall(te)), n), zak, a, "srednia")
    if przec:
        j, x, y = przec[0]
        d.wynik(NAZWA, "przecinek_przed_cudzyslowem", "O01", "PODEJRZENIE", "Angielski układ przecinka i cudzysłowu występuje %d razy; po polsku przecinek stoi po cudzysłowie" % len(przec), (j, x, y), d.en_linii(j), "wysoka", "mala", "TYLKO_INFORMACJA",
                dowody={"liczba": len(przec), "linie": sorted({d.pl[q[0]][0] for q in przec})[:200]})
    if mies:
        d.wynik(NAZWA, "mieszane_cudzyslowy_w_linii", "R03", "PODEJRZENIE", "W %d liniach są różne rodzaje cudzysłowów" % len(mies), (mies[0], 0, len(d.pl[mies[0]][1])), d.en_linii(mies[0]), "niska", "mala", "TYLKO_INFORMACJA", dowody={"linie": [d.pl[j][0] for j in mies][:200]})
    gl = {k: v for k, v in styl.items() if k != "brak"}
    if len(gl) > 1 and sorted(gl.values())[-2] >= max(3, 0.1 * sum(gl.values())):
        d.wynik(NAZWA, "mieszany_zapis_w_dokumencie", "R03", "PODEJRZENIE", "Dokument łączy kilka sposobów zapisu dialogu", None, (), "niska", "mala", "TYLKO_INFORMACJA", dowody={"linie_wg_zapisu": gl})
