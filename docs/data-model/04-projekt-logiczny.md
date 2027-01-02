# Etap 4: Projekt logiczny

| | |
| --- | --- |
| Karta | GB-09 ERD, ziarna i kontrakty danych (etap 4 z 7) |
| Autor | C (Michał Piszczek) |
| Recenzent | E (Piotr Wandas) |
| Data | 8.12.2026 |
| Status | zaakceptowany 9.12.2026; zmiany z 12.12.2026 po odpowiedziach zespołu czekają na recenzję B |
| Confluence | [Etap 4: Projekt logiczny](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/22839370) |
| Poprzednie etapy | [Etap 2: Model koncepcyjny](02-model-koncepcyjny.md), [Etap 3: Weryfikacja architektury](03-weryfikacja-architektury.md) |

W tym etapie zamieniam encje z modelu koncepcyjnego na tabele z kluczami, ustalam ziarno każdego faktu, wymiary i miejsca z SCD2. Na końcu przeprowadzam jedno zamówienie przez wszystkie tabele i sprawdzam, czy raport da ten sam wynik, który policzyłem ręcznie w etapie 3.

## Przyjęte zasady

| Temat | Zasada |
| --- | --- |
| Nazwy | tabele i kolumny po angielsku w `snake_case`, poprzedzone schematem strefy (`core.sales_order`), opisy po polsku. Kwoty kończą się na `_pln`, daty na `_on` albo `_date`, znaczniki czasu na `_at`, flagi zaczynają się od `is_` albo `has_` |
| Klucze w core | tabele mają klucz zastępczy z końcówką `_id` (np. `order_id`) i klucz naturalny ze źródła jako UNIQUE (np. kanał i numer zamówienia). Tabele łączące i dzienne (składnik zestawu, migawka, pozycja w paczce, koszt kampanii) mają za klucz główny od razu klucz naturalny. Przy ponownym ładowaniu aktualizuję wiersz po kluczu naturalnym, więc nie powstają duplikaty (NFR-03) |
| Klucze w mart | wymiary mają klucz `<nazwa>_key`, a fakty odwołują się do nich tylko przez te klucze. Kluczem faktu jest jego ziarno, np. `order_line_id` |
| Brakujące wartości | klucz obcy w fakcie nigdy nie jest pusty. Gdy wartości brakuje, wskazuje rekord specjalny wymiaru (`-1`, „nieznany” albo „nieprzypisany”). Nieznana kwota jest pusta (NULL), a nie równa 0 zł (NFR-11) |
| Czas | znaczniki czasu zapisuję w UTC, a daty biznesowe (dzień sprzedaży, dzień kosztu) liczę w strefie Europe/Warsaw (ADR-003) |
| SCD2 | kolumny `valid_from`, `valid_to` (włącznie, pusta dla wersji bieżącej) i `is_current`. Okresy wersji tego samego klucza nie mogą na siebie nachodzić (ADR-004) |
| Typy | na diagramach są typy logiczne: id, klucz, kod, tekst, data, czas, kwota, liczba, flaga. Typy fizyczne, indeksy i ewentualne partycje dobieram w etapie 6 |
| Diagramy | rysuje je skrypt [diagramy/rysuj_model_logiczny.py](diagramy/rysuj_model_logiczny.py) na podstawie słownika `TABELE`; zmianę tabeli robię w skrypcie |

Oznaczenia na diagramach: PK to klucz główny, FK klucz obcy, U albo U1 klucz unikalny (ta sama cyfra oznacza jeden klucz złożony), a znak zapytania wartość opcjonalną. Liczebność rysuję jak w etapie 2, w notacji kurzej łapki.

## Od encji do tabel

Każda z 40 encji modelu koncepcyjnego ma swoją tabelę. Trzy encje dostały po dwie tabele, bo występują w nich dwa różne ziarna.

| Encja z etapu 2 | Tabela |
| --- | --- |
| Kategoria, Marka, Produkt, Wariant (SKU) | `core.category`, `core.brand`, `core.product`, `core.sku` |
| Alias SKU, Składnik zestawu | `core.sku_alias`, `core.bundle_component` |
| Wersja kosztu SKU, Wersja ceny SKU | `core.sku_cost_version`, `core.sku_price_version` |
| Uprawnienie do kategorii | `mart.security_user_category` (czyta ją raport przy RLS) |
| Kanał, Plan sprzedaży, Promocja | `core.channel`, `core.sales_plan`, `core.promotion` |
| Zamówienie, Płatność, Zmiana statusu zamówienia | `core.sales_order`, `core.sales_payment`, `core.sales_order_status` |
| Pozycja zamówienia, Korekta sprzedaży | `core.sales_order_line`, `core.sales_correction` |
| Klient | `core.customer` oraz `core.customer_segment_version` (segment zmienny w czasie) |
| Identyfikator klienta w kanale | `core.customer_channel_account` (tylko skrót konta, ADR-006) |
| Sesja, Zdarzenie, Koszyk, Kampania, Koszt kampanii | `core.web_session`, `core.web_event`, `core.cart`, `core.campaign`, `core.campaign_cost` |
| Magazyn, Migawka zapasu, Przyjęcie towaru | `core.warehouse`, `core.stock_snapshot`, `core.goods_receipt` |
| Dostarczony plik stanów | `staging.load_file` (każdy plik) oraz `core.stock_file` (plik stanów: magazyn × dzień) |
| Przewoźnik, Paczka, Pozycja w paczce | `core.carrier`, `core.shipment`, `core.shipment_line` |
| Sprawa RMA, Pozycja sprawy, Zmiana statusu sprawy, Przyczyna, Sztuka | `core.rma_case`, `core.rma_line`, `core.rma_status`, `core.return_reason`, `core.item_unit` |
| Przebieg ładowania | `staging.load_run` oraz `staging.load_count` (liczności dla kroku i tabeli, ADR-005) |
| Odrzucony rekord, Kompletność źródła, Dzień kalendarza | `staging.reject_log`, `core.source_completeness`, `core.calendar_day` |

## Strefa core

W core trzymam dane oczyszczone i powiązane ze sobą, w postaci znormalizowanej. Mart buduję z core, nigdy bezpośrednio ze staging.

### A: produkt i asortyment

![Core, obszar A: produkt i asortyment](diagramy/L1-core-produkt.png)

| Tabela | Jeden wiersz to | Klucz naturalny | Uwagi |
| --- | --- | --- | --- |
| `core.category` | kategoria albo podkategoria | `category_code` | podkategoria ma `parent_category_id`, a `slow_moving_days` to próg zalegania (K-03) |
| `core.brand` | marka | `brand_code` | |
| `core.product` | model produktu | `product_code` z ERP | |
| `core.sku` | sprzedawane i magazynowane SKU, także zestaw | `sku_code` z ERP | `is_bundle`; `is_seasonal` (dla FR-22 średnia z 90 dni zamiast 30); `withdrawn_on` (FR-10). SKU „nieznany” ma `sku_id = -1` |
| `core.sku_alias` | kod SKU w innym systemie | `source_system`, `alias_type`, `alias_code` | EAN, oferta sklepu, oferta marketplace (FR-05) |
| `core.bundle_component` | składnik zestawu z ilością | `bundle_sku_id`, `component_sku_id` | koszt zestawu to suma kosztów składników razy ich ilości (K-02) |
| `core.sku_cost_version` | pełny koszt jednostkowy SKU w okresie | `sku_id`, `valid_from` | SCD2, średnia ważona z przyjęć (FR-04, ADR-004); `is_complete` mówi, czy koszt obejmuje transport i cło |
| `core.sku_price_version` | cena katalogowa netto SKU w kanale w okresie | `sku_id`, `channel_id`, `valid_from` | SCD2 (NFR-08); mart jej nie potrzebuje, więc zostaje tylko w core |

### B: sprzedaż

![Core, obszar B: sprzedaż](diagramy/L2-core-sprzedaz.png)

| Tabela | Jeden wiersz to | Klucz naturalny | Uwagi |
| --- | --- | --- | --- |
| `core.channel` | kanał sprzedaży | `channel_code` | kolejne kanały dodaję jako wiersze (NFR-B07) |
| `core.sales_order` | zamówienie w kanale | `channel_id`, `order_number` | `order_type` to `sale` albo `exchange` (wymiana ma też `rma_case_id`, K-07); `paid_at` to najwcześniejsza płatność (ADR-003); `is_guest` odróżnia gościa od klienta z kontem; prowizja podana dla całego zamówienia i jej część nieprzypisana (FR-29) |
| `core.sales_payment` | potwierdzona płatność | `order_id`, `source_payment_id` | kwota brutto z VAT; służy tylko do ustalenia `paid_at` i do uzgodnień |
| `core.sales_order_status` | przejście zamówienia do statusu | `order_id`, `status_code`, `changed_at` | historię tylko dopisuję; status bieżący to ostatnia zmiana (K-06). Gdy dwie zmiany mają ten sam `changed_at`, wygrywa status dalszy w cyklu życia: `placed`, `paid`, `shipped`, `delivered`, a `cancelled` jest zawsze końcem (`core.current_order_status`, kontrola J-13) |
| `core.sales_order_line` | pozycja zamówienia (jeden SKU z ilością) | `order_id`, `line_no` | rabaty, przydział rabatu koszykowego, `line_net_pln`, skopiowany `unit_cost_pln` (ADR-004) ze statusem kosztu (pełny, niepełny, brak), prowizja (pusta, gdy brak danych; FR-29), a przy wymianie `original_order_line_id` |
| `core.promotion` | promocja albo kod rabatowy | `promotion_code` | R-12 |
| `core.sales_correction` | korekta z jednej zatwierdzonej pozycji sprawy | `rma_line_id` | kwota ujemna, okres zatwierdzenia (FR-08, K-10). Tylko do pozycji sprawy z `resolution_code = refund`. `approved_on` to `decided_on` tej pozycji, a `order_line_id` i `quantity` są takie same jak w sprawie; pilnują tego wyzwalacze, także przy późniejszej zmianie sprawy (B-16, FR-08). Zwroty pieniędzy jednej pozycji nie przekraczają sprzedanych sztuk ani jej wartości netto, a sztuka z numerem seryjnym dostaje zwrot najwyżej raz; pilnuje tego wyzwalacz przy `COMMIT` |
| `core.sales_plan` | plan netto | `plan_month`, `channel_id`, `plan_version` | pusty kanał oznacza plan całej firmy (K-17), dlatego klucz unikalny ma opcję `NULLS NOT DISTINCT` (etap 6) |

### C: klienci, ruch na stronie i marketing

![Core, obszar C: klienci, ruch na stronie i marketing](diagramy/L3-core-klienci-ruch.png)

| Tabela | Jeden wiersz to | Klucz naturalny | Uwagi |
| --- | --- | --- | --- |
| `core.customer` | klient wspólny dla kanałów | `customer_hash` (skrót z solą, ADR-006) | z danych adresowych tylko miasto i kod pocztowy; `first_paid_at` dla FR-15 |
| `core.customer_segment_version` | segment klienta w okresie | `customer_id`, `valid_from` | B2C albo B2B, SCD2 (ADR-004) |
| `core.customer_channel_account` | konto klienta w kanale | `channel_id`, `account_hash` | konta łączę według zasad z GB-17 |
| `core.web_session` | sesja na stronie | `source_session_id` | urządzenie, źródło, medium, kampania, zgoda (K-15) |
| `core.web_event` | zdarzenie w sesji | `source_event_id` | SKU opcjonalne, potrzebne do lejka karty produktu (FR-18) |
| `core.cart` | koszyk | `source_cart_id` | najwyżej jedno zamówienie (R-09) |
| `core.campaign`, `core.campaign_cost` | kampania oraz jej koszt za dzień | `campaign_code` oraz `campaign_id`, `cost_date` | dzień z kosztem 0 zł ma wiersz, dzień bez danych nie ma go wcale (FR-16). Kampania „nieprzypisane” dla nieznanego kodu w sesji ma `campaign_id = -1` (RZ-03) |

### D: magazyn i logistyka

![Core, obszar D: magazyn i logistyka](diagramy/L4-core-magazyn.png)

| Tabela | Jeden wiersz to | Klucz naturalny | Uwagi |
| --- | --- | --- | --- |
| `core.warehouse` | magazyn | `warehouse_code` | nowy magazyn to nowy wiersz (NFR-B07) |
| `core.stock_file` | dostarczony plik stanów magazynu za dzień | `warehouse_id`, `snapshot_date` | brak wiersza oznacza, że pliku nie było, czyli brak danych (FR-19, K-09) |
| `core.stock_snapshot` | stan SKU w pliku | `stock_file_id`, `sku_id` | stan fizyczny, zarezerwowany, dostępny i uszkodzony |
| `core.goods_receipt` | przyjęcie SKU do magazynu | `source_receipt_id` | koszt jednostkowy z transportem i cłem oraz znacznik, czy koszt jest pełny (FR-04, FR-24) |
| `core.carrier` | przewoźnik | `carrier_code` | |
| `core.shipment` | paczka | `source_shipment_id` | daty, obiecany termin, region (K-16), koszt (FR-29) |
| `core.shipment_line` | część pozycji zamówienia w paczce | `shipment_id`, `order_line_id` | suma ilości we wszystkich paczkach nie może przekroczyć ilości w pozycji (B-04); pozycja pochodzi z tego samego zamówienia co paczka (B-16). Obie reguły pilnują wyzwalacze |

### E: zwroty i reklamacje

![Core, obszar E: zwroty i reklamacje](diagramy/L5-core-zwroty.png)

| Tabela | Jeden wiersz to | Klucz naturalny | Uwagi |
| --- | --- | --- | --- |
| `core.rma_case` | sprawa klienta | `channel_id`, `source_case_id` | dotyczy jednego zamówienia (K-11); rodzaje: odstąpienie, reklamacja, korekta płatności |
| `core.rma_line` | pozycja zamówienia objęta sprawą | `rma_case_id`, `line_no` | przyczyna zgłoszona i zweryfikowana oraz kod źródłowy; daty zgłoszenia, weryfikacji, decyzji (`decided_on`, dzień korekty) i przekazania do sprzedaży. Pozycja pochodzi z zamówienia sprawy (B-16). Zmiana rozstrzygnięcia, dnia decyzji albo liczby sztuk wymaga poprawienia korekty w tej samej transakcji. Przy korekcie płatności `correction_net_pln` to kwota ze źródła; ta sprawa nie oddaje sztuki do sprzedaży i nie kończy się wymianą ani naprawą |
| `core.rma_status` | przejście sprawy do etapu | `rma_case_id`, `status_code`, `changed_at` | historię tylko dopisuję (FR-OBS-07) |
| `core.return_reason` | pozycja wspólnego słownika przyczyn | `reason_code` | przyczyna „nieznana” dla kodu bez mapowania ma `reason_id = -1` (RZ-04) |
| `core.item_unit` | sztuka z numerem seryjnym | `sku_id`, `serial_number` | opcjonalna dla pozycji sprawy (K-12) |

### Ładowanie danych i dane wspólne

![Ładowanie danych i dane wspólne](diagramy/L6-ladowanie-i-wspolne.png)

| Tabela | Jeden wiersz to | Klucz | Uwagi |
| --- | --- | --- | --- |
| `staging.load_run` | uruchomienie ładowania jednego źródła | `run_id` | |
| `staging.load_count` | liczności tabeli w jednym kroku przebiegu | `run_id`, `step`, `table_name` | `step` to import albo transformacja; odczytane = przyjęte + odrzucone (ADR-005) |
| `staging.load_file` | dostarczony plik | `source_system`, `file_hash` | ten sam plik nie zostanie wczytany drugi raz (NFR-03) |
| `staging.reject_log` | odrzucony rekord albo rozbieżność | `reject_id` | `kind` to odrzucenie albo rozbieżność, `record_key` to klucz naturalny rekordu (ADR-005) |
| `core.source_completeness` | dzień, do którego dane źródła (i kanału) są kompletne | `source_system`, `channel_id` | FR-28, NFR-10 |
| `core.calendar_day` | dzień kalendarza | `date_day` | dni robocze i święta (FR-21), cała historia i rok naprzód |

## Strefa mart

Mart to zestaw schematów gwiazdy. Każdy fakt ma opisane ziarno, a raport łączy różne fakty wyłącznie przez wspólne wymiary.

### Fakty i ich wymiary

| Fakt | Jeden wiersz to | Daty | Produkt | Klient | Kanał | Kampania | Promocja | Magazyn | Przewoźnik | Przyczyna |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fact_sales_line` | pozycja opłaconego zamówienia sprzedaży | sprzedaż, złożenie | tak | tak | tak | tak | tak | | | |
| `fact_order` | złożone zamówienie, także nieopłacone | złożenie, sprzedaż | | tak | tak | tak | | | | |
| `fact_sales_correction` | korekta z zatwierdzonej pozycji sprawy; `is_payment_correction` odróżnia korektę płatności od zwrotu sztuk | zatwierdzenie, sprzedaż | tak | tak | tak | | | | | |
| `fact_stock_daily` (migawka) | stan SKU w magazynie na koniec dnia | dzień | tak | | | | | tak | | |
| `fact_stock_file` | plik stanów magazynu za dzień, dostarczony albo nie | dzień | | | | | | tak | | |
| `fact_goods_receipt` | przyjęcie SKU | przyjęcie | tak | | | | | tak | | |
| `fact_shipment` | paczka | złożenie, wysyłka, doręczenie, termin | | | tak | | | tak | tak | |
| `fact_sales_plan` | plan: miesiąc × kanał × wersja | miesiąc | | | tak | | | | | |
| `fact_web_session` | sesja na stronie | dzień | | | | tak | | | | |
| `fact_product_funnel_daily` | dzień × SKU (tylko zdarzenia ze zgodą) | dzień | tak | | | | | | | |
| `fact_cart` | koszyk | utworzenie | | | | | | | | |
| `fact_campaign_cost` | dzień × kampania | dzień | | | | tak | | | | |
| `fact_rma_line` | pozycja sprawy RMA | zgłoszenie, weryfikacja, sprzedaż | tak | tak | tak | | | | | tak (dwa razy) |
| `fact_source_reconciliation` | rekord źródłowy z różnicą kwoty względem raportu | miesiąc | | | tak | | | | | |

Wymagania z PDF (R-03) są spełnione: jest 14 faktów o różnym ziarnie, w tym migawka, 9 wymiarów i dwa wymiary z SCD2.

### Sprzedaż i korekty

![Mart: sprzedaż i korekty](diagramy/M1-mart-sprzedaz.png)

Do `fact_sales_line` trafia pozycja zamówienia typu `sale`, które ma `paid_at` i nie zostało anulowane przed płatnością (FR-02, ADR-003). Anulowanie po płatności nie usuwa wiersza, a zwrot pojawia się osobno w `fact_sales_correction`.

| Kolumna | Jak ją wyznaczam |
| --- | --- |
| `sale_date_key` | data z `paid_at` w strefie Europe/Warsaw |
| `order_date_key` | data z `ordered_at` w strefie Europe/Warsaw |
| `product_key` | wersja `dim_product` ważna w dniu złożenia zamówienia (ADR-004) |
| `customer_key` | wersja `dim_customer` ważna w dniu złożenia; gość bez identyfikatora dostaje `-1` |
| `campaign_key` | kampania sesji, z którą zamówienie jest jednoznacznie powiązane (FR-14). Brak powiązania, konflikt identyfikatorów (to samo zamówienie w kilku sesjach) albo sesja bez zgody daje `-1` „nieprzypisane”, a sesja bez kampanii `-2` „brak kampanii”, bo nieokreślone źródło to nie wejście bezpośrednie (FR-13) |
| `is_first_order` | czy to pierwsze opłacone zamówienie sprzedaży klienta: wcześniej (według czasu płatności, przy remisie według numeru zamówienia) klient nie opłacił żadnego; zamówienie gościa ma „nie” (FR-15) |
| `basket_discount_pln` | przydział rabatu koszykowego proporcjonalny do wartości po rabatach produktowych; grosze metodą największych reszt, przy remisie według rosnącego `line_no` (FR-01, NFR-09) |
| `cogs_pln` | `quantity × unit_cost_pln`; puste, gdy koszt jest nieznany (FR-04) |
| `cost_status` | `pełny`, `niepełny` (przyjęcie bez transportu albo cła) albo `brak`; marżę pozycji liczę tylko przy koszcie pełnym (FR-04) |
| `commission_pln` | prowizja z pozycji źródła albo przydział prowizji zamówienia (FR-29); pusta, gdy źródło nie podało prowizji |
| `shipment_cost_pln` | koszt paczek podzielony na pozycje proporcjonalnie do wartości netto części pozycji w danej paczce (FR-29); puste przed wysyłką. Transformacja dołącza paczki złączeniem lewostronnym (LEFT JOIN), więc pozycja bez paczki zostaje w fakcie z pustym kosztem |

Podstawowe miary (słownik GB-04):

- sprzedaż netto to `SUM(line_net_pln)`;
- liczba zamówień to `COUNT(DISTINCT order_id)`;
- AOV to sprzedaż netto podzielona przez liczbę zamówień;
- marża to `SUM(line_net_pln) - SUM(cogs_pln)`, liczona tylko z wierszy z kosztem pełnym, a obok podaję liczbę wierszy z kosztem niepełnym albo bez kosztu;
- wynik po prowizji to marża minus `SUM(commission_pln)`; prowizję nieprzypisaną raport pokazuje osobno, z `fact_order`;
- sprzedaż po korektach to sprzedaż netto plus `SUM(fact_sales_correction.net_amount_pln)`.

W `fact_sales_correction` kwoty są ujemne. `net_amount_pln` to minus wartość netto zwróconych sztuk albo minus kwota korekty płatności, a `cogs_reversal_pln` to minus koszt zwróconych sztuk, ale tylko wtedy, gdy sztuka wróciła do zapasu sprzedażnego (FR-08). Dzięki temu suma obu faktów daje wynik po korektach, a sprzedaż pierwotna zostaje bez zmian.

Reguła wyliczenia korekty (FR-08):

- korekta płatności (sprawa `payment_correction`) to minus kwota netto ze źródła (`correction_net_pln`); nie zwraca sztuk, nie odwraca kosztu i nie oddaje towaru do zapasu;
- przy zwrocie sztuk kwota to wartość netto pozycji po rabatach razy liczba zwróconych sztuk przez liczbę sprzedanych, zaokrąglona do grosza;
- przy kilku zwrotach jednej pozycji zaokrągla się narastająco, kolejno według dnia decyzji i numeru korekty: kwota kolejnego zwrotu to różnica zaokrąglonych wartości po nim i przed nim, więc zwrot wszystkich sztuk daje dokładnie całą wartość pozycji (pozycja 3 szt. za 100 zł: -33,33, -33,34 i -33,33 zł);
- zwrot nie może być większy niż wartość pozycji, która została po wcześniejszych korektach: po korekcie płatności 10 zł zwrot jedynej sztuki za 90 zł wynosi -80 zł;
- wszystkie zwroty pieniędzy jednej pozycji, bez względu na rodzaj sprawy, obejmują najwyżej tyle sztuk, ile sprzedano, i razem najwyżej jej wartość netto. Sztuka z numerem seryjnym dostaje zwrot pieniędzy najwyżej raz. Kilka spraw tej samej sztuki jest dozwolonych (reklamacja z naprawą, a potem odstąpienie), ale pieniądze wracają tylko raz. Zwrot sztuki z zamówienia wymiany liczy się do pozycji pierwotnej (K-07);
- koszt odwraca się tylko przy powrocie sztuki do zapasu sprzedażnego (`returned_to_sale_on` w sprawie) i pełnym koszcie pozycji: koszt jednostkowy razy liczba sztuk; przy koszcie niepełnym albo jego braku `cogs_reversal_pln` zostaje pusty;
- kanał, produkt, klient i dzień sprzedaży korekty są takie jak w pierwotnej pozycji sprzedaży.

Limit zwrotów pilnuje wyzwalacz przy `COMMIT`. Przed sprawdzeniem blokuje on wiersz pozycji (`core.lock_order_line`), więc dwie równoległe transakcje nie przekroczą limitu razem. Blokada działa przy `READ COMMITTED`, dlatego paczki i korekty sprzedaży zapisuje się tylko przy tym poziomie izolacji, domyślnym w PostgreSQL. Kontrole jakości w bramce publikacji widzą dane swojej transakcji, dlatego transformację do core i mart uruchamiam jednym przebiegiem naraz. Regułę sprawdzają też kontrole J-16, J-19, J-21 i J-22 (etap 7).

### Zamówienia złożone i uzgodnienie ze źródłem

![Mart: zamówienia złożone i uzgodnienie ze źródłem](diagramy/M6-mart-zamowienia-uzgodnienie.png)

`fact_sales_line` ma tylko pozycje opłacone, więc nie wystarcza do konwersji, która liczy wszystkie złożone zamówienia sklepu (FR-12). Dlatego `fact_order` ma jeden wiersz na każde złożone zamówienie, także nieopłacone, anulowane przed płatnością i bez sesji. Nieopłacone zamówienie ma `sale_date_key = -1`.

- Zamówienia na 100 mierzonych sesji to 100 × liczba zamówień sklepu według `order_date_key` podzielona przez liczbę sesji ze zgodą z `fact_web_session`.
- Odsetek mierzonych sesji z zakupem to liczba różnych `session_id` w `fact_order` podzielona przez liczbę sesji ze zgodą.
- `campaign_key` i `session_id` wyznaczam według tej samej reguły atrybucji co w `fact_sales_line`.
- `unassigned_commission_pln` to prowizja zamówienia, której nie dało się rozdzielić na pozycje, bo ich wartość netto wynosi 0 zł (FR-29). Suma prowizji pozycji i tej kwoty równa się prowizji ze źródła.

`fact_source_reconciliation` obsługuje FR-30. Jeden wiersz to rekord źródłowy (zamówienie albo korekta), którego kwota w raporcie różni się od kwoty w źródle. Wiersz ma miesiąc, kanał, identyfikator ze źródła, obie kwoty, różnicę liczoną jako źródło minus raport i przyczynę z katalogu błędów z etapu 5. Gdy przyczyna jest nieznana, kod to `BRAK`. Przez `run_id`, `load_file_id` i `row_no` finanse przechodzą do przebiegu ładowania i wiersza pliku. Fakt buduje transformacja z `staging.reject_log` i z uzgodnienia kwot zamówienia: sumy pozycji z wartością zamówienia (RZ-07) i prowizji (RZ-10). Wiersz z przyczyną z rejestru ma w nim wpis z tym samym kluczem, przebiegiem i plikiem. Rozbieżność zamówienia ma klucz „KANAŁ|numer”, kanał zamówienia i miesiąc sprzedaży (płatności, a bez niej złożenia). Przy różnicy wartości (RZ-07, RZ-08) kwota raportu to wartość netto pozycji zamówienia w `fact_sales_line`. Jeden rekord źródłowy ma jeden wiersz na przyczynę w przebiegu. Sprawdzają to kontrole J-38 i, dla prowizji, J-03.

Przykład z testu TC-FR-30-01: w kopii źródła zamówienie na 120 zł występuje dwa razy. Do core trafia jedno, a w fakcie pojawia się wiersz z kwotą źródła 240 zł, kwotą raportu 120 zł, różnicą +120 zł i przyczyną „zdublowany wiersz”. Sprzedaż raportowana się nie zmienia.

### Magazyn

![Mart: magazyn](diagramy/M2-mart-magazyn.png)

- `fact_stock_daily` ma wiersze tylko z dostarczonych plików. Ziarno to dzień, magazyn i SKU: jeden SKU ma w danym dniu jeden wiersz, nawet gdy wersje produktu się zmieniają. Klucz tabeli zawiera `product_key`, więc tę regułę sprawdza kontrola J-12. `product_key` wskazuje wersję ważną w dniu migawki, więc `stock_value_pln` to `qty_physical × unit_cost_pln` z tego dnia (FR-22).
- `fact_stock_file` ma jeden wiersz na każdy magazyn i dzień kalendarza, także wtedy, gdy plik nie przyszedł (`file_status = 'brak'`). Raport pokazuje wtedy „brak danych” zamiast zera (FR-19, FR-23). `missing_rows` to liczba aktywnych SKU, których zabrakło w dostarczonym pliku. Każdy taki brak transformacja zapisuje w `staging.reject_log` jako błąd B-05 z kluczem „dzień|magazyn|SKU”, więc `missing_rows` to liczba tych wpisów dla dnia i magazynu. Plik, który nie przyszedł, nie ma ani liczby wierszy, ani braków. Sprawdza to kontrola J-30.
- `fact_goods_receipt` daje datę przyjęcia potrzebną do reguły zalegania (FR-24).
- Szacunek utraconej sprzedaży (FR-23) raport liczy z `fact_stock_daily` i `fact_sales_line`. Cena to średnia ważona sztukami z 30 dni kalendarzowych przed pierwszym dniem ciągłego braku, tylko z dni z potwierdzoną dostępnością, i obowiązuje przez cały brak. Dzień bez pomiaru nie jest dniem braku. Bez sprzedaży w oknie raport pokazuje „brak podstawy do wyceny”.

### Logistyka i plan

![Mart: logistyka i plan](diagramy/M3-mart-logistyka-plan.png)

- W `fact_shipment` brak wysyłki albo doręczenia oznaczam kluczem daty `-1`. `shipped_by_cutoff` sprawdza, czy paczka wyszła w wymaganym dniu. Zamówienie opłacone w dniu roboczym do 14:00 włącznie powinno wyjść tego samego dnia, a opłacone później albo w dzień wolny w następnym dniu roboczym. `is_on_time` porównuje dzień doręczenia z obiecanym terminem. `working_days_to_delivery` to liczba dni roboczych od dnia nadania włącznie do dnia doręczenia bez niego, więc nadanie w piątek i doręczenie w poniedziałek daje 1. Paczka bez wysyłki albo doręczenia ma te pola puste. Obie reguły są w bazie jako funkcje `core.required_ship_day` i `core.working_days_between`, z których korzysta transformacja i kontrola J-28. Zamówienie uznaję za dostarczone na czas, gdy na czas dotarła każda jego paczka (FR-21).
- W `fact_sales_plan` plan całej firmy ma kanał specjalny `0` „Cała firma”, więc nie trzeba go dzielić na kanały (K-17). Raport porównuje wykonanie z jedną wybraną wersją i jednym zakresem. Planu firmy nie dzielę na SKU i nie sumuję z planami kanałów.

### Ruch na stronie i marketing

![Mart: ruch na stronie i marketing](diagramy/M4-mart-ruch.png)

- `fact_web_session` ma flagi kolejnych etapów lejka w obrębie jednej sesji (FR-11). Flaga etapu oznacza, że sesja ma zdarzenie tego typu, `placed_order` to zdarzenie `purchase`, a `event_count` to liczba wszystkich zdarzeń sesji. Puste źródło i medium zapisuję jako „(brak)”, bo źródło nieokreślone to nie wejście bezpośrednie (FR-13). Sesje bez zgody też są w fakcie, z `has_consent = false`, ale lejek, konwersja i atrybucja je pomijają (NFR-05). Ruch łączny raport pokaże dopiero wtedy, gdy zespół potwierdzi, że takie sesje to dozwolone źródło. Do tego czasu ma status „niedostępny”.
- `fact_product_funnel_daily` to agregat dzień × SKU, liczony tylko ze zdarzeń ze zgodą (FR-18). Raport nie musi wtedy czytać miliona zdarzeń (NFR-01). `purchased_lines` to liczba pozycji zamówień, a nie sztuk, więc pozycja z trzema sztukami liczy się raz. Zakup przypisuję do dnia złożenia zamówienia. Dla kategorii raport dzieli sumę zakupów przez sumę wyświetleń, a przy zerowej liczbie wyświetleń pokazuje „brak podstawy”.
- W `fact_cart` porzucony koszyk to koszyk z co najmniej jednym produktem, z którego w ciągu 24 h nie powstało zamówienie (R-09).
- CAC i ROAS raport liczy z `fact_campaign_cost` i `fact_sales_line`, łącząc je przez wymiary daty i kampanii (FR-17).

### Zwroty i reklamacje

![Mart: zwroty i reklamacje](diagramy/M5-mart-zwroty.png)

- `sale_date_key` to data pierwszej płatności pierwotnej sprzedaży i od niej liczę okna: zwrot zweryfikowany do 45. dnia włącznie (FR-26), reklamacja zgłoszona do 90. dnia włącznie (FR-27).
- `counted_quantity` liczy każdą sztukę raz (FR-27). Sztuka z numerem seryjnym ma 1 w pierwszej sprawie (według dnia zgłoszenia, a przy remisie numeru pozycji sprawy) i 0 w kolejnych. Pozycje bez numeru liczą zgłoszone sztuki, ale razem ze sztukami z numerem najwyżej tyle, ile sprzedano. Korekta płatności nie jest zwrotem ani reklamacją, więc ma `counted_quantity` 0. `quantity` zostaje taka, jak w źródle. Tę regułę sprawdza kontrola J-23.
- Każda pozycja sprawy z core ma jeden wiersz w `fact_rma_line` z tą samą sprawą, rodzajem, sztukami, rozstrzygnięciem, sposobem realizacji, numerem seryjnym i dniami zgłoszenia i weryfikacji. `order_line_id` wskazuje pozycję pierwotnej sprzedaży, a dzień sprzedaży, dni od sprzedaży, wartość pierwotna (wartość netto pozycji razy udział zgłoszonych sztuk), kanał, produkt i klient pochodzą z tej pozycji. Wszystko to sprawdza kontrola J-24.
- Zamówienie wymiany nie tworzy sprzedaży. Reklamacja sztuki z wymiany wskazuje pierwotną pozycję przez `original_order_line_id` (K-07).
- Sztuka seryjna jest przypisana do fizycznej pozycji wydania; liczba przypisanych sztuk nie może przekraczać jej `quantity` (J-39). Jeżeli pozycja sprawy wskazuje sztukę, fizyczna pozycja i SKU sztuki muszą być zgodne z pozycją sprawy (J-40). Wymiana ma własną pozycję i może mieć nowy numer seryjny; do pierwotnej sprzedaży jest mapowana w mart. Nie ograniczamy liczby różnych fizycznych sztuk z wymian przez limit pozycji pierwotnej. Reguły J-39 i J-40 zatrzymują publikację mart przy naruszeniu.

### Wymiary

| Wymiar | Typ | Rekordy specjalne | Uwagi |
| --- | --- | --- | --- |
| `dim_date` | stały | `-1` brak daty | budowany z `core.calendar_day` |
| `dim_product` | SCD2 (koszt) | `-1` nieznane SKU | wersja wymiaru odpowiada wersji kosztu SKU; nazwy i kategorie nadpisuję we wszystkich wersjach (SCD1), bo raporty pokazują bieżącą hierarchię |
| `dim_customer` | SCD2 (segment) | `-1` klient nieustalony (gość) | bez danych osobowych |
| `dim_channel` | SCD1 | `0` cała firma, `-1` nieznany | |
| `dim_campaign` | SCD1 | `-1` nieprzypisane (brak sesji, brak zgody albo nieznany kod, RZ-03), `-2` brak kampanii | |
| `dim_promotion` | SCD1 | `-1` bez promocji | |
| `dim_warehouse`, `dim_carrier`, `dim_return_reason` | SCD1 | `-1` nieznany | |

Wersje `dim_product` i `dim_customer` odpowiadają wersjom kosztu i segmentu w core jeden do jednego: ten sam początek, koniec i wartość. SKU bez wersji kosztu ma jedną otwartą wersję bez kosztu, a klient bez historii segmentu jedną otwartą wersję „nieustalony”. Wersja bieżąca to ta bez daty końca. Sprawdza to kontrola J-36. Pozostałe wymiary mają te same kody i nazwy co słowniki w core, `dim_date` to `core.calendar_day`, a rekordy specjalne mają klucze, kody i nazwy z tabeli powyżej (kontrola J-37).

Poza diagramami są jeszcze dwa obiekty pomocnicze. Tabela `mart.security_user_category` (`report_user`, `category_id`) służy do RLS dla category managera (R-13). Widok `mart.source_completeness`, zbudowany na `core.source_completeness`, pozwala oznaczyć okresy „w trakcie obserwacji” (FR-28).

## Decyzje projektu logicznego

| Nr | Decyzja | Uzasadnienie |
| --- | --- | --- |
| L-01 | W core i mart używam kluczy zastępczych, a klucz naturalny jest UNIQUE | złączenia są stabilne, a ponowne ładowanie nie tworzy duplikatów (NFR-03) |
| L-02 | Klucz obcy w fakcie nigdy nie jest pusty, braki wskazują rekordy specjalne | raport nie gubi wierszy przy złączeniach, więc sumy zgadzają się ze źródłem (NFR-02) |
| L-03 | Wersję kosztu i segmentu wybieram na dzień złożenia zamówienia | jedna reguła dla obu SCD2, zgodna z ADR-004 |
| L-04 | Koszt jednostkowy kopiuję na pozycję w core i w fakcie | marża historyczna nie zależy od złączenia z wymiarem (ADR-004, NFR-08) |
| L-05 | Korekty trzymam w osobnym fakcie, z kwotami ujemnymi | sprzedaż pierwotna się nie zmienia, a wynik po korektach to zwykła suma (FR-08) |
| L-06 | Status pliku stanów to osobny fakt w układzie dzień × magazyn | odróżniam brak danych od zera i od błędu (FR-19) |
| L-07 | Lejek karty produktu przechowuję jako dzienny agregat | raport działa szybko przy milionie zdarzeń (NFR-01) |
| L-08 | Koszt paczek przypisuję do pozycji już w fakcie sprzedaży | raport nie musi łączyć sprzedaży z paczkami, więc paczki nie mnożą wierszy (FR-20, FR-29) |
| L-09 | Plan całej firmy ma w mart kanał specjalny „Cała firma” | planu nie trzeba dzielić na kanały, a klucz obcy nie jest pusty (K-17, L-02) |
| L-10 | Cena SKU jako SCD2 jest tylko w core | żaden raport z listy FR jej nie używa, wymagana jest tylko historia (NFR-08) |
| L-11 | Złożone zamówienia mają osobny fakt `fact_order` | konwersja liczy także nieopłacone zamówienia, a prowizja nieprzypisana ma swoje miejsce (FR-12, FR-29) |
| L-12 | Rozbieżności względem źródła są faktem w mart, a nie tylko wpisem w staging | raport nie czyta staging, a finanse muszą przejść od miesiąca do rekordu i przebiegu (FR-30, ADR-006) |
| L-13 | Pozycja ma status kosztu: pełny, niepełny albo brak | niepełny koszt nie zawyża marży i nie myli się z brakiem kosztu (FR-04, NFR-11) |

## Przykład: zamówienie SKL-000123

Dane w przykładzie są syntetyczne. Sprawdzam na nim, czy tabele dają ten sam wynik, który policzyłem ręcznie w etapie 3, i czy działają reguły z ADR-003, ADR-004, FR-08, FR-19 i FR-29.

Zamówienie `SKL-000123` złożono w sklepie internetowym. Klient 501 był w segmencie B2C do 31.10.2026, a od 1.11 jest w B2B. Zamówienie przyszło z sesji 7001, w której była kampania `JESIEN-26`.

| Zdarzenie | Czas (Warszawa) |
| --- | --- |
| złożenie zamówienia | 14.10.2026 23:50 |
| potwierdzenie płatności | 15.10.2026 00:20 |
| paczka P1 (SKU A, 2 szt., magazyn W1): wysyłka i doręczenie | 15.10 13:10 i 16.10 12:00, termin 17.10, koszt 12,00 zł |
| paczka P2 (SKU B, 1 szt., magazyn W2, podział z powodu braku w W1): wysyłka i doręczenie | 16.10 09:00 i 17.10 11:00, termin 17.10, koszt 10,00 zł |
| zwrot SKU B: zgłoszenie, potem weryfikacja i przekazanie do sprzedaży | 20.10, potem 24.10 |
| nowa dostawa SKU A zmienia koszt z 30,00 zł na 32,00 zł | od 15.10 |

### Tabele core

`core.sku_cost_version`

| sku_cost_version_id | SKU | valid_from | valid_to | unit_cost_pln |
| --- | --- | --- | --- | --- |
| 101 | A | 2026-09-01 | 2026-10-14 | 30,00 |
| 102 | A | 2026-10-15 | | 32,00 |
| 103 | B | 2026-08-01 | | 60,00 |

W `core.sales_order` zamówienie ma identyfikator 9001: kanał SHOP, numer `SKL-000123`, typ `sale`, klient 501, sesja 7001, `ordered_at` 14.10 23:50, `paid_at` 15.10 00:20 (jedyna płatność w `core.sales_payment`), rabat koszykowy 20,00 zł, opłata za dostawę 0,00 zł. W `core.sales_order_status` są 4 wiersze: złożone, opłacone, wysłane, doręczone.

`core.sales_order_line`

| order_line_id | line_no | SKU | ilość | cena | wartość | rabat koszykowy | line_net_pln | unit_cost_pln |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 90011 | 1 | A | 2 | 50,00 | 100,00 | 20 × 100/200 = 10,00 | 90,00 | 30,00 (wersja 101, ważna 14.10) |
| 90012 | 2 | B | 1 | 100,00 | 100,00 | 10,00 | 90,00 | 60,00 |

W `core.shipment` i `core.shipment_line` paczka P1 zawiera pozycję 90011 (2 szt.), a P2 pozycję 90012 (1 szt.).

Zwrot zapisuje się jako sprawa `core.rma_case` 3001 (odstąpienie od umowy, zamówienie 9001) z pozycją `core.rma_line` 30011 (pozycja 90012, 1 szt., weryfikacja, decyzja i przekazanie do sprzedaży 24.10). Z niej powstaje korekta `core.sales_correction` 4001: zatwierdzona 24.10, -90,00 zł sprzedaży i -60,00 zł kosztu, bo towar wrócił do zapasu.

### Tabele mart

`dim_product` ma trzy wersje: 1101 (A, 30,00 zł, od 1.09 do 14.10), 1102 (A, 32,00 zł, od 15.10) i 1201 (B, 60,00 zł). `dim_customer` ma dwie: 5011 (klient 501, B2C, do 31.10) i 5012 (klient 501, B2B, od 1.11).

`fact_sales_line`

| order_line_id | sale_date_key | order_date_key | product_key | customer_key | line_net_pln | cogs_pln | shipment_cost_pln |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 90011 | 20261015 | 20261014 | 1101 (30 zł, nie 32 zł) | 5011 (B2C) | 90,00 | 60,00 | 12,00 |
| 90012 | 20261015 | 20261014 | 1201 | 5011 | 90,00 | 60,00 | 10,00 |

- `fact_sales_correction`: korekta 4001, zatwierdzenie 20261024, sprzedaż 20261015, produkt 1201, `net_amount_pln` -90,00, `cogs_reversal_pln` -60,00.
- `fact_shipment`: paczki P1 i P2, obie dotarły na czas. Płatność była w czwartek 15.10 o 00:20, czyli przed godziną graniczną 14:00. P1 wyszła tego samego dnia, więc `shipped_by_cutoff` ma wartość „tak”, a P2 wyszła dzień później z drugiego magazynu, więc „nie”.
- `fact_rma_line`: pozycja 30011, zgłoszenie 20261020, weryfikacja 20261024, sprzedaż 20261015, zgłoszenie 5 dni po sprzedaży, `counted_quantity` 1, wartość 90,00 zł.

### Wynik raportu za październik 2026

| Miara | Wynik | Co sprawdza |
| --- | --- | --- |
| Sprzedaż netto | 180,00 zł, zaksięgowana 15.10 | ADR-003: liczy się dzień płatności, a nie złożenia |
| Liczba zamówień i AOV | 1 zamówienie, AOV 180,00 zł | dwie pozycje i dwie paczki nie zwiększają liczby zamówień |
| Koszt sprzedanych towarów i marża | 120,00 zł i 60,00 zł (33,33%) | ADR-004: koszt A z 14.10 (30 zł), chociaż nowy koszt obowiązuje już od dnia sprzedaży |
| Segment | B2C | liczy się wersja klienta z dnia złożenia zamówienia |
| Korekty | -90,00 zł sprzedaży i -60,00 zł kosztu, zaksięgowane 24.10 | FR-08: sprzedaż pierwotna z 15.10 się nie zmienia |
| Po korektach | sprzedaż 90,00 zł, marża 30,00 zł | suma dwóch faktów |
| Wynik po kosztach paczek | 60,00 zł - 22,00 zł = 38,00 zł | FR-29 |
| Wskaźnik zwrotów | 90 / 180 = 50% | FR-26: weryfikacja 9 dni po płatności, czyli w limicie 45 dni; okres jest „w trakcie obserwacji” do 45 dni po końcu miesiąca |
| Terminowość | 100% (1 z 1 zamówień) | FR-21: obie paczki na czas |

Do tego samego dnia dodałem przypadek z migawką stanów. 15.10 magazyn W1 przysłał plik bez wiersza dla SKU B, a magazyn W2 nie przysłał pliku wcale. W `fact_stock_file` są wtedy dwa wiersze: (15.10, W1, dostarczony, `missing_rows` = 1) oraz (15.10, W2, brak). W `reject_log` pojawia się błąd „brak wiersza” z kluczem 2026-10-15, W1, B. Dla W2 raport pokazuje „brak danych” zamiast zera (FR-19).

Wszystkie liczby zgadzają się z lineage z etapu 3 (180,00 zł, 1 zamówienie, 60,00 zł marży), więc model logiczny nie zmienia wyniku.

## Dwie pozycje tego samego SKU

Drugi przykład sprawdza, czy sprzedaż się nie podwaja, gdy w jednym zamówieniu to samo SKU jest w dwóch pozycjach, zamówienie jedzie w dwóch paczkach, a klient zwraca tylko część. Dane są syntetyczne, a wszystkie liczby sprawdza test [`t_e7_05_to_samo_sku.sql`](../../db/checks/t_e7_05_to_samo_sku.sql).

Gość kupił 21.10.2026 trzy sztuki SKU A w zamówieniu `SKL-000125`: dwie w zwykłej cenie i jedną z rabatem produktowym. Rabat koszykowy to 14,00 zł, a koszt SKU A od 15.10 wynosi 32,00 zł.

| Zdarzenie | Czas (Warszawa) |
| --- | --- |
| złożenie i płatność | 21.10 13:40 i 14:00 |
| paczka P3 (magazyn W1, koszt 12,00 zł): 1 szt. z pozycji 1 | wysyłka 21.10 16:00, doręczenie 22.10 |
| paczka P4 (magazyn W2, koszt 9,00 zł): 1 szt. z pozycji 1 i 1 szt. z pozycji 2 | wysyłka 22.10 09:00, doręczenie 23.10 |
| zwrot 1 szt. z pozycji 1 | zgłoszenie 26.10, zatwierdzenie i powrót do zapasu 28.10 |

### Klucze pozycji

| order_line_id | klucz w źródle | SKU | ilość | wartość po rabacie produktowym | rabat koszykowy | line_net_pln | koszt |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 90051 | SKL-000125, `line_no` 1 | A | 2 | 100,00 | 14 × 100/140 = 10,00 | 90,00 | 64,00 |
| 90052 | SKL-000125, `line_no` 2 | A | 1 | 50,00 − 10,00 = 40,00 | 14 × 40/140 = 4,00 | 36,00 | 32,00 |

Pozycje mają to samo SKU, ale różne klucze. W źródle rozróżnia je `line_no`, a w core i mart `order_line_id`. Samo SKU nie wystarcza do wskazania pozycji, dlatego nie łączę po nim paczek ani zwrotów.

### Jak łączę statusy, paczki i zwrot

| Co | Klucz połączenia | Wiersze dla tego zamówienia |
| --- | --- | --- |
| statusy | `sales_order_status.order_id`, do całego zamówienia | 4 wiersze: złożone, opłacone, wysłane, doręczone |
| paczki | `shipment_line`: (`shipment_id`, `order_line_id`) i ilość | (P3, 90051, 1), (P4, 90051, 1), (P4, 90052, 1) |
| zwrot | `rma_line.order_line_id` i ilość | 90051, 1 szt. |
| korekta | `sales_correction.order_line_id` | 90051: -90,00 / 2 = -45,00 zł sprzedaży i -32,00 zł kosztu |

Koszt paczki dzielę według wartości sztuk, które w niej jadą. P3 w całości obciąża pozycję 1 (12,00 zł). W P4 jedzie 45,00 zł z pozycji 1 i 36,00 zł z pozycji 2, więc 9,00 zł dzieli się na 5,00 i 4,00 zł.

### Wynik

| Miara | Wynik |
| --- | --- |
| sprzedaż netto | 90,00 + 36,00 = 126,00 zł |
| liczba zamówień i sztuk | 1 zamówienie, 3 szt. |
| koszt i marża | 96,00 zł i 30,00 zł |
| koszt paczek | pozycja 1: 17,00 zł, pozycja 2: 4,00 zł, razem 21,00 zł |
| po korekcie z 28.10 | sprzedaż 81,00 zł, koszt 64,00 zł, marża 17,00 zł |
| wysyłka na czas | P3 tak: płatność o 14:00 mieści się w granicy; P4 nie: wyszła dzień później |

Sprzedaż podwoiłaby się przy złączeniu na poziomie wierszy:

| Błędne złączenie | Wynik zamiast 126,00 zł |
| --- | --- |
| pozycje z wierszami paczek | 216,00 zł, bo pozycja 1 jest w dwóch paczkach |
| pozycje ze statusami zamówienia | 504,00 zł, bo statusów jest 4 |

Korekta łączona po SKU trafiłaby z kolei do obu pozycji i wyniosłaby -90,00 zł zamiast -45,00 zł. Model przed tym chroni, bo `fact_sales_line` ma jeden wiersz na pozycję z gotowym kosztem paczek (L-08), a paczki, zwroty i korekty są osobnymi faktami. Raport sumuje każdy fakt osobno i dopiero wyniki łączy przez wymiary.

## Pytania do recenzji

Odpowiedzi zespołu z 10.12.2026:

1. Ziarna przyjęte warunkowo. Fakt opłaconych pozycji nie obejmował wszystkich złożonych zamówień potrzebnych do konwersji, dlatego doszedł `fact_order` (L-11). Kod kampanii ma być unikalny we wszystkich platformach (FR-16).
2. Wersja kosztu i segmentu z dnia złożenia zamówienia (L-03) przyjęta, a sprzedaż liczę w dniu pierwszej płatności według czasu warszawskiego. W etapie 7 dodam test zamówienia złożonego dokładnie na granicy zmiany wersji kosztu albo segmentu.
3. Klucze naturalne przyjęte jako wymaganie dla GB-10, GB-11 i GB-12. Autorzy generatorów potwierdzą je na próbkach, a test w etapie 7 sprawdzi, że ponowny import tych samych danych nie zmienia liczby rekordów ani kwot.

Kolejny etap to kontrakty 8 źródeł: pola, typy, klucze naturalne i reguły odrzucania, razem z plikiem kosztów kampanii (K-18).
