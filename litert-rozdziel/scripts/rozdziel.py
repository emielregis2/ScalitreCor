#!/usr/bin/env python3
"""Rozdziela przetlumaczone pliki scalenia ("... pl.txt") na pliki oryginalne z koncowka " pl".

Wejscie (w katalogu):  NazwaKatalogu_spis_scalenia.txt  oraz  NazwaKatalogu_all_N pl.txt  (lub NazwaKatalogu_all pl.txt)
Wyjscie: "<oryginalna angielska nazwa> pl.txt" dla kazdego pliku ze spisu.
Granice wyznaczaja znaczniki  =====[[N|Nazwa]]=====  - liczy sie tylko numer N; nazwe w znaczniku DeepL mogl przetlumaczyc.
Dodatkowo sklada przetlumaczone czesci duzych plikow (Nazwa_1 pl.txt, Nazwa_2 pl.txt, ...) w jeden plik "Nazwa pl.txt"
na podstawie sekcji "Pliki podzielone" ze spisu.

Po KONTROLI kompletnosci (kazdy plik ze spisu ma zapisany, niepusty wynik "pl" bez znacznikow, bez petli tlumaczenia
(dlugi ciag tego samego znaku, ktorego nie ma w oryginale), bez pominietych akapitow (mniej linii z trescia niz w oryginale)
i bez podejrzanie malego rozmiaru, brak ostrzezen) przenosi angielskie oryginaly do podkatalogu "org", a pliki techniczne KASUJE: pliki scalenia
(_all_N.txt) i ich tlumaczenia (_all_N pl.txt), czesci duzych plikow i ich tlumaczenia, spis oraz archiwa .zip (tylko gdy
zawieraja wylacznie tlumaczenia z tej partii). Raport naprawy zostaje w org. Wynik: w katalogu glownym tylko tlumaczenia,
w org tylko oryginaly. Flagi: --zachowaj-techniczne (pliki techniczne do org zamiast kasowania), --tylko-sprzatanie
(sama kontrola i sprzatanie dla katalogu rozdzielonego wczesniej, bez rozdzielania).
Pojedyncze znaki zastepcze U+FFFD w tlumaczeniu (uszkodzone przez DeepL) sa usuwane z wyniku automatycznie, z raportem
(do --max-fffd na plik; wiecej = ostrzezenie bez usuwania). Przetlumaczone pliki zrodlowe nie sa zmieniane.

Brakujace przetlumaczone pliki skrypt sam wypakowuje z archiwum .zip lezacego w katalogu (np. "DeepL Translations ... .zip"),
tylko te brakujace, bez nadpisywania; wylaczenie: --bez-zip.

Uzycie:  python rozdziel.py "C:\\sciezka\\KATALOG" [--nie-nadpisuj] [--bez-org] [--bez-zip] [--max-fffd 10]
                                                         [--zachowaj-techniczne] [--tylko-sprzatanie] [--min-ciag 60]
                                                         [--bez-poprawek] [--tylko-poprawki [--sucho]]
                                                         [--bez-kontroli-akapitow]
"""
import os, re, sys, argparse, shutil, collections, json, hashlib, tempfile

MARK = re.compile(r"^[\s=\-_*#~]*\[\[\s*(\d+)\s*(?:\|[^\]\n]*)?\]\][\s=\-_*#~]*$")


try:  # nazwy plikow z polskimi znakami nie moga wywrocic wypisywania na konsole
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

KODOWANIE = {}   # sciezka -> uzyte kodowanie
PRZERWY = {}     # nazwa czesci -> liczba pustych linii miedzy ta czescia a poprzednia (ze spisu)
ROZJAZD_LINII = {}  # wynik -> metryki niezlozonych linii
SCALONE_OK = {}   # nazwa wyniku -> liczba krotkich koncowek zdan, ktore DeepL doklejil do poprzedniej linii (zaakceptowane, tresc zachowana)
PLAN_DZIEL = {}  # nazwa oryginalu -> [(indeks linii oryginalu, liczba kawalkow)] - dlugie linie podzielone przy scalaniu (ze spisu)
PLAN_ODSTEPY = {}  # nazwa oryginalu -> {indeks linii: napis 's'/'q' dlugosci k-1} - sposob laczenia kawalkow (s = spacja, q = bez niczego)
WIRT = {}        # nr znacznika -> (nazwa duzego pliku, nr czesci, liczba czesci, przerwa) - czesci duzych plikow pakowane do serii razem z malymi (ze spisu)
WIRT_CZESCI = {}  # nazwa duzego pliku -> [nr znacznikow jego czesci w kolejnosci]
POLSKIE = re.compile("[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")
# typowe slady UTF-8 odczytanego jako cp1250/cp1252 oraz znak zastepczy
ZEPSUTE = re.compile("Ä…|Ä™|Ä‡|Å‚|Å„|Å›|Åº|Å¼|Ăł|Ã³|\ufffd")


STAGING = "_nowe_tlumaczenia"      # katalog etapowania: nowe wyniki (przy ponownym tlumaczeniu) przechodza tu WSZYSTKIE etapy i zastepuja stare dopiero po sukcesie


KONTROLA_STAN = "_triplex_kontrola.json"


def zapisz_stan_kontroli(d, spis_path, stan, problemy=(), weryfikacja=(), tolerowane=()):
    """Atomowy, trwaly stan rekonstrukcji; sprzatanie nie moze go pominac."""
    data = {"wersja": 1, "spis": os.path.basename(spis_path),
            "sha256_spisu": hashlib.sha256(open(spis_path, "rb").read()).hexdigest(),
            "stan": stan, "problemy": list(problemy), "weryfikacja": list(weryfikacja),
            "scalone_ok": dict(SCALONE_OK), "tolerowane": list(tolerowane)}
    fd, tmp = tempfile.mkstemp(prefix=".triplex_kontrola_", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, os.path.join(d, KONTROLA_STAN))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def sprawdz_stan_kontroli(d, spis_path):
    p = os.path.join(d, KONTROLA_STAN)
    if not os.path.isfile(p):
        # Starszy przebieg bez trwalego potwierdzenia nie moze sprzatac
        # aktywnego spisu: rozdziel jeszcze raz z plikow zbiorczych.
        if os.path.normcase(os.path.dirname(spis_path)) == os.path.normcase(d):
            return ["brak trwalego potwierdzenia poprawnej rekonstrukcji; uruchom ROZDZIEL ponownie"]
        return []
    try:
        with open(p, encoding="utf-8") as fh:
            st = json.load(fh)
        if st.get("wersja") != 1 or st.get("sha256_spisu") != hashlib.sha256(open(spis_path, "rb").read()).hexdigest():
            return ["stan kontroli nie pasuje do aktualnego spisu; uruchom ROZDZIEL ponownie"]
        if st.get("stan") not in ("ready", "done") or st.get("problemy") or st.get("tolerowane"):
            return ["rekonstrukcja niepotwierdzona; ponownie przetlumacz wadliwe serie i uruchom ROZDZIEL"] + list(st.get("problemy", []))
        SCALONE_OK.update(st.get("scalone_ok", {}))
        return []
    except (OSError, ValueError, TypeError):
        return ["nieczytelny stan kontroli; uruchom ROZDZIEL ponownie"]


def czytaj(path):
    """Odczyt z wykrywaniem kodowania: UTF-16 (BOM) -> UTF-8 (z BOM lub bez) -> awaryjnie cp1250."""
    raw = open(path, "rb").read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        enc, txt = "utf-16", raw.decode("utf-16")
    else:
        try:
            enc, txt = "utf-8", raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            enc, txt = "cp1250", raw.decode("cp1250", errors="replace")
    KODOWANIE[path] = enc
    return txt.replace("\r\n", "\n")


def napraw_fffd(tekst, etykieta, max_n, naprawy, nazwy=None, zrodlo=None):
    """Usuwa pojedyncze znaki zastepcze U+FFFD (uszkodzone przez DeepL) z tlumaczenia i zapisuje w 'naprawy', gdzie to zrobiono.
    Gdy w jednym pliku jest ich wiecej niz max_n (wyglada to na systemowe uszkodzenie kodowania, a nie pojedynczy artefakt),
    niczego nie usuwa - sprawdz_pl zglosi wtedy ostrzezenie i przenoszenie do org zostanie wstrzymane. max_n = 0 wylacza usuwanie."""
    n = tekst.count("\ufffd")
    if n == 0 or n > max_n:
        return tekst
    wyn, cur, start = [], None, 0
    for i, line in enumerate(tekst.split("\n"), 1):
        m = MARK.match(line)
        if m:
            cur, start = int(m.group(1)), i
        if "\ufffd" in line:
            naprawy.append({"plik": etykieta, "linia": i, "nr": cur, "nazwa": (nazwy or {}).get(cur),
                            "wynik_linia": (i - start - 1) if cur is not None else None,
                            "ile": line.count("\ufffd"), "zrodlo": zrodlo})
            line = line.replace("\ufffd", "")
        wyn.append(line)
    return "\n".join(wyn)


def sprawdz_pl(nazwa, path, tekst, problemy):
    """Ostrzega, gdy polskie znaki w przetlumaczonym pliku wygladaja na zepsute lub ich brak."""
    if KODOWANIE.get(path) == "cp1250":
        problemy.append("%s: odczytano jako cp1250 (nie UTF-8) - sprawdz polskie znaki" % nazwa)
    if ZEPSUTE.search(tekst):
        problemy.append("%s: wykryto zepsute polskie znaki (np. Å‚, Ä…, U+FFFD) - plik nie jest poprawnym UTF-8" % nazwa)
    elif not POLSKIE.search(tekst):
        problemy.append("%s: brak polskich znakow diakrytycznych - czy to na pewno tlumaczenie?" % nazwa)


def parsuj_spis(path):
    """Zwraca (kolejnosc plikow scalenia, {nr: nazwa oryginalu}, {plik scalenia: [nr,...]},
    [(oryginal duzego pliku, [nazwy czesci w kolejnosci])])"""
    pliki, nazwy, w_pliku, cur = [], {}, {}, None
    podzielone, sekcja_podz, sekcja_dz = [], False, False
    for line in czytaj(path).split("\n"):
        if line.startswith("Linie dzielone"):          # sekcja na koncu spisu: dlugie linie podzielone przy scalaniu
            sekcja_dz, sekcja_podz = True, False
            continue
        if sekcja_dz:
            m = re.match(r"^\s+(.+?\.txt): dzielone linie (.+?)\s*$", line, re.I)
            if m:
                PLAN_DZIEL[m.group(1)] = [tuple(int(x) for x in p.split("x")) for p in m.group(2).split(", ")]
            m = re.match(r"^\s+(.+?\.txt): odstepy linii (.+?)\s*$", line, re.I)
            if m:
                PLAN_ODSTEPY[m.group(1)] = {int(p.split("=")[0]): p.split("=")[1] for p in m.group(2).split(", ")}
            continue
        if line.startswith("Pliki podzielone"):
            sekcja_podz = True
            continue
        if sekcja_podz:
            m = re.match(r"^(\s*)(.+?\.txt)\s*(?:\(\d+ bajtow(?:, przerwa (\d+))?\))?\s*$", line, re.I)
            if m and m.group(1) == "" and line.strip():
                podzielone.append((m.group(2), []))
            elif m and m.group(1) and podzielone:
                podzielone[-1][1].append(m.group(2))
                if m.group(3) is not None:
                    PRZERWY[m.group(2)] = int(m.group(3))
            continue
        m = re.match(r"^\s+(\d+)\.\s+(.+?)\s*$", line)
        if m and cur:
            nr = int(m.group(1))
            nm = m.group(2)
            mp = re.match(r"^(.+?\.txt) \(czesc (\d+) z (\d+)(?:, przerwa (\d+))?\)$", nm, re.I)
            if mp:                                      # czesc duzego pliku w serii: osobny numer znacznika, skladana w main()
                nm = mp.group(1)
                WIRT[nr] = (nm, int(mp.group(2)), int(mp.group(3)), int(mp.group(4)) if mp.group(4) is not None else 0)
            nazwy[nr] = nm
            w_pliku[cur].append(nr)
        elif line.strip() and not line.startswith(" "):
            cur = line.strip()
            pliki.append(cur)
            w_pliku[cur] = []
    WIRT_CZESCI.clear()
    for nr, (nm, k, _m, _p) in sorted(WIRT.items(), key=lambda kv: (kv[1][0].lower(), kv[1][1])):
        WIRT_CZESCI.setdefault(nm, []).append(nr)
    return pliki, nazwy, w_pliku, podzielone


def _sklej_kawalki(czesci, odstepy=None):
    """Sklada kawalki jednej dlugiej linii wg odstepow ('s' = pojedyncza spacja, 'q' = bez niczego: ciecie bylo MIEDZY dwoma cudzyslowami;
    domyslnie same spacje); zachowuje spacje na poczatku pierwszego i na koncu ostatniego kawalka (wciecie akapitu, spacja na koncu linii),
    a w miejscach laczenia usuwa nadmiarowe."""
    if not odstepy or len(odstepy) != len(czesci) - 1:
        odstepy = "s" * (len(czesci) - 1)
    wynik = czesci[0].rstrip()
    for i in range(1, len(czesci)):
        x = czesci[i].strip() if i < len(czesci) - 1 else czesci[i].lstrip()
        wynik += (" " if odstepy[i - 1] == "s" else "") + x
    return wynik


def _koncowka_zdania(lo, j):
    """Czy linia j (indeks w liscie linii lo) jest krotka (do 30 znakow) koncowka zdania zawinietego przez autora w pol zdania?
    Poprzednia linia jest niepusta i nie konczy sie znakiem konca zdania (np. 'They both fell asleep soon' + 'after.'). DeepL zwykle dokleja taka koncowke
    do poprzedniej linii (tresc zostaje, ubywa jednej linii)."""
    l = lo[j].strip()
    if j == 0 or not l or len(l) > 30:
        return False
    return _poprzednia_w_pol_zdania(lo, j)


def _poprzednia_w_pol_zdania(lo, j):
    """Czy niepusta linia poprzedzajaca linie j konczy sie w pol zdania (nie znakiem konca zdania)?"""
    if j == 0:
        return False
    p = lo[j - 1].strip()
    return bool(p) and (p[-1].isalnum() or p[-1] in ",-\u2013\u2014'\u2019")


_POCZATEK_KONCOWKI = re.compile(r'^\s*[^.!?]{0,29}[.!?]+["\u201d\u201c\u00bb]*(?=\s)')


_DL_MOD = [None]


def _dl_modul():
    if _DL_MOD[0] is None:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("dlugie_linie_mod", os.path.join(os.path.dirname(os.path.abspath(__file__)), "dlugie_linie.py"))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            _DL_MOD[0] = m
        except Exception:
            _DL_MOD[0] = False
    return _DL_MOD[0]


def _kawalki_dokladne(l, k):
    """Dlugosci kawalkow dlugiej linii wg tego samego podzialu co scal.py (zmiany mowcy + limit 800 znakow); None, gdy liczba kawalkow sie nie zgadza (inne parametry scalania)."""
    dl = _dl_modul()
    if not dl:
        return None
    try:
        kaw, sp = dl.dziel_na_turach(dl.skroc(l), 4000, 0, 0, True)
        kaw, sp = dl.rozbij_po_kropce(kaw, sp, 800, True)
    except Exception:
        return None
    return [len(x.strip()) for x in kaw] if len(kaw) == k else None


def _dlugosci_oczekiwane(lo, k_dla):
    """Oczekiwane dlugosci niepustych kawalkow oryginalu (dokladne dla dlugich linii podzielonych przy scalaniu, gdy sie da; inaczej rowny podzial)."""
    ex = []
    for j, l in enumerate(lo):
        if not l.strip():
            continue
        k = k_dla.get(j, 1)
        dok = _kawalki_dokladne(l, k) if k > 1 else None
        ex.extend(dok if dok else [len(l.strip()) / k] * k)
    return ex


def _scalone_koncowki(lo, k_dla, lw, bw=None):
    """Dopasowanie ukladu oryginalu do wyniku, gdy DeepL (1) DOKLEIL krotkie koncowki zdan do poprzedniego kawalka albo (2) ROZDZIELIL jedna linie na dwie.
    Zwraca (zbior doklejonych kawalkow jako pary (indeks linii oryginalu, numer kawalka), lista indeksow linii wyniku j do zlaczenia z linia j+1) albo None.
    Kandydaci na (1): krotka (do 30 znakow) linia po linii konczacej sie w pol zdania; w dlugich liniach podzielonych przy scalaniu krotkie kawalki (dokladne dlugosci z podzialu jak w scal.py;
    gdy sie nie da, tylko krotki poczatek linii). Dopasowanie po dlugosciach modeluje SCALENIE (linia wyniku = poprzedni kawalek + doklejone koncowki) i ROZDZIELENIE (dwie linie wyniku = jeden kawalek).
    lw = dlugosci niepustych linii wyniku; bw = dla kazdej niepustej linii wyniku: czy poprzedza ja pusta linia (twardy warunek ukladu: akapit zaczyna sie po pustej linii)."""
    import math
    ex = []                                                     # (dlugosc, kandydat, (j, c))
    for j, l in enumerate(lo):
        if not l.strip():
            continue
        k = k_dla.get(j, 1)
        if k == 1:
            ex.append((len(l.strip()), _koncowka_zdania(lo, j), (j, 0)))
            continue
        dok = _kawalki_dokladne(l, k)
        if dok:
            for c, dlc in enumerate(dok):
                ex.append((dlc, dlc <= 60 and (c > 0 or (j > 0 and bool(lo[j - 1].strip()))), (j, c)))
            continue
        hm = _POCZATEK_KONCOWKI.match(l) if _poprzednia_w_pol_zdania(lo, j) else None
        if hm:
            hl = len(hm.group(0).strip())
            ex.append((hl, True, (j, 0)))
            ex.extend(((len(l.strip()) - hl) / (k - 1), False, (j, c)) for c in range(1, k))
        else:
            ex.extend((len(l.strip()) / k, False, (j, c)) for c in range(k))
    n, m = len(ex), len(lw)
    if abs(n - m) > 60:
        return None
    bs = [c == 0 and (j == 0 or not lo[j - 1].strip()) for (_, _, (j, c)) in ex]       # czy kawalek zaczyna akapit po pustej linii

    def koszt(w, e):
        return abs(math.log((w + 5) / (1.13 * e + 5)))
    dmin, dmax = -6, max(n - m, 0) + 6                          # d = (liczba doklejonych kawalkow) - (liczba rozdzielonych linii wyniku); indeks wyniku j = i - d
    dp = [dict() for _ in range(n + 1)]
    dp[0][0] = (0.0, None)

    def relax(i2, d2, nc, bt):
        if dmin <= d2 <= dmax and (d2 not in dp[i2] or nc < dp[i2][d2][0]):
            dp[i2][d2] = (nc, bt)
    for i in range(n):
        for d, (c, _) in list(dp[i].items()):
            j = i - d
            if not 0 <= j < m:
                continue
            zgodny = bw is None or bs[i] == bw[j]
            if zgodny:
                relax(i + 1, d, c + koszt(lw[j], ex[i][0]), (d, i, 0, 0))                # zwykle dopasowanie kawalka i do linii wyniku j
            tot = ex[i][0]
            for t in (range(1, 4) if zgodny else ()):                                      # kawalek i + t kolejnych kandydatow doklejonych do jednej linii wyniku
                if i + t >= n or not ex[i + t][1]:
                    break
                tot += ex[i + t][0]
                relax(i + t + 1, d + t, c + koszt(lw[j], tot), (d, i, 0, t))
            if j + 1 < m and (bw is None or (bs[i] == bw[j] and not bw[j + 1])):           # kawalek i rozdzielony przez DeepL na dwie sasiednie linie wyniku (j, j+1)
                relax(i + 1, d - 1, c + koszt(lw[j] + lw[j + 1], ex[i][0]) + 2.0, (d, i, 1, 0))
    if (n - m) not in dp[n]:
        return None
    sk, spl, i, d = set(), [], n, n - m
    while i > 0:
        pd, i0, rodzaj, t = dp[i][d][1]
        for q in range(i0 + 1, i0 + 1 + t):
            sk.add(ex[q][2])
        if rodzaj:
            spl.append(i0 - pd)
        i, d = i0, pd
    return sk, sorted(spl)


def zloz_dzielone(tekst, orig, d, problemy, etykieta):
    """Sklada z powrotem dlugie linie, ktore scal.py podzielil na kawalki (plan ze spisu). Skladamy TYLKO wtedy, gdy uklad linii (puste/niepuste)
    wyniku dokladnie zgadza sie z oczekiwanym; w przeciwnym razie nic nie zmieniamy i zglaszamy problem (DeepL mogl scalic lub pominac linie)."""
    plan = PLAN_DZIEL.get(orig)
    if not plan:
        return tekst
    op = next((x for x in (os.path.join(d, orig), os.path.join(d, "org", orig)) if os.path.isfile(x)), None)
    if not op:
        problemy.append("%s: NIE zlozono dlugich linii (brak oryginalu %s do sprawdzenia ukladu)" % (etykieta, orig))
        return tekst
    raw = open(op, "rb").read()
    try:
        o = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        o = raw.decode("cp1252", errors="replace")
    lo = o.replace("\r\n", "\n").strip("\n").split("\n")
    k_dla = dict(plan)
    oczek = []
    for j, l in enumerate(lo):
        oczek += [bool(l.strip())] * k_dla.get(j, 1)
    wyn = tekst.split("\n")
    if wyn and wyn[-1] == "":
        wyn = wyn[:-1]
    skip = set()
    if [bool(x.strip()) for x in wyn] != oczek:        # moze DeepL dokleil krotkie koncowki zdan do poprzednich linii (tresc zostaje, ubywa linii)?
        bw, _pb = [], True
        for x in wyn:
            if x.strip():
                bw.append(_pb)
                _pb = False
            else:
                _pb = True
        res = _scalone_koncowki(lo, k_dla, [len(x.strip()) for x in wyn if x.strip()], bw)
        if res and (res[0] or res[1]):
            sk, spl = res
            wyn2 = list(wyn)
            nbp = [p for p, x in enumerate(wyn2) if x.strip()]
            ok_spl = True
            for jj in sorted(spl, reverse=True):                 # DeepL rozdzielil linie na dwie: zlacz je z powrotem
                p1, p2 = nbp[jj], nbp[jj + 1]
                if p2 != p1 + 1:
                    ok_spl = False
                    break
                wyn2[p1] = wyn2[p1].rstrip() + " " + wyn2[p2].lstrip()
                del wyn2[p2]
            oczek2 = []
            for j, l in enumerate(lo):
                kk = k_dla.get(j, 1)
                oczek2 += [bool(l.strip())] * (kk - sum(1 for c in range(kk) if (j, c) in sk))
            if ok_spl and [bool(x.strip()) for x in wyn2] == oczek2:
                skip, oczek, wyn = sk, oczek2, wyn2
                if spl:
                    print("   zlaczone linie rozdzielone przez DeepL: %s: %d" % (etykieta, len(spl)))
                SCALONE_OK[etykieta] = sum(1 for (j, c) in sk if k_dla.get(j, 1) == 1)      # tylko calkiem usuniete linie zmniejszaja liczbe linii wyniku
                print("   doklejone koncowki zdan (DeepL scalil z poprzednia linia, tresc zachowana): %s: %d" % (etykieta, len(sk)))
    if not skip and [bool(x.strip()) for x in wyn] != oczek:      # te same liczby niepustych linii, a inny uklad pustych: DeepL dolozyl lub usunal puste linie -> przywroc uklad z oryginalu
        nb = [x for x in wyn if x.strip()]
        if len(nb) == sum(oczek):
            ex = _dlugosci_oczekiwane(lo, k_dla)
            zle = sum(1 for x, e in zip(nb, ex) if e >= 60 and not 0.55 <= len(x.strip()) / e <= 2.2)
            if zle <= max(1, sum(1 for e in ex if e >= 60) // 100):
                it = iter(nb)
                wyn = [next(it) if b else "" for b in oczek]
                print("   przywrocono uklad pustych linii (DeepL dolozyl lub usunal puste linie): %s" % etykieta)
    if [bool(x.strip()) for x in wyn] != oczek:
        maska = [bool(x.strip()) for x in wyn]
        roznice = [i + 1 for i, (a, b) in enumerate(zip(maska, oczek)) if a != b]
        ROZJAZD_LINII[etykieta] = {"plan": sum(oczek), "wynik": sum(maska),
            "linie_plan": len(oczek), "linie_wynik": len(wyn), "pozycje": len(roznice)}
        pierwsze = ", ".join(str(i) for i in roznice[:12]) or "po wspolnym zakresie"
        problemy.append("%s: NIE zlozono dlugich linii: liczba linii wynik/plan %d/%d; niepuste %d/%d; "
                        "rozne pozycje pustych/niepustych: %d w czesci wspolnej; pierwsze pozycje %s. "
                        "To pozycje rozbieznosci, nie dowod pominiecia konkretnej linii. Zachowano tekst bez wymuszonej rekonstrukcji; decyzja po ocenie progu."
                        % (etykieta, len(wyn), len(oczek), sum(maska), sum(oczek), len(roznice), pierwsze))
        return tekst
    nowe, i = [], 0
    for j in range(len(lo)):
        k = k_dla.get(j, 1)
        zost = [c for c in range(k) if (j, c) not in skip]          # kawalki, ktore sa w wyniku (pozostale DeepL doskleil do poprzednich kawalkow)
        if not zost:
            continue
        if len(zost) == k:
            nowe.append(wyn[i] if k == 1 else _sklej_kawalki(wyn[i:i + k], PLAN_ODSTEPY.get(orig, {}).get(j)))
        else:
            odst = PLAN_ODSTEPY.get(orig, {}).get(j)
            nowe_odst = "".join(odst[b - 1] for b in zost[1:]) if odst and len(odst) == k - 1 else None
            nowe.append(_sklej_kawalki(wyn[i:i + len(zost)], nowe_odst))
        i += len(zost)
    print("   zlozono dlugie linie: %s (%d linii z %d kawalkow)" % (etykieta, len(plan), sum(k for _, k in plan)))
    return "\n".join(nowe) + "\n"


def uzupelnij_z_zip(d, oczekiwane):
    """Brakujace przetlumaczone pliki (lista nazw) probuje wypakowac z archiwow .zip lezacych w katalogu
    (np. 'DeepL Translations ... .zip'). Wypakowuje TYLKO brakujace pliki o oczekiwanych nazwach (dopasowanie po
    nazwie, bez sciezek z archiwum), nigdy nie nadpisuje istniejacych plikow i nie kasuje archiwum.
    Gdy ten sam plik jest w kilku archiwach, wybiera najnowsze archiwum."""
    import zipfile
    brak = [n for n in oczekiwane if not os.path.exists(os.path.join(d, n))]
    if not brak:
        return []
    zipy = sorted((f for f in os.listdir(d) if f.lower().endswith(".zip") and not f.lower().startswith("_scalitre_") and os.path.isfile(os.path.join(d, f))),
                  key=lambda f: os.path.getmtime(os.path.join(d, f)), reverse=True)
    if not zipy:
        return []
    wypakowane = []
    for zn in zipy:
        if not brak:
            break
        try:
            z = zipfile.ZipFile(os.path.join(d, zn))
        except zipfile.BadZipFile:
            print("UWAGA: ZIP: uszkodzone archiwum, pomijam:", zn)
            continue
        wpisy = {}
        for info in z.infolist():
            if not info.is_dir():
                wpisy.setdefault(os.path.basename(info.filename.replace("\\", "/")).lower(), info)
        for n in list(brak):
            info = wpisy.get(n.lower())
            if info is None:
                continue
            dane = z.read(info)                      # zipfile weryfikuje sume kontrolna CRC
            try:
                with open(os.path.join(d, n), "xb") as fh:   # tryb 'x': nigdy nie nadpisuje
                    fh.write(dane)
            except FileExistsError:
                continue
            wypakowane.append((n, zn, len(dane)))
            brak.remove(n)
            print("ZIP: wypakowano brakujacy plik %s z archiwum %s (%d bajtow)" % (n, zn, len(dane)))
        z.close()
    if brak:
        print("ZIP: w archiwach (%s) nie znaleziono: %s" % (", ".join(zipy), ", ".join(brak)))
    return wypakowane


def _usun(pth, proby=6, pauza=1.0):
    """Kasuje plik z ponawianiem: Dropbox lub antywirus potrafia chwilowo zablokowac swiezo zapisany plik (PermissionError).
    Zwraca True, gdy pliku juz nie ma."""
    import time
    for _ in range(proby):
        try:
            os.remove(pth)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            time.sleep(pauza)
    return not os.path.exists(pth)


def _przenies(src, dst, proby=6, pauza=1.0):
    """Przenosi plik z ponawianiem przy chwilowej blokadzie. Zwraca True, gdy plik jest w miejscu docelowym."""
    import time
    for _ in range(proby):
        try:
            shutil.move(src, dst)
            return True
        except OSError:
            time.sleep(pauza)
    return os.path.exists(dst) and not os.path.exists(src)


def _do_kosza(path):
    """Przenosi plik do Kosza (tylko Windows). Zwraca True, gdy pliku juz nie ma w miejscu."""
    if os.name != "nt":
        return False
    import ctypes

    class SHFILEOPSTRUCT(ctypes.Structure):
        _fields_ = [("hwnd", ctypes.c_void_p), ("wFunc", ctypes.c_uint), ("pFrom", ctypes.c_wchar_p), ("pTo", ctypes.c_wchar_p),
                    ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", ctypes.c_int), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", ctypes.c_wchar_p)]
    op = SHFILEOPSTRUCT()
    op.wFunc = 3                                  # FO_DELETE
    op.pFrom = path + "\0"
    op.pTo = None
    op.fFlags = 0x40 | 0x10 | 0x4 | 0x400         # ALLOWUNDO (Kosz), bez pytan i okien
    wynik = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return wynik == 0 and not op.fAnyOperationsAborted and not os.path.exists(path)


def wczytaj_poprawki(sciezka=None):
    """Slownik poprawek bledow DeepL (plik poprawki_deepl.txt obok SKILL.md): linie 'zle => dobrze', '#' = komentarz.
    Zamieniane sa tylko cale wyrazy, bez rozroznienia wielkosci liter (wielkosc liter jest zachowana)."""
    if sciezka is None:
        from pathlib import Path
        base = Path(__file__).resolve().parents[2]
        if (base / "baza_regul.json").is_file():
            sys.path.insert(0, str(base))
            from baza_regul import active_pairs
            return active_pairs(base / "baza_regul.json")
    sciezka = sciezka or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "poprawki_deepl.txt")
    reguly = []
    if os.path.isfile(sciezka):
        for linia in open(sciezka, encoding="utf-8-sig"):
            linia = linia.split("#", 1)[0].strip()
            if "=>" in linia:
                z, d = (x.strip() for x in linia.split("=>", 1))
                if z and d:
                    reguly.append((z, d))
    return reguly


_RX_POPR = {}                                          # regula -> skompilowany regex (cache na caly przebieg, rowniez w procesach roboczych)
_SPEC_I = re.compile("[\u0130\u0131\u017f\u212a]")           # znaki, ktore re.I laczy z ASCII (i, I, s, k): przy nich wylaczamy prefiltr (rzadkie, dla pewnosci identycznego wyniku)


def zastosuj_poprawki(tekst, reguly):
    """Zwraca (nowy_tekst, Counter regula -> liczba zamian). Nie zmienia liczby linii.
    Wynik jest identyczny jak przy przejsciu po WSZYSTKICH regulach; regule pomijamy tylko wtedy, gdy jej tekstu (bez wielkosci liter) w ogole nie ma w tekscie
    (szybki prefiltr: ok. 50-100x szybciej, bo prawie zadna z regul nie wystepuje w danym pliku)."""
    liczby = collections.Counter()
    prefiltr = not _SPEC_I.search(tekst)
    tl = tekst.lower() if prefiltr else ""
    for z, d in reguly:
        if prefiltr and z.lower() not in tl:
            continue
        rx = _RX_POPR.get(z)
        if rx is None:
            rx = _RX_POPR[z] = re.compile(r"(?<![^\W\d_])" + re.escape(z) + r"(?![^\W\d_])", re.I)

        def zam(m, z=z, d=d):
            s = m.group(0)
            liczby[z] += 1
            if len(s) > 1 and s.isupper():
                return d.upper()
            if s[0].isupper():
                return d[0].upper() + d[1:]
            return d
        nowy = rx.sub(zam, tekst)
        if nowy != tekst:
            tekst = nowy
            if prefiltr:
                tl = tekst.lower()                             # tekst sie zmienil: odswiezamy (reguly sa stosowane po kolei, jedna moze utworzyc tekst innej)
    return tekst, liczby


def tylko_poprawki(d, reguly, sucho=False):
    """Stosuje slownik poprawek do istniejacych tlumaczen ' pl.txt' w katalogu (bez spisu, bez org). sucho=True: tylko liczby."""
    if not reguly:
        print("BLAD: brak regul (plik poprawki_deepl.txt)")
        return 1
    lacznie, sprawdzone, zmienione = collections.Counter(), 0, 0
    for f in sorted(os.listdir(d)):
        p = os.path.join(d, f)
        if not (f.lower().endswith(" pl.txt") and os.path.isfile(p)) or re.search(r"_all(_\d+)? pl\.txt$", f, re.I) or f.startswith("DO_PRZETLUMACZENIA"):
            continue
        sprawdzone += 1
        try:
            t = open(p, "rb").read().decode("utf-8")
        except UnicodeDecodeError:
            print("POMINIETO (nie jest UTF-8):", f)
            continue
        nowy, l = zastosuj_poprawki(t, reguly)
        if l:
            zmienione += 1
            lacznie.update(l)
            if not sucho:
                with open(p, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(nowy)
    print("POPRAWKI SLOWNIKOWE%s: sprawdzono %d plikow, %s %d, zamian %d%s" % (
        " (SUCHO: nic nie zapisano)" if sucho else "", sprawdzone, "do zmiany" if sucho else "zmieniono", zmienione, sum(lacznie.values()),
        (" (" + ", ".join("%s=%d" % kv for kv in lacznie.most_common()) + ")") if lacznie else ""))
    return 0


def _tnij_linie_tury(linia, narracja=True):
    """Tnie jedna linie w KAZDEJ zmianie mowcy: zamykajacy cudzyslow U+201D, tuz po nim (z jedna spacja lub bez) otwierajacy U+201E; przy narracja=True
    takze po koncu zdania ('.', '!', '?') z jedna spacja tuz przed otwierajacym U+201E (narracja -> wypowiedz). Ciecie jest bezwarunkowe (takze gdy
    cudzyslowy w linii sa niezbilansowane); odcinek musi miec co najmniej 2 litery lub cyfry. Zwraca liste odcinkow (spacja przed cudzyslowem jest usuwana)."""
    if "\u201e" not in linia:
        return [linia]
    odc, start = [], 0
    for m in re.finditer("(?:\u201d ?|[.!?] )\u201e" if narracja else "\u201d ?\u201e", linia):
        seg = linia[start:m.start() + 1]
        if len(re.findall(r"[^\W_]", seg)) >= 2:
            odc.append(seg)
            start = m.end() - 1
    odc.append(linia[start:])
    return odc


def dziel_tury_pl(tekst, tryb="auto", narracja=True):
    """Postprodukcja: tnie KAZDA linie gotowego tlumaczenia w zmianie mowcy (zamykajacy ” + otwierajacy „). Odcinki rozdziela pusta linia, gdy plik uzywa
    pustych linii miedzy akapitami (co najmniej 25% linii pustych; tryb 'pusta' wymusza), inaczej sama nowa linia (tryb 'nowa'). Zwraca (tekst, liczba_ciec, separator)."""
    crlf = "\r\n" in tekst
    linie = tekst.replace("\r\n", "\n").split("\n")
    pustych = sum(1 for l in linie if not l.strip())
    sep = {"pusta": "\n\n", "nowa": "\n"}.get(tryb) or ("\n\n" if pustych / max(1, len(linie)) >= 0.25 else "\n")
    wyj, ciecia = [], 0
    for l in linie:
        odc = _tnij_linie_tury(l, narracja)
        ciecia += len(odc) - 1
        wyj.append(sep.join(odc))
    nowy = "\n".join(wyj)
    return (nowy.replace("\n", "\r\n") if crlf else nowy), ciecia, sep


def _wypisz_tury(d, szczegoly, seps, sucho=False):
    ciecia = sum(c for _, c in szczegoly)
    print("TURY PL%s: %d ciec (zmiana mowcy: ” „) w %d plikach (separator: %s)%s" % (
        " (SUCHO: nic nie zapisano)" if sucho else "", ciecia, len(szczegoly), ("pusta linia lub nowa linia, zaleznie od pliku" if len(seps) > 1 else ("pusta linia" if "\n\n" in seps else "nowa linia")),
        (" - najwiecej: " + ", ".join("%s %d" % (f[:-7][:34], c) for f, c in sorted(szczegoly, key=lambda x: -x[1])[:4])) if szczegoly else ""))
    org = os.path.join(d, "org")
    if szczegoly and not sucho and os.path.isdir(org):
        lista = os.path.join(org, os.path.basename(d) + "_tury_pl.txt")
        suma = collections.Counter()
        if os.path.exists(lista):                     # kolejne przebiegi sumuja sie w jednym pliku
            for wiersz in open(lista, encoding="utf-8"):
                m = re.match(r"^\s*(\d+)\s{2}(.+?)\s*$", wiersz)
                if m:
                    suma[m.group(2)] += int(m.group(1))
        for f, c in szczegoly:
            suma[f] += c
        with open(lista, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("Ciecia w zmianach mowcy (” „) w gotowych tlumaczeniach: %d ciec w %d plikach (suma wszystkich przebiegow)\n" % (sum(suma.values()), len(suma)))
            for f, c in sorted(suma.items()):
                fh.write("%6d  %s\n" % (c, f))


def postprodukcja_tury(d, wyniki, tryb="auto", narracja=True, wd=None):
    """Po udanym sprzataniu: ciecie linii na zmianach mowcy w plikach wynikowych (po kontroli ukladu linii wzgledem oryginalow)."""
    szczegoly, seps = [], set()
    for w in wyniki:
        p = os.path.join(wd or d, w)
        if not os.path.isfile(p):
            continue
        t = open(p, "rb").read().decode("utf-8")
        nowy, c, sep = dziel_tury_pl(t, tryb, narracja)
        if c:
            seps.add(sep)
            szczegoly.append((w, c))
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(nowy)
    _wypisz_tury(d, szczegoly, seps)


def promuj_nowe_wyniki(d, wd, wyniki):
    """PODMIANA: dopiero gdy wszystkie nowe wyniki przeszly WSZYSTKIE etapy (kontrola, sprzatanie, akapity, ciecie tur) stare tlumaczenia sa zastepowane nowymi.
    Stare wersje ISTNIEJACYCH wynikow trafiaja najpierw do zipa w katalogu roboczym (tymczasowo). Zwraca liczbe podmienionych plikow."""
    if wd == d or not os.path.isdir(wd):
        return 0
    import time
    nowe = [w for w in wyniki if os.path.isfile(os.path.join(wd, w))]
    if not nowe:
        return 0
    zp = zabezpiecz_istniejace_wyniki(d, nowe)
    if zp:
        KOPIA_NADPISANIA[0] = zp
    for w in nowe:
        src, dst = os.path.join(wd, w), os.path.join(d, w)
        for proba in range(6):
            try:
                os.replace(src, dst)
                break
            except PermissionError:
                if proba == 5:
                    raise
                time.sleep(1.0)
    try:
        os.rmdir(wd)
    except OSError:
        pass
    print("PODMIANA: %d nowych tlumaczen zastapilo stare w katalogu glownym (stare wersje zachowano w: %s)" % (len(nowe), KOPIA_NADPISANIA[0] or "brak starych plikow do zachowania"))
    return len(nowe)


def tylko_podmien(d):
    """Awaryjnie: podmienia stare tlumaczenia nowymi z katalogu etapowania (bez spisu i bez ponownej kontroli)."""
    wd = os.path.join(d, STAGING)
    if not os.path.isdir(wd):
        print("BLAD: brak katalogu etapowania " + wd)
        return 1
    wyniki = sorted(f for f in os.listdir(wd) if f.lower().endswith(" pl.txt") and os.path.isfile(os.path.join(wd, f)))
    if not wyniki:
        print("BLAD: katalog etapowania nie zawiera tlumaczen")
        return 1
    return 0 if promuj_nowe_wyniki(d, wd, wyniki) else 1


def zabezpiecz_istniejace_wyniki(d, wyniki):
    """Nadpisywanie wynikow jest domyslne. Zanim cokolwiek zapiszemy, stare wersje ISTNIEJACYCH wynikow trafiaja do zipa w katalogu roboczym (tymczasowo)
    (Katalog_przed_nadpisaniem_RRRR-MM-DD_GGMMSS.zip), zeby reczne poprawki nie przepadly. Zwraca sciezke zipa albo None."""
    import datetime, zipfile
    ist = [w for w in wyniki if os.path.isfile(os.path.join(d, w))]
    if not ist:
        return None
    zp = os.path.join(d, "_Scalitre_kopia_nadpisania_%s.zip" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    with zipfile.ZipFile(zp, "x", zipfile.ZIP_DEFLATED) as z:
        for w in ist:
            z.write(os.path.join(d, w), w)
    with zipfile.ZipFile(zp) as z:
        if z.testzip() is not None:
            raise ValueError("Kopia nadpisywanych tlumaczen jest uszkodzona.")
    print("NADPISYWANIE (domyslne): %d istniejacych wynikow zostanie zastapionych; ich stare wersje zachowano w %s (aby nie nadpisywac: --nie-nadpisuj)" % (len(ist), zp))
    return zp


KOPIA_NADPISANIA = [None]
_RK_MOD = [None]


def _raport_modul():
    if _RK_MOD[0] is None:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("raport_katalogu", os.path.join(os.path.dirname(os.path.abspath(__file__)), "raport_katalogu.py"))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            _RK_MOD[0] = m
        except Exception:
            _RK_MOD[0] = False
    return _RK_MOD[0]


def zapisz_raport_katalogu(d, wyniki, ctx=None, reguly=None):
    """Na koncu pracy nad katalogiem zapisuje w jego podkatalogu org plik 'Raport tlumaczen katalogu <NAZWA>.md' (raport_katalogu.py). Nigdy nie przerywa pracy."""
    rk = _raport_modul()
    if not rk:
        return None
    try:
        sciezka, nflag = rk.zapisz_raport(d, wyniki, ctx, zastosuj_poprawki, reguly)
        print("RAPORT: zapisano %s (pliki z flagami: %d)" % (sciezka, nflag))
        return sciezka
    except Exception as e:
        print("UWAGA: RAPORT: nie udalo sie zapisac raportu (%s)" % e)
        return None


def tylko_raport(d, reguly):
    """Zapisuje (ponownie) raport dla ISTNIEJACYCH tlumaczen ' pl.txt' katalogu (oryginaly w org albo w katalogu)."""
    wyniki = sorted(f for f in os.listdir(d) if f.lower().endswith(" pl.txt") and os.path.isfile(os.path.join(d, f)) and not re.search(r"_all(_\d+)? pl\.txt$", f, re.I) and not f.startswith("DO_PRZETLUMACZENIA"))
    if not wyniki:
        print("BLAD: brak tlumaczen ' pl.txt' w katalogu")
        return 1
    return 0 if zapisz_raport_katalogu(d, wyniki, None, reguly) else 1


_AK_MOD = [None]


def _akapity_modul():
    if _AK_MOD[0] is None:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("akapity", os.path.join(os.path.dirname(os.path.abspath(__file__)), "akapity.py"))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            _AK_MOD[0] = m
        except Exception:
            _AK_MOD[0] = False
    return _AK_MOD[0]


def _wypisz_akapity(d, szczegoly, sucho=False):
    """szczegoly: lista (plik, niepustych_przed, niepustych_po, udzial_zawinietych). Raport w konsoli i (poza trybem sucho) w org/KATALOG_akapity.txt."""
    if not szczegoly:
        return
    przed, po = sum(s[1] for s in szczegoly), sum(s[2] for s in szczegoly)
    print("AKAPITY%s: %d plikow z twardo zawinietymi liniami, niepustych linii %d -> %d%s" % (
        " (SUCHO: nic nie zapisano)" if sucho else "", len(szczegoly), przed, po,
        " - najwiecej: " + ", ".join("%s %d->%d" % (f[:-7][:34], p, q) for f, p, q, _ in sorted(szczegoly, key=lambda x: x[1] - x[2], reverse=True)[:4])))
    org = os.path.join(d, "org")
    if not sucho and os.path.isdir(org):
        import datetime
        with open(os.path.join(org, os.path.basename(d) + "_akapity.txt"), "a", encoding="utf-8", newline="\n") as fh:
            fh.write("%s  AKAPITY: %d plikow, niepustych linii %d -> %d\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), len(szczegoly), przed, po))
            for f, p, q, u in sorted(szczegoly):
                fh.write("   %6d -> %-6d  (zawiniete bloki: %3.0f%%)  %s\n" % (p, q, 100 * u, f))


def postprodukcja_akapity(d, wyniki, wymus=False, wd=None):
    """Po udanym sprzataniu, PRZED cieciem tur: laczy twardo zawiniete linie w akapity (akapity.py). Pliki niezawiniete nie sa ruszane."""
    ak = _akapity_modul()
    if not ak:
        return
    szczegoly = []
    for w in wyniki:
        p = os.path.join(wd or d, w)
        if not os.path.isfile(p):
            continue
        try:
            t = open(p, "rb").read().decode("utf-8")
        except UnicodeDecodeError:
            continue
        nowy, info = ak.rozwin_tekst(t, wymus)
        if info["blad"]:
            print("UWAGA: AKAPITY: %s: %s" % (w, info["blad"]))
            continue
        if nowy != t:
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(nowy)
            szczegoly.append((w, info["przed"], info["po"], info["udzial"]))
    _wypisz_akapity(d, szczegoly)


def tylko_akapity(d, sucho=False, kopia=None, wymus=False):
    """Laczy twardo zawiniete linie w akapity w ISTNIEJACYCH tlumaczeniach ' pl.txt' katalogu (bez spisu i org). kopia: zip z wersjami zmienianych plikow."""
    import zipfile
    ak = _akapity_modul()
    if not ak:
        print("BLAD: brak modulu akapity.py obok rozdziel.py")
        return 1
    zf = zipfile.ZipFile(kopia, "w", zipfile.ZIP_DEFLATED) if (kopia and not sucho) else None
    sprawdzone, szczegoly = 0, []
    for f in sorted(os.listdir(d)):
        p = os.path.join(d, f)
        if not (f.lower().endswith(" pl.txt") and os.path.isfile(p)) or re.search(r"_all(_\d+)? pl\.txt$", f, re.I) or f.startswith("DO_PRZETLUMACZENIA"):
            continue
        sprawdzone += 1
        raw = open(p, "rb").read()
        try:
            t = raw.decode("utf-8")
        except UnicodeDecodeError:
            print("POMINIETO (nie jest UTF-8):", f)
            continue
        nowy, info = ak.rozwin_tekst(t, wymus)
        if info["blad"]:
            print("UWAGA: AKAPITY: %s: %s" % (f, info["blad"]))
            continue
        if nowy != t:
            szczegoly.append((f, info["przed"], info["po"], info["udzial"]))
            if not sucho:
                if zf:
                    zf.writestr(f, raw)
                with open(p, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(nowy)
    if zf:
        zf.close()
    print("Sprawdzono %d tlumaczen." % sprawdzone)
    _wypisz_akapity(d, szczegoly, sucho)
    for f, p, q, u in sorted(szczegoly):
        print("   %6d -> %-6d (zawiniete bloki: %3.0f%%)  %s" % (p, q, 100 * u, f))
    return 0


def tylko_tury_pl(d, tryb="auto", sucho=False, kopia=None, narracja=True):
    """Ciecie linii na zmianach mowcy w ISTNIEJACYCH tlumaczeniach ' pl.txt' katalogu (bez spisu i org). kopia: zip z wersjami zmienianych plikow sprzed ciecia."""
    import zipfile
    zf = zipfile.ZipFile(kopia, "w", zipfile.ZIP_DEFLATED) if (kopia and not sucho) else None
    sprawdzone, szczegoly, seps = 0, [], set()
    for f in sorted(os.listdir(d)):
        p = os.path.join(d, f)
        if not (f.lower().endswith(" pl.txt") and os.path.isfile(p)) or re.search(r"_all(_\d+)? pl\.txt$", f, re.I) or f.startswith("DO_PRZETLUMACZENIA"):
            continue
        sprawdzone += 1
        raw = open(p, "rb").read()
        try:
            t = raw.decode("utf-8")
        except UnicodeDecodeError:
            print("POMINIETO (nie jest UTF-8):", f)
            continue
        nowy, c, sep = dziel_tury_pl(t, tryb, narracja)
        if c:
            szczegoly.append((f, c))
            seps.add(sep)
            if not sucho:
                if zf:
                    zf.writestr(f, raw)
                with open(p, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(nowy)
    if zf:
        zf.close()
    print("sprawdzono %d plikow" % sprawdzone)
    _wypisz_tury(d, szczegoly, seps, sucho)
    if kopia and not sucho and szczegoly:
        print("kopia zapasowa zmienionych plikow:", kopia)
    return 0


CZK_WPISY, CZK_INNE, _CZK_MOD = [], [0], [None]   # znaleziska kroku czkawki (etykieta, znalezisko), liczba uzasadnionych podwojen, zaladowany modul


def _czkawka_modul():
    if _CZK_MOD[0] is None:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("czkawka_przeglad", os.path.join(os.path.dirname(os.path.abspath(__file__)), "czkawka_przeglad.py"))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            _CZK_MOD[0] = m
        except Exception:
            _CZK_MOD[0] = False
    return _CZK_MOD[0]


def krok_czkawki(tekst, orig, d, etykieta, tryb):
    """Czkawka DeepL (czkawka_przeglad.py): podwojone slowa i bledy na wielkich literach, porownane z oryginalem. tryb: 'napraw' (bezpieczne autopoprawki + raport),
    'raport' (tylko raport), 'wylaczone'. Wymaga oryginalu (w katalogu albo w org); autopoprawki tylko przy ukladzie linii 1:1. Liczba linii sie nie zmienia."""
    if tryb == "wylaczone":
        return tekst
    mod = _czkawka_modul()
    op = next((x for x in (os.path.join(d, orig), os.path.join(d, "org", orig)) if os.path.isfile(x)), None)
    if not mod or not op:
        return tekst
    nowy, wyn, n = mod.napraw_tekst(tekst, mod.dec(open(op, "rb").read()), tryb == "napraw")
    for w in wyn:
        w["poprawiono"] = bool(n) and w["klasa"] == mod.K_AUTO and bool(w.get("dokl"))
        if w["klasa"] in mod.ZLE:
            CZK_WPISY.append((etykieta, w))
        else:
            CZK_INNE[0] += 1
    return nowy


def podsumuj_czkawke(d, raport_nazwa):
    mod = _czkawka_modul()
    if not mod or not (CZK_WPISY or CZK_INNE[0]):
        return
    popr = [(e, w) for e, w in CZK_WPISY if w.get("poprawiono")]
    przeg = [(e, w) for e, w in CZK_WPISY if not w.get("poprawiono")]
    linie = []
    for e, w in popr + przeg:
        if w.get("poprawiono"):
            linie.append("poprawiono: %s l.%d '%s' -> '%s'" % (e, w["linia"], w["slowo"], w["tok"]))
        else:
            linie.append("do przegladu: %s l.%d [%s] '%s' | PL: ...%s... | EN: ...%s..." % (e, w["linia"], w["klasa"], w["slowo"], w["pl"].replace("\n", " "), w["en"].replace("\n", " ")))
    print("CZKAWKA: %d miejsc: autopoprawiono %d, do przegladu %d (pominieto %d podwojen uzasadnionych: powtorzenie w oryginale, nazwa, idiom, zaimek)" % (len(CZK_WPISY), len(popr), len(przeg), CZK_INNE[0]))
    for l in linie[:12]:
        print("   " + l[:260])
    if len(linie) > 12:
        print("   ... pelna lista (%d) w pliku %s" % (len(linie), raport_nazwa))
    if linie:
        import datetime
        with open(os.path.join(d, raport_nazwa), "a", encoding="utf-8", newline="\n") as fh:
            fh.write("%s\nCZKAWKA DeepL: %d miejsc, autopoprawiono %d, do przegladu %d\n%s\n\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), len(CZK_WPISY), len(popr), len(przeg), "\n".join("   " + l for l in linie)))


def _raport_czkawki(nazwa, tekst, op):
    """Informacyjny raport 'czkawki' DeepL (nie blokuje): nadwyzka podwojonych slow, powtorzonych sasiednich linii i 4x tego samego slowa
    wzgledem oryginalu."""
    o = ""
    if op:
        raw = open(op, "rb").read()
        try:
            o = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            o = raw.decode("cp1252", errors="replace")
    dbl = re.compile(r"\b([^\W\d_]{3,})\s+\1\b", re.I)
    x4 = re.compile(r"\b([^\W\d_]+)(?:\s+\1){3,}\b", re.I)

    def powt(txt):
        L = [x.strip() for x in txt.split("\n") if x.strip()]
        return sum(1 for a, b in zip(L, L[1:]) if len(a) >= 25 and a == b)
    nad = len(dbl.findall(tekst)) - len(dbl.findall(o))
    if nad >= 20 and 1e4 * nad / max(1, len(tekst.split())) >= 50:
        print("INFO: CZKAWKA: %s: %d podwojonych slow ponad oryginal (%.0f na 10 tys. slow) - DeepL mogl podwajac slowa" % (nazwa, nad, 1e4 * nad / max(1, len(tekst.split()))))
    if powt(tekst) - powt(o) >= 3:
        print("INFO: CZKAWKA: %s: %d powtorzonych sasiednich linii ponad oryginal" % (nazwa, powt(tekst) - powt(o)))
    if len(x4.findall(tekst)) - len(x4.findall(o)) >= 3:
        print("INFO: CZKAWKA: %s: to samo slowo 4 razy z rzedu: %d miejsc ponad oryginal" % (nazwa, len(x4.findall(tekst)) - len(x4.findall(o))))


def _etyk(nazwy, nr):
    """Nazwa pliku ze spisu do komunikatow (dla czesci duzego pliku z numerem czesci)."""
    return "%s, czesc %d z %d" % (nazwy[nr], WIRT[nr][1], WIRT[nr][2]) if nr in WIRT else nazwy[nr]


def oczekiwane_pliki(nazwy, pliki, podzielone):
    """Zwraca (oryginaly, wyniki, pliki techniczne) na podstawie spisu."""
    oryginaly = [nazwy[nr] for nr in sorted(nazwy) if nr not in WIRT] + sorted(WIRT_CZESCI, key=str.lower) + [o for o, _ in podzielone]
    wyniki = [o[:-4] + " pl.txt" for o in oryginaly]
    czesci = [c for _, cz in podzielone for c in cz]
    tech = list(pliki) + [pl[:-4] + " pl.txt" for pl in pliki] + czesci + [c[:-4] + " pl.txt" for c in czesci]
    return oryginaly, wyniki, tech


def _norm_slowa(linia):
    """Slowa linii (male litery, bez interpunkcji); lacznik i polpauza/pauza rozdzielaja slowa ('thfflup-thfflup' = 2 slowa)."""
    return [x for x in (re.sub(r"[\W_]+", "", t.lower()) for t in re.split(r"[\s\-\u2013\u2014]+", linia)) if x]


def _najdl_ciag(tokeny):
    """Najdluzszy ciag tego samego slowa (>= 2 znaki) obok siebie: (dlugosc, slowo)."""
    best, bw, run, prev = 0, "", 0, None
    for w in tokeny:
        if w == prev:
            run += 1
        else:
            run, prev = 1, w
        if len(w) >= 2 and run > best:
            best, bw = run, w
    return best, bw


def _najdl_fraza(tokeny, min_pow):
    """Najwiecej powtorzen obok siebie frazy 1-4 slow (np. 'a b a b a b' = 3); zwraca (powtorzenia, fraza) albo (0, '') gdy < min_pow."""
    fr, fw = 0, ""
    if not tokeny or max(collections.Counter(tokeny).values()) < min_pow:      # szybki filtr: fraza powtorzona min_pow razy zawiera slowo z >= min_pow wystapieniami
        return fr, fw
    for m in re.finditer(r"\b((?:\w+ ){1,4}?)\1{%d,}" % (min_pow - 1), " ".join(tokeny) + " "):
        k = len(m.group(0).split()) // max(1, len(m.group(1).split()))
        if k > fr:
            fr, fw = k, m.group(1).strip()
    return fr, fw


def znajdz_petle_slow(linia, zrodlo=None, baza=None, min_run=10):
    """'Petla slow' DeepL: to samo slowo (lub fraza 1-4 slow) powtorzone >= min_run razy obok siebie w linii wyniku, i to wyraznie wiecej niz w
    odpowiedniej linii oryginalu (ciag musi byc co najmniej 2 x dluzszy + 1 niz najdluzszy ciag w oryginale). Zwraca (dlugosc, slowo/fraza) albo None."""
    tok = _norm_slowa(linia)
    dl, slowo = _najdl_ciag(tok)
    if dl < min_run:
        dl, slowo = _najdl_fraza(tok, min_run)
        if dl < min_run:
            return None
    if baza is None:
        zt = _norm_slowa(zrodlo) if zrodlo else []
        baza = max(_najdl_ciag(zt)[0], _najdl_fraza(zt, 2)[0]) if zt else 0
    return (dl, slowo) if dl >= 2 * baza + 1 else None


def _sprawdz_petle_slow(nazwa, tekst, op, problemy, min_run=10, linie_petli=None):
    """Blokujaca kontrola 'petli slow' DeepL (np. 'krzakowata' x 88): linia wyniku z ciagiem >= 10 tych samych slow lub fraz, ktorego nie ma w oryginale.
    Taka linia jest zepsuta i trzeba ja przetlumaczyc ponownie: python dlugie_linie.py KATALOG --petle --przygotuj."""
    lo = None
    if op:
        raw = open(op, "rb").read()
        try:
            o = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            o = raw.decode("cp1252", errors="replace")
        lo = o.replace("\r\n", "\n").strip("\n").split("\n")
    L = tekst.replace("\r\n", "\n").strip("\n").split("\n")
    zgl = 0
    for i, l in enumerate(L):
        if len(l) < 40:
            continue
        w = znajdz_petle_slow(l, lo[i] if lo is not None and len(lo) == len(L) else "", min_run=min_run)
        if w:
            zgl += 1
            if linie_petli is not None:
                linie_petli.add(i + 1)
            if zgl <= 5:
                problemy.append("KONTROLA: w wyniku %s, linia %d: ciag %d x '%s' (w oryginale nie ma takiego powtorzenia) - wyglada na petle DeepL; "
                                "odnotowano podejrzane powtorzenie; decyzja po ocenie progu tolerancji" % (nazwa, i + 1, w[0], w[1][:30]))
    if zgl > 5:
        problemy.append("KONTROLA: w wyniku %s jeszcze %d linii z petla slow (pokazano 5)" % (nazwa, zgl - 5))


def _sprawdz_petle(nazwa, tekst, op, min_ciag, problemy, linie_petli=None):
    """Wykrywa 'petle' tlumaczenia: dlugi ciag tego samego znaku (>= min_ciag) w wyniku, ktorego nie ma w oryginale
    (ciag musi byc ponad 2x dluzszy niz najdluzszy ciag tego znaku w oryginale). Taka petla (np. setki liter K) oznacza,
    ze DeepL utknal, a tekst za nia mogl zostac zgubiony. Bez oryginalu flaguje dopiero ciagi >= 5 * min_ciag."""
    import re as _re
    petle = list(_re.finditer(r"([^\s])\1{%d,}" % (min_ciag - 1), tekst))
    if not petle:
        return
    o = None
    if op:
        raw = open(op, "rb").read()
        try:
            o = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            o = raw.decode("cp1252", errors="replace")
    najdl = {}
    zgloszone = 0
    for m in petle:
        c, dl = m.group(1), len(m.group(0))
        if c not in najdl:
            najdl[c] = max((len(x.group(0)) for x in _re.finditer(_re.escape(c) + "+", o)), default=0) if o is not None else None
        if najdl[c] is None:
            podejrzana = dl >= 5 * min_ciag
        else:
            podejrzana = dl > 2 * najdl[c]
        if podejrzana:
            zgloszone += 1
            linia = tekst.count("\n", 0, m.start()) + 1
            if linie_petli is not None:
                linie_petli.add(linia)
            if zgloszone <= 5:
                problemy.append("KONTROLA: w wyniku %s, linia %d: ciag %d x '%s' (najdluzszy ciag tego znaku w oryginale: %s) - wyglada na petle "
                                "tlumaczenia DeepL (tekst za nia mogl zostac zgubiony)" % (nazwa, linia, dl, c, "brak oryginalu" if najdl[c] is None else najdl[c]))


def _pominiete_akapity(dl_o, dl_w):
    """Ktore linie z trescia oryginalu (indeksy w dl_o = dlugosci linii oryginalu) nie maja odpowiednika w wyniku (dl_w)?
    Dopasowanie programowaniem dynamicznym w waskim pasie po dlugosciach linii (tlumaczenie jest ok. 1.13x dluzsze).
    Zwraca posortowana liste indeksow pominietych linii oryginalu albo None, gdy sie nie da (np. wynik ma wiecej linii)."""
    import math
    n, m = len(dl_o), len(dl_w)
    k = n - m
    if k <= 0 or k > 60:
        return None
    szer = k + 6
    INF = 1e18
    dp = [[INF] * (szer + 1) for _ in range(n + 1)]
    prev = [[None] * (szer + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(n):
        for d in range(szer + 1):
            c = dp[i][d]
            if c >= INF:
                continue
            j = i - d
            if 0 <= j < m:                                          # dopasuj linie oryginalu i z linia wyniku j
                nc = c + abs(math.log((dl_w[j] + 5) / (1.13 * dl_o[i] + 5)))
                if nc < dp[i + 1][d]:
                    dp[i + 1][d] = nc
                    prev[i + 1][d] = (d, "m")
            if d + 1 <= szer:                                       # linia oryginalu pominieta w wyniku
                nc = c + 1.6
                if nc < dp[i + 1][d + 1]:
                    dp[i + 1][d + 1] = nc
                    prev[i + 1][d + 1] = (d, "s")
    if dp[n][k] >= INF:
        return None
    wynik, d, i = [], k, n
    while i > 0:
        pd, op = prev[i][d]
        if op == "s":
            wynik.append(i - 1)
        d, i = pd, i - 1
    return sorted(wynik)


def _sprawdz_akapity(nazwa, tekst, op, problemy, krotko=20):
    """Kontrola liczby linii z trescia: DeepL potrafi po cichu pominac akapit. Wynik z mniejsza liczba linii z trescia niz oryginal
    to problem (pominiecia linii do 'krotko' znakow sa tylko zgloszone jako INFO i nie blokuja)."""
    raw = open(op, "rb").read()
    try:
        o = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        o = raw.decode("cp1252", errors="replace")
    olines = o.replace("\r\n", "\n").split("\n")
    lo = [(i + 1, len(x.strip())) for i, x in enumerate(olines) if x.strip()]
    lw = [len(x.strip()) for x in tekst.split("\n") if x.strip()]
    if len(lw) == len(lo):
        return
    if len(lw) > len(lo):
        print("INFO: wynik %s ma wiecej linii z trescia niz oryginal (%d wobec %d) - mozliwy podzial linii" % (nazwa, len(lw), len(lo)))
        return
    if len(lo) - len(lw) == SCALONE_OK.get(nazwa, -1):
        return                                              # same koncowki zdan doklejone przez DeepL (zaakceptowane przy skladaniu dlugich linii)
    idx = _pominiete_akapity([l for _, l in lo], lw)
    if idx is None:
        problemy.append("KONTROLA: wynik %s ma mniej linii z trescia niz oryginal (%d wobec %d) - DeepL mogl pominac akapity (nie udalo sie ustalic ktore)"
                        % (nazwa, len(lw), len(lo)))
        return
    kon = [i for i in idx if _koncowka_zdania(olines, lo[i][0] - 1)]       # krotkie koncowki zawinietych zdan: DeepL dokleja je do poprzedniej linii
    duze = ["%d (%d zn.)" % lo[i] for i in idx if lo[i][1] > krotko and i not in kon]
    male = [str(lo[i][0]) for i in idx if lo[i][1] <= krotko or i in kon]
    if male:
        print("INFO: w wyniku %s brakuje %d krotkich linii oryginalu (do %d znakow lub koncowek zdan doklejonych do poprzedniej linii): linie %s" % (nazwa, len(male), krotko, ", ".join(male[:10])))
    if duze:
        problemy.append("KONTROLA: w wyniku %s brakuje %d akapitow oryginalu (DeepL je pominal lub scalil z sasiednia linia - zweryfikuj tlumaczeniem pliku pomocniczego): linie oryginalu %s" % (nazwa, len(duze), ", ".join(duze[:10])))


def zweryfikuj_wyniki(d, org, oryginaly, wyniki, min_ciag=60, kontrola_akapitow=True, min_run_slow=10, wd=None, metryki=None):
    """Kontrola, czy kazdy wynik jest zapisany i kompletny: istnieje, nie jest pusty, jest poprawnym UTF-8,
    nie ma znacznikow granic, nie ma 'petli' (dlugiego ciagu tego samego znaku, ktorego brak w oryginale) i nie jest
    podejrzanie maly wzgledem oryginalu (ucięte tlumaczenie)."""
    problemy = []
    for o, w in zip(oryginaly, wyniki):
        wp = os.path.join(wd or d, w)
        if not os.path.isfile(wp):
            problemy.append("KONTROLA: brak wyniku " + w)
            continue
        raw = open(wp, "rb").read()
        if not raw:
            problemy.append("KONTROLA: pusty wynik " + w)
            continue
        try:
            t = raw.decode("utf-8")
        except UnicodeDecodeError:
            problemy.append("KONTROLA: wynik %s nie jest poprawnym UTF-8" % w)
            continue
        if "=====[[" in t:
            problemy.append("KONTROLA: w wyniku %s pozostal znacznik granicy" % w)
        if not t.strip():
            problemy.append("KONTROLA: pusty wynik " + w)
        if any(MARK.fullmatch(line) for line in t.splitlines()):
            problemy.append("KONTROLA: w wyniku %s pozostal znacznik granicy" % w)
        if not t.endswith("\n"):
            problemy.append("KONTROLA: wynik %s nie konczy sie znakiem nowej linii" % w)
        op = next((x for x in (os.path.join(d, o), os.path.join(org, o)) if os.path.isfile(x)), None)
        if op:
            so = os.path.getsize(op)
            if so >= 2000 and len(raw) < 0.85 * so:
                problemy.append("KONTROLA: wynik %s jest podejrzanie krotki (%.2f rozmiaru oryginalu) - tlumaczenie moglo zostac ucięte"
                                % (w, len(raw) / so))
        linie_petli = set()
        if min_ciag > 0:
            _sprawdz_petle(w, t, op, min_ciag, problemy, linie_petli)
            if min_run_slow > 0:
                _sprawdz_petle_slow(w, t, op, problemy, min_run_slow, linie_petli)
        if metryki is not None:
            if not op:
                problemy.append("KONTROLA: brak oryginalu " + o)
            else:
                n = sum(bool(x.strip()) for x in czytaj(op).splitlines())
                npl = sum(bool(x.strip()) for x in t.splitlines())
                rz = ROZJAZD_LINII.get(w)
                # Uklad przesuniety o jedna linie moze miec tysiace roznych pozycji.
                # Nie sa to tysiace bledow tresci. Liczymy zmiane liczby jednostek.
                roznica = max(abs(rz["plan"]-rz["wynik"]), abs(rz["linie_plan"]-rz["linie_wynik"]), 1) if rz else abs(n-npl-SCALONE_OK.get(w,0))
                metryki[w] = {"oryginal": n, "wynik": npl, "roznica": roznica,
                    "petle": len(linie_petli), "linie_petli": sorted(linie_petli),
                    "uklad": rz, "stosunek_bajtow": len(raw)/max(1,os.path.getsize(op))}
        if kontrola_akapitow and op:
            _sprawdz_akapity(w, t, op, problemy)
        _raport_czkawki(w, t, op)
    return problemy


def ocen_tolerancje(problemy, weryf, metryki, prog):
    """Próg per dokument, nie średnia ukrywająca małe uszkodzone pliki."""
    twarde = [p for p in problemy if not any(
        p.startswith(w + ": NIE zlozono dlugich linii:") and m["uklad"]
        for w,m in metryki.items())]
    for p in weryf:
        if not any(
            p.startswith("KONTROLA: w wyniku "+w+", linia ") and "petle" in p
            or p.startswith("KONTROLA: w wyniku "+w+" jeszcze ") and "z petla slow" in p
            or p.startswith("KONTROLA: wynik "+w+" ma mniej linii z trescia")
            or p.startswith("KONTROLA: w wyniku "+w+" brakuje ") and "akapitow oryginalu" in p
            or p.startswith("KONTROLA: wynik "+w+" jest podejrzanie krotki")
            for w in metryki):
            twarde.append(p)
    for w,m in metryki.items():
        # Podejrzana dlugosc to sygnal, nie liczba brakujacych akapitow.
        # Bardzo krotki plik (mniej niz polowa bajtow przy duzym zrodle) pozostaje blokada.
        krotki = any(p.startswith("KONTROLA: wynik "+w+" jest podejrzanie krotki") for p in weryf)
        if krotki and m["stosunek_bajtow"] < 0.5:
            twarde.append(w+": bardzo krotki wynik (ponizej 50% rozmiaru zrodla)")
        m["punkty"] = m["roznica"] + m["petle"] + int(krotki)
        m["procent"] = 100*m["punkty"]/max(1,m["oryginal"])
        if m["punkty"] and (m["oryginal"] == 0 or m["procent"] >= prog):
            twarde.append("%s: prog tolerancji: %.4f%% >= %.2f%% (%d jednostek / %d linii EN)" %
                (w,m["procent"],prog,m["punkty"],m["oryginal"]))
    return twarde


def raport_rozbieznosci(d, metryki, prog, twarde, uwagi):
    import datetime
    org = os.path.join(d, "org")
    dest = d if twarde else org
    os.makedirs(dest, exist_ok=True)
    nazwa = "Raport rozbieznosci " + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".md"
    path = os.path.join(dest,nazwa)
    with open(path,"x",encoding="utf-8",newline="\n") as f:
        f.write("# Raport rozbieżności\n\n")
        f.write("Decyzja kontroli: "+("BLOKADA" if twarde else "AKCEPTACJA DO SPRZĄTANIA")+"\n\n")
        f.write("Próg: mniej niż %.2f%% w każdym dokumencie. Mianownik: niepuste linie EN. Licznik: różnica liczby jednostek planu (minimum 1 przy niezrekonstruowanym układzie), różnica liczby linii EN po poprawnej rekonstrukcji, liczba linii z pętlą oraz sygnał krótkiego wyniku. Nie jest to miara poprawności semantycznej.\n\n"%prog)
        for w,m in metryki.items():
            f.write("- %s: %d / %d (%.4f%%); rozbieżności linii: %d, linie z pętlą: %d, niepuste PL: %d; układ: %s\n" %
                (w,m["punkty"],m["oryginal"],m["procent"],m["roznica"],m["petle"],m["wynik"],m["uklad"] or "zgodny/bez planu"))
        for title,items in (("Blokady",twarde),("Wykryte uwagi",uwagi)):
            f.write("\n## "+title+"\n")
            for item in items:
                f.write("- "+item.replace("\n"," ")+"\n")
        f.flush()
        os.fsync(f.fileno())
    print("RAPORT ROZBIEZNOSCI:",path)


def wykonaj_sprzatanie(d, spis_nazwa, oryginaly, wyniki, tech, raport_nazwa, zachowaj):
    """Po pozytywnej kontroli: oryginaly -> org (z weryfikacja rozmiaru), pliki techniczne (scalenia i ich tlumaczenia,
    czesci i ich tlumaczenia, spis, archiwa .zip zawierajace wylacznie tlumaczenia z tej partii) -> KASOWANE
    (zachowaj=True: przenoszone do org). Niczego spoza tej listy nie rusza."""
    import zipfile
    org = os.path.join(d, "org")
    os.makedirs(org, exist_ok=True)
    chronione = {x.lower() for x in list(oryginaly) + list(wyniki)}
    przen, ostrz = [], []
    for o in dict.fromkeys(oryginaly):
        zrodlo, cel = os.path.join(d, o), os.path.join(org, o)
        if os.path.exists(zrodlo):
            if os.path.exists(cel):
                import filecmp
                if filecmp.cmp(zrodlo, cel, shallow=False):          # identyczna kopia: katalog glowny jej juz nie potrzebuje
                    os.remove(zrodlo)
                    przen.append(o)
                else:                                                  # nowsza wersja oryginalu: stara z org trafia do _zastapione, nowa do org
                    import datetime as _dtm
                    zast = os.path.join(d, "_zastapione")
                    os.makedirs(zast, exist_ok=True)
                    stara = os.path.join(zast, o)
                    if os.path.exists(stara):
                        stara = os.path.join(zast, "%s__%s%s" % (os.path.splitext(o)[0], _dtm.datetime.now().strftime("%Y%m%d_%H%M%S"), os.path.splitext(o)[1]))
                    _przenies(cel, stara)
                    _przenies(zrodlo, cel)
                    przen.append(o)
                    ostrz.append("INFO: nowsza wersja oryginalu %s zastapila wersje w org (stara zachowana w _zastapione)" % o)
            else:
                rozm = os.path.getsize(zrodlo)
                _przenies(zrodlo, cel)
                if os.path.exists(cel) and os.path.getsize(cel) == rozm:
                    przen.append(o)
                else:
                    ostrz.append("BLAD przenoszenia oryginalu " + o)
    brak_org = [o for o in dict.fromkeys(oryginaly) if not os.path.exists(os.path.join(org, o))]
    rp, rc = os.path.join(d, raport_nazwa), os.path.join(org, raport_nazwa)
    if os.path.exists(rp) and not os.path.exists(rc):
        _przenies(rp, rc)
        przen.append(raport_nazwa)
    print("ORG: przeniesiono %d plikow do %s (oryginaly%s)" % (len(przen), org, " i raport naprawy" if raport_nazwa in przen else ""))
    for w in ostrz:
        print("UWAGA: ORG:", w)
    if brak_org:
        print("UWAGA: SPRZATANIE: w org brakuje %d oryginalow (np. %s) - pliki techniczne zostaja, niczego nie kasuje" % (len(brak_org), brak_org[0]))
        return
    oczek_pl = {t.lower() for t in tech if t.endswith(" pl.txt")}
    dup_do_usuniecia = []                 # kolejne pobrania tego samego tlumaczenia z DeepL: "X pl (1).txt", "X pl (2).txt"
    for baza in (d, org):
        for f in sorted(os.listdir(baza)):
            m = re.match(r"^(.+ pl) \(\d+\)\.txt$", f)
            if not m or (m.group(1) + ".txt").lower() not in oczek_pl:
                continue
            pk, pf = os.path.join(baza, m.group(1) + ".txt"), os.path.join(baza, f)
            if os.path.isfile(pk) and open(pk, "rb").read() == open(pf, "rb").read():
                dup_do_usuniecia.append(pf)
            else:
                print("UWAGA: SPRZATANIE: %s wyglada na kolejne pobranie z DeepL, ale rozni sie od %s.txt (lub go brak) - zostawiam" % (f, m.group(1)))
    usuniete, przeniesione_tech = [], []
    for n in dict.fromkeys(list(tech) + [spis_nazwa]):
        if n.lower() in chronione:
            continue
        for baza in (d, org):
            pth = os.path.join(baza, n)
            if not os.path.isfile(pth):
                continue
            rozm = os.path.getsize(pth)
            if zachowaj:
                if baza == d and not os.path.exists(os.path.join(org, n)):
                    _przenies(pth, os.path.join(org, n))
                    przeniesione_tech.append(n)
            else:
                _usun(pth)
                if os.path.exists(pth):
                    print("UWAGA: SPRZATANIE: nie udalo sie usunac", pth)
                else:
                    usuniete.append((n, rozm))
    for pf in dup_do_usuniecia:
        rozm = os.path.getsize(pf)
        if zachowaj:
            if os.path.dirname(pf) == d and not os.path.exists(os.path.join(org, os.path.basename(pf))):
                _przenies(pf, os.path.join(org, os.path.basename(pf)))
                przeniesione_tech.append(os.path.basename(pf))
        else:
            _usun(pf)
            if os.path.exists(pf):
                print("UWAGA: SPRZATANIE: nie udalo sie usunac", pf)
            else:
                usuniete.append((os.path.basename(pf), rozm))
    for baza in (d, org):
        for z in sorted(f for f in os.listdir(baza) if f.lower().endswith(".zip") and not f.lower().startswith("_scalitre_") and os.path.isfile(os.path.join(baza, f))):
            zp = os.path.join(baza, z)
            try:
                with zipfile.ZipFile(zp) as zf:
                    wpisy = [os.path.basename(i.filename.replace("\\", "/")).lower() for i in zf.infolist() if not i.is_dir()]
            except zipfile.BadZipFile:
                print("UWAGA: SPRZATANIE: archiwum %s jest uszkodzone - zostawiam" % z)
                continue
            if wpisy and all(w in oczek_pl for w in wpisy):
                rozm = os.path.getsize(zp)
                if zachowaj:
                    if baza == d and not os.path.exists(os.path.join(org, z)):
                        _przenies(zp, os.path.join(org, z))
                        przeniesione_tech.append(z)
                else:
                    _usun(zp)
                    if os.path.exists(zp):
                        print("UWAGA: SPRZATANIE: nie udalo sie usunac", zp)
                    else:
                        usuniete.append((z, rozm))
            else:
                print("UWAGA: SPRZATANIE: archiwum %s zawiera pliki spoza tej partii - zostawiam" % z)
    if zachowaj:
        print("SPRZATANIE: pliki techniczne przeniesione do org (--zachowaj-techniczne): %d" % len(przeniesione_tech))
    else:
        print("SPRZATANIE: skasowano %d plikow technicznych (%d B lacznie)" % (len(usuniete), sum(r for _, r in usuniete)))
        for n, r in usuniete:
            print("   - %s (%d B)" % (n, r))
        # pliki pomocnicze dodatkowych tlumaczen (petle, pominiete akapity): zasada Darka - zawsze na koniec je sprzatamy (do Kosza)
        pomocnicze = []
        for f in sorted(os.listdir(d)):
            pf = os.path.join(d, f)
            if re.match(r"^DO_PRZETLUMACZENIA_.*\.txt$", f) and os.path.isfile(pf):
                if _do_kosza(pf) or _usun(pf):
                    pomocnicze.append(f)
                else:
                    print("UWAGA: SPRZATANIE: nie udalo sie usunac pliku pomocniczego", pf)
        if pomocnicze:
            print("SPRZATANIE: pliki pomocnicze DO_PRZETLUMACZENIA_* przeniesione do Kosza: %d (%s)" % (len(pomocnicze), ", ".join(pomocnicze)))
    gl = [f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))]
    print("STAN KONCOWY: katalog glowny: %d plikow (w tym %d tlumaczen), org: %d plikow" % (len(gl), sum(1 for f in gl if f.lower() in {w.lower() for w in wyniki}), len(os.listdir(org))))
    kopie_zostaly = [f for f in gl if re.search(r"_copy\(\d+\)\.txt$", f, re.I)]
    if kopie_zostaly:
        print("INFO: w katalogu zostalo %d kopii _copy(N) (nie tlumaczone): uruchom scal - porowna ich tresc z oryginalami (inna tresc: nazwa ver 2 i scalanie, ta sama tresc: pomijana)" % len(kopie_zostaly))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("katalog")
    ap.add_argument("--nadpisz", action="store_true", help="(domyslne; zachowane dla zgodnosci) nadpisuj istniejace pliki wynikowe; ich stare wersje trafiaja najpierw do zipa w katalogu roboczym (tymczasowo)")
    ap.add_argument("--nie-nadpisuj", action="store_true", help="NIE nadpisuj istniejacych plikow wynikowych: pomijaj je i zglaszaj (stare zachowanie sprzed 2026-10-28)")
    ap.add_argument("--bez-org", action="store_true", help="nie przenos plikow zrodlowych do podkatalogu org")
    ap.add_argument("--bez-zip", action="store_true", help="nie uzupelniaj brakujacych tlumaczen z archiwow .zip w katalogu")
    ap.add_argument("--max-fffd", type=int, default=10,
                    help="ile znakow U+FFFD w jednym przetlumaczonym pliku usuwac automatycznie (0 = nie usuwaj; wiecej = ostrzezenie)")
    ap.add_argument("--zachowaj-techniczne", action="store_true",
                    help="pliki techniczne (scalenia, spis, czesci, zip) przenies do org zamiast je kasowac")
    ap.add_argument("--tylko-sprzatanie", action="store_true",
                    help="tylko kontrola kompletnosci i sprzatanie (bez rozdzielania) - dla katalogu rozdzielonego wczesniej")
    ap.add_argument("--min-ciag", type=int, default=60,
                    help="od ilu powtorzen jednego znaku ciag w wyniku jest sprawdzany jako mozliwa petla DeepL (0 = wylacz kontrole)")
    ap.add_argument("--min-petla-slow", type=int, default=10,
                    help="od ilu powtorzen tego samego slowa/frazy obok siebie linia wyniku jest uznawana za petle slow DeepL i blokuje sprzatanie (domyslnie 10; 0 = wylacz te jedna kontrole). Podnies, gdy kontrola zglasza falszywy alarm, np. onomatopeje 'klik, klik, klik...' (prawdziwe petle maja zwykle >= 19 powtorzen)")
    ap.add_argument("--bez-kontroli-akapitow", action="store_true",
                    help="wylacz kontrole liczby linii z trescia (wykrywanie akapitow pominietych przez DeepL)")
    ap.add_argument("--bez-poprawek", action="store_true", help="nie stosuj slownika poprawek DeepL (poprawki_deepl.txt) przy zapisie wynikow")
    ap.add_argument("--bez-czkawki", action="store_true", help="wylacz krok czkawki (podwojone slowa i bledy na WIELKICH LITERACH, porownanie z oryginalem)")
    ap.add_argument("--czkawka-raport", action="store_true", help="krok czkawki tylko raportuje (bez bezpiecznych autopoprawek)")
    ap.add_argument("--tylko-poprawki", action="store_true",
                    help="tylko zastosuj slownik poprawek DeepL do istniejacych tlumaczen ' pl.txt' w katalogu (bez rozdzielania i sprzatania)")
    ap.add_argument("--sucho", action="store_true", help="z --tylko-poprawki / --tylko-tury-pl: tylko policz, nic nie zapisuj")
    ap.add_argument("--bez-tur-pl", action="store_true", help="NIE tnij linii gotowych tlumaczen w zmianach mowcy (domyslnie po udanym sprzataniu linie sa ciete w ” „)")
    ap.add_argument("--bez-narracji-pl", action="store_true", help="przy ciecia tur w tlumaczeniach NIE tnij miedzy narracja a wypowiedzia (po '.', '!', '?' przed „); ciecie ” „ zostaje")
    ap.add_argument("--tury-sep", choices=["auto", "pusta", "nowa"], default="auto", help="odstep miedzy odcinkami po ucieciu: auto (pusta linia, gdy plik uzywa pustych linii miedzy akapitami), pusta, nowa")
    ap.add_argument("--tylko-tury-pl", action="store_true", help="tylko tnij linie w zmianach mowcy w istniejacych tlumaczeniach ' pl.txt' katalogu (bez rozdzielania i sprzatania)")
    ap.add_argument("--kopia", default="", help="z --tylko-tury-pl / --tylko-akapity: zapisz w tym zipie wersje zmienianych plikow sprzed zmiany")
    ap.add_argument("--bez-akapitow", action="store_true", help="NIE lacz twardo zawinietych linii w akapity (domyslnie po udanym sprzataniu, przed cieciem tur)")
    ap.add_argument("--akapity-wymus", action="store_true", help="lacz zawiniete bloki takze w plikach, ktore nie przekraczaja progu 30%% (domyslnie takie pliki sa pomijane)")
    ap.add_argument("--tylko-akapity", action="store_true", help="tylko lacz twardo zawiniete linie w akapity w istniejacych tlumaczeniach ' pl.txt' katalogu (z --sucho: tylko policz)")
    ap.add_argument("--bez-raportu", action="store_true", help="nie zapisuj pliku 'Raport tlumaczen katalogu <NAZWA>.md' po zakonczeniu pracy")
    ap.add_argument("--tylko-raport", action="store_true", help="tylko zapisz (ponownie) 'Raport tlumaczen katalogu <NAZWA>.md' dla istniejacych tlumaczen katalogu (oryginaly w org)")
    ap.add_argument("--tylko-podmien", action="store_true", help="awaryjnie: podmien stare tlumaczenia nowymi z podkatalogu _nowe_tlumaczenia (bez ponownej kontroli); stare ida do zipa w katalogu roboczym (tymczasowo)")
    ap.add_argument("--tolerancja", type=float, default=0.0, help="prog procentowy per dokument, 0 = rygorystycznie")
    a = ap.parse_args()
    if not 0 <= a.tolerancja <= 5:
        ap.error("tolerancja musi wynosic od 0 do 5")
    a.nadpisz = not a.nie_nadpisuj        # od 2026-10-28 nadpisywanie jest domyslne
    d = os.path.normpath(a.katalog)
    reguly = [] if a.bez_poprawek else wczytaj_poprawki()
    czk_tryb = "wylaczone" if a.bez_czkawki else ("raport" if a.czkawka_raport else "napraw")
    zam_licznik, zam_plikow = collections.Counter(), [0]
    if a.tylko_poprawki:
        return tylko_poprawki(d, reguly, a.sucho)
    if a.tylko_tury_pl:
        return tylko_tury_pl(d, a.tury_sep, a.sucho, a.kopia or None, not a.bez_narracji_pl)
    if a.tylko_akapity:
        return tylko_akapity(d, a.sucho, a.kopia or None, a.akapity_wymus)
    if a.tylko_raport:
        return tylko_raport(d, reguly)
    if a.tylko_podmien:
        print("BLAD: awaryjna podmiana bez kontroli jest wylaczona; uzyj ROZDZIEL lub kontrolowanego sprzatania.")
        return 2
    spis_nazwa = os.path.basename(d) + "_spis_scalenia.txt"
    spis_path = os.path.join(d, spis_nazwa)
    if not os.path.exists(spis_path):            # katalog zmienil nazwe po scaleniu (np. Katalog_3 -> Katalog_4): pliki techniczne maja stary przedrostek
        inne = sorted(f for f in os.listdir(d) if f.lower().endswith("_spis_scalenia.txt") and os.path.isfile(os.path.join(d, f)))
        if len(inne) == 1:
            print("INFO: katalog zmienil nazwe po scaleniu - uzywam spisu %s (serie _all_N i ich tlumaczenia maja ten sam stary przedrostek)" % inne[0])
            spis_nazwa = inne[0]
            spis_path = os.path.join(d, spis_nazwa)
        elif len(inne) > 1:
            print("BLAD: brak spisu %s, a w katalogu jest kilka innych spisow (%s) - nie wiem, ktory wybrac" % (spis_nazwa, ", ".join(inne)))
            return 1
    if a.tylko_sprzatanie and not os.path.exists(spis_path):
        org_d = os.path.join(d, "org")
        inne_org = sorted(f for f in os.listdir(org_d) if f.lower().endswith("_spis_scalenia.txt")) if os.path.isdir(org_d) else []
        if os.path.exists(os.path.join(org_d, spis_nazwa)):
            spis_path = os.path.join(org_d, spis_nazwa)       # spis zostal w org po wczesniejszym rozdzieleniu
        elif len(inne_org) == 1:
            spis_nazwa = inne_org[0]
            spis_path = os.path.join(org_d, spis_nazwa)       # ... pod starym przedrostkiem (katalog zmienil nazwe)
    if not os.path.exists(spis_path):
        print("BLAD: brak pliku spisu:", spis_path)
        if os.path.exists(os.path.join(d, "org", os.path.basename(spis_path))):
            print("      Spis jest w podkatalogu org - pliki zrodlowe zostaly juz przeniesione po poprzednim rozdzieleniu.")
        return 1
    pliki, nazwy, w_pliku, podzielone = parsuj_spis(spis_path)
    if a.tylko_sprzatanie:      # sama kontrola kompletnosci i sprzatanie, bez rozdzielania
        blokady = sprawdz_stan_kontroli(d, spis_path)
        if blokady:
            for b in blokady:
                print("UWAGA: BLOKADA STRUKTURY:", b)
            print("SPRZATANIE: nic nie przenosze ani nie kasuje.")
            return 2
        oryginaly, wyniki, tech = oczekiwane_pliki(nazwy, pliki, podzielone)
        wd = os.path.join(d, STAGING)
        if os.path.isdir(wd) and any(os.path.isfile(os.path.join(wd, w)) for w in wyniki):
            print("ETAPOWANIE: wykryto podkatalog %s - kontroluje i obrabiam nowe wyniki stamtad; stare tlumaczenia w katalogu glownym zostana zastapione dopiero po sukcesie" % STAGING)
        else:
            wd = d
        brak = [w for w in wyniki if not os.path.exists(os.path.join(wd, w))]
        weryf = [] if brak else zweryfikuj_wyniki(d, os.path.join(d, "org"), oryginaly, wyniki, a.min_ciag, not a.bez_kontroli_akapitow, a.min_petla_slow, wd)
        for w in brak:
            print("UWAGA: BRAK wyniku:", w)
        for w in weryf:
            print("UWAGA:", w)
        if brak or weryf or not wyniki:
            print("SPRZATANIE: nic nie przenosze i niczego nie kasuje - kontrola nie przeszla (brakujace wyniki: %d, uwagi: %d)" % (len(brak), len(weryf)))
            if wd != d:
                print("ETAPOWANIE: STARE TLUMACZENIA W KATALOGU GLOWNYM ZOSTALY NIETKNIETE; nowe wyniki czekaja w %s (popraw je tam i uruchom ponownie --tylko-sprzatanie)" % STAGING)
            return 2
        print("KONTROLA: %d z %d wynikow zapisanych i kompletnych" % (len(wyniki), len(wyniki)))
        wykonaj_sprzatanie(d, spis_nazwa, oryginaly, wyniki, tech, os.path.basename(d) + "_raport_naprawy.txt", a.zachowaj_techniczne)
        if not a.bez_akapitow and all(os.path.exists(os.path.join(d, "org", o)) for o in oryginaly):
            postprodukcja_akapity(d, wyniki, a.akapity_wymus, wd)
        if not a.bez_tur_pl and all(os.path.exists(os.path.join(d, "org", o)) for o in oryginaly):
            postprodukcja_tury(d, wyniki, a.tury_sep, not a.bez_narracji_pl, wd)
        promuj_nowe_wyniki(d, wd, wyniki)                # podmiana starych tlumaczen nowymi: dopiero po sukcesie wszystkich etapow
        if not a.bez_raportu:
            ctx_s = None
            if KOPIA_NADPISANIA[0] and _raport_modul():
                ctx_s = _raport_modul().wczytaj_przebieg(d) or None
                if ctx_s is not None:
                    ctx_s["kopia_zip"] = KOPIA_NADPISANIA[0]
            zapisz_raport_katalogu(d, wyniki, ctx_s, reguly)
        return 0
    zapisz_stan_kontroli(d, spis_path, "pending")
    if not a.bez_zip:   # brakujace przetlumaczone pliki wypakuj z archiwum .zip z DeepL (jesli lezy w katalogu)
        oczek_pl = [pl[:-4] + " pl.txt" for pl in pliki] + [c[:-4] + " pl.txt" for _, cz in podzielone for c in cz]
        uzupelnij_z_zip(d, oczek_pl)
    wd = d                      # katalog wynikow; przy PONOWNYM tlumaczeniu (w katalogu sa stare wyniki) nowe powstaja w podkatalogu etapowania
    if a.nadpisz:
        ist = [w for w in oczekiwane_pliki(nazwy, pliki, podzielone)[1] if os.path.isfile(os.path.join(d, w))]
        if ist:
            import shutil
            wd = os.path.join(d, STAGING)
            if os.path.isdir(wd):
                shutil.rmtree(wd)                 # pozostalosc po wczesniejszym, niedokonczonym przebiegu: ten przebieg ja zastepuje
            os.makedirs(wd)
            print("ETAPOWANIE: w katalogu jest %d starych tlumaczen. Nowe powstaja w podkatalogu %s i zastapia stare DOPIERO po przejsciu wszystkich etapow (kontrola, sprzatanie, akapity, ciecie tur); do tego czasu stare zostaja nietkniete" % (len(ist), STAGING))
    problemy, zapisane = [], 0
    TEKSTY_CZESCI = {}                         # nr czesci duzego pliku -> przetlumaczony tekst (skladane po przejrzeniu calej serii)
    naprawy = []                                                   # usuniete znaki U+FFFD (do raportu)
    raport_nazwa = os.path.basename(d) + "_raport_naprawy.txt"

    for plik in pliki:
        pl_name = plik[:-4] + " pl.txt"
        pl_path = os.path.join(d, pl_name)
        if not os.path.exists(pl_path):
            problemy.append("BRAK przetlumaczonego pliku: " + pl_name)
            continue
        czesci, cur, przed = {}, None, []
        tekst_pl = napraw_fffd(czytaj(pl_path), pl_name, a.max_fffd, naprawy, nazwy)
        sprawdz_pl(pl_name, pl_path, tekst_pl, problemy)
        for line in tekst_pl.split("\n"):
            m = MARK.match(line)
            if m:
                cur = int(m.group(1))
                if cur in czesci:
                    problemy.append("%s: znacznik %d wystapil wiecej niz raz" % (pl_name, cur))
                czesci.setdefault(cur, [])
            elif cur is None:
                przed.append(line)
            else:
                czesci[cur].append(line)
        if any(x.strip() for x in przed):
            problemy.append("%s: tekst przed pierwszym znacznikiem (nie zapisany)" % pl_name)
        oczek, znal = w_pliku[plik], set(czesci)
        if list(czesci) != oczek:
            problemy.append("%s: niezgodna kolejnosc lub komplet znacznikow" % pl_name)
        for nr in oczek:
            if nr in czesci and not any(x.strip() for x in czesci[nr]):
                problemy.append("%s: pusta sekcja znacznika %d" % (pl_name,nr))
            if nr not in znal:
                problemy.append("%s: BRAK znacznika %d (%s) - tego pliku nie rozdzielono" % (pl_name, nr, _etyk(nazwy, nr)))
        for nr in sorted(znal - set(oczek)):
            problemy.append("%s: nadmiarowy znacznik %d (nie ma go w spisie dla tego pliku)" % (pl_name, nr))
        # Gdy brakuje znacznika, tekst tego pliku skleilby sie z POPRZEDNIM - jego nie zapisujemy
        podejrzane = {oczek[i - 1] for i, nr in enumerate(oczek) if nr not in znal and i > 0}
        for nr in oczek:
            if nr not in czesci:
                continue
            if nr in podejrzane:
                problemy.append("%s: %s (%d) NIE zapisano - nastepny plik nie ma znacznika, tekst moglby sie skleic"
                                % (pl_name, _etyk(nazwy, nr), nr))
                continue
            if nr in WIRT:                     # czesc duzego pliku: skladamy dopiero, gdy sa WSZYSTKIE czesci serii
                TEKSTY_CZESCI[nr] = "\n".join(czesci[nr]).strip("\n") + "\n"
                continue
            tekst = "\n".join(czesci[nr]).strip("\n") + "\n"
            out_name = nazwy[nr][:-4] + " pl.txt"
            out_path = os.path.join(wd, out_name)
            if os.path.exists(out_path) and not a.nadpisz:
                problemy.append("POMINIETO (plik juz istnieje; uruchomiono z --nie-nadpisuj): " + out_name)
                continue
            tekst = zloz_dzielone(tekst, nazwy[nr], d, problemy, out_name)
            tekst, _zl = zastosuj_poprawki(tekst, reguly)
            tekst = krok_czkawki(tekst, nazwy[nr], d, out_name, czk_tryb)
            if _zl:
                zam_licznik.update(_zl)
                zam_plikow[0] += 1
            with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(tekst)
            zapisane += 1
            print("OK", out_name, len(tekst.encode("utf-8")), "bajtow")
    # Skladanie duzych plikow z czesci rozrzuconych po seriach Katalog_all_N pl.txt: tylko gdy sa WSZYSTKIE czesci (inaczej nic nie zapisujemy)
    for orig, nrs in sorted(WIRT_CZESCI.items(), key=lambda kv: kv[0].lower()):
        out_name = orig[:-4] + " pl.txt"
        out_path = os.path.join(wd, out_name)
        m_ = WIRT[nrs[0]][2]
        if len(nrs) != m_ or [WIRT[x][1] for x in nrs] != list(range(1, m_ + 1)):
            problemy.append("%s: spis jest niekompletny (czesci %s z %d) - nie zlozono" % (out_name, [WIRT[x][1] for x in nrs], m_))
            continue
        brak = [x for x in nrs if x not in TEKSTY_CZESCI]
        if brak:
            problemy.append("%s: nie zlozono - BRAK czesci %s z %d (numery znacznikow %s); sprawdz, czy wszystkie tlumaczenia serii _all_N pl.txt sa zapisane"
                            % (out_name, ", ".join(str(WIRT[x][1]) for x in brak), m_, ", ".join(str(x) for x in brak)))
            continue
        if os.path.exists(out_path) and not a.nadpisz:
            problemy.append("POMINIETO (plik juz istnieje; uruchomiono z --nie-nadpisuj): " + out_name)
            continue
        tekst = TEKSTY_CZESCI[nrs[0]].strip("\n") + "\n"
        for x in nrs[1:]:
            tekst += "\n" * WIRT[x][3] + TEKSTY_CZESCI[x].strip("\n") + "\n"
        tekst = zloz_dzielone(tekst, orig, d, problemy, out_name)
        tekst, _zl = zastosuj_poprawki(tekst, reguly)
        tekst = krok_czkawki(tekst, orig, d, out_name, czk_tryb)
        if _zl:
            zam_licznik.update(_zl)
            zam_plikow[0] += 1
        with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(tekst)
        zapisane += 1
        print("OK (zlozono z %d czesci z serii tlumaczen)" % len(nrs), out_name, len(tekst.encode("utf-8")), "bajtow")
    # Skladanie przetlumaczonych czesci duzych plikow (STARY format): Nazwa_1 pl.txt + Nazwa_2 pl.txt + ... -> Nazwa pl.txt
    for orig, czesci_nazwy in podzielone:
        out_name = orig[:-4] + " pl.txt"
        out_path = os.path.join(wd, out_name)
        pl_czesci = [c[:-4] + " pl.txt" for c in czesci_nazwy]
        brak = [c for c in pl_czesci if not os.path.exists(os.path.join(d, c))]
        if brak:
            problemy.append("%s: nie zlozono - BRAK przetlumaczonych czesci: %s" % (out_name, ", ".join(brak)))
            continue
        if os.path.exists(out_path) and not a.nadpisz:
            problemy.append("POMINIETO (plik juz istnieje; uruchomiono z --nie-nadpisuj): " + out_name)
            continue
        kawalki = []
        for c in pl_czesci:
            t = napraw_fffd(czytaj(os.path.join(d, c)), c, a.max_fffd, naprawy, None, orig)
            sprawdz_pl(c, os.path.join(d, c), t, problemy)
            kawalki.append(t)
        if all(cn in PRZERWY for cn in czesci_nazwy[1:]):
            # nowy format spisu: czesci nie maja pustych linii na brzegach, a liczba pustych linii miedzy nimi jest w spisie
            tekst = kawalki[0].strip("\n") + "\n"
            for cn, kw in zip(czesci_nazwy[1:], kawalki[1:]):
                tekst += "\n" * PRZERWY[cn] + kw.strip("\n") + "\n"
        else:                                       # starszy spis (bez informacji o przerwach): laczenie bez zmian
            tekst = "".join(k if k.endswith("\n") else k + "\n" for k in kawalki)
        tekst = zloz_dzielone(tekst, orig, d, problemy, out_name)
        tekst, _zl = zastosuj_poprawki(tekst, reguly)
        tekst = krok_czkawki(tekst, orig, d, out_name, czk_tryb)
        if _zl:
            zam_licznik.update(_zl)
            zam_plikow[0] += 1
        with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(tekst)
        zapisane += 1
        print("OK (zlozono z %d czesci)" % len(pl_czesci), out_name, len(tekst.encode("utf-8")), "bajtow")
    print("Zapisano plikow:", zapisane, "(UTF-8 bez BOM, konce linii LF)")
    if zam_licznik:
        print("POPRAWKI SLOWNIKOWE: %d zamian w %d plikach (%s)" % (sum(zam_licznik.values()), zam_plikow[0], ", ".join("%s=%d" % kv for kv in zam_licznik.most_common())))
    podsumuj_czkawke(d, raport_nazwa)
    for p in problemy:
        print("UWAGA:", p)
    if naprawy:   # raport z automatycznego usuwania znakow U+FFFD (tez zapisywany do pliku)
        import datetime
        lacznie = sum(x["ile"] for x in naprawy)
        raport = ["NAPRAWA U+FFFD: usunieto %d znak(ow) w %d miejscu(ach) (limit na plik: %d)" % (lacznie, len(naprawy), a.max_fffd)]
        for x in naprawy:
            if x["nr"] is not None:
                gdzie = "plik nr %d%s%s" % (x["nr"], " '%s'" % x["nazwa"] if x["nazwa"] else "",
                        ", linia %d wyniku '%s'" % (x["wynik_linia"], x["nazwa"][:-4] + " pl.txt") if x["nazwa"] else "")
            else:
                gdzie = "czesc duzego pliku '%s'" % x["zrodlo"] if x["zrodlo"] else "poza znacznikami"
            raport.append("   - '%s', linia %d (%s), znakow w linii: %d" % (x["plik"], x["linia"], gdzie, x["ile"]))
        for l in raport:
            print(l)
        with open(os.path.join(d, raport_nazwa), "a", encoding="utf-8", newline="\n") as fh:
            fh.write("%s\n%s\n\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "\n".join(raport)))

    czk_linie = [("poprawiono: %s l.%d '%s' -> '%s'" % (e, w["linia"], w["slowo"], w["tok"])) if w.get("poprawiono") else
                 ("do przegladu: %s l.%d [%s] '%s' | PL: ...%s... | EN: ...%s..." % (e, w["linia"], w["klasa"], w["slowo"], w["pl"].replace("\n", " "), w["en"].replace("\n", " ")))
                 for e, w in CZK_WPISY]
    import datetime as _dt
    ctx_przebiegu = {"czas": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "komputer": os.environ.get("COMPUTERNAME", ""), "zam": dict(zam_licznik), "zam_plikow": zam_plikow[0],
                     "czk_linie": czk_linie, "czk_uzasadnione": CZK_INNE[0], "ffd_znakow": sum(x["ile"] for x in naprawy), "ffd_miejsc": len(naprawy),
                     "uwagi": list(problemy), "kopia_zip": KOPIA_NADPISANIA[0]}
    if not a.bez_raportu:          # dane przebiegu czekaja na raport (zapisywany po udanym sprzataniu; raport kasuje ten plik)
        _rk = _raport_modul()
        if _rk:
            try:
                _rk.zapisz_przebieg(d, ctx_przebiegu)
            except Exception:
                pass
    # Utrwalamy nie tylko bledy kontroli koncowej, ale tez bledy rekonstrukcji.
    zapisz_stan_kontroli(d, spis_path, "blocked" if problemy else "ready", problemy)
    # Kontrola kompletnosci; gdy wszystko OK: oryginaly do org, pliki techniczne kasowane (--zachowaj-techniczne: do org)
    if a.bez_org:
        print("ORG: pominieto (--bez-org)")
        if wd != d:                                 # bez kontroli nie ma na co czekac: podmiana od razu, o ile nic nie zgloszono
            if problemy:
                print("ETAPOWANIE: zgloszono uwagi - STARE TLUMACZENIA ZOSTALY NIETKNIETE; nowe wyniki czekaja w %s" % STAGING)
            else:
                promuj_nowe_wyniki(d, wd, oczekiwane_pliki(nazwy, pliki, podzielone)[1])
    else:
        krytyczne = list(problemy)
        oryginaly, wyniki, tech = oczekiwane_pliki(nazwy, pliki, podzielone)
        brak_wynikow = [w for w in wyniki if not os.path.exists(os.path.join(wd, w))]
        metryki = {} if a.tolerancja else None
        weryf = [] if brak_wynikow else zweryfikuj_wyniki(d, os.path.join(d, "org"), oryginaly, wyniki, a.min_ciag, not a.bez_kontroli_akapitow, a.min_petla_slow, wd, metryki)
        for w in weryf:
            print("UWAGA:", w)
        wszystkie = krytyczne + weryf
        post_wyniki = wyniki
        if a.tolerancja:
            krytyczne = ocen_tolerancje(krytyczne, weryf, metryki, a.tolerancja)
            if not wyniki:
                krytyczne.append("Brak wynikow do rozdzielenia.")
            if brak_wynikow:
                krytyczne.extend("BRAK wyniku "+w for w in brak_wynikow)
            raport_rozbieznosci(d, metryki, a.tolerancja, krytyczne, wszystkie)
            for w in krytyczne:
                print("BLOKADA:", w)
            for w,m in metryki.items():
                if m["punkty"]:
                    print("TOLERANCJA: %s: %.4f%% (%d/%d)" % (w,m["procent"],m["punkty"],m["oryginal"]))
            # Nie przeformatowuj dokumentow, ktorych ukladu nie udalo sie odtworzyc.
            post_wyniki = [w for w in wyniki if w not in ROZJAZD_LINII]
            if wszystkie and not krytyczne:
                print("TOLERANCJA: zaakceptowano rozbieznosci; raport zapisany, kontynuacja sprzatania.")
            problemy = list(krytyczne)
            weryf = []
        else:
            problemy.extend(weryf)
        zapisz_stan_kontroli(d, spis_path, "blocked" if krytyczne or brak_wynikow or not wyniki or weryf else "ready",
                            krytyczne + ["BRAK wyniku " + w for w in brak_wynikow], weryf,
                            wszystkie if a.tolerancja and not krytyczne else ())
        if krytyczne or brak_wynikow or weryf or not wyniki:
            if not problemy:
                problemy.append("Brak kompletnych wynikow.")
            print("ORG: nie przenosze plikow i niczego nie kasuje - rozdzielanie niekompletne (ostrzezenia: %d, brakujace wyniki: %d, uwagi kontroli: %d)"
                  % (len(krytyczne), len(brak_wynikow), len(weryf)))
            if wd != d:
                print("ETAPOWANIE: STARE TLUMACZENIA W KATALOGU GLOWNYM ZOSTALY NIETKNIETE; nowe wyniki czekaja w %s (przekroczono prog lub wykryto blad blokujacy; pakiet naprawczy jest dostepny na zadanie)" % STAGING)
        else:
            print("KONTROLA: %d z %d wynikow zapisanych i kompletnych" % (len(wyniki), len(wyniki)))
            wykonaj_sprzatanie(d, spis_nazwa, oryginaly, wyniki, tech, raport_nazwa, a.zachowaj_techniczne)
            if not a.bez_akapitow and all(os.path.exists(os.path.join(d, "org", o)) for o in oryginaly):
                postprodukcja_akapity(d, post_wyniki, a.akapity_wymus, wd)
            if not a.bez_tur_pl and all(os.path.exists(os.path.join(d, "org", o)) for o in oryginaly):
                postprodukcja_tury(d, post_wyniki, a.tury_sep, not a.bez_narracji_pl, wd)
            promuj_nowe_wyniki(d, wd, wyniki)            # podmiana starych tlumaczen nowymi: dopiero po sukcesie wszystkich etapow
            ctx_przebiegu["kopia_zip"] = KOPIA_NADPISANIA[0]
            raport = zapisz_raport_katalogu(d, wyniki, ctx_przebiegu, reguly) if not a.bez_raportu else None
            if (raport and os.path.isfile(raport)
                and all(os.path.isfile(os.path.join(d,"org",o)) for o in oryginaly)
                and all(os.path.isfile(os.path.join(d,w)) and os.path.getsize(os.path.join(d,w))>0 for w in wyniki)
                and all(not os.path.exists(os.path.join(d,n)) for n in list(tech)+[spis_nazwa])
                and not a.zachowaj_techniczne):
                print("SCALITRE: POTWIERDZONO ZAKONCZENIE")
            elif not a.zachowaj_techniczne and not a.bez_raportu:
                print("UWAGA: nie potwierdzono pelnego sprzatania; kopie pozostaja.")
                problemy.append("niepotwierdzone zakonczenie")
    if not problemy and not a.sucho:
        try:
            from pathlib import Path
            import subprocess
            prog = Path(__file__).resolve().parents[2]
            sys.path.insert(0, str(prog))
            from diagnostyka_runtime import python_diagnostyki
            diag = prog / "diagnostyka" / "diagnostyka_lokalna.py"
            if diag.is_file():
                rc_diag = subprocess.run([python_diagnostyki(), "-B", "-u", str(diag), d]).returncode
                if rc_diag:
                    print("UWAGA: raport diagnostyczny niepełny lub niedostępny. Wynik ROZDZIEL pozostaje bez zmian.")
        except Exception as exc:
            print("UWAGA: diagnostyka nie powstała (%s). Wynik ROZDZIEL pozostaje bez zmian." % type(exc).__name__)
    return 0 if not problemy else 2


if __name__ == "__main__":
    sys.exit(main())
