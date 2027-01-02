# GB-14 po przeglądzie QA

> Aktualizacja 28.12.2026: opis poniżej dokumentuje historyczny stan przed scaleniem PR #9. Migracja 012 oraz poprawka GB-10 są już na main. Nie trzeba ponownie stosować poprawek zespołu. Aktualny niezależny retest: [raport i dowody](evidence/GB-14-retest-main-2026-12-28.md).

Wersja robocza 0.2.0 dla kodu z c2b0a83. R-01, R-02, ADR-003, ADR-005,
ADR-006, FR-28 i NFR-03/07/08/10. Wyniki lokalne z 27.12.2026 dotyczą testowej
integracji trzech zmian. C ocenia schemat, D poprawkę generatora oraz cały
retest. Przegląd zespołu i wyniki GitHub Actions pozostają otwarte.

## Reguły do zatwierdzenia

1. T-04 grupuje po typach klucza. Numery 1 i 01 są równoważne,
   podobnie dwa znaczniki czasu wskazujące tę samą chwilę. Porównujemy
   pozostałe pola w oryginalnym zapisie i szerokość rekordu. Każda różnica
   odrzuca całą grupę czytelnego klucza. Sam błąd szerokości daje T-02.
   Identyczne powtórzenia oraz różnice wyłącznie w zapisie tego samego
   klucza przechodzą do transformacji RZ-08. W staging pozostaje oryginał.
2. Migracja 012 zachowuje UNIQUE i bilans rows_read = rows_accepted +
   rows_rejected. Dla każdej tabeli suma wierszy manifestu to rows_read +
   rows_skipped. Licznik files_skipped obejmuje także puste kopie.
   staging.load_file_occurrence łączy każdy dzień i ścieżkę z oryginalnym
   load_file_id. Powtórzenie manifestu odtwarza original_run_ids i pominięcia.
3. Marketplace wymaga customer_ref. W GB-10 proponujemy istniejący klucz
   klienta z pierwszej dostawy dla wierszy kontrolnych. Test T-03 nadal
   wywołuje puste order_net_pln. Zmienione są generator, jego walidator,
   test regresyjny, próbka i jej manifest. Nie mieszaj manifestów z wersji
   przed i po poprawce. Regeneruj wejście na osobnej ścieżce.
4. T-02 dopuszcza minuty strefy 00–59 i godziny 00–15 zgodnie z próbą
   na PostgreSQL 17.12. Nie przeliczamy daty sprzedaży w staging.
5. Proces rezerwuje blokadę sesyjną 147140016 na dedykowanym połączeniu
   autocommit. Po przerwaniu procesu baza wycofuje dostawę i zwalnia
   blokadę. Następny import pod tą samą blokadą kończy osierocone running
   jako failed wyłącznie dla importer = GB-14. Identyfikatory są w
   recovered_run_ids. Nie restartować przez usuwanie wierszy. Starsze
   przebiegi bez znacznika właściciela wymagają osobnego sprawdzenia.
6. Workflow GB-14 ETL uruchamia testy jednostkowe, role i migracje
   PostgreSQL 17, odbiór, restart oraz porównanie próbki z reject_log.
   Rozbieżność kontroli GB-10 przerywa CI. Wymagany status gałęzi
   konfiguruje administrator repozytorium po uruchomieniu workflow.

## Przekazanie do GB-15, GB-16 i GB-18

Uruchom [zapytania kontrolne](tests/occurrences.sql) jako gb_transform.
Stan succeeded opisuje zapis transakcji. Data kompletności wymaga osobnego
sprawdzenia oczekiwanych plików dla dnia, kanału i zakresu.

- loaded i empty oznaczają dostarczony plik. Pusty plik ma 0 wierszy.
- review_copy oraz review_empty_copy wskazują wystąpienie z pominięciem.
  Wstrzymaj przesuwanie daty kompletności do wyjaśnienia. Przykład to
  8 pustych kopii 01.12.2026. Przy powtórzeniu manifestu flaga pozostaje.
- Brak oczekiwanej ścieżki w wyniku oznacza brak potwierdzenia dostawy.
  Nie zastępuj go zerem. Plik zadeklarowany, lecz fizycznie nieobecny
  powoduje T-06. Określenie pełnej listy oczekiwanych zakresów należy do GB-16.
- legacy_unknown obejmuje stare dostawy bez rejestru wystąpień. Migracja
  nie dopisuje fikcyjnych danych historycznych. Przy potrzebie odtworzenia
  użyj źródłowych manifestów w odrębnej nowej bazie testowej.
- GB-15 korzysta z run_id shop próbki kontrolnej z 15.10.2026.
  Dwa zamówienia i 180 PLN dotyczą wyłącznie testu w staging.
  Do demonstracji z rzeczywistej dostawy syntetycznej wybierz osobno
  zamówienia, dzień i run_id ze sklepu GB-10 i uzgodnij kwoty z CSV.
  Raport BI może korzystać wyłącznie z mart. Nie zmieniaj uprawnień BI.

## Testy na Windows

Ustaw połączenie według [README](README.md). Użyj nowych nazw baz i katalogów.
Nie nadpisuj poprzedniego testu ani danych do GB-11. Przykład dla Pythona 3.12
z NumPy 2.3.5, pandas 2.2.3 i tzdata. Najpierw zastosuj obie poprawki zespołu
oraz kod GB-14. Dla pełnej generacji można użyć też środowiska autora GB-10.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m unittest discover -s etl/tests -v
.\etl\tests\prepare_test_db.ps1 -Database gadgetbox_gb14_qa
$env:PGDATABASE = 'gadgetbox_gb14_qa'
& $py -m etl.tests.acceptance --out data/qa_acceptance
& $py -m etl.tests.restart
.\etl\tests\prepare_test_db.ps1 -Database gadgetbox_gb14_cases
$env:PGDATABASE = 'gadgetbox_gb14_cases'
& $py -m etl.tests.reconcile --root GB-10_generator/dane_sample/dostawy --out data/cases.json
& $py GB-10_generator/kod/generate_sales.py --preset full --out data/gb10_qa
& $py -I GB-10_generator/kod/verify_contract.py data/gb10_qa --full --raport data/gb10_qa.md
.\etl\tests\prepare_test_db.ps1 -Database gadgetbox_gb14_full_qa
$env:PGDATABASE = 'gadgetbox_gb14_full_qa'
& $py -m etl.tests.reconcile --root data/gb10_qa/dostawy --out data/full_qa.json
```

## Dowody lokalne

Linux, Python 3.12.16, psycopg 3.3.10, PostgreSQL 17.12. Każdy wariant
uruchomiono w oddzielnej bazie. Wyniki obejmują syntetyczne kontrole.
Tutaj dostępne były migracje 001–009 oraz proponowana 012. Powtórz test
na docelowej gałęzi z migracjami 010 i 011 przed odbiorem. Numer 012
wymaga uzgodnienia z C. Nie zastępuj żadnej istniejącej migracji.

Retest porównuje dokładny zakres 25 + 22 + 22 ścieżek z trzech dni GB-10
v1.3.0. Brak pliku w manifeście zatrzymuje ten test również wtedy, gdy
nie ma go na dysku. Pliki kontrolne porównujemy z tabelą control_case,
a następnie z reject_log z zachowaniem liczby odrzuconych rekordów.
W tym zestawie każda kontrola T-04 obejmuje dwa sprzeczne wiersze.
Przy powtórzeniu sprawdzamy identyfikatory przebiegów, kopie i flagi.
Zakres testu jest stały dla tej wersji, importer obsługuje też podzbiory.

| Zakres | Odczytane | Przyjęte | Odrzucone |
| --- | ---: | ---: | ---: |
| Próbka po korekcie | 30 005 | 29 986 | 19 |
| Zamówienia w próbce | 3 033 | 3 023 | 10 |
| Pozycje w próbce | 6 517 | 6 517 | 0 |
| Pełny import | 997 994 | 997 975 | 19 |
| Zamówienia pełne | 110 410 | 110 400 | 10 |
| Pozycje pełne | 241 596 | 241 596 | 0 |

- [Testy 23/23](evidence/qa_unit.txt), [odbiór 25/25](evidence/qa_acceptance.json)
  i [restart 10/10](evidence/qa_restart.txt). Proces potomny kończy się
  bez obsługi wyjątku po COPY, przed zatwierdzeniem.
- [Próbka przed korektą](evidence/qa_old.json) celowo pokazuje FAIL
  i 7 dodatkowych T-03 dla 6 kluczy. [Po korekcie](evidence/qa_sample.json)
  i [pełny import](evidence/qa_full.json) wykazują 15 kluczy T, 19 odrzuconych
  wierszy oraz 26 kontroli B/RZ z dostępnymi danymi. Wynik nie przesądza
  o poprawności przyszłej transformacji B/RZ.
- [Uzgodnienie](evidence/qa_totals.json) odczytano z bazy jako gb_transform.
  Sprawdzono bilans 69 wystąpień w każdym wariancie po poprawce.
  Trzy dostawy pełne zajęły 41,726 s łącznie dla import_delivery.
  Czas nie obejmuje generacji danych, startu bazy, ponowień i odrębnego retestu.
  Pomiar nie rozstrzyga pełnych NFR-07/08 ani kompletności pozostałych źródeł.
