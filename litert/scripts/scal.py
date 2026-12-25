#!/usr/bin/env python3
"""Scala pliki .txt z katalogu w pliki <NazwaKatalogu>_all[_N].txt (limit rozmiaru, bez przecinania plikow).

Uzycie:  python scal.py "C:\\sciezka\\do\\KATALOG" [--limit 900000]
"""
import os, re, sys, glob, argparse

try:  # nazwy plikow z polskimi/specjalnymi znakami nie moga wywrocic wypisywania na konsole
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass


# TWARDA ZASADA (decyzja Darka): pliki juz przetlumaczone na polski (nazwa przed .txt konczy sie dopiskiem 'pl') NIGDY nie sa scalane
# ani analizowane jako oryginaly: 'X pl.txt', 'X  pl.txt' (podwojna spacja), 'X_pl.txt', 'X-pl.txt', 'X.pl.txt', 'X PL.txt', 'X pl (1).txt'.
_PL_RX = re.compile(r"(^|[\s_.\-])pl(\s*\(\d+\))?\s*$", re.I)


def jest_tlumaczeniem_pl(nazwa):
    """True, gdy nazwa pliku (z .txt lub bez) wskazuje na wersje przetlumaczona na polski (koncowka 'pl' po spacji, '_', '-' lub '.')."""
    baza = nazwa[:-4] if nazwa.lower().endswith(".txt") else nazwa
    return bool(_PL_RX.search(baza.rstrip()))


# Pliki techniczne NIGDY nie sa oryginalami: pliki scalenia 'X_all.txt' / 'X_all_N.txt' (i ich tlumaczenia 'pl'), spisy, raporty i listy z rozdziel, plik DO_PRZETLUMACZENIA.
# W org nosza nazwe katalogu z chwili pracy (np. po zmianie Katalog_3 -> Katalog_4), wiec rozpoznajemy je po koncowce, a nie po nazwie katalogu.
_TECH_RX = re.compile(r"(_all(_\d+)?|_spis_scalenia|_raport_naprawy(\s+\d{4}-\d{2}-\d{2})?|_tury_pl|_akapity|_poprawki_reczne|_przebieg_rozdziel)(\s+pl)?\.txt$|^DO_PRZETLUMACZENIA", re.I)


def jest_techniczny(nazwa):
    return nazwa.lower().startswith("_scalitre_") or bool(_TECH_RX.search(nazwa))


def czytaj_plik(path):
    """Zwraca (tekst, kodowanie). Kolejnosc: UTF-16 (z BOM) -> UTF-8 (z BOM lub bez) ->
    cp1252 (zwykle "ANSI" angielskich plikow z Windows) -> awaryjnie cp1250."""
    raw = open(path, "rb").read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16"), "utf-16"
    try:
        return raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:
        return raw.decode("cp1250", errors="replace"), "cp1250"


def _bez_pustych_na_granicach(lines, ranges):
    """Wycina puste linie z brzegow czesci (czesc nie zaczyna sie ani nie konczy pusta linia, bo DeepL przycina
    puste linie na poczatku pliku). Zwraca (teksty czesci, [liczba pustych linii miedzy czescia i-1 a i, dla i>=1])."""
    trimmed = []
    for k, c in enumerate(ranges):
        lo, hi, lead, trail = c[0], c[-1] + 1, 0, 0
        if k > 0:
            while lo < hi and lines[lo] == "\n":
                lo += 1; lead += 1
        if k < len(ranges) - 1:
            while hi > lo and lines[hi - 1] == "\n":
                hi -= 1; trail += 1
        if lo >= hi:                                    # zabezpieczenie: czesc z samych pustych linii zostaje bez zmian
            lo, hi, lead, trail = c[0], c[-1] + 1, 0, 0
        trimmed.append((lo, hi, lead, trail))
    teksty = ["".join(lines[lo:hi]) for lo, hi, _, _ in trimmed]
    przerwy = [trimmed[k - 1][3] + trimmed[k][2] for k in range(1, len(trimmed))]
    return teksty, przerwy


def dziel(txt, limit):
    """Dzieli tekst linia po linii na mozliwie rowne czesci, kazda <= limit bajtow (UTF-8).
    Zwraca liste stringow. Linia dluzsza niz limit trafia sama do czesci (nie jest przecinana)."""
    import math
    lines = txt.splitlines(keepends=True)
    sizes = [len(l.encode("utf-8")) for l in lines]
    total = sum(sizes)
    n = max(2, math.ceil(total / limit))
    while True:
        parts, i, remaining, ok = [], 0, total, True
        for k in range(n):
            left = n - k
            if left == 1:
                chunk = list(range(i, len(lines)))
                csize = sum(sizes[j] for j in chunk)
                if csize > limit and not (len(chunk) == 1):
                    ok = False
                    break
                parts.append(chunk); i = len(lines)
                break
            target = remaining / left
            csize, start = 0, i
            while i < len(lines):
                nxt = sizes[i]
                if i > start and (csize + nxt > limit or (csize >= target) or
                                  (csize + nxt > target and (csize + nxt - target) > (target - csize))):
                    break
                csize += nxt; i += 1
            if i == start:          # zabezpieczenie: zawsze co najmniej jedna linia
                csize = sizes[i]; i += 1
            parts.append(list(range(start, i)))
            remaining -= csize
        if ok and i >= len(lines):
            return _bez_pustych_na_granicach(lines, [c for c in parts if c])
        n += 1


def analizuj_kopie(d, zastepuj=True):
    """Analiza kopii NazwaOryginalu_copy(N).txt PRZED scalaniem (zasada Darka z 2026-11-09).
    Porownywana jest TRESC kopii (po normalizacji UTF-8, koncow linii i pustych linii na brzegach) z oryginalem (w katalogu albo w org)
    oraz ze wszystkimi istniejacymi wersjami 'Nazwa ver K.txt':
    - ta sama tresc co oryginal lub ktoras wersja -> kopia niepotrzebna: nie jest scalana, zostaje w katalogu bez zmian,
    - inna tresc -> kopia dostaje nazwe 'Nazwa ver 2.txt' (kolejna: ver 3, ver 4, ... gdy taka wersja juz istnieje) i JEST SCALANA
      razem z oryginalem (nic nie jest zastepowane ani kasowane),
    - kopia bez oryginalu (ani w katalogu, ani w org, ani zadnej wersji ver) -> raport DO DECYZJI uzytkownika, nie jest scalana.
    zastepuj=False (tryby tylko-analiza-kopii i nie-zastepuj-kopii): tylko raport, nazwy kopii nie sa zmieniane.
    Zwraca liste (status, nazwa kopii, opis)."""
    import re
    rx = re.compile(r"^(.*)_copy\((\d+)\)(\.txt)$", re.I)
    pliki = {f.lower(): f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))}
    org_dir = os.path.join(d, "org")
    org_pliki = {f.lower(): f for f in os.listdir(org_dir) if os.path.isfile(os.path.join(org_dir, f))} if os.path.isdir(org_dir) else {}
    kopie = []
    for f in pliki.values():
        m = rx.match(f)
        if m and not jest_tlumaczeniem_pl(m.group(1)):          # kopie plikow ' pl' (tlumaczen) tez pomijamy
            kopie.append((f, m.group(1), int(m.group(2))))
    if not kopie:
        return []

    def tekst(path):
        t, _ = czytaj_plik(path)
        return t.replace("\r\n", "\n").strip("\n") + "\n"

    planowane = {}      # tryb samego raportu: baza (male litery) -> [(nazwa, sciezka kopii)]

    def wersje(baza):
        """Wszystkie istniejace wersje pliku: 'baza.txt' (numer 1) i 'baza ver K.txt' w katalogu i w org oraz wersje planowane (tryb raportu)."""
        rv = re.compile(r"^" + re.escape(baza) + r"(?: ver (\d+))?\.txt$", re.I)
        wyn = []
        for kat, slownik in ((d, pliki), (org_dir, org_pliki)):
            for f in slownik.values():
                m = rv.match(f)
                if m:
                    wyn.append((f, os.path.join(kat, f), int(m.group(1)) if m.group(1) else 1))
        for nazwa, sc in planowane.get(baza.lower(), []):
            wyn.append((nazwa, sc, int(re.search(r" ver (\d+)\.txt$", nazwa).group(1))))
        return wyn

    wyniki = []
    for kf, baza, nr in sorted(kopie, key=lambda x: (x[1].lower(), x[2])):
        kp = os.path.join(d, kf)
        tk = tekst(kp)
        opis = "kopia %d B, %d slow" % (len(tk.encode("utf-8")), len(tk.split()))
        wers = wersje(baza)
        if not wers:
            wyniki.append(("BRAK_ORYGINALU", kf, "nie znaleziono oryginalu '%s.txt' ani wersji ver (ani w katalogu, ani w org); %s" % (baza, opis)))
            continue
        ident = None
        for nazwa, sc, k in sorted(wers, key=lambda w: w[2]):
            if tekst(sc) == tk:
                ident = nazwa
                break
        if ident:
            wyniki.append(("IDENTYCZNA", kf, "%s | ta sama tresc co '%s'" % (opis, ident)))
            continue
        zajete = {k for _, _, k in wers}
        n = 2
        while n in zajete:
            n += 1
        nowa = "%s ver %d.txt" % (baza, n)
        if os.path.exists(os.path.join(d, nowa)) or nowa.lower() in org_pliki:      # numer jest wolny, wiec nie powinno sie zdarzyc; nigdy nie nadpisujemy
            wyniki.append(("DO_DECYZJI", kf, "%s | kolizja nazwy '%s' (nic nie zmieniono)" % (opis, nowa)))
            continue
        porownane = ", ".join(sorted(w[0] for w in wers))
        if zastepuj:
            os.rename(kp, os.path.join(d, nowa))
            pliki.pop(kf.lower(), None)
            pliki[nowa.lower()] = nowa
            wyniki.append(("NOWA_WERSJA", kf, "%s | inna tresc niz: %s | nowa nazwa: '%s' (dolaczona do scalania)" % (opis, porownane, nowa)))
        else:
            planowane.setdefault(baza.lower(), []).append((nowa, kp))
            wyniki.append(("DO_ZMIANY", kf, "%s | inna tresc niz: %s | w trybie analizy nazwa NIE zostala zmieniona (bylaby '%s')" % (opis, porownane, nowa)))

    print("=== ANALIZA KOPII _copy: %d plikow ===" % len(wyniki))
    for status, tytul in (("NOWA_WERSJA", "inna tresc niz oryginal: zmieniono nazwe na 'ver N' i dolaczono do scalania"),
                          ("DO_ZMIANY", "tryb analizy (bez zmian nazw): kopie, ktore dostalyby nazwe 'ver N' i zostalyby scalone"),
                          ("IDENTYCZNA", "kopia o tej samej tresci co oryginal lub inna wersja (niepotrzebna, nie jest scalana, zostaje w katalogu)"),
                          ("DO_DECYZJI", "DO DECYZJI UZYTKOWNIKA (nic nie zmieniono)"),
                          ("BRAK_ORYGINALU", "DO DECYZJI: kopia bez oryginalu (nie jest scalana)")):
        grupa = [w for w in wyniki if w[0] == status]
        if grupa:
            print("%s: %d" % (tytul, len(grupa)))
            for _, nazwa, opis in grupa:
                print("   - %s\n       %s" % (nazwa, opis))
    print("=== koniec analizy kopii ===")
    return wyniki


def pakuj(items, limit):
    """Zwraca liste grup (list elementow items) uzywajac First Fit Decreasing, a gdy wynik
    przekracza dolna granice liczby plikow - probuje poprawic losowymi permutacjami."""
    import math, random
    cap = limit + 2
    w = lambda it: it[2] + 2

    def first_fit(order):
        bins, loads = [], []
        for it in order:
            for i, l in enumerate(loads):
                if l + w(it) <= cap:
                    bins[i].append(it); loads[i] += w(it)
                    break
            else:
                bins.append([it]); loads.append(w(it))
        return bins

    base = sorted(items, key=lambda x: (-x[2], x[0].lower()))
    best = first_fit(base)
    lower = max(1, math.ceil(sum(w(i) for i in items) / cap)) if items else 1
    rnd = random.Random(1)
    tries = 0
    while len(best) > lower and tries < 30000:
        order = base[:]
        rnd.shuffle(order)
        order.sort(key=lambda x: -(x[2] * rnd.uniform(0.9, 1.1)))   # lekko zaburzone sortowanie malejace
        cand = first_fit(order)
        if len(cand) < len(best):
            best = cand
        tries += 1
    return best


def skroc_przeciagniecia(txt, min_dl=5, do=4):
    """Skraca przeciagniete litery oraz znaki ! ? . (ciagi >= min_dl tego samego znaku) do 'do' znakow. Dziala tylko na
    tekscie wysylanym do tlumaczenia: przeciagniete okrzyki ('Daddddyyyy!!!!!!!') wprawiaja DeepL w petle i powoduja zgubione
    konce zdan. Zwraca (tekst, liczba skroconych ciagow)."""
    import re as _re
    return _re.subn(r"([^\W\d_]|[!?.])\1{%d,}" % (min_dl - 1), lambda m: m.group(1) * do, txt)


def dziel_dluga_linie(linia, prog=4000, cel=3000, min_kawalek=1200, min_tura=1500):
    """Dzieli bardzo dluga linie na kawalki na granicach: najpierw zmiany mowcy ('"" ' albo '" "', czyli zamkniecie i otwarcie cudzyslowu), a gdy
    ich brak w oknie - zdania (pojedyncza spacja po . ! ? albo po zamykajacym cudzyslowie/nawiasie po nich). Polaczenie kawalkow pojedyncza spacja
    odtwarza linie co do znaku. Linie do 'prog' znakow zwraca bez zmian. Powod: DeepL traci jakosc na bardzo dlugich liniach (podwojone slowa,
    zaimki 'On/Ja', rozsypane 'sie'); w danych wszystkie pliki z 'czkawka' mialy linie > 6900 znakow. Kawalki nie sa za krotkie (min. 1200 znakow,
    cel 3000), bo DeepL scala krotkie linie, a kazdy odcinek traci kontekst (np. rodzaj narratora)."""
    if len(linia) <= prog:
        return [linia]

    def tura(i):          # spacja na granicy zmiany mowcy: '"" ' (zamkniecie + otwarcie cudzyslowu) albo '" "'
        return i >= 2 and i + 1 < len(linia) and linia[i] == " " and linia[i - 1] == '"' and (linia[i - 2] == '"' or linia[i + 1] == '"')

    def granica(i):
        if tura(i):
            return True
        if i < 2 or i + 1 >= len(linia) or linia[i] != " " or linia[i - 1] == " " or linia[i + 1] == " ":
            return False
        p = linia[i - 1]
        return p in ".!?" or (p in "\"'\u201d\u2019)" and linia[i - 2] in ".!?")
    kawalki, start = [], 0
    while len(linia) - start > prog:
        b = None
        for i in range(start + cel, start + min_tura, -1):               # 1. preferuj granice zmiany mowcy ("" lub " ")
            if tura(i):
                b = i
                break
        if b is None:                                                     # 2. ostatnia granica zdania w oknie [min, cel]
            for i in range(start + cel, start + min_kawalek, -1):
                if granica(i):
                    b = i
                    break
        if b is None:                                                     # 3. pierwsza granica za 'cel' (do 2 x cel)
            for i in range(start + cel + 1, min(len(linia) - 1, start + 2 * cel)):
                if granica(i):
                    b = i
                    break
        if b is None:                                                     # 4. ostatnia pojedyncza spacja w oknie
            for i in range(start + cel, start + min_kawalek, -1):
                if linia[i] == " " and linia[i - 1] != " " and linia[i + 1] != " ":
                    b = i
                    break
        if b is None:
            break
        kawalki.append(linia[start:b])
        start = b + 1
    kawalki.append(linia[start:])
    return kawalki


def dziel_na_turach(linia, prog=4000, min_odc=0, prog_tur=None, narracja=True):
    """(narracja=True: dodatkowo tnie po koncu zdania '.', '!', '?' tuz przed cytatem otwierajacym '"', '“', '„' - spacja jest usuwana.)
    Dzieli linie dluzsza niz 'prog' w KAZDEJ zmianie mowcy: MIEDZY dwoma sasiednimi cudzyslowami ('""' albo typograficzne '”“' / '”„' (takze polskie otwierajace „) - linia konczy sie
    cudzyslowem, nastepna zaczyna sie cudzyslowem, nic nie jest usuwane) oraz w srodkowej spacji '" "' / '” “' / '” „' (spacja jest usuwana). Zwraca
    (kawalki, odstepy): odstepy to napis dlugosci len(kawalki)-1, 'q' = ciecie miedzy cudzyslowami (laczenie bez niczego), 's' = ciecie na spacji
    (laczenie spacja); laczenie wg odstepow odtwarza linie co do znaku. Odcinek musi miec co najmniej 'min_odc' znakow i co najmniej 2 litery/cyfry
    (nie robimy linii z samego cudzyslowu). Odcinki nadal dluzsze niz 'prog' (brak granic zmiany mowcy) sa dzielone po zdaniach (dziel_dluga_linie).
    'prog_tur' (domyslnie = 'prog') to dlugosc linii, powyzej ktorej w ogole tniemy na zmianach mowcy (0 = tniemy kazda linie)."""
    if len(linia) <= (prog if prog_tur is None else prog_tur):
        return [linia], ""
    n = len(linia)
    kand = []                                        # (miejsce ciecia, poczatek nastepnego odcinka, rodzaj)
    ZAMK, OTW = '"\u201d', '"\u201c\u201e'          # zamykajace: prosty, ” ; otwierajace: prosty, “, „ (polska klawiatura)
    for p in range(1, n - 1):
        c, d = linia[p], linia[p + 1]
        if c in ZAMK and d in OTW:                    # zamykajacy i otwierajacy tuz obok siebie: ciecie MIEDZY nimi
            if c == '"' and d == '"' and (linia[p - 1] == '"' or (p + 2 < n and linia[p + 2] == '"')):
                continue                              # ciagi 3+ prostych cudzyslowow pomijamy
            kand.append((p + 1, p + 1, "q"))
        elif c == " " and p + 1 < n and linia[p - 1] in ZAMK and d in OTW:
            kand.append((p, p + 1, "s"))
        elif narracja and c == " " and p + 1 < n and linia[p - 1] in ".!?" and d in OTW:
            kand.append((p, p + 1, "s"))              # koniec zdania narracji i poczatek wypowiedzi: '. "' / '! „' / '? “' (spacja usuwana)
    pref = [0]                                       # sumy prefiksowe liczby liter/cyfr (liniowo zamiast liczenia dla kazdego kandydata)
    for ch in linia:
        pref.append(pref[-1] + (1 if ch.isalnum() else 0))
    odcinki, odst, start = [], [], 0
    for cut, nxt, r in kand:
        if cut - start >= max(min_odc, 1) and n - nxt >= max(min_odc, 1) and pref[cut] - pref[start] >= 2 and pref[n] - pref[nxt] >= 2:
            odcinki.append(linia[start:cut])
            odst.append(r)
            start = nxt
    odcinki.append(linia[start:])
    wynik, sep = [], []
    for i, o in enumerate(odcinki):
        czesci = dziel_dluga_linie(o, prog) if len(o) > prog else [o]
        wynik.extend(czesci)
        sep.extend(["s"] * (len(czesci) - 1))
        if i < len(odst):
            sep.append(odst[i])
    return wynik, "".join(sep)


def tnij_po_kropce(tekst, dl=1000, okno=1000, min_ogon=150, twardy=False):
    """Tnie 'tekst' na kawalki. Tryb domyslny: po osiagnieciu 'dl' znakow szuka NAJBLIZSZEJ kropki konczacej zdanie (kropka, ewentualnie zamykajacy
    cudzyslow/nawias, pojedyncza spacja i poczatek nastepnego zdania; nie tniemy na wielokropku) i tnie w tej spacji; gdy w nastepnych 'okno' znakach
    nie ma kropki, uzywa '!' lub '?', a w ostatecznosci dowolnej pojedynczej spacji. Tryb 'twardy': zaden kawalek nie ma wiecej niz 'dl' znakow -
    tniemy na OSTATNIEJ kropce przed limitem (gdy brak: '!' '?', potem ',;:', na koncu ostatnia spacja przed limitem). Spacja w miejscu ciecia jest
    usuwana; polaczenie kawalkow pojedyncza spacja odtwarza tekst co do znaku. Ogon krotszy niz 'min_ogon' znakow zostaje przy ostatnim kawalku
    (w trybie twardym dbamy o to, o ile limit na to pozwala)."""
    n = len(tekst)
    if dl <= 0 or n <= dl:
        return [tekst]

    def zdanie(i, znaki):
        if i < 2 or i + 1 >= n or tekst[i] != " " or tekst[i - 1] == " " or tekst[i + 1] == " " or tekst[i + 1] == ".":
            return False
        p = tekst[i - 1]
        return p in znaki or (p in "\"'\u201d\u2019)" and tekst[i - 2] in znaki)
    kawalki, start = [], 0
    while n - start > dl:
        b = None
        if twardy:
            gorna = start + dl
            dolna = start + max(100, dl // 4)
            for hi in (min(gorna, n - 1 - min_ogon), gorna):
                for znaki in (".", "!?", ",;:"):
                    for i in range(hi, dolna, -1):
                        if zdanie(i, znaki):
                            b = i
                            break
                    if b is not None:
                        break
                if b is not None:
                    break
            if b is None:
                for i in range(gorna, start + 1, -1):
                    if i + 1 < n and tekst[i] == " " and tekst[i - 1] != " " and tekst[i + 1] != " ":
                        b = i
                        break
        else:
            koniec = min(n - 1, start + dl + okno)
            for znaki in (".", "!?"):
                for i in range(start + dl, koniec):
                    if zdanie(i, znaki) and n - (i + 1) >= min_ogon:
                        b = i
                        break
                if b is not None:
                    break
            if b is None:
                for i in range(start + dl, koniec):
                    if tekst[i] == " " and tekst[i - 1] != " " and tekst[i + 1] != " " and n - (i + 1) >= min_ogon:
                        b = i
                        break
        if b is None:
            break
        kawalki.append(tekst[start:b])
        start = b + 1
    kawalki.append(tekst[start:])
    return kawalki


def rozbij_po_kropce(ch, sp, dl, twardy=False):
    """Stosuje tnij_po_kropce do kazdego kawalka z listy 'ch' (z odstepami 'sp': 's' = spacja, 'q' = bez niczego) i zwraca (kawalki, odstepy)."""
    nowe, nsp = [], []
    for i, p in enumerate(ch):
        czesci = tnij_po_kropce(p, dl, twardy=twardy)
        nowe.extend(czesci)
        nsp.extend(["s"] * (len(czesci) - 1))
        if i < len(ch) - 1:
            nsp.append(sp[i])
    return nowe, "".join(nsp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("katalog")
    ap.add_argument("--limit", type=int, default=900000, help="maks. rozmiar pliku scalenia w bajtach")
    ap.add_argument("--nie-zastepuj-kopii", action="store_true", help="analizuj kopie _copy, ale nie zmieniaj ich nazw na ver N (tylko raport; nazwa flagi zostaje dla zgodnosci)")
    ap.add_argument("--tylko-analiza-kopii", action="store_true", help="tylko raport o kopiach _copy (bez zmian i bez scalania)")
    ap.add_argument("--bez-skracania", action="store_true",
                    help="NIE skracaj przeciagniec w tekscie wysylanym do DeepL (domyslnie ciagi 5+ tego samego znaku - litery, ! ? . - sa "
                         "skracane do 4, co zapobiega petlom DeepL; oryginaly sa zawsze nietkniete)")
    ap.add_argument("--skracaj-przeciagniecia", action="store_true", help=argparse.SUPPRESS)   # stara flaga: skracanie jest teraz domyslne
    ap.add_argument("--bez-dzielenia", action="store_true",
                    help="NIE dziel bardzo dlugich linii na kawalki (domyslnie linie dluzsze niz --prog-linii sa dzielone na granicach zdan, "
                         "a rozdziel sklada je z powrotem po tlumaczeniu; DeepL traci jakosc na bardzo dlugich liniach)")
    ap.add_argument("--prog-linii", type=int, default=4000, help="od ilu znakow linia jest dzielona na kawalki (domyslnie 4000)")
    ap.add_argument("--dziel-tury", action="store_true",
                    help="(DOMYSLNIE WLACZONE - flaga zachowana dla zgodnosci; --bez-tur wylacza) linie tnij w KAZDEJ zmianie mowcy: miedzy dwoma cudzyslowami (\"\" lub typograficzne) i w srodkowej spacji w \" \" - kazda linia, niezaleznie od dlugosci (--prog-tury), a nie tylko dlugie w preferowanych miejscach")
    ap.add_argument("--bez-tur", action="store_true", help="NIE tnij linii na zmianach mowcy (stare zachowanie: tylko limit linii)")
    ap.add_argument("--bez-narracji", action="store_true", help="NIE tnij miedzy narracja a wypowiedzia (po '.', '!', '?' tuz przed cytatem); ciecie miedzy cudzyslowami zostaje")
    ap.add_argument("--min-odcinek", type=int, default=0, help="z --dziel-tury: minimalna dlugosc odcinka w znakach (domyslnie 0 = ciecie w kazdej granicy)")
    ap.add_argument("--prog-tury", type=int, default=0, help="z --dziel-tury: od jakiej dlugosci linii ciac na zmianach mowcy (domyslnie 0 = kazda linia)")
    ap.add_argument("--ciecie-po", type=int, default=0,
                    help="po osiagnieciu tylu znakow tnij linie (lub odcinek) na NAJBLIZSZEJ kropce konczacej zdanie (np. 1000); 0 = wylaczone; dziala razem z --dziel-tury lub osobno")
    ap.add_argument("--limit-linii", type=int, default=800,
                    help="TWARDY limit dlugosci linii (domyslnie 800): zadna linia (odcinek) nie ma wiecej niz tyle znakow; tnie na OSTATNIEJ kropce przed limitem (potem ! ?, ,;:, spacja); 0 = wylaczone (wtedy dzialaja --prog-linii i --ciecie-po); --bez-dzielenia wylacza wszystko")
    ap.add_argument("--czesci-osobno", action="store_true",
                    help="stary format: czesci duzych plikow (> limit) zapisuj jako osobne pliki NazwaOryginalu_N.txt poza seria Katalog_all_N "
                         "(domyslnie czesci sa pakowane do serii Katalog_all_N RAZEM z malymi plikami i wgrywasz do DeepL jedna serie)")
    ap.add_argument("--z-org", action="store_true",
                    help="WYJATEK, tylko na wyrazne polecenie Darka dla danego katalogu: dobierz do scalania WSZYSTKIE oryginaly z podkatalogu org "
                         "(ponowne tlumaczenie calego katalogu) PLUS nowe pliki z katalogu glownego. Domyslnie org jest ZIGNOROWANY")
    ap.add_argument("--bez-org", action="store_true",
                    help="(zgodnosc ze starymi poleceniami; to jest teraz zachowanie DOMYSLNE) scalaj TYLKO oryginaly .txt z katalogu glownego")
    a = ap.parse_args()
    if a.z_org and a.bez_org:
        ap.error("--z-org i --bez-org wykluczaja sie")

    d = os.path.normpath(a.katalog)
    base = os.path.basename(d) + "_all"
    spis_name = os.path.basename(d) + "_spis_scalenia.txt"

    # Analiza kopii _copy PRZED scalaniem (inna tresc niz oryginal: nazwa 'ver 2' i scalanie; ta sama tresc: pomijana; bez oryginalu: do decyzji uzytkownika)
    analizuj_kopie(d, zastepuj=not (a.nie_zastepuj_kopii or a.tylko_analiza_kopii))
    if a.tylko_analiza_kopii:
        return 0

    # Nowy przebieg uniewaznia poprzednie potwierdzenie rozdzielenia.
    stan = os.path.join(d, "_triplex_kontrola.json")
    if os.path.isfile(stan):
        import json, tempfile
        fd, tmp_stan = tempfile.mkstemp(prefix=".triplex_kontrola_", suffix=".tmp", dir=d)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"wersja": 1, "stan": "pending", "problemy": ["Nowe scalanie - wymagane ponowne rozdzielenie."]}, fh)
            os.replace(tmp_stan, stan)
        finally:
            if os.path.exists(tmp_stan):
                os.unlink(tmp_stan)

    # Kasujemy WYLACZNIE wlasne pliki scalenia (base.txt, base_N.txt) i spis.
    # Przetlumaczone pliki (base_N pl.txt) i wszystko inne zostaje nietkniete.
    import re as _re
    wlasne = _re.compile(r"^" + _re.escape(base) + r"(_\d+)?\.txt$", _re.I)
    for f in os.listdir(d):
        if wlasne.match(f) or f.lower() == spis_name.lower():
            os.remove(os.path.join(d, f))

    def is_orig(f):
        low = f.lower()
        if not low.endswith(".txt"):
            return False
        if low.startswith(base.lower()) or low == spis_name.lower():
            return False
        if jest_tlumaczeniem_pl(f):             # TWARDA ZASADA: wersje przetlumaczone na polski (' pl') nigdy nie sa scalane
            return False
        if jest_techniczny(f):                  # pliki techniczne (scalenia, spisy, raporty, listy) nie sa oryginalami
            return False
        if "_copy(" in low:                      # kopie tworzone przez Dropbox/edytor
            return False
        return True

    import re
    all_txt = {f.lower(): f for f in os.listdir(d) if f.lower().endswith(".txt")}
    cands = sorted((f for f in os.listdir(d) if is_orig(f)), key=str.lower)
    # Podkatalog org (po poprzedniej obrobce): scalaniu podlegaja WSZYSTKIE oryginaly z org (poza technicznymi) ORAZ nowe pliki z katalogu glownego
    # (poza technicznymi i plikami 'pl'). Plik o tej samej nazwie w obu miejscach: wygrywa wersja z katalogu glownego (nowsza). Dzieki temu mozna
    # ponownie przetlumaczyc caly katalog nowszym modelem DeepL; nowe tlumaczenia nadpisza stare (rozdziel).
    zrodla = {f: os.path.join(d, f) for f in cands}
    org_dir = os.path.join(d, "org")
    org_nazwy, zastepuja_org = [], []
    if os.path.isdir(org_dir) and a.z_org:
        glowne_lower = {f.lower(): f for f in cands}
        for f in sorted(os.listdir(org_dir), key=str.lower):
            if os.path.isfile(os.path.join(org_dir, f)) and is_orig(f):
                if f.lower() in glowne_lower:
                    zastepuja_org.append(glowne_lower[f.lower()])
                else:
                    zrodla[f] = os.path.join(org_dir, f)
                    org_nazwy.append(f)
        cands = sorted(zrodla, key=str.lower)

    # Czesci z poprzedniego dzielenia (NazwaOryginalu_N.txt, gdy NazwaOryginalu.txt istnieje) nie sa oryginalami
    def czesc_z(f):
        m = re.match(r"^(.*)_(\d+)\.txt$", f, re.I)
        return m and (m.group(1) + ".txt").lower() in all_txt and (m.group(1) + ".txt").lower() != f.lower()
    stare_czesci = [f for f in cands if czesc_z(f)]
    names = [f for f in cands if f not in stare_czesci]
    assert not any(jest_tlumaczeniem_pl(n) for n in names), "plik z koncowka ' pl' nie moze trafic do scalania"
    items, duze, ostrz_kod, kodowania, skrocone = [], [], [], {}, {}
    dzielone_linie, odstepy_linii = {}, {}
    for n in names:
        txt, enc = czytaj_plik(zrodla[n])
        kodowania[enc] = kodowania.get(enc, 0) + 1
        if enc in ("utf-16", "cp1250"):      # cp1252 to zwykle ANSI - normalne, bez ostrzezenia
            ostrz_kod.append("%s: odczytano jako %s (nietypowe kodowanie) - sprawdz znaki specjalne" % (n, enc))
        if "\ufffd" in txt:
            ostrz_kod.append("%s: zawiera znak zastepczy U+FFFD (znaki uszkodzone juz w zrodle)" % n)
        if enc in ("cp1252", "cp1250", "utf-8"):      # mieszane kodowanie: bajty D3/D4 (cudzyslow, apostrof) + uszkodzony nastepny znak
            import re as _re
            uszk = len(_re.findall(rb"[\xd3\xd4][\x80-\xbf]", open(zrodla[n], "rb").read()))
            if uszk >= 5 and (enc != "utf-8" or (sum(1 for c in txt if "\u04c0" <= c <= "\u053f") >= 5 and sum(1 for c in txt if "\u0410" <= c <= "\u044f") <= uszk)):
                ostrz_kod.append("%s: wykryto %d uszkodzonych sekwencji cudzyslowow/apostrofow (bajty D3/D4 + uszkodzony znak) - PRZED tlumaczeniem uruchom napraw_kodowanie.py" % (n, uszk))
        txt = txt.replace("\r\n", "\n").strip("\n") + "\n"
        if not a.bez_skracania:                       # tylko tekst do tlumaczenia; znaczniki granic dodawane sa PO tym kroku
            txt, ile = skroc_przeciagniecia(txt)
            if ile:
                skrocone[n] = ile
        if not a.bez_dzielenia:                       # bardzo dlugie linie -> kawalki na granicach zdan (spacja -> nowa linia, rozmiar bez zmian)
            dz, nowe_l, odst = [], [], {}
            for j, l in enumerate(txt.split("\n")[:-1]):
                if not a.bez_tur:
                    ch, sp = dziel_na_turach(l, a.prog_linii, a.min_odcinek, a.prog_tury, not a.bez_narracji)
                else:
                    ch = dziel_dluga_linie(l, a.prog_linii)
                    sp = "s" * (len(ch) - 1)
                if a.limit_linii:
                    ch, sp = rozbij_po_kropce(ch, sp, a.limit_linii, True)
                elif a.ciecie_po:
                    ch, sp = rozbij_po_kropce(ch, sp, a.ciecie_po)
                if len(ch) > 1:
                    dz.append((j, len(ch)))
                    if "q" in sp:
                        odst[j] = sp
                nowe_l.extend(ch)
            if dz:
                txt = "\n".join(nowe_l) + "\n"
                dzielone_linie[n] = dz
                if odst:
                    odstepy_linii[n] = odst
        sz = len(txt.encode("utf-8"))
        if sz > a.limit:
            duze.append((n, txt, sz))        # duzy plik: dzielimy, nie scalamy
        else:
            items.append((n, txt, sz))

    # Numeracja oryginalow (alfabetycznie) i znacznik granicy: =====[[N|Nazwa]]=====
    # Numer jest kluczem przy rozdzielaniu po tlumaczeniu; nazwa jest tylko dla czytelnosci.
    items.sort(key=lambda x: x[0].lower())
    nowe = []
    for num, (n, txt, sz) in enumerate(items, 1):
        disp = n[:-4]
        for ch in "[]|":
            disp = disp.replace(ch, " ")
        znacznik = "=====[[%d|%s]]=====\n\n" % (num, " ".join(disp.split()))
        txt2 = znacznik + txt
        nowe.append((n, txt2, len(txt2.encode("utf-8")), num, 0, None))      # (nazwa, tekst, rozmiar, id znacznika, nr czesci (0 = caly plik), (liczba czesci, przerwa))
    items = nowe

    # Duze pliki (> limit): dzielone linia po linii na czesci. DOMYSLNIE czesci to "wirtualne pliki" (wlasny numer i znacznik
    # =====[[N|Nazwa part K of M]]=====), pakowane do serii Katalog_all_N RAZEM z malymi plikami (jedna seria do wgrania do DeepL;
    # rozdziel sklada duzy plik z czesci rozrzuconych po tlumaczeniach serii). --czesci-osobno: stary format (osobne pliki NazwaOryginalu_N.txt).
    podzielone, pliki_do_tl = [], []
    nast_id = len(items) + 1
    for n, txt, sz in sorted(duze, key=lambda x: x[0].lower()):
        stem = n[:-4]
        for f in list(stare_czesci):          # kasujemy tylko stare czesci TEGO pliku i tylko gdy jest duzy
            m = re.match(r"^(.*)_(\d+)\.txt$", f, re.I)
            if m.group(1).lower() == stem.lower():
                os.remove(os.path.join(d, f)); stare_czesci.remove(f)
        if a.czesci_osobno:
            czesci, przerwy = dziel(txt, a.limit)
            nazwy = []
            for i, c in enumerate(czesci, 1):
                fn = "%s_%d.txt" % (stem, i)
                with open(os.path.join(d, fn), "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(c)
                nazwy.append((fn, len(c.encode("utf-8")), przerwy[i - 2] if i >= 2 else None))
                pliki_do_tl.append(fn)
                print("   [podzial]", fn, len(c.encode("utf-8")), "bajtow")
            podzielone.append((n, sz, nazwy))
        else:
            czesci, przerwy = dziel(txt, a.limit - 400)        # rezerwa na znacznik czesci
            disp = stem
            for ch in "[]|":
                disp = disp.replace(ch, " ")
            disp = " ".join(disp.split())[:80]
            for k, c in enumerate(czesci, 1):
                txt2 = "=====[[%d|%s part %d of %d]]=====\n\n" % (nast_id, disp, k, len(czesci)) + c
                items.append((n, txt2, len(txt2.encode("utf-8")), nast_id, k, (len(czesci), przerwy[k - 2] if k >= 2 else None)))
                nast_id += 1
    if stare_czesci:
        print("UWAGA: pominalem w scalaniu prawdopodobne czesci (oryginal nie jest juz duzy):", ", ".join(stare_czesci))

    if not items and not duze:
        print("Brak plikow do scalenia (w katalogu glownym ani w org nie ma oryginalow .txt poza technicznymi i plikami pl) - nic nie zapisano.")
        return 0

    # Pakowanie: jak najmniej plikow scalenia, maksymalne wypelnienie limitu (bin packing).
    # Koszt pliku = rozmiar + 2 bajty separatora, pojemnosc = limit + 2 (separator jest tylko MIEDZY plikami).
    groups = pakuj(items, a.limit)
    for g in groups:
        g.sort(key=lambda x: (x[0].lower(), x[4]))          # wewnatrz pliku scalenia: kolejnosc alfabetyczna (czesci duzego pliku wg numeru)
    groups.sort(key=lambda g: (g[0][0].lower(), g[0][4]))      # numeracja plikow scalenia wg pierwszej nazwy alfabetycznie (czesci tego samego pliku wg numeru czesci)
    for g in groups:
        tot = sum(x[2] for x in g) + 2 * (len(g) - 1)
        if tot > a.limit:
            print("UWAGA: plik", g[0][0], "sam przekracza limit", a.limit, "bajtow (nie jest przecinany)")

    single = len(groups) == 1
    spis = []
    for i, g in enumerate(groups, 1):
        fn = os.path.join(d, base + (".txt" if single else "_%d.txt" % i))
        with open(fn, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n\n".join(x[1] for x in g))
        print(os.path.basename(fn), os.path.getsize(fn), "bajtow")
        spis.append(os.path.basename(fn))
        pliki_do_tl.append(os.path.basename(fn))
        for x in g:
            if x[5] is None:
                print("   ", x[0], x[2])
                spis.append("    %d. %s" % (x[3], x[0]))
            else:        # czesc duzego pliku: numer czesci, liczba czesci i liczba pustych linii miedzy ta czescia a poprzednia
                print("   ", "%s (czesc %d z %d)" % (x[0], x[4], x[5][0]), x[2])
                spis.append("    %d. %s (czesc %d z %d%s)" % (x[3], x[0], x[4], x[5][0], "" if x[5][1] is None else ", przerwa %d" % x[5][1]))
        spis.append("")

    if podzielone:
        spis.append("Pliki podzielone (nie scalane):")
        for n, sz, nazwy in podzielone:
            spis.append(n + " (" + str(sz) + " bajtow)")
            for fn, fsz, pr in nazwy:
                spis.append("    " + fn + " (" + str(fsz) + " bajtow" + ("" if pr is None else ", przerwa " + str(pr)) + ")")
        spis.append("")
    if dzielone_linie:                      # sekcja NA KONCU spisu (starsze wersje rozdziel ja ignoruja)
        if not podzielone:
            spis.extend(["Pliki podzielone (nie scalane):", "    (brak)", ""])
        spis.append(("Linie dzielone (twardy limit %d znakow; linie rozdzielone na kawalki; rozdziel sklada je z powrotem):" % a.limit_linii) if a.limit_linii
                    else ("Linie dzielone (dlugie linie > %d znakow rozdzielone na kawalki; rozdziel sklada je z powrotem):" % a.prog_linii))
        for n in sorted(dzielone_linie, key=str.lower):
            spis.append("    %s: dzielone linie %s" % (n, ", ".join("%dx%d" % x for x in dzielone_linie[n])))
            if n in odstepy_linii:                  # sposob laczenia kawalkow: s = spacja, q = bez niczego (ciecie miedzy cudzyslowami)
                spis.append("    %s: odstepy linii %s" % (n, ", ".join("%d=%s" % (j, sp) for j, sp in sorted(odstepy_linii[n].items()))))
        spis.append("")
    # Spis scalenia: oryginalne nazwy plikow w kazdym pliku scalenia (BEZ dodatkowych linii: parsuj_spis w rozdziel bierze kazda nieodsunieta linie za nazwe pliku scalenia)
    with open(os.path.join(d, spis_name), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(spis).rstrip("\n") + "\n")
    print(spis_name, "zapisany")
    print("Pominiete (pl/_copy/techniczne) nie sa wypisywane; scalono plikow:", len({x[0] for x in items}))
    if (not a.z_org) and os.path.isdir(org_dir):
        n_org = sum(1 for f in os.listdir(org_dir) if os.path.isfile(os.path.join(org_dir, f)) and is_orig(f))
        print("Zrodla (domyslnie): podkatalog org POMINIETY (%d oryginalow, maja juz tlumaczenia); scalono TYLKO pliki z katalogu glownego: %d. Aby dobrac org (ponowne tlumaczenie calosci): --z-org, tylko na polecenie Darka" % (n_org, len(names)))
    elif a.z_org and (org_nazwy or zastepuja_org or os.path.isdir(org_dir)):
        print("Zrodla (wykryto podkatalog org): oryginaly z org: %d | nowe lub nowsze pliki w katalogu glownym: %d (w tym nowsze wersje zastepujace oryginal z org: %d)%s"
              % (len(org_nazwy), len(names) - len(org_nazwy), len(zastepuja_org), (": " + ", ".join(zastepuja_org[:5])) if zastepuja_org else ""))
    print("Kodowanie wejscia: " + ", ".join("%s: %d" % (k, v) for k, v in sorted(kodowania.items())))
    print("Kodowanie wyniku: UTF-8 bez BOM, konce linii LF")
    czesci_duzych = [x for x in items if x[5] is not None]
    if czesci_duzych:
        print("Duze pliki (> %d B) podzielone na czesci i spakowane do serii razem z malymi plikami: %s" % (a.limit, "; ".join(
            "%s (%d czesci)" % (n, sum(1 for x in czesci_duzych if x[0] == n)) for n in sorted({x[0] for x in czesci_duzych}, key=str.lower))))
    print("DO PRZETLUMACZENIA W DEEPL: %d plikow (wgraj WSZYSTKIE): %s" % (len(pliki_do_tl), ", ".join(pliki_do_tl)))
    if not a.bez_skracania:
        print("Skracanie przeciagniec (domyslne; --bez-skracania wylacza): %d ciagow w %d plikach (ciagi 5+ tego samego znaku -> 4); oryginaly nietkniete"
              % (sum(skrocone.values()), len(skrocone)))
        for n, k in sorted(skrocone.items(), key=lambda x: -x[1])[:10]:
            print("   - %s: %d" % (n, k))
    if dzielone_linie:
        print("Dzielenie linii (%s, domyslne; --bez-dzielenia wylacza): %d linii w %d plikach; rozdziel zlozy je z powrotem po tlumaczeniu"
              % (("twardy limit %d znakow" % a.limit_linii) if a.limit_linii else ("dlugie linie > %d znakow" % a.prog_linii), sum(len(v) for v in dzielone_linie.values()), len(dzielone_linie)))
        for n, v in sorted(dzielone_linie.items(), key=lambda x: -len(x[1]))[:10]:
            print("   - %s: %d linii (kawalkow: %d)" % (n, len(v), sum(k for _, k in v)))
    for w in ostrz_kod:
        print("UWAGA (kodowanie):", w)


if __name__ == "__main__":
    sys.exit(main())
