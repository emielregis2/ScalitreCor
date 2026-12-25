# Scalitre

Lokalny program okienkowy do przygotowywania plików TXT do tłumaczenia, rozdzielania wyników DeepL, korekty słownikowej i kontroli kompletności.

## Instalacja (Windows)

1. Zainstaluj Python 3.12 z Tkinter.
2. Sklonuj repozytorium lub pobierz ZIP i rozpakuj do katalogu programu.
3. Uruchom `Uruchom_Scalitre.cmd`. Nie potrzeba API, LLM ani dodatkowych bibliotek Pythona.
4. Opcjonalnie utwórz skrót do `pyw.exe -3.12 "ścieżka\liter_gui.py"` i wybierz ikonę `scalitre.ico` z katalogu programu.

## Praca

- Wybierz katalog roboczy. **SCAL** utworzy pliki zbiorcze do DeepL z limitem domyślnie 900 kB.
- Przetłumacz je samodzielnie w DeepL i zapisz pliki `... pl.txt` lub ZIP w tym samym katalogu. Nie tłumacz spisu.
- **ROZDZIEL** odtworzy dokumenty, poprawi słownik i wykona kontrolę. Domyślna tolerancja wynosi mniej niż 1% rozbieżności dla każdego dokumentu. To miara heurystyczna, nie ocena jakości językowej.
- Przy potwierdzonym sukcesie oryginały EN przechodzą do `org`, tłumaczenia zostają w katalogu roboczym, raporty w `org`. Tymczasowe kopie i logi Scalitre zostają usunięte; przy błędzie pozostają do naprawy. Nie tworzy się katalogu `_scalitre`.
- Brak znacznika, pusty dokument i naruszenie kompletności blokują sprzątanie. Pakiet naprawczy pozwala wybrać serie do ponownego tłumaczenia.
- Program automatycznie dostosowuje kontrast do motywu systemowego.

## Testy

Na danych syntetycznych (bez DeepL):

```powershell
py -3.12 test_gui_workflow.py
py -3.12 test_regresja_kontroli.py
py -3.12 test_automatyczna_naprawa.py
py -3.12 test_tolerancja.py
py -3.12 test_scalitre_storage.py
```

Silnik oparty na projekcie [litert](https://github.com/emielregis2/litert). Scalitre nie przesyła plików do chmury ani nie wykonuje tłumaczenia samodzielnie.
