"""Rodzaj gramatyczny narratora w 1. osobie (G01). Przewaga form w PL nigdy nie jest dowodem płci."""
import re
from rdzen import SLOWO, morf, narracja, odmiana, zdania

NAZWA = "narrator"
K = r"(?:woman|girl|lady|mother|mom|mum|wife|daughter|sister|widow|housewife|waitress|actress|bride)"
M = r"(?:man|guy|boy|gentleman|father|dad|husband|son|brother|widower|waiter|bachelor|groom)"
WZ = [re.compile(r"\bI(?:['’]m| am| was|['’]ve been| have been| had been)\s+(?:(?:just|only|still|already|now|once)\s+)?(?:a|an|the|her|his|your|their)\s+(?:[\w-]+\s+){0,3}?(?P<x>%s|%s)\b(?!['’]s)" % (K, M), re.I),
      re.compile(r"\bas\s+(?:a|an|her|his|your|their)\s+(?:[\w-]+\s+){0,2}?(?P<x>%s|%s),?\s+I\b(?!['’]s)" % (K, M), re.I)]
WYKL = re.compile(r"\b(?:not|never|if|like|wish|wished|pretend\w*|dream\w*|imagin\w*|as though|as if|told|thought|said)\b|n['’]t\b", re.I)
ANAT = re.compile(r"\bmy\s+(?:[\w-]+\s+)?(?P<x>pussy|clit|clitoris|cunt|vagina|womb|cock|dick|penis|balls|erection|beard)\b", re.I)
AN_K = {"pussy", "clit", "clitoris", "cunt", "vagina", "womb"}
SEKCJA = re.compile(r"^\W*(?:(?:chapter|part|prologue|epilogue)\b.*|(?:[*#~=_\-–—•]\s*){3,}|.{0,30}\bPOV\b.{0,10}|[*#~=]+)\W*$", re.I)
OPIS = {"K": "żeński", "M": "męski"}


def formy(t, nar):
    """Formy 1. osoby l.poj. z rodzajem: [(od, do, forma, K/M)]. Szuka tylko w narracji."""
    w = [(x.group(), x.start(), x.end()) for x in SLOWO.finditer(nar)]
    for i, (s, a, b) in enumerate(w):
        l = s.lower()
        if re.search(r"(?:ł|ła)(?:m|em|bym)$|(?:winienem|winnam)$", l):
            r = morf(l)
            tagi = [x[4] for x in r]
            if any(x.startswith(("aglt:sg:pri", "praet", "winien")) for x in tagi) and not any(x.startswith("subst") for x in tagi):
                pr = [x.split(":") for x in tagi if x.startswith(("praet:sg", "winien:sg"))]
                rodz = {("K" if "f" in x[2].split(".") else "M" if "m1" in x[2].split(".") else "?") for x in pr}
                if len(rodz) == 1 and rodz <= {"K", "M"}:
                    yield a, b, s, rodz.pop()
        if l == "jestem":
            for k in range(i + 1, min(i + 4, len(w))):
                if re.search(r"[,.;:!?–—\n]", nar[w[k - 1][2]:w[k][1]]):
                    break
                r = [x[4].split(":") for x in morf(w[k][0].lower())]
                adj = [x for x in r if x[0] in ("adj", "ppas", "pact") and x[1] == "sg" and "nom" in x[2].split(".")]
                if adj and len(adj) == len([x for x in r if x[0] != "adja"]) or (adj and all(x[0] in ("adj", "ppas", "pact") for x in r)):
                    rodz = {("K" if "f" in x[3].split(".") else "M" if "m1" in x[3].split(".") else "?") for x in adj}
                    if len(rodz) == 1 and rodz <= {"K", "M"}:
                        yield w[k][1], w[k][2], w[k][0], rodz.pop()
                    break
                if not all(x[0] in ("adv", "part", "conj") for x in r):
                    break


def zamien(forma, cel):
    """Ta sama forma w drugim rodzaju, tylko gdy Morfeusz daje jedną odpowiedź."""
    kon = re.search(r"(bym|em|m)$", forma.lower())
    wyn = set()
    for x in morf(forma.lower()):
        tag = x[4].split(":")
        if tag[0] == "praet" and tag[1] == "sg" and kon:
            for f, t in odmiana(x[3]):
                q = t.split(":")
                if q[0] == "praet" and q[1] == "sg" and ("f" if cel == "K" else "m1") in q[2].split(".") and q[3:4] == tag[3:4] and "agl" not in q:
                    wyn.add(f + ("bym" if kon.group() == "bym" else "m" if cel == "K" else "em"))
        elif tag[0] in ("adj", "ppas", "pact") and tag[1] == "sg" and "nom" in tag[2].split("."):
            for f, t in odmiana(x[3]):
                q = t.split(":")
                if q[0] == tag[0] and q[1] == "sg" and "nom" in q[2].split(".") and ("f" if cel == "K" else "m1") in q[3].split(".") and q[4:] == tag[4:]:
                    wyn.add(f)
    if len(wyn) != 1:
        return None
    s = wyn.pop()
    return s.capitalize() if forma[:1].isupper() else s


def dowody_en(d):
    """[(indeks linii EN, K/M, cytat, 'mocny'|'anatomia')] z narracji angielskiej."""
    w = []
    for i, (_, t, _) in enumerate(d.en):
        nar, pewne = narracja(t)
        if not pewne:
            continue
        for a, b in zdania(nar):
            s = nar[a:b]
            for wz in WZ:
                for x in wz.finditer(s):
                    if not WYKL.search(s[:x.end()]) and not re.match(r"\s+(?:who|whose|that)\b", s[x.end():]):
                        w.append((i, "K" if re.fullmatch(K, x.group("x"), re.I) else "M", x.group(), "mocny"))
            for x in ANAT.finditer(s):
                w.append((i, "K" if x.group("x").lower() in AN_K else "M", x.group(), "anatomia"))
    return w


def z_pamieci(d, linia):
    """Płeć narratora z CHARACTER_MEMORY.json (sekcja 'dane'); akapit = numer niepustej linii EN."""
    p = (d.pamiec or {}).get("dane") or {}
    pewne = ("potwierdzony", "zatwierdzony_przez_uzytkownika")
    ob = lambda z: z["od"] <= linia and (z["do"] is None or linia <= z["do"])
    for n in p.get("narratorzy", []):
        if n.get("status") in pewne and n.get("osoba") == 1 and ob(n["zakres"]):
            q = {f["wartosc"] for f in p.get("fakty", []) if f["typ"] == "plec" and f["postacie"] == [n["postac"]] and f["status"] in pewne and ob(f["zakres"])}
            if len(q) == 1:
                return {"kobieta": "K", "mezczyzna": "M"}.get(q.pop())
    return None


def wykryj(d):
    sek, nr = [], 0
    for _, t, _ in d.en:
        nr += bool(SEKCJA.match(t))
        sek.append(nr)
    dow = dowody_en(d)
    wg = {}
    for j, (_, t, _) in enumerate(d.pl):
        en = d.en_linii(j)
        nar, pewne = narracja(t)
        if not pewne or not en or not re.search(r"\bI\b|\b[Mm]y\b|\b[Mm]e\b", " ".join(narracja(d.en[i][1])[0] for i in en)):
            continue
        F = list(formy(t, nar))
        for a, b in zdania(nar):
            w = [f for f in F if a <= f[0] < b]
            if {f[3] for f in w} == {"K", "M"}:
                d.wynik(NAZWA, "sprzeczne_formy_w_zdaniu", "G01", "PODEJRZENIE", "W jednym zdaniu narracji są formy żeńskie i męskie 1. osoby", (j, w[0][0], w[-1][1]), en, "wysoka", "duza", "USTAL_NARRATORA",
                        dowody={"formy": [{"forma": f[2], "od": f[0], "rodzaj": f[3]} for f in w], "poprawny_rodzaj": None})
        for f in F:
            wg.setdefault(sek[en[0]], []).append((j, en) + f)
    for s, F in wg.items():
        D = [x for x in dow if sek[x[0]] == s]
        mocne, anat = {x[1] for x in D if x[3] == "mocny"}, {x[1] for x in D if x[3] == "anatomia"}
        kier = mocne if len(mocne) == 1 else anat if not mocne and len(anat) == 1 else set()
        if len(mocne | anat) == 2:
            kier = set()
        n = {r: sum(f[5] == r for f in F) for r in "KM"}
        for j, en, a, b, fo, r in F:
            p = z_pamieci(d, en[0] + 1)
            if p:
                if p != r:
                    d.wynik(NAZWA, "rodzaj_sprzeczny_z_pamiecia", "G01", "POTWIERDZONY", "Forma ma rodzaj %s, a pamięć postaci wskazuje %s" % (OPIS[r], OPIS[p]), (j, a, b), en, waga="duza", sugestia=zamien(fo, p),
                            dowody={"zrodlo": "CHARACTER_MEMORY.json", "poprawny_rodzaj": p})
                continue
            if kier and r not in kier:
                c = next(iter(kier))
                x = min((x for x in D if x[1] == c), key=lambda x: (x[3] != "mocny", abs(x[0] - en[0])))
                dal = abs(x[0] - en[0])
                blisko = x[3] == "mocny" and abs(x[0] - en[0]) <= 3
                cyt = {"linia_en": d.en[x[0]][0], "cytat": x[2], "rodzaj_dowodu": x[3]}
                if blisko:
                    d.wynik(NAZWA, "rodzaj_sprzeczny_z_EN", "G01", "POTWIERDZONY", "Narrator określa siebie w EN („%s”), a forma ma rodzaj %s" % (x[2], OPIS[r]), (j, a, b), en, waga="duza", sugestia=zamien(fo, c),
                            dowody={"poprawny_rodzaj": c, "dowod_en": cyt})
                else:
                    d.wynik(NAZWA, "rodzaj_sprzeczny_z_EN", "G01", "PODEJRZENIE", "Przesłanka z EN („%s”) wskazuje rodzaj %s, ale narrator mógł się zmienić" % (x[2], OPIS[c]), (j, a, b), en, "niska" if dal > 200 else "srednia" if dal > 40 or x[3] != "mocny" else "wysoka", "duza", "USTAL_NARRATORA",
                            sugestia=zamien(fo, c), dowody={"proponowany_rodzaj": c, "dowod_en": cyt})
        if n["K"] and n["M"] and not kier and not z_pamieci(d, F[0][1][0] + 1):
            j, en, a, b, fo, r = F[0]
            d.wynik(NAZWA, "mieszany_rodzaj_w_sekcji", "G01", "PODEJRZENIE", "Narracja 1. osoby ma formy żeńskie (%d) i męskie (%d), a w EN nie znaleziono jednoznacznego dowodu" % (n["K"], n["M"]), (j, a, b), en, "srednia", "duza", "USTAL_NARRATORA",
                    dowody={"poprawny_rodzaj": None, "linie_zenskie": sorted({d.pl[f[0]][0] for f in F if f[5] == "K"}), "linie_meskie": sorted({d.pl[f[0]][0] for f in F if f[5] == "M"}),
                            "sprzeczne_dowody_en": [{"linia_en": d.en[x[0]][0], "cytat": x[2]} for x in D][:10]})
