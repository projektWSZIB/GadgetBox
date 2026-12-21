# GB-15 — macierz śledzenia wymagań i dowodów

| Element | Wymaganie / oczekiwany rezultat | Dowód zebrany | Status |
|---|---|---|---|
| GB-15 AC1 | Prototyp oparty o rzeczywiście załadowaną dostawę GB-10; metadane pozwalają odtworzyć źródło | delivery 4 / run_id 8, manifest SHA-256, sumy plików, zgodność wierszy CSV i staging | PASS |
| GB-15 AC2 | Sprzedaż netto i liczba zamówień zgodne z niezależnym obliczeniem; 2/180 PLN, anulowania, wiele pozycji | różnica agregatu 0,00 PLN; REF-02-180; anulowania przed/po płatności; multi-line | PASS |
| GB-15 AC3 | BI nie ma bezpośredniego dostępu do staging/core; brak PII w dowodach; ograniczenia prototypu opisane | 0 USAGE i 0 SELECT do staging/core dla roli testowej; dowody testowe bez PII; ograniczenia opisane w tym pakiecie | PASS w zakresie przekazanych dowodów |
| DoD — query/report | Zapytanie lub raport i instrukcja uruchomienia | `etl/tests/GB15_sales_mart_prototype.sql` zapisany w repozytorium, instrukcja w nagłówku i wykonanie potwierdzone dla `run_ids=5,8` | PASS — wykonanie; commit Git do potwierdzenia |
| DoD — porównanie z plikami | Wynik porównany z oryginalnymi plikami źródłowymi | hashe plików zgodne; wiersze 179/255, 371/372/539/540, 199/269 zgodne | PASS |
| DoD — run_id | Zapis run_id użytych do odtworzenia | run_id 5 i 8; run_id 11 tylko diagnostycznie; run_id 1 wyłączony | PASS |
| DoD — niezależny przegląd | Przegląd przez osobę inną niż wykonawca | brak dowodu przeglądu dla GB-15 | OTWARTE |
| DoD — Sprint Review | Demonstracja, feedback i ślad w backlogu | brak protokołu / decyzji PO w zebranych materiałach | OTWARTE |
| DoD — traceability | Powiązanie z R-05, INC-01, AC i backlogiem | powiązanie wskazane w pakiecie; należy uzupełnić rzeczywiste linki/ID z narzędzia backlogowego i potwierdzić status INC-01 | CZĘŚCIOWE |
| R-05 | Dashboard zarządczy z YoY, planem oraz podziałem sklep własny / marketplace | prototyp dostarcza obliczenie sprzedaży dla shop; nie ma w tym pakiecie YoY, planu ani pełnego podziału kanałów | NIEZREALIZOWANE W PEŁNI PRZEZ GB-15 |
| R-13 | RLS: category manager widzi tylko swoje kategorie | faktyczny test kategorii 21 dla dim_product i fact_sales_line | PASS w zakresie przetestowanych tabel |
| NFR-02 | Uzgodnienie sprzedaży ze źródłem do 0,1% | różnica 0,00 PLN w prototypowym obliczeniu staging | CZĘŚCIOWE — uzgodnienie prototypu potwierdzone; brak porównania opublikowanego mart do źródła |
| NFR-04 | Kod SQL/ETL/modelu w Git z czytelną historią | SQL prototypu zapisany w lokalnym repozytorium pod `etl/tests/GB15_sales_mart_prototype.sql`; hash commitu nie został jeszcze przedstawiony | CZĘŚCIOWE |

## Uwaga dotycząca R-05

W wymaganiach projektu R-05 opisano dashboard zarządczy z KPI sklepu, porównaniem do roku poprzedniego (YoY) i planu sprzedaży oraz rozdzieleniem sklepu własnego i marketplace. Obecny GB-15 jest prototypem pierwszego obliczenia sprzedaży; nie należy oznaczać nim całego R-05 jako ukończonego.


| DoD — sprzątnięcie testu RLS | Brak tymczasowych kont i przypisań po teście | `DELETE 1`, `DROP ROLE`, `COMMIT`; kontrole roli i przypisania zwróciły po 0 wierszy | PASS |
