# DIAGNOSTYKA: detektory błędów DeepL i wspólny raport

Program porównuje oryginał EN z przekładem PL i zapisuje raport JSON. Działa lokalnie, bez LLM i bez sieci. Pliki wejściowe tylko czyta. Główny kod ScalitreCor nie został zmieniony.

## Uruchomienie

```powershell
python -m pip install morfeusz2
python diagnostyka.py test
python diagnostyka.py para "Tekst.txt" "Tekst pl.txt" --wyjscie "D:\raporty"
python diagnostyka.py katalog "D:\kopia_korpusu" --wyjscie "D:\raporty" --procesy 4 --bez-tresci
```

Test ma się zakończyć wynikiem `test: 66/66`. Kod wyjścia 0 oznacza komplet, a 2: błąd pliku, brak oryginału albo niesprawny detektor.

- Oryginał `X.txt` jest szukany w `org`, a potem obok `X pl.txt`. Pliki techniczne `_all pl.txt` są pomijane.
- Katalog raportów musi leżeć poza katalogiem dokumentów. W przeciwnym razie program odmówi pracy.
- Zwykły raport zawiera cytaty z dokumentów. `--bez-tresci` zostawia typy, numery linii i liczby.
- `--detektory fleksja,narrator` uruchamia wybrane detektory, a `--pamiec CHARACTER_MEMORY.json` (tylko `para`) dodaje dowody płci narratora.

## Co jest potwierdzone, a co podejrzane

| Detektor | POTWIERDZONY | PODEJRZENIE |
|---|---|---|
| `nieprzetlumaczone` | co najmniej 4 kolejne słowa identyczne z EN, w tym typowo angielskie | krótsze ciągi, tytuły i cytaty |
| `pominiecia` | nigdy | akapit lub zdanie EN bez odpowiednika |
| `narrator` | sprzeczność z zatwierdzoną pamięcią albo z wyraźnym „I am a woman/man” w odległości do 3 linii | formy mieszane, dalszy dowód, przesłanka anatomiczna |
| `liczby_nazwy` | jedna liczba EN zastąpiona jedną inną liczbą, bez śladu przeliczenia jednostek | pozostałe liczby i wszystkie nazwy |
| `fleksja` | formy ze znanych rodzin błędów, „w mnie”, „się się” | wyraz spoza słownika SGJP, zły przypadek po przyimku lub czasowniku |
| `dialogi` | niesparowany cudzysłów przy sparowanym EN; wypowiedź bez żadnego oznaczenia | wypowiedź przez kilka linii, wielka litera po wypowiedzi, mniej cytatów niż w EN |
| `petle` | fraza powtórzona 4 razy, a wielowyrazowa 3 razy, inaczej niż w EN | krótsze powtórzenia |

„Potwierdzony” znaczy, że spełniona jest reguła formalna. To nie jest gwarancja błędu: tłumacz mógł świadomie zmienić liczbę. Większość form żeńskich lub męskich w PL nigdy nie jest dowodem płci.

## Format raportu

Pełny opis pól jest w `SCHEMAT_RAPORTU.json`. Najważniejsze:

- `wyniki`: każdy błąd ma stały identyfikator, status, siłę podejrzenia, miejsce w PL, linie EN, powód, dowody i ewentualną sugestię.
- `zadania_llm`: wyniki zgrupowane według linii PL, z numerami linii kontekstu. Podejrzenia o sile `niska` nie tworzą zadań.
- `dzialanie`: `POPRAWKA_LLM`, `UZUPELNIENIE_LLM`, `USTAL_NARRATORA`, `PONOWNE_TLUMACZENIE_AKAPITU` lub `TYLKO_INFORMACJA`.
- `podsumowanie.udzial_slow_w_zadaniach`: jaka część przekładu trafi do LLM.
- `detektory.*.stan`: awaria jednego detektora nie zatrzymuje reszty, ale jest widoczna.

## Pomiary

To pomiary na danych publicznych, nie na tłumaczeniach DeepL. Błędy wstawiono sztucznie, a gęstość błędów była większa niż w zwykłym tekście. Reguły poprawiano na części tych samych danych, więc wyniki na korpusie mogą być gorsze.

| Wstawiony błąd | Wykryte | Trafiło do zadań LLM | Potwierdzone |
|---|---|---|---|
| zdanie EN zamiast PL (TED) | 503 z 507 | 497 | 479 |
| zmieniona cyfra (TED) | 238 z 241 | 228 | 135 |
| usunięty cudzysłów (TED) | 165 z 165 | 163 | 141 |
| usunięty akapit (TED) | 513 z 563 | 491 | 0 |
| usunięte zdanie (TED) | 357 z 556 | 296 | 0 |
| nazwa zamieniona na inną (powieść) | 116 z 141 | 113 | 0 |
| literówka w nazwie (powieść) | 103 z 141 | 96 | 0 |

„Wykryte” oznacza alarm w tym samym akapicie. Część mogłaby się pojawić i bez wstawionego błędu: przy nazwach alarm miało wcześniej 8 ze 141 akapitów. W 4576 niezmienionych akapitach TED zadania dla LLM miało: pominięcia 111, liczby i nazwy 166, dialogi 142, fleksja 211. To nie są same fałszywe alarmy, bo w tych napisach są prawdziwe błędy i swobodny przekład.

- **BENCHMARK_EN_PL:** 13 z 19 błędów z rodzin F01, F02, F07, G01, L08, N03, N05, N06, N09, R03 i S02 otrzymało właściwą kategorię. W 75 przypadkach poprawnych i niejednoznacznych były 2 alarmy, oba jako podejrzenia. Reguły powstały częściowo na podstawie tego zestawu.
- **Czas:** para plików 1,6 MB EN i 1,5 MB PL (197 tys. słów) zajęła 30 s w moim środowisku, na jednym procesie, przy użyciu 0,64 GB pamięci. Na PX13 trzeba to zmierzyć.

## Czego program nie wykryje

- Poprawnej formy użytej w złym miejscu, np. złego przypadka przymiotnika lub złego rodzaju innej postaci niż narrator.
- Pominięcia kilku słów w zdaniu. Przykład „She kissed him, then slapped him” → „Pocałowała go” pozostaje niewykryty.
- Nazwy występującej mniej niż 3 razy oraz nazwy konsekwentnie źle przetłumaczonej.
- Narratora, którego płci nie wskazuje ani EN, ani zatwierdzona pamięć. Program wtedy nie zgaduje.
- Błędów znaczenia, stylu i kalk składniowych.

## Zadanie dla ChatGPT: integracja z ROZDZIEL

1. Pracuj na kopii i zachowaj poprzednią wersję `rozdziel.py`.
2. Dodaj wywołanie po `promuj_nowe_wyniki(d, wd, wyniki)`. W przejrzanej wersji było to w trzech miejscach (okolice linii 1533, 1729 i 1777); sprawdź bieżący kod.

```python
sys.path.insert(0, KATALOG_DIAGNOSTYKI)
from most_rozdziel import po_rozdzieleniu
po_rozdzieleniu(d, wyniki, os.path.join(KATALOG_RAPORTOW, os.path.basename(d)))
```

3. W miejscu z okolic linii 1729 (`--bez-org`) listę `wyniki` trzeba wziąć z `oczekiwane_pliki(...)`, tak jak robi to istniejące wywołanie.
4. Nie zmieniaj kodu wyjścia ROZDZIEL na podstawie diagnostyki. `po_rozdzieleniu` nie rzuca wyjątków, a przy problemie wypisuje uwagę.
5. Dodaj osobną funkcję DIAGNOSTYKA w GUI, która uruchamia `diagnostyka.py katalog`. Oba wejścia korzystają z tego samego kodu i formatu.
6. Jeśli dwa katalogi mają tę samą nazwę, dodaj do nazwy katalogu raportów skrót ścieżki. Inaczej drugi raport zbiorczy nadpisze pierwszy.

## Zadanie dla ChatGPT: test na 116 dokumentach

1. Skopiuj korpus i zapisz sumy SHA-256 wszystkich plików.
2. Uruchom test, potem 3 dokumenty, a na końcu 116. Zapisz czas i użycie pamięci.
3. Uruchom całość z `--procesy 1` i `--procesy 4`. Porównaj raporty bez pól `sekund` i `utworzono`.
4. Ponownie policz SHA-256. Każda różnica oznacza błąd krytyczny.
5. Do rozmowy przekazuj tylko raporty z `--bez-tresci`. Cytaty ocenia użytkownik lub model lokalny.
6. Z każdego typu wylosuj do 20 wyników POTWIERDZONY i do 20 PODEJRZENIE o sile `wysoka`. Oceń: błąd, nie błąd, nie wiadomo.
7. Podaj dla każdego typu liczbę wyników, trafność próby i udział słów w zadaniach.

**Warunki zatrzymania:** zmiana pliku wejściowego, `BLAD` w którymkolwiek detektorze lub różnica między 1 a 4 procesami. Jeśli mniej niż 95% ocenionych wyników POTWIERDZONY danego typu to błędy, przenieś ten typ do podejrzeń. Dokumenty z `wymaga_uwagi: true` odłóż, bo dopasowanie linii jest niepewne.

Nie uruchamiaj korekty LLM przed oceną próby. LLM ma dostać tylko linie z `zadania_llm`, ich odpowiedniki EN i kontekst. Wynik `PODEJRZENIE` musi mu pozwalać na odpowiedź „bez zmian”.

## Pliki i licencje

- `diagnostyka.py`: program i API; `rdzen.py`: dopasowanie linii i format; `d_*.py`: detektory; `petle.py`: wcześniejszy detektor pętli.
- `most_rozdziel.py`: łącznik z ROZDZIEL; `testy.py`: testy; `SCHEMAT_RAPORTU.json`: schemat.
- `slownik_en_pl.json`: 4742 rdzenie angielskie zbudowane ze zdań [Tatoeba przez OPUS](https://opus.nlpl.eu/Tatoeba), licencja CC BY 2.0.
- Teksty pomiarowe: [TED2020](https://opus.nlpl.eu/TED2020), [Books](https://opus.nlpl.eu/Books) i [UD Polish-PDB](https://github.com/UniversalDependencies/UD_Polish-PDB). Nie są dołączone.
