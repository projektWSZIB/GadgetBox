# GB-14 — import zamówień do staging

Pakiet ETL GadgetBox 0.2.0 importuje dostawy CSV zgodnie z GB-09.
Na gałęzi main po PR #9 są dostępne migracja 012 i poprawiony generator
GB-10 wraz ze zgodną próbką. Instrukcja dotyczy lokalnej bazy testowej.

## Zakres

- Wszystkie 22 typy plików CSV z shop, marketplace i katalogu ERP z GB-10
  oraz wykazy `control_cases.csv`.
- Jeden manifest = atomowa dostawa, osobny run dla każdego źródła,
  walidacja SHA-256, liczności, nagłówków i danych syntetycznych.
- Odrzucenia T-01–T-07, zgodnie z katalogiem błędów; konflikty T-04
  odrzucają wszystkie wiersze z tym kluczem. Jeden powód na odrzucony
  rekord: pierwszeństwo T-04, następnie T-02, T-05, T-03.
- Identyczne powtórzenie przyjmowane do staging. Błędy B i rozbieżności RZ
  obsłuży transformacja, nie GB-14. Wykaz przypadków kontrolnych nie jest
  filtrem wejścia.
- Staging zachowuje klucze źródła oraz `run_id`, `load_file_id`, `row_no`.
  Liczności potwierdzane zapytaniami do staging i reject_log przed commit.
- Rola gb_loader. Wymagana migracja 012 (dostępna na main).
  Rejestrujemy wystąpienie każdego pliku, także pustego lub pominiętego.
  Treść o tej samej parze źródło + SHA-256 zapisujemy tylko raz.
  Ponowienie manifestu odtwarza stan kompletności bez kolejnego zapisu.
  [Decyzje, kontrola SQL i retest](QA-GB-14.md).
- Wyjątki bez zdefiniowanego kodu (np. awaria DB, nieobsługiwany format)
  kończą run jako failed, z technicznym raportem bez PII. Nie wymyślamy
  nowych kodów T. Krytyczna awaria wycofuje cały niezatwierdzony manifest.
- GB-16 rozszerza import o adaptery GB-11 (w tym JSONL oraz stany wielu
  magazynów) i GB-12. `core/` i `mart/` są punktami rozszerzeń; transform
  i publish nie są jeszcze implementowane.

## Uruchomienie na Windows

Uruchom wcześniej bazę zgodnie z [instrukcją GB-13](../db/README.md).
Z głównego katalogu repozytorium, w PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r etl\requirements.txt
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip show psycopg psycopg-binary
.\.venv\Scripts\python.exe -m unittest discover -s etl/tests -v
```

Start GB-13 domyślnie tworzy gadgetbox_dev. Dla tej wersji przygotuj nową
bazę testową z migracjami 001–013. Wybierz niewykorzystaną nazwę i używaj
jej również w PGDATABASE. Bazy z wersji 0.1.0 pozostaw bez zmian.

```powershell
.\etl\tests\prepare_test_db.ps1 -Database gadgetbox_gb14_test_v2
```

Skrypt domyślnie wybiera przenośną instalację PostgreSQL 17 z katalogu
`%LOCALAPPDATA%\GadgetBox\PostgreSQL17\runtime\pgsql\bin`, a w razie
jej braku standardową instalację w Program Files. Dla innego katalogu
podaj `-PostgresBin` z pełną ścieżką do katalogu bin.

Konfiguracja libpq korzysta z istniejącego pliku hasła wygenerowanego
przez skrypt GB-13. Nie zapisuj ani nie przesyłaj pliku `pgpass.conf`.

```powershell
$env:PGHOST = '127.0.0.1'
$env:PGPORT = '55432'
$env:PGDATABASE = 'gadgetbox_gb14_test_v2'
$env:PGUSER = 'gadgetbox_admin'
$env:PGCLIENTENCODING = 'UTF8'
$env:PGPASSFILE = "$env:LOCALAPPDATA\GadgetBox\PostgreSQL17\pgpass.conf"
$env:PGOPTIONS = '-c role=gb_loader'
```

Walidacja bez bazy i import rzeczywistej próbki GB-10:

```powershell
.\.venv\Scripts\python.exe -m etl validate --root GB-10_generator/dane_sample/dostawy --from 2026-10-31 --to 2026-12-01 --report data/gb14_preview.json
.\.venv\Scripts\python.exe -m etl import --root GB-10_generator/dane_sample/dostawy --from 2026-10-31 --to 2026-12-01 --report data/gb14_import.json
```

Import nie czyta wewnętrznego modelu generatora. Eksporty CSV z tabel
relacyjnych są formą dostawy przyjętą w
[kontrakcie GB-09](../docs/data-model/05-kontrakty-zrodel.md). Nie tworzymy
drugiej relacyjnej bazy źródłowej. QA potwierdziło tę interpretację GB-09.

## Test odbiorowy GB-14 i przekazanie GB-15

Test musi rozpocząć się w pustym staging. Skrypt GB-13 Start domyślnie
wczytuje demo, zatem używamy osobnej, nowej bazy bez danych demo. Poniższy
skrypt korzysta z już uruchomionej instancji, stosuje migracje i niczego
nie usuwa. Odmówi pracy, jeżeli baza o podanej nazwie już istnieje.

```powershell
.\etl\tests\prepare_test_db.ps1 -Database gadgetbox_gb14_acceptance_v2
$env:PGDATABASE = 'gadgetbox_gb14_acceptance_v2'
.\.venv\Scripts\python.exe -m etl.tests.acceptance --out data/gb14_acceptance_v2
```

Test generuje odrębną syntetyczną dostawę kontrolną na podstawie
istniejących kodów ofert GB-10. Nie modyfikuje generatora GB-10.
Manifest ma generator GB-10 (rodzina kontraktu) i wersję GB14-fixture-1,
aby jednoznacznie odróżnić próbkę testową od danych generatora v1.3.0.

- Dzień: 2026-10-15.
- Zamówienie GB14-TEST-001: pozycje netto 40 zł i 60 zł, 1 pozycja
  z błędnym typem quantity.
- Zamówienie GB14-TEST-002: pozycja netto 80 zł.
- Oba mają potwierdzoną pierwszą płatność w dniu próbki i status delivered.
- Oczekiwane: zamówienia 2 = 2 + 0, pozycje 4 = 3 + 1.
- Odrzucenie: GB14-TEST-001|3, T-02.
- Wynik demonstracyjny: 2 zamówienia, 180,00 PLN.
- Test sprawdza rollback, ponowienie, brak duplikacji manifestu,
  odrzucenia krytyczne T-01/T-06/T-07 i role.

Po sukcesie raport `data/gb14_acceptance_v2/acceptance.json` zawiera
faktyczne run_id, liczności, odrzucenie, kwoty i wynik porównania.
Próbka wejściowa pozostaje w `data/gb14_acceptance_v2/gb15/2026-10-15`.
Do GB-15 przekazujemy raport, dostęp do zaakceptowanej próbki/bazy,
polecenie importu oraz [zapytanie kontrolne](tests/verify_gb14.sql) i
[SQL demonstracyjny](tests/demo_gb15.sql). Demonstracja używa roli
gb_transform, nie jest docelowym mart ani pełnym obliczeniem KPI.

Przy powtórzeniu całego testu odbiorowego wybierz nową nazwę bazy
(gadgetbox_gb14_acceptance_v3) i nowy katalog --out. Nie usuwaj istniejącej
bazy przez Reset.

### Pełna skala i ponowny przegląd

Zastosuj [procedurę retestu](QA-GB-14.md) na nowym wejściu. Walidacja
marketplace nadal wymaga customer_ref. Wersja GB-10 sprzed PR #9
powodowała 7 nadmiarowych odrzuceń T-03; generator i próbka na main
zawierają poprawkę. Pamiętaj, by regenerować dane z aktualnego kodu
i używać odpowiadających im manifestów. Materiały z 18 i 27.12 opisują
stan historyczny.

- [Niezależny retest main z 28.12.2026](evidence/GB-14-retest-main-2026-12-28.md).

- [Odbiór wersji 0.1.0](evidence/GB-14-odbior.md).
- [Instrukcja demonstracji dla GB-15](GB-15-handoff.md).
- [Historyczny przegląd wersji 0.2.0 i procedura retestu](QA-GB-14.md).

## GB-16 — odbiór wszystkich generatorów (AC5)

W PR można uruchomić workflow **ETL Volume** przed scaleniem: dodaj etykietę
`etl-volume` do PR; nowy commit z tą etykietą uruchomi kontrolę ponownie.
Job działa na kodzie PR bez uprawnień zapisu do repozytorium. Po scaleniu
workflow pozostaje dostępny z Actions (Run workflow) i według harmonogramu.
Za dowód odbioru przyjmij aktualny commit, wynik `PASS` oraz artefakt `etl-volume`,
a nie sam zielony wynik testu jednostkowego lub próbki.

Lokalnie wygeneruj pełną historię z aktualnego kodu (nowe katalogi; Python
3.13, osobne środowiska wirtualne dla różniących się wersji bibliotek GB-10
oraz GB-11). Z katalogu głównego repozytorium, w PowerShell:

```powershell
py -3.13 -m venv .venv-gb10
py -3.13 -m venv .venv-gb11
.\.venv-gb10\Scripts\python.exe -m pip install -r GB-10_generator/kod/requirements.txt -r GB-12_generator/kod/requirements.txt -r etl/requirements.txt
.\.venv-gb11\Scripts\python.exe -m pip install -r GB-11_generator/kod/requirements.txt
Push-Location GB-10_generator/kod
try {
    & ../../.venv-gb10/Scripts/python.exe generate_sales.py --preset full --out ../../data/gb10_ac5
    if ($LASTEXITCODE -ne 0) { throw 'GB-10: generacja nieudana' }
} finally { Pop-Location }
.\.venv-gb11\Scripts\python.exe GB-11_generator/kod/generate.py --gb10 data/gb10_ac5 --out data/gb11_ac5 --events 1000000 --seed 20261201
if ($LASTEXITCODE -ne 0) { throw 'GB-11: generacja nieudana' }
.\.venv-gb10\Scripts\python.exe GB-12_generator/kod/generate_rma.py --gb10 data/gb10_ac5 --gb11 data/gb11_ac5 --out data/gb12_ac5
if ($LASTEXITCODE -ne 0) { throw 'GB-12: generacja nieudana' }
.\.venv-gb10\Scripts\python.exe GB-12_generator/kod/verify_gb12.py --gb10 data/gb10_ac5 --gb11 data/gb11_ac5 --out data/gb12_ac5 --raport data/gb12_ac5_validation.md
if ($LASTEXITCODE -ne 0) { throw 'GB-12: walidacja nieudana' }
```

Następnie ustaw zmienne libpq zgodnie z wcześniejszą częścią instrukcji.
Utwórz **nową, pustą** bazę z migracjami 001–013, używając konta
administracyjnego wyłącznie do przygotowania bazy. Import i kontrola działają
jako `gb_loader`:

```powershell
.\.venv-gb10\Scripts\python.exe -m etl.tests.dbsetup create gadgetbox_gb16_ac5
if ($LASTEXITCODE -ne 0) { throw 'Nie utworzono bazy testowej' }
$env:PGDATABASE = 'gadgetbox_gb16_ac5'
$env:PGOPTIONS = '-c role=gb_loader'
.\.venv-gb10\Scripts\python.exe -m etl.tests.performance deliveries `
    --root data/gb10_ac5/dostawy --root data/gb11_ac5/dostawy --root data/gb12_ac5/dostawy `
    --from 2024-12-01 --to 2026-12-01 --repeat --require-full-deliveries `
    --min-orders 100000 --min-events 1000000 --min-months 24 --min-warehouses 2 `
    --min-rma-cases 1 --min-plan-rows 1 --out data/gb16_ac5/full.json
if ($LASTEXITCODE -ne 0) { throw 'AC5: FAIL lub INCOMPLETE' }
```

Zachowaj raporty szczegółowe i podsumowania JSON obok `full.json`. Sekcja
`runs[].by_source` zawiera rozliczenie plików, liczności i czas faz walidacji
oraz zapisu per źródło; `preflight_s` i `elapsed_s` pozostają czasami wspólnymi
na poziomie importu. Werdykt pełnego przebiegu bada wszystkie tabele i domeny
GB-10/11/12, faktyczną ciągłość historii sprzedaży, WWW, stanów magazynowych,
przypadki techniczne, rozliczenia i idempotencję. Nie traktuj obniżonych progów
lub dostawy testowej jako dowodu AC5. Pełny pomiar NFR-07 wymaga jeszcze
transformacji i publikacji (GB-18/GB-25).
