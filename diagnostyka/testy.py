"""Testy detektorów. Uruchomienie: python diagnostyka.py test"""
import argparse, hashlib, json, os, tempfile
from pathlib import Path
import diagnostyka as D

TLO = [("The rain had stopped before dawn and the street was quiet.", "Deszcz ustał przed świtem i na ulicy było cicho."), ("He opened the window and looked at the garden.", "Otworzył okno i spojrzał na ogród."),
       ("There was a small table in the corner of the kitchen.", "W kącie kuchni stał mały stół."), ("Nobody said anything for a long time.", "Przez długi czas nikt nic nie mówił."),
       ("The dog slept under the old wooden bench.", "Pies spał pod starą drewnianą ławką."), ("She put the letter back into the drawer.", "Włożyła list z powrotem do szuflady.")]

# (nazwa, detektor, EN, PL, oczekiwany typ albo None, oczekiwany status albo None)
P = [
    ("skopiowane zdanie", "nieprzetlumaczone", "He closed the door. She was waiting for him in the garden.", "Zamknął drzwi. She was waiting for him in the garden.", "fragment_skopiowany_z_EN", "POTWIERDZONY"),
    ("angielski tytuł", "nieprzetlumaczone", "We watched The Lord of the Rings.", "Obejrzeliśmy „The Lord of the Rings”.", "mozliwy_fragment_EN", "PODEJRZENIE"),
    ("polskie słowa jak angielskie", "nieprzetlumaczone", "I do not know who he was.", "On do mnie nic nie ma, ale to jest list.", None, None),
    ("pominięte zdanie", "pominiecia", "He washed the dishes in the kitchen. The children were sleeping upstairs in their beds. Then he read a newspaper.", "Umył naczynia w kuchni. Potem czytał gazetę.", "zdanie_bez_odpowiednika", "PODEJRZENIE"),
    ("połączone zdania", "pominiecia", "He washed the dishes. Then he read a newspaper in the kitchen.", "Umył naczynia, a potem czytał gazetę w kuchni.", None, None),
    ("rodzaj wbrew EN", "narrator", "I am a woman and I was tired that evening.", "Jestem kobietą i byłem zmęczony tamtego wieczoru.", "rodzaj_sprzeczny_z_EN", "POTWIERDZONY"),
    ("sprzeczne formy", "narrator", "I was tired, but I kept walking.", "Byłem zmęczony, ale szłam dalej.", "sprzeczne_formy_w_zdaniu", "PODEJRZENIE"),
    ("brak dowodu płci", "narrator", "I was tired that evening.", "Byłem zmęczony tamtego wieczoru.", None, None),
    ("cudza wypowiedź", "narrator", "\"I was tired,\" said Anna. I was a man of few words.", "„Byłam zmęczona” – powiedziała Anna. Byłem człowiekiem małomównym.", None, None),
    ("zmieniona liczba", "liczby_nazwy", "The hotel had 148 rooms.", "Hotel miał 184 pokoje.", "liczba_zmieniona", "POTWIERDZONY"),
    ("liczba słownie", "liczby_nazwy", "He was 25 years old and had 1,200 books.", "Miał dwadzieścia pięć lat i 1200 książek.", None, None),
    ("rzymska liczba", "liczby_nazwy", "Chapter 3", "Rozdział III", None, None),
    ("przeliczona jednostka", "liczby_nazwy", "They drove 30 miles.", "Przejechali 48 kilometrów.", "liczba_zmieniona", "PODEJRZENIE"),
    ("znana zła forma", "fleksja", "He leaned against the wall.", "Oprzeł się o ścianę.", "forma_nieistniejaca", "POTWIERDZONY"),
    ("zgubiony ogonek", "fleksja", "He looked at her without speaking.", "Patrzył na nią, nic nie mowiąc.", "forma_nieznana", "PODEJRZENIE"),
    ("przypadek po czasowniku", "fleksja", "He was afraid of the dark.", "Bał się ciemność.", "przypadek_po_czasowniku", "PODEJRZENIE"),
    ("poprawny dopełniacz", "fleksja", "He was afraid of the dark and he was looking for a lamp.", "Bał się ciemności i szukał lampy.", None, None),
    ("w mnie", "fleksja", "Something in me broke.", "Coś w mnie pękło.", "wokalizacja_przyimka", "POTWIERDZONY"),
    ("poprawna fleksja", "fleksja", "The dogs gnawed on the bones.", "Psy gryzły kości, a my szliśmy do domu.", None, None),
    ("zgubiony cudzysłów", "dialogi", "\"Come here,\" he said.", "„Chodź tutaj – powiedział.", "niedomkniety_cudzyslow", "POTWIERDZONY"),
    ("zgubiony dialog", "dialogi", "\"Come here right now,\" he said.", "Chodź tutaj natychmiast, powiedział.", "brak_oznaczenia_wypowiedzi", "POTWIERDZONY"),
    ("zapis z półpauzą", "dialogi", "\"Come here right now,\" he said.", "– Chodź tutaj natychmiast – powiedział.", None, None),
    ("wielka litera", "dialogi", "\"I'm leaving,\" he said.", "– Wychodzę. – Powiedział.", "wielka_litera_po_wypowiedzi", "PODEJRZENIE"),
    ("pętla", "petle", "Mexico, Brazil", "Meksyk, Brazylia, Brazylia, Brazylia, Brazylia", "petla_frazy", "POTWIERDZONY"),
    ("powtórzenie z EN", "petle", "No, no, no!", "Nie, nie, nie!", None, None),
]


def _dok(e, p):
    return "\n".join([x[0] for x in TLO[:3]] + [e] + [x[0] for x in TLO[3:]]), "\n".join([x[1] for x in TLO[:3]] + [p] + [x[1] for x in TLO[3:]])


def schemat(s, x, korzen, gdzie="$"):
    """Minimalny walidator użytych słów JSON Schema (bez zależności)."""
    if "$ref" in s:
        s = korzen["$defs"][s["$ref"].split("/")[-1]]
    T = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool, "null": type(None)}
    if "type" in s:
        t = s["type"] if isinstance(s["type"], list) else [s["type"]]
        assert any(isinstance(x, T[q]) and not (q in ("integer", "number") and isinstance(x, bool)) for q in t), "%s: typ" % gdzie
    if "const" in s:
        assert x == s["const"], "%s: wartość" % gdzie
    if "enum" in s:
        assert x in s["enum"], "%s: %r" % (gdzie, x)
    if isinstance(x, dict):
        assert not set(s.get("required", ())) - set(x), "%s: brak pól" % gdzie
        pr = s.get("properties", {})
        assert s.get("additionalProperties", True) is not False or not set(x) - set(pr), "%s: obce pola %s" % (gdzie, set(x) - set(pr))
        for k, v in x.items():
            if k in pr:
                schemat(pr[k], v, korzen, gdzie + "." + k)
            elif isinstance(s.get("additionalProperties"), dict):
                schemat(s["additionalProperties"], v, korzen, gdzie + "." + k)
    if isinstance(x, list) and "items" in s:
        for i, v in enumerate(x):
            schemat(s["items"], v, korzen, "%s[%d]" % (gdzie, i))


def uruchom():
    zle, ile = [], 0

    def spr(n, w):
        nonlocal ile
        ile += 1
        if not w:
            zle.append(n)
            print("BŁĄD:", n)

    S = json.loads((Path(__file__).parent / "SCHEMAT_RAPORTU.json").read_text(encoding="utf-8"))
    for n, det, e, p, typ, st in P:
        r = D.diagnozuj(*_dok(e, p), detektory=[det])
        W = [w for w in r["wyniki"] if w["sila"] != "niska" or typ]
        spr(n + ": detektor działa", r["detektory"][det]["stan"] == "OK")
        spr(n, any(w["typ"] == typ and w["status"] == st for w in W) if typ else not W)
        schemat(S, r, S)
    # pamięć postaci jest dowodem
    pam = {"dane": {"narratorzy": [{"postac": "K1", "osoba": 1, "status": "potwierdzony", "zakres": {"od": 1, "do": None}}], "fakty": [{"typ": "plec", "postacie": ["K1"], "wartosc": "kobieta", "status": "potwierdzony", "zakres": {"od": 1, "do": None}}]}}
    r = D.diagnozuj(*_dok("I went home.", "Poszedłem do domu."), pamiec=pam, detektory=["narrator"])
    spr("pamięć postaci", [(w["status"], w["sugestia"]) for w in r["wyniki"]] == [("POTWIERDZONY", "Poszłam")])
    # pominięty akapit
    r = D.diagnozuj("\n".join(x[0] for x in TLO), "\n".join(x[1] for i, x in enumerate(TLO) if i != 2), detektory=["pominiecia"])
    spr("pominięty akapit", [w["en"][0]["linia"] for w in r["wyniki"] if w["typ"] == "akapit_bez_odpowiednika"] == [3])
    # nazwy własne wymagają kilku wystąpień w dokumencie
    N = [("Then Stapleton looked at Barrymore number %s." % x, "Wtedy Stapleton spojrzał na Barrymore’a numer %s." % x) for x in ("11", "12", "13", "14")]
    nen, npl = "\n".join([x[0] for x in N] + ["Mortimer left. Doctor Mortimer came back."]), [x[1] for x in N]
    f = lambda p: [(w["typ"], w["pl"]["linia"]) for w in D.diagnozuj(nen, "\n".join(p), detektory=["liczby_nazwy"])["wyniki"]]
    npl.append("Mortimer wyszedł. Doktor Mortimer wrócił.")
    spr("poprawne nazwy", f(npl) == [])
    spr("literówka w nazwie", f(npl[:2] + [npl[2].replace("Stapleton", "Stpaleton")] + npl[3:]) == [("nazwa_znieksztalcona", 3)])
    spr("zamieniona nazwa", ("nazwa_zamieniona", 3) in f(npl[:2] + [npl[2].replace("Stapleton", "Mortimer")] + npl[3:]))
    # pozycje wskazują dokładny fragment pliku
    e, p = _dok(P[13][2], P[13][3])
    w = D.diagnozuj(e, p, detektory=["fleksja"])["wyniki"][0]["pl"]
    spr("pozycja w pliku", p[w["od_pliku"]:w["od_pliku"] + w["do"] - w["od"]] == w["fragment"] == "Oprzeł")
    # awaria jednego detektora
    m = D.DETEKTORY["dialogi"]
    stary, m.wykryj = m.wykryj, lambda d: 1 / 0
    try:
        r = D.diagnozuj(e, p)
    finally:
        m.wykryj = stary
    spr("izolacja awarii", r["detektory"]["dialogi"]["stan"] == "BLAD" and r["detektory"]["fleksja"]["stan"] == "OK" and any(x["detektor"] == "fleksja" for x in r["wyniki"]))
    spr("pusty plik", D.diagnozuj("Text.", "")["dopasowanie"]["wymaga_uwagi"] and D.diagnozuj("", "")["podsumowanie"]["wynikow"] == 0)
    # pliki
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "dane" / "org").mkdir(parents=True)
        for i, x in enumerate((13, 9, 18, 0)):
            e, p = _dok(P[x][2], P[x][3])
            (t / "dane" / "org" / ("Doc%d.txt" % i)).write_bytes(e.replace("\n", "\r\n").encode("utf-8-sig"))
            (t / "dane" / ("Doc%d pl.txt" % i)).write_bytes(p.replace("\n", "\r\n").encode("cp1250" if i == 1 else "utf-8"))
        skrot = lambda: {str(x): hashlib.sha256(x.read_bytes()).hexdigest() for x in sorted((t / "dane").rglob("*")) if x.is_file()}
        przed, wyn = skrot(), []
        for n in (1, 3):
            pary, brak = D.pary(t / "dane")
            kod = D.uruchom(pary, brak, t / ("r%d" % n), argparse.Namespace(procesy=n, detektory=None, pamiec=None, bez_tresci=False))
            q = {}
            for f in sorted((t / ("r%d" % n)).glob("diagnostyka_*.json")):
                x = json.loads(f.read_text(encoding="utf-8"))
                if f.name != "diagnostyka_zbiorcza.json":
                    schemat(S, x, S)
                    for d in x["detektory"].values():
                        d["sekund"] = 0
                    q[f.name] = x
            wyn.append(q)
            spr("kod wyjścia %d" % n, kod == 0 and len(q) == 4)
        spr("1 i 3 procesy: ten sam wynik", wyn[0] == wyn[1])
        import most_rozdziel as M
        spr("łącznik ROZDZIEL", M.po_rozdzieleniu(str(t / "dane"), ["Doc%d pl.txt" % i for i in range(4)], str(t / "most")) and (t / "most" / "diagnostyka_zbiorcza.json").is_file())
        spr("łącznik nie rzuca wyjątku", M.po_rozdzieleniu(str(t / "dane"), ["Doc0 pl.txt"], str(t / "dane" / "x")) is None)
        D.uruchom(pary, brak, t / "bez", argparse.Namespace(procesy=1, detektory=None, pamiec=None, bez_tresci=True))
        txt = "".join(f.read_text(encoding="utf-8") for f in (t / "bez").glob("*.json"))
        spr("raport bez treści", not any(s in txt for s in ("Oprzeł", "184", "kitchen", "Doc0", "ścian")))
        spr("pliki wejściowe bez zmian", skrot() == przed)
        try:
            D.uruchom(pary, brak, t / "dane" / "raport", argparse.Namespace(procesy=1, detektory=None, pamiec=None, bez_tresci=False))
            spr("odmowa zapisu przy dokumentach", False)
        except SystemExit:
            spr("odmowa zapisu przy dokumentach", not (t / "dane" / "raport").exists())
    print("test: %d/%d" % (ile - len(zle), ile))
    return 1 if zle else 0
