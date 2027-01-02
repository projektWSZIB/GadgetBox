# GB-10 – niezależny retest PR #16 po poprawkach QA

Data: 27.12.2026. Commit bazowy PR #16: `04cd78d27e97ee7c7cde8f6f0680144e54560b01`.
Wariant testowany: commit bazowy z lokalnymi poprawkami QA (jeszcze bez nowego SHA commitu).
Środowisko testowe: Python 3.12.16, NumPy 2.3.5, pandas 2.2.3.
Walidator SHA-256: `72f06dfd30e2f43dff5913312d473c7d1b6078e87b2283f45202470749259a8f`.
Testy regresyjne SHA-256: `124a648da00f01a8d13cbeac091606759cba0834148a71002f4da71c3f6ce03e`.

PR: [#16](https://github.com/projektWSZIB/GadgetBox/pull/16).
Zadanie: [GB-10](https://trello.com/c/DhONpKC6).

## Potwierdzenie niezgodności

Każdą mutację wykonano osobno na kopii czystego zestawu sample, przywracając
oryginalne bajty przed kolejnym testem. Ponownie pobrany kod bazowy zweryfikowano
z identyfikatorami blob GitHub. Po poprawce wykonano identyczne mutacje.

| Scenariusz | Przed | Po |
|---|---|---|
| Czyste dane sample | PASS 87/87 | PASS 91/91 |
| Druga kolumna unit_cost_net_pln z wartością -99.99 | PASS 87/87 (błąd) | FAIL, zduplikowane kolumny |
| Duplikat rekordu historii kosztów, stary manifest | PASS 87/87 (błąd) | FAIL, SHA-256 |
| Koszt 64.04 → 0.01 w historii i pliku przekazania | PASS 87/87 (błąd) | FAIL, SHA-256 |
| Brak has_receipts | KeyError | FAIL, brak kolumny |
| Brak sku_code | KeyError | FAIL, brak kolumny |
| Brak erp_cost_history.csv | FileNotFoundError | FAIL, brak wzorca |
| parameters jako niepusta lista w manifeście | AttributeError | FAIL, błędna struktura |

W scenariuszu skoordynowanej zmiany użyto SKU SLU-YON-00001-WHT z datą
2025-10-11. Suma SHA-256 zmienionego pliku nie zgadzała się z manifestem.
Dodatkowo wykazano, że pandas zachowuje pierwszą zduplikowaną kolumnę pod
nazwą oryginalną, a standardowy csv.DictReader zwraca wartość z ostatniej
kolumny. Potwierdza to ryzyko niejednoznaczności dla odbiorcy CSV.

## Wprowadzone poprawki

- DEF-GB10-15: sprawdzenie nagłówka i szerokości rekordów przed parsowaniem
  CSV; odrzucanie niejednoznacznych kolumn.
- DEF-GB10-16: sprawdzenie SHA-256, liczności, kolumn i kluczy plików
  skus.csv oraz erp_cost_history.csv; walidacja dat, kwot i referencji przed
  utworzeniem słownika wzorca. Porównanie kwot bez konwersji do float.
- DEF-GB10-17: jeden odczyt kosztów dla RZ-02 i GB-11; obsługa błędnego JSON,
  nieprawidłowej struktury manifestu oraz brakujących plików i kolumn.
  Testy CLI potwierdzają kod wyjścia 1 i utworzenie raportu FAIL.
- OBS-GB10-04: uzupełnione metadane testów, środowisko oraz identyfikacja
  wersji bazowej i lokalnie testowanych plików.

## Wyniki po poprawkach

| Test | Wynik |
|---|---|
| Walidacja kontraktu sample | 91/91 PASS |
| Walidacja kontraktu full | 91/91 PASS |
| Integralność modelu full | 32/32 PASS |
| Kryteria wolumenowe full | 12/12 PASS |
| Powtarzalność generatora sample | 102/102 SHA-256 zgodne |
| Cały zestaw testów regresyjnych | 19/19 PASS |
| Nowe mutacje DEF-GB10-15 | 2/2 odrzucone |
| Nowe mutacje DEF-GB10-16 | 7/7 odrzucone |
| Nowe mutacje DEF-GB10-17 | 8/8 odrzucone |
| Odtworzone przypadki z poprzedniego review | 7/7 odrzucone |

Cztery nowe kontrole to kontrola manifestu modelu, integralność obu plików
referencyjnych oraz klucze i wartości wzorca kosztów. Generator i format
jego danych nie zmieniły się. Przypadki poprzednich defektów DEF-01..DEF-12
oraz DEF-GB10-13..14 pozostają zaliczone. Wyniki poprzedniej rundy są
udokumentowane w odpowiedzi na przegląd i historii Git.

## Odtworzenie testów

Uruchomić z katalogu GB-10_generator/kod:

```powershell
python generate_sales.py --preset sample --out out/sample
python verify_contract.py out/sample --raport out/raport_sample.md
python test_regression.py
python test_reproducibility.py --preset sample
python generate_sales.py --preset full --out out/full
python verify_contract.py out/full --full --raport out/raport_full.md
python verify_output.py out/full/model_wewnetrzny
```

## Ograniczenia i decyzja

Nie wykonywano integracyjnego importu do PostgreSQL (TC-28).
Nie uruchamiano GitHub Actions na lokalnych poprawkach; po dodaniu do PR
należy sprawdzić wyniki CI z przypiętymi w repo wersjami Python 3.13,
NumPy 2.5.3 i pandas 3.0.5. Lokalny test wykonano w środowisku podanym wyżej.
Manifest jest kontrolą spójności plików, nie mechanizmem podpisu cyfrowego:
skoordynowana modyfikacja danych i ich sum kontrolnych nie jest uwierzytelniana.

Rekomendacja QA: poprawki spełniają lokalny retest, a akceptacja merge
powinna nastąpić po zielonych wymaganych kontrolach CI na nowym commicie.
