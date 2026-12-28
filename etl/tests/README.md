# GB-15 — prototyp sprzedaży netto

## Cel i zakres

Prototyp GB-15 „Pierwsza sprzedaż w raporcie” oblicza sprzedaż netto dla kanału `shop` na danych
zaimportowanych do PostgreSQL przez GB-14. Wynik powstaje w tabelach tymczasowych bieżącej sesji
PostgreSQL.

Prototyp nie zapisuje wyniku do trwałej tabeli `mart`, nie publikuje modelu semantycznego i nie
tworzy dashboardu. Nie jest pełną realizacją R-05: nie obejmuje marketplace, porównania YoY ani
planu sprzedaży.

## Główne artefakty

- [SQL prototypu](GB15_sales_mart_prototype.sql)
- [Runner PowerShell](run_gb15_demo.ps1)
- [Regresyjny test kwalifikacji statusów](GB15_status_qualification_test.sql)

## Wymagania wstępne

1. Repozytorium GadgetBox jest sklonowane lub pobrane.
2. PostgreSQL działa, a wskazana baza zawiera dane staging zaimportowane przez GB-14.
3. `psql.exe` jest dostępne w `PATH` albo jego ścieżka jest podana przez `-PsqlCommand`.
4. Lokalna konfiguracja libpq jest ustawiona dla użytkownika, np. `PGHOST`, `PGPORT`, `PGUSER`,
   `PGDATABASE` i bezpieczny plik `PGPASSFILE`. Nie zapisuj haseł, tokenów ani plików poświadczeń w
   Git.
5. Konto logowania może wykonać `SET ROLE gb_transform`.
6. Rola `gb_transform` ma dostęp do odczytu tabel `staging.shop_orders`, `staging.shop_order_lines`,
   `staging.shop_payments` i `staging.shop_order_status_history`, a także prawo tworzenia tabel
   tymczasowych.

## Uruchomienie na Windows / PowerShell

Polecenia wykonuj z katalogu głównego repozytorium.

Jeżeli `psql.exe` znajduje się w `PATH`:

```powershell
.\etl\tests\run_gb15_demo.ps1 `
    -Database gadgetbox_gb14_test `
    -RunIds "5,8" `
    -StatusRunIds "5,8,11"
```

Jeżeli `psql.exe` nie znajduje się w `PATH`, podaj jego lokalizację:

```powershell
.\etl\tests\run_gb15_demo.ps1 `
    -Database gadgetbox_gb14_test `
    -RunIds "5,8" `
    -StatusRunIds "5,8,11" `
    -PsqlCommand "C:\Program Files\PostgreSQL\17\bin\psql.exe"
```

Runner sprawdza format parametrów i lokalizuje plik SQL względem własnego położenia. Uruchamia
`psql` z `ON_ERROR_STOP=1`, wykonuje `SET ROLE gb_transform`, uruchamia prototyp, a następnie
wykonuje `RESET ROLE`. Błąd SQL powoduje niezerowy kod zakończenia i zgłoszenie niepowodzenia
przez runner.

### Parametry runnera

| Parametr | Znaczenie | Wartość domyślna |
|---|---|---|
| `-Database` | Nazwa bazy PostgreSQL. | `PGDATABASE`, a następnie `gadgetbox_gb14_test` |
| `-RunIds` | Udane `run_id` kanału `shop` dla zamówień, pozycji i płatności. | `5,8` |
| `-StatusRunIds` | Udane `run_id` dla `shop_order_status_history`, w tym aktualizacje przyrostowe. | `5,8,11` |
| `-PsqlCommand` | Nazwa polecenia lub lokalna ścieżka do `psql.exe`. | `psql` |

## Dobór `run_id`

Wartości `RunIds=5,8` i `StatusRunIds=5,8,11` dotyczą wyłącznie referencyjnej bazy
`gadgetbox_gb14_test`.

| Dostawa | `delivery_id` | `shop run_id` | Zawartość istotna dla GB-15 |
|---|---:|---:|---|
| 2026-10-31 | 3 | 5 | Zamówienia, pozycje, płatności i historia statusów. |
| 2026-11-30 | 4 | 8 | Zamówienia, pozycje, płatności i historia statusów. |
| 2026-12-01 | 5 | 11 | Wyłącznie aktualizacje historii statusów; bez nowych zamówień, pozycji i płatności. |

W innym środowisku nie kopiuj tych identyfikatorów bez weryfikacji. Odczytaj `run_ids.shop` z
raportów importu GB-14 dla nagłówków, pozycji i płatności, a następnie ustal wszystkie runy
zawierające historię statusów dla badanych zamówień. Uwzględnij dostawy przyrostowe. Zakres historii
musi obejmować zdarzenia od początku badanego okresu, a nie tylko najnowszy plik.

SQL sprawdza, czy każde unikatowe zamówienie typu `sale` z co najmniej jedną potwierdzoną płatnością
w `RunIds` ma co najmniej jeden rekord historii statusów w `StatusRunIds`. Zamówienia bez
potwierdzonej płatności są wykluczane z netto i nie wymagają historii statusów. Brak historii dla
opłaconego zamówienia `sale` przerywa wykonanie. Recenzent powinien potwierdzić kompletność
przekazanego zakresu `StatusRunIds`.

W bazie referencyjnej `run_id=11` uzupełnia wyłącznie historię statusów. Nie jest źródłem nowych
zamówień, pozycji ani płatności. `run_id=1` nie był używany.

## Reguły obliczania

1. SQL waliduje zakres `run_ids` oraz `status_run_ids` i przerywa wykonanie dla pustego zakresu.
2. Dla unikatowych zamówień `sale` sprawdza pokrycie historii statusów, ale tylko wtedy, gdy
   istnieje co najmniej jedna potwierdzona płatność.
3. Wyznacza najwcześniejszą potwierdzoną płatność oraz najwcześniejsze zdarzenie
   `status_code='cancelled'`.
4. Anulowanie przed pierwszą potwierdzoną płatnością albo w tej samej chwili wyklucza zamówienie z
   netto i tworzy wpis w `pg_temp.gb15_status_exception_result`.
5. Anulowanie po pierwszej potwierdzonej płatności nie usuwa pierwotnej sprzedaży.
6. Data sprzedaży jest wyznaczana na podstawie pierwszej potwierdzonej płatności w strefie
   `Europe/Warsaw`.
7. Rabat produktowy jest odejmowany przed alokacją rabatu koszykowego. Rabat koszykowy jest dzielony
   proporcjonalnie do wartości pozycji po rabacie produktowym, metodą największych reszt do pełnych
   groszy.
8. Suma netto pozycji jest uzgadniana z `order_net_pln` na poziomie zamówienia i agregatu.
9. Pusty wynik nie może zostać uznany za poprawne uzgodnienie zerowej sprzedaży.

Prototyp tworzy wyłącznie tabele tymczasowe w bieżącej sesji. Nie wykonuje `INSERT`, `UPDATE` ani
`DELETE` na trwałych tabelach projektu.

## Regresyjny test kwalifikacji statusów

Test regresyjny wykorzystuje dane CTE/`VALUES` i obejmuje sześć przypadków reguł statusów oraz pięć
przypadków kontroli pokrycia historii. Nie odczytuje ani nie modyfikuje trwałych tabel projektu.

Uruchom go z katalogu głównego repozytorium:

```powershell
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" `
    -X -v ON_ERROR_STOP=1 `
    -d gadgetbox_gb14_test `
    -f .\etl\tests\GB15_status_qualification_test.sql
```

Dostosuj ścieżkę do `psql.exe` i nazwę bazy do swojego środowiska. Oczekiwany wynik to 11 wierszy
`PASS` oraz kod zakończenia `0`.

## Wyniki retestu autora po poprawce QA

Po poprawce QA autor odtworzył bazę `gadgetbox_gb14_test` z dostarczonego backupu na drugim
komputerze i ponownie wykonał test regresyjny oraz pełny runner. Wyniki tego wykonania:

- test kwalifikacji statusów: 6/6 `PASS`;
- kontrola pokrycia historii: 5/5 `PASS`;
- łącznie: 11/11 `PASS`;
- zamówienia: 1 673;
- pozycje: 3 632;
- sprzedaż netto: 1 368 171,66 PLN;
- różnica względem wartości źródłowych: 0,00 PLN;
- zamówienia z różnicą: 0;
- wyjątki statusowe w badanej populacji: 0;
- zamówienia wymagające wyjaśnienia: 0.

Miesięczne uzgodnienie:

| Miesiąc | Zamówienia | Pozycje | Sprzedaż netto |
|---|---:|---:|---:|
| 2026-08 | 382 | 802 | 262 971,96 PLN |
| 2026-09 | 387 | 832 | 300 147,80 PLN |
| 2026-10 | 376 | 833 | 366 086,51 PLN |
| 2026-11 | 528 | 1 165 | 438 965,39 PLN |
| **Razem** | **1 673** | **3 632** | **1 368 171,66 PLN** |

Rzeczywista próbka obejmuje cztery pozycje: `SKL-101379` = 57,80 PLN oraz `SKL-101455` = 122,17 PLN.
Razem: 179,97 PLN.

**Ograniczenie statusu:** są to wyniki wykonania autora, również po odtworzeniu bazy na drugim
komputerze. Nie zastępują niezależnego retestu recenzenta, weryfikacji rzeczywistych kont BI/RLS ani
formalnej akceptacji PO. Nie oznaczają formalnego zamknięcia GB-15.

## Dowody danych w repozytorium

Dokumentacja opisowa GB-15, raport odbiorowy, raporty QA i instrukcja recenzenta są utrzymywane w
Confluence. Nie są przechowywane w tym repozytorium. Poniższe pliki CSV pozostają częścią
repozytorium:

- [Miesięczne wyniki bazowe](../../docs/evidence/metrics_monthly.csv)
- [Pochodzenie próbki](../../docs/evidence/provenance_sample.csv)
- [Macierz testów](../../docs/evidence/test_matrix.csv)
- [Macierz QA z 22.12.2026](../../docs/evidence/test_matrix_qa_2026-12-22.csv)

## Diagnostyka

- `psql` not found: dodaj katalog `bin` instalacji PostgreSQL do `PATH` albo użyj `-PsqlCommand`.
- `password authentication failed`: sprawdź `PGHOST`, `PGPORT`, `PGUSER` i lokalną konfigurację
  hasła. Nie umieszczaj hasła w poleceniu ani repozytorium.
- `database does not exist`: sprawdź, czy wskazana baza została utworzona lub odtworzona z backupu i
  czy łączysz się z właściwym hostem oraz portem.
- `permission denied to set role`: konto logowania nie ma uprawnienia do `SET ROLE gb_transform`.
- `permission denied for schema staging`: sprawdź, czy runner przełączył się na `gb_transform` i czy
  ta rola ma wymagane granty.
- brak historii statusu dla opłaconego zamówienia `sale`: zweryfikuj i rozszerz `-StatusRunIds` o
  właściwe dostawy i przyrosty GB-14. Nie wyłączaj kontroli kompletności bez analizy.
- pusty wynik albo brak próbki: sprawdź bazę, oba zakresy run IDs i raporty importu GB-14. Skrypt
  nie powinien zakończyć się sukcesem z pustym wynikiem.

Nie zapisuj poświadczeń, connection stringów zawierających hasła ani lokalnych plików `pgpass` w
repozytorium.
