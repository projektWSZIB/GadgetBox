# GB-16 - Dowód odbioru

Data retestu: 22.12.2026 (po Code Review PR #14, commit poddany review `d81f8c4`)
Commit testowany: `e03623c` (gałąź `feature/GB-16-import-json-csv`)
Wersja importera: 0.2.0
Środowisko: PostgreSQL 17.12 (osobny klaster testowy), Python 3.13.3, psycopg 3.3.10, Windows 11
Migracje: 001–011 z `db/migrations` (`main` po PR #13), bez zmian DDL w GB-16
Rola importu: `gb_loader`; zapytania kontrolne: `gb_transform`

Wszystkie wyniki w tym dokumencie pochodzą z retestu commita `e03623c`.
Dowody sprzed review (commit `d81f8c4`) nie są tu używane jako potwierdzenie.

> **Aktualizacja 28.12.2026 (merge `main` po PR #9 GB-14).** Importer GB-16
> przejął z GB-14: rejestr wystąpień `staging.load_file_occurrence` (migracja
> 012), liczniki `files_skipped` i `rows_skipped`, wznawianie wyłącznie własnych
> przebiegów (`load_run.importer`), wymóg połączenia autocommit i nadmiarowe pola
> jako treść przy T-04. Migracja GB-09 „integralność sztuk seryjnych” ma numer 013.
> Retest na commicie scalającym (PostgreSQL 17.12, nowy klaster testowy, migracje
> 001–013): testy jednostkowe 137 OK (22 pominięte), integracyjne GB-16 20/20,
> odbiór GB-14 25/25, restart GB-14 10/10, uzgodnienie próbki GB-10 PASS, testy
> SQL bazy z aktualizacją z `main` 29/29. Pełnego testu wolumenowego po scaleniu
> nie powtórzono; wyniki wolumenowe poniżej dotyczą `e03623c`.

## Niezależny retest 29.12.2026 — aktualny PR #14

Oceniono HEAD `329fb8b15ca9b7746c1a8da083b3707e3fa19209`, main
`13cb3109f87d94cc3b13ef751d3836f2224e5440`. PostgreSQL 17.12, osobna
baza testowa, migracje 001–013, rola `gb_loader`. Generator GB-10
wygenerowano ponownie i potwierdzono identyczne SHA-256 wszystkich trzech
manifestów względem wejścia użytego w imporcie. GB-11 wygenerowano w pełnej
skali (seed 20261201), GB-12 korzystał z tych samych GB-10 i GB-11.
Weryfikator GB-11 zwrócił PASS, weryfikator GB-12: 44/44 PASS.

| Generator | Dostawy | Odczytane | Przyjęte | Odrzucone | Import (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| GB-10 1.3.0 | 3 | 997 994 | 997 975 | 19 | 52,46 |
| GB-11 1.1.0 | 731 | 8 238 177 | 8 238 172 | 5 | 542,29 |
| GB-12 1.0.1 | 3 | 51 039 | 51 029 | 10 | 3,06 |
| Razem | 737 | 9 287 210 | 9 287 176 | 34 | 597,81 |

- 34 odrzucenia oczekiwane, 0 nieobjaśnionych; K11: 27 technicznych
  przypadków kontrolnych zgodnych.
- 110 400 zapisanych wierszy zamówień, 1 004 580 zdarzeń WWW, 6 164 861
  wierszy stanów z 3 magazynów, 7 085 wierszy spraw RMA, 131 wierszy planu.
- Wszystkie 24 miesiące (2024-12 — 2026-11) mają dane sprzedaży, WWW
  i stanów; końcowa dostawa przyrostowa 2026-12-01.
- 2 937 przebiegów succeeded, 0 failed/running. 8 233 wystąpienia plików,
  w tym 218 pominiętych identycznych plików. Brak przebiegów bez powiązania.
- Ponowny import: 737 `skipped_manifest`, 14,13 s, bez zmian liczności.
- AC1–AC5 potwierdzone lokalnie dla tej wersji, z następującą uwagą:
  dotychczasowa bramka wolumenowa dawała fałszywy PASS dla niepełnego
  wejścia z odległymi datami dostaw. Poprawiona bramka odrzuca ten scenariusz;
  ponowna ocena pokrycia na bazie i raportach pełnego importu: PASS (11/11).
  Kod importera pozostaje bez zmian. Testy po poprawce: 121 jednostkowych
  i 21 integracyjnych PASS. Workflow na GitHub wymaga retestu po podmianie.

Warunki pomiaru lokalnego: Python 3.12.16, NumPy 2.3.5, pandas 2.2.3,
psycopg 3.3.11, PostgreSQL 17.12 (testowe `synchronous_commit=off`,
`shared_buffers=256MB`); nie jest to pomiar na przypiętym środowisku
GB-10 Python 3.13 ani pomiar czasu NFR-07 od zera do raportu.

## Aktualizacja stanu repozytorium (28.12.2026)

- Stan przed synchronizacją: main `9074f273`, PR #14 `8fc478b8`.
- GB-11 i GB-12 są dostępne; wcześniejsze informacje o braku generatorów
  i kolejności integracji poniżej opisują stan historyczny 22.12.2026.
- Aktualna próbka GB-11: walidacja 3111 = 3106 + 5 (T-02, T-03, T-04 ×2, T-05).
  Próbka GB-12: walidacja 1147 = 1137 + 10 (T-02 ×2, T-03 ×2, T-04 ×4, T-05 ×2).
  Liczności uwzględniają pliki przypadków kontrolnych.
- Poprawiono audyt częściowego klucza planu bez wersji (T-03):
  klucz z control_cases jest zachowany w reject_log, bez zmiany kodu odrzucenia.
- Dodano wymagane testy rzeczywistych próbek GB-11/12 i ścieżkę GB-12
  w ETL Volume (generacja, walidacja z GB-11, import, bilanse i ponowienie).
- AC5: nadal oczekuje na świeży wynik PostgreSQL 17 z pełnej historii trzech
  generatorów. Nie deklarujemy PASS na podstawie samego validate lub starego
  raportu. AC2: migracja 012 rozwiązuje audyt nowych wystąpień identycznych plików;
  wcześniejsze ograniczenie opisano niżej wyłącznie historycznie.

## Status kryteriów akceptacji (historyczny, 22.12.2026)

| AC | Status | Uzasadnienie |
| --- | --- | --- |
| AC1 Wspólny importer | PASS | Jeden loader GB-14/16 dla CSV i JSONL, 40 kontraktów danych i `control_cases.csv` dla 8 źródeł; zapis tylko do staging, core/mart bez zmian (K12, test 99) |
| AC2 Audyt | częściowo spełnione | Manifesty, pliki, źródła, dni, wersje, przebiegi i wyniki są w rejestrze staging (K1–K11). Wystąpienie pominiętego identycznego pliku nie ma trwałego wiersza (UNIQUE `source_system, file_hash`): 207 przebiegów `carrier` bez powiązania z dostawą (K13). Raport `audit` wymienia je jawnie; trwałe rozwiązanie wymaga decyzji właściciela modelu |
| AC3 Walidacja | PASS | Testy pozytywne i negatywne T-01–T-07, ścisły manifest, T-04 semantyczne; K11: wszystkie przypadki T wykryte w swoim pliku; odrzucone wiersze nie trafiają do staging |
| AC4 Idempotencja i odporność | PASS | Ponowny import całej historii bez duplikacji; awarie na każdym etapie bez częściowego zatwierdzenia, raport rozlicza każdy plik |
| AC5 Pełny przebieg | częściowo spełnione | GB-10 i GB-11 w pełnej skali z werdyktem PASS; GB-12 (RMA, plan) nie istnieje w repozytorium zespołu (brak PR i gałęzi): import rzeczywistego GB-12 BLOCKED, źródła sprawdzone kontraktowo |

## Retest niezgodności DEF-GB16-01..08

Odtworzenie przed poprawkami: nowe testy jednostkowe uruchomione na `d81f8c4`
dały 15 niepowodzeń i 16 błędów, w tym `OverflowError` dla znacznika z roku 0001
i przyjęcie manifestu `synthetic: false, synthetic: true`
([gb16_defect_repro.txt](gb16_defect_repro.txt)).

| ID | Przyczyna | Zmienione pliki | Naprawa | Scenariusz testowy | Oczekiwany wynik | Rzeczywisty wynik | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| DEF-GB16-01 | GB-16 zbudowany na GB-14 (PR #9), więc PR #14 zawiera 35 plików PR #9 | merge `e9e8086` (bez zmian treści) | Dołączono aktualny HEAD PR #9; analiza nakładania się plików poniżej | porównanie `e9e8086..e03623c`, testy GB-14 i test odbiorowy GB-14 | poprawki GB-14 zachowane, jeden importer | 26 z 35 plików identycznych, 9 rozszerzonych; testy GB-14 OK, odbiór GB-14 25/25 | PASS (scalenie zależne od PR #9) |
| DEF-GB16-02 | `json.loads` brał ostatnią wartość powtórzonego klucza, przyjmował `NaN`/`Infinity` i nieznane klucze | `etl/extract/delivery.py` | Parser z wykrywaniem powtórzeń i stałych, dokładny zbiór kluczy i typów; niejednoznaczne `synthetic` to T-07, pozostałe T-06 | 8 testów jednostkowych (34 przypadki) i test integracyjny 12 | failed, brak `delivery`, `load_file` i danych | T-07 dla obu kolejności `synthetic`, T-06 dla pozostałych; liczności rejestru bez zmian | PASS |
| DEF-GB16-03 | Skrót treści z `repr(Decimal)`: `0.00` ≠ `-0.00` | `etl/validation/technical.py` | Kwota normalizowana (`+Decimal`), moment UTC jako liczba całkowita | testy jednostkowe `SemanticDuplicateTests`, test integracyjny 13 | duplikat semantyczny przyjęty, konflikt T-04 w każdej kolejności | `0.00`/`-0.00`, `1`/`01`, strefy, null/brak klucza przyjęte; konflikt odrzuca wszystkie wiersze | PASS |
| DEF-GB16-04 | `validate` nie tworzył `counts`, summary miało `rows_read: 0` | `etl/__main__.py` | `validate` rozlicza jak import; summary z liczbami dostaw, plików, rekordów, tabel i kodów | `ValidateSummaryTests` (fixture i próbka GB-11) | summary = raport szczegółowy, odczytane = przyjęte + odrzucone | próbka GB-11: 3097 = 3093 + 4, kody T-02, T-04 ×2, T-05; kod wyjścia 0 | PASS |
| DEF-GB16-05 | `astimezone()` rzucał `OverflowError` dla wartości przyjętych przez `valid()` | `etl/validation/technical.py` | Moment UTC liczony na liczbach całkowitych; zakres kontraktu udokumentowany | `TimestampRobustnessTests`, test integracyjny 13 | brak wyjątku; błędny znacznik odrzuca tylko swój rekord | lata 0001 i 9999 z przesunięciem przyjęte, 29.02.2026 to T-02 jednego rekordu | PASS |
| DEF-GB16-06 | Raport awarii pomijał plik z błędem i pliki nieprzetworzone | `etl/staging/importer.py`, `etl/__main__.py`, `etl/extract/delivery.py` | Statusy `rolled_back`, `skipped_file`, `failed` (z etapem), `not_processed`; `counts=[]`, `committed_rows=0` | test integracyjny 14 (preflight, przed plikami, przed COPY, w COPY, ponowienie), 06 (po 8 plikach), 08 (zerwanie połączenia), 09 (zabicie procesu) | każdy zadeklarowany plik rozliczony, w bazie nic z dostawy | zgodne we wszystkich scenariuszach; ponowienie wczytuje dostawę w całości | PASS |
| DEF-GB16-07 | K11 dopasowywał po kluczu w całej dostawie, B/RZ oceniał tylko brakiem odrzucenia; S2 ukrywał pozycje bez paczki | `etl/tests/verify_gb16.sql`, `etl/tests/verify_gb10_gb11.sql`, `etl/tests/sqlcheck.py` | K11 per przypadek: dostawa, plik (magazyn), przebieg, klucz, kod; B-05 jako oczekiwany brak; S1/S2 z osieroconymi pozycjami i złym kanałem | testy integracyjne 15 i 16 z porównaniem dawnej logiki | dawna logika fałszywie pozytywna, nowa wykrywa | dawna K11: „wykryte” dla innego pliku i magazynu; nowa: NIEZGODNY; dawna S2 nie widziała pozycji bez paczki | PASS |
| DEF-GB16-08 | Test wolumenowy uznawał kod wyjścia 0 za zaliczenie | `etl/tests/performance.py`, `.github/workflows/etl-volume.yml` | Werdykt z kontrolami liczności, PostgreSQL, odrzuceń, magazynów, ponownego importu i progów; brak źródła to SKIPPED | pełne dostawy GB-10 i GB-11 oraz duże pliki syntetyczne | PASS tylko przy zgodności wszystkich kontroli | pełne dostawy: 13 PASS i 1 WARN (wada GB-10); duże pliki: 12 PASS | PASS |

## DEF-GB16-01: zależność od PR #9 i kolejność integracji

- PR #9 (GB-14) ma HEAD `e9e8086`. Kod GB-14 nie zmienił się od `f30f6bb`;
  `e9e8086` to merge `main`. Ten HEAD jest teraz przodkiem gałęzi GB-16.
- Z 35 plików PR #9 GB-16 zmienia 9: `etl/README.md`, `etl/__init__.py`,
  `etl/__main__.py`, `etl/config/contracts.py`, `etl/extract/delivery.py`,
  `etl/staging/importer.py`, `etl/tests/acceptance.py`,
  `etl/tests/test_import.py`, `etl/validation/technical.py`. Pozostałe 26 są
  identyczne. Konfliktów nie ma.
- Uwagi z review PR #9 są obsłużone w kodzie GB-16: typowane klucze T-04,
  przesunięcia stref, osierocone przebiegi `running`, jawny raport pominiętych
  plików, CI ETL. Wada danych GB-10 (`customer_ref`) należy do GB-10.
- Rekomendowana kolejność: najpierw review i scalenie PR #9. Potem
  synchronizacja PR #14 z `main` (merge, bez force push) i ponowne uruchomienie
  CI. Diff PR #14 zawiera wtedy wyłącznie GB-16. Alternatywa: zamknięcie PR #9
  na rzecz PR #14 (zawiera GB-14 w całości). To decyzja zespołu i autora GB-14.

## Pełny import i test wolumenowy (baza `gadgetbox_gb16_retest`)

Polecenie: `python -m etl.tests.performance deliveries --root data/gb10_full/dostawy
--root data/gb11_full/dostawy --from 2024-12-01 --to 2026-12-01 --repeat
--min-orders 100000 --min-events 1000000 --min-months 24 --min-warehouses 2`.

| Generator | Dostawy | Pliki wczytane | Pominięte | Odczytane | Przyjęte | Odrzucone | Czas | Wiersze/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GB-10 1.3.0 (`8a42f47`) | 3 | 61 | 8 | 997 994 | 997 968 | 26 | 79,7 s | 12 524 |
| GB-11 1.0.0 (PR #10 `fceecb9`) | 731 | 7 933 | 210 | 8 238 087 | 8 238 083 | 4 | 1001,6 s | 8 225 |
| Razem | 734 | 7 994 | 218 | 9 236 081 | 9 236 051 | 30 | 1081,3 s | 8 542 |

- Skala: 110 393 zamówienia, 1 004 575 zdarzeń WWW, 6 164 861 wierszy stanów
  w 3 magazynach, historia 2024-12-01 – 2026-12-01 (24 miesiące).
- Szczytowa pamięć: 215,4 MB. Ponowny import całej historii: 27,7 s,
  734 `skipped_manifest`, liczności wszystkich tabel staging bez zmian.
- Przebiegi: 2931 `succeeded`, 0 `running`/`failed`.
- Odrzucenia: 30. W tym 23 to oczekiwane przypadki kontrolne T, a 7 to wiersze
  zamówień kontrolnych B/RZ marketplace z T-03 (wada GB-10, WARN). Odrzuceń
  nieobjaśnionych: 0.
- Pominięte pliki są identyczne co do SHA-256 z wcześniej wczytanymi i mają
  0 wierszy.
- W przebiegu z 20.12 import trwał 936 s. Obecne 1081 s zmierzono przy
  równoległych testach jednostkowych na początku przebiegu; nie korygujemy.

| Kontrola werdyktu | Wynik |
| --- | --- |
| liczności manifestów = odczytane + pominięte identyczne pliki | PASS (9 236 036 bez control_cases) |
| przyjęte (`load_count`) = wiersze w PostgreSQL | PASS (36 tabel) |
| odrzucone (`load_count`) = `reject_log` | PASS (30 = 30) |
| brak odrzuceń nieobjaśnionych przypadkami kontrolnymi | PASS |
| odrzucenia rekordów kontrolnych innym kodem | WARN (7, wada GB-10) |
| metadane magazynowe (`scope_code`, `warehouse_code`, `snapshot_date`) | PASS (2190 plików, 0 błędów) |
| brak przebiegów `running`/`failed`, wszystkie dostawy `succeeded` | PASS |
| skala: zamówienia ≥ 100 000, zdarzenia ≥ 1 000 000, 24 miesiące, ≥ 2 magazyny | PASS |
| ponowny import: tylko `skipped_manifest`, brak duplikacji | PASS |

NFR-07 (uruchomienie od zera < 2 h) nie jest deklarowany jako spełniony.
Zmierzono generację GB-11 (285 s, pomiar z 20.12; generator bez zmian w
`fceecb9`) i import do staging. Generacji GB-10 nie mierzono. Transformacja
core/mart i publikacja nie należą do GB-16 i jeszcze nie istnieją.

## Duże pliki (baza `gadgetbox_gb16_synthetic`)

Jedna dostawa: `events.jsonl` 1 000 000 wierszy i 5 plików `stock_<kod>.csv`
po 600 000 wierszy (325 MB). Generacja 29,3 s.

| Odczytane | Przyjęte | Walidacja | Zapis COPY | Razem | Wiersze/s | Pamięć | Werdykt |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 4 000 000 | 4 000 000 | 175,5 s | 120,7 s | 302,9 s | 13 205 | 786,3 MB | PASS (12/12) |

Kontrole: wygenerowane = odczytane = zapisane w PostgreSQL, brak odrzuceń,
5 magazynów z poprawnym `scope_code`, ponowny import bez duplikacji.

## Testy (commit `e03623c`)

| Kategoria | Wynik | Dowód |
| --- | --- | --- |
| Ruff, actionlint, markdownlint | bez uwag | [gb16_tests.txt](gb16_tests.txt) |
| Testy jednostkowe GB-14 i GB-16 (z próbką GB-11) | 91/91 OK; 18 integracyjnych pominiętych w tym przebiegu | [gb16_tests.txt](gb16_tests.txt) |
| Testy integracyjne PostgreSQL 17.12, migracje 001–011 | 18/18 OK | [gb16_tests.txt](gb16_tests.txt), [gb16_integration.json](gb16_integration.json) |
| Test odbiorowy GB-14 (nowa baza) | 25/25, PASS | [gb16_tests.txt](gb16_tests.txt) |
| Import rzeczywistych danych GB-10 i GB-11 | PASS | [gb16_volume.json](gb16_volume.json) |
| Walidacja i import próbki GB-11 (PR #10 `fceecb9`) | OK | testy jednostkowe i integracyjne 02 |
| Testy kontraktowe GB-12 | OK | testy jednostkowe, test integracyjny 03 |
| Import rzeczywistego GB-12 | BLOCKED (brak generatora) | — |
| T-01–T-07, ponowny import, współbieżność, rollback, odzyskanie po awarii | OK | testy integracyjne 04–10, 12–14, 17 |
| Uprawnienia `gb_loader`, brak zmian w core i mart | OK | testy integracyjne 11 i 99, K12 |
| K1–K13 i S1–S6 | wykonane | [gb16_verify_sql.txt](gb16_verify_sql.txt) |

K11 na pełnych danych: 45 przypadków, 41 OK, 4 NIEZGODNY, 0 NIEOCENIONY. Cztery
niezgodne to `marketplace/orders.csv` (B-07, RZ-07, RZ-08, RZ-10): rekordy bez
`customer_ref` dostają T-03 (wada GB-10, review PR #9). S1–S6: wszystkie zera.

## Wystąpienia identycznych plików (rozwiązane migracją 012)

Stan po scaleniu z GB-14: każde zadeklarowane wystąpienie pliku, także pominięta
kopia, ma wiersz w `staging.load_file_occurrence` (dostawa, plik, przebieg,
`load_file_id` oryginału). Sekcja `audit` raportu zawiera `skipped_occurrences`,
`occurrences_recorded`, `occurrences_without_record`, `runs_without_delivery_link`
i `durable_audit_complete`; brak trwałego wystąpienia wycofuje dostawę. K13
pokazuje już tylko przebiegi sprzed migracji 012. Test integracyjny 17 sprawdza
wystąpienia w bazie. Opis poniżej dotyczy stanu `e03623c` i zostaje jako historia.

UNIQUE `(source_system, file_hash)` w `staging.load_file` pozwala zapisać tylko
pierwsze wystąpienie pliku. Test integracyjny 17 potwierdza trzy przypadki:

- identyczny plik w innym dniu;
- plik stanów z samym nagłówkiem w innym magazynie;
- pusty plik pod inną nazwą tego samego źródła.

Pominięte wystąpienie nie ma wiersza `load_file`. Jeśli wszystkie pliki
źródła są pominięte, przebieg nie jest powiązany z dostawą (K13: 207 przebiegów
`carrier`). Każda dostawa ma w raporcie sekcję `audit`:

- `occurrences_without_load_file` (plik, magazyn, poprzednie wystąpienie);
- `runs_without_delivery_link`;
- `durable_audit_complete`.

Skutek dla kompletności: dane pominiętego pliku są w staging z pierwszego
wystąpienia, ale z bazy nie da się odczytać, że plik był też w tej dostawie.
Transformacja, która wylicza kompletność dnia (np. `fact_stock_file`
w GB-18), musi do czasu migracji korzystać z raportu.

Propozycja do decyzji właściciela modelu GB-09/GB-13. Migracji 001–011 nie
zmieniamy, nowej migracji nie dodajemy bez uzgodnienia:

```sql
CREATE TABLE staging.delivery_file (
    delivery_id  bigint NOT NULL REFERENCES staging.delivery (delivery_id),
    run_id       bigint NOT NULL REFERENCES staging.load_run (run_id),
    file_name    text   NOT NULL,
    scope_code   text,
    file_hash    char(64) NOT NULL,
    row_count    integer NOT NULL,
    load_file_id bigint NOT NULL REFERENCES staging.load_file (load_file_id),
    status       text NOT NULL CHECK (status IN ('loaded', 'skipped_duplicate')),
    PRIMARY KEY (delivery_id, file_name)
);
GRANT SELECT, INSERT ON staging.delivery_file TO gb_loader;
GRANT SELECT ON staging.delivery_file TO gb_transform;
```

Po migracji importer zapisze wiersz dla każdego zadeklarowanego pliku, także
pominiętego. `load_file_id` wskaże pierwsze wystąpienie, a AC2 będzie można
ocenić bez warunku.

## Decyzje wymagające właścicieli

| Temat | Właściciel | Propozycja |
| --- | --- | --- |
| Rejestr wystąpień plików | model GB-09/GB-13 | rozwiązane: `staging.load_file_occurrence` z migracji 012 (GB-14) zamiast proponowanej `delivery_file` |
| Klasyfikacja struktury manifestu: niejednoznaczne `synthetic` → T-07, inne naruszenia → T-06 | autor GB-09 | potwierdzić interpretację (bez nowych kodów) |
| Zakres znaczników czasu ostrzejszy od PostgreSQL (sekunda 60, ponad 6 cyfr ułamka, rok 5-cyfrowy → T-02) | autor GB-09 | potwierdzić albo rozszerzyć kontrakt |
| `customer_ref` w rekordach kontrolnych B/RZ marketplace | autor GB-10 | poprawione na `main` (PR #9); K11 na pełnych danych wymaga retestu wolumenowego |
| Kolejność scalania PR #9 i PR #14 | zespół, autor GB-14 | najpierw PR #9, potem synchronizacja PR #14 |

## Pozostałe ograniczenia

- Pamięć rośnie z rozmiarem największego pliku (786 MB dla 1 mln zdarzeń):
  importer trzyma bajty pliku w pamięci, aby COPY użył dokładnie tych bajtów,
  których SHA-256 sprawdzono.
- Warunkowe wymagania zdarzeń Web, zakresy liczbowe i kanał paczki nie mają
  kodu T w GB-09; należą do GB-18.
- Błędy kodowania i BOM w CSV kończą dostawę bez kodu T (zachowanie GB-14).
- GB-11 (PR #10) nie jest scalony; import korzysta z `fceecb9`.

## Niezależna weryfikacja

1. `python -m etl.tests.dbsetup create gadgetbox_gb16_<nazwa>` (konto administracyjne instancji testowej).
2. Generatory według [README](../README.md), sekcja 8.
3. Test wolumenowy z werdyktem: README, sekcja 17 (rola `gb_loader`).
4. `etl/tests/verify_gb16.sql` i `etl/tests/verify_gb10_gb11.sql` z rolą `gb_transform`; porównanie z [gb16_verify_sql.txt](gb16_verify_sql.txt).
5. Testy jednostkowe i integracyjne: README, sekcja 17.
