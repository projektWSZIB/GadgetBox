# ETL GadgetBox — import do staging (GB-14, GB-16)

Wspólny pakiet ETL GadgetBox, wersja 0.2.0. GB-14 zbudował import CSV
sklepu, marketplace i katalogu ERP (GB-10). GB-16 rozszerza ten sam importer
o pozostałe źródła kontraktu GB-09: Web (JSON Lines), magazyn i paczki ERP,
Ads, Carrier (CSV i JSON Lines), RMA i plan sprzedaży. Nie ma drugiego
importera: jedno CLI, jeden rejestr mapowań, jedna walidacja i jeden rejestr
audytu w `staging`.

Dokumenty nadrzędne: [kontrakty GB-09](../docs/data-model/05-kontrakty-zrodel.md),
[wspólny kontrakt ETL](../docs/architecture/etl-architecture.md),
[ADR-005](../docs/adr/ADR-005-run-id-i-rejestr-odrzucen.md),
[ADR-006](../docs/adr/ADR-006-pseudonimizacja-dane-osobowe-w-staging.md) i
[migracje](../db/migrations/). Raport odbiorowy GB-16:
[evidence/GB-16-odbior.md](evidence/GB-16-odbior.md).

## 1. Cel i zakres GB-16

- Import plików CSV i JSONL wszystkich ośmiu źródeł GB-09 do tabel
  `staging.<źródło>_<plik>` bez ręcznego przepisywania na SQL.
- Walidacja manifestów generatorów GB-10, GB-11 i GB-12, odrzucenia T-01–T-07
  zgodnie z katalogiem błędów, pełny audyt w `staging.delivery`,
  `load_run`, `load_file`, `load_count` i `reject_log`.
- Atomowość manifestu, idempotencja, odzyskanie po awarii, wydajność
  pełnej historii (24 miesiące, ponad 8 mln rekordów).

Poza zakresem: transformacje staging → core, mart, KPI, pseudonimizacja
(GB-17), reguły B/RZ (GB-18), SCD2 (GB-26), watermark i orkiestracja (GB-25).
`core/` i `mart/` pozostają pustymi punktami rozszerzeń.

## 2. Architektura

```text
python -m etl import --root <dostawy> --from <data> --to <data>
  └─ etl/__main__.py           CLI, wybór katalogów RRRR-MM-DD z zakresu
     └─ staging/importer.py    blokada potoku, przebiegi, transakcja manifestu, COPY
        ├─ extract/delivery.py manifest, ścieżki, właściciel pliku, SHA-256, liczności
        ├─ extract/formats.py  adaptery CSV i JSONL (rejestr READERS)
        ├─ config/contracts.py jawne mapowania plik → tabela, typy, klucze, słowniki
        └─ validation/technical.py  T-02–T-05, T-04 po typowanym kluczu
```

Zasady:

- Rejestr `config/contracts.py` jest jedynym miejscem mapowań. Nieznana
  ścieżka nie tworzy tabeli; plik spoza rejestru albo cudzego generatora
  odrzuca dostawę.
- Adapter formatu działa na bajtach, dla których policzono SHA-256. Walidacja
  (przejście 1) i zapis przyjętych rekordów (przejście 2) czytają ten sam bufor,
  więc zmiana pliku po walidacji nie trafi do staging.
- Nowy format to nowa klasa w `extract/formats.py` i wpis w `READERS`.
  Nowy typ pliku to wpis w rejestrze z tabelą istniejącą w migracji.

Decyzje GB-16 (do potwierdzenia w review):

| Temat | Decyzja | Podstawa |
| --- | --- | --- |
| T-04 i typy | klucz porównujemy po typie: `1` = `01`, `10:00+02:00` = `08:00+00:00` | review PR #9, P1-1 |
| T-04 i wiersz uszkodzony | rekord z innym błędem, ale poprawnym kluczem, uczestniczy w grupowaniu; różna treść odrzuca wszystkie rekordy klucza | GB-09: „nie wiadomo, który jest prawdziwy” |
| Identyczne powtórzenie | ta sama treść po normalizacji typów: przyjęte, RZ-08 w transformacji | GB-09 T-04 |
| Przesunięcie strefy | `±HH:MM`, godziny 00–15, minuty 00–59 (limit PostgreSQL 17) | review PR #9, P2-4 |
| Kod magazynu w pliku stanów | z nazwy `stock_<kod>.csv` (typ kod) do `scope_code`; inny `warehouse_code` lub `snapshot_date` w wierszu: T-05 | GB-09 3, „taki sam w całym pliku” |
| JSONL | wiersz = rekord; zła składnia, pusty wiersz, zły typ JSON, pole spoza kontraktu: T-02; brak klucza lub `null` w polu wymaganym: T-03 | etl-architecture 5 |
| Kanał, status, rozstrzygnięcie | bez T-05: nieznany status B-02, rozstrzygnięcie B-06, kanał planu B-11; kanały to dane (NFR-B07) | GB-09 |
| Zakresy liczb | bez reguły T (np. ujemny stan to B-09) | katalog GB-09 |

## 3. Zależności

| Składnik | Wersja |
| --- | --- |
| Python | 3.12+ (sprawdzono 3.12 w CI i 3.13.3 lokalnie) |
| psycopg (libpq) | `psycopg[binary]>=3.2,<4` (sprawdzono 3.3.10) |
| PostgreSQL | 17 (sprawdzono 17.12 lokalnie i obraz `postgres:17` w CI) |
| ruff (lint, tylko CI) | 0.17.8 |

Generatory mają własne wymagania (GB-10: Python 3.13, NumPy, pandas).

## 4. Struktura katalogów

```text
etl/
  __main__.py, __init__.py, ruff.toml
  config/contracts.py           rejestr 40 typów plików + 8 wykazów control_cases
  extract/delivery.py           manifest i kontrola pliku
  extract/formats.py            CsvReader, JsonlReader
  staging/importer.py           import manifestu
  validation/technical.py       reguły T-02–T-05
  tests/test_import.py          testy jednostkowe GB-14
  tests/test_gb16.py            testy jednostkowe GB-16
  tests/test_integration_gb16.py  testy na PostgreSQL 17
  tests/acceptance.py           test odbiorowy GB-14/15
  tests/dbsetup.py              nowa baza testowa z migracjami
  tests/fixture.py, fixture_gb16.py  syntetyczne dostawy testowe
  tests/performance.py          pomiar czasu i pamięci
  tests/verify_gb14.sql, verify_gb16.sql  zapytania kontrolne
  evidence/                     raporty odbiorowe
```

## 5. Instalacja (Windows, PowerShell)

Z głównego katalogu repozytorium:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r etl\requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s etl/tests -t . -v
```

## 6. Połączenie z PostgreSQL

Konfiguracja libpq jak w [db/.env.example](../db/.env.example). Hasło jest
w pliku `pgpass.conf` poza repozytorium. Import działa wyłącznie rolą
`gb_loader` (połączenie z inną rolą jest odrzucane):

```powershell
$env:PGHOST = '127.0.0.1'
$env:PGPORT = '55432'
$env:PGUSER = 'gadgetbox_admin'
$env:PGCLIENTENCODING = 'UTF8'
$env:PGPASSFILE = "$env:LOCALAPPDATA\GadgetBox\PostgreSQL17\pgpass.conf"
$env:PGDATABASE = 'gadgetbox_gb16_test'
$env:PGOPTIONS = '-c role=gb_loader'
```

## 7. Przygotowanie bazy testowej

Nie używaj bazy deweloperskiej `gadgetbox_dev` (zawiera dane demo). Narzędzie
tworzy nową bazę, stosuje wszystkie migracje z `db/migrations` (obecnie
001–011) i odmawia pracy, gdy nazwa jest zajęta. Połączenie administracyjne pomija `PGOPTIONS`:

```powershell
.\.venv\Scripts\python.exe -m etl.tests.dbsetup create gadgetbox_gb16_test
```

Alternatywa GB-14: `.\etl\tests\prepare_test_db.ps1 -Database gadgetbox_gb14_acceptance`.

## 8. Uruchomienie generatorów

Każdy generator ma osobny katalog dostaw; daty manifestów mogą się
pokrywać, więc katalogów nie łączymy.

```powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
Push-Location GB-10_generator\kod
& $py generate_sales.py --preset full --out ..\..\data\gb10_full
Pop-Location
& $py GB-11_generator\kod\generate.py --gb10 data\gb10_full --out data\gb11_full --events 1000000 --seed 20261201
```

GB-11 jest w PR #10. Do czasu scalenia można użyć jego kodu z gałęzi PR
(np. `git archive`), nie kopiując go do tej gałęzi. GB-12 (RMA, plan) nie
ma jeszcze implementacji; adapter jest przetestowany na fiksturach
kontraktowych `fixture_gb16.py` (wersja `GB16-fixture-1`).

## 9. Import dla zakresu dat

Składnia CLI GB-14 bez zmian. `--root` wskazuje katalog dostaw jednego
generatora; zakres dat jest włączny. `validate` wykonuje te same kontrole
bez bazy.

```powershell
& $py -m etl validate --root data\gb11_full\dostawy --from 2026-10-01 --to 2026-10-31 --report data\gb11_preview.json
& $py -m etl import --root data\gb10_full\dostawy --from 2024-12-01 --to 2026-12-01 --report data\gb10_import.json
& $py -m etl import --root data\gb11_full\dostawy --from 2024-12-01 --to 2026-12-01 --report data\gb11_import.json
```

Raport `--report` ma format GB-14 (lista dostaw). Obok powstaje
`<nazwa>.summary.json` z tymi samymi liczbami dla `import` i `validate`:
liczba dostaw i plików według statusu, `rows_read`, `rows_accepted`,
`rows_rejected` (łącznie i per tabela, zawsze odczytane = przyjęte +
odrzucone), kody odrzuceń, czas i rekordy na sekundę. Dla `import` tabele
liczą tylko dane zatwierdzone w staging. Odrzucenie pojedynczych rekordów nie
jest awarią dostawy. Kod wyjścia 1 oznacza nieudaną dostawę; kolejne dni nie
są wtedy importowane i raport wymienia je ze statusem `not_processed`.

## 10. Mapowanie plików na tabele staging

| Źródło | Plik | Format | Tabela | Klucz naturalny | Generator |
| --- | --- | --- | --- | --- | --- |
| shop, marketplace | orders, order_lines, payments, order_status_history, customers, offers, prices, promotions | CSV | `<źródło>_<plik>` | jak w GB-09 | GB-10 |
| erp | categories, brands, products, skus, bundle_components, sku_ean | CSV | `erp_<plik>` | jak w GB-09 | GB-10 |
| erp | warehouses.csv | CSV | `erp_warehouses` | warehouse_code | GB-11 |
| erp | goods_receipts.csv | CSV | `erp_goods_receipts` | receipt_id | GB-11 |
| erp | stock_`<kod>`.csv, dowolna liczba magazynów | CSV | `erp_stock`, kod w `load_file.scope_code` | snapshot_date, warehouse_code, sku_code | GB-11 |
| erp | shipments.csv | CSV | `erp_shipments` | shipment_id | GB-11 |
| erp | shipment_lines.csv | CSV | `erp_shipment_lines` | shipment_id, line_no | GB-11 |
| erp | item_units.csv | CSV | `erp_item_units` | sku_code, serial_number | GB-11 |
| web | sessions.jsonl | JSONL | `web_sessions` | session_id | GB-11 |
| web | events.jsonl | JSONL | `web_events` | event_id | GB-11 |
| web | carts.jsonl | JSONL | `web_carts` | cart_id | GB-11 |
| ads | campaigns.csv | CSV | `ads_campaigns` | campaign_code | GB-11 |
| ads | campaign_costs.csv | CSV | `ads_campaign_costs` | cost_date, campaign_code | GB-11 |
| carrier | carriers.csv | CSV | `carrier_carriers` | carrier_code | GB-11 |
| carrier | shipment_status.jsonl | JSONL | `carrier_shipment_status` | shipment_id, response_at | GB-11 |
| rma | cases.csv | CSV | `rma_cases` | channel_code, case_number | GB-12 |
| rma | case_lines.csv | CSV | `rma_case_lines` | channel_code, case_number, line_no | GB-12 |
| rma | case_status_history.csv | CSV | `rma_case_status_history` | channel_code, case_number, status_code, changed_at | GB-12 |
| rma | reason_codes.csv | CSV | `rma_reason_codes` | source_system, source_code | GB-12 |
| plan | sales_plan.csv | CSV | `plan_sales_plan` | plan_month, channel_code (pusty = firma), plan_version | GB-12 |
| każde | control_cases.csv | CSV | `control_case` (`file` → `file_name`, bez `description`) | — | właściciel źródła |

Pola, typy, wymagalność i słowniki T-05 są w rejestrze (np.
`device`, `event_type`, `delivery_method`, `split_reason`, `case_type`,
`fulfilment_method`, `reason_codes.source_system`, `region` jako 16 kodów
TERYT 02–32). Test `test_contract_ddl` porównuje kolumny wszystkich 40
kontraktów z migracjami 002/003. Pochodzenie każdego wiersza: `run_id`,
`load_file_id`, `row_no` (numer rekordu CSV bez nagłówka albo numer linii
JSONL). Staging przechowuje tekst źródła; JSON `true`/`false` jako
`'true'`/`'false'`, liczby całkowite jako tekst, `null` i brak klucza jako
NULL. Zgody (`has_consent`) i dane osobowe pozostają w staging (ADR-006).

## 11. Walidacja manifestu

Importujemy wyłącznie pliki z poprawnego manifestu `manifest.json`:

- dokładnie klucze `synthetic`, `generator`, `generator_version`, `seed`,
  `data_day`, `files`; każdy wpis pliku dokładnie `path`, `sha256`, `rows`;
- `synthetic` musi być jednoznacznie logicznym `true`. T-07: brak manifestu,
  nieczytelny JSON (także BOM), `synthetic` inne niż `true` (np. `"true"`,
  `1`, `NaN`) i powtórzony klucz `synthetic` w dowolnej kolejności
  (`json.loads` wziąłby ostatnią wartość);
- T-06: powtórzony inny klucz (także we wpisie pliku), nieznany lub
  brakujący klucz, stałe `NaN`/`Infinity`, zły typ (`generator` i `data_day`
  tekstem, `seed` liczbą całkowitą, nie logiczną, `rows` liczbą całkowitą od
  0, `sha256` 64 małe znaki szesnastkowe), `data_day` różny od nazwy
  katalogu, pusta lista plików. Generator spoza GB-10/GB-11/GB-12 to błąd
  bez kodu (GB-09 go nie przewiduje). Nowych kodów nie wprowadzamy;
- każda ścieżka z rejestru i należąca do generatora manifestu; ścieżka
  spoza katalogu dostawy, dowiązania, powtórzony wpis, plik nieujęty
  w manifeście, brak deklarowanego pliku, niezgodny SHA-256 lub liczność:
  błąd dostawy (T-06 albo bez kodu, gdy GB-09 go nie przewiduje);
- hash z rzeczywistych bajtów, ponownie w transakcji; liczność CSV bez
  nagłówka, JSONL w liniach; brak pliku nie jest plikiem pustym.

`model_wewnetrzny`, `przekazanie` i `testy_negatywne` nie są dniami dostaw
(CLI wybiera tylko katalogi `RRRR-MM-DD`). Testy negatywne uruchamiamy
osobno, wskazując ich katalog `dostawy`.

## 12. Reguły T-01–T-07

| Kod | Wykrycie | Skutek w imporcie |
| --- | --- | --- |
| T-01 | brak wymaganej kolumny w nagłówku CSV | dostawa failed, wpis w reject_log bez load_file_id |
| T-02 | zły typ lub format, zła liczba pól CSV, zła składnia/kodowanie/typ JSON, pole spoza kontraktu | rekord odrzucony |
| T-03 | puste wymagane pole, brak klucza lub `null` w JSONL | rekord odrzucony |
| T-04 | ten sam typowany klucz z różną treścią w pliku | wszystkie rekordy klucza odrzucone |
| T-05 | wartość spoza słownika; kod magazynu lub dzień niezgodny z plikiem stanów | rekord odrzucony |
| T-06 | hash, liczność, brak deklarowanego pliku, metadane manifestu | dostawa failed |
| T-07 | brak `synthetic: true` lub brak manifestu | dostawa failed, brak rekordu delivery |

T-04 porównuje wartości po normalizacji typów: `1` = `01` w polu liczbowym,
`0.00` = `-0.00` (jak `numeric` w PostgreSQL), ten sam moment UTC przy
różnych strefach (także ze zmianą dnia), `null` = brak klucza = pusty tekst
w polu opcjonalnym. Identyczne semantycznie powtórzenie jest przyjmowane do
staging (RZ-08 zapisze transformacja); rzeczywisty konflikt odrzuca wszystkie
rekordy klucza niezależnie od kolejności.

Zakres znaczników czasu: ISO 8601, rok 0001–9999 (4 cyfry), sekundy 00–59,
do 6 cyfr ułamka, przesunięcie do ±15:59. PostgreSQL 17 przyjmuje także
sekundę 60, więcej cyfr ułamka i rok 5-cyfrowy; import odrzuca je jako T-02
(ostrzej niż baza). Normalizacja liczy moment UTC na liczbach całkowitych,
więc wartości graniczne (np. `0001-01-01T00:30:00+01:00`) nie przerywają
importu wyjątkiem; błędny znacznik odrzuca tylko swój rekord.

Jeden powód na rekord: T-04, potem T-02, T-05, T-03. `reject_log` zawiera
`run_id`, `load_file_id`, tabelę, surowy klucz źródłowy (jak w
`control_cases.csv`; `row:<n>` gdy klucza nie da się odczytać), kod i opis
z numerem wiersza (`wiersz 12: …`). Opis nie zawiera wartości pól.
Błąd pliku bez kodu w GB-09 (np. BOM, kodowanie CSV, nieznany nagłówek)
kończy dostawę jako failed bez wpisu w reject_log; szczegół jest w raporcie.

## 13. Transakcje

1. Blokada doradcza `LOCK` (wspólna dla potoku) na czas importu dostawy.
2. Preflight wszystkich plików przed zapisem danych.
3. Zatwierdzony `load_run` dla każdego źródła manifestu.
4. Jedna transakcja: `delivery`, `load_file`, COPY wierszy, COPY odrzuceń,
   kontrola zapisu zapytaniem, `load_count`, statusy `succeeded`.
5. Błąd (T-01/T-06/T-07, awaria, błąd bazy): rollback całego manifestu,
   potem osobna transakcja z diagnostyką i `failed`.

## 14. Idempotencja

- Zatwierdzony manifest (`delivery.manifest_hash`) jest pomijany
  (`skipped_manifest`), bez nowych przebiegów i wierszy.
- Plik o zapisanym `(source_system, file_hash)` jest pomijany
  (`skipped_file`) z poprzednim `load_file_id`, dniem i plikiem;
  `load_count` dostaje dla tabeli jawne 0/0/0. Inne wystąpienie (dzień,
  ścieżka, magazyn) ustawia `completeness_requires_review` w raporcie.
- Równoległe importy tej samej dostawy serializuje blokada: jeden zapis,
  drugi `skipped_manifest`.

## 15. Błędy i ponowienia

- Po rollback ponowne uruchomienie tego samego polecenia importuje dostawę
  od początku (nie ma częściowego stanu do wznowienia).
- Zerwane połączenie lub zabity proces zostawia przebiegi `running`.
  Następny import, po uzyskaniu blokady, zamyka je jako `failed`
  (`recovered_orphan_runs` w raporcie). Warunek: każdy proces zapisujący
  `load_run` (także przyszła transformacja) trzyma tę samą blokadę, dopóki
  ma przebieg `running`.
- Raport nieudanej dostawy rozlicza każdy plik poprawnie odczytanego
  manifestu: `rolled_back` (był zapisany w transakcji, wycofany; bez
  `load_file_id`), `skipped_file` (pominięty identyczny plik, nic nie
  zapisał), `failed` z etapem (`preflight`, `recheck`, `validate`,
  `load_file`, `before_copy`, `copy`, `verify`) oraz `not_processed`
  (dostawa przerwana wcześniej). `counts` jest puste, a `committed_rows` = 0.
  Dla nieczytelnego manifestu listy plików nie ma.
- Komunikaty CLI i raporty nie zawierają DSN, haseł ani wartości danych.

## 16. Audyt

| Pytanie | Gdzie |
| --- | --- |
| generator, wersja, seed, dzień, manifest | `staging.delivery` |
| przebieg źródła, status, czas | `staging.load_run` |
| plik, hash, magazyn, dzień, liczność manifestu, dostawa | `staging.load_file` |
| odczytane = przyjęte + odrzucone per przebieg i tabela (wszystkie pliki tabeli) | `staging.load_count` |
| rekord, klucz, kod, przyczyna, wiersz | `staging.reject_log` |
| pliki pominięte, odrzucone, wycofane, niedostarczone źródła, czasy | raport `--report` |
| wystąpienia plików bez własnego `load_file`, przebiegi bez powiązania z dostawą | raport `--report`, sekcja `audit` |

Audyt w bazie nie jest pełny dla pominiętych identycznych plików (sekcja 18):
raport każdej dostawy ma sekcję `audit` z listą
`occurrences_without_load_file` (plik, magazyn, poprzednie wystąpienie),
`runs_without_delivery_link` i flagą `durable_audit_complete`.

Zapytania kontrolne: [tests/verify_gb16.sql](tests/verify_gb16.sql) (K1–K13,
rola `gb_transform`) i [tests/verify_gb10_gb11.sql](tests/verify_gb10_gb11.sql)
(S1–S6, spójność GB-10/GB-11, kody B transformacji). K11 ocenia każdy
przypadek z `control_cases.csv` w pliku tej samej dostawy (dla stanów nazwa
pliku wyznacza magazyn), jego przebiegu i kluczu: T – odrzucenie tym kodem
i brak wiersza w staging; B-05 – brak wiersza; RZ-08 – co najmniej dwa
wiersze; inne B/RZ – wiersz w staging bez odrzucenia. Mapowanie plik →
tabela → kolumny klucza jest generowane z rejestru kontraktów
(`python -m etl.tests.sqlcheck`) i sprawdzane testem jednostkowym.

## 17. Testy

```powershell
# jednostkowe (bez bazy), w tym regresja GB-14
& $py -m unittest discover -s etl/tests -t . -v
# integracyjne na PostgreSQL 17 (konto administracyjne instancji testowej w libpq)
$env:GB16_INTEGRATION = '1'
Remove-Item Env:PGOPTIONS, Env:PGDATABASE -ErrorAction SilentlyContinue
& $py -m unittest etl.tests.test_integration_gb16 -v
# test wolumenowy z werdyktem (pusta baza z dbsetup, rola gb_loader)
$env:PGDATABASE = 'gadgetbox_gb16_volume'; $env:PGOPTIONS = '-c role=gb_loader'
& $py -m etl.tests.performance deliveries --root data\gb10_full\dostawy --root data\gb11_full\dostawy `
    --from 2024-12-01 --to 2026-12-01 --repeat --min-orders 100000 --min-events 1000000 `
    --min-months 24 --min-warehouses 2 --out data\volume.json
& $py -m etl.tests.performance synthetic --events 1000000 --stock-rows 600000 --warehouses 5 --repeat --out data\perf.json
```

Testy integracyjne tworzą i usuwają bazę `gadgetbox_gb16_it_*`
(`GB16_KEEP_DB=1` ją zostawia). `GB16_GB11_SAMPLE` wskazuje próbkę GB-11,
dopóki PR #10 nie jest scalony. CI: workflow `PR ETL` (lint, testy
jednostkowe, integracja na `postgres:17`, test odbiorowy GB-14) i
`ETL Volume` (pełne wolumeny, na żądanie i co tydzień).

Test wolumenowy nie opiera się wyłącznie na kodzie wyjścia importera. Kończy się
werdyktem PASS/FAIL/INCOMPLETE z kontrolami: liczności manifestów =
odczytane (+ pominięte identyczne pliki), przyjęte w `load_count` = wiersze
w PostgreSQL, odrzucone = `reject_log`, brak odrzuceń nieobjaśnionych przypadkami kontrolnymi, metadane
magazynowe, brak przebiegów `running`/`failed`, ponowny import bez duplikacji
i progi skali. Dodatkowo K11 weryfikuje wszystkie przypadki techniczne
T-02–T-05 w obu kierunkach, łącznie z przypadkami niewykrytymi. Źródło bez
danych (np. brak generatora) dostaje SKIPPED, a cały test INCOMPLETE (kod 2),
o ile nie ma FAIL (kod 1). PASS (kod 0) wymaga braku FAIL i SKIPPED.
Nieudany import lub nieczytelne liczności manifestów oznaczają FAIL
w raporcie; nie ponawiamy nieudanego lub niewykonanego pierwszego importu.
Wyłącznie znana wada generatora GB-10 (brak customer_ref w kontrolnym
zamówieniu marketplace) jest raportowana jako WARN. Pełnego NFR-07
(uruchomienie od zera < 2 h) test nie ocenia: mierzy generację i import
do staging, a transformacji core/mart jeszcze nie ma.

## 18. Znane ograniczenia

- Pominięty identyczny plik nie ma trwałego wiersza wystąpienia: UNIQUE
  `(source_system, file_hash)` w `load_file` pozwala zapisać tylko pierwsze
  wystąpienie. Przebieg źródła, którego wszystkie pliki pominięto, nie jest
  wtedy powiązany z dostawą (chyba że to pierwsze źródło). Propozycja
  migracji `staging.delivery_file` w raporcie odbiorowym wymaga decyzji
  właściciela modelu GB-09/GB-13; migracji 001–011 nie zmieniamy. Do tego
  czasu raport `audit` jawnie wymienia takie wystąpienia, a kryterium pełnego
  audytu (AC2) jest spełnione warunkowo. Dowód: K13 w
  [tests/verify_gb16.sql](tests/verify_gb16.sql) i test integracyjny 17.
- Importer trzyma bajty pliku w pamięci, aby COPY użył dokładnie tych bajtów,
  których SHA-256 sprawdzono. Pamięć rośnie z rozmiarem największego pliku
  (786,5 MB dla 1 mln zdarzeń i 5 × 600 tys. stanów w jednej dostawie).
- GB-12 nie istnieje: RMA i plan są przetestowane tylko kontraktowo.
- GB-10 v1.3.0: 7 wierszy (6 zamówień kontrolnych B/RZ) marketplace bez `customer_ref`
  dostaje T-03 (review PR #9, P1-3); importer nie luzuje walidacji. K11
  pokazuje 4 przypadki `marketplace/orders.csv` jako NIEZGODNY.
- Znaczniki czasu: import jest ostrzejszy od PostgreSQL 17 (sekunda 60,
  ponad 6 cyfr ułamka, rok 5-cyfrowy → T-02); zakres opisany w sekcji 12.
- Warunkowe wymagania zdarzeń Web (`offer_code` dla `product_view`,
  `order_number` dla `purchase`) nie mają kodu w GB-09; import ich nie
  odrzuca.

## 19. Test odbiorowy GB-14 i przekazanie GB-15

Bez zmian względem GB-14: `prepare_test_db.ps1` albo `dbsetup`, potem
`python -m etl.tests.acceptance --out data/gb14_acceptance` w nowej bazie
`gadgetbox_gb14_*`. Opis próbki i materiały: [GB-15-handoff.md](GB-15-handoff.md),
[dowód GB-14](evidence/GB-14-odbior.md).

Niezależnie od próbki kontrolnej 2/180 PLN pełny prototyp GB-15 dla
rzeczywistych dostaw GB-10, kwalifikacja statusów, instrukcja wykonania
i dowody QA znajdują się w [instrukcji GB-15](tests/README.md).
Nie należy traktować próbki kontrolnej jako wdrożonego raportu BI.

## 20. Przekazanie do GB-17 i GB-18

- Wejście: wiersze staging wybierane po `run_id` z `load_run` o statusie
  `succeeded` (lista w raporcie i w `staging.delivery` / `load_file`).
  Nie czytać przebiegów `failed`.
- GB-17 (pseudonimizacja): dane osobowe są w kolumnach oznaczonych
  komentarzem „DANE OSOBOWE” (migracja 003), m.in. `rma_cases.contact_*`,
  `description`, `marketplace_*.customer_ref`. Staging ich nie zmienia.
- GB-18 (B/RZ): rekordy przeznaczone do B/RZ są w staging (poza znaną wadą
  GB-10). `control_case` zawiera oczekiwane kody, `reject_log` wyłącznie
  kody T z `step = 'import'`. Identyczne powtórzenia (RZ-08) są w staging
  jako osobne wiersze z różnym `row_no`. Brak pliku stanów to brak danych,
  nie zero (B-05, `core.source_completeness`).
- Wartości do konwersji typów: kwoty z dwoma miejscami, czasy z
  przesunięciem w zakresie PostgreSQL, flagi `true`/`false`.
