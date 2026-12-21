# GB-15 — otwarte prace przed formalnym zamknięciem

## Działania pozostałe

1. **Commit SQL w Git:** plik `etl/tests/GB15_sales_mart_prototype.sql` został zapisany w repozytorium i pomyślnie wykonany dla `run_ids=5,8`. Należy potwierdzić commit i dopisać hash commitu do protokołu odbioru.
2. **Niezależny przegląd:** poprosić recenzenta o przegląd SQL, semantyki KPI, uzgodnienia i bezpieczeństwa; dopisać wynik, osobę i datę.
3. **Sprint Review / PO:** przeprowadzić demonstrację, zapisać feedback i decyzję biznesową, powiązać dowód z kartą GB-15 w backlogu.
4. **Traceability:** dodać rzeczywiste odnośniki do R-05 i INC-01 z narzędzia backlogowego oraz potwierdzić status zależności INC-01.
5. **R-05:** osobno zaplanować brakujące porównania YoY, porównanie do planu sprzedaży oraz podział na sklep własny i marketplace. Obecny prototyp GB-15 nie jest pełnym dashboardem R-05.
6. **Audyt PII:** przed publikacją pakietu przejrzeć cały katalog dowodów i eksportów; w udostępnianych dowodach nie umieszczać nazwisk, maili, telefonów, adresów ani innych identyfikatorów klientów. W tym pakiecie użyto wyłącznie danych testowych/syntetycznych i technicznych identyfikatorów zamówień/ofert; pełnego skanu całego repozytorium nie wykonano.

## Działania zakończone

- **SQL prototypu:** zapisany jako `etl/tests/GB15_sales_mart_prototype.sql`, wykonany jako `gb_transform` z `run_ids=5,8`. Wynik: 1 673 zamówienia, 3 632 pozycje, 1 368 171,66 PLN netto, różnica 0,00 PLN i 0 zamówień z rozbieżnością.
- **RLS:** test roli `gb15_rls_test` zakończony PASS dla `mart.dim_product` i `mart.fact_sales_line`; kategoria 21 — 2 produkty i 2 pozycje sprzedaży; dane innych kategorii niewidoczne.
- **Separacja staging/core:** `USAGE=false` i `SELECT=false` dla wszystkich 84 sprawdzonych tabel schematów staging/core.
- **Sprzątnięcie roli:** usunięto przypisanie kategorii 21 i rolę `gb15_rls_test`; obie kontrole końcowe zwróciły 0 wierszy.

## Warunek formalnego zamknięcia

GB-15 może otrzymać status „zatwierdzony” po potwierdzeniu commitu SQL, niezależnym przeglądzie i udokumentowaniu Sprint Review / akceptacji PO. Do tego czasu właściwy status to: **techniczne AC1–AC3 potwierdzone; formalne DoD oczekuje**.
