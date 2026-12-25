# Dziennik zmian i wyników testów

Najnowsza wersja na górze. Przed zmianą istniejącego pliku poprzednia wersja trafia do `poprzednie_wersje/`.

## 1.0 (2026-12-25)

**Zawartość:** detektory `nieprzetlumaczone`, `pominiecia`, `narrator`, `liczby_nazwy`, `fleksja`, `dialogi` i `petle`, wspólny format JSON, łącznik z ROZDZIEL, testy i instrukcja.

**Wyniki testów w środowisku Linux:**

- `python diagnostyka.py test`: 66/66, w tym zgodność raportów ze `SCHEMAT_RAPORTU.json`, niezmienione pliki wejściowe oraz ten sam wynik przy 1 i 3 procesach.
- Pomiary na publicznych tekstach ze sztucznie wstawionymi błędami: tabela w `INSTRUKCJA_DIAGNOSTYKA.md`.

**Nie sprawdzono:** Windows, integracji z ROZDZIEL, prawdziwych tłumaczeń DeepL. Te testy wykonuje ChatGPT.

## Zasady zmian

1. Każdy detektor zapisuje wyniki przez `Dokument.wynik(...)` i musi przejść walidację `SCHEMAT_RAPORTU.json`.
2. Zmiana detektora wymaga przypadku testowego w `testy.py`: jednego z błędem i jednego poprawnego.
3. Wpis w tym dzienniku podaje wersję, powód zmiany i wynik testów przed zmianą i po niej.
4. Diagnostyka nie zmienia oryginałów, tłumaczeń ani głównego kodu ScalitreCor.
