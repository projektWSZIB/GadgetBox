# GB-15 — przewodnik recenzenta end-to-end

| Atrybut | Wartość |
|---|---|
| Cel | Wyjaśnienie przepływu danych, reguł obliczania sprzedaży netto, odtworzenia wyniku i ograniczeń prototypu |
| Bazowy commit kodu prototypu i runnera przed QA | `d92c652` (`GB-15 make sales prototype runner portable`) |
| Wersja oceniona przez QA 22.12.2026 | `ff8d4d0` (pełny hash w raporcie QA) |
| Poprawka po QA | Patch przygotowany; nowy commit i retest PostgreSQL oczekują |
| Środowisko, na którym potwierdzono wykonanie | `gadgetbox_gb14_test`, PostgreSQL na porcie `55432` |
| Dane źródłowe | GB-10 Generator `1.3.0`, `synthetic=true`, seed `20261201` |
| Status | Instrukcja dla recenzenta; sama w sobie nie jest wynikiem niezależnego przeglądu ani akceptacją PO |

> **Najważniejsze rozgraniczenie:** obecny GB-15 jest odtwarzalnym prototypem obliczenia sprzedaży netto wykonywanym na tabelach `staging`. Wynik jest tworzony w tymczasowej tabeli sesji PostgreSQL. Ten skrypt nie zapisuje wyniku do trwałej tabeli `mart`, nie publikuje modelu semantycznego i nie tworzy dashboardu. Test RLS opisany dalej jest odrębnym testem istniejącej warstwy `mart`.

## 1. Co recenzent ma ocenić

GB-15 „Pierwsza sprzedaż w raporcie” ma pokazać, że można przejść od syntetycznych plików dostawy GB-10, przez import GB-14 do PostgreSQL, do powtarzalnego obliczenia sprzedaży netto i uzgodnić wynik z kwotami źródłowymi.

Recenzent powinien zweryfikować cztery zagadnienia:

1. **Pochodzenie danych:** czy użyte rekordy pochodzą z rzeczywiście zaimportowanych dostaw GB-10 i czy da się je powiązać z manifestem, plikami oraz wierszami CSV.
2. **Semantykę KPI:** czy kwalifikacja zamówień, data sprzedaży oraz rozdział rabatu koszykowego odpowiadają przyjętym regułom.
3. **Uzgodnienie:** czy suma netto obliczona z pozycji zgadza się z `order_net_pln` na poziomie każdego zamówienia i agregatu.
4. **Granice dostępu i zakres:** czy role mają oczekiwane uprawnienia oraz czy dokumentacja nie przedstawia prototypu jako ukończonego dashboardu R-05.

Przegląd powinien wykonać ktoś inny niż autor implementacji. Recenzent samodzielnie zaznacza wyniki w `docs/gb15/06_niezalezny_przeglad_GB15.md` jako `PASS`, `FAIL`, `BLOCKED` albo `N/A`, wraz z komentarzem i dowodem.

## 2. Przepływ danych — od GB-10 do wyniku GB-15

```mermaid
flowchart TD
    A[GB-10 Generator 1.3.0\nCSV + manifest.json] --> B[GB-14 importer\nwalidacja dostawy]
    B --> C[PostgreSQL staging\nshop_orders / shop_order_lines / shop_payments]
    B --> D[Metadane importu\ndelivery / load_run / load_file\nrun_id / load_file_id / row_no]
    C --> E[GB-15 SQL\nrola gb_transform]
    E --> F[TEMP TABLE\ngb15_sales_line_result]
    F --> G[Uzgodnienie miesięczne i całkowite\npróbka rzeczywista]
    G --> H[Log wykonania i evidence]
    I[Osobny test bezpieczeństwa] --> J[Istniejąca warstwa mart\ndim_product / fact_sales_line]
    J --> K[Test RLS i separacji staging/core]
```

Schemat pokazuje rzeczywisty zakres. Strzałka do `mart` nie oznacza, że SQL GB-15 publikuje do tej warstwy — test RLS jest niezależny od tworzenia `gb15_sales_line_result`.

### 2.1 GB-10 — generator danych

GB-10 udostępnia syntetyczne dostawy w postaci plików CSV i `manifest.json`. Manifest opisuje dostawę i pliki: m.in. dzień danych, generator i wersję, liczbę wierszy oraz sumy SHA-256. Dane użyte w prototypie pochodzą z GB-10 Generator `1.3.0`, seed `20261201`, z oznaczeniem `synthetic=true`.

Ważne: są to dane syntetyczne, ale nie są ręcznie dopisanymi rekordami demonstracyjnymi w bazie. Do obliczenia wykorzystano rekordy z dostaw zaimportowanych przez GB-14.

### 2.2 GB-14 — import do PostgreSQL

GB-14 odczytuje dostawę na podstawie manifestu. Zgodnie z README importera:

- jeden manifest jest traktowany jako atomowa dostawa;
- importer sprawdza SHA-256, liczności, nagłówki i poprawność danych;
- techniczne odrzucenia są rejestrowane w logu odrzuceń zgodnie z katalogiem T-01–T-07;
- wiersze przyjęte do staging zachowują klucze źródłowe i metadane `run_id`, `load_file_id`, `row_no`;
- importer zapisuje raport dostawy i nie wykonuje transformacji biznesowej ani publikacji do mart;
- ponowne użycie identycznego manifestu lub pliku o tym samym hash jest obsługiwane przez mechanizm pomijania duplikatów. Gdy kompletność dostawy wymaga wyjaśnienia, raport może wskazać `completeness_requires_review`.

Importer działa z rolą `gb_loader`. To inna odpowiedzialność niż rola transformacyjna `gb_transform`, z której uruchamiany jest prototyp GB-15.

Dla tego przeglądu istotne jest rozróżnienie: GB-14 waliduje i ładuje dane technicznie do `staging`; reguły KPI i obliczenia sprzedaży netto są przedmiotem GB-15.

### 2.3 PostgreSQL — tabele używane przez prototyp

SQL GB-15 czyta trzy tabele staging:

| Tabela | Rola w obliczeniu |
|---|---|
| `staging.shop_orders` | nagłówek zamówienia, typ, `order_net_pln`, rabat koszykowy, `run_id` |
| `staging.shop_order_lines` | pozycje, ilość, cena netto, rabat produktowy, numer pozycji i oferta |
| `staging.shop_payments` | potwierdzenia płatności i czas pierwszego potwierdzenia |

Historia statusów jest przechowywana w `staging.shop_order_status_history`. Raport QA 22.12.2026 wykazał, że poprzednia wersja SQL nie łączyła tej tabeli i przez to błędnie zaliczała kontrolne zamówienie anulowane przed późniejszą płatnością. Patch po QA dodaje odczyt historii statusów i odrębny parametr `status_run_ids`. Dla bazy referencyjnej obejmuje on `5,8,11`; `run_id=11` zawiera wyłącznie aktualizacje statusów.

Metadane dostawy i plików służą do wykazania pochodzenia danych. W tym pakiecie wykorzystano identyfikatory `delivery_id`, `run_id`, `load_file_id`, numer wiersza CSV i skróty SHA-256. Metadane nie są składnikiem wzoru sprzedaży netto.

## 3. Które dostawy i `run_id` zostały użyte

Identyfikatory `run_id` są nadawane przez konkretną bazę podczas importu. Nie należy zakładać, że na innym środowisku będą takie same. Dla bazy referencyjnej `gadgetbox_gb14_test` potwierdzono:

| Data dostawy | `delivery_id` | shop `run_id` | Dane shop istotne dla prototypu | Zastosowanie |
|---|---:|---:|---|---|
| 2026-10-31 | 3 | 5 | orders: 1 217 odczytanych, 1 212 przyjętych, 5 odrzuconych; order lines: 2 622; payments: 1 146 | agregat sprzedaży |
| 2026-11-30 | 4 | 8 | orders: 549; order lines: 1 210; payments: 528 | agregat i próbka rzeczywista |
| 2026-12-01 | 5 | 11 | aktualizacje historii statusów; brak nowych zamówień, pozycji i płatności w tym zakresie | diagnostyka statusów, nie wejście do obliczenia sprzedaży |

W bazie referencyjnej zakres wejściowy dla nagłówków/pozycji/płatności to `RunIds=5,8`, a zakres historii statusów to `StatusRunIds=5,8,11`. `run_id=11` nie jest wejściem dla zamówień/pozycji/płatności; zawiera przyrostowe aktualizacje statusów. Dostawa z 2026-12-01 wymagała przeglądu kompletności z powodu powtarzających się hashy (`completeness_requires_review=true`), ale jej historia statusów jest potrzebna do sprawdzenia sekwencji zdarzeń. `run_id=1` nie był używany.

Przy odtwarzaniu na innej bazie recenzent powinien odczytać zakresy z raportów importu GB-14: `run_ids.shop` dla `orders`, `order_lines` i `payments`, a oddzielnie wszystkie runy zawierające historię statusów i aktualizacje dla tych zamówień. Nie należy bezrefleksyjnie kopiować `5,8` i `5,8,11` do innego środowiska.

## 4. Pochodzenie próbki rzeczywistej

Próbka kontrolna składa się z dwóch zamówień o tej samej dacie pierwszej potwierdzonej płatności — 2026-11-17:

| Zamówienie | `run_id` | `delivery_id` | Liczba pozycji | `order_net_pln` |
|---|---:|---:|---:|---:|
| `SKL-101379` | 8 | 4 | 2 | 57,80 PLN |
| `SKL-101455` | 8 | 4 | 2 | 122,17 PLN |
| **Razem** | | | **4** | **179,97 PLN** |

Manifest dostawy z 2026-11-30:

`2f5e455f5e7bf93cca4048c579e70a512a06fcac06edf8f85cb55efb246856b3`

Skróty SHA-256 plików źródłowych:

| Plik | `load_file_id` | Wiersze CSV wykorzystane w próbce | SHA-256 |
|---|---:|---|---|
| `shop/orders.csv` | 49 | 179, 255 | `70922b0928fb81bd6a7ca94f35bfee8bf3bfb28911c50e314e3c7db43b12e19d` |
| `shop/order_lines.csv` | 47 | 371, 372, 539, 540 | `a14c14cb5586d78f567057d95f824426d743f6710593a0f8e67f8f569302b2f7` |
| `shop/payments.csv` | 50 | 199, 269 | `db9b608981ac8be46e53aa3716f3a0dd65c68b642d59268cebd5b0ef01dac6b8` |

Pliki zostały porównane bajtowo z zapisanymi hashami importu. Wybrane rekordy CSV odczytane przez PowerShell `Import-Csv` odpowiadały wartościom przechowanym w `staging`.

W repozytorium źródłowym pliki tej dostawy odnaleziono w katalogu względnym:

`GB-10_generator/dane_sample/dostawy/2026-11-30/`

W innym klonie ścieżka może się różnić. Recenzent ma znaleźć dostawę po `manifest.json` i dacie, nie używać ścieżki absolutnej z komputera autora.

**179,97 PLN to rzeczywista próbka.** Nie należy jej zaokrąglać ani „dopasowywać” do 180,00 PLN.

## 5. Jak działa obliczenie w GB-15

Główny kod znajduje się w `etl/tests/GB15_sales_mart_prototype.sql`. Został podzielony na CTE, z których każde wykonuje jeden etap:

| Etap SQL | Co robi |
|---|---|
| `params` | odczytuje tablice `run_ids` i `status_run_ids` z tymczasowej tabeli parametrów |
| `selected_orders` | pobiera nagłówki z wybranych runów i usuwa rekordy bez `order_number` |
| `unique_sale_orders` | grupuje po `order_number`; zostawia wyłącznie rekordy występujące jeden raz i typu `sale` |
| `first_payments` | znajduje najwcześniejszy niepusty `confirmed_at` dla zamówienia w wybranych runach |
| `first_cancellations` / `gb15_status_exception_result` | odczytuje najwcześniejsze zdarzenie `cancelled`; zapisuje przypadki anulowania przed lub w chwili pierwszej płatności jako wyjątki |
| `paid_orders` | łączy unikatowe zamówienia z potwierdzoną płatnością, wyklucza wyjątki statusowe i wyznacza datę sprzedaży |
| `line_base` | łączy nagłówki z pozycjami w ramach tego samego `run_id`; odejmuje rabat produktowy |
| `line_totals` | sumuje bazę netto pozycji w zamówieniu |
| `raw_allocations` | wylicza proporcjonalny, niezaokrąglony przydział rabatu koszykowego w groszach |
| `floored_allocations` | obcina przydziały do pełnych groszy i wylicza reszty ułamkowe |
| `ranked_allocations` | szereguje pozycje według reszty ułamkowej; przy remisie rozstrzyga `line_no` rosnąco |
| `allocated_lines` | rozdaje pozostałe grosze i oblicza wartość netto pozycji |

### 5.1 Kwalifikacja zamówienia i data sprzedaży

Do obliczenia trafia zamówienie, które:

- ma niepusty `order_number`;
- występuje dokładnie jeden raz w wybranym zbiorze `run_id` dla zamówień;
- ma `order_type = 'sale'`;
- ma co najmniej jedną potwierdzoną płatność (`confirmed_at IS NOT NULL`);
- nie ma zdarzenia `status_code='cancelled'` przed pierwszą potwierdzoną płatnością ani z identycznym timestampem.

Data sprzedaży to lokalna data najwcześniejszego potwierdzenia płatności:

```sql
(first_confirmed_at AT TIME ZONE 'Europe/Warsaw')::date
```

Reguły statusowe po poprawce QA:

- anulowanie przed pierwszą potwierdzoną płatnością — wyklucz zamówienie z netto;
- anulowanie i pierwsza płatność z identycznym timestampem — wyklucz zamówienie i oznacz jako niejednoznaczną sekwencję;
- jeżeli po anulowaniu wystąpi późniejsza płatność, nie zaliczaj jej jako sprzedaży; pokaż zamówienie w `pg_temp.gb15_status_exception_result`;
- anulowanie po pierwszej potwierdzonej płatności — zachowaj sprzedaż w dacie pierwszej płatności;
- brak potwierdzonej płatności — zamówienie nie trafia do sprzedaży.

W bazie referencyjnej `run_id=5,8` wskazują orders/lines/payments, a `status_run_ids=5,8,11` obejmuje historię statusów. `run_id=11` zawiera aktualizacje statusów, nie nowe zamówienia/pozycje/płatności. W innym środowisku należy odczytać oba zakresy z raportu GB-14. Kontrola kompletności historii dotyczy tylko unikatowych zamówień `sale` z potwierdzoną płatnością. Zamówienia bez potwierdzonej płatności są wykluczane z netto i nie wymagają historii statusów; brak historii dla takich zamówień nie może blokować obliczenia.

**Ważne:** raport QA z 22.12.2026 potwierdził błąd w starej wersji — SQL nie odczytywał historii statusów. Patch dodaje tę logikę, ale pozostaje niezweryfikowany na PostgreSQL do czasu ponownego uruchomienia na referencyjnej bazie.

### 5.2 Podstawa wartości pozycji

Dla każdej pozycji obliczana jest wartość po rabacie produktowym, ale przed rabatem koszykowym:

\[
B_i = quantity_i \times unit\_price\_net_i - product\_discount_i
\]

Suma dla całego zamówienia:

\[
B = \sum_i B_i
\]

Rabat koszykowy jest dzielony proporcjonalnie do udziału pozycji w tej sumie:

\[
R_i = R_k \times \frac{B_i}{B}
\]

gdzie `R_k` oznacza całkowity rabat koszykowy, a `R_i` jego część przypisaną pozycji.

### 5.3 Zaokrąglanie — metoda największych reszt

Ponieważ wynik ma być zapisany w groszach, SQL:

1. przelicza surowy udział rabatu na grosze;
2. pobiera część całkowitą przez `FLOOR`;
3. oblicza resztę ułamkową każdej pozycji;
4. ustala liczbę brakujących groszy jako rabat koszykowy w groszach minus sumę wartości po `FLOOR`;
5. przydziela brakujące grosze po jednym pozycjom z największą resztą ułamkową;
6. przy remisie używa `line_no` rosnąco jako rozstrzygnięcia;
7. oblicza netto pozycji po odjęciu przydzielonego rabatu.

W efekcie suma przydzielonych rabatów pozycji odpowiada kwocie rabatu koszykowego wyrażonej w groszach, a suma netto linii może być porównana z `order_net_pln`.

### 5.4 Uzgodnienie

Na poziomie zamówienia SQL sumuje `line_net_pln` i porównuje z `order_net_pln`. Następnie prezentuje miesięcznie i łącznie:

- liczbę zamówień;
- liczbę pozycji;
- wartość źródłową;
- wartość obliczoną z pozycji;
- różnicę uzgodnienia;
- liczbę zamówień z różnicą.

Lista zamówień wymagających wyjaśnienia ma zwrócić zero wierszy.

**Punkt do oceny biznesowej:** skrypt oblicza wartość z pozycji i nie dodaje pola kosztu dostawy do wartości linii. Recenzent powinien potwierdzić w obowiązującej definicji KPI, czy koszt dostawy ma być poza tą miarą sprzedaży netto. Dla pokazanej próbki suma linii uzgadnia się z `order_net_pln`.

## 6. Historyczny wynik bazowy z 21.12.2026 — przed poprawką QA

Historyczne wykonanie autora dla `run_id=5,8` w bazie `gadgetbox_gb14_test` zwróciło:

| Miesiąc | Zamówienia | Pozycje | Netto źródłowe | Netto obliczone | Różnica |
|---|---:|---:|---:|---:|---:|
| 2026-08 | 382 | 802 | 262 971,96 PLN | 262 971,96 PLN | 0,00 PLN |
| 2026-09 | 387 | 832 | 300 147,80 PLN | 300 147,80 PLN | 0,00 PLN |
| 2026-10 | 376 | 833 | 366 086,51 PLN | 366 086,51 PLN | 0,00 PLN |
| 2026-11 | 528 | 1 165 | 438 965,39 PLN | 438 965,39 PLN | 0,00 PLN |
| **Razem** | **1 673** | **3 632** | **1 368 171,66 PLN** | **1 368 171,66 PLN** | **0,00 PLN** |

Nie wykryto żadnego zamówienia z różnicą. Okres sprzedaży: 2026-08-01–2026-11-30. To wynik wersji sprzed poprawki historii statusów i nie jest dowodem wykonania SQL po QA. Nowy wynik musi zostać potwierdzony osobnym logiem PostgreSQL.

### 6.1 Wynik próbki rzeczywistej

| Zamówienie | Pozycja | Netto przed rabatem koszykowym | Przydzielony rabat koszykowy | Netto pozycji |
|---|---:|---:|---:|---:|
| `SKL-101379` | 1 | 35,77 PLN | 3,58 PLN | 32,19 PLN |
| `SKL-101379` | 2 | 28,45 PLN | 2,84 PLN | 25,61 PLN |
| **Suma `SKL-101379`** | | **64,22 PLN** | **6,42 PLN** | **57,80 PLN** |
| `SKL-101455` | 1 | 60,15 PLN | 6,02 PLN | 54,13 PLN |
| `SKL-101455` | 2 | 75,60 PLN | 7,56 PLN | 68,04 PLN |
| **Suma `SKL-101455`** | | **135,75 PLN** | **13,58 PLN** | **122,17 PLN** |
| **Łącznie** | **4** | **199,97 PLN** | **20,00 PLN** | **179,97 PLN** |

## 7. Scenariusze testowe — nie mylić różnych próbek

| Scenariusz | Oczekiwanie | Wynik zapisany w raporcie QA |
|---|---|---|
| `REF-02-180` | 2 zamówienia, 3 pozycje (40 + 60 PLN oraz 80 PLN), 180,00 PLN i jeden dzień sprzedaży | 2 zamówienia, 3 pozycje, 180,00 PLN — PASS |
| Rzeczywista para GB-10 | zgodność z CSV i nagłówkami | 57,80 + 122,17 = 179,97 PLN — PASS |
| `SKL-100023`, anulowanie przed płatnością bez późniejszej płatności | wykluczenie z przychodu | brak potwierdzonej płatności; anulowanie; wykluczenie — PASS |
| `SKL-100010`, anulowanie po płatności | zachowanie pierwotnej sprzedaży | sprzedaż pozostaje w dacie 2026-08-01 — PASS |
| `SKL-000123`, zamówienie wielopozycyjne | suma pozycji ma uzgadniać się z nagłówkiem | 2 pozycje po 90,00 PLN; razem 180,00 PLN — PASS |
| TC-10, anulowanie przed późniejszą płatnością | wykluczenie z netto i jawny wyjątek | stary SQL zwracał 1 zamówienie / 80 PLN — FAIL, DEF-GB15-02 / Major |
| RZ-01 — nieznana oferta bez płatności | nie kwalifikuje się do sprzedaży | oferta `OFERTA-NIEZNANA-1`, brak płatności — poza sprzedażą |
| RZ-02 — rozpoznany SKU bez kosztu | opłacone pozycje pozostają w sprzedaży netto | 5 opłaconych pozycji SKU `GLO-GAD-00124-STD`; dokumentacja wymagała rozdzielenia kontroli — DEF-GB15-04 / Minor |

`REF-02-180` jest osobnym testem logicznym wykonanym jako zapytanie z wartościami kontrolnymi. Nie jest rekordem zaimportowanym do staging i nie jest rzeczywistą parą zamówień. Rzeczywista para ma 179,97 PLN.

## 8. Uruchomienie prototypu przez recenzenta

### 8.1 Wymagania

- Klon repozytorium GadgetBox z kodem prototypu i runnerem.
- Dostęp do testowej bazy PostgreSQL z załadowanymi odpowiednimi dostawami GB-14.
- Klient `psql` dostępny w `PATH` albo jego lokalna ścieżka podana przez `-PsqlCommand`.
- Konto logowania, które ma prawo wykonać `SET ROLE gb_transform`.
- Znajomość właściwych `run_ids.shop` z raportu GB-14.

Nie umieszczaj hasła, pliku `pgpass.conf` ani prywatnych ścieżek do poświadczeń w Git, logu ani materiale przekazywanym recenzentom.

### 8.2 Konfiguracja przykładowego środowiska referencyjnego

W PowerShellu ustaw parametry połączenia zgodne z własną instancją. Poniższe wartości odpowiadają środowisku, na którym wykonywano prototyp:

```powershell
$env:PGHOST = 'localhost'
$env:PGPORT = '55432'
$env:PGUSER = 'gadgetbox_admin'
$env:PGCLIENTENCODING = 'UTF8'
```

Hasło podaj przez skonfigurowany lokalny mechanizm PostgreSQL (np. `PGPASSFILE`) lub monit `psql`. Nie zapisuj go w poleceniu ani w repozytorium.

### 8.3 Polecenie

Z katalogu głównego repozytorium:

```powershell
.\etl\tests\run_gb15_demo.ps1 -Database gadgetbox_gb14_test -RunIds "5,8" -StatusRunIds "5,8,11" -PsqlCommand "C:\Program Files\PostgreSQL\17\bin\psql.exe"
```

Jeżeli `psql` jest w `PATH`, można pominąć parametr `-PsqlCommand`:

```powershell
.\etl\tests\run_gb15_demo.ps1 -Database gadgetbox_gb14_test -RunIds "5,8" -StatusRunIds "5,8,11"
```

Ważne: ujmij obie listy ID w cudzysłowy. Runner sprawdza format `RunIds` oraz `StatusRunIds`, rozpoznaje katalog repozytorium na podstawie położenia własnego pliku i przekazuje `run_ids` oraz `status_run_ids` do SQL. Następnie w tej samej sesji `psql` wykonuje `SET ROLE gb_transform`, uruchamia plik SQL i wykonuje `RESET ROLE`. SQL przerywa wykonanie, jeżeli zakres orders jest pusty, opłacone unikatowe zamówienie `sale` nie ma historii statusu w podanym zakresie albo końcowa tabela sprzedaży jest pusta. Nieopłacone zamówienia są wykluczane i nie wymagają historii statusów.

Runner nie zapisuje poświadczeń. Parametry połączenia odczytuje z lokalnego środowiska libpq (`PGHOST`, `PGPORT`, `PGUSER`, `PGPASSFILE` i pozostałe).

### 8.4 Oczekiwany rezultat

Na referencyjnej bazie, po poprawce SQL i dla `RunIds=5,8` oraz `StatusRunIds=5,8,11`, należy zweryfikować:

- komunikatu o wykonywaniu jako `gb_transform`;
- liczbę wierszy tymczasowego wyniku (bazowo było to 3 632; retest ma potwierdzić wartość po poprawce);
- miesięczne sumy i uzgodnienie z wartościami źródłowymi; wartości z sekcji 6 są wyłącznie wynikiem historycznym;
- pustej listy zamówień z różnicami;
- zera sprzecznych sekwencji anulowanie/płatność w rzeczywistej populacji (licznik `status_exceptions_count=0`);
- czterech pozycji próbki `SKL-101379` i `SKL-101455`;
- końcowego komunikatu `GB-15: wykonanie zakonczone poprawnie.`

Przy pierwszym uruchomieniu może wystąpić:

```text
NOTICE: schema "pg_temp" does not exist, skipping
```

To informacja, że w nowej sesji nie było wcześniejszej tabeli tymczasowej do usunięcia. Sama w sobie nie jest błędem. Jeżeli polskie komunikaty są wyświetlane z błędnym kodowaniem, sprawdź ustawienie `PGCLIENTENCODING=UTF8` i kodowanie konsoli.

### 8.5 Co robi runner, a czego nie robi

`etl/tests/run_gb15_demo.ps1`:

- wyznacza katalog repozytorium względem własnej lokalizacji;
- sprawdza obecność pliku SQL i polecenia `psql`;
- sprawdza format `RunIds` i `StatusRunIds`;
- przekazuje bazę, `run_ids` oraz `status_run_ids`;
- ustawia rolę `gb_transform` na czas wykonania;
- zwraca błąd, gdy `psql` zakończy się kodem różnym od zera.

Nie tworzy bazy, nie uruchamia migracji, nie importuje plików GB-10 i nie nadaje uprawnień. Zakłada, że baza i dane staging są już przygotowane przez wcześniejsze etapy.

## 9. Dostęp i RLS — co zostało sprawdzone

Test bezpieczeństwa jest opisany w `docs/gb15/03_raport_bezpieczenstwa_RLS.md` i dotyczył odrębnej, tymczasowej roli `gb15_rls_test`:

- rola była `NOLOGIN` i miała członkostwo w `gb_reader` oraz `gb_category_manager`;
- przypisano jej kategorię 21 w `mart.security_user_category`;
- widoczne były 2 produkty kategorii 21 i 2 pozycje sprzedaży kategorii 21;
- produkty i pozycje z innych kategorii nie były widoczne;
- dla `staging` i `core` sprawdzono `USAGE=false` oraz brak `SELECT` do 84 tabel;
- po teście usunięto przypisanie i rolę; kontrole końcowe zwróciły po 0 wierszy.

### 9.1 Ograniczenia i ryzyka wymagające uwagi recenzenta

Wyniku tego testu nie wolno rozszerzać na wszystkie konta BI i wszystkie tabele mart:

1. Faktyczny test wierszy wykonano dla `mart.dim_product` i `mart.fact_sales_line`. Inne polityki zostały przejrzane, ale nie wykonano odrębnego testu danych dla każdej tabeli.
2. W sprawdzonym środowisku `gb_reader` nie należał do `gb_category_manager`. Polityka filtrowania kategorii ma gałąź warunkową zależną od członkostwa w tej roli. Recenzent powinien potwierdzić członkostwo rzeczywistego konta raportowego; test tymczasowej roli nie rozstrzyga zachowania konta BI używanego na co dzień.
3. Polityka `odczyt_wlasnych` na `mart.security_user_category` pozwala użytkownikom spoza `gb_category_manager` odczytywać wszystkie przypisania. Należy potwierdzić, czy ujawnianie mapowania użytkownik–kategoria jest zamierzone i ograniczone do niezbędnego zakresu.
4. Dla `security_user_category` stwierdzono `rls_enabled=true`, ale `rls_forced=false`. Właściciele tabel i role z uprawnieniami bypass wymagają osobnej kontroli.
5. Nie przeprowadzono pełnego skanu całego repozytorium i wszystkich eksportów pod kątem PII. Przekazane wycinki dowodów nie zawierają danych osobowych ani sekretów.

**Wniosek:** test potwierdza określone zachowanie testowej roli w określonym zakresie. Nie jest pełnym audytem bezpieczeństwa całego modelu BI.

## 10. Granice obecnego rozwiązania

Obecny zakres obejmuje sklep (`shop`) i wybrane `run_id`. Nie należy przedstawiać go jako kompletnego raportu ani jako pełnego R-05.

| Element | Stan w GB-15 |
|---|---|
| Dane GB-10 zaimportowane przez GB-14 do staging | wykorzystane |
| Obliczenie netto z pozycji i podział rabatu koszykowego | wykonane w prototypie SQL |
| Uzgodnienie wartości źródłowej i obliczonej w staging | różnica 0,00 PLN dla badanej populacji |
| Trwały zapis wyniku do `mart.fact_sales_line` przez ten skrypt | **nie jest wykonywany** |
| Publikacja modelu semantycznego / dashboardu | **poza zakresem prototypu** |
| Kanał marketplace | **nieobjęty tym prototypem** |
| Porównanie rok do roku (YoY) | **nieobjęte tym prototypem** |
| Porównanie do planu sprzedaży | **nieobjęte tym prototypem** |
| Niezależny przegląd, Sprint Review i akceptacja PO | **oczekują na udokumentowanie** |

SQL tworzy `pg_temp.gb15_sales_line_result` jako tabelę tymczasową w bieżącej sesji. Tabela znika po zamknięciu sesji `psql`. Nie jest to trwała tabela raportowa. W bazie istniały wcześniej rekordy w `mart.fact_sales_line`; nie należy przypisywać ich temu uruchomieniu prototypu.

Do formalnego zamknięcia pozostają m.in. niezależny przegląd, prezentacja Sprint Review, decyzja PO, rzeczywiste linki/identyfikatory backlogowe dla R-05 i INC-01, potwierdzenie statusu INC-01 oraz dalsza praca nad pełnym R-05.

## 11. Zalecana ścieżka pracy recenzenta

1. Odczytać `git rev-parse --short HEAD` i zapisać dokładny commit, który podlega przeglądowi. Bazowy commit kodu prototypu i runnera to `d92c652`; jeśli dokumentacja została później zmieniona, recenzja powinna wskazać aktualny commit zawierający te zmiany.
2. Przeczytać raport odbiorowy `01`, raport testów `02`, raport bezpieczeństwa `03`, macierz śledzenia `04`, otwarte prace `05` oraz tę instrukcję `07`.
3. Przejrzeć `etl/tests/GB15_sales_mart_prototype.sql` i sprawdzić kolejno CTE opisane w sekcji 5.
4. Uruchomić `GB15_status_qualification_test.sql` na PostgreSQL i potwierdzić sześć scenariuszy statusowych.
5. Uruchomić runner na wskazanej bazie albo uzasadnić, dlaczego uruchomienie było niemożliwe (`BLOCKED`).
6. Porównać wynik z oczekiwanymi wartościami bazowymi z sekcji 6 oraz scenariuszami z sekcji 7; nie traktować historycznego logu jako dowodu nowej wersji.
7. Dla próbki 2026-11-30 sprawdzić manifest, skróty plików oraz wskazane wiersze CSV z sekcji 4.
8. Ocenić test RLS w zakresie rzeczywiście zbadanym, a następnie rozstrzygnąć otwarte kwestie z sekcji 9.1.
9. Zaznaczyć każdy punkt checklisty w `06_niezalezny_przeglad_GB15.md`, dodać komentarze/defekty, wpisać recenzenta, datę i commit.
10. Zapisać wniosek: `PASS`, `PASS WARUNKOWY` albo `FAIL`. `PASS` nie może oznaczać odbioru pełnego R-05.

### Minimalne warunki uznania przeglądu prototypu za pozytywny

- retest po poprawce daje uzgodniony wynik dla referencyjnych `RunIds=5,8` oraz kompletnego `StatusRunIds=5,8,11`; wartości bazowe QA to 1 673 zamówienia, 3 632 pozycje i 1 368 171,66 PLN — należy je potwierdzić na nowym uruchomieniu, a nie zakładać;
- `status_exceptions_count` jest przejrzany; każdy wyjątek jest wyjaśniony, a lista zamówień z różnicami netto jest pusta;
- test `GB15_status_qualification_test.sql` przechodzi wszystkie scenariusze;
- rzeczywista próbka 179,97 PLN jest odróżniona od testu referencyjnego 180,00 PLN;
- pochodzenie próbki jest możliwe do odtworzenia przez manifest, hash plików i numery wierszy;
- logika kwalifikacji zamówień uwzględnia historię anulowań i algorytm największych reszt jest poprawny względem definicji KPI;
- ograniczenia RLS i brak publikacji do mart są jasno rozpoznane i nie są przedstawiane jako pełna realizacja dashboardu.

Jeżeli którekolwiek z tych kryteriów nie zostało niezależnie sprawdzone, należy użyć `BLOCKED` lub `PASS WARUNKOWY`, a nie zakładać wyniku na podstawie raportu autora.

## 12. Dokumenty i artefakty projektu

| Dokument / artefakt | Zastosowanie |
|---|---|
| `docs/gb15/01_raport_odbiorowy_GB-15.md` | podsumowanie zakresu i wyników technicznych |
| `docs/gb15/02_raport_testow_i_uzgodnienia.md` | agregaty, scenariusze i pochodzenie próbki |
| `docs/gb15/03_raport_bezpieczenstwa_RLS.md` | szczegóły kontroli uprawnień i RLS |
| `docs/gb15/04_macierz_sledzenia.md` | mapowanie AC/DoD i dowodów |
| `docs/gb15/05_otwarte_prace_przed_formalnym_zamknieciem.md` | prace wymagane przed formalnym zamknięciem |
| `docs/gb15/06_niezalezny_przeglad_GB15.md` | formularz/checklista do wypełnienia przez recenzenta |
| `docs/gb15/07_instrukcja_recenzenta_end_to_end.md` | niniejsze objaśnienie całego przepływu |
| `docs/gb15/08_raport_QA_2026-12-22.md` | podsumowanie niezależnego QA |
| `etl/tests/GB15_sales_mart_prototype.sql` | główne zapytanie prototypu |
| `etl/tests/run_gb15_demo.ps1` | przenośny runner PowerShell |
| `docs/evidence/execution_gb15_sql.md` | zapis wykonania SQL |
| `docs/evidence/metrics_monthly.csv` | wynik agregacji miesięcznej |
| `docs/evidence/provenance_sample.csv` | identyfikatory źródłowych plików i wierszy próbki |
| `docs/evidence/test_matrix.csv` | zestawienie scenariuszy kontrolnych autora |
| `docs/evidence/test_matrix_qa_2026-12-22.csv` | wyniki 16 przypadków niezależnego QA |

---

**Końcowa uwaga:** dokumentacja opisuje stan potwierdzony dla konkretnej bazy i konkretnego zestawu dostaw. Recenzent ma potwierdzić zachowanie na wskazanym commicie i środowisku, a wszelkie różnice między środowiskami zapisać w wyniku przeglądu. Dokument nie zastępuje formalnej definicji KPI, decyzji PO ani odbioru pełnego R-05.
