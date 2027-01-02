# GB-14 — niezależny retest main (28.12.2026)

- Repozytorium: projektWSZIB/GadgetBox, gałąź main
- Commit: [13cb3109f87d94cc3b13ef751d3836f2224e5440](https://github.com/projektWSZIB/GadgetBox/commit/13cb3109f87d94cc3b13ef751d3836f2224e5440), merge PR #9
- Karta: [GB-14](https://trello.com/c/wFJjVZog)
- Zakres: import GB-10 (shop, marketplace, ERP), wyłącznie staging; nie obejmuje GB-16, transformacji/publikacji ani pełnych testów Windows.
- Środowisko testowe: PostgreSQL 17.12, Linux x86_64, Python 3.12.16, NumPy 2.3.5, pandas 2.2.3, psycopg 3.3.11. Izolowane trzy puste bazy, migracje 001–012; dane syntetyczne. Pełny zbiór wygenerowano od nowa z kodu commitowanego na main. Nie zmieniano implementacji ETL ani schematu.
- Wynik funkcjonalny: **PASS**. Zastrzeżenia: dokumentacja i wykrycie przenośnego PostgreSQL na Windows (AC5). Poprawki do nich są propozycją, nie zostały wdrożone do main.

## Wyniki

| Obszar | Wynik |
| --- | --- |
| Migracje 001–012 w 3 nowych bazach PostgreSQL | PASS; staging 47, core 38, mart 24 tabel |
| Testy jednostkowe ETL | 23/23 PASS |
| Test odbiorowy ETL | 25/25 PASS |
| Rzeczywista utrata procesu po COPY, rollback, odzyskanie i replay | 10/10 PASS |
| Regeneracja pełnego GB-10 i walidator kontraktu | 87/87 PASS; 24 miesiące, 110 387 zamówień w zbiorze wewnętrznym, 241 582 pozycji |
| Reconcile rzeczywistej próbki | PASS; 30 005 wierszy manifestów, 29 986 przyjętych, 19 odrzuconych |
| Reconcile regenerowanego pełnego GB-10 | PASS; 997 994 wiersze manifestów, 997 975 przyjętych, 19 odrzuconych |
| Kontrole techniczne i biznesowe (oba zbiory) | 15 kluczy T, 19 oczekiwanych odrzuceń, 26 przypadków B/RZ zachowanych; brak nadmiarowych odrzuceń i brakujących przypadków |
| Idempotencja w obu zbiorach | 3 replay typu skipped_manifest każdy; 8 pustych kopii, flaga weryfikacji kompletności zachowana |
| Fixture GB-15 | PASS; 2 zamówienia, 180,00 PLN, jeden odrzucony wiersz T-02 |
| GitHub Actions | 7/7 workflow zakończonych sukcesem dla wskazanego SHA; PR Database po ponowieniu |

## Niezależne potwierdzenie SQL po pełnym imporcie

Nie opierano wyniku wyłącznie na raporcie importera. Zapytania w roli gb_transform potwierdziły:

- `rows_read = rows_accepted + rows_rejected`: 997 994 = 997 975 + 19;
- trwałe wystąpienia plików: 69, suma manifest_rows: 997 994;
- files_skipped = 8, rows_skipped = 0 (puste kopie);
- suma fizycznych wierszy we wszystkich tabelach docelowych objętych kontraktem: 997 975;
- 0 nieprawidłowych powiązań wierszy z run_id, load_file_id i row_no (sprawdzano istnienie przebiegu i pliku, zgodność run_id, dodatni row_no, status succeeded);
- 19 wpisów reject_log dla importu oraz 9 zakończonych przebiegów succeeded;
- pełny import trwał 40,165 s w tym środowisku (pomiar importera, nie test SLA).

Suma dostarczonych wierszy zamówień CSV (oba kanały) to 110 410, a pozycji 241 596; zawiera przypadki kontrolne i różni się od liczby w tabelach wewnętrznych generatora.

## Ocena kryteriów odbioru

| Kryterium | Wynik retestu | Uzasadnienie |
| --- | --- | --- |
| AC1 | PASS | 69 wystąpień plików w 3 manifestach, zgodność z mapowaniami, SQL potwierdza liczności i pochodzenie |
| AC2 | PASS | T-01–T-07 w testach, dokładnie 19 oczekiwanych odrzuceń rekordów z pełnej dostawy; B/RZ pozostają dla transformacji |
| AC3 | PASS | bilanse, rollback, rzeczywiste przerwanie procesu, replay, trwałe pominięcia |
| AC4 | PASS | syntetyczna fixture, zgodne klucze i wartości źródłowe, role gb_loader/gb_transform, brak dostępu gb_reader do staging; pseudonimizacja właściwa dla dalszego etapu |
| AC5 | PASS z uwagami | działający kod, testy i dowody obu wolumenów; instrukcja i domyślna ścieżka PowerShell wymagają uaktualnienia, Windows smoke test pozostaje do wykonania |

DoD: PR #9 scalony po review; wyniki CI zielone; przekazanie fixture i SQL GB-15 potwierdzone. Nie potwierdzano ręcznych czynności wykonywanych przez innych członków zespołu poza dostępnością dowodów w repo.

## Zweryfikowane uwagi

1. **Potwierdzona niezgodność dokumentacji:** po merge PR #9 README ETL nadal wskazuje oczekiwaną poprawkę generatora, choć pełna i próbna dostawa przechodzą bez nadmiarowych T-03. Kontrakt wymaga customer_ref; nie należy rozluźniać walidacji. QA-GB-14 opisuje historyczne wyniki z 27.12, które należy zachować i oznaczyć.
2. **Potwierdzona niezgodność dokumentacji schematu:** db/README.md wskazuje 001–011 i 46 tabel staging; model fizyczny i instrukcja etapu 7 również mają nieaktualne informacje. Baza odtworzona z main ma 12 migracji i 47 tabel staging. Migracja 012 dodaje load_file_occurrence i liczniki; nie zmienia core/mart.
3. **Potwierdzona statycznie usterka uruchomieniowa Windows:** prepare_test_db.ps1 bez parametrów wybiera wyłącznie Program Files, podczas gdy Uruchom-GadgetBox.ps1 obsługuje przenośną instalację w LOCALAPPDATA. Dotyczy środowiska portable-only i standardowej instancji projektu. Proponowana poprawka wybiera przenośny zestaw narzędzi, następnie standardowy katalog, respektując jawny -PostgresBin. Nie uruchomiono zmienionego skryptu na rzeczywistym Windows.
4. **Nie jest błędem implementacji:** pierwotna awaria PR Database podczas pobierania obrazu kontenera (limit transferu rejestru). Ponowienie nieudanych zadań na tym samym SHA zakończyło się sukcesem. Nie wymaga zmiany kodu.

## Dowody i odtworzenie

- [Raport próbki](qa_main_sample_2026-12-28.json)
- [Raport pełnego zbioru](qa_main_full_2026-12-28.json)
- [Raport testu odbiorowego](qa_main_acceptance_2026-12-28.json)
- [GB-14 ETL — workflow](https://github.com/projektWSZIB/GadgetBox/actions/runs/52355957478)
- [PR Database — ponowiony workflow](https://github.com/projektWSZIB/GadgetBox/actions/runs/52355957690)
- [Procedura retestu](../QA-GB-14.md) i [instrukcja uruchomienia](../README.md).

Użyto poleceń `python -m unittest discover -s etl/tests -v`, `python -m etl.tests.acceptance --out ...`, `python -m etl.tests.restart`, `python -m etl.tests.reconcile --root ... --out ...` na osobnych bazach zgodnie z instrukcją, z faktycznym PostgreSQL 17.12. Pełny zbiór wygenerowano przez `python GB-10_generator/kod/generate_sales.py --preset full --out ...` i sprawdzono walidatorem generatora. Nie testowano połączenia z bazą użytkownika, wydajności produkcyjnej ani innych generatorów w ETL (GB-16).

Zalecenie: zaakceptować funkcjonalność importu GB-14; przed pełnym zamknięciem AC5 ujednolicić dokumentację, sprawdzić poprawiony skrypt na Windows i dołączyć dowody retestu.
