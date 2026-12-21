# Raport odbiorowy GB-15 — Pierwsza sprzedaż w raporcie

**Data sporządzenia:** 21.12.2026
**Baza testowa:** `gadgetbox_gb14_test`
**Wersja danych źródłowych:** GB-10 Generator 1.3.0
**Status dokumentu:** raport techniczny do przeglądu; nie jest podpisaną akceptacją PO.

## 1. Cel i zakres

Celem GB-15 jest przedstawienie pierwszego, odtwarzalnego prototypu sprzedaży netto opartego na rzeczywistych danych syntetycznych GB-10 zaimportowanych przez GB-14 do PostgreSQL. Zakres obejmuje:

- wykorzystanie rzeczywistych, załadowanych dostaw, a nie ręcznie wstawionych rekordów demonstracyjnych;
- wyznaczenie daty sprzedaży na podstawie pierwszej potwierdzonej płatności;
- uwzględnienie anulowania przed płatnością i po płatności;
- rozliczenie rabatu koszykowego na pozycje zamówienia;
- uzgodnienie liczby zamówień i wartości sprzedaży;
- sprawdzenie ograniczenia dostępu BI do warstw staging/core oraz filtrowania kategorii.

Prototyp jest zapytaniem/obliczeniem kontrolnym. Nie jest potwierdzeniem publikacji finalnego dashboardu ani kompletnego modelu semantycznego w mart.

## 2. Podsumowanie kryteriów akceptacji

| Kryterium | Wynik | Dowód / komentarz |
|---|---|---|
| AC1 — działający prototyp na rzeczywistej dostawie GB-10, z metadanymi umożliwiającymi odtworzenie | **PASS** | Dostawa 2026-11-30, `delivery_id=4`, shop `run_id=8`; zgodność SHA-256 manifestu i plików CSV; zgodność wybranych rekordów CSV z PostgreSQL. |
| AC2 — sprzedaż netto i liczba zamówień zgodne z niezależnym wyliczeniem; scenariusze 2/180 PLN, anulowanie i wiele pozycji | **PASS** | Uzgodnienie 1 368 171,66 PLN, różnica 0,00 PLN; wszystkie wykonane scenariusze kontrolne zakończone PASS. |
| AC3 — BI bez bezpośredniego dostępu do staging/core, brak PII w przekazanych dowodach i opis ograniczeń | **PASS z zakresem** | Rola testowa nie ma USAGE do staging/core ani SELECT do 84 tabel; RLS ogranicza kategorię do 21. Przekazane wycinki dowodów nie zawierają PII; nie wykonano pełnego skanu całego repozytorium. |

## 3. Wynik obliczenia prototypowego

Na podstawie załadowanych dostaw shop `run_id=5` i `run_id=8` prototyp zwrócił:

- liczba opłaconych zamówień sprzedażowych: **1 673**;
- liczba pozycji sprzedaży: **3 632**;
- pierwszy dzień sprzedaży: **2026-08-01**;
- ostatni dzień sprzedaży: **2026-11-30**;
- suma netto według źródła: **1 368 171,66 PLN**;
- suma netto z obliczenia: **1 368 171,66 PLN**;
- różnica uzgodnienia: **0,00 PLN**;
- zamówienia z różnicą: **0**.

Wyniki miesięczne znajdują się w `evidence/metrics_monthly.csv`.

## 4. Próbka rzeczywista i odtwarzalność

Wybrana para zamówień ma tę samą datę sprzedaży — 2026-11-17:

| Zamówienie | Liczba pozycji | Sprzedaż netto |
|---|---:|---:|
| `SKL-101379` | 2 | 57,80 PLN |
| `SKL-101455` | 2 | 122,17 PLN |
| **Razem** | **4** | **179,97 PLN** |

Dane pochodzą z dostawy GB-10 z dnia danych 2026-11-30, `delivery_id=4`, shop `run_id=8`. Manifest ma SHA-256 `2f5e455f5e7bf93cca4048c579e70a512a06fcac06edf8f85cb55efb246856b`. Sumy SHA-256 plików `orders.csv`, `order_lines.csv` i `payments.csv` były zgodne między katalogiem źródłowym a metadanymi importu. Wiersze źródłowe i hashe zebrano w `evidence/provenance_sample.csv`.

**179,97 PLN to rzeczywisty wynik wybranej pary zamówień.** Nie jest to test referencyjny 180,00 PLN. Test referencyjny został wykonany oddzielnie jako zapytanie CTE z wartościami kontrolnymi, bez INSERT do bazy.

## 5. Bezpieczeństwo i dostęp BI

Test roli `gb15_rls_test` zakończył się wynikiem:

- członkostwo w `gb_category_manager`: `true`;
- widoczne produkty: kategoria 21 — 2 produkty;
- widoczne pozycje sprzedaży: kategoria 21 — 2 pozycje;
- widoczne produkty z innych kategorii: 0;
- widoczne pozycje sprzedaży z innych kategorii: 0;
- dostęp do schematu `staging`: `USAGE=false`;
- dostęp do schematu `core`: `USAGE=false`;
- prawo `SELECT` do tabel `staging` i `core`: `false` dla wszystkich 84 sprawdzonych tabel.

Test potwierdza działanie RLS w `mart.dim_product` i `mart.fact_sales_line` oraz separację użytkownika raportowego od warstw staging/core. Weryfikacja wszystkich pozostałych tabel mart była oparta na przeglądzie konfiguracji polityk, a nie na odrębnym teście każdej tabeli.

## 6. Ograniczenia i ryzyka

1. Prototyp nie jest jeszcze pełnym dashboardem R-05. R-05 wymaga KPI sklepu z porównaniem YoY i do planu sprzedaży oraz rozdziałem na sklep własny i marketplace. Obecny wynik potwierdza bazę obliczenia sprzedaży, ale nie pokazuje jeszcze tych porównań i pełnego podziału kanałów.
2. Wcześniejszy plik `demo_gb15.sql` jest zapytaniem fixture na staging. Nie jest finalnym SQL pełnego prototypu na dostawach GB-10 ani raportem z mart.
3. Dokładny skrypt SQL prototypu znajduje się w `etl/tests/GB15_sales_mart_prototype.sql`, został wykonany z parametrem `run_ids=5,8` i zwrócił oczekiwane wyniki. Zapisano go w commicie `8f4b48d` (`GB-15 add sales prototype SQL`). Przenośny wrapper uruchomieniowy znajduje się w `etl/tests/run_gb15_demo.ps1`; jego wykonanie na innym stanowisku należy potwierdzić w tym środowisku.
4. Rola `gb15_rls_test` oraz przypisanie do kategorii 21 zostały usunięte w transakcji. Kontrolne zapytania do `pg_roles` i `mart.security_user_category` zwróciły po 0 wierszy.
5. Niezależny przegląd oraz zapis Sprint Review i akceptacji PO nie zostały jeszcze przedstawione.
6. Przekazane dowody nie zawierają danych osobowych, ale nie wykonano pełnego audytu wszystkich plików repozytorium pod kątem PII.

## 7. Decyzja odbiorowa

**Rekomendowany status: „techniczne AC1–AC3 potwierdzone; formalne zamknięcie DoD oczekuje”.**

Zapytanie jest zapisane w repozytorium (commit `8f4b48d`) i zostało pomyślnie wykonane; sprzątnięcie roli testowej również zakończono. Do formalnego zamknięcia pozostają: (a) niezależny przegląd, (b) udokumentowanie Sprint Review / decyzji PO oraz (c) potwierdzenie odtwarzalności na stanowisku recenzenta. Pełny dashboard R-05 pozostaje zakresem szerszym niż obecny prototyp GB-15.

| Rola | Osoba | Status | Data / podpis |
|---|---|---|---|
| Wykonawca | do uzupełnienia | raport przygotowany | — |
| Recenzent niezależny | do uzupełnienia | oczekuje | — |
| PO biznesowy | do uzupełnienia | akceptacja oczekuje | — |
