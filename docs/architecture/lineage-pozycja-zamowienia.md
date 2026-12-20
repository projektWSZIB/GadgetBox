# Lineage: skąd bierze się kwota sprzedaży w raporcie (GB-08)

Śledzimy jedną pozycję zamówienia od źródła do wyniku raportu. Liczby pochodzą z przykładu kontrolnego na stronie „Model BI”, więc recenzent może je przeliczyć ręcznie.

**Przykład:** zamówienie sklepu `SKL-000123` złożone 14.10.2026 o 23:50, pierwsza płatność potwierdzona 15.10.2026 o 00:20 (czas warszawski).

| Pozycja | SKU | Ilość | Cena netto | Wartość przed rabatem koszykowym | Koszt jednostkowy (SCD2) |
| --- | --- | --- | --- | --- | --- |
| 1 | A | 2 | 50,00 zł | 100,00 zł | 30,00 zł |
| 2 | B | 1 | 100,00 zł | 100,00 zł | 60,00 zł |

Rabat koszykowy: 20,00 zł. Zamówienie wysłano w dwóch paczkach.

## Przepływ

![Lineage pozycji zamówienia](diagramy/lineage-pozycja-zamowienia.png)

Rysunek generuje skrypt [diagramy/rysuj_architekture.py](diagramy/rysuj_architekture.py). Nazwy encji pochodzą z [modelu koncepcyjnego](../data-model/02-model-koncepcyjny.md), a nazwy tabel są takie jak w migracjach z etapu 7 (`db/migrations`).

## Krok po kroku

| Krok | Tabela | Klucz | Przekształcenie | Wynik dla przykładu |
| --- | --- | --- | --- | --- |
| 1. Źródło | sklep, eksport tabel: `shop/orders.csv`, `order_lines.csv`, `payments.csv`, `order_status_history.csv` (etap 5) | `order_number`, (`order_number`, `line_no`) | brak, odczyt | 2 pozycje, rabat 20 zł, płatność 15.10 00:20 |
| 2. Staging | `staging.shop_orders`, `shop_order_lines`, `shop_payments`, `shop_order_status_history` | klucze źródłowe + `run_id`, `load_file_id`, `row_no` | rzutowanie typów, zapis 1:1; rekord z błędem technicznym (zły typ, brak klucza, duplikat) trafia do `staging.reject_log` z powodem | 2 pozycje przyjęte, 0 odrzuconych; odczytane = przyjęte + odrzucone |
| 3a. Core: zamówienie | `core.sales_order` | (`channel_id`, `order_number`) → `order_id` | kanał w kluczu, więc ten sam numer w sklepie i na marketplace się nie zderza; `ordered_at` = złożenie, `paid_at` = **najwcześniejsza** potwierdzona płatność z encji Płatność (`core.sales_payment`, ADR-003, K-05); klient jako klucz pseudonimizowany (ADR-006); zamówienie bez pozycji albo z nieznanym statusem trafia do `reject_log` jako błąd biznesowy | `SHOP`, `SKL-000123`, `paid_at` = 15.10 00:20 |
| 3b. Core: pozycja | `core.sales_order_line` | `order_line_id`; unikalne (`order_id`, `line_no`) | alias SKU → wspólny SKU (GB-17), a nieznany alias daje SKU „nieznany” i rozbieżność w `reject_log`, nie odrzucenie; rabat koszykowy dzielony proporcjonalnie do wartości netto pozycji po rabatach produktowych, grosze metodą największych reszt, przy remisie według rosnącego `line_no` (FR-01, NFR-09); `line_net_pln` = wartość − rabat produktowy − przydział rabatu koszykowego; bez VAT i dostawy | rabat 10,00 + 10,00 zł; `line_net_pln` = 90,00 i 90,00 zł |
| 3c. Core: koszt | `core.sku_cost_version`, SCD2 (GB-09, GB-26) | (`sku_id`, `valid_from`) | koszt z wersji obowiązującej w dniu złożenia zamówienia (ADR-004), kopiowany na pozycję jako `unit_cost_pln`; zestaw = suma kosztów składników; brak wersji = pusty koszt z oznaczeniem, nie 0 zł | COGS 2 × 30 = 60 zł i 1 × 60 = 60 zł |
| 4. Mart | `mart.fact_sales_line` | `order_line_id` + klucze wymiarów | tylko zamówienia typu „sprzedaż” z potwierdzoną płatnością; anulowanie przed płatnością wyklucza zamówienie, anulowanie po płatności nie (zwrot to osobna korekta, FR-02, FR-08); `sale_date_key` = data `paid_at` w strefie Europe/Warsaw; paczki łączą się przez encję „pozycja w paczce” w osobnym fakcie, więc nie mnożą wierszy sprzedaży | 2 wiersze, `sale_date_key` = **20261015** (nie 14.10) |
| 5. Raport | miara „Sprzedaż netto” | — | `SUM(line_net_pln)`; liczba zamówień = `COUNT(DISTINCT order_id)`; marża = sprzedaż − COGS, marża % z sum | 180,00 zł, 1 zamówienie, AOV 180,00 zł, marża 60,00 zł (33,33%) |

## Kontrole po drodze

- **Liczności (GB-14):** dla każdej tabeli i kroku `odczytane = przyjęte + odrzucone` w `staging.load_count`.
- **Brak podwojenia:** dwie paczki nie zmieniają liczby wierszy `fact_sales_line` (2) ani kwoty (180 zł).
- **Uzgodnienie ze źródłem (GB-32, NFR-02):** suma `line_net_pln` w mart dla zakresu dat równa się sumie ze źródła z tolerancją ≤ 0,1%; zbiór ID zamówień zgodny co do sztuki.
- **Data:** zamówienie złożone przed północą, a opłacone po północy, trafia do dnia płatności. To przypadek testowy dla ADR-003.
- **Zwrot nie zmienia sprzedaży pierwotnej:** jeśli klient zwróci SKU B, wiersz pozycji zostaje (90,00 zł 15.10), a korekta −90,00 zł trafia do okresu zatwierdzenia zwrotu (FR-08, K-10).

## Co już działa, a co powstanie później

Stan po etapie 7 (GB-13), czyli po scaleniu pull requestu 2 z 14.12.2026. Poprzednia wersja tej tabeli opisywała model startowy z GB-06, w którym mart był jeszcze widokiem `mart.v_sales_line`, a data sprzedaży liczyła się od złożenia zamówienia.

| Element | Stan |
| --- | --- |
| Tabele z kroków 2–4: staging sklepu, `load_run`, `load_count`, `reject_log`, `core.sales_order`, `core.sales_payment`, `core.sales_order_line`, `core.sku_cost_version`, `mart.fact_sales_line` z kluczami wymiarów | działa, migracje 002–006 (GB-13) |
| Reguły z kroków 3–4: podział rabatu koszykowego metodą największych reszt (`core.allocate_amount`), koszt z wersji ważnej w dniu złożenia zamówienia (`core.sku_cost_on`), data w strefie Europe/Warsaw (`core.warsaw_date`), kontrole jakości | działa, migracje 008–010 (kontrole jakości i blokada publikacji `core.assert_quality()` w 010); testy `t_e7_02`, `t_e7_03`, `t_e7_05`–`t_e7_07` |
| Przykład SKL-000123: 180,00 zł zaksięgowane 15.10, 1 zamówienie mimo dwóch paczek, marża 60,00 zł, zwrot jako osobna korekta | działa na danych demo, test `t_e7_01` |
| Ponowne wczytanie tej samej dostawy bez duplikatów | działa na danych demo, test `t_e7_04` |
| Import plików źródłowych do staging (krok 1 → 2) | GB-14, GB-16, GB-18. Do tego czasu dane demo (`db/demo/001_dane_demo.sql`) zapisują rejestr dostawy w staging, a rekordy od razu w core i mart |
| Transformacje staging → core → mart (kroki 2 → 4): mapowanie aliasów SKU, wyliczenie rabatów i kosztu na pozycji, ładowanie faktów | GB-17–GB-20. Reguły, z których korzystają, już są w bazie (wiersz wyżej) |
| Uzgodnienie mart ze źródłem (NFR-02) | tabela `mart.fact_source_reconciliation` jest, obliczanie jej w każdym przebiegu to GB-32 |
