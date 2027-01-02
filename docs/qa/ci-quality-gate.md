# CI i Quality Gate – GadgetBox

## Uruchamianie

Każdy PR (także aktualizacja istniejącego PR) uruchamia testy bazy, analizę kodu
i skan sekretów. Gałęzie main/develop są testowane również po push.
Baza PostgreSQL 17 jest tworzona w odizolowanym kontenerze bez portów hosta
i usuwana po zakończeniu. Używane są wyłącznie syntetyczne dane demo.
Nie są potrzebne sekrety ani działająca lokalna instalacja PostgreSQL.
Wymagany jest Docker oraz Python 3.

```bash
python3 scripts/run_ci_tests.py
python3 scripts/run_ci_tests.py --performance
python3 -m unittest discover -s scripts -p 'test_*.py'
```

W Windows z Docker Desktop można użyć `python` zamiast `python3`.
Wyniki są prezentowane w GitHub Actions i w artefaktach JUnit XML oraz Markdown.
FAIL zwraca kod 1. Testy są wykonywane w oddzielnych sesjach psql,
z `ON_ERROR_STOP=1`. Zestaw testów jest wykrywany automatycznie.
Nie należy maskować błędów SQL ani usuwać istniejących asercji.

## Rejestry obrazów i odporność CI

GitHub Actions pobiera oficjalny obraz PostgreSQL 17 z Amazon ECR Public
(`public.ecr.aws/docker/library/postgres:17`) zarówno dla PR, jak i benchmarków.
Lokalny runner domyślnie używa `postgres:17`; można nadpisać obraz zmienną
`GADGETBOX_POSTGRES_IMAGE`. Gitleaks pochodzi z oficjalnego GHCR, z wersją
8.24.3 i przypiętym digestem w workflow. Żaden z tych workflow nie wymaga
logowania do Docker Hub.

Pobieranie obrazu ma trzy próby, limit 120 s na próbę i przerwy 5 oraz 10 s.
Kontener uruchamia się wyłącznie po udanym pobraniu (`--pull=never`).
Nieudane pobranie PostgreSQL jest osobnym przypadkiem w raporcie JUnit;
nie oznacza wykonania testów SQL. Błąd pobrania lub skanowania Gitleaks
nadal blokuje wymagany status. W razie awarii rejestru należy sprawdzić logi
i ponowić nieudane zadania po przywróceniu dostępności.

## Obowiązkowe kontrole

| Status check | Zakres |
| --- | --- |
| PostgreSQL 17 / full regression | Czysta baza, migracje, ich ponowne wykonanie, demo, kontrakty, regresja, DQ, role i RLS |
| PostgreSQL 17 / upgrade from base | Snapshot gałęzi docelowej PR, baza z danymi demo, migracje z PR, regresja |
| Workflow and CI scripts | Poprawność kodu CI, testy runnera, actionlint |
| Gitleaks / secret scan | Skan sekretów w drzewie i commitach PR |

Po pierwszym przebiegu należy skonfigurować Settings → Rules → Rulesets dla main
(i develop, jeżeli powstanie): wymagany PR, minimum jedno zatwierdzenie,
unieważnianie starych zatwierdzeń, wymagane powyższe statusy, aktualność względem
bazy PR, rozwiązane konwersacje, blokada force-push i usuwania gałęzi.
Nie nadawać standardowego bypassu. Ustawienia są operacją administracyjną,
nie są automatycznie zmieniane przez pliki w repozytorium.

## Kontrakty, regresja i pokrycie

`db/tests/schema/columns.tsv` to wersjonowany baseline kolumn modelu GB-09/13
z migracji 001–011 (migracja 012 nie zmienia kontraktu tabel). Test sprawdza typ, istnienie, nullowalność, ziarno klucza głównego i jawne indeksy.
Dodatkowe kolumny są dopuszczane, ale zmiana istniejącego kontraktu wymaga
świadomej aktualizacji baseline i review dokumentacji ERD/kontraktów.
Nie generować baseline podczas testów. Testy katalogowe nie zastępują eksperckiej
oceny zgodności dokumentacji z wymaganiami biznesowymi.

| Obszar | Testy |
| --- | --- |
| Sprzedaż netto, marża, korekty, lejek FR-18, marketplace | t_e7_01_raport_skl000123.sql |
| 45 kontroli jakości (`core.quality_check()`) i negatywne dane | t_e7_02_kontrole_jakosci.sql, t_rule_inventory.sql |
| Granice, podział prowizji, rabat i koszty, atrybucja | t_e7_03_granice_i_podzialy.sql |
| Idempotencja wczytania fixture | t_e7_04_powtorny_import.sql |
| Dwie pozycje SKU, paczki, zwrot częściowy | t_e7_05_to_samo_sku.sql |
| Pozycja innego zamówienia (B-16), dzień decyzji RMA, EAN, remis statusów | t_e7_06_poprawki_gb09.sql |
| Korekta tylko do refund, późniejsza zmiana sprawy albo pozycji, blokada publikacji | t_e7_07_poprawki_retestu.sql |
| Korekta płatności, limit zwrotów pieniędzy, sztuka liczona raz, zapis tylko przy READ COMMITTED | t_e7_08_limity_zwrotow.sql |
| Zgodność każdej tabeli mart z core, terminowość wysyłki | t_e7_09_zgodnosc_mart.sql |
| Test mutacyjny kolumn mart | t_e7_10_mutacje_mart.sql |
| Integralność sztuk seryjnych, zgodność fizycznej pozycji i SKU oraz poprawne wymiany | t_e7_11_integralnosc_sztuk_seryjnych.sql |
| Schemat, klucze, ograniczenia, uprawnienia, RLS | t_gb13_schemat.sql, t_constraints.sql, t_public_access.sql |
| Zwroty i reklamacje | t_int05_01.sql |
| Plan sprzedaży i stan demo | t_plan_and_stock.sql |
| Wydajność | t_smoke.sql przy PR, t_benchmark.sql nocą |

Migracje w PR powinny być idempotentne i działać bez Reset na aktualnym modelu.
W przypadku zmiany istniejącej tabeli stosować kolejną migrację ALTER, nie
jedynie CREATE TABLE IF NOT EXISTS. Test upgrade kontroluje zachowanie liczby rekordów przed ponownym seedem i zgodność modelu z czystą instalacją; nie dowodzi zachowania
każdego historycznego rekordu ani wsparcia modeli sprzed obecnego main.

## Standard linterów i kolejne etapy

SQLFluff, PSScriptAnalyzer, markdownlint i kontrola lokalnych linków są
wymaganymi zadaniami workflow PR Code Quality (bez continue-on-error).
W Rulesets warto dodać te statusy po udanym reteście. Sama zmiana workflow
nie zmienia ustawień repozytorium. Kontrola linków offline nie sprawdza WWW.

- SQLFluff: PostgreSQL, 160 znaków na linię, słowa kluczowe i literały logiczne
  wielkimi literami, identyfikatory i typy małymi literami. Skan wszystkich
  plików SQL bez limitu rozmiaru. Wyrównanie definicji DDL zostaje zachowane.
  Reguły narzucające styl JOIN, kolejność kolumn, aliasy pozycyjnych
  INSERT SELECT lub przebudowę zapytania są wyłączone ze względu na zgodność
  z kontraktami i istniejącą specyfiką raportów. Kontrola kwalifikacji
  niejednoznacznych kolumn i poprawności parsowania pozostaje aktywna.
- Skrypty psql: tymczasowa kopia do lintowania zastępuje polecenie gset
  średnikiem i podstawia przykładowe wartości zmiennych; oryginalny SQL
  jest nadal wykonywany przez psql w pełnym CI.
- PowerShell: komunikaty użytkownika przez strumień informacji, bez
  ignorowania ostrzeżeń PSScriptAnalyzer.
- Markdown: dozwolone długie wiersze z uwagi na tabele kontraktów,
  odnośniki i semantyczne wiersze opisów. Pozostałe standardowe reguły
  pozostają aktywne.

Brak implementacji ETL i dashboardu w tej wersji repozytorium: testy parsowania
plików źródłowych, restartu po awarii, pełnej transformacji i UI pozostają do
dodania razem z ich implementacją. Testy zapasów zalegających, realizacji planu
i KPI raportu docelowego wymagają gotowej logiki raportującej; obecny test
potwierdza jedynie kontrakt demonstracyjny. Benchmark syntetyczny nie jest
testem obciążeniowym całego ETL oraz nie definiuje produkcyjnego SLA.
