#!/usr/bin/env python3
"""Wspólna część detektorów: odczyt plików, dopasowanie EN–PL, podział na mowę i narrację, format wyniku.

Tylko odczyt. Moduł nie zapisuje żadnego pliku. Numery linii liczone są od 1, pozycje znaków od 0 (koniec wyłączny).
"""
import collections, functools, hashlib, json, math, os, re, statistics, unicodedata

WERSJA_FORMATU = "1.0"
STATUSY = ("POTWIERDZONY", "PODEJRZENIE")
SILY = ("wysoka", "srednia", "niska")
DZIALANIA = ("POPRAWKA_LLM", "UZUPELNIENIE_LLM", "USTAL_NARRATORA", "PONOWNE_TLUMACZENIE_AKAPITU", "TYLKO_INFORMACJA")
SLOWO = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")

try:
    import morfeusz2
    _M = morfeusz2.Morfeusz(generate=True)
except ImportError:
    _M = None


class BrakMorfeusza(RuntimeError):
    pass


@functools.lru_cache(maxsize=200000)
def morf(w):
    """Analizy wyrazu jako krotki (od, do, forma, lemat, tag). Pusta krotka oznacza wyraz nieznany SGJP."""
    if _M is None:
        raise BrakMorfeusza("Brak modułu morfeusz2: pip install morfeusz2")
    r = [(a, b, x[0], x[1].split(":")[0], x[2]) for a, b, x in _M.analyse(w)]
    return () if not r or any(t[4] == "ign" for t in r) else tuple(r)


@functools.lru_cache(maxsize=20000)
def odmiana(lemat):
    return tuple((x[0], x[2]) for x in _M.generate(lemat)) if _M else ()


def czytaj(p):
    """Zwraca (tekst, kodowanie, sha256 bajtów)."""
    with open(p, "rb") as f:
        b = f.read()
    import codecs
    for bom,k in ((codecs.BOM_UTF32_LE,"utf-32-le"),(codecs.BOM_UTF32_BE,"utf-32-be"),(codecs.BOM_UTF16_LE,"utf-16-le"),(codecs.BOM_UTF16_BE,"utf-16-be")):
        if b.startswith(bom):
            return b[len(bom):].decode(k,errors="strict"),k,hashlib.sha256(b).hexdigest()
    for k in ("utf-8-sig", "cp1250" if str(p).lower().endswith(" pl.txt") else "cp1252"):
        try:
            return b.decode(k), k, hashlib.sha256(b).hexdigest()
        except UnicodeDecodeError:
            pass
    return b.decode("utf-8", errors="replace"), "utf-8 z błędami", hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------- mowa i narracja
PARY = {"„": "”“\"", "“": "”", "«": "»", "»": "«"}


def mowa(t):
    """Zwraca (maska, pewne). maska[i] = True, gdy znak należy do wypowiedzi. Niedomknięty cudzysłów daje pewne=False."""
    m, i, pewne = [False] * len(t), 0, True
    poc = len(t) - len(t.lstrip())
    if re.match(r"(?:[–—-]|--)\s|[–—]\S", t[poc:]):
        # dialog od pauzy: wypowiedź, a po kolejnej pauzie wtrącenie narratora pisane małą literą
        granice = [x.end() for x in re.finditer(r"[\s,](?:[–—-]|--)\s", t[poc + 1:])]
        kaw = [poc] + [poc + 1 + g for g in granice] + [len(t)]
        w_mowie = True
        for n, (a, b) in enumerate(zip(kaw, kaw[1:])):
            if n:
                w_mowie = not w_mowie
                if not w_mowie and not t[a:a + 1].islower():
                    pewne = False
            for j in range(a, b):
                m[j] = w_mowie
        return m, pewne
    while i < len(t):
        c = t[i]
        kon = PARY.get(c) or ('"' if c == '"' else None)
        if not kon or (c == "“" and "„" in t[:i] and "”" not in t):
            i += 1
            continue
        j = next((k for k in range(i + 1, len(t)) if t[k] in kon), None)
        if j is None:
            for k in range(i, len(t)):
                m[k] = True
            return m, False
        for k in range(i, j + 1):
            m[k] = True
        i = j + 1
    return m, pewne


def narracja(t):
    """Tekst z wypowiedziami zamienionymi na spacje (pozycje znaków bez zmian) i informacja o pewności podziału."""
    m, p = mowa(t)
    return "".join(" " if x else c for c, x in zip(t, m)), p


# ---------------------------------------------------------------- zdania
SKROT = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|vs|etc|np|tzn|tzw|itd|itp|dr|prof|ul|godz|nr|ok|p|a|m)\.$", re.I)


def zdania(t):
    """Lista (początek, koniec) zdań."""
    w, a = [], 0
    for x in re.finditer(r"[.!?…]+[\"”“»«'’)\]]*\s+", t):
        if SKROT.search(t[a:x.end()].rstrip()) or not re.match(r"[\"„“”«»'‘(\[–—-]*\s*[^\W_]", t[x.end():]) or re.match(r"[a-ząćęłńóśźż]", t[x.end():]):
            continue
        w.append((a, a + len(t[a:x.end()].rstrip())))
        a = x.end()
    if t[a:].strip():
        w.append((a, len(t.rstrip())))
    return w


# ---------------------------------------------------------------- dopasowanie
def _kotwice(t):
    k = collections.Counter("#" + x for x in re.findall(r"\d+", t))
    for x in re.finditer(r"\b[A-Z][a-zżźćńółęąś]{2,}", t):
        k["@" + x.group()[:4].lower()] += 1
    k["?"] = min(4, t.count("?"))
    k["!"] = min(4, t.count("!"))
    return k


EN_STOP = set("""the and for with that this was were are you your his her its our their they them she him not but have has had did does what when where who why how all any can could would should will from into
about there here then than just been being out off over some one don didn isn wasn aren weren couldn wouldn shouldn won doesn haven hasn hadn ain more most very too also only even still get got""".split())


def _proste(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower().replace("ł", "l")) if not unicodedata.combining(c))


def rdzenie_en(t):
    """Rdzenie treściowych słów angielskich, bez powtórzeń, w kolejności."""
    return list(dict.fromkeys(w[:6] for w in re.findall(r"[a-z]{3,}", t.lower().replace("’", "'")) if w not in EN_STOP))


def rdzenie_pl(t):
    """Początki polskich wyrazów bez znaków diakrytycznych, o długości 3-5."""
    w = {x for x in re.findall(r"[a-z]{3,}", _proste(t))}
    return {x[:k] for x in w for k in (3, 4, 5) if len(x) >= k and (k == 5 or len(x) <= k + 2)}


@functools.lru_cache(maxsize=1)
def slownik():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "slownik_en_pl.json")
    if not os.path.isfile(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return {k: frozenset(v) for k, v in json.load(f)["slownik"].items()}


def pokrycie(en, pl):
    """(słowa EN znane słownikowi, z tego mające odpowiednik w PL)."""
    P, S = rdzenie_pl(pl), slownik()
    z = [w for w in rdzenie_en(en) if w in S]
    return len(z), sum(not S[w].isdisjoint(P) for w in z)


def _dopasuj_ref(en, pl, skala=None, pasmo=80):
    """Dopasowanie monotoniczne list tekstów. Zwraca [(indeksy EN, indeksy PL, koszt)]. Długości i kotwice, bez modelu."""
    n, m = len(en), len(pl)
    if not n or not m:
        return [((i,), (), 6.0) for i in range(n)] + [((), (j,), 6.0) for j in range(m)]
    le, lp = [len(x) for x in en], [len(x) for x in pl]
    skala = skala or min(1.6, max(0.7, sum(lp) / max(1, sum(le))))
    ke, kp = [_kotwice(x) for x in en], [_kotwice(x) for x in pl]
    RUCHY = ((1, 1, 0.0), (1, 0, 5.5), (0, 1, 5.5), (2, 1, 2.6), (1, 2, 2.6), (3, 1, 4.2), (1, 3, 4.2), (2, 2, 4.0))
    pasmo = max(pasmo, abs(n - m) + 40)

    SE, SP = [0], [0]
    for x in le:
        SE.append(SE[-1] + x)
    for x in lp:
        SP.append(SP[-1] + x)

    S = slownik()
    zn = [[S[w] for w in rdzenie_en(x) if w in S][:60] for x in en]
    rp = [rdzenie_pl(x) for x in pl]

    @functools.lru_cache(maxsize=None)
    def maska(i, j):
        B, w = rp[j], 0
        for q, x in enumerate(zn[i]):
            if not x.isdisjoint(B):
                w |= 1 << q
        return w

    def leks(i, j, a, b):
        """Zysk z odpowiedników słownikowych (dodatni = fragmenty mówią o tym samym)."""
        traf = wsz = 0
        for q in range(i, i + a):
            m = 0
            for r in range(j, j + b):
                m |= maska(q, r)
            traf += bin(m).count("1")
            wsz += len(zn[q])
        return max(-4.0, min(5.0, 1.0 * traf - 0.5 * (wsz - traf)))

    @functools.lru_cache(maxsize=None)
    def suma(strona, i, ile):
        k = ke if strona == 0 else kp
        c = dict(k[i])
        for q in range(i + 1, i + ile):
            for x, v in k[q].items():
                c[x] = c.get(x, 0) + v
        return c, sum(c.values())

    def koszt(i, j, a, b):
        x, y = SE[i + a] - SE[i], SP[j + b] - SP[j]
        z = math.log((y + 4) / (x * skala + 4)) / math.sqrt(0.035 + 3.0 / (x + 8))
        if z * z / 2 > 9 and a + b > 2:
            return 9.0
        A, sa = suma(0, i, a)
        B, sb = suma(1, j, b)
        wsp = sum(min(v, B[k]) for k, v in A.items() if k in B)
        roz = sa + sb - 2 * wsp
        return min(12.0, z * z / 2) - min(3.0, 0.9 * wsp) + min(2.5, 0.35 * roz) - leks(i, j, a, b)

    INF = float("inf")
    D = [dict() for _ in range(n + 1)]
    D[0][0] = (0.0, None)
    for i in range(n + 1):
        sr = i * m / n
        for j in range(max(0, int(sr - pasmo)), min(m, int(sr + pasmo)) + 1):
            naj = D[i].get(j, (INF, None))
            for a, b, kara in RUCHY:
                if i < a or j < b:
                    continue
                p = D[i - a].get(j - b)
                if p is None:
                    continue
                if a and b:
                    c = p[0] + kara + koszt(i - a, j - b, a, b)
                else:
                    c = p[0] + kara + min(2.0, (le[i - 1] if a else lp[j - 1]) / 200)
                if c < naj[0]:
                    naj = (c, (a, b))
            if naj[0] < INF:
                D[i][j] = naj
    w, i, j = [], n, m
    while i or j:
        c, (a, b) = D[i][j]
        w.append((tuple(range(i - a, i)), tuple(range(j - b, j)), c - D[i - a][j - b][0]))
        i, j = i - a, j - b
    return w[::-1]


class Dokument:
    """Para EN–PL z dopasowanymi liniami. Detektory tylko z niej czytają."""

    def __init__(self, en, pl, nazwa="", pamiec=None):
        self.nazwa, self.en_tekst, self.pl_tekst, self.pamiec = nazwa, en, pl, pamiec
        self.en, self.pl = self._linie(en), self._linie(pl)
        self.grupy = dopasuj([x[1] for x in self.en], [x[1] for x in self.pl])
        self.gr_pl, self.gr_en = {}, {}
        for g, (a, b, _) in enumerate(self.grupy):
            for i in a:
                self.gr_en[i] = g
            for j in b:
                self.gr_pl[j] = g
        r = [math.log(len(self.tpl(g)) / len(self.ten(g))) for g in range(len(self.grupy)) if len(self.ten(g)) >= 80 and self.tpl(g)]
        self.srodek = statistics.median(r) if len(r) >= 8 else 0.05
        self.rozrzut = max(0.08, 1.4826 * statistics.median(abs(x - self.srodek) for x in r)) if len(r) >= 8 else 0.15
        pewnych = sum(self.pewna(g) for g in range(len(self.grupy)))
        self.jakosc = round(pewnych / max(1, len(self.grupy)), 3)
        self.wyniki = []

    @staticmethod
    def _linie(t):
        w, poz = [], 0
        for n, l in enumerate(t.split("\n"), 1):
            c = l.rstrip("\r")
            if c.strip():
                w.append((n, c, poz))
            poz += len(l) + 1
        return w

    def ten(self, g):
        return "\n".join(self.en[i][1] for i in self.grupy[g][0])

    def tpl(self, g):
        return "\n".join(self.pl[j][1] for j in self.grupy[g][1])

    def z(self, g):
        """Odchylenie długości PL/EN od typowej dla tego dokumentu; ujemne = PL za krótki."""
        x, y = len(self.ten(g)), len(self.tpl(g))
        return (math.log((y + 1) / (x + 1)) - self.srodek) / math.sqrt(self.rozrzut ** 2 + 4.0 / (x + 8)) if x and y else 0.0

    def pewna(self, g):
        """Para 1–1 o typowej długości, z sąsiadami również 1–1."""
        def jeden(k):
            return not 0 <= k < len(self.grupy) or (len(self.grupy[k][0]) == len(self.grupy[k][1]) == 1)
        return jeden(g) and jeden(g - 1) and jeden(g + 1) and self.grupy[g][2] < 3.0

    def wynik(self, detektor, typ, kategoria, status, powod, pl=None, en=(), sila=None, waga="srednia", dzialanie="POPRAWKA_LLM", sugestia=None, dowody=None):
        """pl = (indeks linii, początek, koniec) albo None. en = indeksy linii EN."""
        assert status in STATUSY and dzialanie in DZIALANIA and (sila in SILY) == (status == "PODEJRZENIE")
        P = None
        if pl:
            n, t, poz = self.pl[pl[0]]
            P = {"linia": n, "od": pl[1], "do": pl[2], "od_pliku": poz + pl[1], "fragment": t[pl[1]:pl[2]]}
        E = [{"linia": self.en[i][0], "tekst": self.en[i][1]} for i in en]
        klucz = json.dumps([detektor, typ, P and [P["linia"], P["od"], P["fragment"]], [x["linia"] for x in E], powod], ensure_ascii=False)
        self.wyniki.append({"id": hashlib.sha256(klucz.encode()).hexdigest()[:12], "detektor": detektor, "typ": typ, "kategoria": kategoria,
                            "status": status, "sila": sila, "waga": waga, "powod": powod, "pl": P, "en": E, "dzialanie": dzialanie,
                            "sugestia": sugestia, "dowody": dowody or {}})

    def en_linii(self, j):
        """Indeksy linii EN odpowiadających linii PL."""
        return self.grupy[self.gr_pl[j]][0]

def dopasuj(en, pl, skala=None, pasmo=80):
    import sys
    if os.environ.get("SCALITRE_FAST_ALIGN") == "0":
        return _dopasuj_ref(en, pl, skala, pasmo)
    try:
        from fast_align import align
    except ImportError:
        return _dopasuj_ref(en, pl, skala, pasmo)
    return align(en, pl, skala, pasmo, sys.modules[__name__])