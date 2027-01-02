# Etap 7: Implementacja i testy

| | |
| --- | --- |
| Karta | GB-09 ERD, ziarna i kontrakty danych (etap 7 z 7) |
| Autor | C (Michał Piszczek) |
| Recenzent | E (Piotr Wandas) |
| Data | 12.12.2026 |
| Status | do recenzji |
| Confluence | [Etap 7: Implementacja i testy](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/27656222) |
| Poprzednie dokumenty | [Etap 4: Projekt logiczny](04-projekt-logiczny.md), [Etap 5: Kontrakty źródeł](05-kontrakty-zrodel.md), [Etap 6: Projekt fizyczny](06-projekt-fizyczny.md), [ADR-003](../adr/ADR-003-data-sprzedazy-pierwsza-platnosc.md), [ADR-004](../adr/ADR-004-scd2-koszt-produktu-i-segment-klienta.md) |

W tym etapie baza z etapu 6 zaczyna działać na danych. Skrypt `Start` buduje ją z nowych migracji, wczytuje dane demo z przykładowym zamówieniem SKL-000123 i uruchamia wszystkie testy. Doszły reguły, których nie da się zapisać jako zwykłego ograniczenia na jednym wierszu, oraz kontrole jakości, które transformacja uruchomi po każdym przebiegu.

Wszystkie dane demo są syntetyczne: kody, kwoty, miasta i skróty klientów są zmyślone, a dostawa w rejestrze ma znacznik `is_synthetic`.

## Pliki

| Plik | Zawartość |
| --- | --- |
| [`db/migrations/008_reguly_i_kontrole_jakosci.sql`](../../db/migrations/008_reguly_i_kontrole_jakosci.sql) | funkcje wspólne dla transformacji i wyzwalacz reguły paczek |
| [`db/migrations/009_poprawki_po_tescie_gb09.sql`](../../db/migrations/009_poprawki_po_tescie_gb09.sql) | poprawki po teście GB-09: dzień decyzji w sprawie RMA, reguła B-16, cyfra kontrolna EAN, status bieżący przy remisie czasu i funkcja `core.quality_check()` z 18 kontrolami |
| [`db/migrations/010_poprawki_po_retescie_gb09.sql`](../../db/migrations/010_poprawki_po_retescie_gb09.sql) | poprawki po reteście GB-09: korekta tylko do sprawy z `refund`, wyzwalacze B-16 i FR-08 sprawdzane przy `COMMIT`, siedem nowych kontroli jakości, dopuszczona rozbieżność prowizji w J-03, rekordy `-1` dla nieznanej kampanii i przyczyny oraz blokada publikacji `core.assert_quality()` |
| [`db/migrations/011_zgodnosc_mart_i_limity_zwrotow_gb09.sql`](../../db/migrations/011_zgodnosc_mart_i_limity_zwrotow_gb09.sql) | poprawki po teście wykonawczym GB-09: kwota korekty płatności ze źródła, limit zwrotów pieniędzy pozycji sprawdzany przy `COMMIT`, flaga korekty płatności w mart, funkcje terminowości wysyłki, zapis paczek i korekt tylko przy `READ COMMITTED`, szybkie sprawdzanie limitu paczek i zwrotów przy dużym ładowaniu, indeks pozycji sprzedaży po zamówieniu i 18 nowych kontroli jakości: J-21–J-24 dla zwrotów oraz J-25–J-38, które porównują z core każdą tabelę mart wiersz po wierszu |
| [`db/migrations/012_gb14_occurrence.sql`](../../db/migrations/012_gb14_occurrence.sql) | GB-14: wystąpienia plików, bilans pominięć oraz oznaczenie właściciela przebiegu, bez zmian core i mart; [testy GB-14](../../etl/QA-GB-14.md) |
| [`db/migrations/013_integralnosc_sztuk_seryjnych_gb09.sql`](../../db/migrations/013_integralnosc_sztuk_seryjnych_gb09.sql) | GB-09, retest 27.12.2026: kontrole J-39 i J-40 (integralność sztuk seryjnych, zgodność SKU i pozycji fizycznej z RMA) w `core.quality_check()`, bez zmian tabel; test [`t_e7_11`](../../db/checks/t_e7_11_integralnosc_sztuk_seryjnych.sql) |
| [`db/demo/001_dane_demo.sql`](../../db/demo/001_dane_demo.sql) | dane demo w staging, core i mart: SKL-000123, SKL-000124, MP-000777 i stany magazynów z 15.10.2026 |
| [`db/checks/t_e7_01_raport_skl000123.sql`](../../db/checks/t_e7_01_raport_skl000123.sql) | wynik raportu za październik i listopad oraz to, co widzą odbiorcy raportu (26 sprawdzeń) |
| [`db/checks/t_e7_02_kontrole_jakosci.sql`](../../db/checks/t_e7_02_kontrole_jakosci.sql) | każda kontrola jakości wykrywa swój błąd (37 sprawdzeń) |
| [`db/checks/t_e7_03_granice_i_podzialy.sql`](../../db/checks/t_e7_03_granice_i_podzialy.sql) | przypadki z listy zespołu: granice wersji, atrybucja, dwie paczki, podział co do grosza (29 sprawdzeń) |
| [`db/checks/t_e7_04_powtorny_import.sql`](../../db/checks/t_e7_04_powtorny_import.sql) | ponowne wczytanie tej samej dostawy niczego nie dubluje (4 sprawdzenia) |
| [`db/checks/t_e7_05_to_samo_sku.sql`](../../db/checks/t_e7_05_to_samo_sku.sql) | zamówienie z dwiema pozycjami tego samego SKU, dwiema paczkami i częściowym zwrotem z etapu 4 (11 sprawdzeń) |
| [`db/checks/t_e7_06_poprawki_gb09.sql`](../../db/checks/t_e7_06_poprawki_gb09.sql) | poprawki po teście GB-09: pozycja innego zamówienia, decyzja w innym miesiącu niż weryfikacja, EAN, remis statusów (19 sprawdzeń) |
| [`db/checks/t_e7_07_poprawki_retestu.sql`](../../db/checks/t_e7_07_poprawki_retestu.sql) | poprawki po reteście GB-09: korekta do sprawy bez `refund`, późniejsza zmiana sprawy, pozycja przeniesiona do innego zamówienia, dowolna kolejność zmian, kwota i klucze korekty, prowizja i przyczyny w mart, blokada publikacji, dopuszczone rozbieżności (54 sprawdzenia) |
| [`db/checks/t_e7_08_limity_zwrotow.sql`](../../db/checks/t_e7_08_limity_zwrotow.sql) | poprawki po teście wykonawczym GB-09: korekta płatności, limit zwrotów pieniędzy, sztuka liczona raz we wskaźnikach, komplet faktu RMA i zapis tylko przy `READ COMMITTED` (43 sprawdzenia) |
| [`db/checks/t_e7_09_zgodnosc_mart.sql`](../../db/checks/t_e7_09_zgodnosc_mart.sql) | zgodność mart z core: dla każdej nowej kontroli przypadki, które ją naruszają, oraz granica 14:00, weekend, święto i strefa czasu w terminowości wysyłki (90 sprawdzeń) |
| [`db/checks/t_e7_10_mutacje_mart.sql`](../../db/checks/t_e7_10_mutacje_mart.sql) | test mutacyjny: w kilku wierszach każdej tabeli mart zmienia po kolei każdą kolumnę i wymaga, żeby zmianę odrzuciło ograniczenie albo wykryła kontrola jakości; nowa kolumna mart bez kontroli zatrzymuje CI |
| [`db/checks/t_int05_01.sql`](../../db/checks/t_int05_01.sql) | wskaźnik zwrotów przepisany na fakt zwrotów z mart |
| [`db/checks/t_gb13_schemat.sql`](../../db/checks/t_gb13_schemat.sql) | test schematu z etapu 6; dane testowe mają teraz kody z przedrostkiem T13, więc nie zderzają się z danymi demo |
| [`db/checks/schematy.sql`](../../db/checks/schematy.sql), [`db/.env.example`](../../db/.env.example) | zapytanie o schematy i role oraz przykładowa konfiguracja połączenia bez hasła |
| [`db/checks/gb06_probny_raport.sql`](../../db/checks/gb06_probny_raport.sql) | próbny raport czyta gwiazdę sprzedaży w mart i pokazuje wynik kontroli jakości |
| [`db/Uruchom-GadgetBox.ps1`](../../db/Uruchom-GadgetBox.ps1) | nowe migracje, akcja `Reset`, parametr `-Database`, uruchamianie wszystkich testów `t_*.sql` |

Każdy test działa w jednej transakcji zakończonej `ROLLBACK`, więc nie zmienia danych demo. Asercje, które czytają wiersze z tabeli, sprawdzają też ich liczbę (`count(*) = 1 AND bool_and(...)`). Bez tego zapytanie, które nic nie znalazło, przeszłoby bez żadnego sprawdzenia.

## Reguły w bazie

Ograniczenia `CHECK` z etapu 6 sprawdzają pojedynczy wiersz. Część reguł wymaga spojrzenia na kilka wierszy albo tabel, dlatego zapisałem je jako funkcje i wyzwalacze.

**Paczki a pozycja zamówienia.** Suma sztuk jednej pozycji we wszystkich paczkach nie może przekroczyć ilości w pozycji. Pilnuje tego wyzwalacz na `core.shipment_line`. Przed sprawdzeniem blokuje wiersz pozycji (funkcja `core.lock_order_line`), więc druga transakcja czeka na `COMMIT` pierwszej i widzi jej paczkę. Blokada chroni tylko transakcje `READ COMMITTED`, bo przy wyższym poziomie izolacji druga transakcja widzi dane sprzed swojego początku. Dlatego od migracji 011 paczki i korekty sprzedaży zapisuje się tylko przy `READ COMMITTED`, domyślnym poziomie PostgreSQL, a zapis przy innym poziomie jest odrzucany. Wyzwalacz zawsze czyta paczki jednej pozycji przez indeks, więc pierwsze ładowanie do pustej tabeli nie zwalnia. Pozycja z dwiema sztukami może wyjechać w dwóch paczkach po jednej sztuce, ale trzecia paczka zostanie odrzucona z komunikatem, który podaje obie ilości.

**Pozycja z tego samego zamówienia (B-16).** Klucz obcy sprawdza tylko, czy pozycja istnieje. Wyzwalacze pilnują, żeby paczka i sprawa RMA wskazywały wyłącznie pozycje swojego zamówienia, także przy późniejszej zmianie zamówienia w paczce albo sprawie. Korekta sprzedaży musi dotyczyć tej samej pozycji co pozycja sprawy. Przeniesienie samej pozycji do innego zamówienia też jest odrzucane, jeśli jej paczka albo sprawa zostaje w poprzednim.

**Dzień korekty to dzień decyzji (FR-08).** `core.rma_line` ma kolumnę `decided_on`. Korekta powstaje tylko z pozycji z decyzją, a `approved_on` korekty musi być równe `decided_on`. Weryfikacja 28.10 i decyzja 2.11 dają korektę w listopadzie, a sprzedaż zostaje w październiku.

**Korekta tylko ze zwrotu pieniędzy (FR-08).** Korektę można zapisać wyłącznie do pozycji sprawy z `resolution_code = refund` i na tyle sztuk, ile jest w sprawie. Wymiana, naprawa i odrzucenie nie zmniejszają sprzedaży. Jeśli korekta już jest, sprawie nie można zmienić rozstrzygnięcia, dnia decyzji, pozycji ani liczby sztuk bez poprawienia albo usunięcia korekty.

**Zmiany sprawdzane przy `COMMIT`.** Wszystkie wyzwalacze B-16 i FR-08 działają dopiero na końcu transakcji (`DEFERRABLE INITIALLY DEFERRED`): w paczce i jej pozycjach, w sprawie RMA i jej pozycjach, w pozycji zamówienia i w korekcie. Każdy sprawdza stan końcowy, a nie pojedynczą zmianę. Transformacja może więc poprawić sprawę i korektę albo przenieść pozycję razem z paczką i sprawą w dowolnej kolejności. Transakcja, która zostawia niespójny stan, zostanie odrzucona i wycofana w całości.

**EAN z cyfrą kontrolną.** `core.ean13_is_valid` sprawdza 13 cyfr i cyfrę kontrolną. Alias typu `ean` z błędną cyfrą odrzuca ograniczenie `sku_alias_ean_check_digit`.

**Status bieżący przy remisie czasu (K-06).** `core.current_order_status` bierze ostatnią zmianę statusu. Przy tym samym `changed_at` wygrywa status dalszy w cyklu życia, a anulowanie zawsze kończy cykl.

**Dzień w czasie warszawskim.** Funkcja `core.warsaw_date` zamienia znacznik czasu na dzień w strefie Europe/Warsaw, a `core.date_key` na klucz daty w mart. Dzień sprzedaży i dzień złożenia transformacja liczy tylko nimi.

**Wersja ważna w danym dniu.** `core.sku_cost_on` zwraca koszt SKU i jego status z wersji ważnej w dniu złożenia zamówienia. `core.customer_segment_on` robi to samo dla segmentu klienta. `core.attributed_campaign_code` wybiera kampanię zamówienia: kampanię sesji ze zgodą, „brak kampanii” dla sesji ze zgodą bez kampanii albo „nieprzypisane”, gdy zgody lub sesji nie ma.

**Podział kwoty co do grosza.** `core.allocate_amount` dzieli rabat koszykowy i prowizję marketplace na pozycje proporcjonalnie do ich wartości. Najpierw każda pozycja dostaje część zaokrągloną w dół do grosza, a pozostałe grosze trafiają do pozycji z największą resztą. Przy równych resztach wygrywa pozycja o niższym numerze. Dzięki temu suma części zawsze równa się kwocie z zamówienia. Gdy wszystkie pozycje mają wartość 0, funkcja nic nie dzieli i kwota zostaje na zamówieniu jako nieprzypisana.

Przykłady:

| Kwota | Wartości pozycji | Podział |
| --- | --- | --- |
| prowizja 10,00 zł | 80 zł i 20 zł | 8,00 + 2,00 |
| rabat 20,00 zł (SKL-000123) | 100 zł i 100 zł | 10,00 + 10,00 |
| 10,00 zł | trzy równe pozycje | 3,34 + 3,33 + 3,33 |
| 0,05 zł | w proporcji 1 : 2 : 7 | 0,01 + 0,01 + 0,03 |

## Kontrole jakości

Funkcja `core.quality_check()` zwraca jedną linię na regułę: kod, opis, liczbę naruszeń i przykładowy klucz. Poprawny przebieg ma same zera. Wymaganie mówiło o co najmniej 10 regułach, jest ich 43.

Pięć pierwszych pochodzi z katalogu błędów z etapu 5. Pozostałe sprawdzają spójność core i mart oraz ziarno migawki zapasu.

| Kod | Co sprawdza |
| --- | --- |
| B-03 | zwrot w ramach odstąpienia nie jest większy niż sprzedana ilość; zwroty odrzucone się nie liczą |
| B-04 | suma sztuk w paczkach nie jest większa niż ilość w pozycji (na wypadek danych sprzed wyzwalacza) |
| B-07 | każda pozycja zamówienia wymiany wskazuje pozycję pierwotną |
| B-08 | paczka nie została nadana przed złożeniem zamówienia |
| B-16 | paczka, sprawa RMA i korekta wskazują pozycje swojego zamówienia (na wypadek danych sprzed wyzwalacza) |
| J-01 | dzień sprzedaży to pierwsza potwierdzona płatność |
| J-02 | rabat koszykowy rozdzielony na pozycje sumuje się do rabatu zamówienia |
| J-03 | prowizja na pozycjach razem z nieprzypisaną równa się prowizji ze źródła, co do grosza; różnica RZ-10 jest dopuszczona, gdy to zamówienie jest w uzgodnieniu dla finansów z tymi samymi kwotami: źródłową, raportowaną i różnicą |
| J-04 | koszt pozycji pochodzi z wersji ważnej w dniu złożenia, a status kosztu zgadza się z wersją |
| J-05 | dni sprzedaży i złożenia w mart zgadzają się z core w czasie warszawskim |
| J-06 | wersja produktu i klienta w fakcie sprzedaży jest ważna w dniu złożenia |
| J-07 | kampania i sesja zamówienia w mart wynikają z reguły atrybucji ze zgodą |
| J-08 | liczba i suma opłaconych pozycji sprzedaży są takie same w core i w mart |
| J-09 | każde złożone zamówienie z core ma wiersz w fakcie zamówień, nawet nieopłacone |
| J-10 | koszt paczek przypisany do pozycji sumuje się do kosztu paczek zamówienia |
| J-11 | korekta sprzedaży ma dzień decyzji z pozycji sprawy |
| J-12 | migawka zapasu ma jeden wiersz na dzień, magazyn i SKU, z wersji produktu ważnej w tym dniu |
| J-13 | status bieżący zamówienia zgadza się z historią statusów, także przy remisie czasu |
| J-14 | korekta sprzedaży jest tylko do sprawy rozstrzygniętej jako `refund` (na wypadek danych sprzed wyzwalacza) |
| J-15 | korekta obejmuje tyle sztuk, ile pozycja sprawy (na wypadek danych sprzed wyzwalacza) |
| J-16 | korekty w mart są takie same jak w core: komplet wierszy, pozycja, dzień, liczba sztuk, kwoty i flaga korekty płatności; kanał, produkt, klient i dzień sprzedaży są takie jak w pierwotnej pozycji (wersje z dnia złożenia, dzień sprzedaży z pierwszej płatności) |
| J-17 | każdy zatwierdzony zwrot pieniędzy (`refund` z dniem decyzji) ma korektę sprzedaży |
| J-18 | prowizja w mart jest taka sama jak w core: na pozycji, ze źródła i nieprzypisana |
| J-19 | kwota korekty, odwrócenie kosztu i powrót do zapasu wynikają z pozycji i sprawy według reguły z etapu 4: korekta płatności ma kwotę ze źródła, a zwrot sztuk proporcję wartości pozycji, najwyżej do wartości pozostałej po wcześniejszych korektach |
| J-20 | przyczyna zgłoszona i zweryfikowana w mart jest taka sama jak w core, z rekordem `-1` dla nieznanej |
| J-21 | kwota korekty płatności jest tylko w sprawie korekty płatności i jest obowiązkowa po decyzji `refund`; korekta płatności nie oddaje sztuki do sprzedaży i nie kończy się wymianą ani naprawą |
| J-22 | zwroty pieniędzy jednej pozycji, z każdego rodzaju sprawy, nie przekraczają sprzedanych sztuk ani wartości netto pozycji, a sztuka z numerem seryjnym ma najwyżej jeden zwrot |
| J-23 | `counted_quantity` w fakcie RMA liczy każdą sztukę raz: sztuka z numerem seryjnym w pierwszej sprawie, pozycje bez numeru razem z nimi najwyżej tyle, ile sprzedano, korekta płatności wcale |
| J-24 | każda pozycja sprawy z core ma jeden wiersz w `fact_rma_line` i odwrotnie, z tą samą sprawą, rodzajem, pozycją pierwotnej sprzedaży, sztukami, rozstrzygnięciem, sposobem realizacji, numerem seryjnym, dniami zgłoszenia, weryfikacji i sprzedaży, dniami od sprzedaży, wartością pierwotną oraz kanałem, produktem i klientem pierwotnej sprzedaży |
| J-25 | każda opłacona pozycja sprzedaży z core ma jeden wiersz w `fact_sales_line` i odwrotnie, z tym samym zamówieniem, kanałem, promocją, ilością, kwotami, kosztem, statusem kosztu i flagą pierwszego zamówienia |
| J-26 | koszt paczek na pozycji to podział kosztu każdej paczki według wartości sztuk w tej paczce, co do grosza; pozycja bez paczki ma koszt pusty |
| J-27 | zamówienie w `fact_order` ma numer, typ, płatność, anulowanie przed płatnością, kanał i wersję klienta z dnia złożenia jak w core |
| J-28 | każda paczka z core ma jeden wiersz w `fact_shipment` i odwrotnie, z tym samym zamówieniem, magazynem, przewoźnikiem, dniami, regionem, kosztem, liczbą sztuk i terminowością (wysyłka w wymaganym dniu, doręczenie na czas, dni robocze w drodze) |
| J-29 | każde przyjęcie towaru z core ma jeden wiersz w `fact_goods_receipt` i odwrotnie, z tym samym dniem, magazynem, wersją produktu, ilością i kosztem |
| J-30 | stany w `fact_stock_daily` są takie jak w plikach stanów w core, z kosztem wersji produktu, wartością zapasu i dostępnością z pól składowych; każdy plik z core jest w `fact_stock_file` jako dostarczony, każdy dzień ma wiersz dla każdego magazynu, a `missing_rows` to liczba braków B-05 z rejestru odrzuceń |
| J-31 | każda sesja z core ma jeden wiersz w `fact_web_session` i odwrotnie, z tym samym dniem, urządzeniem, źródłem, zgodą, kampanią według reguły atrybucji, etapami lejka i liczbą zdarzeń |
| J-32 | lejek karty produktu dzień × SKU zgadza się ze zdarzeniami ze zgodą i z pozycjami zamówień złożonych w sesji ze zgodą |
| J-33 | każdy koszyk z core ma jeden wiersz w `fact_cart` i odwrotnie; zamiana na zamówienie w ciągu 24 h i porzucenie wynikają z core |
| J-34 | koszty kampanii w `fact_campaign_cost` są takie jak w core, komplet w obie strony |
| J-35 | plan sprzedaży w `fact_sales_plan` jest taki jak w core, a plan całej firmy ma kanał `0` |
| J-36 | wersje klienta i produktu odpowiadają wersjom segmentu i kosztu w core jeden do jednego, z tymi samymi atrybutami (miasto, nazwy, marka, kategoria, flagi) |
| J-37 | pozostałe wymiary i kalendarz są takie jak słowniki i `core.calendar_day`, komplet w obie strony, a rekordy specjalne mają klucze, kody i nazwy z etapu 4 |
| J-38 | wiersz wyjaśnienia rozbieżności ze źródłem zgadza się z rejestrem odrzuceń, plikiem, przebiegiem, zamówieniem i sprzedażą w raporcie; jeden rekord źródłowy ma jeden wiersz na przyczynę |

Uprawnienie do funkcji ma rola transformacji. Próbny raport pokazuje wynik kontroli pod tabelą sprzedaży.

### Blokada publikacji

Sama lista naruszeń niczego nie zatrzymuje, dlatego jest jeszcze funkcja `core.assert_quality()`. Gdy którakolwiek kontrola ma naruszenia, funkcja przerywa transakcję i podaje kody reguł, liczby naruszeń i przykładowe klucze. Publikacja wywołuje ją raz, jako ostatnie polecenie przed `COMMIT`, w tej samej transakcji co ładowanie wszystkich tabel mart:

```sql
BEGIN;
-- ładowanie wszystkich tabel mart z core
SELECT core.assert_quality();
COMMIT;
```

Kontrole porównują całe core z całym mart, więc wywołanie po załadowaniu pojedynczej tabeli zgłosi braki w pozostałych. Rekordy odrzucone (B-xx) nie trafiają do core, a dopuszczone rozbieżności (RZ-xx) nie są naruszeniem, więc pojedynczy błędny rekord nie zatrzymuje publikacji (ADR-005).

Po błędzie całe ładowanie mart się wycofuje, a raport pokazuje dalej poprzednią, poprawną wersję danych (ADR-005, GB-31). Transformacji nie ma jeszcze w repozytorium, więc to wywołanie dodają autorzy GB-17–GB-20. Do tego czasu blokadę sprawdzają testy `t_e7_07`–`t_e7_10` na danych demo.

## Dane demo

Dane demo powtarzają przykład z etapu 4 i dokładają przypadki, których tamten przykład nie obejmował.

| Zamówienie | Co pokazuje |
| --- | --- |
| SKL-000123 | złożone 14.10 o 23:50, opłacone 15.10 o 00:20; koszt A z wersji z 14.10 (30 zł), dwie paczki z dwóch magazynów, zwrot głośnika i korekta 24.10, kampania JESIEN-26 z sesji ze zgodą |
| SKL-000124 | złożone w sesji bez zgody i anulowane przed płatnością: jest w konwersji, nie ma go w sprzedaży, kampania nieprzypisana |
| MP-000777 | marketplace 5.11: prowizja 10 zł tylko na zamówieniu, podzielona 8 i 2 zł; ten sam klient jest już w segmencie B2B; kabel ma koszt niepełny |

Dochodzą do tego stany z 15.10: magazyn W1 przysłał plik bez wiersza głośnika, a W2 nie przysłał pliku. MP-000777 występuje w pliku źródłowym dwa razy, więc ma wiersz w uzgodnieniu dla finansów z różnicą 100 zł.

Plik demo nie ma własnej transakcji. Skrypt `Start` wykonuje go w jednej transakcji, więc błąd w połowie niczego nie zostawia. Każde polecenie pomija wiersze, które już są, dlatego plik można wczytać ponownie.

## Wynik raportu na danych demo

Liczby z etapu 4 zgadzają się z tym, co policzyła baza.

| Miara | Październik 2026 |
| --- | --- |
| sprzedaż netto | 180,00 zł, cała 15.10 |
| liczba zamówień i średnia wartość | 1 zamówienie, 180,00 zł |
| koszt i marża | 120,00 zł i 60,00 zł (33,33%), segment B2C |
| po korekcie z 24.10 | sprzedaż 90,00 zł, marża 30,00 zł |
| po kosztach paczek | 60,00 − 22,00 = 38,00 zł |
| wskaźnik zwrotów | 90 / 180 = 50% |
| terminowość dostaw | 100% |

W listopadzie raport pokazuje 100 zł sprzedaży z marketplace, marżę 48 zł liczoną tylko z pełnego kosztu i jedną pozycję z kosztem niepełnym obok.

## Lista przypadków od zespołu

| Przypadek | Gdzie sprawdzony | Wynik |
| --- | --- | --- |
| granica wersji kosztu i segmentu | `t_e7_03` | zamówienie z 14.10 o 23:59 bierze koszt 30 zł, a z 15.10 o 00:00 koszt 32 zł; 1.11 o 00:00 w Warszawie to już B2B, choć w UTC jest jeszcze 31.10 |
| atrybucja ze zgodą | `t_e7_03`, `t_e7_01` | sesja bez zgody daje „nieprzypisane”, sesja ze zgodą bez kampanii „brak kampanii” |
| pozycja w dwóch paczkach | `t_e7_03` | dwie paczki po jednej sztuce przechodzą, trzecia jest odrzucana |
| dwie pozycje tego samego SKU | `t_e7_05` | sprzedaż 126 zł liczona raz mimo dwóch paczek, zwrot jednej sztuki koryguje tylko właściwą pozycję |
| pozycja innego zamówienia | `t_e7_06` | paczka i sprawa zamówienia Z1 nie przyjmą pozycji Z2, korekta nie przyjmie pozycji spoza sprawy |
| decyzja w innym miesiącu niż weryfikacja | `t_e7_06` | weryfikacja 28.10, decyzja 2.11: korekta -100 zł w listopadzie, sprzedaż w październiku; korekta z dniem weryfikacji jest odrzucana |
| korekta do sprawy bez zwrotu pieniędzy | `t_e7_07` | przy `rejected`, `replacement` i `repair` korekta jest odrzucana; zmiana `refund` na `rejected` przechodzi tylko razem z usunięciem korekty |
| późniejsza zmiana dnia decyzji | `t_e7_07` | nowy dzień tylko w sprawie jest odrzucany, w sprawie i korekcie razem przechodzi |
| pozycja przeniesiona do innego zamówienia | `t_e7_07` | odrzucana, gdy paczka albo sprawa zostaje w poprzednim; przechodzi, gdy wszystko jest przenoszone razem |
| zatwierdzony zwrot bez korekty | `t_e7_07` | publikacja zatrzymana; zwrot bez dnia decyzji nie wymaga jeszcze korekty |
| nieznana kampania (RZ-03) i nieznana przyczyna (RZ-04) | `t_e7_07` | zapisują się w core z rekordem `-1` i nie blokują publikacji |
| rozbieżność prowizji RZ-10 | `t_e7_07` | różnica wpisana do uzgodnienia z właściwymi kwotami, przy tej samej prowizji w core i w mart, nie blokuje publikacji; bez wpisu, z inną różnicą, z innymi kwotami albo ze starą prowizją w mart blokuje |
| klucze korekty w mart | `t_e7_07`, `t_e7_02` | korekta przepięta na inny kanał, produkt, wersję klienta albo dzień sprzedaży zatrzymuje publikację |
| kwota korekty | `t_e7_07`, `t_e7_02` | ta sama zła kwota albo zły koszt w core i w mart zatrzymuje publikację; trzy zwroty po sztuce z pozycji za 100 zł dają -33,33, -33,34 i -33,33 zł |
| przyczyna zwrotu w mart | `t_e7_07`, `t_e7_02` | przyczyna zmieniona tylko w core albo tylko w mart zatrzymuje publikację |
| kolejność zmian w jednej transakcji | `t_e7_07` | korekta przed sprawą i paczka albo sprawa przed pozycją przechodzą; stan niespójny przy `COMMIT` jest odrzucany |
| korekta płatności (TC-51) | `t_e7_08` | źródło 10 zł i korekta -10 zł bez kosztu przechodzą; -90 zł, odwrócony koszt, brak kwoty ze źródła, kwota w innej sprawie, powrót do zapasu albo naprawa są odrzucane albo zatrzymują publikację, także gdy dane powstały z wyłączonym wyzwalaczem (J-21); po korekcie 10 zł zwrot jedynej sztuki za 90 zł to -80 zł |
| limit zwrotów pieniędzy (TC-52) | `t_e7_08` | jedna reklamacja z pełnym zwrotem przechodzi; drugi pełny zwrot tej samej sztuki jest odrzucany przy `COMMIT` i zatrzymuje publikację bez względu na rodzaj sprawy; dwa częściowe zwroty po 1 z 2 szt., reklamacja z naprawą, a potem zwrot, oraz sprawy w toku i odrzucone przechodzą; dwa zwroty tej samej sztuki seryjnej są odrzucane |
| równoległe zwroty i paczki jednej pozycji | ręcznie, dwie sesje, także z różnymi poziomami izolacji; `t_e7_08` | przy `READ COMMITTED` zapisuje się tylko pierwsza transakcja, a druga jest odrzucana regułą FR-08 albo B-04; zapis przy `REPEATABLE READ` albo `SERIALIZABLE` jest odrzucany. Przed poprawką w migracji 011 przy `REPEATABLE READ` zapisywały się oba pełne zwroty jedynej sztuki i dwie paczki z jedną sztuką |
| sztuka liczona raz (TC-53) | `t_e7_08` | dwie sprawy jednej sztuki z `counted_quantity` 1, ta sama sztuka seryjna liczona dwa razy i korekta płatności liczona jako zwrot zatrzymują publikację; druga sprawa z `counted_quantity` 0 przechodzi |
| komplet faktu RMA (TC-54) | `t_e7_08`, `t_e7_09` | brak wiersza w mart, wiersz bez pozycji w core albo inny rodzaj, pozycja, rozstrzygnięcie, dzień zgłoszenia, weryfikacji lub sprzedaży, dni od sprzedaży, wartość pierwotna czy produkt zatrzymują publikację |
| zgodność mart z core (TC-55) | `t_e7_09` | dla każdego faktu: brak wiersza, wiersz nadmiarowy i zmieniona wartość zatrzymują publikację, także gdy suma się nie zmienia (np. rabat albo koszt paczek przesunięty między pozycjami); dane demo przechodzą |
| wymiary i uzgodnienie ze źródłem (TC-57) | `t_e7_09` | zmieniona nazwa, kategoria, flaga, wersja albo rekord specjalny wymiaru, brak wiersza wymiaru dla nowego słownika, zły `missing_rows`, wiersz wyjaśnienia z inną kwotą raportu, miesiącem, kanałem, przebiegiem, wierszem pliku albo bez wpisu w rejestrze zatrzymują publikację |
| test mutacyjny (TC-58) | `t_e7_10` | ok. 1270 zmian w 23 tabelach mart: każda odrzucona przez ograniczenie albo wykryta przez kontrolę; poza tym tylko pola techniczne (`run_id`, identyfikator wiersza wyjaśnienia, numer wiersza w obrębie pliku). Bez kontroli J-37 test się nie udaje |
| terminowość wysyłki (TC-56) | `t_e7_09` | płatność w dniu roboczym o 14:00 daje wysyłkę tego dnia, o 14:01, w piątek po 14:00, w sobotę albo przed świętem następny dzień roboczy; 12:00 UTC to 14:00 w Warszawie; święto nie liczy się do dni w drodze |
| EAN i remis statusów | `t_e7_06` | 5901234123457 przechodzi, 5901234123458 nie; przy `paid` i `shipped` o tej samej porze bieżący jest `shipped` |
| powtórny import | `t_e7_04` | po drugim wczytaniu liczba wierszy we wszystkich tabelach i wszystkie sumy bez zmian |
| prowizja co do grosza | `t_e7_03`, `t_e7_01` | 500 losowych podziałów sumuje się dokładnie; MP-000777 ma 8 + 2 = 10 zł |
| uzgodnienie dla finansów (TC-FR-30-01) | `t_e7_01` | różnica +100 zł w uzgodnieniu, a sprzedaż w raporcie zostaje 100 zł |
| lejek karty produktu (FR-18) | `t_e7_01` | dwie sztuki słuchawek w jednej pozycji to jeden zakup; głośnik kupiony bez wyświetlenia karty ma „brak podstawy” zamiast procentu |
| role | `t_e7_01`, `t_gb13` | category manager Audio widzi 260 zł bez kabla z Akcesoriów; marketing widzi sprzedaż, ale nie prowizję |

Test powtórnego importu znalazł błąd w pierwszej wersji wyzwalacza paczek. Wyzwalacz działa przed sprawdzeniem duplikatu, więc ponowne wstawienie tej samej paczki liczył jako drugą. Teraz pomija wiersz o tym samym kluczu.

## Jak uruchomić

W katalogu `db`:

```powershell
.\Uruchom-GadgetBox.ps1 -Action Start -Database gadgetbox_etap7_test
.\Uruchom-GadgetBox.ps1 -Action Report -Database gadgetbox_etap7_test
```

`Start` uruchamia serwer, jeśli nie działa, tworzy bazę, wykonuje migracje 001–013, wczytuje dane demo i uruchamia wszystkie testy `t_*.sql`. Przełącznik `-Verbose` pokazuje pełny wynik testów, a przy błędzie skrypt wypisuje go zawsze.

Baza `gadgetbox_dev` założona przed etapem 7 ma jeszcze model startowy, a założona przed 14.12.2026 starszą wersję lejka produktu. `Start` wykrywa oba przypadki i zatrzymuje się z poleceniem, żeby użyć `Reset`. `Reset` usuwa wskazaną bazę i tworzy ją od nowa z danymi demo. Bazę testową usuwam tak samo albo poleceniem `DROP DATABASE`.

Wynik z 12.12.2026 na PostgreSQL 17.11: `Start` i drugi `Start` na tej samej bazie bez błędów, potem `Reset` od zera, za każdym razem `Testy OK (7)`. Na bazie `gadgetbox_dev` skrypt zatrzymał się przed migracjami z komunikatem o `Reset`. Po poprawce lejka z 14.12.2026 powtórzyłem to samo na bazie tymczasowej, także z wynikiem `Testy OK (7)`. Na bazie ze starszą wersją lejka `Start` zatrzymał się z poleceniem `Reset`.

Po poprawkach z testu GB-09 (17.12.2026): `Reset` od zera i dwa kolejne `Start` na tej samej bazie, za każdym razem `Testy OK (8)`.

Po poprawkach z retestu GB-09 (20.12.2026): `Reset` od zera i dwa kolejne `Start` na tej samej bazie, za każdym razem `Testy OK (9)`. Migracja 010 uruchomiona na bazie z poprzednią wersją modelu daje ten sam schemat co instalacja od zera.

Po poprawkach z testu wykonawczego GB-09 (21.12.2026), PostgreSQL 17 lokalnie: migracje od zera dwa razy, dane demo i 18 skryptów testowych bez błędów, w tym `t_e7_08` z 43, `t_e7_09` z 90 sprawdzeniami i test mutacyjny `t_e7_10`. Na danych demo wszystkie 43 kontrole jakości mają 0 naruszeń. `Reset` i dwa kolejne `Start` na bazie tymczasowej dały za każdym razem `Testy OK (12)`. Na danych syntetycznych ze 100 tys. zamówień, 100 tys. sesji, 300 tys. zdarzeń i 100 tys. wpisów w rejestrze odrzuceń wszystkie kontrole liczą się w 6,5 s. Przed dodaniem indeksu `fsl_order_idx` kontrole J-05 i J-07 z migracji 010 trwały na tych danych ponad 2 minuty każda. Migracja 011 na bazie z main daje ten sam schemat co instalacja od zera, a kontrakt kolumn się zgadza. Dwie równoległe sesje zapisujące pełny zwrot tej samej jedynej sztuki albo paczkę z tą samą sztuką zapisały tylko jedną zmianę, także przy różnych poziomach izolacji. Pierwsze ładowanie 100 tys. paczek do pustej tabeli trwa 4 s; wcześniej wyzwalacz B-04 czytał całą tabelę paczek dla każdego wiersza i nie zmieścił się w 90 s. Sprawdzenie limitu zwrotów zajmuje około 1 ms na korektę (30 tys. korekt w 29 s); wcześniej czas rósł z kwadratem liczby korekt (8 tys. w 96 s).

## Pytania do recenzji

1. Do autorów transformacji: czy funkcje z migracji 008 (dzień warszawski, wersja z dnia, podział co do grosza) wystarczą, czy potrzebujecie innych?
2. Do autora importu: czy kontrole jakości mają trafiać do `reject_log` jako osobne wpisy, czy wystarczy ich wynik w raporcie z przebiegu?
