# GB-15 — prototyp sprzedaży netto

## Cel i zakres

Ten katalog opisuje prototyp GB-15 „Pierwsza sprzedaż w raporcie”. Prototyp oblicza sprzedaż netto dla kanału `shop` na danych zaimportowanych do PostgreSQL przez GB-14. Wynik jest tworzony w tabeli tymczasowej bieżącej sesji PostgreSQL. Prototyp nie publikuje danych do trwałej tabeli `mart`, nie tworzy modelu semantycznego ani dashboardu.

Nie jest to pełny dashboard R-05: prototyp nie obejmuje marketplace, porównania YoY ani planu sprzedaży.

## Zasada przenośności

Ścieżki w dokumentacji są względne wobec katalogu głównego repozytorium. Nie zapisujemy ścieżek profili użytkowników, haseł, tokenów ani lokalnych lokalizacji plików poświadczeń.

Główne artefakty:

- `etl/tests/GB15_sales_mart_prototype.sql` — SQL prototypu;
- `etl/tests/run_gb15_demo.ps1` — runner PowerShell;
- `etl/tests/GB15_status_qualification_test.sql` — regresyjny test kwalifikacji statusu na danych CTE/`VALUES`, bez odczytu i zapisu trwałych tabel projektu.

## Wymagania wstępne

1. Repozytorium GadgetBox jest sklonowane lub pobrane.
2. PostgreSQL działa, a baza testowa zawiera dane staging zaimportowane przez GB-14.
3. `psql.exe` jest dostępne w `PATH` albo jego lokalna ścieżka jest podana przez `-PsqlCommand`.
4. Zmienne środowiskowe libpq (np. `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSFILE`) lub inna lokalna konfiguracja połączenia są ustawione dla danego użytkownika. Nie zapisuj haseł ani pliku `pgpass.conf` w Git.
5. Konto logowania ma prawo wykonać `SET ROLE gb_transform`.
6. Rola `gb_transform` ma odczyt wymaganych tabel: `staging.shop_orders`, `staging.shop_order_lines`, `staging.shop_payments` oraz `staging.shop_order_status_history`, a także prawo do tworzenia tabel tymczasowych.

## Uruchomienie na Windows / PowerShell

Z katalogu głównego repozytorium:

```powershell
.\etl\tests\run_gb15_demo.ps1 `
    -Database gadgetbox_gb14_test `
    -RunIds "5,8" `
    -StatusRunIds "5,8,11"
```

Jeżeli `psql.exe` nie jest w `PATH`, podaj jego lokalizację tylko w wywołaniu:

```powershell
.\etl\tests\run_gb15_demo.ps1 `
    -Database gadgetbox_gb14_test `
    -RunIds "5,8" `
    -StatusRunIds "5,8,11" `
    -PsqlCommand "C:\Program Files\PostgreSQL\17\bin\psql.exe"
```

Ujmij listy ID w cudzysłów. Runner sprawdza ich format, lokalizuje SQL względem własnego położenia, uruchamia `psql` z `ON_ERROR_STOP=1`, wykonuje `SET ROLE gb_transform`, uruchamia SQL i na końcu `RESET ROLE`. Jeśli SQL przerwie się błędem, `psql` zwraca niezerowy kod i runner zgłasza niepowodzenie.

### Parametry runnera

| Parametr | Znaczenie | Domyślna wartość |
|---|---|---|
| `-Database` | nazwa bazy PostgreSQL | `PGDATABASE`, a następnie `gadgetbox_gb14_test` |
| `-RunIds` | udane `run_id` kanału `shop` dla `orders`, `order_lines` i `payments` | `5,8` |
| `-StatusRunIds` | udane `run_id` `shop/order_status_history`, w tym przyrostowe aktualizacje statusów | `5,8,11` |
| `-PsqlCommand` | nazwa polecenia lub lokalna ścieżka do `psql.exe` | `psql` |

## Dobór run_id

Wartości domyślne `RunIds=5,8` i `StatusRunIds=5,8,11` odnoszą się wyłącznie do referencyjnej bazy `gadgetbox_gb14_test`:

| Dostawa | `delivery_id` | `shop run_id` | Zawartość istotna dla GB-15 |
|---|---:|---:|---|
| 2026-10-31 | 3 | 5 | Zamówienia, pozycje, płatności i historia statusów |
| 2026-11-30 | 4 | 8 | Zamówienia, pozycje, płatności i historia statusów |
| 2026-12-01 | 5 | 11 | Wyłącznie aktualizacje historii statusów; brak nowych zamówień, pozycji i płatności |

W innym środowisku nie kopiuj tych ID bez weryfikacji. Odczytaj `run_ids.shop` z raportu importu GB-14 dla nagłówków/pozycji/płatności oraz zakres runów zawierających historię statusów dla tych zamówień — uwzględnij dostawy przyrostowe. Pełny zakres statusów musi obejmować zdarzenia od początku badanego okresu, a nie tylko najnowszy plik.

SQL kontroluje, czy każde unikatowe zamówienie `sale` z co najmniej jedną potwierdzoną płatnością w zadanym `RunIds` ma co najmniej jeden rekord historii statusów w `StatusRunIds`. Zamówienia bez potwierdzonej płatności są wykluczane z netto na podstawie samego braku płatności i nie wymagają historii statusów — ich brak nie blokuje obliczenia. Jeśli historii brakuje dla opłaconego zamówienia `sale`, skrypt kończy się wyjątkiem. Recenzent nadal musi potwierdzić, że `StatusRunIds` obejmuje wszystkie właściwe dostawy/przyrosty.

`run_id=11` w bazie referencyjnej nie jest źródłem nowych zamówień/pozycji/płatności — służy wyłącznie do uzupełnienia historii statusów. `run_id=1` nie był używany.

## Co robi SQL po poprawce QA

1. Wczytuje i waliduje zakres `run_ids` oraz `status_run_ids`.
2. Sprawdza, czy zakres zamówień nie jest pusty oraz czy każde unikatowe zamówienie `sale` z potwierdzoną płatnością ma historię statusów w zadanym zakresie. Nieopłacone zamówienia są wykluczane i nie wymagają historii.
3. Wyszukuje najwcześniejszą potwierdzoną płatność oraz najwcześniejsze zdarzenie `status_code='cancelled'`.
4. Gdy anulowanie nastąpiło przed pierwszą płatnością albo w tej samej chwili, wyklucza zamówienie z netto i zapisuje jawny wpis w `pg_temp.gb15_status_exception_result`.
5. Anulowanie po pierwszej potwierdzonej płatności nie usuwa pierwotnej sprzedaży.
6. Dla kwalifikujących się zamówień wylicza datę sprzedaży z pierwszej płatności w strefie `Europe/Warsaw`.
7. Odejmuje rabat produktowy, następnie dzieli rabat koszykowy proporcjonalnie do wartości pozycji po rabacie produktowym, metodą największych reszt do pełnych groszy.
8. Uzgadnia sumę netto pozycji z `order_net_pln` na poziomie zamówienia i agregatu.
9. Przerywa wykonanie, jeżeli końcowy wynik jest pusty — pusty zakres nie może wyglądać jak poprawne uzgodnienie 0,00 PLN.

Skrypt tworzy wyłącznie tabele tymczasowe w bieżącej sesji. Nie wykonuje `INSERT`, `UPDATE` ani `DELETE` na trwałych tabelach projektu.

## Regresyjny test kwalifikacji statusu

Po poprawce QA dodano test CTE oparty wyłącznie na `VALUES`:

```powershell
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" `
    -X -v ON_ERROR_STOP=1 `
    -d gadgetbox_gb14_test `
    -f .\etl\tests\GB15_status_qualification_test.sql
```

Dostosuj lokalizację `psql.exe` i nazwę bazy do swojego środowiska. Test obejmuje: anulowanie przed późniejszą płatnością, anulowanie po płatności, brak anulowania, brak płatności, identyczny timestamp oraz zamówienie typu `exchange`. Nie odczytuje ani nie modyfikuje trwałych tabel projektu.

## Wyniki i status weryfikacji

Przed poprawką QA (uruchomienie autora 21.12.2026) baza referencyjna zwróciła
1 673 zamówienia, 3 632 pozycje i 1 368 171,66 PLN netto, przy różnicy 0,00 PLN.
Niezależny tester potwierdził ten agregat dla badanej populacji, ale wykrył
błąd w dodatkowym przypadku anulowania przed późniejszą płatnością.

Po poprawce autor wykonał testy na PostgreSQL 17 (22.12.2026, commit
`83ee7fb`, [PR #15](https://github.com/projektWSZIB/GadgetBox/pull/15)).
Raport autora w Confluence dokumentuje 11/11 testów kwalifikacji statusów
PASS, 1 673 zamówienia, 3 632 pozycje, 1 368 171,66 PLN netto, różnicę
0,00 PLN i 0 wyjątków statusowych. Jest to wykonanie autora, nie niezależne
uruchomienie na środowisku QA.

Niezależny retest 23.12.2026 dla commita `4c9bfc1` potwierdził ten sam
agregat na źródłowych CSV (Python Decimal), 8/8 wskazań provenance oraz
poprawną regułę anulowania w CTE zaadaptowanych do SQLite. Wyniki 16
przypadków: 12 PASS w opisanych metodach, 3 BLOCKED, 1 N/A.
Nie uruchomiono oryginalnego SQL na PostgreSQL i nie testowano rzeczywistych
kont BI/RLS. Formalny odbiór oraz niezależny test PostgreSQL pozostają otwarte.

Poniższe pliki prototypu i historyczne CSV pochodzą z zatwierdzonego
PR #15 (head `4c9bfc1`, merge `8ea887d`). Włączenie ich w PR #14 nie
oznacza ponownego niezależnego wykonania na PostgreSQL.

## Jak odtworzyć dowód QA na PostgreSQL

Na nieprodukcyjnej instancji z udanym importem GB-14 odczytaj aktualne
identyfikatory przebiegów, porównaj je z raportem importu i upewnij się,
że uwzględniono wszystkie właściwe dostawy historii statusów. Poniższe
wartości dotyczą tylko bazy referencyjnej.

Z katalogu głównego repozytorium (PowerShell, połączenie libpq
skonfigurowane lokalnie):

```powershell
New-Item -ItemType Directory -Force data/gb15_qa | Out-Null
git rev-parse HEAD | Set-Content data/gb15_qa/commit.txt

& psql -X -v ON_ERROR_STOP=1 -d gadgetbox_gb14_test `
    -f etl/tests/GB15_status_qualification_test.sql 2>&1 |
    Tee-Object -FilePath data/gb15_qa/status_test.txt
$statusExit = $LASTEXITCODE
$statusExit | Set-Content data/gb15_qa/status_exit_code.txt
if ($statusExit -ne 0) { throw "GB-15: status test failed" }

& psql -X -v ON_ERROR_STOP=1 -d gadgetbox_gb14_test `
    -v "run_ids=5,8" -v "status_run_ids=5,8,11" `
    -c "SET ROLE gb_transform;" `
    -f etl/tests/GB15_sales_mart_prototype.sql `
    -c "RESET ROLE;" 2>&1 |
    Tee-Object -FilePath data/gb15_qa/demo_run.txt
$demoExit = $LASTEXITCODE
$demoExit | Set-Content data/gb15_qa/demo_exit_code.txt
if ($demoExit -ne 0) { throw "GB-15: demo failed" }
```

Porównaj liczności i kwoty per miesiąc oraz TOTAL z dowodami. Oczekuj
zera zamówień z różnicą, zera wyjątków w rzeczywistej populacji i
poprawnych kwot dla pary SKL-101379/SKL-101455 (179,97 PLN). Sprawdź
również przypadek remisu ułamkowych reszt dla SKL-101595: alokacje
4,91; 24,18; 4,01 PLN. W razie rozbieżności nie zaliczaj testu wyłącznie
na podstawie exit code 0.

Logi wskazane w raporcie autora (`gb15_status_test.log`,
`gb15_demo_run.log`) nie są dostępne w drzewie Git po merge PR #15.
Repozytorium ignoruje `*.log`. Nie zastępuj ich zrekonstruowanymi
lub niezweryfikowanymi logami. Po wykonaniu zachowaj zanonimizowane
wyniki, commit, identyfikatory dostaw i exit codes w artefakcie CI lub
w zatwierdzonym dowodzie QA (bez poświadczeń i PII). Dołącz dostępny
link do raportu testowego w Confluence.

## Dokumenty i dowody

Dokumentacja merytoryczna została przeniesiona do Confluence.
Poniższe linki zastępują usunięte pliki Markdown:

- [Raport odbiorowy](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/35913750/01_raport_odbiorowy_GB-15)
- [Raport testów i uzgodnienia](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/36044820/02_raport_testow_i_uzgodnienia)
- [Raport bezpieczeństwa i RLS](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/36012074/03_raport_bezpieczenstwa_RLS)
- [Macierz śledzenia wymagań](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/35848217/04_macierz_sledzenia)
- [Otwarta lista prac](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/36208656/05_otwarte_prace_przed_formalnym_zamknieciem)
- [Niezależny przegląd / checklista retestu](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/36175905/06_niezalezny_przeglad_GB15)
- [Instrukcja recenzenta end-to-end](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/36077639/07_przewodnik_recenzenta)
- [Raport QA 22.12.2026 autora](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/38076417/08_raport_QA_2026-12-22)
- [Niezależny raport testowy i retest 23.12.2026](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/36896769/Test+Demo+sprzeda+y+end-to-end)
- [Historyczny dowód wykonania SQL sprzed poprawki](https://github.com/mikolajmikolajczyk321-glitch/GadgetBox/blob/ff8d4d09e1e5d0ca0e3df3cf6e1cdfda697625dc/docs/evidence/execution_gb15_sql.md)

Dowody wersjonowane:

- [Miesięczne wyniki bazowe](../../docs/evidence/metrics_monthly.csv)
- [Pochodzenie próbki](../../docs/evidence/provenance_sample.csv)
- [Historyczna macierz autora](../../docs/evidence/test_matrix.csv)
- [Macierz QA z 22.12.2026 (historyczna)](../../docs/evidence/test_matrix_qa_2026-12-22.csv)
- [Wyniki niezależnego retestu z 23.12.2026](../../docs/evidence/gb15_qa_retest_2026-12-23.md)
- [Metadane importu GB-14](../evidence/gb14_import.json)
- [Przekazanie próbki kontrolnej GB-14](../GB-15-handoff.md)

## Diagnostyka

- `psql` not found: dodaj katalog `bin` instalacji PostgreSQL do `PATH` albo użyj `-PsqlCommand`.
- `password authentication failed`: sprawdź `PGHOST`, `PGPORT`, `PGUSER` i lokalną konfigurację hasła; nie umieszczaj hasła w poleceniu ani repozytorium.
- `permission denied to set role`: konto logowania nie ma uprawnienia do `SET ROLE gb_transform`.
- `permission denied for schema staging`: sprawdź, czy runner przełączył się na `gb_transform` i czy rola ma wymagane granty.
- brak historii statusu dla opłaconego zamówienia `sale`: rozszerz `-StatusRunIds` o właściwe dostawy/przyrosty statusów GB-14; nie wyłączaj kontroli kompletności bez analizy. Brak historii dla zamówienia bez potwierdzonej płatności nie blokuje obliczenia.
- pusty wynik albo brak próbki: sprawdź bazę, oba zakresy run IDs i raporty importu GB-14. Skrypt nie powinien zakończyć się sukcesem z pustym wynikiem.

Nie zapisuj poświadczeń, connection stringów z hasłami ani lokalnych plików `pgpass` w repozytorium.
