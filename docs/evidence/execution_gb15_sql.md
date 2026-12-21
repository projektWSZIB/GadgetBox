# Dowód wykonania GB-15_sales_mart_prototype.sql

**Data wykonania:** 21.12.2026
**Baza:** `gadgetbox_gb14_test`
**Rola wykonująca:** `gb_transform`
**Parametr:** `run_ids=5,8`
**Plik SQL:** `etl/tests/GB15_sales_mart_prototype.sql`

## Zapis wykonania autora

Prototyp został uruchomiony w `psql` na bazie `gadgetbox_gb14_test` po przełączeniu na rolę `gb_transform`, z parametrem `run_ids=5,8`. Lokalny prefiks katalogu komputera autora pominięto w dokumentacji; plik jest identyfikowany ścieżką repozytorium:

```text
etl/tests/GB15_sales_mart_prototype.sql
```

Równoważna postać poleceń `psql` wykonywanych z katalogu głównego repozytorium:

```sql
SET ROLE gb_transform;
\set run_ids 5,8
\i 'etl/tests/GB15_sales_mart_prototype.sql'
RESET ROLE;
```

## Zalecany sposób odtworzenia

Do repozytorium dodano przenośny wrapper PowerShell:

```powershell
.\etl\tests\run_gb15_demo.ps1 -Database gadgetbox_gb14_test -RunIds 5,8
```

Wrapper rozpoznaje lokalizację repozytorium na podstawie własnej ścieżki, uruchamia `psql`, ustawia `gb_transform`, przekazuje parametr `run_ids`, wykonuje SQL i resetuje rolę. Dane połączenia pobiera z lokalnej konfiguracji libpq (`PGHOST`, `PGPORT`, `PGUSER`, `PGPASSFILE` itp.); nie przechowuje haseł. Konto logowania musi mieć prawo do `SET ROLE gb_transform`.

**Uwaga dotycząca statusu testu:** wykonanie z 21.12.2026 potwierdza wynik SQL dla bazy referencyjnej. Nowy wrapper jest dodanym sposobem uruchamiania dla innych członków zespołu i recenzenta; jego pierwsze wykonanie w danym środowisku należy potwierdzić lokalnie.

## Rezultat wykonania SQL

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
| **Razem** | **1 673** | **3 632** | **1 368 171,66** | **1 368 171,66** | **0,00** |

## Komunikat NOTICE

Pierwsze wykonanie wyświetliło `NOTICE: schema "pg_temp" does not exist, skipping` podczas `DROP TABLE IF EXISTS`. Polecenie nie przerwało skryptu; następnie utworzono tabelę tymczasową i wszystkie zapytania zwróciły wyniki. To oczekiwane przy pierwszym wykonaniu w sesji, gdy tabela tymczasowa jeszcze nie istnieje.

Tabela tymczasowa znika po zamknięciu sesji `psql`. Skrypt nie wykonuje `INSERT`, `UPDATE` ani `DELETE` na trwałych tabelach projektu.
