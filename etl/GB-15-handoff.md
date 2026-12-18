# GB-15 - Przekazanie danych z GB-14

Data: 18.12.2026

## Próbka demonstracyjna

- Dzień: 2026-10-15.
- GB14-TEST-001: 40 + 60 PLN.
- GB14-TEST-002: 80 PLN.
- Oczekiwany wynik: 2 zamówienia, 180 PLN netto.
- Run_id na komputerze B: 2.

## Uruchomienie

Przygotuj pustą bazę zgodnie z README.md.
Ustaw zmienne połączenia i rolę gb_loader.

Polecenie importu:

    .\.venv\Scripts\python.exe -m etl import --root etl/tests/fixtures/gb15 --from 2026-10-15 --to 2026-10-15 --report data/gb15_import.json

Odczytaj run_id shop z raportu importu.
Na innym komputerze run_id może być inny niż 2.

Wykonaj zapytania z katalogu etl/tests przez psql,
z parametrem run_id i rolą gb_transform.

## Materiały

- [Manifest próbki](tests/fixtures/gb15/2026-10-15/manifest.json)
- [Raport odbiorowy](evidence/acceptance.json)
- [Zapytania kontrolne](tests/verify_gb14.sql)
- [SQL demonstracyjny](tests/demo_gb15.sql)

Demonstracja dotyczy próbki kontrolnej ze staging.
Nie jest docelowym raportem z mart.
