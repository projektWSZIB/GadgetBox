-- Etap 7, test 5: zamówienie z dwiema pozycjami tego samego SKU, dwiema paczkami i częściowym zwrotem (karta GB-09).
-- Liczby są z przykładu w etapie 4 („Dwie pozycje tego samego SKU”). Korzysta z SKU, magazynów i przewoźników z danych demo.
-- Wiersze mart powstają z core tak, jak policzy je transformacja. Dane syntetyczne, wszystko w transakcji z ROLLBACK.
\set ON_ERROR_STOP on
BEGIN;

CREATE FUNCTION pg_temp.expect(p_ok boolean, p_label text) RETURNS text
LANGUAGE plpgsql AS $$
BEGIN
    IF p_ok IS NOT TRUE THEN
        RAISE EXCEPTION 'BŁĄD %', p_label;
    END IF;
    RETURN 'OK   ' || p_label;
END $$;

\echo '--- Zamówienie SKL-000125 w core'
INSERT INTO core.sales_order (order_id, channel_id, order_number, order_type, is_guest, ordered_at, paid_at,
                              current_status, basket_discount_pln, run_id)
SELECT 998001, channel_id, 'SKL-000125', 'sale', TRUE, '2026-10-21 13:40+02', '2026-10-21 14:00+02', 'delivered', 14.00, 0
FROM core.channel WHERE channel_code = 'SHOP';
INSERT INTO core.sales_payment (order_id, source_payment_id, confirmed_at, amount_pln, run_id)
VALUES (998001, 'PAY-9005', '2026-10-21 14:00+02', 154.98, 0);   -- 126,00 zł netto + 23% VAT
INSERT INTO core.sales_order_status (order_id, status_code, changed_at, run_id)
VALUES (998001, 'placed', '2026-10-21 13:40+02', 0), (998001, 'paid', '2026-10-21 14:00+02', 0),
       (998001, 'shipped', '2026-10-21 16:00+02', 0), (998001, 'delivered', '2026-10-23 12:00+02', 0);

-- Obie pozycje to SKU A (201) z tym samym kodem oferty. Różni je tylko line_no, a w core order_line_id.
WITH src (order_line_id, line_no, quantity, unit_price, product_discount) AS (
    VALUES (90051, 1, 2, 50.00, 0.00), (90052, 2, 1, 50.00, 10.00)
), a AS (
    SELECT core.allocate_amount(14.00, array_agg(quantity * unit_price - product_discount ORDER BY line_no)) AS basket FROM src
)
INSERT INTO core.sales_order_line (order_line_id, order_id, line_no, sku_id, source_sku_code, quantity, unit_price_net_pln,
                                   product_discount_pln, basket_discount_alloc_pln, line_net_pln, unit_cost_pln,
                                   cost_status, commission_pln, run_id)
SELECT s.order_line_id, 998001, s.line_no, 201, 'OF-A', s.quantity, s.unit_price, s.product_discount, a.basket[s.line_no],
       s.quantity * s.unit_price - s.product_discount - a.basket[s.line_no], c.unit_cost_pln, c.cost_status, 0.00, 0
FROM src AS s, a, core.sku_cost_on(201, date '2026-10-21') AS c;

INSERT INTO core.shipment (shipment_id, source_shipment_id, order_id, warehouse_id, carrier_id, delivery_method, split_reason,
                           shipped_at, delivered_at, promised_delivery_on, region, shipment_cost_pln)
VALUES (998201, 'P3', 998001, 901, 1701, 'courier', NULL,
        '2026-10-21 16:00+02', '2026-10-22 10:00+02', date '2026-10-23', '12', 12.00),
       (998202, 'P4', 998001, 902, 1702, 'parcel_locker', 'stock_split',
        '2026-10-22 09:00+02', '2026-10-23 12:00+02', date '2026-10-23', '12', 9.00);
INSERT INTO core.shipment_line (shipment_id, order_line_id, quantity)
VALUES (998201, 90051, 1), (998202, 90051, 1), (998202, 90052, 1);

-- Zwrot jednej z dwóch sztuk pozycji 1.
INSERT INTO core.rma_case (rma_case_id, channel_id, source_case_id, order_id, case_type, source_type_code, reported_at)
SELECT 998301, channel_id, '3005', 998001, 'withdrawal', 'ODSTAPIENIE', '2026-10-26 09:00+01'
FROM core.channel WHERE channel_code = 'SHOP';
INSERT INTO core.rma_line (rma_line_id, rma_case_id, line_no, order_line_id, quantity, resolution_code, fulfilment_method,
                           reported_on, verified_on, decided_on, returned_to_sale_on)
VALUES (998311, 998301, 1, 90051, 1, 'refund', 'bank_transfer', date '2026-10-26', date '2026-10-28', date '2026-10-29',
        date '2026-10-28');
INSERT INTO core.sales_correction (correction_id, order_line_id, rma_line_id, approved_on, quantity, net_amount_pln,
                                   cost_amount_pln, returned_to_stock)
SELECT 998401, l.order_line_id, r.rma_line_id, r.decided_on, r.quantity,
       -round(l.line_net_pln / l.quantity * r.quantity, 2), -l.unit_cost_pln * r.quantity, TRUE
FROM core.rma_line AS r JOIN core.sales_order_line AS l USING (order_line_id) WHERE r.rma_line_id = 998311;

\echo '--- Mart policzony z core'
-- Koszt paczki dzielimy według wartości sztuk, które w niej jadą (FR-29), osobno dla każdej paczki.
WITH part AS (
    SELECT s.shipment_id, s.shipment_cost_pln, sl.order_line_id, l.line_net_pln / l.quantity * sl.quantity AS part_value,
           row_number() OVER (PARTITION BY s.shipment_id ORDER BY l.line_no) AS i
    FROM core.shipment AS s JOIN core.shipment_line AS sl USING (shipment_id)
    JOIN core.sales_order_line AS l USING (order_line_id)
    WHERE s.order_id = 998001
), alloc AS (
    SELECT shipment_id, core.allocate_amount(shipment_cost_pln, array_agg(part_value ORDER BY i)) AS cost
    FROM part GROUP BY shipment_id, shipment_cost_pln
), line_cost AS (
    SELECT p.order_line_id, sum(a.cost[p.i]) AS cost FROM part AS p JOIN alloc AS a USING (shipment_id) GROUP BY p.order_line_id
)
INSERT INTO mart.fact_sales_line (order_line_id, order_id, order_number, sale_date_key, order_date_key, product_key,
                                  customer_key, channel_key, campaign_key, promotion_key, is_first_order, quantity,
                                  gross_value_pln, product_discount_pln, basket_discount_pln, line_net_pln,
                                  unit_cost_pln, cogs_pln, cost_status, commission_pln, shipment_cost_pln, run_id)
SELECT l.order_line_id, o.order_id, o.order_number, core.date_key(core.warsaw_date(o.paid_at)),
       core.date_key(core.warsaw_date(o.ordered_at)), 1102, -1, 101, -1, -1, FALSE, l.quantity,
       l.quantity * l.unit_price_net_pln, l.product_discount_pln, l.basket_discount_alloc_pln, l.line_net_pln,
       l.unit_cost_pln, l.quantity * l.unit_cost_pln, l.cost_status, l.commission_pln, c.cost, 0
-- LEFT JOIN: pozycja bez paczki zostaje w fakcie z pustym kosztem paczek (etap 4, OB-03 z testu GB-09).
FROM core.sales_order AS o JOIN core.sales_order_line AS l USING (order_id) LEFT JOIN line_cost AS c USING (order_line_id)
WHERE o.order_id = 998001;
INSERT INTO mart.fact_order (order_id, order_number, order_type, order_date_key, sale_date_key, channel_key, customer_key,
                             campaign_key, session_id, is_paid, is_cancelled_before_payment, unassigned_commission_pln, run_id)
VALUES (998001, 'SKL-000125', 'sale', 20261021, 20261021, 101, -1, -1, NULL, TRUE, FALSE, 0.00, 0);
-- Paczki w fakcie (J-28). Płatność w środę o 14:00, więc paczka powinna wyjść tego samego dnia: P3 wyszła na czas,
-- P4 dzień później. Obie doręczone najpóźniej w obiecanym dniu, każda po 1 dniu roboczym w drodze.
INSERT INTO mart.fact_shipment (shipment_id, order_id, channel_key, warehouse_key, carrier_key, order_date_key,
                                ship_date_key, delivery_date_key, promised_date_key, region, delivery_method,
                                shipped_by_cutoff, is_on_time, working_days_to_delivery, shipment_cost_pln, units)
VALUES (998201, 998001, 101, 901, 1701, 20261021, 20261021, 20261022, 20261023, '12', 'courier', TRUE, TRUE, 1, 12.00, 1),
       (998202, 998001, 101, 902, 1702, 20261021, 20261022, 20261023, 20261023, '12', 'parcel_locker', FALSE, TRUE, 1,
        9.00, 2);
INSERT INTO mart.fact_sales_correction (correction_id, order_line_id, approval_date_key, sale_date_key, product_key,
                                        customer_key, channel_key, quantity, net_amount_pln, cogs_reversal_pln, returned_to_stock)
SELECT c.correction_id, c.order_line_id, core.date_key(c.approved_on), f.sale_date_key, f.product_key, f.customer_key,
       f.channel_key, c.quantity, c.net_amount_pln, c.cost_amount_pln, c.returned_to_stock
FROM core.sales_correction AS c JOIN mart.fact_sales_line AS f USING (order_line_id) WHERE c.correction_id = 998401;
-- Pozycja sprawy w fakcie RMA (J-24): zgłoszenie 26.10, 5 dni po sprzedaży 21.10, sztuka policzona raz.
INSERT INTO mart.fact_rma_line (rma_line_id, rma_case_id, case_type, order_line_id, report_date_key, verify_date_key,
                                sale_date_key, product_key, customer_key, channel_key, reported_reason_key,
                                verified_reason_key, resolution_code, fulfilment_method, serial_number, quantity,
                                counted_quantity, original_net_value_pln, days_since_sale)
SELECT r.rma_line_id, r.rma_case_id, 'withdrawal', r.order_line_id, core.date_key(r.reported_on),
       core.date_key(r.verified_on), f.sale_date_key, f.product_key, f.customer_key, f.channel_key, -1, -1,
       r.resolution_code, r.fulfilment_method, NULL, r.quantity, least(r.quantity, f.quantity),
       f.line_net_pln * r.quantity / f.quantity, 5
FROM core.rma_line AS r JOIN mart.fact_sales_line AS f USING (order_line_id) WHERE r.rma_line_id = 998311;

\echo '--- Klucze i kwoty pozycji'
SELECT pg_temp.expect(count(*) = 2 AND count(DISTINCT sku_id) = 1 AND count(DISTINCT source_sku_code) = 1
                      AND count(DISTINCT order_line_id) = 2,
                      'dwie pozycje z tym samym SKU mają różne klucze pozycji')
FROM core.sales_order_line WHERE order_id = 998001;
SELECT pg_temp.expect(array_agg(basket_discount_alloc_pln ORDER BY line_no) = ARRAY[10.00, 4.00]
                      AND array_agg(line_net_pln ORDER BY line_no) = ARRAY[90.00, 36.00],
                      'rabat koszykowy 14 zł: 10 i 4 zł, pozycje po 90,00 i 36,00 zł')
FROM core.sales_order_line WHERE order_id = 998001;

\echo '--- Sprzedaż się nie podwaja'
SELECT pg_temp.expect(sum(line_net_pln) = 126.00 AND count(DISTINCT order_id) = 1 AND sum(quantity) = 3
                      AND sum(cogs_pln) = 96.00 AND sum(line_net_pln) - sum(cogs_pln) = 30.00,
                      'sprzedaż 126,00 zł, 1 zamówienie, 3 szt., koszt 96,00 zł, marża 30,00 zł')
FROM mart.fact_sales_line WHERE order_id = 998001;
SELECT pg_temp.expect(array_agg(shipment_cost_pln ORDER BY order_line_id) = ARRAY[17.00, 4.00],
                      'koszt paczek na pozycjach: 12 + 5 = 17,00 zł i 4,00 zł')
FROM mart.fact_sales_line WHERE order_id = 998001;
SELECT pg_temp.expect(sum(sl.quantity) = 3 AND count(*) = 3, 'w dwóch paczkach są 3 sztuki, tyle ile w pozycjach')
FROM core.shipment AS s JOIN core.shipment_line AS sl USING (shipment_id) WHERE s.order_id = 998001;
SELECT pg_temp.expect(sum(l.line_net_pln) = 216.00, 'kontrprzykład: złączenie pozycji z paczkami dałoby 216,00 zł')
FROM core.sales_order_line AS l JOIN core.shipment_line AS sl USING (order_line_id) WHERE l.order_id = 998001;
SELECT pg_temp.expect(sum(l.line_net_pln) = 504.00, 'kontrprzykład: złączenie pozycji ze statusami dałoby 504,00 zł')
FROM core.sales_order_line AS l JOIN core.sales_order_status AS s USING (order_id) WHERE l.order_id = 998001;

\echo '--- Częściowy zwrot'
SELECT pg_temp.expect(count(*) = 1 AND min(order_line_id) = 90051 AND sum(net_amount_pln) = -45.00
                      AND sum(cogs_reversal_pln) = -32.00, 'korekta tylko w pozycji 1: -45,00 zł i -32,00 zł kosztu')
FROM mart.fact_sales_correction WHERE order_line_id IN (90051, 90052);
SELECT pg_temp.expect(s.net + k.net = 81.00 AND s.cogs + k.cogs = 64.00, 'po korekcie sprzedaż 81,00 zł, koszt 64,00 zł, marża 17,00 zł')
FROM (SELECT sum(line_net_pln) AS net, sum(cogs_pln) AS cogs FROM mart.fact_sales_line WHERE order_id = 998001) AS s,
     (SELECT sum(net_amount_pln) AS net, sum(cogs_reversal_pln) AS cogs
      FROM mart.fact_sales_correction WHERE order_line_id IN (90051, 90052)) AS k;
SELECT pg_temp.expect(sum(c.net_amount_pln) = -90.00, 'kontrprzykład: korekta łączona po SKU policzyłaby się dwa razy')
FROM core.sales_correction AS c
JOIN core.sales_order_line AS z ON z.order_line_id = c.order_line_id
JOIN core.sales_order_line AS l ON l.order_id = z.order_id AND l.sku_id = z.sku_id
WHERE c.correction_id = 998401;

SELECT pg_temp.expect(sum(violations) = 0, 'kontrole jakości z tym zamówieniem: 0 naruszeń')
FROM core.quality_check();

\echo 'Test e7_05 zakończony: wszystkie sprawdzenia OK'
ROLLBACK;
