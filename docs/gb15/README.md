# GB-15 — pakiet odbiorowy

**Stan na:** 21.12.2026 — aktualizacja po wykonaniu SQL i sprzątnięciu RLS  
**Temat:** Pierwsza sprzedaż w raporcie  
**Środowisko testowe:** `gadgetbox_gb14_test`  
**Zakres danych:** dostawy GB-10 z 2026-10-31 i 2026-11-30; diagnostyka historii statusów z 2026-12-01.

## Zawartość

1. `01_raport_odbiorowy_GB-15.md` — podsumowanie kryteriów akceptacji i decyzja odbiorowa.
2. `02_raport_testow_i_uzgodnienia.md` — uzgodnienie sprzedaży, przypadki testowe i próbka rzeczywista.
3. `03_raport_bezpieczenstwa_RLS.md` — kontrola uprawnień BI, separacji staging/core i filtrowania kategorii.
4. `04_macierz_sledzenia.md` — powiązanie GB-15 z AC, DoD, R-05, INC-01 i wymaganiami niefunkcjonalnymi.
5. `05_otwarte_prace_przed_formalnym_zamknieciem.md` — zadania, których wykonania nie potwierdzają dotychczasowe dowody.
6. `evidence/provenance_sample.csv` — wiersze CSV i sumy kontrolne dla dwóch rzeczywistych zamówień.
7. `evidence/metrics_monthly.csv` — miesięczne wyniki prototypu.
8. `evidence/test_matrix.csv` — skrócona macierz scenariuszy.
9. `evidence/execution_gb15_sql.md` — zapis wykonania wersjonowanego SQL i wyników.
10. `sql/GB15_sales_mart_prototype.sql` — dokładny, wykonany skrypt prototypu sprzedaży netto z dostaw GB-10.

## Wniosek w skrócie

Kryteria demonstracyjne AC1–AC3 mają potwierdzenie w wykonanych testach. Wersjonowany SQL został zapisany w repozytorium i wykonany z wynikiem 1 673 zamówienia, 3 632 pozycje, 1 368 171,66 PLN netto oraz różnicą 0,00 PLN. Testowa rola RLS i przypisanie kategorii zostały usunięte, a kontrole końcowe zwróciły zero wierszy. Formalne zamknięcie GB-15 nadal wymaga potwierdzenia commitu SQL, niezależnego przeglądu i dowodu Sprint Review / akceptacji PO. Ten pakiet nie potwierdza ukończenia całego dashboardu R-05.

## Ważne rozróżnienie

`tests/demo_gb15.sql` przekazany wcześniej w materiałach jest zapytaniem demonstracyjnym dla fixture GB14-TEST-001/002 w staging. Sam plik opisuje tę demonstrację jako niebędącą docelowym raportem z mart. Nie należy przedstawiać go jako kompletnego, produkcyjnego zapytania prototypu opartego na pełnej dostawie GB-10.
