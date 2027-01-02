# Etap 5: Kontrakty źródeł

| | |
| --- | --- |
| Karta | GB-09 ERD, ziarna i kontrakty danych (etap 5 z 7) |
| Autor | C (Michał Piszczek) |
| Recenzent | E (Piotr Wandas) |
| Data | 9.12.2026 |
| Status | zaakceptowany 9.12.2026; zmiany z 12.12.2026 po odpowiedziach zespołu czekają na recenzję B |
| Confluence | [Etap 5: Kontrakty źródeł](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/27656193) |
| Poprzednie dokumenty | [Etap 4: Projekt logiczny](04-projekt-logiczny.md), [C4 kontekst](../architecture/c4-context.md), [ADR-005](../adr/ADR-005-run-id-i-rejestr-odrzucen.md), [ADR-006](../adr/ADR-006-pseudonimizacja-dane-osobowe-w-staging.md) |

Kontrakt to umowa między generatorem danych a importem. Dla każdego z 8 źródeł opisuję pliki, pola, typy, klucze naturalne i reguły odrzucania. Dzięki temu autorzy generatorów (GB-10, GB-11, GB-12) i importu (GB-14) pracują na tych samych założeniach, a każda kolumna core z etapu 4 ma swoje źródło.

Generator dostarcza dane dokładnie w opisanym kształcie. Import przyjmuje tylko to, co jest w kontrakcie, a resztę odrzuca do `staging.reject_log` z kodem z katalogu błędów (na końcu dokumentu).

## Jak czytać tabele pól

| Kolumna | Znaczenie |
| --- | --- |
| Pole | nazwa w pliku (nagłówek CSV albo klucz JSON), w `snake_case` |
| Typ | typ z tabeli „Typy danych” |
| Wymagane | „tak” oznacza pole wymagane, puste pole jest opcjonalne |
| Opis i reguła | znaczenie i dozwolone wartości. Dopisek „dane osobowe” oznacza, że wartość zostaje w staging (ADR-006) |
| Do core | kolumna z etapu 4, do której trafia wartość |

## Zasady wspólne

### Dostawa

Każda dostawa to katalog nazwany dniem danych. W środku jest manifest i osobny podkatalog dla każdego źródła:

```text
dostawy/2026-10-15/
  manifest.json
  shop/orders.csv, shop/order_lines.csv, ...
  marketplace/...
  erp/...
  web/sessions.jsonl, web/events.jsonl, web/carts.jsonl
  ads/...
  carrier/...
  rma/...
  plan/...
```

| Temat | Zasada |
| --- | --- |
| Manifest | `manifest.json` zawiera `"synthetic": true`, generator (GB-10, GB-11 albo GB-12), wersję generatora, ziarno losowania, dzień danych i listę plików z liczbą wierszy i skrótem SHA-256. Dostawa bez `"synthetic": true` jest odrzucana w całości (T-07). To zabezpieczenie przed przypadkowym wczytaniem prawdziwych danych |
| Bazy relacyjne | sklep, marketplace, RMA i plan to w rzeczywistości tabele w bazach. Generator oddaje je jako eksport, po jednym pliku CSV na tabelę, z kolumnami jak w kontrakcie. Import traktuje wtedy wszystkie źródła tak samo, a `staging.load_file` nie pozwala wczytać tego samego pliku drugi raz (NFR-03). W prawdziwym wdrożeniu zmieniłby się tylko sposób odczytu, kontrakt zostaje ten sam |
| CSV | UTF-8 bez BOM, separator `,`, cudzysłów `"`, nagłówek w pierwszym wierszu, koniec wiersza `\n`. Kolejność kolumn jest dowolna, bo import czyta po nagłówku |
| JSON | JSON Lines (`.jsonl`), czyli jeden obiekt w wierszu. Brak wartości to `null` albo brak klucza. Kwoty zapisuję jako tekst, np. `"12.00"`, żeby zachować dwa miejsca po kropce |
| Brak wartości | pusty tekst w CSV, `null` w JSON. Nie wpisuję 0 tam, gdzie wartości nie ma (NFR-11). 0 oznacza prawdziwe zero, np. koszt kampanii 0 zł |
| Ładowanie przyrostowe (R-08) | tabele relacyjne mają `updated_at`, a dostawa zawiera wiersze zmienione w dniu danych. Import aktualizuje wiersz po kluczu naturalnym, więc ponowne ładowanie nie tworzy duplikatów. Historie (statusy, płatności, zdarzenia) tylko dopisuję |
| Słowniki | kanały, magazyny, przewoźnicy, kategorie i kampanie są danymi w plikach, a nie stałymi w kodzie (NFR-B07). Nowy magazyn to po prostu nowy wiersz w `erp/warehouses.csv` |
| Przypadki kontrolne | generator celowo dokłada błędne rekordy i wypisuje je w `control_cases.csv` w swoim podkatalogu: źródło, plik, klucz rekordu i oczekiwany kod błędu. Test z etapu 7 sprawdza, czy każdy taki przypadek trafił do `reject_log` z właściwym kodem (ADR-005) |
| Staging | każdy plik trafia 1:1 do tabeli `staging.<źródło>_<plik>` (np. `staging.shop_orders`) z dodatkowymi kolumnami `run_id`, `load_file_id` i `row_no`. Kolumny w staging są tekstowe, typy sprawdza i konwertuje import |

### Typy danych

| Typ | Format | Przykład | Typ w bazie (etap 6) |
| --- | --- | --- | --- |
| `kod` | litery, cyfry, `-`, `_`, `/`, do 40 znaków, bez spacji na początku i końcu | `SKL-000123` | `varchar(40)` |
| `tekst` | dowolny tekst do 200 znaków | `Słuchawki X` | `varchar(200)` |
| `liczba` | liczba całkowita | `2` | `integer` |
| `kwota` | PLN z kropką dziesiętną, dokładnie 2 miejsca po kropce, bez separatora tysięcy; netto, chyba że opis mówi inaczej | `90.00` | `numeric(14,2)` (NFR-09) |
| `data` | `RRRR-MM-DD` | `2026-10-15` | `date` |
| `czas` | ISO 8601 z przesunięciem strefy | `2026-10-15T00:20:00+02:00` | `timestamptz`, zapis w UTC |
| `flaga` | `true` albo `false` | `true` | `boolean` |
| `ean` | dokładnie 13 cyfr z poprawną cyfrą kontrolną (EAN-13) | `5901234123457` | `varchar(40)` w `core.sku_alias`; cyfrę kontrolną sprawdza `core.ean13_is_valid` |

### Kody źródeł

| `source_system` | Źródło | Generator | Format |
| --- | --- | --- | --- |
| `shop` | sklep internetowy | GB-10 | eksport tabel do CSV |
| `marketplace` | marketplace | GB-10 | eksport tabel do CSV |
| `erp` | ERP/WMS: katalog (GB-10), magazyn i paczki (GB-11) | GB-10, GB-11 | CSV |
| `web` | analityka WWW | GB-11 | JSON Lines |
| `ads` | platformy reklamowe (K-18) | GB-11 | CSV |
| `carrier` | przewoźnicy | GB-11 | JSON Lines (odpowiedzi API) |
| `rma` | system RMA | GB-12 | eksport tabel do CSV |
| `plan` | plan finansowy | GB-12 | CSV |

Katalog ERP generuje GB-10, bo bez SKU nie da się wygenerować sprzedaży. Magazyn i paczki generuje GB-11 (etap 3, poprawka A-03). Oba generatory zapisują do podkatalogu `erp/` różne pliki, więc nie nadpisują sobie nawzajem danych.

## 1. Sklep internetowy (`shop`)

Sklep dostarcza osiem plików. Kanał `SHOP` dopisuje import, bo cały plik pochodzi z jednego kanału.

### `shop/orders.csv`: zamówienie

Klucz naturalny: `order_number`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `order_number` | kod | tak | numer zamówienia, unikalny w kanale | `sales_order.order_number` |
| `order_type` | kod | tak | `sale` albo `exchange` (K-07) | `sales_order.order_type` |
| `rma_case_number` | kod | | wymagane przy `exchange`: sprawa, z której wynika wymiana | `sales_order.rma_case_id` |
| `customer_ref` | kod | | konto klienta w sklepie; puste pole oznacza gościa | `customer_channel_account.account_hash` (skrót) |
| `guest_email` | tekst | | e-mail gościa, potrzebny do łączenia klientów według GB-17; dane osobowe | `customer.customer_hash` (skrót) |
| `ordered_at` | czas | tak | złożenie zamówienia | `sales_order.ordered_at` |
| `basket_discount_pln` | kwota | tak | rabat koszykowy netto na całe zamówienie, `0.00` gdy go nie ma | `sales_order.basket_discount_pln` |
| `shipping_fee_pln` | kwota | tak | opłata za dostawę od klienta, netto (FR-29) | `sales_order.shipping_fee_pln` |
| `order_net_pln` | kwota | tak | wartość netto zamówienia po wszystkich rabatach, bez dostawy; służy do uzgodnienia (RZ-07) | nie trafia do core, tylko do uzgodnienia |
| `delivery_name`, `delivery_phone`, `delivery_street` | tekst | | odbiorca i adres; dane osobowe | tylko staging |
| `delivery_city` | tekst | | miasto dostawy; trafia do `customer.city` tylko dla gościa, klient z kontem ma miasto z `customers.csv` | `customer.city` |
| `delivery_postal_code` | kod | | kod pocztowy w formacie `NN-NNN`; reguła jak dla miasta | `customer.postal_code` |
| `updated_at` | czas | tak | ostatnia zmiana wiersza w źródle (R-08) | nie trafia do core |

`is_guest` wyliczam z pustego `customer_ref`. `paid_at` i `current_status` liczy transformacja na podstawie płatności i historii statusów (ADR-003, K-06).

### `shop/order_lines.csv`: pozycja zamówienia

Klucz naturalny: `order_number`, `line_no`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `order_number` | kod | tak | zamówienie, do którego należy pozycja | `sales_order_line.order_id` |
| `line_no` | liczba | tak | numer pozycji od 1; przy remisie w rozdziale groszy decyduje rosnący `line_no` (FR-01) | `sales_order_line.line_no` |
| `offer_code` | kod | tak | kod oferty w sklepie; SKU ustalam przez alias z `shop/offers.csv` (FR-05) | `sales_order_line.source_sku_code`, `sku_id` |
| `quantity` | liczba | tak | większa od 0 | `sales_order_line.quantity` |
| `unit_price_net_pln` | kwota | tak | cena jednostkowa netto przed rabatami | `sales_order_line.unit_price_net_pln` |
| `product_discount_pln` | kwota | tak | rabat produktowy netto na całą pozycję, od 0 do wartości pozycji | `sales_order_line.product_discount_pln` |
| `promotion_code` | kod | | promocja albo kod rabatowy (R-12) | `sales_order_line.promotion_id` |
| `original_order_number`, `original_line_no` | kod, liczba | | tylko w zamówieniu wymiany: pozycja pierwotnej sprzedaży (K-07) | `sales_order_line.original_order_line_id` |
| `updated_at` | czas | tak | | nie trafia do core |

Przydział rabatu koszykowego, `line_net_pln` i `unit_cost_pln` liczy transformacja (FR-01, ADR-004). Sklep nie pobiera prowizji, więc `commission_pln` wynosi 0.

### `shop/payments.csv`: potwierdzona płatność

Klucz naturalny: `payment_id`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `payment_id` | kod | tak | identyfikator płatności w systemie płatności | `sales_payment.source_payment_id` |
| `order_number` | kod | tak | | `sales_payment.order_id` |
| `confirmed_at` | czas | tak | potwierdzenie; najwcześniejsze wyznacza `paid_at` (ADR-003) | `sales_payment.confirmed_at` |
| `amount_gross_pln` | kwota | tak | kwota brutto z VAT, większa od 0 | `sales_payment.amount_pln` |

W pliku są tylko płatności potwierdzone. Odrzucone i oczekujące zostają w systemie płatności (poza zakresem etapu).

### `shop/order_status_history.csv`: zmiana statusu

Klucz naturalny: `order_number`, `status_code`, `changed_at`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `order_number` | kod | tak | | `sales_order_status.order_id` |
| `status_code` | kod | tak | `placed`, `paid`, `shipped`, `delivered` albo `cancelled`; inny kod daje błąd B-02 | `sales_order_status.status_code` |
| `changed_at` | czas | tak | | `sales_order_status.changed_at` |

### `shop/customers.csv`: konto klienta

Klucz naturalny: `customer_ref`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `customer_ref` | kod | tak | konto w sklepie | `customer_channel_account.account_hash` (skrót) |
| `email` | tekst | tak | podstawa skrótu klienta według GB-17; dane osobowe | `customer.customer_hash` (skrót z solą) |
| `first_name`, `last_name`, `phone`, `street` | tekst | | dane osobowe | tylko staging |
| `city` | tekst | | | `customer.city` |
| `postal_code` | kod | | format `NN-NNN` | `customer.postal_code` |
| `segment` | kod | tak | `B2C` albo `B2B` (A-11) | `customer_segment_version.segment` |
| `segment_since` | data | tak | od kiedy obowiązuje segment; nowa data z nowym segmentem tworzy nową wersję SCD2 (ADR-004) | `customer_segment_version.valid_from` |
| `updated_at` | czas | tak | | nie trafia do core |

### `shop/offers.csv`: oferta w sklepie

Klucz naturalny: `offer_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `offer_code` | kod | tak | kod oferty w sklepie | `sku_alias.alias_code` (`alias_type` = `offer`) |
| `sku_code` | kod | tak | SKU z katalogu ERP; nieznane SKU daje rozbieżność RZ-01 | `sku_alias.sku_id` |

### `shop/prices.csv`: cena katalogowa

Klucz naturalny: `offer_code`, `valid_from`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `offer_code` | kod | tak | | `sku_price_version.sku_id` |
| `valid_from` | data | tak | początek obowiązywania ceny; koniec wyznacza następna cena (SCD2) | `sku_price_version.valid_from` |
| `list_price_net_pln` | kwota | tak | większa od 0 | `sku_price_version.list_price_net_pln` |

### `shop/promotions.csv`: promocja albo kod rabatowy

Klucz naturalny: `promotion_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `promotion_code` | kod | tak | | `promotion.promotion_code` |
| `promotion_name` | tekst | tak | | `promotion.promotion_name` |
| `valid_from` | data | tak | | `promotion.valid_from` |
| `valid_to` | data | | puste pole oznacza promocję bez daty końca | `promotion.valid_to` |

## 2. Marketplace (`marketplace`)

Marketplace ma te same pliki i pola co sklep, z kanałem `MARKETPLACE`. Różnice:

| Plik | Różnica |
| --- | --- |
| `orders.csv` | `customer_ref` jest wymagane (puste pole to błąd T-03): to login kupującego (dane osobowe, ADR-006). Pola `guest_email` nie ma, bo na marketplace nie ma gości, więc `is_guest` jest zawsze `false`. Dodatkowe pole `order_commission_net_pln` (kwota, opcjonalne): prowizja podana tylko dla całego zamówienia. Trafia do `sales_order.source_commission_pln` (FR-29) |
| `order_lines.csv` | dodatkowe pole `commission_net_pln` (kwota, opcjonalne, od 0 w górę): prowizja marketplace za pozycję, netto. Trafia do `sales_order_line.commission_pln` (FR-29) |
| `customers.csv` | `email` jest opcjonalny, bo marketplace często go maskuje. Klient bez e-maila dostaje skrót z loginu i nie łączy się z klientem sklepu (GB-17) |
| `promotions.csv` | kody promocji marketplace zaczynają się od `MP-`, więc nie pokrywają się z kodami sklepu |

Prowizję ustala transformacja według odpowiedzi zespołu z 10.12. Pierwszeństwo ma kwota z pozycji. Jeśli zamówienie ma tylko `order_commission_net_pln`, dzielę ją proporcjonalnie do `line_net_pln`, grosze metodą największych reszt, przy remisie według rosnącego `line_no`. Gdy suma `line_net_pln` wynosi 0 zł, cała kwota trafia do `sales_order.unassigned_commission_pln`. Gdy źródło nie podało prowizji ani na pozycji, ani na zamówieniu, `commission_pln` zostaje puste i raport pokazuje brak danych. Jeśli źródło podaje obie kwoty i ich suma się nie zgadza, obowiązują kwoty z pozycji, a różnica to rozbieżność RZ-10. Przykład: 10 zł prowizji zamówienia przy pozycjach 80 i 20 zł daje 8 i 2 zł.

Kod oferty na marketplace i kod oferty w sklepie to dwa różne aliasy tego samego SKU. Rozróżnia je `source_system` w kluczu aliasu.

## 3. ERP/WMS (`erp`)

### Katalog (GB-10)

Każdy plik katalogu ma własną tabelę pól z typami, tak jak pliki sklepu. Puste pole opcjonalne to brak wartości.

#### `categories.csv`: kategorie

Klucz naturalny: `category_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `category_code` | kod | tak | | `category.category_code` |
| `category_name` | tekst | tak | | `category.category_name` |
| `parent_category_code` | kod | | kategoria nadrzędna; puste pole oznacza kategorię główną. Nie może wskazywać samej siebie, a nieznany kod daje błąd B-12 | `category.parent_category_id` |
| `slow_moving_days` | liczba | | większa od 0; próg zalegania towaru w dniach (K-03). Puste pole oznacza próg domyślny | `category.slow_moving_days` |
| `is_active` | flaga | tak | | `category.is_active` |

#### `brands.csv`: marki

Klucz naturalny: `brand_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `brand_code` | kod | tak | | `brand.brand_code` |
| `brand_name` | tekst | tak | | `brand.brand_name` |

#### `products.csv`: produkty

Klucz naturalny: `product_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `product_code` | kod | tak | | `product.product_code` |
| `product_name` | tekst | tak | | `product.product_name` |
| `category_code` | kod | tak | kategoria musi istnieć, inaczej błąd B-12 | `product.category_id` |
| `brand_code` | kod | tak | marka musi istnieć, inaczej błąd B-12 | `product.brand_id` |

#### `skus.csv`: warianty sprzedażowe (SKU)

Klucz naturalny: `sku_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `sku_code` | kod | tak | | `sku.sku_code` |
| `product_code` | kod | tak | produkt musi istnieć, inaczej błąd B-12 | `sku.product_id` |
| `variant_name` | tekst | tak | np. kolor albo pojemność | `sku.variant_name` |
| `is_bundle` | flaga | tak | `true` dla zestawu; skład w `bundle_components.csv` | `sku.is_bundle` |
| `is_seasonal` | flaga | tak | towar sezonowy (FR-22) | `sku.is_seasonal` |
| `is_active` | flaga | tak | | `sku.is_active` |
| `withdrawn_on` | data | | dzień wycofania (FR-10); wypełnione tylko przy `is_active = false` | `sku.withdrawn_on` |
| `updated_at` | czas | tak | ostatnia zmiana wiersza w źródle (R-08) | nie trafia do core |

#### `bundle_components.csv`: skład zestawów

Klucz naturalny: `bundle_sku_code`, `component_sku_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `bundle_sku_code` | kod | tak | SKU z `is_bundle = true`; nieznany kod daje błąd B-12 | `bundle_component.bundle_sku_id` |
| `component_sku_code` | kod | tak | inny niż `bundle_sku_code`, bo zestaw nie może być swoim składnikiem; nieznany kod daje błąd B-12 | `bundle_component.component_sku_id` |
| `quantity` | liczba | tak | większa od 0 | `bundle_component.quantity` |

#### `sku_ean.csv`: kody EAN

Klucz naturalny: `ean`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `ean` | ean | tak | 13 cyfr z poprawną cyfrą kontrolną; zła cyfra to błąd typu T-02. Baza sprawdza to samo ograniczeniem `sku_alias_ean_check_digit` | `sku_alias.alias_code` (`source_system` = `erp`, `alias_type` = `ean`) |
| `sku_code` | kod | tak | SKU musi istnieć, inaczej błąd B-12 | `sku_alias.sku_id` |

Kategoria nadrzędna musi być w tym samym albo we wcześniejszym pliku (B-12). Wycofanie SKU zapisuję jako `is_active = false` z datą, wiersza nie usuwam (FR-10).

### Magazyn, przyjęcia i paczki (GB-11)

#### `warehouses.csv`: magazyny

Klucz naturalny: `warehouse_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `warehouse_code` | kod | tak | | `warehouse.warehouse_code` |
| `warehouse_name` | tekst | tak | | `warehouse.warehouse_name` |

#### `goods_receipts.csv`: przyjęcie towaru

Klucz naturalny: `receipt_id`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `receipt_id` | kod | tak | numer dokumentu przyjęcia razem z pozycją | `goods_receipt.source_receipt_id` |
| `warehouse_code` | kod | tak | | `goods_receipt.warehouse_id` |
| `sku_code` | kod | tak | | `goods_receipt.sku_id` |
| `received_on` | data | tak | data przyjęcia (FR-24) | `goods_receipt.received_on` |
| `quantity` | liczba | tak | większa od 0 | `goods_receipt.quantity` |
| `unit_cost_pln` | kwota | tak | pełny koszt jednostkowy: zakup, transport i cło (FR-04) | `goods_receipt.unit_cost_pln` |
| `is_cost_complete` | flaga | tak | `false`, gdy w koszcie brakuje transportu albo cła; taki koszt jest niepełny i daje rozbieżność RZ-09 | `goods_receipt.is_cost_complete` |

Wersje kosztu w `core.sku_cost_version` liczy transformacja. Nowa wersja zaczyna się w dniu przyjęcia, a koszt to średnia ważona ilością zapasu sprzed przyjęcia i ilością z przyjęcia (ADR-004). ERP nie dostarcza gotowych wersji, dzięki czemu historię kosztu zawsze da się odtworzyć z przyjęć. Wersja policzona z przyjęcia z niepełnym kosztem ma `is_complete = false`, a pozycje sprzedaży z tą wersją dostają status kosztu „niepełny”: sprzedaż zostaje, marża pozycji jest niedostępna. Oznaczenie znika po korekcie przyjęcia w ERP, czyli po wierszu z tym samym `receipt_id` i pełnym kosztem.

#### `stock_<warehouse_code>.csv`: migawka zapasu

Plik opisuje stan jednego magazynu na koniec dnia (23:59). Jeden plik to jeden magazyn i jeden dzień (K-09). Klucz naturalny wiersza: `snapshot_date`, `warehouse_code`, `sku_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `snapshot_date` | data | tak | taka sama w całym pliku i równa dniowi dostawy | `stock_file.snapshot_date` |
| `warehouse_code` | kod | tak | taki sam w całym pliku i zgodny z nazwą pliku | `stock_file.warehouse_id` |
| `sku_code` | kod | tak | | `stock_snapshot.sku_id` |
| `qty_physical` | liczba | tak | od 0 w górę | `stock_snapshot.qty_physical` |
| `qty_reserved` | liczba | tak | od 0 do `qty_physical` | `stock_snapshot.qty_reserved` |
| `qty_available` | liczba | tak | powinna wynosić `qty_physical - qty_reserved - qty_damaged`; inna wartość daje rozbieżność RZ-06 | `stock_snapshot.qty_available` |
| `qty_damaged` | liczba | tak | od 0 w górę; zapas uszkodzony liczę osobno (FR-19) | `stock_snapshot.qty_damaged` |

W pliku musi być każde aktywne SKU, także ze stanem 0. Jeśli brakuje wiersza aktywnego SKU, zapisuję błąd B-05 z kluczem dzień, magazyn, SKU. Brak całego pliku nie jest błędem: `fact_stock_file` dostaje wtedy status „brak”, a raport pokazuje „brak danych” (FR-19). Plik powinien dotrzeć do 7:00 następnego dnia (NFR-10).

#### `shipments.csv`: paczka z WMS

Klucz naturalny: `shipment_id`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `shipment_id` | kod | tak | numer paczki; ten sam numer podaje przewoźnik | `shipment.source_shipment_id` |
| `channel_code` | kod | tak | `SHOP` albo `MARKETPLACE` | razem z numerem zamówienia wskazuje `shipment.order_id` |
| `order_number` | kod | tak | zamówienie sprzedaży albo wymiany | `shipment.order_id` |
| `warehouse_code` | kod | tak | magazyn nadania | `shipment.warehouse_id` |
| `carrier_code` | kod | tak | | `shipment.carrier_id` |
| `delivery_method` | kod | tak | `courier`, `parcel_locker` albo `pickup_point` | `shipment.delivery_method` |
| `split_reason` | kod | | powód podziału zamówienia na paczki: `stock_split`, `size` albo `customer_request` | `shipment.split_reason` |

#### `shipment_lines.csv`: część pozycji w paczce

Klucz naturalny: `shipment_id`, `line_no`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `shipment_id` | kod | tak | | `shipment_line.shipment_id` |
| `line_no` | liczba | tak | numer pozycji w zamówieniu, do którego należy paczka. Pozycja zawsze pochodzi z tego samego zamówienia co paczka; wskazanie pozycji innego zamówienia to błąd B-16 | `shipment_line.order_line_id` |
| `quantity` | liczba | tak | większa od 0; suma ilości we wszystkich paczkach nie może przekroczyć ilości w pozycji, inaczej błąd B-04 | `shipment_line.quantity` |

#### `item_units.csv`: sztuka z numerem seryjnym

Klucz naturalny: `sku_code`, `serial_number`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `sku_code` | kod | tak | | `item_unit.sku_id` |
| `serial_number` | kod | tak | | `item_unit.serial_number` |
| `shipment_id`, `line_no` | kod, liczba | tak | paczka i pozycja, w której wyszła sztuka | `item_unit.order_line_id` |

Numer seryjny mają tylko niektóre SKU (K-12), więc jego brak nie jest błędem. Liczba różnych sztuk przypisanych do tej samej fizycznej pozycji zamówienia (w tym wymiany) nie może przekraczać ilości pozycji; SKU sztuki musi odpowiadać SKU pozycji (J-39, J-40).

## 4. Analityka WWW (`web`)

Analityka dostarcza trzy pliki JSON Lines. Zgoda jest zapisana zarówno na sesji, jak i na zdarzeniu (K-15).

### `web/sessions.jsonl`: sesja

Klucz naturalny: `session_id`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `session_id` | kod | tak | | `web_session.source_session_id` |
| `started_at` | czas | tak | | `web_session.started_at` |
| `device` | kod | tak | `desktop`, `mobile`, `tablet` albo `unknown` | `web_session.device` |
| `utm_source` | kod | | puste pole oznacza źródło nieokreślone, nie `direct` (FR-13) | `web_session.traffic_source` |
| `utm_medium` | kod | | | `web_session.medium` |
| `utm_campaign` | kod | | kod kampanii z `ads/campaigns.csv`; nieznany kod daje rozbieżność RZ-03 | `web_session.campaign_id` |
| `has_consent` | flaga | tak | zgoda na analitykę na początku sesji | `web_session.has_consent` |

### `web/events.jsonl`: zdarzenie

Klucz naturalny: `event_id`. W pełnej historii ma być co najmniej milion wierszy (NFR-01).

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `event_id` | kod | tak | | `web_event.source_event_id` |
| `session_id` | kod | tak | sesja musi istnieć, inaczej błąd B-13 | `web_event.session_id` |
| `event_type` | kod | tak | `session_start`, `product_view`, `add_to_cart`, `checkout` albo `purchase` (FR-11) | `web_event.event_type` |
| `event_at` | czas | tak | nie wcześniej niż `started_at` sesji | `web_event.event_at` |
| `offer_code` | kod | | wymagany dla `product_view` i `add_to_cart` (FR-18); SKU ustalam przez alias sklepu | `web_event.sku_id` |
| `cart_id` | kod | | dla `add_to_cart` i `checkout` | nie trafia do zdarzenia, łączy je z koszykiem |
| `order_number` | kod | | wymagany dla `purchase`: zamówienie w sklepie | `sales_order.session_id` |
| `has_consent` | flaga | tak | zgoda w chwili zdarzenia (NFR-05) | `web_event.has_consent` |

Atrybucja (FR-14) działa tak: sesją zamówienia jest sesja ze zgodą, w której wystąpiło zdarzenie `purchase` z tym numerem zamówienia. Jeśli takich sesji jest kilka (konflikt identyfikatorów) albo nie ma żadnej, zamówienie jest „nieprzypisane” (`campaign_key = -1`), ale wlicza się do konwersji (FR-12). Sesja ze zgodą bez kampanii daje „brak kampanii” (`-2`). Zakup w późniejszej sesji organicznej ze zgodą nie trafia do wcześniejszej reklamy oglądanej bez zgody.

### `web/carts.jsonl`: koszyk

Klucz naturalny: `cart_id`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `cart_id` | kod | tak | | `cart.source_cart_id` |
| `session_id` | kod | tak | sesja, w której powstał koszyk | `cart.session_id` |
| `created_at` | czas | tak | | `cart.created_at` |
| `item_count` | liczba | tak | od 0 w górę; liczba produktów po ostatniej zmianie | `cart.item_count` |
| `order_number` | kod | | zamówienie z koszyka, najwyżej jedno (R-09) | `cart.order_id` |

Sesja bez zgody nie wchodzi do lejka, konwersji ani atrybucji. Czy może liczyć się do ruchu łącznego, zespół jeszcze potwierdzi (etap 4). Generator wysyła dla niej wiersz w `sessions.jsonl` i zdarzenie `session_start`, ale bez pól UTM. Innych zdarzeń bez zgody nie wysyła (NFR-05). Zgoda jest też na zdarzeniu, bo może się zmienić w trakcie sesji. Zdarzenie z `has_consent = false` trafia do core, ale raport lejka i atrybucji je pomija.

## 5. Platformy reklamowe (`ads`, K-18)

### `ads/campaigns.csv`: słownik kampanii

Klucz naturalny: `campaign_code`. Kod jest unikalny we wszystkich platformach, bo słownik jest wspólny (FR-16). Ten sam kod na dwóch platformach to duplikat klucza (T-04).

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `campaign_code` | kod | tak | ten sam kod co `utm_campaign` w sesji | `campaign.campaign_code` |
| `platform` | kod | tak | np. `google_ads`, `meta`, `allegro_ads` | `campaign.platform` |
| `campaign_name` | tekst | tak | | `campaign.campaign_name` |
| `utm_source`, `utm_medium` | kod | tak | wartości UTM kampanii | `campaign.source`, `campaign.medium` |

### `ads/campaign_costs.csv`: koszt kampanii za dzień

Klucz naturalny: `cost_date`, `campaign_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `cost_date` | data | tak | | `campaign_cost.cost_date` |
| `campaign_code` | kod | tak | kampania musi być w słowniku, inaczej błąd B-14 | `campaign_cost.campaign_id` |
| `cost_net_pln` | kwota | tak | netto, od 0 w górę; koszt 0.00 to wiersz w pliku, a dzień bez wiersza oznacza brak danych (FR-16) | `campaign_cost.cost_net_pln` |

Generator podaje koszty w PLN. Przeliczanie walut jest poza zakresem projektu.

## 6. Przewoźnicy (`carrier`)

### `carrier/carriers.csv`: przewoźnicy

Klucz naturalny: `carrier_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `carrier_code` | kod | tak | ten sam kod co w paczkach WMS | `carrier.carrier_code` |
| `carrier_name` | tekst | tak | | `carrier.carrier_name` |

### `carrier/shipment_status.jsonl`: odpowiedź API przewoźnika

Klucz naturalny: `shipment_id`, `response_at`. Do core trafia najnowsza odpowiedź dla danej paczki.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `shipment_id` | kod | tak | numer paczki z WMS; nieznany numer daje błąd B-15 | `shipment.source_shipment_id` |
| `carrier_code` | kod | tak | zgodny z WMS, inaczej rozbieżność RZ-05 | `shipment.carrier_id` |
| `response_at` | czas | tak | czas odpowiedzi API | nie trafia do core |
| `shipped_at` | czas | | nadanie; nie wcześniej niż `ordered_at` zamówienia (B-08) | `shipment.shipped_at` |
| `delivered_at` | czas | | doręczenie; nie wcześniej niż nadanie (B-08) | `shipment.delivered_at` |
| `promised_delivery_on` | data | tak | obiecany termin doręczenia (FR-21) | `shipment.promised_delivery_on` |
| `region` | kod | tak | województwo jako kod TERYT od `02` do `32` (K-16) | `shipment.region` |
| `cost_net_pln` | kwota | | koszt paczki netto (FR-29); puste, dopóki przewoźnik nie wystawi kosztu | `shipment.shipment_cost_pln` |

Dni robocze i święta (FR-21) nie są źródłem danych. Kalendarz `core.calendar_day` generuje skrypt bazy w etapie 6.

## 7. System RMA (`rma`)

### `rma/cases.csv`: sprawa

Klucz naturalny: `channel_code`, `case_number`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `case_number` | kod | tak | | `rma_case.source_case_id` |
| `channel_code` | kod | tak | kanał zamówienia | `rma_case.channel_id` |
| `order_number` | kod | tak | jedno zamówienie (K-11); nieznane zamówienie daje błąd B-10 | `rma_case.order_id` |
| `case_type` | kod | tak | `withdrawal` (odstąpienie), `complaint` (reklamacja) albo `payment_correction` (korekta płatności) | `rma_case.case_type` |
| `source_type_code` | kod | tak | rodzaj sprawy w kodzie źródłowym kanału | `rma_case.source_type_code` |
| `reported_at` | czas | tak | pierwsze zgłoszenie | `rma_case.reported_at` |
| `contact_name`, `contact_email`, `contact_phone` | tekst | | dane osobowe | tylko staging |
| `description` | tekst | | opis zgłoszenia, często z danymi klienta; dane osobowe, nie przechodzi do core (ADR-006, test NFR-OBS-01) | tylko staging |

### `rma/case_lines.csv`: pozycja sprawy

Klucz naturalny: `channel_code`, `case_number`, `line_no`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `channel_code`, `case_number` | kod | tak | | `rma_line.rma_case_id` |
| `line_no` | liczba | tak | | `rma_line.line_no` |
| `order_line_no` | liczba | tak | pozycja zamówienia ze sprawy (`order_number` w `cases.csv`). Nieznana pozycja to błąd B-10, a pozycja innego zamówienia to błąd B-16 | `rma_line.order_line_id` |
| `quantity` | liczba | tak | większa od 0. Suma odstąpień od umowy (zwrotów) jednej pozycji zamówienia nie może przekroczyć ilości sprzedanej, inaczej błąd B-03. Reklamacje sprawdzam inaczej: ta sama sztuka może mieć reklamację, a potem zwrot, i to nie błąd, bo we wskaźnikach każdą sztukę liczę raz (NFR-OBS-02). Zwrot odrzucony (`rejected`) nie zabiera sztuki, więc nie wlicza się do limitu, a sprawa w toku się wlicza. Niezależnie od rodzaju sprawy pieniądze wracają najwyżej za tyle sztuk, ile sprzedano, i najwyżej do wartości pozycji; sztuka z numerem seryjnym dostaje zwrot najwyżej raz (reguła z etapu 4) | `rma_line.quantity` |
| `serial_number` | kod | | opcjonalny numer seryjny sztuki (K-12); jeśli podany, sztuka musi należeć do tej samej fizycznej pozycji zamówienia i SKU (J-40). Pozycja wymiany mapuje się na pierwotną w mart (K-07). | `rma_line.unit_id` |
| `reported_reason_code` | kod | | przyczyna zgłoszona, kod źródłowy | `rma_line.source_reason_code`, `reported_reason_id` |
| `verified_reason_code` | kod | | przyczyna zweryfikowana, kod źródłowy | `rma_line.verified_reason_id` |
| `resolution_code` | kod | | `refund`, `replacement`, `repair` albo `rejected`; puste pole oznacza sprawę w toku, inny kod daje błąd B-06 | `rma_line.resolution_code` |
| `fulfilment_method` | kod | tak | `bank_transfer`, `exchange_order`, `repair` albo `none` | `rma_line.fulfilment_method` |
| `reported_on` | data | tak | | `rma_line.reported_on` |
| `verified_on` | data | | weryfikacja przez dział reklamacji (FR-26) | `rma_line.verified_on` |
| `decided_on` | data | | zatwierdzenie rozstrzygnięcia, czyli dzień korekty sprzedaży (FR-08). Wypełnione tylko razem z `resolution_code`, nie wcześniej niż `reported_on`. Może być późniejsze niż `verified_on`, także w innym miesiącu | `rma_line.decided_on`, `sales_correction.approved_on` |
| `returned_to_sale_on` | data | | przekazanie sprawnej sztuki do zapasu sprzedażnego | `rma_line.returned_to_sale_on`, `sales_correction.returned_to_stock` |
| `correction_net_pln` | kwota | | tylko dla `payment_correction`: kwota korekty netto, większa od 0, obowiązkowa przy `refund` z `decided_on`. W innej sprawie pole musi być puste. Korekta płatności nie ma `returned_to_sale_on` ani rozstrzygnięcia `replacement` albo `repair`. Przy zwrotach sztuk kwotę liczy transformacja z wartości netto pozycji według reguły z etapu 4 (zaokrąglenie narastające do grosza, najwyżej wartość pozostała po wcześniejszych korektach) | `rma_line.correction_net_pln`, `sales_correction.net_amount_pln` (ze znakiem minus) |

Korekta sprzedaży w `core.sales_correction` powstaje z pozycji, która ma `resolution_code = refund` i `decided_on`. Dzień korekty to zawsze `decided_on`, nigdy `verified_on`: pozycja zweryfikowana 28.10 i zatwierdzona 2.11 zmniejsza sprzedaż listopada, a sprzedaż zostaje w październiku. Korekta dotyczy tej samej pozycji zamówienia i tej samej liczby sztuk co pozycja sprawy. Baza pilnuje wszystkich tych warunków wyzwalaczem (B-16, FR-08), więc do sprawy z `replacement`, `repair` albo `rejected` korekty zapisać się nie da. Kwota korekty to minus (`line_net_pln` podzielone przez ilość w pozycji, pomnożone przez ilość w sprawie). Koszt odwracam tylko wtedy, gdy jest `returned_to_sale_on` (FR-08).

Gdy źródło przyśle sprawę ze zmienionym rozstrzygnięciem, dniem decyzji albo liczbą sztuk, transformacja zmienia sprawę i jej korektę w jednej transakcji. Jeśli sprawa przestała być zwrotem pieniędzy, korektę usuwa. Sama zmiana sprawy zostanie odrzucona przy `COMMIT`.

### `rma/case_status_history.csv`: zmiana statusu sprawy

Klucz naturalny: `channel_code`, `case_number`, `status_code`, `changed_at`. Wszystkie pola są wymagane. `status_code` przyjmuje wartości `reported`, `received`, `in_verification`, `decided` albo `closed`; inna wartość daje błąd B-02. Plik jest potrzebny do FR-OBS-07.

### `rma/reason_codes.csv`: mapowanie przyczyn

Plik mapuje kody przyczyn z kanałów na wspólny słownik (FR-25). Klucz naturalny: `source_system`, `source_code`.

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `source_system` | kod | tak | `shop` albo `marketplace` | nie trafia do core |
| `source_code` | kod | tak | kod przyczyny w kanale | `rma_line.source_reason_code` |
| `reason_code` | kod | tak | kod we wspólnym słowniku | `return_reason.reason_code` |
| `reason_name` | tekst | tak | | `return_reason.reason_name` |
| `is_quality` | flaga | tak | czy przyczyna dotyczy jakości (wady), a nie decyzji klienta | `return_reason.is_quality` |

Kod źródłowy bez mapowania daje rozbieżność RZ-04. Pozycja zostaje wtedy z przyczyną `-1` „nieznana”, a kod źródłowy jest zachowany.

## 8. Plan finansowy (`plan`)

### `plan/sales_plan.csv`: plan sprzedaży netto (FR-07)

Klucz naturalny: `plan_month`, `channel_code`, `plan_version`. Pusty kanał traktuję jak jedną wartość (`NULLS NOT DISTINCT`, etap 6).

| Pole | Typ | Wymagane | Opis i reguła | Do core |
| --- | --- | --- | --- | --- |
| `plan_month` | data | tak | pierwszy dzień miesiąca, inaczej błąd B-11 | `sales_plan.plan_month` |
| `channel_code` | kod | | puste pole oznacza plan całej firmy, którego nie dzielę na kanały (K-17) | `sales_plan.channel_id` |
| `plan_version` | kod | tak | np. `budzet-2026`, `korekta-Q3` | `sales_plan.plan_version` |
| `net_plan_pln` | kwota | tak | od 0 w górę | `sales_plan.net_plan_pln` |

Plan jest miesięczny. Dla części miesiąca raport pokazuje samo wykonanie i komunikat „Plan jest miesięczny”, bez procentu realizacji i odchylenia (TC-FR-07-01 w macierzy testów). Raport porównuje wykonanie z jedną wybraną wersją i jednym zakresem. Planu firmy nie dzielę na kanały ani SKU i nie sumuję z planami kanałów. Import odrzuca plan bez wersji (T-03), z nieznanym kodem kanału (B-11) i z powtórzonym kluczem miesiąc × zakres × wersja w pliku (T-04).

## Katalog błędów

Każdy wpis trafia do `staging.reject_log` z `run_id`, plikiem, kluczem naturalnym (`record_key`), kodem (`reason_code`) i opisem. Pole `kind` mówi, czy rekord został odrzucony, czy przyjęty z oznaczeniem (ADR-005).

### Błędy techniczne

Wykrywa je import. Rekord z takim błędem nie trafia do staging.

| Kod | Błąd | Skutek |
| --- | --- | --- |
| T-01 | w nagłówku brakuje wymaganej kolumny | odrzucony cały plik; to błąd krytyczny przebiegu i mart nie zostaje opublikowany |
| T-02 | wartość niezgodna z typem (zła data, kwota z przecinkiem, flaga `tak`) | odrzucony rekord |
| T-03 | puste pole wymagane | odrzucony rekord |
| T-04 | ten sam klucz naturalny kilka razy w jednym pliku, z różną treścią | odrzucone wszystkie wiersze z tym kluczem, bo nie wiadomo, który jest prawdziwy. Identyczne powtórzenie nie jest błędem technicznym: import je przyjmuje, a transformacja zapisuje rozbieżność RZ-08 |
| T-05 | wartość spoza listy dozwolonych w polach takich jak `device` czy `delivery_method` | odrzucony rekord |
| T-06 | liczba wierszy albo skrót pliku inne niż w manifeście | odrzucony cały plik; błąd krytyczny przebiegu |
| T-07 | manifest bez `"synthetic": true` | odrzucona cała dostawa |

Ponowne wczytanie tego samego pliku (ten sam skrót w `staging.load_file`) nie jest błędem. Import pomija taki plik i zapisuje to w `staging.load_count` (NFR-03).

### Błędy biznesowe

Wykrywa je transformacja przy przenoszeniu danych ze staging do core. Rekord zostaje w staging.

| Kod | Błąd | Źródło |
| --- | --- | --- |
| B-01 | pozycja, płatność albo status bez zamówienia | shop, marketplace |
| B-02 | nieznany status zamówienia albo sprawy | shop, marketplace, rma |
| B-03 | zwrot (odstąpienie) większy niż sprzedaż (np. 4 zwrócone sztuki przy 3 sprzedanych); zwroty odrzucone się nie liczą | rma |
| B-04 | suma ilości w paczkach większa niż ilość w pozycji | erp |
| B-05 | w dostarczonym pliku stanów brakuje wiersza aktywnego SKU | erp |
| B-06 | nieznany kod rozstrzygnięcia | rma |
| B-07 | zamówienie wymiany bez sprawy albo bez pozycji pierwotnej | shop, marketplace |
| B-08 | nadanie przed złożeniem zamówienia albo doręczenie przed nadaniem | carrier |
| B-09 | ujemny stan albo rezerwacja większa niż stan fizyczny | erp |
| B-10 | sprawa do nieistniejącego zamówienia albo pozycji | rma |
| B-11 | miesiąc planu inny niż pierwszy dzień miesiąca albo nieznany kanał planu | plan |
| B-12 | produkt, SKU albo kategoria wskazuje nieistniejący element katalogu | erp |
| B-13 | zdarzenie albo koszyk z nieistniejącą sesją | web |
| B-14 | koszt kampanii, której nie ma w słowniku | ads |
| B-15 | odpowiedź przewoźnika o nieznanej paczce | carrier |
| B-16 | paczka, pozycja sprawy RMA albo korekta wskazuje pozycję innego zamówienia | erp, rma |

### Rozbieżności

Rekord trafia do core, ale z oznaczeniem.

| Kod | Rozbieżność | Co trafia do core |
| --- | --- | --- |
| RZ-01 | nieznany kod oferty albo SKU | pozycja z `sku_id = -1` („nieznany”) i zachowanym kodem źródłowym (A-08, NFR-02) |
| RZ-02 | brak wersji kosztu SKU na dzień zamówienia | pozycja z pustym `unit_cost_pln` (A-09, FR-04) |
| RZ-03 | nieznany kod kampanii w sesji | sesja z kampanią `-1` („nieprzypisane”) |
| RZ-04 | kod przyczyny bez mapowania na wspólny słownik | przyczyna `-1` i zachowany kod źródłowy |
| RZ-05 | przewoźnik w odpowiedzi API inny niż w WMS | obowiązuje wartość z WMS |
| RZ-06 | stan dostępny różny od stanu fizycznego minus zarezerwowany i uszkodzony | wartości ze źródła; raport liczy dostępność z pól składowych |
| RZ-07 | suma `line_net_pln` pozycji różni się od `order_net_pln` zamówienia ze źródła (co do grosza) | zamówienie przyjęte, wpis do uzgodnienia dla finansów (R-07, NFR-02) |
| RZ-08 | identyczny wiersz powtórzony w pliku | do core trafia jeden wiersz, a różnica kwot trafia do uzgodnienia dla finansów (FR-30, TC-FR-30-01) |
| RZ-09 | przyjęcie towaru z niepełnym kosztem (bez transportu albo cła) | przyjęcie i wersja kosztu z oznaczeniem; marża pozycji niedostępna (FR-04) |
| RZ-10 | suma prowizji pozycji różna od prowizji zamówienia | obowiązują kwoty z pozycji, różnica trafia do uzgodnienia (FR-29, FR-30) |

Razem są 33 reguły. R-07 z wymagań prowadzącego wymaga co najmniej 10 testów jakości, więc testy w etapie 7 wybiorę z tej listy.

## Skąd biorą się tabele core

Każda tabela core z etapu 4 ma źródło albo regułę, według której ją wyliczam.

| Tabela core | Skąd |
| --- | --- |
| `category`, `brand`, `product`, `sku`, `bundle_component` | erp (katalog) |
| `sku_alias` | erp (`sku_ean.csv`), shop i marketplace (`offers.csv`) |
| `sku_cost_version` | wyliczana z `erp/goods_receipts.csv` (średnia ważona) |
| `sku_price_version` | shop i marketplace (`prices.csv`) |
| `channel` | stałe wiersze `SHOP` i `MARKETPLACE` w skrypcie bazy; nowy kanał to nowy wiersz (NFR-B07) |
| `sales_order`, `sales_payment`, `sales_order_status`, `sales_order_line`, `promotion` | shop i marketplace; `sales_order.session_id` pochodzi z web (zdarzenie `purchase`) |
| `sales_correction` | wyliczana z `rma/case_lines.csv` |
| `sales_plan` | plan |
| `customer`, `customer_segment_version`, `customer_channel_account` | shop i marketplace (`customers.csv`, `orders.csv`); skróty według ADR-006 i GB-17 |
| `web_session`, `web_event`, `cart` | web |
| `campaign`, `campaign_cost` | ads |
| `warehouse`, `goods_receipt`, `stock_file`, `stock_snapshot`, `shipment`, `shipment_line`, `item_unit` | erp (magazyn); `shipment` uzupełniają dane od przewoźników |
| `carrier` | carrier |
| `rma_case`, `rma_line`, `rma_status`, `return_reason` | rma |
| `calendar_day`, `source_completeness` | wyliczane przez skrypt bazy i import |
| `mart.security_user_category` | konfiguracja projektu, nie pochodzi ze źródła |

Po odpowiedziach zespołu z 10.12 kontrakty dodały do modelu logicznego prowizję zamówienia, znacznik pełnego kosztu i dwa fakty w mart (etap 4, decyzje L-11–L-13).

## Skala danych dla generatorów

Skala dla 24 miesięcy historii (NFR-08). Minimalną liczbę zamówień, produktów, kategorii i marek podaje karta GB-10, a liczbę zdarzeń karta GB-11. Pozostałe wartości to moja propozycja. Czas budowy całej bazy (poniżej 2 godzin, NFR-07) i czas raportu (NFR-01) trzeba zmierzyć na pełnych danych.

| Dane | Liczba wierszy |
| --- | --- |
| produkty, kategorie, marki | co najmniej 2 000, 8 i 30 |
| SKU, magazyny, przewoźnicy | co najmniej 2 000 (każdy produkt ma co najmniej jeden wariant), 3 i 3 |
| zamówienia, pozycje | co najmniej 100 000 i ok. 240 000 |
| sesje, zdarzenia | ok. 300 000 i co najmniej 1 000 000 |
| wiersze stanów magazynowych | 2 000 × 3 × 730, czyli co najmniej 4 380 000 |
| sprawy RMA, pozycje spraw | ok. 8 000 i 10 000 |
| przypadki kontrolne | co najmniej jeden na każdy kod błędu z danego źródła |

## Przykładowe rekordy dla każdego źródła

Przykłady pokazują te same dane syntetyczne co etap 4 i dane demo w bazie: zamówienie SKL-000123 ze sklepu i MP-000777 z marketplace. Dzięki temu rekord z jednego pliku da się odnaleźć w pozostałych. Nagłówki CSV zawierają wszystkie pola z kontraktu. Nieobowiązkowe pola z danymi osobowymi zostawiłem puste.

### 1. Sklep internetowy

`shop/orders.csv`

```csv
order_number,order_type,rma_case_number,customer_ref,guest_email,ordered_at,basket_discount_pln,shipping_fee_pln,order_net_pln,delivery_name,delivery_phone,delivery_street,delivery_city,delivery_postal_code,updated_at
SKL-000123,sale,,K-501,,2026-10-14T23:50:00+02:00,20.00,0.00,180.00,,,,Kraków,30-001,2026-10-15T00:20:00+02:00
```

`shop/order_lines.csv`

```csv
order_number,line_no,offer_code,quantity,unit_price_net_pln,product_discount_pln,promotion_code,original_order_number,original_line_no,updated_at
SKL-000123,1,OF-A,2,50.00,0.00,,,,2026-10-14T23:50:00+02:00
SKL-000123,2,OF-B,1,100.00,0.00,,,,2026-10-14T23:50:00+02:00
```

`shop/payments.csv` (180,00 zł netto to 221,40 zł brutto przy VAT 23%)

```csv
payment_id,order_number,confirmed_at,amount_gross_pln
PAY-9001,SKL-000123,2026-10-15T00:20:00+02:00,221.40
```

### 2. Marketplace

`marketplace/orders.csv` (prowizja podana tylko dla całego zamówienia)

```csv
order_number,order_type,rma_case_number,customer_ref,ordered_at,basket_discount_pln,shipping_fee_pln,order_net_pln,order_commission_net_pln,delivery_name,delivery_phone,delivery_street,delivery_city,delivery_postal_code,updated_at
MP-000777,sale,,kupujacy-501,2026-11-05T10:00:00+01:00,0.00,0.00,100.00,10.00,,,,Kraków,30-001,2026-11-05T10:05:00+01:00
```

`marketplace/order_lines.csv` (`commission_net_pln` jest puste, więc prowizję 10,00 zł dzieli transformacja: 8,00 i 2,00 zł)

```csv
order_number,line_no,offer_code,quantity,unit_price_net_pln,product_discount_pln,promotion_code,original_order_number,original_line_no,commission_net_pln,updated_at
MP-000777,1,MP-A,1,80.00,0.00,,,,,2026-11-05T10:00:00+01:00
MP-000777,2,MP-C,1,20.00,0.00,,,,,2026-11-05T10:00:00+01:00
```

### 3. ERP/WMS

`erp/skus.csv` (przecinek w nazwie, więc wartość jest w cudzysłowie)

```csv
sku_code,product_code,variant_name,is_bundle,is_seasonal,is_active,withdrawn_on,updated_at
SKU-A,P-A,"Słuchawki demo A, czarne",false,false,true,,2026-09-01T08:00:00+02:00
```

`erp/goods_receipts.csv` (dostawa, która zmienia koszt SKU A z 30,00 na 32,00 zł)

```csv
receipt_id,warehouse_code,sku_code,received_on,quantity,unit_cost_pln,is_cost_complete
PZ-1015-A,W1,SKU-A,2026-10-15,10,34.00,true
```

`erp/stock_W1.csv`

```csv
snapshot_date,warehouse_code,sku_code,qty_physical,qty_reserved,qty_available,qty_damaged
2026-10-15,W1,SKU-A,10,2,8,0
```

`erp/shipments.csv` i `erp/shipment_lines.csv`

```csv
shipment_id,channel_code,order_number,warehouse_code,carrier_code,delivery_method,split_reason
P1,SHOP,SKL-000123,W1,KURIER-1,courier,
```

```csv
shipment_id,line_no,quantity
P1,1,2
```

### 4. Analityka WWW

`web/sessions.jsonl`

```json
{"session_id":"7001","started_at":"2026-10-14T23:30:00+02:00","device":"desktop","utm_source":"search","utm_medium":"cpc","utm_campaign":"JESIEN-26","has_consent":true}
```

`web/events.jsonl` (zakup w tej sesji)

```json
{"event_id":"E-9001","session_id":"7001","event_type":"purchase","event_at":"2026-10-14T23:50:05+02:00","order_number":"SKL-000123","has_consent":true}
```

### 5. Platformy reklamowe

`ads/campaigns.csv`

```csv
campaign_code,platform,campaign_name,utm_source,utm_medium
JESIEN-26,google_ads,Jesień 2026,search,cpc
```

`ads/campaign_costs.csv`

```csv
cost_date,campaign_code,cost_net_pln
2026-10-14,JESIEN-26,50.00
```

### 6. Przewoźnicy

`carrier/shipment_status.jsonl`

```json
{"shipment_id":"P1","carrier_code":"KURIER-1","response_at":"2026-10-16T13:00:00+02:00","shipped_at":"2026-10-15T13:10:00+02:00","delivered_at":"2026-10-16T12:00:00+02:00","promised_delivery_on":"2026-10-17","region":"12","cost_net_pln":"12.00"}
```

### 7. System RMA

`rma/cases.csv`

```csv
case_number,channel_code,order_number,case_type,source_type_code,reported_at,contact_name,contact_email,contact_phone,description
3001,SHOP,SKL-000123,withdrawal,ODSTAPIENIE,2026-10-20T10:00:00+02:00,,,,
```

`rma/case_lines.csv` (zwrot SKU B, czyli pozycji 2)

```csv
channel_code,case_number,line_no,order_line_no,quantity,serial_number,reported_reason_code,verified_reason_code,resolution_code,fulfilment_method,reported_on,verified_on,decided_on,returned_to_sale_on,correction_net_pln
SHOP,3001,1,2,1,,ZMIANA-ZDANIA,ZMIANA-ZDANIA,refund,bank_transfer,2026-10-20,2026-10-24,2026-10-24,2026-10-24,
```

### 8. Plan finansowy

`plan/sales_plan.csv` (drugi wiersz to plan całej firmy, dlatego kanał jest pusty)

```csv
plan_month,channel_code,plan_version,net_plan_pln
2026-10-01,SHOP,budzet-2026,150000.00
2026-10-01,,budzet-2026,200000.00
```

### Co z nich powstaje

Z tych wierszy transformacja buduje tabele core z etapu 4. Na przykład `paid_at` to 15.10 00:20 z pliku `payments.csv`, rabat koszykowy rozkłada się po 10,00 zł na każdą pozycję, a `sales_correction` dostaje -90,00 zł z datą 24.10.

Gdy to samo SKU występuje w zamówieniu dwa razy, plik `order_lines.csv` ma dwa wiersze z tym samym `offer_code` i różnym `line_no`. Paczki i zwroty wskazują wtedy `line_no`, a nie SKU. Całe takie zamówienie rozpisałem w [etapie 4](04-projekt-logiczny.md#dwie-pozycje-tego-samego-sku).

## Pytania do recenzji

Odpowiedzi zespołu z 10.12.2026:

1. Pliki i klucze naturalne przyjęte jako wymaganie dla GB-10, GB-11 i GB-12. Autorzy potwierdzą klucze na próbkach, a autor GB-11 da po jednej próbce paczek i kosztów kampanii.
2. Zasadę duplikatów doprecyzowałem: powtórzenie z inną treścią odrzuca wszystkie wiersze (T-04), a identyczne powtórzenie daje jeden wiersz i rozbieżność RZ-08. Nadal czekam na potwierdzenie autora GB-14.
3. Samo RZ-07 nie wystarcza. Finanse dostają raport rozbieżności (FR-30) z kwotą źródła, kwotą raportu, różnicą i przyczyną dla każdego rekordu (`mart.fact_source_reconciliation`, etap 4).

Kolejny etap to projekt fizyczny: schematy, role, typy, indeksy, rejestr ładowania i klucze z `NULLS NOT DISTINCT`.
