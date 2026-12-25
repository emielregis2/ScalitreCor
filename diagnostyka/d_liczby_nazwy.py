"""Niezgodność liczb (N09) i nazw własnych (L08)."""
import difflib, re, unicodedata
from collections import Counter, defaultdict
from rdzen import SLOWO, morf

NAZWA = "liczby_nazwy"
JED = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
DZ = "twenty thirty forty fifty sixty seventy eighty ninety".split()
EN_L = {w: i + 1 for i, w in enumerate(JED)} | {w: 20 + 10 * i for i, w in enumerate(DZ)}
EN_LICZBA = re.compile(r"\b(?:(%s)[- ](%s)|(%s))\b(?!-)" % ("|".join(DZ), "|".join(JED[:9]), "|".join(JED[2:] + DZ)), re.I)
RDZEN = {1: r"jed(?:en|n)|pierwsz", 2: r"dw(?:a|ó|o|i|u)|drug|ob(?:a|ie|u|oj|yd)|par[aęy]", 3: r"trz|trój|troj|troje|tró", 4: r"czter|czwar|czwór", 5: r"pię[ćct]|piąt", 6: r"sześ[ćc]|szóst|sześc", 7: r"sied[me]|siód",
         8: r"osiem|ośmi|ósm", 9: r"dziewię[ćct]|dziewiąt", 10: r"dziesię[ćct]|dziesiąt|dych", 11: r"jedena", 12: r"dwuna|dwana|tuzin", 13: r"trzyna", 14: r"czterna", 15: r"piętna|kwadrans", 16: r"szesna", 17: r"siedemna", 18: r"osiemna",
         19: r"dziewiętna", 20: r"dwadzie|dwudzie", 30: r"trzydzie|pół", 40: r"czterdzie", 50: r"pięćdzie", 60: r"sześćdzie", 70: r"siedemdzie", 80: r"osiemdzie", 90: r"dziewięćdzie", 100: r"sto\b|stu\b|setk|setn|stów", 200: r"dwieście|dwustu",
         300: r"trzyst", 400: r"czteryst|czterech?set", 500: r"pięćset|pięciuset", 600: r"sześćset|sześciuset", 700: r"siedemset|siedmiuset", 800: r"osiemset|ośmiuset", 900: r"dziewięćset|dziewięciuset", 1000: r"tysi"}
JEDN = re.compile(r"^\s*-?\s*(?:feet|foot|ft|inch|inches|in\b|miles?|mph|pounds?|lbs?|yards?|ounces?|oz|gallons?|degrees|°|acres?|['’′\"”″])", re.I)
JEDN2 = re.compile(r"^[ -](?:(?:hundred|thousand|million|billion|and|a|half|square|cubic|to|or|\d+)[ -]){0,3}(?:feet|foot|inch|inches|miles?|pounds?|yards?|ounces?|gallons?|degrees|acres?|cents?|pints?|quarts?)\b", re.I)
CZAS = re.compile(r"^(?::\d\d)?\s*(?:a\.?m|p\.?m|o['’]clock)", re.I)


def liczby_en(t):
    """[(wartość, tekst, 'cyfry'|'slowo', pomiar lub godzina)]"""
    w = []
    for x in re.finditer(r"(?<![\w.])\$?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?:['’]?s\b|st\b|nd\b|rd\b|th\b)?", t):
        v = float(x.group(1).replace(",", "") + (x.group(2) or ""))
        po = t[x.end():]
        prz = bool(JEDN.match(po) or JEDN2.match(po) or CZAS.match(po) or re.match(r":\d\d|[A-Za-z]|\s*(?:x|by)\s*\d", po) or re.search(r"(?:size|['’:])\s*$", t[:x.start()], re.I) or x.group().endswith("s"))
        w.append((v, x.group(), "cyfry", prz))
    for x in EN_LICZBA.finditer(t):
        if re.match(r"[- ](?:hundred|thousand|million|billion|%s)" % "|".join(JED + DZ), t[x.end():], re.I) or re.search(r"(?:hundred|thousand|million)(?: and)? $", t[:x.start()], re.I):
            continue          # liczebnik złożony słownie: bez oceny
        v = EN_L[x.group(1).lower()] + EN_L[x.group(2).lower()] if x.group(1) else EN_L[x.group(3).lower()]
        w.append((float(v), x.group(), "slowo", bool(JEDN.match(t[x.end():]) or JEDN2.match(t[x.end():]) or CZAS.match(t[x.end():]))))
    return w


def liczby_pl(t):
    w = []
    for x in re.finditer(r"(?<![\w.,])\d{1,3}(?:[ \u00a0\u202f.]\d{3})+(?!\d)(?:,\d+)?|\d+(?:[.,]\d+)?", t):
        s = re.sub(r"[ \u00a0\u202f]", "", x.group())
        v = {float(re.sub(r"[.,]", "", s)), float(s.replace(",", ".")) if s.count(".") + s.count(",") <= 1 else -1.0}
        w.append((v, x.start(), x.end()))
    return w


def slownie(v, t):
    """Czy polskie liczebniki w tekście mogą oznaczać v (sprawdza rdzenie składników)."""
    if v != int(v) or v <= 0 or v >= 10000:
        return False
    v, cz = int(v), []
    if 1100 <= v < 2000 and v % 100 == 0 or v == 1500:
        cz.append(1000)
    if v >= 1000:
        cz.append(1000)
        if v // 1000 > 1:
            cz.append(v // 1000)
        v %= 1000
    if v >= 100:
        cz.append(v // 100 * 100)
        v %= 100
    if v > 20:
        cz.append(v // 10 * 10)
        v %= 10
    if v:
        cz.append(v)
    return all(re.search(r"(?:^|[^a-ząćęłńóśźż]|dziestu|dziesto|dzieści)(?:%s)" % RDZEN[c], t.lower()) for c in cz)


PRZELICZ = re.compile(r"\b(?:kilomet|metr|centymetr|kilogram|kilo\b|litr|stopni|cal[ie]|cm\b|kg\b|km\b|mln|mld|milion|miliard|tys)", re.I)


def rzymskie(t):
    w = set()
    for x in re.findall(r"\b[IVXL]+\b", t):
        n = [{"I": 1, "V": 5, "X": 10, "L": 50}[c] for c in x]
        w.add(float(sum(-a if a < b else a for a, b in zip(n, n[1:] + [0]))))
    return w


def zgodna(v, wpl):
    kand = {v, v + 12, v - 12, v % 100 if v >= 1900 else v, v + 1900, v + 2000, v / 1000, v / 1e6, v * 1000}
    return bool(kand & wpl)


STOP = set("""i mr mrs ms miss sir madam dr god lord jesus christ mom mum dad mommy daddy mama papa grandma grandpa aunt uncle monday tuesday wednesday thursday friday saturday sunday january february march
april may june july august september october november december christmas easter english american british french german spanish italian russian chinese japanese african european irish scottish polish latin
ok okay oh well yes no tv internet the a an and but so if it he she they we you my your his her their our this that these those what when where why how who which there here then than hell heaven
north south east west street avenue road university college school president king queen prince princess captain professor officer doctor father mother""".split())


def bez_ogonkow(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.replace("ł", "l").replace("Ł", "L")) if not unicodedata.combining(c)).lower()


def pasuje(n, wyrazy):
    """Czy któryś polski wyraz pisany wielką literą może być odmianą nazwy."""
    n = bez_ogonkow(n)
    r = n[:-1] if len(n) <= 4 and n[-1] in "aeiouy" else n if len(n) <= 3 else n[:max(3, len(n) - 2)]
    return any(w.startswith(r) or (len(r) >= 4 and w[:3] == r[:3] and difflib.SequenceMatcher(None, w, n).ratio() > 0.8) for w in wyrazy)


def nazwy_en(t):
    """[(nazwa, czy w środku zdania)]"""
    for x in re.finditer(r"\b[A-Z][a-z]+(?:[A-Z][a-z]+)?\b", t):
        przed = t[:x.start()].rstrip(" ")
        yield x.group(), bool(przed) and przed[-1] not in ".!?…:;\"“”„'‘’—–-(*[\n"


def wykryj(d):
    G = [g for g, x in enumerate(d.grupy) if x[0] and x[1]]
    # --- liczby
    for g in G:
        te, tp = d.ten(g), d.tpl(g)
        en, pl = liczby_en(te), liczby_pl(tp)
        if not en and not pl:
            continue
        wpl = set().union(*(x[0] for x in pl)) if pl else set()
        wpl |= rzymskie(tp)
        brak = [x for x in en if not zgodna(x[0], wpl) and not slownie(x[0], tp)]
        wen = {x[0] for x in en} | {float(EN_L[w.lower()]) for w in SLOWO.findall(te) if w.lower() in EN_L}
        zap = {c for v in wen for c in (v, v + 12, v - 12, v % 100, v + 1900, v + 2000)}
        wolne = [x for x in pl if not (x[0] & zap)]
        j, a = d.grupy[g][1][0], d.grupy[g][0]
        jedna = len(d.grupy[g][1]) == 1
        for v, s, rodz, prz in brak:
            miejsce = (j, wolne[0][1], wolne[0][2]) if wolne and jedna else (j, 0, len(d.pl[j][1]))
            dw = {"liczba_en": s, "liczby_pl_bez_odpowiednika": [tp[x[1]:x[2]] for x in wolne]}
            if rodz == "cyfry" and not prz and v == int(v) and not PRZELICZ.search(tp) and len(brak) == len(wolne) == 1 and jedna and d.pewna(g):
                d.wynik(NAZWA, "liczba_zmieniona", "N09", "POTWIERDZONY", "W EN jest %s, a w PL w tym miejscu inna liczba: %s" % (s, dw["liczby_pl_bez_odpowiednika"][0]), miejsce, a, waga="duza", dowody=dw)
            else:
                sila = "niska" if prz or rodz == "slowo" and not wolne and v <= 12 else "wysoka" if wolne else "srednia"
                d.wynik(NAZWA, "liczba_zmieniona" if wolne else "liczba_brak", "N09", "PODEJRZENIE", "Liczby %s z EN nie znaleziono w PL%s" % (s, " (możliwe przeliczenie jednostki lub godziny)" if prz else ""), miejsce, a, sila, dowody=dw)
        if wolne and not brak and jedna:
            for x in wolne:
                d.wynik(NAZWA, "liczba_dodana", "N09", "PODEJRZENIE", "Liczby z PL nie znaleziono w EN", (j, x[1], x[2]), a, "srednia")
    # --- nazwy
    srodek, male, gdzie = Counter(), Counter(w for _, t, _ in d.en for w in re.findall(r"\b[a-z]+\b", t)), defaultdict(set)
    for g, (a, b, _) in enumerate(d.grupy):
        for n, s in nazwy_en(d.ten(g)):
            srodek[n] += s
            gdzie[n].add(g)
    nazwy = {n for n in gdzie if srodek[n] and n.lower() not in STOP and not male[n.lower()] and len(n) >= 3}
    wyr = {g: [bez_ogonkow(w) for w in SLOWO.findall(d.tpl(g)) if w[:1].isupper()] for g in G}
    pelne = defaultdict(set)          # imię i nazwisko tej samej osoby
    for _, t, _ in d.en:
        for x in re.findall(r"\b[A-Z][a-z]+(?: [A-Z][a-z]+)+\b", t):
            cz = [q for q in x.split() if q.lower() not in STOP and len(q) >= 3]
            for q in cz:
                pelne[q] |= set(cz) - {q}
    formy = Counter(w for t in wyr.values() for w in t)
    for n in sorted(nazwy):
        gr = [g for g in sorted(gdzie[n]) if g in wyr]
        if len(gr) < 3:
            continue
        traf = {g: pasuje(n, wyr[g]) for g in gr}
        ud = sum(traf.values()) / len(gr)
        if ud < 0.2:
            continue          # nazwa przetłumaczona albo zastąpiona w całym dokumencie
        # literówka: rzadka forma podobna do nazwy, ale bez jej pełnego rdzenia
        b = bez_ogonkow(n)
        rdz = b[:-1] if b[-1] in "aeiouy" else b
        if len(n) >= 5:
            for g in gr:
                zle = [w for w in dict.fromkeys(wyr[g]) if w[:1] == b[:1] and formy[w] <= max(2, 0.1 * sum(traf.values())) and not w.startswith(rdz) and not (w.startswith(b[:-2]) and len(b) >= 6 and w[len(b) - 2:len(b)] not in (b[-1] + b[-2],))
                       and difflib.SequenceMatcher(None, w[:len(b)], b).ratio() >= 0.7 and not morf(w) and not any(w.startswith(bez_ogonkow(q)[:max(3, len(q) - 1)]) for q in nazwy if q != n)]
                if zle and not any(w.startswith(rdz) for w in wyr[g]):
                    j = d.grupy[g][1][0]
                    m = next((x for x in SLOWO.finditer(d.pl[j][1]) if bez_ogonkow(x.group()) == zle[0]), None)
                    d.wynik(NAZWA, "nazwa_znieksztalcona", "L08", "PODEJRZENIE", "Nazwa „%s” może być zniekształcona" % n, (j, m.start(), m.end()) if m else (j, 0, len(d.pl[j][1])), d.grupy[g][0], "wysoka", dowody={"nazwa_en": n, "w_pl": zle[:3]})
                    traf[g] = True
        chyb = []
        for g in gr:
            if traf[g]:
                continue
            te, j = d.ten(g), d.grupy[g][1][0]
            tu = {x for x, _ in nazwy_en(te)}
            obok = {x for k in (g - 1, g + 1) if 0 <= k < len(d.grupy) for x, _ in nazwy_en(d.ten(k))}
            wolne = [w for w in wyr[g] if not any(pasuje(q, [w]) for q in tu)]
            obce = [o for o in sorted(nazwy - tu) if len(o) >= 4 and any(w.startswith(bez_ogonkow(o)[:max(4, len(o) - 1)]) for w in wolne)]
            czesc = any(pasuje(q, wyr[g]) for q in pelne[n])
            if obce and not czesc:
                d.wynik(NAZWA, "nazwa_zamieniona", "L08", "PODEJRZENIE", "W EN jest „%s”, a w PL inna nazwa z tego dokumentu" % n, (j, 0, len(d.pl[j][1])), d.grupy[g][0], "srednia" if set(obce) <= obok else "wysoka", "duza", dowody={"nazwa_en": n, "w_pl": obce[:3]})
            elif not czesc:
                chyb.append(g)
        if chyb and ud < 0.6:
            g = chyb[0]
            j = d.grupy[g][1][0]
            d.wynik(NAZWA, "nazwa_niespojna", "L08", "PODEJRZENIE", "Nazwa „%s” ma w PL rozpoznawalną formę tylko w %d z %d miejsc" % (n, sum(traf.values()), len(gr)), (j, 0, len(d.pl[j][1])), d.grupy[g][0], "srednia",
                    dowody={"nazwa_en": n, "linie_pl_bez_nazwy": [d.pl[d.grupy[x][1][0]][0] for x in chyb]})
            continue
        for g in chyb:
            j = d.grupy[g][1][0]
            d.wynik(NAZWA, "nazwa_brak", "L08", "PODEJRZENIE", "Nazwy „%s” nie ma w odpowiadającym fragmencie PL; może ją zastępować zaimek" % n, (j, 0, len(d.pl[j][1])), d.grupy[g][0], "niska", waga="mala", dzialanie="TYLKO_INFORMACJA", dowody={"nazwa_en": n})
