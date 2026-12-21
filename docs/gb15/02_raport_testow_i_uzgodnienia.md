# GB-15 — raport testów i uzgodnienia

**Data:** 21.12.2026
**Środowisko:** `gadgetbox_gb14_test`
**Źródła shop:** `run_id=5` i `run_id=8`
**Diagnostyka historii statusów:** `run_id=5`, `8`, `11`.

## 1. Uzgodnienie agregatu

| Miara | Wynik |
|---|---:|
| Opłacone zamówienia sprzedażowe | 1 673 |
| Pozycje sprzedaży | 3 632 |
| Okres | 2026-08-01 – 2026-11-30 |
| Suma netto ze źródła | 1 368 171,66 PLN |
| Suma netto z obliczenia | 1 368 171,66 PLN |
| Różnica | 0,00 PLN |
| Zamówienia z różnicą | 0 |

Wartość netto pozycji uwzględnia rabat produktowy oraz proporcjonalną alokację rabatu koszykowego. Kwoty pozycji są zaokrąglane do groszy metodą największych reszt, a suma alokacji na zamówieniu jest uzgadniana z kwotą rabatu koszykowego.

## 2. Wyniki miesięczne

| Miesiąc | Zamówienia | Sprzedaż netto | AOV |
|---|---:|---:|---:|
| 2026-08 | 382 | 262 971,96 PLN | 688,41 PLN |
| 2026-09 | 387 | 300 147,80 PLN | 775,58 PLN |
| 2026-10 | 376 | 366 086,51 PLN | 973,63 PLN |
| 2026-11 | 528 | 438 965,39 PLN | 831,37 PLN |
| **Razem** | **1 673** | **1 368 171,66 PLN** | **818,18 PLN** |

## 3. Scenariusze kontrolne

| ID / przypadek | Oczekiwany wynik | Wynik zaobserwowany | Status |
|---|---|---|---|
| `REF-02-180` — 2 zamówienia, pozycje 40+60 PLN oraz 80 PLN | 2 zamówienia; 3 pozycje; 180,00 PLN; jeden dzień sprzedaży | 2; 3; 180,00 PLN; 1 dzień; wartości zamówień prawidłowe | PASS |
| Rzeczywista para z 2026-11-17 | Suma zgodna z rekordami źródłowymi | 57,80 + 122,17 = 179,97 PLN | PASS |
| Anulowanie przed płatnością — `SKL-100023` | Zamówienie wyłączone ze sprzedaży | Brak potwierdzonej płatności; anulowanie; wykluczenie | PASS |
| Anulowanie po płatności — `SKL-100010` | Sprzedaż pozostaje w pierwotnym okresie | Płatność 2026-08-01; anulowanie później; sprzedaż pozostaje z datą 2026-08-01 | PASS |
| Wielopozycyjne — `SKL-000123` | Wartość pozycji po rabacie ma uzgodnić się z nagłówkiem | 2 pozycje po 90,00 PLN; suma 180,00 PLN zgodna z nagłówkiem | PASS |

## 4. Szczegóły rzeczywistej pary zamówień

### `SKL-101379` — 57,80 PLN

| Pozycja | Oferta | Wartość przed rabatem koszykowym po rabacie produktowym | Alokacja koszykowa | Netto pozycji |
|---|---|---:|---:|---:|
| 1 | GB000061 | 35,77 PLN | 3,58 PLN | 32,19 PLN |
| 2 | GB000327 | 28,45 PLN | 2,84 PLN | 25,61 PLN |
| **Suma** |  | **64,22 PLN** | **6,42 PLN** | **57,80 PLN** |

### `SKL-101455` — 122,17 PLN

| Pozycja | Oferta | Wartość przed rabatem koszykowym po rabacie produktowym | Alokacja koszykowa | Netto pozycji |
|---|---|---:|---:|---:|
| 1 | GB000300 | 60,15 PLN | 6,02 PLN | 54,13 PLN |
| 2 | GB000285 | 75,60 PLN | 7,56 PLN | 68,04 PLN |
| **Suma** |  | **135,75 PLN** | **13,58 PLN** | **122,17 PLN** |

Oba zamówienia mają datę pierwszej potwierdzonej płatności 2026-11-17 i są wielopozycyjne. Wartości alokacji odpowiadają wynikowi algorytmu największych reszt.

## 5. Pochodzenie danych i run_id

| Data dostawy | delivery_id | shop run_id | Zakres użycia |
|---|---:|---:|---|
| 2026-10-31 | 3 | 5 | Zamówienia, pozycje i płatności w agregacie prototypu |
| 2026-11-30 | 4 | 8 | Zamówienia, pozycje i płatności; próbka rzeczywista opisana powyżej |
| 2026-12-01 | 5 | 11 | Wyłącznie aktualizacje historii statusów; diagnostyka, nie źródło nowych zamówień/pozycji/płatności |

Dla dostawy 2026-12-01 metadane importu wskazały `completeness_requires_review=true` w związku z plikami o powtarzających się hashach. Dlatego `run_id=11` nie został użyty jako źródło nowych zamówień, pozycji ani płatności. `run_id=1` nie był wykorzystywany.

## 6. Pochodzenie plików wybranej pary

`evidence/provenance_sample.csv` zawiera identyfikatory wierszy CSV i SHA-256:

- `shop/orders.csv`: wiersze 179 i 255;
- `shop/order_lines.csv`: wiersze 371, 372, 539 i 540;
- `shop/payments.csv`: wiersze 199 i 269.

Manifest dostawy 2026-11-30: `2f5e455f5e7bf93cca4048c579e70a512a06fcac06edf8f85cb55efb246856b`.

SHA-256 plików:

- `orders.csv`: `70922b0928fb81bd6a7ca94f35bfee8bf3bfb28911c50e314e3c7db43b12e19d`;
- `order_lines.csv`: `a14c14cb5586d78f567057d95f824426d743f6710593a0f8e67f8f569302b2f7`;
- `payments.csv`: `db9b608981ac8be46e53aa3716f3a0dd65c68b642d59268cebd5b0ef01dac6b8`.

Wyniki PowerShell `Import-Csv` dla powyższych wierszy odpowiadały wartościom przechowanym w staging.

## 7. Ograniczenia interpretacyjne

- Test referencyjny 180,00 PLN jest osobnym zestawem wartości kontrolnych, nie ręcznie wstawionymi rekordami staging/core/mart.
- Rzeczywista para zamówień daje 179,97 PLN; tej różnicy 0,03 PLN nie wolno „korygować” do testu referencyjnego.
- Przedstawione agregaty pochodzą z zapytania prototypowego na staging. Nie stanowią dowodu publikacji finalnego faktu sprzedaży w mart.
- `demo_gb15.sql` z materiałów GB-14/GB-15 dotyczy fixture 2026-10-15 na staging i nie zastępuje pełnego zapytania użytego do tej analizy.


## 8. Wykonanie wersjonowanego SQL prototypu

Skrypt `etl/tests/GB15_sales_mart_prototype.sql` został uruchomiony w `psql` na bazie `gadgetbox_gb14_test` jako `gb_transform` z parametrem `run_ids=5,8`. Wykonanie zakończyło się bez błędu. Lokalna ścieżka komputera autora nie jest utrwalana; skrypt wskazujemy ścieżką względną od katalogu głównego repozytorium.

Polecenia użyte w sesji autora (z katalogu głównego repozytorium):

```sql
SET ROLE gb_transform;
\set run_ids 5,8
\i 'etl/tests/GB15_sales_mart_prototype.sql'
RESET ROLE;
```

Do odtwarzania na innych stanowiskach dodano wrapper `etl/tests/run_gb15_demo.ps1`. Wrapper rozwiązuje położenie pliku SQL na podstawie ścieżki samego skryptu, przełącza rolę na `gb_transform`, przekazuje `run_ids` do `psql` i korzysta z lokalnej konfiguracji połączenia PostgreSQL. Wersja wrappera została przygotowana jako wspólny sposób uruchomienia; każde nowe środowisko powinno wykonać własną próbę kontrolną.

Wynik wykonania: utworzenie tabeli tymczasowej z 3 632 wierszami; uzgodnienie miesięczne i całkowite zgodne z poprzednim obliczeniem; lista zamówień wymagających wyjaśnienia pusta; cztery pozycje rzeczywistej próbki `SKL-101379` i `SKL-101455` zgodne z niezależnym odczytem CSV i wyliczeniem alokacji.

| Okres | Zamówienia | Pozycje | Netto źródłowe | Netto obliczone | Różnica |
|---|---:|---:|---:|---:|---:|
| 2026-08 | 382 | 802 | 262 971,96 | 262 971,96 | 0,00 |
| 2026-09 | 387 | 832 | 300 147,80 | 300 147,80 | 0,00 |
| 2026-10 | 376 | 833 | 366 086,51 | 366 086,51 | 0,00 |
| 2026-11 | 528 | 1 165 | 438 965,39 | 438 965,39 | 0,00 |
| **Razem** | **1 673** | **3 632** | **1 368 171,66** | **1 368 171,66** | **0,00** |

Przy pierwszym uruchomieniu `DROP TABLE IF EXISTS pg_temp...` wypisało `NOTICE: schema "pg_temp" does not exist, skipping`; skrypt kontynuował i zakończył się prawidłowo. Jest to informacja o braku wcześniejszej tabeli tymczasowej, a nie błąd wykonania. Szczegóły zapisano w `docs/evidence/execution_gb15_sql.md`.
