# GB-15 — niezależny przegląd techniczny

**Status:** OCZEKUJE NA RETEST POPRAWKI I UZUPEŁNIENIE PRZEZ RECENZENTA
**Wersja oceniona przez QA 22.12.2026:** commit `ff8d4d0` (`ff8d4d09e1e5d0ca0e3df3cf6e1cdfda697625dc`)
**Bazowy commit kodu runnera/SQL:** `d92c652`
**Wynik QA dla tej wersji:** DO POPRAWY — 9 PASS, 3 FAIL, 3 BLOCKED, 1 N/A
**Data aktualizacji dokumentu:** 22.12.2026

> Ten dokument jest checklistą/protokołem dla recenzenta. Dołączony raport QA z 22.12.2026 jest dowodem przeprowadzonego przeglądu tej wersji, ale nie jest akceptacją poprawki SQL przygotowanej po QA. Po zastosowaniu patcha wpisz nowy hash commita, wykonaj retest na PostgreSQL i dopiero wtedy zmień wyniki. Nie wolno oznaczać patcha jako PASS przed jego wykonaniem.

## 1. Cel i zakres

Przedmiotem przeglądu jest prototyp GB-15 „Pierwsza sprzedaż w raporcie”: odtwarzalne obliczenie sprzedaży netto z danych sklepu zaimportowanych do PostgreSQL przez GB-14, uzgodnienie wyniku ze źródłem oraz sprawdzenie ograniczenia dostępu.

Zakres nie stanowi odbioru całego dashboardu R-05 ani wszystkich wymagań hurtowni. Prototyp odczytuje staging, tworzy wynik w tabeli tymczasowej i nie publikuje go do `mart`.

## 2. Materiały do przeglądu

| Materiał | Ścieżka w repozytorium |
|---|---|
| Przewodnik end-to-end | `docs/gb15/07_instrukcja_recenzenta_end_to_end.md` |
| Podsumowanie QA 22.12.2026 | `docs/gb15/08_raport_QA_2026-12-22.md` |
| Główny skrypt SQL prototypu | `etl/tests/GB15_sales_mart_prototype.sql` |
| Runner PowerShell | `etl/tests/run_gb15_demo.ps1` |
| Regresyjny test kwalifikacji statusu | `etl/tests/GB15_status_qualification_test.sql` |
| Raport odbiorowy | `docs/gb15/01_raport_odbiorowy_GB-15.md` |
| Raport testów i uzgodnienia | `docs/gb15/02_raport_testow_i_uzgodnienia.md` |
| Raport bezpieczeństwa i RLS | `docs/gb15/03_raport_bezpieczenstwa_RLS.md` |
| Macierz śledzenia | `docs/gb15/04_macierz_sledzenia.md` |
| Otwarta lista prac | `docs/gb15/05_otwarte_prace_przed_formalnym_zamknieciem.md` |
| Dowód wykonania SQL | `docs/evidence/execution_gb15_sql.md` |
| Miesięczne uzgodnienie | `docs/evidence/metrics_monthly.csv` |
| Pochodzenie próbki | `docs/evidence/provenance_sample.csv` |
| Macierz QA | `docs/evidence/test_matrix_qa_2026-12-22.csv` |

## 3. Wyniki bazowe przedstawione do potwierdzenia

### 3.1 Uzgodnienie sprzedaży

| Okres | Zamówienia | Pozycje | Sprzedaż netto (PLN) |
|---|---:|---:|---:|
| 2026-08 | 382 | 802 | 262 971,96 |
| 2026-09 | 387 | 832 | 300 147,80 |
| 2026-10 | 376 | 833 | 366 086,51 |
| 2026-11 | 528 | 1 165 | 438 965,39 |
| **Razem** | **1 673** | **3 632** | **1 368 171,66** |

Wynik niezależnego przeliczenia dla badanej populacji: różnica `0,00 PLN`, liczba zamówień z różnicą `0`. Nie oznacza to, że wszystkie reguły logiczne prototypu są poprawne — TC-10 wykazał sprzeczną sekwencję anulowanie przed późniejszą płatnością, której stary SQL nie obsługiwał.

### 3.2 Rzeczywista próbka źródłowa

| Zamówienie | Liczba pozycji | Wartość netto |
|---|---:|---:|
| `SKL-101379` | 2 | 57,80 PLN |
| `SKL-101455` | 2 | 122,17 PLN |
| **Razem** | **4** | **179,97 PLN** |

Poprawny SHA-256 manifestu dostawy 2026-11-30 (64 znaki):

`2f5e455f5e7bf93cca4048c579e70a512a06fcac06edf8f85cb55efb246856b3`

### 3.3 Reguły biznesowe

- Do sprzedaży wchodzą unikatowe zamówienia `sale` z co najmniej jedną potwierdzoną płatnością.
- Data sprzedaży to lokalna data pierwszej potwierdzonej płatności (`Europe/Warsaw`).
- Anulowanie przed pierwszą płatnością wyklucza sprzedaż; jeżeli po takim anulowaniu wystąpi płatność, przypadek powinien być wykluczony i jawnie pokazany jako wyjątek.
- Anulowanie po pierwszej płatności nie usuwa pierwotnej sprzedaży z okresu.
- Rabat koszykowy jest dzielony po rabatach produktowych i zaokrąglany do groszy metodą największych reszt.

## 4. Lista kontrolna recenzenta

Dla każdej pozycji zaznaczyć `PASS`, `FAIL`, `BLOCKED` albo `N/A` i dodać komentarz lub identyfikator zgłoszenia.

| Nr | Kontrola | Wynik recenzenta | Komentarz / dowód |
|---:|---|---|---|
| 1 | Skrypt SQL jest parametryzowany przez `run_ids` oraz `status_run_ids`, tworzy wyłącznie tabele tymczasowe i nie zapisuje do trwałych tabel projektu. |  |  |
| 2 | Zakres runów orders/lines/payments jest zgodny z metadanymi GB-14; zakres status history obejmuje również aktualizacje przyrostowe. |  |  |
| 3 | Runner odrzuca błędny format parametrów i SQL przerywa wykonanie dla pustego zakresu lub niekompletnej historii statusów. |  |  |
| 4 | Zamówienie anulowane przed późniejszą płatnością jest wykluczone z netto i pokazane w tabeli wyjątków. |  |  |
| 5 | Anulowanie po płatności pozostawia pierwotną sprzedaż; przypadek równego timestampu jest jawnie traktowany jako niejednoznaczny wyjątek. |  |  |
| 6 | Wyznaczanie pierwszej płatności i daty w `Europe/Warsaw` jest zgodne z definicją KPI. |  |  |
| 7 | Alokacja rabatu koszykowego metodą największych reszt jest poprawna i deterministyczna. |  |  |
| 8 | Uzgodnienie sum pozycji z `order_net_pln` nie wykazuje różnic dla badanej populacji. |  |  |
| 9 | Miesięczne wyniki i suma całkowita są zgodne z niezależnym przeliczeniem. |  |  |
| 10 | Próbka rzeczywista jest zgodna z CSV, 64-znakowym manifest SHA-256, hashami plików i numerami wierszy. |  |  |
| 11 | Test referencyjny 2/180 PLN jest jasno oddzielony od rzeczywistej próbki 179,97 PLN. |  |  |
| 12 | Kontrole RZ-01 i RZ-02 są udokumentowane osobno; opłacone pozycje RZ-02 pozostają w sprzedaży netto mimo braku kosztu. |  |  |
| 13 | Scenariusze wielopozycyjne, remisu reszt i exchange dają oczekiwane wyniki. |  |  |
| 14 | Rola raportowa nie ma dostępu do schematów `staging` i `core`. |  |  |
| 15 | RLS ogranicza kategorię na rzeczywistym koncie raportowym; sprawdzono konto z przypisaniem i bez przypisania. |  |  |
| 16 | Polityka `security_user_category.odczyt_wlasnych`, właściciele tabel, `BYPASSRLS` i pozostałe tabele faktów mają oceniony zakres dostępu. |  |  |
| 17 | Tymczasowa rola `gb15_rls_test` i jej przypisanie zostały usunięte. |  |  |
| 18 | Dowody nie ujawniają danych osobowych ani sekretów; zakres audytu PII jest jawnie opisany. |  |  |
| 19 | Ograniczenia prototypu i prace poza zakresem są opisane bez sugerowania ukończenia całego R-05. |  |  |
| 20 | Wersja jest zintegrowana z docelową gałęzią, istnieje dowód Sprint Review/PO i traceability do R-05/INC-01. |  |  |

## 5. Obowiązkowa uwaga dotycząca RLS

Dotychczasowy test autora wykonano na tymczasowej roli `gb15_rls_test`, która była członkiem `gb_category_manager` i miała przypisaną kategorię 21. W teście widoczne były wyłącznie dwa produkty i dwie pozycje sprzedaży kategorii 21.

Raport QA sklasyfikował niezależny test rzeczywistych kont BI jako BLOCKED. Recenzent powinien dodatkowo ocenić rzeczywistą konfigurację użytkowników BI i politykę `mart.security_user_category` o nazwie `odczyt_wlasnych`. Zbadana definicja tej polityki dopuszcza odczyt wszystkich przypisań dla użytkowników spoza `gb_category_manager` (`NOT pg_has_role(...)`). Należy potwierdzić, czy takie zachowanie jest zamierzone oraz sprawdzić konta bez przypisania, właścicieli tabel i role z `BYPASSRLS`.

## 6. Ograniczenia i granice odbioru

- Prototyp dotyczy danych sprzedażowych własnego sklepu i badanego zakresu run IDs.
- Prototyp SQL nie jest pełnym dashboardem R-05.
- R-05 wymaga m.in. porównania KPI rok do roku (YoY), porównania do planu sprzedaży i podziału na sklep własny oraz marketplace.
- Niezależny test PostgreSQL, test rzeczywistych kont BI, integracja do docelowej gałęzi, Sprint Review i akceptacja PO muszą być potwierdzone; nie wynikają automatycznie z testów autora.

## 7. Wynik niezależnego QA z 22.12.2026

Raport QA sklasyfikował: 9 PASS, 3 FAIL, 3 BLOCKED i 1 N/A. Najważniejsze ustalenia: DEF-GB15-01 (Minor, hash manifestu w dokumentacji), DEF-GB15-02 (Major, pominięta historia anulowań), DEF-GB15-04 (Minor, brak rozdzielnych dowodów RZ-01/RZ-02). DEF-GB15-03 wycofano i przekazano jako obserwację do GB-18/20.

Patch naprawczy dodaje filtr historii statusów, jawny wynik sprzecznych sekwencji, test regresyjny PostgreSQL i korekty dokumentacji. Patch nie został jeszcze uruchomiony na bazie referencyjnej; wyniki poniżej trzeba wypełnić po retestach.

## 8. Wynik niezależnego przeglądu / retestu

**Decyzja po QA 22.12.2026:** `DO POPRAWY / E2E BLOCKED`

**Recenzent:** ____________________________________
**Rola / zespół:** ____________________________________
**Data retestu:** ____________________________________
**Commit sprawdzony po poprawkach:** ____________________________________
**Log wykonania PostgreSQL:** ____________________________________

**Wynik końcowy po retestach:** `PASS` / `PASS WARUNKOWY` / `FAIL` / `BLOCKED`

**Uwagi / warunki / identyfikatory defektów:**

____________________________________________________________________

____________________________________________________________________

**Podpis / potwierdzenie recenzenta:** ____________________________________

## 9. Powiązanie z dalszym zatwierdzeniem

Po zakończeniu retestów należy dołączyć wynik do materiałów Sprint Review, zapisać feedback PO biznesowego i decyzję o akceptacji przyrostu GB-15. Odrębnie należy ocenić zakres pozostałych prac R-05 oraz przekazanie scenariuszy do regresji GB-20/23.
