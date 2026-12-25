"""Łącznik ROZDZIEL → DIAGNOSTYKA. Nie rzuca wyjątków, nie zmienia tekstów ani kodu wyjścia ROZDZIEL.

W rozdziel.py, po promuj_nowe_wyniki(d, wd, wyniki):
    from most_rozdziel import po_rozdzieleniu
    po_rozdzieleniu(d, wyniki, KATALOG_RAPORTOW)      # katalog poza katalogiem z dokumentami
"""
import argparse, os


def po_rozdzieleniu(d, wyniki, wyjscie, procesy=1, bez_tresci=False):
    """d = katalog dokumentów, wyniki = nazwy plików „X pl.txt”. Zwraca ścieżkę raportu zbiorczego albo None."""
    try:
        import diagnostyka as D
        pary, brak = [], []
        for w in sorted(wyniki, key=str.lower):
            o = w[:-7] + ".txt"
            en = next((x for x in (os.path.join(d, "org", o), os.path.join(d, o)) if os.path.isfile(x)), None)
            pl = os.path.join(d, w)
            if en and os.path.isfile(pl):
                pary.append((en, pl))
            else:
                brak.append(pl)
        if not pary:
            print("DIAGNOSTYKA: brak par EN–PL")
            return None
        D.uruchom(pary, brak, wyjscie, argparse.Namespace(procesy=procesy, detektory=None, pamiec=None, bez_tresci=bez_tresci))
        return os.path.join(str(wyjscie), "diagnostyka_zbiorcza.json")
    except (Exception, SystemExit) as e:
        print("UWAGA: DIAGNOSTYKA nie powstała (%s: %s). Wynik ROZDZIEL bez zmian." % (type(e).__name__, e))
        return None
