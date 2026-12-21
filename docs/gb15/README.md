# GB-15 — prototyp sprzedaży netto

## Cel i zakres

Ten katalog opisuje prototyp GB-15 „Pierwsza sprzedaż w raporcie”. Prototyp oblicza sprzedaż netto dla danych kanału `shop` zaimportowanych do PostgreSQL przez GB-14. Nie jest pełnym dashboardem R-05: nie obejmuje jeszcze marketplace, porównania YoY ani planu sprzedaży.

## Zasada przenośności

W całej dokumentacji ścieżki plików zapisujemy **względnie do katalogu głównego repozytorium**. Nie wpisujemy ścieżek profili użytkowników, nazw kont Windows ani lokalizacji konkretnego komputera.

Główny plik wykonywalny:

`etl/tests/GB15_sales_mart_prototype.sql`

Wspólny skrypt uruchomieniowy:

`etl/tests/run_gb15_demo.ps1`

Raporty i dowody znajdują się w `docs/gb15/` oraz `docs/evidence/`.

## Wymagania wstępne

1. Repozytorium GadgetBox zostało sklonowane lub pobrane.
2. PostgreSQL działa, a baza testowa zawiera dane zaimportowane przez GB-14.
3. Polecenie `psql` jest dostępne w `PATH`. Jeżeli nie, przekaż lokalną ścieżkę do programu przez parametr `-PsqlCommand` — nie zapisuj jej w repozytorium.
4. Zmienne środowiskowe libpq (np. `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSFILE`) lub inna lokalna konfiguracja połączenia są ustawione dla danego użytkownika. Hasła i pliki haseł nie mogą trafiać do Git.
5. Używane konto logowania ma prawo wykonać `SET ROLE gb_transform`. Rola `gb_transform` nie musi mieć możliwości bezpośredniego logowania.
6. Konto ma dostęp do odczytu wymaganych tabel `staging.shop_orders`, `staging.shop_order_lines` i `staging.shop_payments` po przełączeniu na `gb_transform`.

## Uruchomienie na Windows / PowerShell

Polecenie można uruchomić z dowolnego bieżącego katalogu, o ile wywołujesz skrypt znajdujący się w klonie repozytorium. Skrypt sam rozpoznaje katalog repozytorium na podstawie swojej lokalizacji i buduje ścieżkę do SQL. Nie wymaga ręcznego wpisywania katalogu użytkownika.

Z katalogu głównego repozytorium:

```powershell
.\etl\tests\run_gb15_demo.ps1 -Database gadgetbox_gb14_test -RunIds 5,8
```

Z dowolnego katalogu wewnątrz repozytorium (gdy `git rev-parse` może odnaleźć katalog główny):

```powershell
$repo = (git rev-parse --show-toplevel).Trim()
& (Join-Path $repo 'etl\tests\run_gb15_demo.ps1') -Database gadgetbox_gb14_test -RunIds 5,8
```

Jeżeli `psql.exe` nie jest w `PATH`, podaj jego lokalizację tylko w wywołaniu:

```powershell
.\etl\tests\run_gb15_demo.ps1 `
    -Database gadgetbox_gb14_test `
    -RunIds 5,8 `
    -PsqlCommand 'C:\Program Files\PostgreSQL\17\bin\psql.exe'
```

Parametry:

| Parametr | Znaczenie | Domyślna wartość |
|---|---|---|
| `-Database` | nazwa bazy PostgreSQL; gdy pominięta, używana jest `PGDATABASE`, a następnie `gadgetbox_gb14_test` | `PGDATABASE` lub `gadgetbox_gb14_test` |
| `-RunIds` | udane `run_id` kanału `shop`, rozdzielone przecinkami | `5,8` |
| `-PsqlCommand` | nazwa polecenia lub lokalna ścieżka do `psql.exe` | `psql` |

## Dobór run_id

Wartości `5,8` odnoszą się do bazy testowej wykorzystanej przy przygotowaniu tego prototypu: dostawy 2026-10-31 (`run_id=5`) i 2026-11-30 (`run_id=8`). **Nie należy zakładać, że te identyfikatory będą takie same w innej bazie lub po ponownym imporcie.**

Dla innego środowiska odczytaj `run_ids.shop` z raportu importu GB-14 dla właściwych, poprawnie zaimportowanych dostaw i przekaż je przez `-RunIds`. `run_id=11` z dostawy 2026-12-01 w bazie referencyjnej zawiera wyłącznie aktualizacje historii statusów i nie jest wejściem dla tego obliczenia. Nie używaj `run_id=1` jako domyślnego źródła.

## Co robi skrypt SQL

- wybiera unikatowe zamówienia `sale` z potwierdzoną płatnością;
- wyznacza datę sprzedaży na podstawie pierwszej potwierdzonej płatności w `Europe/Warsaw`;
- pomija zamówienia bez potwierdzonej płatności;
- odejmuje rabat produktowy przed alokacją rabatu koszykowego;
- rozdziela rabat koszykowy proporcjonalnie, metodą największych reszt, do pełnych groszy;
- uzgadnia sumę netto pozycji z `order_net_pln` na poziomie zamówienia.

Skrypt tworzy wyłącznie tabelę tymczasową w bieżącej sesji PostgreSQL. Nie wykonuje `INSERT`, `UPDATE` ani `DELETE` na trwałych tabelach projektu. Runner ustawia `gb_transform` na czas wykonania i resetuje rolę przed zakończeniem.

## Oczekiwany wynik dla bazy referencyjnej

Dla `gadgetbox_gb14_test` i `run_ids=5,8` oczekiwany wynik to:

| Miara | Wynik |
|---|---:|
| Zamówienia | 1 673 |
| Pozycje | 3 632 |
| Sprzedaż netto | 1 368 171,66 PLN |
| Różnica uzgodnienia | 0,00 PLN |
| Zamówienia z rozbieżnością | 0 |

Inne środowiska lub inne `run_id` mogą zwrócić inne liczności i wartości. Kluczowym warunkiem jest poprawne uzgodnienie sum źródłowych z wyliczonymi dla użytej populacji.

## Dokumenty i dowody

- [Raport odbiorowy](01_raport_odbiorowy_GB-15.md)
- [Raport testów i uzgodnienia](02_raport_testow_i_uzgodnienia.md)
- [Raport bezpieczeństwa i RLS](03_raport_bezpieczenstwa_RLS.md)
- [Macierz śledzenia wymagań](04_macierz_sledzenia.md)
- [Otwarta lista prac przed formalnym zamknięciem](05_otwarte_prace_przed_formalnym_zamknieciem.md)
- [Niezależny przegląd techniczny](06_niezalezny_przeglad_GB15.md)
- [Dowód wykonania SQL](../evidence/execution_gb15_sql.md)
- [Miesięczne wyniki](../evidence/metrics_monthly.csv)
- [Pochodzenie próbki](../evidence/provenance_sample.csv)
- [Macierz testów](../evidence/test_matrix.csv)

## Diagnostyka

- `psql` not found: dodaj katalog `bin` instalacji PostgreSQL do `PATH` albo użyj `-PsqlCommand`.
- `permission denied to set role`: konto logowania nie ma uprawnienia do `SET ROLE gb_transform`; poproś administratora bazy o właściwą rolę, nie używaj superusera jako sposobu obejścia testu.
- `permission denied for schema staging`: sprawdź, czy runner przełączył się na `gb_transform` i czy rola ma wymagane granty.
- brak tabel lub wynik 0: sprawdź, czy połączono się z właściwą bazą i czy `RunIds` pochodzą z udanego raportu importu GB-14.

Nie zapisuj poświadczeń, connection stringów z hasłami ani lokalnych plików `pgpass` w repozytorium.
