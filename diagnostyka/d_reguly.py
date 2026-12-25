"""Aktywne reguły kontekstowe: tylko sygnały, bez zapisu tekstu."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import baza_regul as B
NAZWA="reguly_uzytkownika"
def wykryj(d):
    rules=[(r,B.pattern(r["zle"])) for r in B.contextual()]
    for j,(_,t,_) in enumerate(d.pl):
        low=t.lower()
        for r,rx in rules:
            if r["zle"].lower() not in low and not any(c in t for c in "İıſK"):continue
            for m in rx.finditer(t):
                d.wynik(NAZWA,"regula_kontekstowa","L01","PODEJRZENIE","Dopasowanie reguły kontekstowej",pl=(j,m.start(),m.end()),en=d.en_linii(j),sila="srednia",sugestia=r["dobrze"],dowody={"regula_id":r["id"]})
