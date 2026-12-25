"""Potencjalnie pominięte (N03) i dodane (N04) fragmenty. Bez modelu nie da się ich potwierdzić, więc zawsze są podejrzeniem."""
from rdzen import dopasuj, pokrycie, zdania, SLOWO
import math

NAZWA = "pominiecia"


def wykryj(d):
    G = d.grupy
    for g, (a, b, _) in enumerate(G):
        if a and not b:
            for i in a:
                n = len(SLOWO.findall(d.en[i][1]))
                if n < 1:
                    continue
                obok = [k for k in (g - 1, g + 1) if 0 <= k < len(G)]
                dobre = all(G[k][0] and G[k][1] and G[k][2] < 3 for k in obok)
                d.wynik(NAZWA, "akapit_bez_odpowiednika", "N03", "PODEJRZENIE", "Linia EN (%d wyrazów) nie ma dopasowanej linii PL" % n, None, (i,),
                        "wysoka" if dobre and n >= 4 else "srednia" if n >= 4 else "niska", "duza", "UZUPELNIENIE_LLM",
                        dowody={"poprzednia_linia_pl": next((d.pl[G[k][1][-1]][0] for k in range(g - 1, -1, -1) if G[k][1]), None)})
            continue
        if b and not a:
            for j in b:
                if len(SLOWO.findall(d.pl[j][1])) >= 4:
                    d.wynik(NAZWA, "akapit_dodany", "N04", "PODEJRZENIE", "Linia PL nie ma dopasowanej linii EN", (j, 0, len(d.pl[j][1])), (), "srednia", "duza")
            continue
        te, tp, z = d.ten(g), d.tpl(g), d.z(g)
        if len(te) < 40:
            continue
        ze, zp = [te[x:y] for x, y in zdania(te)], [tp[x:y] for x, y in zdania(tp)]
        brak, braklex = [], False
        if len(ze) >= 2:
            for x, y, _ in dopasuj(ze, zp, math.exp(d.srodek)):
                for k in x if not y else ():
                    zn, tr = pokrycie(ze[k], tp)
                    slabe = zn >= 3 and tr / zn <= 0.35
                    if len(ze[k]) >= 20 and (z < -1.2 and not (zn >= 3 and tr / zn > 0.7) or slabe and z < 0.5):
                        brak.append(ze[k])
                        braklex |= slabe
        if len(ze) >= 2 and z < 1.0:
            for q in ze:
                zn, tr = pokrycie(q, tp)
                if q not in brak and (zn >= 4 and tr / zn <= 0.2 or zn == 3 and not tr and z < -0.8):
                    brak.append(q)
                    braklex = True
        j = b[0]
        zakres = (j, 0, len(d.pl[j][1]))
        ciche = len(ze) - len(zp)
        if brak:
            d.wynik(NAZWA, "zdanie_bez_odpowiednika", "N03", "PODEJRZENIE", "Co najmniej jedno zdanie EN nie ma dopasowanego zdania PL" + ("; słownik nie znajduje odpowiedników jego słów" if braklex else ""), zakres, a,
                    "wysoka" if z < -2.5 or braklex and z < -1.2 else "srednia" if z < -0.6 else "niska", "duza", "UZUPELNIENIE_LLM", dowody={"kandydaci_en": brak, "odchylenie_dlugosci": round(z, 2), "zdan_en": len(ze), "zdan_pl": len(zp)})
        elif z < -3.0:
            d.wynik(NAZWA, "przeklad_za_krotki", "N03", "PODEJRZENIE", "PL jest wyraźnie krótszy niż zwykle w tym dokumencie", zakres, a,
                    "wysoka" if z < -4.5 else "srednia", "duza", "UZUPELNIENIE_LLM", dowody={"odchylenie_dlugosci": round(z, 2), "zdan_en": len(ze), "zdan_pl": len(zp)})
        elif te.count("?") > tp.count("?") and ciche > 0 and z < -0.8:
            d.wynik(NAZWA, "pytanie_bez_odpowiednika", "N03", "PODEJRZENIE", "W PL jest mniej pytań i mniej zdań niż w EN", zakres, a, "niska", dzialanie="UZUPELNIENIE_LLM",
                    dowody={"pytan_en": te.count("?"), "pytan_pl": tp.count("?")})
        elif z > 4.0:
            d.wynik(NAZWA, "przeklad_za_dlugi", "N04", "PODEJRZENIE", "PL jest wyraźnie dłuższy niż zwykle w tym dokumencie", zakres, a, "srednia", "duza", dowody={"odchylenie_dlugosci": round(z, 2)})
