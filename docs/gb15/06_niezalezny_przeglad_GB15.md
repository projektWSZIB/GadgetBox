# GB-15 — niezależny przegląd techniczny

**Status:** OCZEKUJE NA WYPEŁNIENIE PRZEZ NIEZALEŻNEGO RECENZENTA
**Wersja podlegająca przeglądowi:** commit `d92c652`
**Data przygotowania:** 21.12.2026

> Tego dokumentu nie należy traktować jako potwierdzenia wykonania przeglądu. Wypełnia go osoba inna niż autor implementacji. Recenzent powinien samodzielnie uruchomić wskazane kontrole lub przejrzeć zachowane dowody.

## 1. Cel i zakres

Przedmiotem przeglądu jest prototyp GB-15 „Pierwsza sprzedaż w raporcie”: odtwarzalne obliczenie sprzedaży netto z danych sklepu zaimportowanych do PostgreSQL przez GB-14, uzgodnienie wyniku ze źródłem oraz sprawdzenie ograniczenia dostępu do danych.

Przegląd dotyczy prototypu sprzedaży sklepu dla `run_id` 5 i 8 w bazie `gadgetbox_gb14_test`. Nie stanowi odbioru całego dashboardu R-05 ani wszystkich wymagań hurtowni.

## 2. Materiały do przeglądu

| Materiał | Ścieżka w repozytorium |
|---|---|
| Główny skrypt SQL prototypu | `etl/tests/GB15_sales_mart_prototype.sql` |
| Raport odbiorowy | `docs/gb15/01_raport_odbiorowy_GB-15.md` |
| Raport testów i uzgodnienia | `docs/gb15/02_raport_testow_i_uzgodnienia.md` |
| Raport bezpieczeństwa i RLS | `docs/gb15/03_raport_bezpieczenstwa_RLS.md` |
| Macierz śledzenia | `docs/gb15/04_macierz_sledzenia.md` |
| Otwarta lista prac | `docs/gb15/05_otwarte_prace_przed_formalnym_zamknieciem.md` |
| Dowód wykonania SQL | `docs/evidence/execution_gb15_sql.md` |
| Miesięczne uzgodnienie | `docs/evidence/metrics_monthly.csv` |
| Pochodzenie próbki | `docs/evidence/provenance_sample.csv` |
| Macierz testów | `docs/evidence/test_matrix.csv` |

## 2.1 Odtworzenie przez recenzenta

Recenzent powinien pracować na własnym klonie repozytorium i połączeniu do bazy testowej, a nie na ścieżkach ani poświadczeniach komputera autora. Ścieżki w repozytorium są względne do katalogu głównego.

1. Upewnić się, że baza zawiera pomyślnie zaimportowane dostawy GB-10 przez GB-14.
2. Odczytać właściwe `run_ids.shop` z raportu importu GB-14 dla dostaw zawierających zamówienia, pozycje i płatności.
3. Uruchomić z katalogu głównego repozytorium:

```powershell
.\etl\tests\run_gb15_demo.ps1 -Database <nazwa_bazy_testowej> -RunIds <run_id_shop_1,run_id_shop_2>
```

Dla bazy referencyjnej autora parametry wynoszą `-Database gadgetbox_gb14_test -RunIds 5,8`. Są to identyfikatory konkretnego środowiska testowego, a nie wartości uniwersalne. Konto logowania musi mieć prawo `SET ROLE gb_transform`; ustawienia połączenia PostgreSQL są lokalne i nie są zapisywane w repozytorium.


## 3. Wyniki przedstawione do niezależnego potwierdzenia

### 3.1 Uzgodnienie sprzedaży

| Okres | Zamówienia | Pozycje | Sprzedaż netto (PLN) |
|---|---:|---:|---:|
| 2026-08 | 382 | 802 | 262 971,96 |
| 2026-09 | 387 | 832 | 300 147,80 |
| 2026-10 | 376 | 833 | 366 086,51 |
| 2026-11 | 528 | 1 165 | 438 965,39 |
| **Razem** | **1 673** | **3 632** | **1 368 171,66** |

Wykonanie zgłoszone przez autora: `source_net_pln = calculated_net_pln`, różnica `0,00 PLN`, liczba zamówień z różnicą `0`.

### 3.2 Rzeczywista próbka źródłowa

Dwa zamówienia z dnia sprzedaży 2026-11-17:

| Zamówienie | Liczba pozycji | Wartość netto |
|---|---:|---:|
| `SKL-101379` | 2 | 57,80 PLN |
| `SKL-101455` | 2 | 122,17 PLN |
| **Razem** | **4** | **179,97 PLN** |

Wartość `179,97 PLN` pochodzi z rzeczywistych danych GB-10 v1.3.0. Osobny test referencyjny `2 zamówienia / 180,00 PLN` jest testem logicznym i nie jest tą samą próbką ani ręcznym importem do staging/mart.

### 3.3 Reguły biznesowe objęte prototypem

- Do sprzedaży wchodzą unikatowe zamówienia typu `sale` z potwierdzoną płatnością.
- Data sprzedaży jest wyznaczana na podstawie pierwszej potwierdzonej płatności w strefie `Europe/Warsaw`.
- Rabat koszykowy jest rozdzielany proporcjonalnie do wartości pozycji po rabacie produktowym, przed rabatem koszykowym.
- Alokacja jest liczona w groszach metodą największych reszt, aby zachować uzgodnienie sumy.
- Anulowanie przed płatnością wyklucza sprzedaż; anulowanie po płatności nie usuwa pierwotnej sprzedaży z okresu.

## 4. Lista kontrolna recenzenta

Dla każdej pozycji zaznaczyć `PASS`, `FAIL`, `BLOCKED` albo `N/A` i dodać komentarz lub identyfikator zgłoszenia.

| Nr | Kontrola | Wynik recenzenta | Komentarz / dowód |
|---:|---|---|---|
| 1 | Skrypt SQL jest czytelny, parametryzowany przez `run_ids` i nie zapisuje danych do trwałych tabel projektu. |  |  |
| 2 | Wybór źródeł `run_id` 5 i 8 jest zgodny z metadanymi importu GB-14. |  |  |
| 3 | Wyznaczanie pierwszej potwierdzonej płatności i daty w `Europe/Warsaw` jest zgodne z definicją KPI. |  |  |
| 4 | Alokacja rabatu koszykowego w groszach metodą największych reszt jest poprawna i deterministyczna. |  |  |
| 5 | Uzgodnienie sum pozycji z `order_net_pln` nie wykazuje różnic dla badanej populacji. |  |  |
| 6 | Miesięczne wyniki i suma całkowita są zgodne z niezależnym przeliczeniem. |  |  |
| 7 | Dwa zamówienia próbki rzeczywistej są zgodne z CSV, sumami SHA-256 i metadanymi importu. |  |  |
| 8 | Test referencyjny 2/180 PLN jest jasno oddzielony od rzeczywistej próbki 179,97 PLN. |  |  |
| 9 | Scenariusze anulowania przed płatnością i po płatności dają oczekiwane wyniki. |  |  |
| 10 | Scenariusz zamówienia wielopozycyjnego i podział rabatu daje poprawne sumy. |  |  |
| 11 | Rola raportowa nie ma dostępu do schematów `staging` i `core`. |  |  |
| 12 | RLS ogranicza kategorię testowej roli członkowskiej do przypisanej kategorii. |  |  |
| 13 | Tymczasowa rola `gb15_rls_test` i jej przypisanie zostały usunięte po teście. |  |  |
| 14 | Dowody nie ujawniają danych osobowych ani sekretów dostępowych. |  |  |
| 15 | Ograniczenia prototypu i prace poza zakresem są opisane bez sugerowania ukończenia całego R-05. |  |  |
| 16 | Instrukcja uruchomienia i wrapper nie zależą od ścieżki profilu ani komputera autora. |  |  |

## 5. Obowiązkowa uwaga dotycząca RLS do rozstrzygnięcia

Dotychczasowy test RLS wykonano na tymczasowej roli `gb15_rls_test`, która była członkiem `gb_category_manager` i miała przypisaną kategorię 21. W teście widoczne były wyłącznie dwa produkty i dwie pozycje sprzedaży kategorii 21.

Recenzent powinien dodatkowo ocenić rzeczywistą konfigurację użytkowników BI i politykę `mart.security_user_category` o nazwie `odczyt_wlasnych`. Zbadana definicja tej polityki dopuszcza odczyt wszystkich przypisań dla użytkowników, którzy **nie** należą do `gb_category_manager` (warunek `NOT pg_has_role(...)`). Należy potwierdzić, czy takie zachowanie jest zamierzone oraz czy rzeczywiste konta raportowe są poprawnie członkami roli kategorii. Test na tymczasowej roli nie zastępuje testu na rzeczywistym koncie BI.

## 6. Ograniczenia i granice odbioru

- Prototyp dotyczy danych sprzedażowych własnego sklepu i badanego zakresu `run_id` 5 i 8.
- Prototyp SQL nie jest pełnym dashboardem R-05.
- R-05 wymaga m.in. porównania KPI rok do roku (YoY), porównania do planu sprzedaży i podziału na sklep własny oraz marketplace. Te elementy wymagają odrębnej implementacji i odbioru.
- Niezależny przegląd, demonstracja Sprint Review i akceptacja PO muszą być potwierdzone przez właściwe osoby; nie wynikają automatycznie z testów technicznych.

## 7. Wynik niezależnego przeglądu

**Decyzja:** `OCZEKUJE`

**Recenzent:** ____________________________________
**Rola / zespół:** ____________________________________
**Data przeglądu:** ____________________________________
**Commit sprawdzony:** `8f4b48d` / inny: __________________

**Wynik końcowy:** `PASS` / `PASS WARUNKOWY` / `FAIL`

**Uwagi / warunki / identyfikatory defektów:**

____________________________________________________________________

____________________________________________________________________

**Podpis / potwierdzenie recenzenta:** ____________________________________

## 8. Powiązanie z dalszym zatwierdzeniem

Po zakończeniu niezależnego przeglądu należy dołączyć jego wynik do materiałów Sprint Review, zapisać feedback PO biznesowego i decyzję o akceptacji przyrostu GB-15. Odrębnie należy ocenić, które elementy R-05 pozostają do realizacji.
