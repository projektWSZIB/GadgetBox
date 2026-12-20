-- Etap 7, test 6: poprawki po teście GB-09 z 15.12.2026 (migracja 009).
--   B-16   paczka, sprawa RMA i korekta tylko z pozycją swojego zamówienia (DEF-01, TC-GB09-45)
--   FR-08  korekta w dniu decyzji, nie weryfikacji; weryfikacja w październiku, decyzja w listopadzie (DEF-03, TC-GB09-47)
--   EAN    cyfra kontrolna (OB-01, TC-GB09-50)
--   K-06   status bieżący przy dwóch zmianach w tej samej chwili (OB-05, TC-GB09-49)
-- Wyzwalacze B-16 i FR-08 działają przy COMMIT (migracja 010), dlatego expect_error wymusza je przez SET CONSTRAINTS.
-- Dane syntetyczne, wszystko w transakcji zakończonej ROLLBACK.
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

CREATE FUNCTION pg_temp.expect_error(p_sql text, p_state text, p_label text) RETURNS text
LANGUAGE plpgsql AS $$
BEGIN
    BEGIN
        EXECUTE p_sql;
        SET CONSTRAINTS ALL IMMEDIATE;
    EXCEPTION WHEN OTHERS THEN
        IF SQLSTATE = p_state THEN
            RETURN 'OK   ' || p_label;
        END IF;
        RAISE EXCEPTION 'BŁĄD % : oczekiwano SQLSTATE %, jest % (%)', p_label, p_state, SQLSTATE, SQLERRM;
    END;
    RAISE EXCEPTION 'BŁĄD % : polecenie przeszło, a miało zostać odrzucone', p_label;
END $$;

-- Dwa zamówienia: Z1 i Z2, każde z jedną pozycją SKU B (2 szt. po 100 zł). Z1 ma paczkę i sprawę RMA.
INSERT INTO core.sales_order (order_id, channel_id, order_number, order_type, is_guest, ordered_at, paid_at,
                              current_status, run_id)
SELECT o.order_id, c.channel_id, o.order_number, 'sale', TRUE, '2026-10-27 10:00+01', '2026-10-27 10:05+01', 'paid', 0
FROM core.channel AS c,
     (VALUES (996001, 'T6-Z1'), (996002, 'T6-Z2')) AS o(order_id, order_number)
WHERE c.channel_code = 'SHOP';
INSERT INTO core.sales_order_line (order_line_id, order_id, line_no, sku_id, source_sku_code, quantity, unit_price_net_pln,
                                   line_net_pln, unit_cost_pln, cost_status, run_id)
VALUES (9960011, 996001, 1, 202, 'OF-B', 2, 100.00, 200.00, 60.00, 'pełny', 0),
       (9960021, 996002, 1, 202, 'OF-B', 2, 100.00, 200.00, 60.00, 'pełny', 0);
INSERT INTO core.shipment (shipment_id, source_shipment_id, order_id, warehouse_id, carrier_id, delivery_method, shipped_at)
VALUES (996101, 'T6-P1', 996001, 901, 1701, 'courier', '2026-10-27 15:00+01');
INSERT INTO core.rma_case (rma_case_id, channel_id, source_case_id, order_id, case_type, source_type_code, reported_at)
SELECT 996201, channel_id, 'T6-R1', 996001, 'withdrawal', 'ODSTAPIENIE', '2026-10-27 18:00+01'
FROM core.channel WHERE channel_code = 'SHOP';

\echo '--- B-16: pozycja innego zamówienia (DEF-01)'
INSERT INTO core.shipment_line (shipment_id, order_line_id, quantity) VALUES (996101, 9960011, 1);
SELECT pg_temp.expect(TRUE, 'paczka Z1 z pozycją Z1 przyjęta');
SELECT pg_temp.expect_error(
    $$INSERT INTO core.shipment_line (shipment_id, order_line_id, quantity) VALUES (996101, 9960021, 1)$$,
    '23514', 'paczka Z1 z pozycją Z2 odrzucona, choć ilość mieści się w limicie');
SELECT pg_temp.expect_error(
    $$INSERT INTO core.rma_line (rma_case_id, line_no, order_line_id, quantity, fulfilment_method, reported_on)
      VALUES (996201, 1, 9960021, 1, 'bank_transfer', date '2026-10-27')$$,
    '23514', 'sprawa RMA Z1 z pozycją Z2 odrzucona');
SELECT pg_temp.expect_error(
    $$UPDATE core.shipment SET order_id = 996002 WHERE shipment_id = 996101$$,
    '23514', 'przepięcie paczki na Z2 odrzucone, bo zawiera pozycję Z1');

\echo '--- FR-08: weryfikacja 28.10, decyzja 2.11, korekta w listopadzie (DEF-03)'
INSERT INTO core.rma_line (rma_line_id, rma_case_id, line_no, order_line_id, quantity, resolution_code, fulfilment_method,
                           reported_on, verified_on, decided_on, returned_to_sale_on)
VALUES (996211, 996201, 1, 9960011, 1, 'refund', 'bank_transfer',
        date '2026-10-27', date '2026-10-28', date '2026-11-02', date '2026-10-28');
SELECT pg_temp.expect_error(
    $$UPDATE core.rma_case SET order_id = 996002 WHERE rma_case_id = 996201$$,
    '23514', 'przepięcie sprawy na Z2 odrzucone, bo zawiera pozycję Z1');
SELECT pg_temp.expect_error(
    $$INSERT INTO core.sales_correction (order_line_id, rma_line_id, approved_on, quantity, net_amount_pln,
                                         cost_amount_pln, returned_to_stock)
      VALUES (9960011, 996211, date '2026-10-28', 1, -100.00, -60.00, TRUE)$$,
    '23514', 'korekta z dniem weryfikacji (28.10) odrzucona');
SELECT pg_temp.expect_error(
    $$INSERT INTO core.sales_correction (order_line_id, rma_line_id, approved_on, quantity, net_amount_pln,
                                         cost_amount_pln, returned_to_stock)
      VALUES (9960021, 996211, date '2026-11-02', 1, -100.00, -60.00, TRUE)$$,
    '23514', 'korekta z pozycją Z2 do sprawy o pozycji Z1 odrzucona');

INSERT INTO core.sales_correction (correction_id, order_line_id, rma_line_id, approved_on, quantity, net_amount_pln,
                                   cost_amount_pln, returned_to_stock)
SELECT 996301, r.order_line_id, r.rma_line_id, r.decided_on, r.quantity,
       -round(l.line_net_pln / l.quantity * r.quantity, 2), -l.unit_cost_pln * r.quantity, TRUE
FROM core.rma_line AS r JOIN core.sales_order_line AS l USING (order_line_id)
WHERE r.rma_line_id = 996211;
SELECT pg_temp.expect(count(*) = 1
                      AND bool_and(core.date_key(c.approved_on) = 20261102
                                   AND core.date_key(core.warsaw_date(o.paid_at)) = 20261027
                                   AND c.net_amount_pln = -100.00),
                      'sprzedaż zostaje w październiku, korekta -100 zł trafia do listopada (dzień decyzji)')
FROM core.sales_correction AS c
JOIN core.sales_order_line AS l USING (order_line_id)
JOIN core.sales_order AS o USING (order_id)
WHERE c.correction_id = 996301;

INSERT INTO core.rma_line (rma_line_id, rma_case_id, line_no, order_line_id, quantity, resolution_code, fulfilment_method,
                           reported_on, verified_on)
VALUES (996212, 996201, 2, 9960011, 1, 'refund', 'bank_transfer', date '2026-10-27', date '2026-10-28');
SELECT pg_temp.expect_error(
    $$INSERT INTO core.sales_correction (order_line_id, rma_line_id, approved_on, quantity, net_amount_pln,
                                         cost_amount_pln, returned_to_stock)
      VALUES (9960011, 996212, date '2026-10-28', 1, -100.00, NULL, FALSE)$$,
    '23514', 'sprawa bez decyzji nie daje korekty');
SELECT pg_temp.expect_error(
    $$UPDATE core.rma_line SET decided_on = date '2026-10-26' WHERE rma_line_id = 996212$$,
    '23514', 'decyzja przed zgłoszeniem odrzucona');
SELECT pg_temp.expect_error(
    $$UPDATE core.rma_line SET resolution_code = NULL, decided_on = date '2026-11-02' WHERE rma_line_id = 996212$$,
    '23514', 'decyzja bez rozstrzygnięcia odrzucona');
SELECT pg_temp.expect(count(*) FILTER (WHERE rule_code IN ('B-16', 'J-11')) = 2 AND sum(violations) = 0,
                      'kontrole B-16 i J-11 po wszystkich próbach: 0 naruszeń')
FROM core.quality_check() WHERE rule_code IN ('B-16', 'J-11');

\echo '--- EAN z cyfrą kontrolną (OB-01)'
SELECT pg_temp.expect(core.ean13_is_valid('5901234123457') AND core.ean13_is_valid('4006381333931'),
                      'poprawne EAN-13 rozpoznane');
SELECT pg_temp.expect(NOT core.ean13_is_valid('5901234123458') AND NOT core.ean13_is_valid('590123412345')
                      AND NOT core.ean13_is_valid('59012341234A7') AND NOT core.ean13_is_valid(NULL),
                      'zła cyfra kontrolna, 12 cyfr, litera i brak wartości odrzucone');
INSERT INTO core.sku_alias (source_system, alias_type, alias_code, sku_id) VALUES ('erp', 'ean', '5901234123457', 201);
SELECT pg_temp.expect(TRUE, 'alias EAN z poprawną cyfrą kontrolną przyjęty');
SELECT pg_temp.expect_error(
    $$INSERT INTO core.sku_alias (source_system, alias_type, alias_code, sku_id) VALUES ('erp', 'ean', '5901234123458', 202)$$,
    '23514', 'alias EAN z błędną cyfrą kontrolną odrzucony');

\echo '--- Status bieżący przy remisie czasu (OB-05)'
INSERT INTO core.sales_order_status (order_id, status_code, changed_at, run_id)
VALUES (996001, 'placed', '2026-10-27 10:00+01', 0),
       (996001, 'shipped', '2026-10-27 10:05+01', 0),
       (996001, 'paid', '2026-10-27 10:05+01', 0),
       (996002, 'placed', '2026-10-27 10:00+01', 0),
       (996002, 'paid', '2026-10-27 10:05+01', 0),
       (996002, 'cancelled', '2026-10-27 10:05+01', 0);
SELECT pg_temp.expect(core.current_order_status(996001) = 'shipped',
                      'paid i shipped o 10:05: bieżący shipped (dalej w cyklu życia)');
SELECT pg_temp.expect(core.current_order_status(996002) = 'cancelled',
                      'paid i cancelled o 10:05: bieżący cancelled (anulowanie kończy cykl)');
SELECT pg_temp.expect(core.current_order_status(9001) = 'delivered' AND core.current_order_status(9002) = 'cancelled',
                      'dane demo: SKL-000123 doręczone, SKL-000124 anulowane');

\echo 'Test e7_06 zakończony: wszystkie sprawdzenia OK'
ROLLBACK;
