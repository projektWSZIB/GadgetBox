-- ============================================================================
-- GB-15 | Prototyp sprzedaży netto z dostaw GB-10 (wariant po QA 22.12.2026)
-- Baza referencyjna: gadgetbox_gb14_test
-- shop run_id dla orders/lines/payments: 5,8
-- shop run_id dla status history: 5,8,11 (11 zawiera tylko aktualizacje statusów)
--
-- Uruchomienie zalecane przez runner:
--   .\etl\tests\run_gb15_demo.ps1 -Database gadgetbox_gb14_test `
--       -RunIds "5,8" -StatusRunIds "5,8,11"
--
-- Run IDs zależą od konkretnej bazy. W innym środowisku pobierz je z raportu
-- GB-14: osobno run_ids.shop dla orders/lines/payments i run_id dla
-- shop/order_status_history (w tym dostawy przyrostowe z aktualizacjami).
-- Nie używaj run_id=1; w bazie referencyjnej run_id=11 jest wyłącznie statusem.
--
-- Uprawnienia: wykonuj jako gb_transform, nie jako superuser/właściciel tabel.
-- Skrypt odczytuje staging i tworzy wyłącznie TEMP TABLE. Nie wykonuje
-- INSERT/UPDATE/DELETE na trwałych tabelach projektu.
--
-- Kwalifikacja sprzedaży:
-- - unikatowe order_type='sale' z co najmniej jedną potwierdzoną płatnością;
-- - data sprzedaży = data pierwszej potwierdzonej płatności w Europe/Warsaw;
-- - anulowanie przed lub w tym samym czasie co pierwsza płatność wyklucza
--   zamówienie z wyniku; przy sprzecznej sekwencji (anulowanie, a potem
--   płatność) tworzony jest jawny rekord wyjątku w TEMP TABLE;
-- - anulowanie po pierwszej płatności nie usuwa pierwotnej sprzedaży;
-- - rabat produktowy odejmowany jest przed alokacją rabatu koszykowego;
-- - rabat koszykowy jest dzielony proporcjonalnie po rabacie produktowym,
--   metodą największych reszt do pełnych groszy;
-- - suma netto pozycji jest uzgadniana z order_net_pln na zamówieniu.
--
-- Zakres: wyłącznie kanał shop i wskazane run IDs. To nie jest dashboard R-05,
-- nie publikuje do mart i nie implementuje zwrotów/korekt ani docelowego ETL.
-- ============================================================================

\set ON_ERROR_STOP on
\if :{?run_ids}
\else
  \set run_ids 5,8
\endif
\if :{?status_run_ids}
\else
  \set status_run_ids 5,8,11
\endif

\echo 'GB-15: przetwarzane run_id shop orders/lines/payments = ' :run_ids
\echo 'GB-15: przetwarzane run_id shop order_status_history = ' :status_run_ids

DROP TABLE IF EXISTS pg_temp.gb15_sales_line_result;
DROP TABLE IF EXISTS pg_temp.gb15_status_exception_result;
DROP TABLE IF EXISTS pg_temp.gb15_params;

CREATE TEMP TABLE gb15_params
ON COMMIT PRESERVE ROWS
AS
SELECT
    string_to_array(:'run_ids', ',')::bigint[] AS run_ids,
    string_to_array(:'status_run_ids', ',')::bigint[] AS status_run_ids;

-- Runner/SQL ma przerwać wykonanie, jeśli zakres orders jest pusty albo
-- brakuje historii dla unikatowego zamówienia sale z potwierdzoną płatnością.
-- Zamówienia bez płatności są wykluczane i nie wymagają historii statusów.
DO $gb15_input_guard$
DECLARE
    v_order_rows bigint;
    v_missing_status_orders bigint;
    v_run_ids bigint[];
    v_status_run_ids bigint[];
BEGIN
    SELECT run_ids, status_run_ids
      INTO v_run_ids, v_status_run_ids
      FROM pg_temp.gb15_params;

    SELECT COUNT(*)
      INTO v_order_rows
      FROM staging.shop_orders AS o
      CROSS JOIN pg_temp.gb15_params AS prm
     WHERE o.run_id = ANY (prm.run_ids)
       AND o.order_number IS NOT NULL;

    IF v_order_rows = 0 THEN
        RAISE EXCEPTION
            'GB-15: pusty zakres run_ids=% — brak nagłówków shop_orders.',
            v_run_ids;
    END IF;

    WITH params AS (
        SELECT * FROM pg_temp.gb15_params
    ),
    selected_orders AS (
        SELECT o.run_id, o.order_number, o.order_type
        FROM staging.shop_orders AS o
        CROSS JOIN params AS prm
        WHERE o.run_id = ANY (prm.run_ids)
          AND o.order_number IS NOT NULL
    ),
    unique_sale_orders AS (
        SELECT order_number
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
    paid_unique_sale_orders AS (
        -- Historia statusów jest wymagana tylko dla sprzedaży z płatnością.
        -- Zamówienia bez potwierdzonej płatności i tak są wykluczane z netto,
        -- więc brak ich historii nie może blokować obliczenia.
        SELECT o.order_number
        FROM unique_sale_orders AS o
        INNER JOIN first_payments AS p
            ON p.order_number = o.order_number
    )
    SELECT COUNT(*)
      INTO v_missing_status_orders
      FROM paid_unique_sale_orders AS o
     WHERE NOT EXISTS (
         SELECT 1
         FROM staging.shop_order_status_history AS h
         CROSS JOIN params AS prm
         WHERE h.run_id = ANY (prm.status_run_ids)
           AND h.order_number = o.order_number
     );

    IF v_missing_status_orders > 0 THEN
        RAISE EXCEPTION
            'GB-15: % unikatowych opłaconych zamówień sale nie ma historii statusów w status_run_ids=%. Uzupełnij zakres historii; nie uruchamiaj KPI bez pełnej kontroli statusu.',
            v_missing_status_orders,
            v_status_run_ids;
    END IF;
END
$gb15_input_guard$;

-- Jawna lista sprzecznych sekwencji: zdarzenie cancelled wystąpiło przed
-- pierwszą płatnością albo w tej samej chwili (kolejności nie da się ustalić).
-- Takie zamówienie nie trafia do sprzedaży, ale zostaje pokazane recenzentowi.
CREATE TEMP TABLE gb15_status_exception_result
ON COMMIT PRESERVE ROWS
AS
WITH params AS (
    SELECT * FROM pg_temp.gb15_params
),
selected_orders AS (
    SELECT
        o.run_id,
        o.order_number,
        o.order_type
    FROM staging.shop_orders AS o
    CROSS JOIN params AS prm
    WHERE o.run_id = ANY (prm.run_ids)
      AND o.order_number IS NOT NULL
),
unique_sale_orders AS (
    SELECT order_number, MIN(run_id) AS run_id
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
first_cancellations AS (
    SELECT
        h.order_number,
        MIN(h.changed_at::timestamptz) AS first_cancelled_at
    FROM staging.shop_order_status_history AS h
    CROSS JOIN params AS prm
    WHERE h.run_id = ANY (prm.status_run_ids)
      AND LOWER(BTRIM(h.status_code)) = 'cancelled'
    GROUP BY h.order_number
)
SELECT
    o.order_number,
    c.first_cancelled_at,
    p.first_confirmed_at,
    CASE
        WHEN c.first_cancelled_at < p.first_confirmed_at
            THEN 'CANCELLED_BEFORE_FIRST_PAYMENT'
        ELSE 'CANCELLED_AT_FIRST_PAYMENT_TIMESTAMP'
    END AS exception_code
FROM unique_sale_orders AS o
INNER JOIN first_payments AS p
    ON p.order_number = o.order_number
INNER JOIN first_cancellations AS c
    ON c.order_number = o.order_number
WHERE c.first_cancelled_at <= p.first_confirmed_at;

\echo 'GB-15: liczba przypadków anulowanie przed/w chwili pierwszej płatności (oczekiwane 0 dla danych referencyjnych)'
SELECT COUNT(*) AS status_exceptions_count
FROM pg_temp.gb15_status_exception_result;

CREATE TEMP TABLE gb15_sales_line_result
ON COMMIT PRESERVE ROWS
AS
WITH params AS (
    SELECT * FROM pg_temp.gb15_params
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
    WHERE NOT EXISTS (
        SELECT 1
        FROM pg_temp.gb15_status_exception_result AS e
        WHERE e.order_number = o.order_number
    )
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

-- Pusty wynik nie może zostać zinterpretowany jako udane uzgodnienie 0,00 PLN.
DO $gb15_result_guard$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_temp.gb15_sales_line_result) THEN
        RAISE EXCEPTION
            'GB-15: wynik sprzedaży jest pusty. Sprawdź run_ids, status_run_ids i dane wejściowe.';
    END IF;
END
$gb15_result_guard$;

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

\echo 'GB-15: sprzeczne sekwencje statusu/płatności (wykluczone z netto; wymagają wyjaśnienia)'
SELECT
    order_number,
    first_cancelled_at,
    first_confirmed_at,
    exception_code
FROM pg_temp.gb15_status_exception_result
ORDER BY order_number;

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

-- Temp tables znikają po zamknięciu sesji psql.
