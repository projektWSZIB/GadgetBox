# Dowód wykonania GB-15_sales_mart_prototype.sql

## 1. Historyczne wykonanie autora — 21.12.2026 (wersja sprzed QA)

**Baza:** `gadgetbox_gb14_test`
**Rola wykonująca:** `gb_transform`
**Parametry:** `run_ids=5,8`
**Plik:** `etl/tests/GB15_sales_mart_prototype.sql` w wersji przed poprawką kwalifikacji historii statusów.

Oryginalny prototyp został uruchomiony przez autora w `psql` po przełączeniu na `gb_transform`. Zwrócił 3 632 pozycji, a miesięczne i całkowite uzgodnienie dało różnicę 0,00 PLN. Lista zamówień z różnicami była pusta. Próbka `SKL-101379` i `SKL-101455` dała 4 pozycje, sumy nagłówków 57,80 PLN i 122,17 PLN.

| Okres | Zamówienia | Pozycje | Źródło PLN | Obliczenie PLN | Różnica PLN |
|---|---:|---:|---:|---:|---:|
| 2026-08 | 382 | 802 | 262 971,96 | 262 971,96 | 0,00 |
| 2026-09 | 387 | 832 | 300 147,80 | 300 147,80 | 0,00 |
| 2026-10 | 376 | 833 | 366 086,51 | 366 086,51 | 0,00 |
| 2026-11 | 528 | 1 165 | 438 965,39 | 438 965,39 | 0,00 |
| **Razem** | **1 673** | **3 632** | **1 368 171,66** | **1 368 171,66** | **0,00** |

**Ograniczenie tego dowodu:** QA 22.12.2026 wykryło, że ta wersja SQL nie czytała `staging.shop_order_status_history`. Dlatego log historyczny potwierdza uzgodnienie badanej populacji, ale nie potwierdza obsługi sprzecznej sekwencji „anulowanie przed późniejszą płatnością”. Nie może być użyty jako dowód wykonania patcha po QA.

## 2. Błąd dokumentacyjny poprawiony po QA

Poprawny SHA-256 manifestu dostawy 2026-11-30 ma 64 znaki i kończy się `b3`:

`2f5e455f5e7bf93cca4048c579e70a512a06fcac06edf8f85cb55efb246856b3`

W starszym materiale brakowało ostatniej cyfry `3`. Poprawiono wartość w `docs/evidence/provenance_sample.csv` i dokumentach GB-15. Hashe źródłowych plików CSV pozostały bez zmian.

## 3. Wymagane nowe wykonanie po poprawce QA

Po zastosowaniu patcha uruchom test regresyjny przez `psql` z katalogu głównego repozytorium:

```powershell
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" `
    -X -v ON_ERROR_STOP=1 `
    -d gadgetbox_gb14_test `
    -f .\etl\tests\GB15_status_qualification_test.sql
```

Dostosuj lokalizację `psql.exe` i nazwę bazy do swojego środowiska. Następnie uruchom właściwy prototyp:

```powershell
.\etl\tests\run_gb15_demo.ps1 `
    -Database gadgetbox_gb14_test `
    -RunIds "5,8" `
    -StatusRunIds "5,8,11" `
    -PsqlCommand "C:\Program Files\PostgreSQL\17\bin\psql.exe"
```

Zachowaj pełny log z obu wykonań. Oczekiwane kontrole:

- test statusów: wszystkie wiersze `PASS`, zakończenie kodem 0;
- runner: exit code 0;
- kontrola historii statusów: brak brakujących historii dla unikatowych opłaconych zamówień `sale`; nieopłacone `ERR-RZ01-001` i `ERR-RZ07-001` są wykluczane i nie wymagają historii statusów;
- `status_exceptions_count=0` dla rzeczywistej populacji referencyjnej (jeżeli nie ma nowych danych wejściowych);
- wynik miesięczny i całkowity uzgadnia się z nagłówkami; wynik nie jest pusty;
- lista zamówień z różnicą jest pusta;
- rzeczywista próbka nadal wynosi 179,97 PLN i zawiera 4 pozycje.

**Status na dzień przygotowania tego pliku:** nowy SQL i runner są przygotowane w patchu, ale nie zostały jeszcze uruchomione na `gadgetbox_gb14_test`. Powyższe rezultaty są oczekiwaniami do weryfikacji, a nie już uzyskanym dowodem.

Tabela tymczasowa znika po zamknięciu sesji `psql`. Skrypt nie wykonuje `INSERT`, `UPDATE` ani `DELETE` na trwałych tabelach projektu.


## 4. Pierwsze uruchomienie patcha po QA — wykryta nadmierna kontrola historii

Pierwsze wykonanie patcha po QA (22.12.2026) przerwało się kodem `3` w bloku `gb15_input_guard`: kontrola wymagała historii statusów dla każdego unikatowego nagłówka `sale`, niezależnie od tego, czy zamówienie miało potwierdzoną płatność.

Diagnostyczne zapytanie odczytowe wskazało dokładnie dwa rekordy bez historii statusów w żadnym sprawdzonym runie: `ERR-RZ01-001` i `ERR-RZ07-001`. Oba miały `first_confirmed_at IS NULL`, czyli nie miały potwierdzonej płatności. Zgodnie z definicją sprzedaży oba są wykluczane z netto na podstawie braku płatności i nie wymagają historii statusów. Nie jest to brak historii opłaconego zamówienia.

**Korekta po tym wykonaniu:** kontrola kompletności wymaga teraz historii wyłącznie dla unikatowych zamówień `sale` z co najmniej jedną potwierdzoną płatnością w `RunIds`. Brak historii dla opłaconego zamówienia nadal przerywa wykonanie; brak historii dla nieopłaconego zamówienia nie blokuje prototypu. Test regresyjny rozszerzono o pięć przypadków pokrycia historii, w tym `UNPAID_NO_HISTORY` i `PAID_NO_HISTORY`.

To jest korekta zakresu kontroli w patchu, a nie wynik końcowego retestu. Po zastosowaniu tej korekty należy ponownie wykonać test regresyjny i pełny runner na PostgreSQL. Do czasu uzyskania nowego logu nie wolno oznaczać DEF-GB15-02 jako zamkniętego.
