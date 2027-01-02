-- GB-09: retest DEF-RT09 (J-39) oraz DEF-RT10 (J-40), migracja 012.
-- Wszystkie przypadki na danych syntetycznych; każdy jest odwracany w podtransakcji.
\set ON_ERROR_STOP on
BEGIN;

-- Odtwarzamy pozycję RMA zgodnie z kontraktem: w core fizyczna pozycja,
-- w mart pozycja pierwotna (K-07). Nie tworzymy korekty sprzedaży dla naprawy/wymiany.
CREATE FUNCTION pg_temp.add_rma(p_case bigint, p_line bigint, p_unit bigint, p_counted integer,
                                p_day date, p_resolution varchar DEFAULT 'repair') RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    v_rma_line bigint := p_case * 10 + 1;
    v_method varchar := CASE p_resolution WHEN 'replacement' THEN 'exchange_order' ELSE 'repair' END;
BEGIN
    INSERT INTO core.rma_case (rma_case_id, channel_id, source_case_id, order_id, case_type, source_type_code, reported_at)
    SELECT p_case, o.channel_id, 'T11-' || p_case, o.order_id, 'complaint', 'REKLAMACJA',
           p_day::timestamptz + interval '10 hours'
    FROM core.sales_order_line AS l JOIN core.sales_order AS o USING (order_id)
    WHERE l.order_line_id = p_line;

    INSERT INTO core.rma_line (rma_line_id, rma_case_id, line_no, order_line_id, unit_id, quantity,
                               resolution_code, fulfilment_method, reported_reason_id, verified_reason_id,
                               reported_on, verified_on, decided_on)
    VALUES (v_rma_line, p_case, 1, p_line, p_unit, 1, p_resolution, v_method, 1901, 1901, p_day, p_day, p_day);

    INSERT INTO mart.fact_rma_line (rma_line_id, rma_case_id, case_type, order_line_id, report_date_key,
                                    verify_date_key, sale_date_key, product_key, customer_key, channel_key,
                                    reported_reason_key, verified_reason_key, resolution_code, fulfilment_method,
                                    serial_number, quantity, counted_quantity, original_net_value_pln, days_since_sale)
    SELECT v_rma_line, p_case, 'complaint', f.order_line_id, core.date_key(p_day), core.date_key(p_day),
           f.sale_date_key, f.product_key, f.customer_key, f.channel_key, 1901, 1901, p_resolution, v_method,
           (SELECT serial_number FROM core.item_unit WHERE unit_id = p_unit), 1, p_counted,
           round(f.line_net_pln / f.quantity, 2), p_day - core.warsaw_date(o.paid_at)
    FROM core.sales_order_line AS l
    JOIN core.sales_order_line AS b ON b.order_line_id = coalesce(l.original_order_line_id, l.order_line_id)
    JOIN core.sales_order AS o ON o.order_id = b.order_id
    JOIN mart.fact_sales_line AS f ON f.order_line_id = b.order_line_id
    WHERE l.order_line_id = p_line;
END $$;

-- Tworzymy pozycję wymiany na osobnym zamówieniu, z odrębnym fizycznym egzemplarzem.
-- Pozycja pierwotna to 90011 (2 sztuki SKU-A), zamówienie wymiany nie tworzy sprzedaży.
CREATE FUNCTION pg_temp.add_exchange() RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO core.sales_order (order_id, channel_id, order_number, order_type, is_guest, customer_id,
                                  rma_case_id, ordered_at, current_status, run_id)
    SELECT 98901, channel_id, 'T11-WYMIANA', 'exchange', FALSE, customer_id,
           98101, timestamptz '2026-10-28 10:00:00+01', 'placed', run_id
    FROM core.sales_order WHERE order_id = 9001;
    INSERT INTO core.sales_order_line (order_line_id, order_id, line_no, sku_id, source_sku_code,
                                       original_order_line_id, quantity, unit_price_net_pln, line_net_pln,
                                       unit_cost_pln, cost_status, run_id)
    SELECT 989011, 98901, 1, l.sku_id, l.source_sku_code, l.order_line_id, 1, 0, 0,
           c.unit_cost_pln, coalesce(c.cost_status, 'brak'), l.run_id
    FROM core.sales_order_line AS l
    LEFT JOIN LATERAL core.sku_cost_on(l.sku_id, date '2026-10-28') AS c ON TRUE
    WHERE l.order_line_id = 90011;
    INSERT INTO mart.fact_order (order_id, order_number, order_type, order_date_key, sale_date_key, channel_key,
                                  customer_key, campaign_key, session_id, is_paid, is_cancelled_before_payment,
                                  source_commission_pln, unassigned_commission_pln, run_id)
    SELECT 98901, 'T11-WYMIANA', 'exchange', 20261028, -1, channel_key, customer_key, -1, NULL,
           FALSE, FALSE, NULL, 0, run_id
    FROM mart.fact_order WHERE order_id = 9001;
    INSERT INTO core.item_unit (unit_id, sku_id, serial_number, order_line_id)
    SELECT 98903, sku_id, 'T11-WYMIANA-1', order_line_id FROM core.sales_order_line WHERE order_line_id = 989011;
END $$;

-- Weryfikujemy pełny zestaw kontroli. Test negatywny musi wykazać dokładnie wskazaną regułę
-- i zatrzymanie publikacji przez core.assert_quality(); nie uznajemy dowolnego wyjątku za sukces.
CREATE FUNCTION pg_temp.verify_case(p_sql text, p_code text, p_expected bigint, p_label text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
    v_count bigint;
    v_other text;
BEGIN
    BEGIN
        EXECUTE p_sql;
        SET CONSTRAINTS ALL IMMEDIATE;
        IF p_code IS NOT NULL THEN
            SELECT violations INTO v_count FROM core.quality_check() WHERE rule_code = p_code;
            IF v_count IS DISTINCT FROM p_expected THEN
                RAISE EXCEPTION '%: % oczekiwano %, jest %', p_label, p_code, p_expected, v_count;
            END IF;
        END IF;
        SELECT string_agg(rule_code || '=' || violations, ', ' ORDER BY rule_code)
        INTO v_other FROM core.quality_check()
        WHERE violations <> 0 AND rule_code IS DISTINCT FROM p_code;
        IF v_other IS NOT NULL THEN
            RAISE EXCEPTION '%: nieoczekiwane naruszenia %', p_label, v_other;
        END IF;
        IF p_code IS NOT NULL THEN
            BEGIN
                PERFORM core.assert_quality();
                RAISE EXCEPTION '%: bramka przepuściła niepoprawne dane', p_label;
            EXCEPTION WHEN check_violation THEN
                IF SQLERRM NOT LIKE 'Publikacja mart zatrzymana%' || p_code || ': %' THEN
                    RAISE;
                END IF;
            END;
        ELSE
            PERFORM core.assert_quality();
        END IF;
        RAISE EXCEPTION USING ERRCODE = 'P0099', MESSAGE = 'cofnij przypadek';
    EXCEPTION WHEN SQLSTATE 'P0099' THEN
        IF SQLERRM <> 'cofnij przypadek' THEN
            RAISE;
        END IF;
    END;
    RETURN 'OK   ' || p_label;
END $$;

-- Wspólny przygotowany przypadek: dwie sztuki z tej samej fizycznej pozycji.
INSERT INTO core.item_unit (unit_id, sku_id, serial_number, order_line_id)
SELECT 98101, sku_id, 'T11-S1', order_line_id FROM core.sales_order_line WHERE order_line_id = 90011
UNION ALL
SELECT 98102, sku_id, 'T11-S2', order_line_id FROM core.sales_order_line WHERE order_line_id = 90011;

\echo '--- DEF-RT09: liczba sztuk seryjnych na pozycji'
SELECT pg_temp.verify_case(
    $$SELECT pg_temp.add_rma(98101,90011,98101,1,date '2026-10-25');
      SELECT pg_temp.add_rma(98102,90011,98102,1,date '2026-10-26')$$,
    NULL, 0, 'RT09-01: 2 różne sztuki z 2 sprzedanych, bramka przepuszcza');
SELECT pg_temp.verify_case(
    $$INSERT INTO core.item_unit (unit_id,sku_id,serial_number,order_line_id)
      SELECT 98103,sku_id,'T11-S3',order_line_id FROM core.sales_order_line WHERE order_line_id = 90011;
      SELECT pg_temp.add_rma(98101,90011,98101,1,date '2026-10-25');
      SELECT pg_temp.add_rma(98102,90011,98102,1,date '2026-10-26');
      SELECT pg_temp.add_rma(98103,90011,98103,1,date '2026-10-27')$$,
    'J-39', 1, 'RT09-02: 3 sztuki i 3 reklamacje na 2 sprzedane, publikacja zatrzymana');
SELECT pg_temp.verify_case(
    $$INSERT INTO core.item_unit (unit_id,sku_id,serial_number,order_line_id)
      SELECT 98103,sku_id,'T11-S3',order_line_id FROM core.sales_order_line WHERE order_line_id = 90011$$,
    'J-39', 1, 'RT09-03: nadmiar sztuk wykryty nawet bez RMA');
SELECT pg_temp.verify_case(
    $$SELECT pg_temp.add_rma(98101,90011,98101,1,date '2026-10-25');
      SELECT pg_temp.add_rma(98102,90011,98101,0,date '2026-10-26')$$,
    NULL, 0, 'RT09-04: wielokrotna reklamacja tej samej sztuki jest poprawna');
SELECT pg_temp.verify_case(
    $$INSERT INTO core.item_unit (unit_id,sku_id,serial_number,order_line_id) VALUES (98103,201,'T11-NIEPRZYPISANA',NULL)$$,
    NULL, 0, 'RT09-05: sztuka bez przypisanej pozycji poza RMA dozwolona');

\echo '--- DEF-RT10: zgodność fizycznej pozycji i SKU'
SELECT pg_temp.verify_case(
    $$INSERT INTO core.item_unit (unit_id,sku_id,serial_number,order_line_id)
      SELECT 98103,sku_id,'T11-INNY-SKU',order_line_id FROM core.sales_order_line WHERE order_line_id = 90012;
      SELECT pg_temp.add_rma(98101,90011,98103,1,date '2026-10-25')$$,
    'J-40', 1, 'RT10-01: RMA wskazuje sztukę innego SKU i pozycji');
SELECT pg_temp.verify_case(
    $$INSERT INTO core.item_unit (unit_id,sku_id,serial_number,order_line_id)
      SELECT 98103,sku_id,'T11-INNA-POZYCJA',order_line_id FROM core.sales_order_line WHERE order_line_id = 90031;
      SELECT pg_temp.add_rma(98101,90011,98103,1,date '2026-10-25')$$,
    'J-40', 1, 'RT10-02: RMA wskazuje to samo SKU, ale inną pozycję zamówienia');
SELECT pg_temp.verify_case(
    $$INSERT INTO core.item_unit (unit_id,sku_id,serial_number,order_line_id) VALUES (98103,201,'T11-NIEPRZYPISANA',NULL);
      SELECT pg_temp.add_rma(98101,90011,98103,1,date '2026-10-25')$$,
    'J-40', 1, 'RT10-03: RMA wskazuje sztukę bez przypisanej pozycji');
SELECT pg_temp.verify_case(
    $$INSERT INTO core.item_unit (unit_id,sku_id,serial_number,order_line_id) VALUES (98103,201,'T11-ZLE-SKU',90012)$$,
    'J-40', 1, 'RT10-04: SKU sztuki różne od SKU przypisanej pozycji, bez RMA');
SELECT pg_temp.verify_case(
    $$SELECT pg_temp.add_rma(98101,90011,98101,1,date '2026-10-25');
      UPDATE core.item_unit SET order_line_id=90031 WHERE unit_id=98101$$,
    'J-40', 1, 'RT10-05: późniejsze przeniesienie sztuki na inną pozycję wykryte');
SELECT pg_temp.verify_case(
    $$DELETE FROM core.item_unit WHERE unit_id IN (98101,98102);
      SELECT pg_temp.add_rma(98101,90011,NULL,1,date '2026-10-25')$$,
    NULL, 0, 'RT10-06: poprawna reklamacja bez numeru seryjnego');

\echo '--- K-07: niezależna fizyczna pozycja wymiany'
SELECT pg_temp.verify_case(
    $$SELECT pg_temp.add_rma(98101,90011,98101,1,date '2026-10-25','replacement');
      SELECT pg_temp.add_exchange();
      SELECT pg_temp.add_rma(98102,989011,98903,1,date '2026-10-29')$$,
    NULL, 0, 'RT10-07: poprawna reklamacja sztuki z wymiany przypisana do pierwotnej sprzedaży w mart');
SELECT pg_temp.verify_case(
    $$SELECT pg_temp.add_rma(98101,90011,98101,1,date '2026-10-25','replacement');
      SELECT pg_temp.add_rma(98102,90011,98102,1,date '2026-10-26');
      SELECT pg_temp.add_exchange();
      SELECT pg_temp.add_rma(98103,989011,98903,1,date '2026-10-29')$$,
    NULL, 0, 'RT09-06: 2 sztuki na pozycji pierwotnej i 1 odrębna sztuka wydana na wymianę');
SELECT pg_temp.verify_case(
    $$SELECT pg_temp.add_rma(98101,90011,98101,1,date '2026-10-25','replacement');
      SELECT pg_temp.add_exchange();
      SELECT pg_temp.add_rma(98102,989011,98102,1,date '2026-10-29')$$,
    'J-40', 1, 'RT10-08: pozycja wymiany nie może wskazywać sztuki przypisanej do pozycji pierwotnej');
SELECT pg_temp.verify_case(
    $$SELECT pg_temp.add_rma(98101,90011,98101,1,date '2026-10-25','replacement');
      SELECT pg_temp.add_exchange();
      INSERT INTO core.item_unit (unit_id,sku_id,serial_number,order_line_id)
      SELECT 98904,sku_id,'T11-WYMIANA-2',order_line_id FROM core.sales_order_line WHERE order_line_id = 989011$$,
    'J-39', 1, 'RT09-07: do pozycji wymiany 1 szt. przypisano 2 numery seryjne');

SELECT pg_temp.verify_case('SELECT 1', NULL, 0, 'RT-final: po wszystkich przypadkach bramka przepuszcza dane poprawne');
ROLLBACK;
