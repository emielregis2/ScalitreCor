"""Niepoprawne formy fleksyjne (F01, F02, F07, S02). Słownik SGJP przez Morfeusza."""
import re
from collections import Counter
from rdzen import SLOWO, morf

NAZWA = "fleksja"
# Formy nieistniejące w SGJP z LINGUISTIC_RULES.json (rodziny R1–R10)
ZNANE = {"lizaj": ["liż", "R1"],
         "pisaj": ["pisz", "R1"],
         "czesaj": ["czesz", "R1"],
         "wiązaj": ["wiąż", "R1"],
         "związaj": ["zwiąż", "R1"],
         "rozwiązaj": ["rozwiąż", "R1"],
         "płakaj": ["płacz", "R1"],
         "skakaj": ["skacz", "R1"],
         "pokazaj": ["pokaż", "R1"],
         "ukazaj": ["ukaż", "R1"],
         "kąpaj": ["kąp", "R1"],
         "łamaj": ["łam", "R1"],
         "drapaj": ["drap", "R1"],
         "ssaj": ["ssij", "R1"],
         "wessaj": ["wessij", "R1"],
         "wcisnij": ["wciśnij", "R2"],
         "przycisnij": ["przyciśnij", "R2"],
         "nacisnij": ["naciśnij", "R2"],
         "ucisnij": ["uciśnij", "R2"],
         "zasnij": ["zaśnij", "R2"],
         "wycisnij": ["wyciśnij", "R2"],
         "odcisnij": ["odciśnij", "R2"],
         "rosnij": ["rośnij", "R2"],
         "ugryzili": ["ugryźli", "R3"],
         "zagryzili": ["zagryźli", "R3"],
         "przegryzili": ["przegryźli", "R3"],
         "wgryzili": ["wgryźli", "R3"],
         "znalezili": ["znaleźli", "R3"],
         "wylezili": ["wyleźli", "R3"],
         "wiezili": ["wieźli", "R3"],
         "przywiezili": ["przywieźli", "R3"],
         "niesili": ["nieśli", "R3"],
         "przyniesili": ["przynieśli", "R3"],
         "trzęsili": ["trzęśli", "R3"],
         "czyszczali": ["czyścili", "R4"],
         "goszczali": ["gościli", "R4"],
         "mszczali": ["mścili", "R4"],
         "popieszczali": ["popieścili", "R4"],
         "mieszczali": ["mieścili", "R4"],
         "szyjali": ["szyli", "R5"],
         "myjali": ["myli", "R5"],
         "żujali": ["żuli", "R5"],
         "plujali": ["pluli", "R5"],
         "kłujali": ["kłuli", "R5"],
         "czujali": ["czuli", "R5"],
         "wyjali": ["wyli", "R5"],
         "ryjali": ["ryli", "R5"],
         "pocałunkować": ["całować", "R6"],
         "uściskować": ["ściskać", "R6"],
         "dotykować": ["dotykać", "R6"],
         "jękować": ["jęczeć", "R6"],
         "dreszczować": ["drżeć", "R6"],
         "uśmiechować": ["uśmiechać", "R6"],
         "szeptować": ["szeptać", "R6"],
         "klapsować": ["dawać klapsa", "R6"],
         "zatrzeł": ["zatarł", "R7"],
         "wytrzeł": ["wytarł", "R7"],
         "potrzeł": ["potarł", "R7"],
         "otrzeł": ["otarł", "R7"],
         "oprzeł": ["oparł", "R7"],
         "podeprzeł": ["podparł", "R7"],
         "rozdrzeł": ["rozdarł", "R7"],
         "umrzeł": ["umarł", "R7"],
         "zamrzeł": ["zamarł", "R7"],
         "rozprzeł": ["rozparł", "R7"],
         "odpchnij": ["odepchnij", "R8"],
         "rozpchnij": ["rozepchnij", "R8"],
         "zpchnij": ["zepchnij", "R8"],
         "roztrzyj": ["rozetrzyj", "R8"],
         "ztrzyj": ["zetrzyj", "R8"],
         "rozdrzyj": ["rozedrzyj", "R8"],
         "zdrzyj": ["zedrzyj", "R8"],
         "odprzyj": ["odeprzyj", "R8"],
         "podprzyj": ["podeprzyj", "R8"],
         "rozprzyj": ["rozeprzyj", "R8"],
         "wyliżony": ["wylizany", "R9"],
         "obliżony": ["oblizany", "R9"],
         "wiążony": ["wiązany", "R9"],
         "związony": ["związany", "R9"],
         "całowony": ["całowany", "R9"],
         "drapony": ["drapany", "R9"],
         "kąpony": ["kąpany", "R9"],
         "głaskony": ["głaskany", "R9"],
         "ssony": ["ssany", "R9"],
         "słyszelili": ["słyszeli", "R10"],
         "leżelili": ["leżeli", "R10"],
         "drżelili": ["drżeli", "R10"],
         "krzyczelili": ["krzyczeli", "R10"],
         "milczelili": ["milczeli", "R10"],
         "siedzielili": ["siedzieli", "R10"],
         "patrzylili": ["patrzyli", "R10"],
         "widzielili": ["widzieli", "R10"]}

RZADY = {"do": "gen", "bez": "gen", "dla": "gen", "od": "gen", "u": "gen", "ku": "dat"}
# Czasowniki łączące się tylko z dopełniaczem albo narzędnikiem (rzeczownik bezpośrednio po czasowniku)
CZAS_RZAD = {q: "gen" for q in "bać szukać poszukiwać słuchać posłuchać potrzebować używać użyć pragnąć zapragnąć unikać uniknąć nienawidzić żądać zażądać pilnować wstydzić pozbyć pozbywać domyślać".split()}
CZAS_RZAD.update({q: "inst" for q in "kiwać kiwnąć machać machnąć opiekować".split()})
SIE = {"bać", "wstydzić", "domyślać", "pozbyć", "pozbywać", "opiekować"}
OGONKI = {"a": "ą", "ą": "a", "e": "ę", "ę": "e", "c": "ć", "ć": "c", "l": "ł", "ł": "l", "n": "ń", "ń": "n", "o": "ó", "ó": "o", "s": "ś", "ś": "s", "z": "żź", "ż": "zź", "ź": "zż"}


def znane(w):
    return bool(morf(w)) or (w.startswith("nienaj") and bool(morf(w[3:]))) or (w.startswith("nie") and len(w) > 6 and bool(morf(w[3:])))


def warianty(w):
    """Istniejące wyrazy różniące się jednym znakiem diakrytycznym."""
    return sorted({w[:i] + z + w[i + 1:] for i, c in enumerate(w) for z in OGONKI.get(c, "") if morf(w[:i] + z + w[i + 1:])})


def cechy(w, klasy):
    """Zbiór (liczba, przypadek, rodzaj) albo None, gdy wyraz może należeć do innej klasy."""
    r = [x[4].split(":") for x in morf(w)]
    if not r or any(x[0] not in klasy for x in r):
        return None
    return {(l, p, q) for x in r if len(x) > 3 for l in x[1].split(".") for p in x[2].split(".") for q in x[3].split(".")}


def wykryj(d):
    ile = Counter(x.lower() for _, t, _ in d.pl for x in SLOWO.findall(t))
    pocz_en = {w.lower()[:max(4, len(w) - 2)] for w in SLOWO.findall(d.en_tekst) if len(w) >= 4}
    for j, (_, t, _) in enumerate(d.pl):
        en = d.en_linii(j)
        w = [(x.group(), x.start(), x.end()) for x in SLOWO.finditer(t)]
        for i, (s, a, b) in enumerate(w):
            l = s.lower()
            nast = w[i + 1] if i + 1 < len(w) and re.fullmatch(r"[ \u00a0]+", t[b:w[i + 1][1]]) else None
            if l in ZNANE:
                d.wynik(NAZWA, "forma_nieistniejaca", "F01", "POTWIERDZONY", "Formy nie ma w słowniku SGJP; należy do znanej rodziny błędów " + ZNANE[l][1], (j, a, b), en, sugestia=ZNANE[l][0], dowody={"wystapien": ile[l]})
            elif s[0].islower() and s.islower() and len(s) >= 3 and "'" not in s and "’" not in s and not znane(l) and not re.search(r"(.)\1\1|^[^aeiouyąęó]+$", l) and t[b:b + 1] != "-" and t[a - 1:a] != "-" and not (len(l) <= 5 and t[b:b + 1] == "."):
                if any(l.startswith(p) for p in pocz_en):
                    continue          # wyraz przejęty z EN i ewentualnie odmieniony
                v = warianty(l)
                d.wynik(NAZWA, "forma_nieznana", "F01", "PODEJRZENIE", "Wyrazu nie ma w słowniku SGJP" + ("; jest wariant z innym znakiem diakrytycznym" if v else "; może to być neologizm lub slang"), (j, a, b), en,
                        "wysoka" if len(v) == 1 else "srednia", sugestia=v[0] if len(v) == 1 else None, dowody={"wystapien": ile[l], "warianty": v})
            elif s[:1].isupper() and l[1:] == s[1:] and len(s) >= 5 and not znane(l) and (a == 0 or re.search(r"(?:^|[.!?…])[\s\"„”“»«–—-]*$", t[:a])) and not any(l.startswith(p) for p in pocz_en):
                v = warianty(l)
                if len(v) == 1:
                    d.wynik(NAZWA, "forma_nieznana", "F01", "PODEJRZENIE", "Wyrazu nie ma w słowniku SGJP; jest wariant z innym znakiem diakrytycznym", (j, a, b), en, "wysoka", sugestia=v[0].capitalize(), dowody={"wystapien": ile[l], "warianty": v})
            if l == "w" and nast and nast[0].lower() == "mnie":
                d.wynik(NAZWA, "wokalizacja_przyimka", "F07", "POTWIERDZONY", "Przed „mnie” używa się „we”", (j, a, nast[2]), en, waga="mala", sugestia=("We " if s == "W" else "we ") + nast[0])
            if l == "się" and nast and nast[0].lower() == "się":
                d.wynik(NAZWA, "podwojone_sie", "S02", "POTWIERDZONY", "Powtórzone „się”", (j, a, nast[2]), en, waga="mala", sugestia=s)
            if l in RZADY and nast and nast[0].islower():
                c = cechy(nast[0], {"subst"})
                if c and not any(x[1] == RZADY[l] for x in c):
                    d.wynik(NAZWA, "przypadek_po_przyimku", "F02", "PODEJRZENIE", "„%s” wymaga innego przypadka niż każda możliwa analiza słowa „%s”" % (l, nast[0]), (j, a, nast[2]), en, "wysoka")
            cz = [x for x in morf(l) if x[4].split(":")[0] in ("fin", "praet", "inf", "impt")]
            rz = {CZAS_RZAD.get(x[3]) for x in cz}
            if cz and len(rz) == 1 and None not in rz and len(cz) == len(morf(l)):
                k = i + 1
                ma_sie = k < len(w) and w[k][0].lower() == "się"
                k += ma_sie
                if k < len(w) and w[k][0].islower() and re.fullmatch(r"[ \u00a0]+(?:się[ \u00a0]+)?", t[b:w[k][1]]) and (ma_sie or cz[0][3] not in SIE):
                    c, p = cechy(w[k][0], {"subst"}), rz.pop()
                    if c and not any(x[1] == p for x in c) and not all(x[1] in ("nom", "voc") for x in c):
                        d.wynik(NAZWA, "przypadek_po_czasowniku", "F02", "PODEJRZENIE", "Czasownik „%s” wymaga innego przypadka niż każda możliwa analiza słowa „%s”" % (cz[0][3], w[k][0]), (j, a, w[k][2]), en, "wysoka")
