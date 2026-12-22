# Raport odbiorowy GB-15 — Pierwsza sprzedaż w raporcie

**Data aktualizacji:** 22.12.2026
**Baza referencyjna autora:** `gadgetbox_gb14_test`
**Wersja danych źródłowych:** GB-10 Generator 1.3.0
**Wersja oceniona przez QA:** `ff8d4d09e1e5d0ca0e3df3cf6e1cdfda697625dc`
**Status:** DO POPRAWY — pełne E2E i formalne DoD niepotwierdzone.

> Ten raport jest dokumentem technicznym. Nie stanowi podpisanej akceptacji PO ani potwierdzenia zamknięcia GB-15. Wyniki bazowe z 21.12.2026 należy odróżniać od niezależnego raportu QA z 22.12.2026.

## 1. Cel i zakres

Celem GB-15 jest przedstawienie odtwarzalnego prototypu sprzedaży netto opartego na syntetycznych danych GB-10 zaimportowanych przez GB-14 do PostgreSQL. Zakres prototypu obejmuje:

- wykorzystanie rzeczywiście zaimportowanych dostaw, a nie ręcznie wstawionych rekordów demonstracyjnych;
- wyznaczenie daty sprzedaży na podstawie pierwszej potwierdzonej płatności;
- kwalifikację anulowań względem czasu pierwszej płatności;
- rozliczenie rabatu koszykowego na pozycje zamówienia;
- uzgodnienie liczby zamówień i wartości sprzedaży;
- kontrolę dostępu BI do warstw `staging`/`core` i zachowania RLS w badanym zakresie.

Prototyp jest zapytaniem kontrolnym na warstwie `staging`. Nie publikuje wyniku do trwałej tabeli `mart`, nie tworzy modelu semantycznego ani dashboardu. Nie jest pełną realizacją R-05.

## 2. Podsumowanie kryteriów akceptacji po QA 22.12.2026

| Kryterium | Ocena po QA | Uzasadnienie |
|---|---|---|
| AC1 — prototyp na rzeczywistej dostawie GB-10 i odtwarzalne metadane | **NIEPOTWIERDZONE W CAŁOŚCI** | Źródłowe pliki CSV i metadane GB-14 zweryfikowano. DEF-GB15-01: manifest SHA-256 w `provenance_sample.csv` i raportach 01/02 miał 63 znaki; poprawny hash zawiera końcową cyfrę `3`. TC-14 — niezależne uruchomienie PostgreSQL — BLOCKED z powodu braku dostępu QA do instancji. |
| AC2 — zgodność netto/liczby zamówień i scenariusze 2/180 PLN, anulowanie, wiele pozycji | **FAIL** | Agregat i próbka rzeczywista są zgodne, a test 2/180 PLN przechodzi. DEF-GB15-02 (Major): główny SQL nie czyta historii statusów i zalicza zamówienie anulowane przed późniejszą płatnością. TC-12 to dodatkowo niezgodność dokumentacji kontroli RZ-01/RZ-02 (Minor). |
| AC3 — separacja BI, brak PII w dowodach i opis ograniczeń | **BLOCKED / CZĘŚCIOWO POTWIERDZONE** | Autor udokumentował brak `USAGE` do `staging`/`core` i brak `SELECT` do 84 tabel dla roli testowej oraz test RLS kategorii 21. QA nie miało dostępu do rzeczywistych kont BI i nie wykonało niezależnego testu RLS tych kont. Wycinki dowodów nie zawierają PII; pełnego skanu repozytorium nie wykonano. |
| DoD — SQL, instrukcja, źródła, `run_id`, niezależny przegląd, Sprint Review, traceability i regresja | **NIESPEŁNIONE** | Wykonanie autora jest udokumentowane, ale niezależne uruchomienie PostgreSQL i test rzeczywistych kont BI są BLOCKED. Brak dowodu Sprint Review/akceptacji PO. Wersja oceniona przez QA nie jest zintegrowana z `main`; w raporcie wskazano otwarty PR #9. |

## 3. Wynik bazowego obliczenia autora (przed poprawką QA)

Na podstawie dostaw shop `run_id=5` i `run_id=8` oryginalny prototyp zwrócił:

- opłacone zamówienia sprzedażowe: **1 673**;
- pozycje sprzedaży: **3 632**;
- pierwszy dzień sprzedaży: **2026-08-01**;
- ostatni dzień sprzedaży: **2026-11-30**;
- suma netto według nagłówków źródłowych: **1 368 171,66 PLN**;
- suma netto z obliczenia pozycji: **1 368 171,66 PLN**;
- różnica: **0,00 PLN**;
- zamówienia z różnicą: **0**.

Niezależne przeliczenie QA potwierdziło te wartości dla badanej populacji. Nie wykazano błędnej wartości sprzedaży w rzeczywistym zbiorze. DEF-GB15-02 dotyczy sprzecznej sekwencji zdarzeń odtworzonej na danych kontrolnych, której nie znaleziono w badanych dostawach.

Wyniki miesięczne pozostają w `docs/evidence/metrics_monthly.csv`.

## 4. Próbka rzeczywista i odtwarzalność

Dwa zamówienia z datą pierwszej potwierdzonej płatności 2026-11-17:

| Zamówienie | Liczba pozycji | Sprzedaż netto |
|---|---:|---:|
| `SKL-101379` | 2 | 57,80 PLN |
| `SKL-101455` | 2 | 122,17 PLN |
| **Razem** | **4** | **179,97 PLN** |

Dane pochodzą z dostawy GB-10 z dnia danych 2026-11-30, `delivery_id=4`, shop `run_id=8`. Poprawny SHA-256 manifestu (64 znaki):

`2f5e455f5e7bf93cca4048c579e70a512a06fcac06edf8f85cb55efb246856b3`

Sumy SHA-256 plików `orders.csv`, `order_lines.csv` i `payments.csv` były zgodne między katalogiem źródłowym a metadanymi importu. Wiersze źródłowe i hashe znajdują się w `docs/evidence/provenance_sample.csv`.

**179,97 PLN jest rzeczywistą próbką.** Nie jest to test referencyjny 180,00 PLN. `REF-02-180` wykonano oddzielnie na wartościach kontrolnych, bez INSERT do staging/core/mart.

## 5. Bezpieczeństwo i dostęp BI — stan dowodu autora

Test tymczasowej roli `gb15_rls_test` wykonany przez autora dał:

- członkostwo w `gb_category_manager`: `true`;
- widoczne produkty kategorii 21: 2;
- widoczne pozycje sprzedaży kategorii 21: 2;
- produkty i pozycje innych kategorii widoczne dla roli: 0;
- `USAGE` do `staging` i `core`: `false`;
- `SELECT` do wszystkich 84 sprawdzonych tabel `staging`/`core`: `false`.

Tymczasową rolę i przypisanie usunięto; kontrole końcowe zwróciły po 0 wierszy. Jest to dowód autora, nie niezależny test rzeczywistych kont BI. QA zaklasyfikowało TC-15 jako BLOCKED.

Dodatkowego rozstrzygnięcia wymaga polityka `mart.security_user_category.odczyt_wlasnych`, która pozwala rolom spoza `gb_category_manager` czytać wszystkie przypisania user–category. Należy potwierdzić, czy ujawnienie tej mapy jest zamierzone oraz sprawdzić rzeczywiste role, brak przypisania i role z `BYPASSRLS`/właściciela.

## 6. Wynik niezależnego QA z 22.12.2026

Raport QA: **„Test Demo sprzedaży end-to-end”**, 20 stron, wykonanie 22.12.2026. Pełne podsumowanie i rejestr ustaleń zapisano w `docs/gb15/08_raport_QA_2026-12-22.md`.

| Wynik | Liczba przypadków |
|---|---:|
| PASS | 9 |
| FAIL | 3 |
| BLOCKED | 3 |
| N/A | 1 |
| **Razem** | **16** |

Główne ustalenia:

1. **DEF-GB15-01 / Minor — manifest SHA-256.** W dokumentacji/provenance brakowało ostatniej cyfry `3`. Błąd dokumentacyjny, bez wpływu na wartości KPI. W tym patchu poprawiono hash w dokumentach i CSV.
2. **DEF-GB15-02 / Major — sekwencja anulowanie/płatność.** SQL łączył nagłówki z pierwszymi płatnościami, ale nie czytał `shop_order_status_history`. Na kontrolnym przypadku anulowanie przed późniejszą płatnością nadal dawało 1 zamówienie / 80 PLN. W tym patchu dodano warunek statusowy i jawny wynik wyjątku. Poprawka wymaga retestu na PostgreSQL.
3. **DEF-GB15-03 — wycofany; OBS-GB15-03.** Deduplikacja nagłówków i pełna diagnostyka brakujących pozycji należą do przyszłej transformacji GB-18/20. Nie rozszerzać przez to zakresu GB-15.
4. **DEF-GB15-04 / Minor — dokumentacja RZ-01/RZ-02.** Trzeba jawnie rozdzielić nieznaną ofertę bez płatności od rozpoznanego SKU z pięcioma opłaconymi pozycjami, ale bez przyjęć/kosztu. Koszt nie jest częścią KPI sprzedaży netto.
5. **TC-14 / BLOCKED.** QA nie miało dostępu do bazy referencyjnej i klienta PostgreSQL, więc nie wykonało niezależnego uruchomienia oryginalnego SQL. Log autora nie zastępuje niezależnego uruchomienia.
6. **TC-15 / BLOCKED.** Brak niezależnego testu RLS i separacji na rzeczywistych kontach raportowych.
7. **TC-16 / BLOCKED.** Brak potwierdzonej integracji do `main`, Sprint Review i decyzji PO. Raport QA wskazuje, że sprawdzana gałąź autora nie była zintegrowana z `main`, a PR #9 pozostawał otwarty.

W pierwotnym przeglądzie testowym SQL CTE uruchamiano na izolowanych danych w SQLite z dostosowaniem składni. Tester wyraźnie zaznaczył, że to test logiki, a nie uruchomienie oryginalnego SQL na PostgreSQL.

## 7. Ograniczenia i ryzyka

1. Prototyp nie jest pełnym dashboardem R-05: brak kanału marketplace, porównania YoY i planu sprzedaży.
2. SQL tworzy tabelę tymczasową w sesji PostgreSQL; nie publikuje do `mart.fact_sales_line`.
3. Wynik bazowy `1 368 171,66 PLN` z 21.12.2026 nie jest automatycznie dowodem po poprawce statusowej. Nową wersję trzeba ponownie uruchomić i porównać.
4. Test RLS autora dotyczył tymczasowej roli i dwóch tabel faktów/dimensions. Nie zastępuje testu rzeczywistych kont BI.
5. Wycinki dowodów nie ujawniają PII, ale pełnego skanu repozytorium i eksportów nie wykonano.

## 8. Decyzja odbiorowa

**Status: DO POPRAWY — pełne E2E BLOCKED; nie zamykać GB-15.**

Patch QA przygotowuje: warunek historii statusów, jawny raport sprzecznych sekwencji, kontrolę pustego zakresu, test regresyjny PostgreSQL i poprawioną dokumentację. **Nie ma jeszcze dowodu, że ta poprawka została uruchomiona na `gadgetbox_gb14_test` ani zaakceptowana przez QA.** Do formalnego zamknięcia pozostają: retest na PostgreSQL, niezależna weryfikacja rzeczywistych ról BI/RLS, integracja do docelowej gałęzi, Sprint Review, akceptacja PO oraz powiązania R-05/INC-01 i przekazanie testów regresyjnych do GB-20/23.

| Rola | Osoba | Status | Data / podpis |
|---|---|---|---|
| Wykonawca | do uzupełnienia | raport aktualizowany po QA | — |
| Recenzent / QA | do uzupełnienia | raport QA 22.12.2026 przekazany; retest poprawki oczekuje | — |
| PO biznesowy | do uzupełnienia | akceptacja oczekuje | — |
