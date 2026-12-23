-- GB-15: SQL demonstracyjny na staging (gb_transform), nie docelowy mart.
-- Parametr psql: -v run_id=<run_id shop z GB-14>.
-- Próbka ma wyłącznie jednoznaczne, poprawne pozycje i 0 rabatu koszykowego.
WITH paid AS (
    SELECT order_number, min(confirmed_at::timestamptz) AS first_paid
    FROM staging.shop_payments
    WHERE run_id = :run_id
    GROUP BY order_number
), lines AS (
    SELECT order_number,
        sum(quantity::integer * unit_price_net_pln::numeric
            - product_discount_pln::numeric) AS net_before_basket
    FROM staging.shop_order_lines
    WHERE run_id = :run_id
    GROUP BY order_number
)
SELECT count(DISTINCT o.order_number) AS zamowienia,
    sum(l.net_before_basket - o.basket_discount_pln::numeric) AS sprzedaz_netto_pln
FROM staging.shop_orders AS o
INNER JOIN paid AS p ON o.order_number = p.order_number
INNER JOIN lines AS l ON o.order_number = l.order_number
WHERE
    o.run_id = :run_id
    AND o.order_type = 'sale'
    AND o.order_number IN ('GB14-TEST-001', 'GB14-TEST-002')
    AND (p.first_paid AT TIME ZONE 'Europe/Warsaw')::date = DATE '2026-10-15';
