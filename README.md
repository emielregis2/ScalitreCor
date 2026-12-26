# ScalitreCor

**2026.12.26.2-pre** – wersja przedprodukcyjna (Windows, Python 3.12).

Lokalne narzędzie do przygotowania i postedycji tłumaczeń EN–PL z DeepL.

## Funkcje
- SCAL: przygotowanie zbiorczych plików TXT do zewnętrznego tłumaczenia.
- ROZDZIEL: odbudowanie osobnych plików PL, przeniesienie oryginałów do org, raport rozbieżności oraz automatyczna diagnostyka Python.
- Edytowalna baza błędów DeepL, import i test reguł.
- Opcjonalna KOREKTA LLM: Gemma 26B w lokalnym LM Studio, wyłącznie zadania zakwalifikowane przez diagnostykę. Brak modelu nie blokuje podstawowych funkcji.
- Wyniki LLM w core z sufiksem _core.txt, bez modyfikacji plików EN/PL. Oddzielny raport, propozycje oraz dziennik wznowienia.

## Uruchomienie z kodu
1. Zainstaluj Python 3.12 x64 z Tkinter.
2. Opcjonalnie uruchom Instaluj_Diagnostyke.cmd (Morfeusz2, NumPy, Numba; Internet potrzebny podczas instalacji).
3. Uruchom Uruchom_ScalitreCor.cmd.
4. Wybierz katalog roboczy. SCAL i ROZDZIEL nie wymagają LLM.

Na komputerze z LM Studio uruchom lokalny serwer na 127.0.0.1:1234 i załaduj model zgodny z polem modelu w aplikacji. Korekta pozostaje nieaktywna bez właściwego środowiska. Nie pobiera modeli ani nie korzysta z zewnętrznego API.

## Wersja 8b-pre
Zamrożony silnik 2.4 w trybie tylko_dowod. Bez rozszerzonych dowodów 1.1. Zachowuje zweryfikowane korekty także przy pojedynczych nieskutecznych zadaniach; utrata połączenia, zmiana źródła i inne blokady bezpieczeństwa nadal wstrzymują publikację. Raportuje kody przyczyn i liczbę nieudanych zadań. Pracuje na wskazanych liniach, a nie redaguje całego tekstu.

## Status jakości
Testy integracyjne Windows i test częściowego zapisu 7/7 przeszły. Na zestawie kontrolnym 60 przypadków silnik 2.4 zapisał 10 zmian: 9 dobrych, 1 częściową, 0 złych. Próbka nie potwierdza jeszcze limitu 5% złych zmian na rzeczywistych dokumentach. Korekta LLM jest funkcją testową; zalecana praca na kopii danych. Nie uruchamiać masowo bez oceny pilota. Reguły słownikowe nadal wymagają przeglądu kontekstowości.

Testy dotyczące prywatnego korpusu uruchamiać wyłącznie po świadomym wskazaniu danych lokalnych; repozytorium nie zawiera korpusu, logów pilota ani modeli.

Historia: README_SCALITRECOR.md.

## 8c-pre: GUI responsiveness

Windows Tk: expanded uniform image tiles, preserving the original rounded corners and compact button sizing. Log events are buffered per poll; LLM status/button changes no longer repaint unchanged state. Processing engines and the frozen 2.4 validator are unchanged.

## 8d-pre: consistent dialogs

Information, warnings, errors and confirmations use the ScalitreCor theme (light/dark), modal focus, safe negative default and scrollable messages. Native file/folder choosers remain unchanged.

## 8e-pre: fast-only LLM mode

Only confirmed repairable findings. At most four independent fragments per request, individual read-only context, evidence prefilter before the two blind judging passes. Confirmed copied EN fragments and repeat loops with verifiable positions can enter this queue. Missing paragraphs without reliable insertion coordinates remain in reports. Grouped prompts and new evidence routing require real-material validation. Frozen autonom.py 2.4 is unchanged. Earlier CORE files are not overwritten.

## 8f-pre: Python first
Confirmed deterministic edits (class A automatic dictionary rules, exact loops, uniquely located quote repairs, simple numeric and spelling errors) precede new in-memory diagnostics. Only confirmed residual tasks go to LLM. Without LM Studio the unified correction runs Python; documents with residual tasks await LLM, without publishing an incomplete CORE. Existing CORE is never overwritten. Read-only plan: python korekta_llm.py FOLDER --plan.

## 2026.12.26.2-pre
Automatic local LM Studio startup and exact installed model loading only after Python leaves confirmed residual tasks. Never downloads models or exposes the server to the network. Atomic report publication retries intermittent sharing violations and publishes a new report if the old one remains locked.

## 2026.12.26.2-pre
Lossless decoding using the diagnostic encoding (UTF-8, Windows-1250/1252 and BOM-marked UTF-16/32). New retry button selects only failed task lines from the latest completed matching diagnostic report, including errors before correction. Existing CORE is never overwritten; a partial CORE receives a separate new revision only if retry accepts changes. Final summary counts blocked and failed tasks with reasons.
