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

## Wynik bazowy i status poprawki

Przed poprawką QA (uruchomienie autora 21.12.2026) baza referencyjna zwróciła 1 673 zamówienia, 3 632 pozycje i 1 368 171,66 PLN, przy różnicy 0,00 PLN. Niezależny tester potwierdził ten agregat dla badanej populacji, ale wykrył błąd w dodatkowym przypadku anulowanie-przed-późniejszą-płatnością.

**Poprawka SQL po QA jest przygotowana, ale nie została jeszcze uruchomiona na referencyjnej bazie PostgreSQL.** Wartości bazowych nie wolno traktować jako wyniku nowej wersji. Po zastosowaniu patcha zachowaj pełny log, sprawdź licznik wyjątków statusowych i porównaj cały wynik z raportem QA. Dopiero wtedy zaktualizuj raporty i zamknij/otwórz defekty na podstawie retestu.

## Dokumenty i dowody

- [Raport odbiorowy](01_raport_odbiorowy_GB-15.md)
- [Raport testów i uzgodnienia](02_raport_testow_i_uzgodnienia.md)
- [Raport bezpieczeństwa i RLS](03_raport_bezpieczenstwa_RLS.md)
- [Macierz śledzenia wymagań](04_macierz_sledzenia.md)
- [Otwarta lista prac](05_otwarte_prace_przed_formalnym_zamknieciem.md)
- [Niezależny przegląd / checklista retestu](06_niezalezny_przeglad_GB15.md)
- [Instrukcja recenzenta end-to-end](07_instrukcja_recenzenta_end_to_end.md)
- [Raport QA 22.12.2026](08_raport_QA_2026-12-22.md)
- [Historyczny dowód wykonania SQL](../evidence/execution_gb15_sql.md)
- [Miesięczne wyniki bazowe](../evidence/metrics_monthly.csv)
- [Pochodzenie próbki](../evidence/provenance_sample.csv)
- [Macierz QA](../evidence/test_matrix_qa_2026-12-22.csv)

## Diagnostyka

- `psql` not found: dodaj katalog `bin` instalacji PostgreSQL do `PATH` albo użyj `-PsqlCommand`.
- `password authentication failed`: sprawdź `PGHOST`, `PGPORT`, `PGUSER` i lokalną konfigurację hasła; nie umieszczaj hasła w poleceniu ani repozytorium.
- `permission denied to set role`: konto logowania nie ma uprawnienia do `SET ROLE gb_transform`.
- `permission denied for schema staging`: sprawdź, czy runner przełączył się na `gb_transform` i czy rola ma wymagane granty.
- brak historii statusu dla opłaconego zamówienia `sale`: rozszerz `-StatusRunIds` o właściwe dostawy/przyrosty statusów GB-14; nie wyłączaj kontroli kompletności bez analizy. Brak historii dla zamówienia bez potwierdzonej płatności nie blokuje obliczenia.
- pusty wynik albo brak próbki: sprawdź bazę, oba zakresy run IDs i raporty importu GB-14. Skrypt nie powinien zakończyć się sukcesem z pustym wynikiem.

Nie zapisuj poświadczeń, connection stringów z hasłami ani lokalnych plików `pgpass` w repozytorium.
