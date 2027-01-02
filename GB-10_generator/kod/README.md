# GB-10 v1.3.0 – generator danych sprzedaży GadgetBox

Powtarzalny generator syntetycznych danych. Wynik jest zgodny z **kontraktem źródeł (etap 5, GB-09)**:
dostawy `dostawy/<dzień danych>/` z podkatalogami `shop/`, `marketplace/`, `erp/`, manifestem (`"synthetic": true`, SHA-256),
ładowaniem przyrostowym (`updated_at`), przypadkami kontrolnymi (`control_cases.csv`) i dostawami negatywnymi.
Dane są fikcyjne (e-maile w domenie `example.test`).

## Wymagania

Python 3.13 (plik `.python-version`), `numpy==2.5.3` i `pandas==3.0.5` (`pip install -r requirements.txt`). Strefa `Europe/Warsaw` (`zoneinfo`; na Windows `pip install tzdata`).

## Uruchomienie

```text
python generate_sales.py --preset full   --out out/full     # pełny zestaw (ok. 30 s)
python generate_sales.py --preset sample --out out/sample   # próbka 2026-08-01..2026-11-30, 3000 zamówień (ok. 1,5 s)
python verify_contract.py out/full --full                   # symulacja importu: typy, klucze, T/B/RZ, przypadki kontrolne
python verify_output.py out/full/model_wewnetrzny           # kryteria wolumenowe karty GB-10 + raport liczności
python test_reproducibility.py --preset sample              # dwa uruchomienia = identyczne SHA-256 wszystkich plików
python test_regression.py                                   # testy regresyjne DEF-01..DEF-12, DEF-GB10-13..17 i negatywne walidatora
```

## Układ wyniku

```text
dostawy/<RRRR-MM-DD>/manifest.json
dostawy/<RRRR-MM-DD>/shop/         orders, order_lines, payments, order_status_history, customers, offers, prices, promotions, control_cases
dostawy/<RRRR-MM-DD>/marketplace/  jak wyżej (customer_ref = login kupującego, prowizje, kody promocji MP-…)
dostawy/<RRRR-MM-DD>/erp/          categories, brands, products, skus, bundle_components, sku_ean, control_cases
testy_negatywne/                   T-01 brak kolumny, T-06 zły skrót pliku, T-07 manifest bez "synthetic"
przekazanie/                       pliki wejściowe dla GB-11 i GB-12 oraz lista przypadków brzegowych
model_wewnetrzny/                  płaski model roboczy generatora (źródło raportów liczności)
```

Pełny zestaw ma trzy dostawy: 2026-10-31 (stan początkowy i dane do tego dnia), 2026-11-30 (przyrost listopada), 2026-12-01
(przyrost dnia). Dzięki temu zmiana segmentu klienta (SCD2), statusy i płatności pojawiają się jako przyrosty, tak jak w produkcji.

## Parametry (preset `full`)

`--seed 20261201`, `--start 2024-12-01`, `--end 2026-11-30` (24 miesiące), `--orders 110000`, `--products 2000`, `--brands 30`.
Ten sam seed i parametry dają bajt w bajt te same pliki.

## Założenia i zgodność z kontraktem

- Formaty: CSV UTF-8 bez BOM, `,`, `"`, koniec linii `\n`; kwoty netto jako tekst `12.00`; czas ISO 8601 z offsetem; brak wartości = pusty ciąg.
- `order_net_pln` = suma (ilość × cena − rabat pozycji) − rabat koszyka, bez dostawy (RZ-07). `product_discount_pln` to kwota dla całej pozycji.
- Płatność: `amount_gross_pln` = (netto zamówienia + dostawa) × 1,23, zaokrąglone do grosza. Tylko potwierdzone płatności; wymiany nie mają płatności.
- Marketplace: prowizja na zamówieniu, na pozycjach, w obu miejscach albo wcale (FR-29, RZ-10); część e-maili klientów pusta (maskowanie); kody promocji z prefiksem `MP-`.
- Przykłady z etapów 4–7 (SKL-000123, SKL-000125, MP-000777, K-501 B2C→B2B od 1.11, DEMO-10) są w danych, gdy okres obejmuje 2026-08-01..2026-11-05.
- Przypadki kontrolne: wiersze z prefiksem `ERR-`/`ERR-MP-`, wpisane do `control_cases.csv` (źródło, plik, klucz, oczekiwany kod). Pokryte: T-02..T-05, B-01, B-02, B-07, B-12, RZ-01, RZ-07, RZ-08, RZ-10; RZ-02 dotyczy SKU z flagą `MISSING_COST` (weryfikuje etap 7).
- Koszty zakupu **nie** są w ERP: wersje kosztu powstają ze średniej ważonej przyjęć z GB-11. `przekazanie/GB-11_koszty_sku.csv` to wzorzec; 6 SKU `MISSING_COST` nie może mieć przyjęć.
- Wymiany (`order_type = exchange`) niosą `rma_case_number`; sprawy ma utworzyć GB-12 z `przekazanie/GB-12_sprawy_do_wygenerowania.csv` (także korekty płatności dla anulowań po opłaceniu).
- Poza zakresem GB-10: ruch WWW, magazyn, przesyłki, reklamacje (GB-11, GB-12).
- Wolumen: ok. 241 000 pozycji zamówień sprzedaży (średnio 2,19 na zamówienie), zgodnie z kontraktem (ok. 240 000); kryterium jest w raporcie liczności (tolerancja ±10%).
- Korekty płatności dla anulowań po opłaceniu (`GB-12_sprawy_do_wygenerowania.csv`): rabat koszyka rozdzielony na pozycje metodą największych reszt (FR-01), suma korekt = `order_net_pln`. Pozycje bezpłatne (gratis) nie dostają korekty; ich **komplet** jest w `przekazanie/GB-12_pozycje_bez_korekty.csv`. Plik `przypadki_brzegowe.csv` zawiera tylko po jednym przykładzie każdego typu przypadku.
- Horyzont danych: pliki przekazania obejmują tylko zdarzenia widoczne w dostawach (do dnia ostatniej dostawy). Anulowanie, które nastąpi po ostatniej dostawie, nie jest przekazywane; takie zamówienie jest dla GB-11 opłacone i jeszcze niewysłane, a korektę dostanie GB-12 w dostawie, w której pojawi się status `cancelled`.
- Walidator wyznacza oczekiwany komplet rekordów dla GB-11 i GB-12 bezpośrednio z dostaw (alokacja FR-01 liczona niezależnie) i porównuje go z plikami 1:1: braki, nadmiar, duplikaty, kwoty, ilości, SKU, daty.
- Plik kosztów `GB-11_koszty_sku.csv` jest sprawdzany względem historii kosztu modelu wewnętrznego: flaga `has_receipts`, data i koszt dodatni przy `true`, puste pola przy `false`, unikalny klucz (SKU, `valid_from`), SKU z katalogu ERP, komplet rekordów. Jedyne wiersze spoza modelu to jawnie wyliczone koszty przykładów SKU-A/B/C z etapu 4.
- Pliki przekazania muszą mieć unikalne nazwy kolumn i poprawną liczbę pól w każdym wierszu. Odczyt kosztów jest wspólny dla kontroli RZ-02 i walidacji GB-11 (DEF-GB10-15/17).
- Referencyjne pliki `model_wewnetrzny/skus.csv` i `erp_cost_history.csv` są sprawdzane względem SHA-256 i liczby wierszy zapisanych w manifeście modelu; ich klucze i wartości kosztów są walidowane przed porównaniem ze wzorcem (DEF-GB10-16). Manifest potwierdza spójność plików, nie autentyczność wobec celowego przeliczenia wszystkich sum kontrolnych.
- Manifesty modelu i dostaw muszą być poprawnymi obiektami JSON. Manifest dostawy musi mieć ziarno będące liczbą całkowitą równą ziarnu z manifestu modelu wewnętrznego (`parameters.seed`). Brak lub uszkodzenie pliku referencyjnego, manifestu albo pliku przekazania skutkuje niezaliczoną kontrolą, kodem wyjścia 1 i raportem, jeśli podano `--raport` (DEF-GB10-17).
- Przekazanie GB-12: dopuszczalne kombinacje to `payment_correction / refund / bank_transfer` (bez numeru wymiany) i `complaint / replacement / exchange_order` (bez kwoty korekty). Numer RMA jest obowiązkowy, w formacie `RMA-000001`, unikalny dla sprawy w obu kanałach i typach; może powtarzać się na jej pozycjach. Data reklamacji dla wymiany to dzień poprzedzający złożenie zamówienia wymiany.
- Przekazanie GB-11: typ i data zamówienia, płatność, wysyłka i doręczenie są porównywane z dostawami. Sposób dostawy, województwo/TERYT i planowana data dostawy nie występują w źródłowych zamówieniach; walidator sprawdza ich domeny, wzajemną spójność i zgodność między pozycjami zamówienia. Planowana data może wykraczać poza horyzont zdarzeń.
- Dowolny okres (`--start`, `--end`) daje co najmniej dwie dostawy i co najmniej jedną zmianę segmentu klienta (SCD2).

## Powtarzalność

Gwarancja dotyczy środowiska referencyjnego (Python 3.13, `numpy==2.5.3`): ten sam seed i parametry dają bajt w bajt identyczne dostawy, testy negatywne, pliki przekazania i model wewnętrzny. Wyjątek z założenia: `model_wewnetrzny/manifest.json` zapisuje wersje Pythona i NumPy, więc w innym środowisku różni się tylko tymi polami. Manifesty dostaw nie zawierają wersji środowiska.

## CI

Workflow `.github/workflows/gb10-generator.yml` przy każdym pull requeście uruchamia: generowanie próbki, walidację kontraktu, kontrolę integralności, test powtarzalności i testy regresyjne. Pełny preset działa co tydzień i na żądanie (Actions → GB-10 Generator → Run workflow, opcja `full`). Workflow nie używa Dockera.
