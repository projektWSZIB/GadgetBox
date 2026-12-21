-- ============================================================================
-- GB-15 | Prototyp sprzedaży netto z rzeczywistych dostaw GB-10
-- Wersja: 1.0 (2026-12-21)
-- Baza testowa: gadgetbox_gb14_test
-- Domyślne run_id sklepu: 5,8 (dostawy 2026-10-31 i 2026-11-30)
--
-- Zalecane uruchomienie w PowerShell (runner sam ustala katalog repozytorium):
--   .\etl\tests\run_gb15_demo.ps1 -Database gadgetbox_gb14_test -RunIds 5,8
--
-- Uruchomienie ręczne z katalogu głównego repozytorium:
--   psql -X -v ON_ERROR_STOP=1 -v run_ids=5,8 -d gadgetbox_gb14_test -f etl/tests/GB15_sales_mart_prototype.sql
--   (przed nim wykonaj SET ROLE gb_transform; po nim RESET ROLE;)
--
-- W razie innego środowiska zmień run_ids. Wartości muszą wskazywać
-- udane run_id dla shop_orders, shop_order_lines i shop_payments.
-- run_id=11 (2026-12-01) zawiera wyłącznie aktualizacje historii statusów
-- i nie jest wejściem dla tego obliczenia.
--
-- Uprawnienia: wykonuj jako gb_transform (SET ROLE gb_transform), nie jako
-- superuser/właściciel tabel. Skrypt czyta staging i tworzy tylko TEMP TABLE
-- w bieżącej sesji. Nie wykonuje INSERT/UPDATE/DELETE na tabelach projektu.
--
-- Definicja prototypu:
-- - sprzedaż obejmuje unikatowe zamówienia order_type='sale', które mają
--   potwierdzoną płatność;
-- - data sprzedaży = data pierwszej potwierdzonej płatności w Europe/Warsaw;
-- - zamówienia bez potwierdzonej płatności są wykluczone (w tym anulowane
--   przed płatnością); anulowanie po płatności nie usuwa pierwotnej sprzedaży;
-- - rabat produktowy odejmowany jest przed alokacją rabatu koszykowego;
-- - rabat koszykowy jest dzielony proporcjonalnie do wartości pozycji po
--   rabacie produktowym, z metodą największych reszt do pełnych groszy;
-- - wynik z pozycji jest uzgadniany z order_net_pln na poziomie zamówienia.
--
-- Ograniczenia: prototyp obejmuje wyłącznie kanał shop i wybrane run_id.
-- Nie stanowi kompletnego dashboardu R-05 (brak marketplace, YoY i planu).
-- ============================================================================

\set ON_ERROR_STOP on
\if :{?run_ids}
\else
  \set run_ids 5,8
\endif

\echo 'GB-15: przetwarzane run_id shop = ' :run_ids

DROP TABLE IF EXISTS pg_temp.gb15_sales_line_result;

CREATE TEMP TABLE gb15_sales_line_result
ON COMMIT PRESERVE ROWS
AS
WITH params AS (
    SELECT string_to_array(:'run_ids', ',')::bigint[] AS run_ids
),
selected_orders AS (
    SELECT
        o.run_id,
        o.order_number,
        o.order_type,
        o.order_net_pln::numeric AS order_net_pln,
        COALESCE(o.basket_discount_pln::numeric, 0::numeric)
            AS basket_discount_pln
    FROM staging.shop_orders AS o
    CROSS JOIN params AS prm
    WHERE o.run_id = ANY (prm.run_ids)
      AND o.order_number IS NOT NULL
),
unique_sale_orders AS (
    SELECT
        order_number,
        MIN(run_id) AS run_id,
        MIN(order_net_pln) AS order_net_pln,
        MIN(basket_discount_pln) AS basket_discount_pln
    FROM selected_orders
    GROUP BY order_number
    HAVING COUNT(*) = 1
       AND MIN(order_type) = 'sale'
),
first_payments AS (
    SELECT
        p.order_number,
        MIN(p.confirmed_at::timestamptz) AS first_confirmed_at
    FROM staging.shop_payments AS p
    CROSS JOIN params AS prm
    WHERE p.run_id = ANY (prm.run_ids)
      AND p.confirmed_at IS NOT NULL
    GROUP BY p.order_number
),
paid_orders AS (
    SELECT
        o.run_id,
        o.order_number,
        o.order_net_pln,
        o.basket_discount_pln,
        (p.first_confirmed_at AT TIME ZONE 'Europe/Warsaw')::date
            AS sales_date
    FROM unique_sale_orders AS o
    INNER JOIN first_payments AS p
        ON p.order_number = o.order_number
),
line_base AS (
    SELECT
        p.sales_date,
        p.run_id,
        p.order_number,
        p.order_net_pln,
        p.basket_discount_pln,
        l.line_no::numeric AS line_no_num,
        l.offer_code,
        l.quantity::numeric AS quantity,
        l.unit_price_net_pln::numeric AS unit_price_net_pln,
        COALESCE(l.product_discount_pln::numeric, 0::numeric)
            AS product_discount_pln,
        (
            l.quantity::numeric * l.unit_price_net_pln::numeric
            - COALESCE(l.product_discount_pln::numeric, 0::numeric)
        ) AS line_net_before_basket
    FROM paid_orders AS p
    INNER JOIN staging.shop_order_lines AS l
        ON l.order_number = p.order_number
       AND l.run_id = p.run_id
),
line_totals AS (
    SELECT
        lb.*,
        SUM(lb.line_net_before_basket)
            OVER (PARTITION BY lb.order_number) AS order_base_total
    FROM line_base AS lb
),
raw_allocations AS (
    SELECT
        lt.*,
        CASE
            WHEN lt.order_base_total > 0 THEN
                lt.basket_discount_pln * 100::numeric
                * lt.line_net_before_basket / lt.order_base_total
            ELSE 0::numeric
        END AS raw_discount_cents
    FROM line_totals AS lt
),
floored_allocations AS (
    SELECT
        ra.*,
        FLOOR(ra.raw_discount_cents) AS floor_discount_cents,
        ra.raw_discount_cents - FLOOR(ra.raw_discount_cents)
            AS fractional_remainder
    FROM raw_allocations AS ra
),
ranked_allocations AS (
    SELECT
        fa.*,
        ROW_NUMBER() OVER (
            PARTITION BY fa.order_number
            ORDER BY fa.fractional_remainder DESC, fa.line_no_num ASC
        ) AS remainder_rank,
        ROUND(fa.basket_discount_pln * 100::numeric)
            - SUM(fa.floor_discount_cents)
                OVER (PARTITION BY fa.order_number) AS remaining_cents
    FROM floored_allocations AS fa
),
allocated_lines AS (
    SELECT
        r.sales_date,
        r.run_id,
        r.order_number,
        r.order_net_pln,
        r.basket_discount_pln,
        r.line_no_num,
        r.offer_code,
        r.quantity,
        r.unit_price_net_pln,
        r.product_discount_pln,
        r.line_net_before_basket,
        (
            r.floor_discount_cents
            + CASE WHEN r.remainder_rank <= r.remaining_cents
                   THEN 1::numeric ELSE 0::numeric END
        ) / 100::numeric AS allocated_basket_discount_pln,
        ROUND(
            r.line_net_before_basket
            - (
                r.floor_discount_cents
                + CASE WHEN r.remainder_rank <= r.remaining_cents
                       THEN 1::numeric ELSE 0::numeric END
              ) / 100::numeric,
            2
        ) AS line_net_pln
    FROM ranked_allocations AS r
)
SELECT
    sales_date,
    DATE_TRUNC('month', sales_date)::date AS sales_month,
    run_id,
    order_number,
    order_net_pln,
    basket_discount_pln,
    line_no_num,
    offer_code,
    quantity,
    unit_price_net_pln,
    product_discount_pln,
    line_net_before_basket,
    allocated_basket_discount_pln,
    line_net_pln
FROM allocated_lines;

\echo 'GB-15: miesięczne uzgodnienie sprzedaży netto'

WITH per_order AS (
    SELECT
        sales_month,
        order_number,
        MAX(order_net_pln) AS source_net_pln,
        SUM(line_net_pln) AS calculated_net_pln,
        COUNT(*) AS lines_count
    FROM gb15_sales_line_result
    GROUP BY sales_month, order_number
)
SELECT
    CASE
        WHEN GROUPING(sales_month) = 1 THEN 'TOTAL'
        ELSE TO_CHAR(sales_month, 'YYYY-MM')
    END AS period,
    COUNT(*) AS orders_count,
    SUM(lines_count) AS lines_count,
    ROUND(SUM(source_net_pln), 2) AS source_net_pln,
    ROUND(SUM(calculated_net_pln), 2) AS calculated_net_pln,
    ROUND(SUM(source_net_pln - calculated_net_pln), 2)
        AS reconciliation_difference_pln,
    COUNT(*) FILTER (
        WHERE ROUND(source_net_pln - calculated_net_pln, 2) <> 0
    ) AS orders_with_difference
FROM per_order
GROUP BY GROUPING SETS ((sales_month), ())
ORDER BY GROUPING(sales_month), sales_month;

\echo 'GB-15: zamówienia wymagające wyjaśnienia (oczekiwane 0 wierszy)'

WITH per_order AS (
    SELECT
        sales_date,
        order_number,
        MAX(order_net_pln) AS source_net_pln,
        SUM(line_net_pln) AS calculated_net_pln,
        COUNT(*) AS lines_count
    FROM gb15_sales_line_result
    GROUP BY sales_date, order_number
)
SELECT
    sales_date,
    order_number,
    lines_count,
    ROUND(source_net_pln, 2) AS source_net_pln,
    ROUND(calculated_net_pln, 2) AS calculated_net_pln,
    ROUND(source_net_pln - calculated_net_pln, 2)
        AS reconciliation_difference_pln
FROM per_order
WHERE ROUND(source_net_pln - calculated_net_pln, 2) <> 0
ORDER BY sales_date, order_number;

\echo 'GB-15: kontrolna próbka rzeczywista SKL-101379 i SKL-101455'

SELECT
    sales_date,
    order_number,
    line_no_num AS line_no,
    offer_code,
    quantity,
    unit_price_net_pln,
    product_discount_pln,
    line_net_before_basket,
    allocated_basket_discount_pln,
    line_net_pln,
    order_net_pln
FROM gb15_sales_line_result
WHERE order_number IN ('SKL-101379', 'SKL-101455')
ORDER BY order_number, line_no_num;

-- Temp table znika po zamknięciu sesji psql.
