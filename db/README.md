# Baza GadgetBox (PostgreSQL 17)

Decyzja o technologii: [ADR-001](../docs/adr/ADR-001-silnik-bazy-postgresql-17.md). Dostęp prowadzącego: [docs/dostep-prowadzacego.md](../docs/dostep-prowadzacego.md).

## Uruchomienie na Windows

Wymagany PostgreSQL 17 (sprawdzono na 17.11) i Windows PowerShell 5.1 lub nowszy. W katalogu `db`:

```powershell
.\Uruchom-GadgetBox.ps1 -Action Start    # instancja 127.0.0.1:55432, baza gadgetbox_dev, migracje 001–013, dane demo, wszystkie testy
.\Uruchom-GadgetBox.ps1 -Action Report   # próbny raport GB-06 z wynikiem kontroli jakości
.\Uruchom-GadgetBox.ps1 -Action Check    # ponowne uruchomienie testów t_*.sql (-Verbose pokazuje pełny wynik)
.\Uruchom-GadgetBox.ps1 -Action Reset    # usuwa bazę i tworzy ją od nowa z danymi demo
.\Uruchom-GadgetBox.ps1 -Action Sql      # konsola psql (\q zamyka)
.\Uruchom-GadgetBox.ps1 -Action Stop     # zatrzymanie instancji projektu
```

Parametr `-Database` wskazuje inną bazę na tej samej instancji, na przykład `-Database gadgetbox_test`. Baza utworzona na modelu startowym z GB-06 albo przed poprawką lejka produktu z 14.12.2026 nie przejdzie na nowy model sama: `Start` to wykrywa i prosi o `Reset`.

Jeśli folder `bin` PostgreSQL jest w innym miejscu, podaj go w `-PostgresBin`. Katalog danych i `pgpass.conf` są w `%LOCALAPPDATA%\GadgetBox\PostgreSQL17`, poza repozytorium. Kolejne uruchomienie `Start` zachowuje dane, a dane demo wczytuje bez dublowania.

Komunikat `pg_ctl: inny serwer może być uruchomiony` po nieczystym zamknięciu komputera jest niegroźny: serwer i tak startuje.

## Sprawdzenie połączenia i schematów

Połączenie opisuje plik [`.env.example`](.env.example): adres, port, baza, użytkownik i ścieżka do pliku z hasłem. Samego hasła w nim nie ma. Skopiuj go jako `.env` (ten plik jest w `.gitignore`) i w razie potrzeby zmień wartości. W katalogu `db`, przy uruchomionej instancji:

```powershell
Copy-Item .env.example .env
Get-Content .env -Encoding UTF8 | Where-Object { $_ -match '^\w+=' } | ForEach-Object {
    $name, $value = $_ -split '=', 2
    Set-Item "env:$name" ([Environment]::ExpandEnvironmentVariables($value))
}
$psql = "$env:LOCALAPPDATA\GadgetBox\PostgreSQL17\runtime\pgsql\bin\psql.exe"   # albo C:\Program Files\PostgreSQL\17\bin\psql.exe
& $psql -X -w -P pager=off -f checks\schematy.sql
```

Zapytanie pokazuje trzy schematy, liczbę tabel i role, które mają do nich dostęp:

```text
 schemat | tabele |                      role_z_dostepem
---------+--------+------------------------------------------------------------
 staging |     47 | gb_loader, gb_transform
 core    |     38 | gb_transform
 mart    |     24 | gb_category_manager, gb_marketing, gb_reader, gb_transform
```

Import (GB-14) powinien działać z uprawnieniami roli `gb_loader`. Wystarczy odkomentować w `.env` linię `PGOPTIONS`. Rola zapisuje tylko staging. Test `t_gb13_schemat.sql` sprawdza, że może dodać próbny rekord i zamknąć przebieg, a nie może zmieniać ani usuwać wczytanych wierszy i nie ma dostępu do core.

## Układ katalogu

| Katalog | Zawartość |
| --- | --- |
| `migrations/` | zmiany schematu, wykonywane w kolejności nazw, idempotentne |
| `demo/` | syntetyczne dane demonstracyjne |
| `checks/` | testy i próbne raporty |

Skrypt `Uruchom-GadgetBox.ps1` musi być zapisany w UTF-8 z BOM, inaczej Windows PowerShell 5.1 źle odczyta polskie znaki.

## Model

Strefy, tabele, role i RLS opisuje [etap 6: projekt fizyczny](../docs/data-model/06-projekt-fizyczny.md), a reguły, kontrole jakości, dane demo i testy [etap 7: implementacja i testy](../docs/data-model/07-implementacja-i-testy.md).

| Migracja | Zawartość |
| --- | --- |
| `001`–`003` | strefy i role, rejestr ładowania, tabele staging odpowiadające plikom źródeł |
| `004`–`005` | model core i kalendarz dni roboczych |
| `006`–`007` | gwiazdy w mart, uprawnienia i RLS |
| `008` | funkcje dla transformacji i reguła paczek |
| `009` | poprawki po teście GB-09: dzień decyzji RMA, reguła B-16, EAN, status przy remisie, 18 kontroli jakości (`core.quality_check()`) |
| `010` | poprawki po reteście GB-09: korekta tylko do sprawy z `refund`, wyzwalacze B-16 i FR-08 sprawdzane przy `COMMIT` w dowolnej kolejności zmian, 25 kontroli jakości, rekordy `-1` dla nieznanej kampanii i przyczyny, blokada publikacji (`core.assert_quality()`) |
| `011` | poprawki po teście wykonawczym GB-09: kwota korekty płatności ze źródła, limit zwrotów pieniędzy pozycji przy `COMMIT`, sztuka liczona raz we wskaźnikach RMA, komplet faktu RMA, zgodność każdej tabeli mart z core wiersz po wierszu, terminowość wysyłki w funkcjach, indeks pozycji po zamówieniu, zapis paczek i korekt tylko przy `READ COMMITTED`, szybkie sprawdzanie limitów przy dużym ładowaniu, 43 kontrole jakości |
| `012` | rejestr wystąpień plików GB-14 (`staging.load_file_occurrence`), liczniki pominiętych kopii (`files_skipped`, `rows_skipped`) i właściciel przebiegu (`load_run.importer`) |
| `013` | GB-09, retest 27.12.2026: kontrole J-39 (liczba sztuk seryjnych na pozycji paczki) i J-40 (zgodne SKU i pozycja fizyczna sztuki i pozycji RMA) w `core.quality_check()`, bez zmian tabel |

Dane demo są syntetyczne. Zawierają zamówienie SKL-000123 z przykładu w etapie 4, zamówienie anulowane przed płatnością i zamówienie z marketplace z prowizją. Testy `t_*.sql` działają w transakcjach zakończonych `ROLLBACK` i nie zmieniają danych.
