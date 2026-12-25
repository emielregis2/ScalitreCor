# Diagnostyka – eksperymentalna akceleracja (2026-12-25)

Nie zmienia głównego kodu ScalitreCor ani materiałów Perplexity. Wersja przyspieszona stosuje Numba i NumPy opcjonalnie, zachowując referencyjny algorytm Python. Gdy import jest niedostępny, używa referencji. Zmienna SCALITRE_FAST_ALIGN=0 wymusza referencję. Instalacja pakietów wyłącznie w opcjonalnym środowisku AI.

Pomiar na 3 parach, 273540 słów PL, ten sam lokalny korpus testowy:
- referencja: 126,09 s (pomiar procesowy wcześniejszego testu);
- akceleracja: 25,54 s (pomiar procesu, cache po testach, obciążenie w tle);
- 4 raporty JSON identyczne po pominięciu pól czasu;
- 150 losowych par syntetycznych: 0 rozbieżności mapowania i kosztu;
- testy jednostkowe: 66/66;
- 4,49% słów docelowych w zadaniach LLM (nie zawiera dodatkowego kontekstu ani słów EN).
- Pełny korpus 116 par: test w toku. Nie uznawać tej wersji za produkcyjną przed porównaniem pełnych wyników.
- Do walidacji pozostaje trafność alarmów, bezpieczeństwo integracji ROZDZIEL i zachowanie w środowisku bez Numba.

Zmiana: pasmowy algorytm dynamiczny został zaimplementowany numerycznie (skompilowany), bez zmiany ruchów i funkcji kosztu. Referencyjna implementacja pozostała w rdzen.py, a dodatkowy moduł to fast_align.py.