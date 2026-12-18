# GB-14 — import zamówień do staging

Pakiet ETL GadgetBox, wersja 0.1.0, zgodny z kontraktem GB-09 z kopii
repozytorium z 18.12.2026 (migracje 001–009, generator GB-10 v1.3.0).
Implementuje polecenie importu CSV. Propozycja architektury
`docs/architecture/etl-architecture.md` z gałęzi projektowej była
podstawą organizacji pakietu; nie zmienia zatwierdzonych ADR.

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
- Rola gb_loader; żadnych zmian migracji, uprawnień, danych wejściowych
  ani cudzych generatorów. Blokada doradcza serializuje importer.
- Ponowny identyczny manifest jest pomijany. Plik o już zapisanym SHA-256
  jest pomijany z informacją o poprzednim wystąpieniu. Jeżeli różnią się
  dzień lub logiczny plik, raport ma `completeness_requires_review`.
  Nie próbujemy obejść UNIQUE z migracji 002 ani nie deklarujemy wtedy
  kompletności źródła.
- Wyjątki bez zdefiniowanego kodu (np. awaria DB, nieobsługiwany format)
  kończą run jako failed, z technicznym raportem bez PII. Nie wymyślamy
  nowych kodów T. Krytyczna awaria wycofuje cały niezatwierdzony manifest.
- `core/` i `mart/` są pustymi punktami rozszerzeń. GB-16 doda
  pozostałe adaptery; transform i publish nie są jeszcze implementowane.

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

Konfiguracja libpq korzysta z istniejącego pliku hasła wygenerowanego
przez skrypt GB-13. Nie zapisuj ani nie przesyłaj pliku `pgpass.conf`.

```powershell
$env:PGHOST = '127.0.0.1'
$env:PGPORT = '55432'
$env:PGDATABASE = 'gadgetbox_gb14_test'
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
drugiej relacyjnej bazy źródłowej. Potwierdzenie zgodności tego sposobu
demonstracji z kartą GB-14 należy do recenzenta D.

## Test odbiorowy GB-14 i przekazanie GB-15

Test musi rozpocząć się w pustym staging. Skrypt GB-13 Start domyślnie
wczytuje demo, zatem używamy osobnej, nowej bazy bez danych demo. Poniższy
skrypt korzysta z już uruchomionej instancji, stosuje migracje i niczego
nie usuwa. Odmówi pracy, jeżeli baza o podanej nazwie już istnieje.

```powershell
.\etl\tests\prepare_test_db.ps1 -Database gadgetbox_gb14_acceptance
$env:PGDATABASE = 'gadgetbox_gb14_acceptance'
.\.venv\Scripts\python.exe -m etl.tests.acceptance --out data/gb14_acceptance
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

Po sukcesie raport `data/gb14_acceptance/acceptance.json` zawiera
faktyczne run_id, liczności, odrzucenie, kwoty i wynik porównania.
Próbka wejściowa pozostaje w `data/gb14_acceptance/gb15/2026-10-15`.
Do GB-15 przekazujemy raport, dostęp do zaakceptowanej próbki/bazy,
polecenie importu oraz [zapytanie kontrolne](tests/verify_gb14.sql) i
[SQL demonstracyjny](tests/demo_gb15.sql). Demonstracja używa roli
gb_transform, nie jest docelowym mart ani pełnym obliczeniem KPI.

Przy powtórzeniu całego testu odbiorowego wybierz nową nazwę bazy
(gadgetbox_gb14_acceptance2) i nowy katalog --out. Nie usuwaj istniejącej
bazy przez Reset.

### Pełna skala

Po otrzymaniu pełnej dostawy GB-10 uruchom ten sam CLI z zakresem dat i
katalogiem jej dostaw w osobnej bazie testowej. Pełny generator v1.3.0
przypina Python 3.13 w swoim README — nie zmieniamy jego zależności
dla Pythona 3.12 używanego przez importer.

## Znana rozbieżność GB-09 i GB-10

Aktualny kontrakt marketplace wymaga `customer_ref` w orders.csv.
W próbce GB-10 v1.3.0 znaleziono 12 wierszy kontrolnych z pustym polem.
Wszystkie 15 unikatowych zapowiedzianych kluczy/kodów T zostało wykryte,
ale 6 dodatkowych kluczy (7 wierszy) otrzymuje T-03. Są to przykłady
zaprojektowane dla B/RZ, które po technicznym odrzuceniu nie trafią do
transformacji. Nie omijamy walidacji na podstawie prefiksu ERR.

Do uzgodnienia z D (GB-10) i C (kontrakt GB-09): poprawić testowe dane
marketplace, uzupełniając wymagane customer_ref tam, gdzie celem nie jest
T-03, albo uzgodnić inną regułę. Bez zmiany kontraktu przez importer.

## Stan weryfikacji

- [Testy jednostkowe](evidence/unit_tests.txt): 16/16 OK.
- [Walidacja próbki GB-10](evidence/gb10_sample_preflight.json):
  dostawy 2026-10-31, 2026-11-30, 2026-12-01; 30 005 odczytanych
  rekordów, 29 979 technicznie poprawnych i 26 odrzuconych.
  Te liczby są przed pominięciem plików o identycznym hashu i przed
  zapisem do PostgreSQL. Obejmują wszystkie typy plików wraz z kontrolami,
  nie tylko zamówienia.
- Test integracyjny PostgreSQL: 25/25 OK, run_id = 2.
- Import próbki GB-10: 30 005 odczytanych, 29 979 przyjętych,
  26 odrzuconych rekordów.
- [Dowód odbioru GB-14](evidence/GB-14-odbior.md).
- [Instrukcja przekazania GB-15](GB-15-handoff.md).
- Pełny import historii i niezależny przegląd D pozostają
  do wykonania.
