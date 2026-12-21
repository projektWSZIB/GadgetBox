# Dowód wykonania GB-15_sales_mart_prototype.sql

**Data:** 21.12.2026  
**Baza:** `gadgetbox_gb14_test`  
**Rola wykonująca:** `gb_transform`  
**Parametr:** `run_ids=5,8`  
**Plik w repozytorium:** `etl/tests/GB15_sales_mart_prototype.sql`

## Polecenia wykonane w psql

```sql
SET ROLE gb_transform;
\set run_ids 5,8
\i 'C:/Users/mikil/GadgetBox/etl/tests/GB15_sales_mart_prototype.sql'
RESET ROLE;
```

## Rezultat

- `CREATE TEMP TABLE` / `SELECT 3632`: utworzono tymczasowy wynik obejmujący 3 632 pozycje.
- Uzgodnienie miesięczne i całkowite zakończyło się różnicą 0,00 PLN.
- Lista zamówień z rozbieżnością: 0 wierszy.
- Próbka `SKL-101379` i `SKL-101455`: 4 pozycje, sumy nagłówków 57,80 PLN i 122,17 PLN; alokacje rabatu zgodne z odczytem CSV.

| Okres | Zamówienia | Pozycje | Źródło PLN | Obliczenie PLN | Różnica PLN |
|---|---:|---:|---:|---:|---:|
| 2026-08 | 382 | 802 | 262 971,96 | 262 971,96 | 0,00 |
| 2026-09 | 387 | 832 | 300 147,80 | 300 147,80 | 0,00 |
| 2026-10 | 376 | 833 | 366 086,51 | 366 086,51 | 0,00 |
| 2026-11 | 528 | 1 165 | 438 965,39 | 438 965,39 | 0,00 |
| **TOTAL** | **1 673** | **3 632** | **1 368 171,66** | **1 368 171,66** | **0,00** |

## Komunikat NOTICE

Pierwsze wykonanie wyświetliło `NOTICE: schema "pg_temp" does not exist, skipping` podczas `DROP TABLE IF EXISTS`. Polecenie nie przerwało skryptu; następnie utworzono tabelę tymczasową i wszystkie zapytania zwróciły wyniki. To oczekiwane przy pierwszym wykonaniu w sesji, gdy schemat/tabela tymczasowa jeszcze nie istnieją.

Tabela tymczasowa znika po zamknięciu sesji psql. Skrypt nie wykonuje INSERT/UPDATE/DELETE na trwałych tabelach projektu.
