# GB-15 — macierz śledzenia wymagań i dowodów

| Element | Wymaganie / oczekiwany rezultat | Dowód zebrany | Status po QA 22.12.2026 |
|---|---|---|---|
| GB-15 AC1 | Prototyp oparty o rzeczywiście załadowaną dostawę GB-10; metadane pozwalają odtworzyć źródło | `delivery_id=4` / shop `run_id=8`, źródłowe pliki CSV i ich SHA-256 zgodne; w dokumentacji manifest miał 63 znaki (brak końcowej cyfry `3`), poprawiono w patchu | **NIEPOTWIERDZONE W CAŁOŚCI** — TC-02 FAIL / Minor; TC-14 BLOCKED |
| GB-15 AC2 | Sprzedaż netto i liczba zamówień zgodne z niezależnym obliczeniem; 2/180 PLN, anulowania, wiele pozycji | Agregat 1 673 / 3 632 / 1 368 171,66 PLN, delta 0,00 PLN; REF-02-180 PASS; TC-10 ujawnił pominięcie historii statusów przez stary SQL | **FAIL** — DEF-GB15-02 / Major; TC-12 dokumentacja RZ-01/RZ-02 FAIL / Minor |
| GB-15 AC3 | BI bez bezpośredniego dostępu do staging/core; brak PII w dowodach; jawne ograniczenia | Raport autora: `USAGE=false` i `SELECT=false` dla 84 tabel; test RLS kategorii 21 dla roli tymczasowej; QA nie sprawdziło rzeczywistych kont BI | **BLOCKED / CZĘŚCIOWO POTWIERDZONE** — TC-15 BLOCKED |
| DoD — query/report | Zapytanie i instrukcja uruchomienia | SQL w Git, runner PowerShell i przewodnik recenzenta; poprawka statusowa przygotowana, brak jej retestu PostgreSQL | **CZĘŚCIOWE** |
| DoD — porównanie z plikami | Wynik porównany z oryginalnymi plikami źródłowymi | 8/8 wierszy CSV i hashe plików zgodne; hash manifestu w dokumentacji poprawiony na 64 znaki | **PASS po poprawce dokumentacji; retest odtwarzalności do potwierdzenia** |
| DoD — run_id | Zapis run_id użytych do odtworzenia | Orders/lines/payments: 5,8; status history: 5,8,11; run_id 11 zawiera wyłącznie aktualizacje statusów; run_id 1 nieużywany | **PASS dla referencyjnej bazy** |
| DoD — niezależny przegląd | Przegląd przez osobę inną niż wykonawca | Raport QA 22.12.2026 dostarczony; wskazał 3 FAIL, 3 BLOCKED, 1 N/A; poprawka wymaga retestu | **W TOKU / DO RETESTU** |
| DoD — niezależne PostgreSQL | Odtworzenie kodu przez recenzenta na PostgreSQL | Tester nie miał dostępu do bazy referencyjnej ani psql; wykonanie autora nie zastępuje niezależnego wykonania | **BLOCKED — TC-14** |
| DoD — Sprint Review / PO | Demonstracja, feedback i decyzja biznesowa | QA nie otrzymało protokołu Sprint Review ani decyzji PO | **BLOCKED — TC-16** |
| DoD — traceability | Powiązanie z R-05, INC-01, AC i backlogiem | Wymagania wskazane; brak potwierdzonej integracji w `main`, PR #9 wskazany jako otwarty, brak potwierdzenia statusu INC-01 | **CZĘŚCIOWE / BLOCKED — TC-16** |
| R-05 | Dashboard zarządczy z YoY, planem oraz podziałem sklep własny / marketplace | Prototyp obejmuje obliczenie sprzedaży dla shop; brak YoY, planu i marketplace | **NIEZREALIZOWANE W PEŁNI PRZEZ GB-15** |
| R-13 | RLS: category manager widzi tylko swoje kategorie | Test autora dla kategorii 21: 2 produkty i 2 pozycje, brak innych kategorii; test rzeczywistych kont BI nie został wykonany przez QA | **PASS w zakresie testu autora; niezależna weryfikacja BLOCKED** |
| NFR-02 | Uzgodnienie sprzedaży ze źródłem do 0,1% | Różnica 0,00 PLN w prototypowym obliczeniu staging dla badanej populacji | **CZĘŚCIOWE** — nie jest to porównanie opublikowanego mart do źródła, a TC-10 wymaga poprawki |
| NFR-04 | Kod SQL/ETL/modelu w Git z czytelną historią | Commit bazowy `d92c652`, poprawka dokumentacyjna `ff8d4d0`; tester wskazał, że ta wersja nie była w `main` i PR #9 pozostawał otwarty | **CZĘŚCIOWE / INTEGRACJA OTWARTA** |
| DoD — test regresyjny statusu | Anulowanie przed/później i po płatności ma zgodne decyzje | Tester wykazał TC-10 FAIL w starym SQL; patch dodaje test `GB15_status_qualification_test.sql` i kontrolę status history | **OCZEKUJE NA RETEST POSTGRESQL** |
| DoD — sprzątnięcie testu RLS | Brak tymczasowych kont i przypisań po teście | `DELETE 1`, `DROP ROLE`, `COMMIT`; kontrole roli i przypisania zwróciły po 0 wierszy | **PASS — dowód autora** |

## Uwaga dotycząca R-05

W wymaganiach R-05 opisano dashboard zarządczy z KPI sklepu, porównaniem YoY i planu sprzedaży oraz rozdzieleniem sklepu własnego i marketplace. Obecny GB-15 jest prototypem pierwszego obliczenia sprzedaży netto w kanale shop; nie należy oznaczać całego R-05 jako ukończonego.

## Uwaga dotycząca QA

Raport QA z 22.12.2026 sklasyfikował 16 testów: 9 PASS, 3 FAIL, 3 BLOCKED i 1 N/A. Pełny rejestr znajduje się w `docs/gb15/08_raport_QA_2026-12-22.md` oraz `docs/evidence/test_matrix_qa_2026-12-22.csv`. Patch poprawiający TC-10 i dokumentację nie jest dowodem retestu — po jego zastosowaniu należy zaktualizować statusy dopiero na podstawie nowego wykonania.
