# ScalitreCor 2026.12.25.2 — wersja testowa
Uruchom Uruchom_ScalitreCor.cmd (Python 3.12, Tkinter). SCAL i ROZDZIEL działają bez LLM. Diagnostyka uruchamia się po pomyślnym zwykłym ROZDZIEL; można ją również uruchomić przyciskiem DIAGNOSTYKA. Raport raport_diagnostyczny.json zapisuje się atomowo w org, bez cytatów i bez zmian EN/PL. Zawiera nazwy i skróty plików, linie, kategorie oraz zadania. Dokumenty o niepewnym dopasowaniu lub awarii detektora mają status WSTRZYMANE. Nie ma automatycznego CORE ani korekty LLM.
Opcjonalnie uruchom Instaluj_Diagnostyke.cmd w celu instalacji Morfeusz2 i akceleracji Numba/NumPy w lokalnym środowisku użytkownika (internet tylko przy instalacji). Od tej chwili działa offline. Bez bibliotek akceleracji jest wersja Python; bez Morfeusza raport jest niepełny, a kod wyjścia ROZDZIEL nie zmienia się. Cache kompilatora należy do lokalnego środowiska Pythona, nie stanowi raportu katalogu. Zmienna SCALITRE_FAST_ALIGN=0 wymusza wersję referencyjną.
Słownik i dotychczasowe zachowanie SCAL/ROZDZIEL nie zostały przebudowane. Klasyfikacja reguł i walidacja trafności detektorów pozostają w toku. Raport diagnostyczny jest osobnym trwałym raportem.

## Baza błędów DeepL
Przycisk Baza błędów otwiera edytor z filtrowaniem, podglądem, dodawaniem, edycją, włączaniem i wyłączaniem reguł, testem wpisanego tekstu oraz historią. Autorytatywna baza: baza_regul.json obok programu. Oryginalny plik poprawki_deepl.txt pozostaje nietknięty jako kopia i źródło zgodności dla starszych wersji. Nie edytuj go w nowej wersji. Wszystkie 359 istniejących reguł zachowują dotychczasową aktywność i kolejność; klasy A–F są roboczymi rekomendacjami, a nie automatycznym przełączeniem. Nowa reguła domyślnie jest kontekstowa, aktywna i klasy F. Aktywna reguła kontekstowa jest zgłoszeniem dla przyszłego LLM; nie wykonuje zamiany. Aktywna automatyczna reguła jest stosowana przez dotychczasowy silnik ROZDZIEL. Historia jest częścią atomowo zapisywanej bazy. Nie edytuj bazy równocześnie na kilku komputerach Dropbox – lokalna kontrola wersji nie jest rozproszoną blokadą. Test reguły jest tylko podglądem tekstu, nie zmienia plików. Tryb kontekstowy nie jest jeszcze automatyczną korektą AI.


### 2026.12.25.5-pre

- SCAL i ROZDZIEL działają bez LLM. Raport diagnostyczny JSON powstaje automatycznie po udanym ROZDZIEL lub osobno przez DIAGNOSTYKA.
- KOREKTA LLM: lokalne LM Studio, Gemma 26B Heretic, domyślny limit 5% słów kwalifikowanych, wyłącznie linie z raportu. Kontekst nie jest edytowany. Wymaga aktualnego raportu i wariantu diagnostycznego z Morfeuszem.
- Pliki w core z sufiksem _core.txt, bez nadpisywania, raport korekty JSON w katalogu roboczym. EN i PL nie są modyfikowane. Brakujące linie lub niepewne dopasowanie wymagają uwagi.
- Import bazy błędów TXT/JSON z podglądem, bez nadpisywania reguł; nowe reguły kontekstowe.
- Walidacja autonomiczna 156 przypadków: 148 poprawnych JSON, 1/81 dokładnych korekt, 0/67 nadkorekt. Czas 211,71 s. Nie jest to wydanie produkcyjne.

### 2026.12.25.6-pre

Jedna wersja na wszystkie komputery. W tle sprawdza lokalne API LM Studio na 127.0.0.1:1234, wybrany model i bibliotekę Morfeusz2. Przycisk KOREKTA LLM jest nieaktywny, dopóki komponenty nie są dostępne. Nie pobiera ani nie uruchamia modelu podczas sprawdzania. Brak AI nie blokuje SCAL, ROZDZIEL ani diagnostyki. Korekta na katalogu bez raportu automatycznie wykonuje diagnostykę po potwierdzeniu. Ręczna diagnostyka dostępna w Narzędziach. Ikona to oryginalna symbolika Scalitre na zielonym tle.

### 2026.12.25.7-pre (development)

- Wstępna integracja autonom v2: podwójna ocena, odrzucanie powtórzonych kluczy i dwóch wartości JSON, jedno ponowienie wadliwej oceny. Test regresji 26/81 napraw, 1/67 nadkorekt, 0/8 zgadywania. Ocena Perplexity 6/41 złych zapisanych zmian, dlatego nie zatwierdzono silnika produkcyjnie.
- Korekta częściowa: pomijane pary z brakującym EN, nieaktualnym SHA256, niewłaściwym dopasowaniem i innymi blokadami. Nie blokują całego folderu.
- Limit dotyczy tylko zadań POPRAWKA_LLM z zakwalifikowanych linii; kolejka priorytetowa, budżet dokumentu/folderu, raport POZA LIMITEM. Brakujące fragmenty oraz ustalanie narratora pozostają do osobnej ścieżki. Raport odróżnia zakres kwalifikowany, cały korpus i kontekst.
- Hamulec zmian liczony względem całego dokumentu PL. Pliki CORE i wejściowe bez nadpisywania.

## 2026.12.26.3-pre
Raporty: org/raport_diagnostyczny.json i org/raport_korekty_llm.json. Korekta aktualizuje jeden raport stanu, zachowuje zgodnosc ze starymi raportami w katalogu glownym. Nieudana publikacja moze byc wznowiona. W zwyklym trybie tylko zweryfikowane zmiany zastepuja plik PL w katalogu glownym; kopia DeepL w tech, oryginal EN w org, CORE jako lokalna kopia kontrolna. Tryb --audit nie podmienia PL. Przyciski operacji zmieniaja kolor po zakonczeniu; zmiana katalogu resetuje kolory.

## 2026.12.26.4-pre
Zielony przycisk oznacza zweryfikowany sukces (kod 0), takze z ostrzezeniami informacyjnymi. Czerwony oznacza niepowodzenie lub wynik niepelny. Niebieski oznacza niewykonana operacje; zmiana katalogu resetuje kolory.

## 2026.12.26.5-pre
Ponowienie LLM: pojedyncze fragmenty, jeden rygorystyczny odczyt tablicy JSON na fragment, niezaleznie od zwyklej korekty. Po bledzie formatu zachowujemy PL, zapisujemy przyczyne i nie kwalifikujemy tego zadania do dalszego ponawiania w tej samej diagnostyce. Walidator 2.4 bez zmian.

## 2026.12.26.6-pre
Przycisk ponowienia jest aktywny tylko dla rzeczywistych zadan z aktualnego raportu. Kontrola raportow przebiega w tle po zmianie katalogu, zakonczeniu operacji i okresowo; nie blokuje GUI.
