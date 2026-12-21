-- Etap 7, test 2: każda kontrola jakości z core.quality_check() wykrywa swój błąd (B-16 i J-11–J-13 z migracji 009, J-14–J-20 z 010).
-- Na danych demo wszystkie kontrole dają 0. Potem dla każdej reguły psujemy jeden rekord w punkcie zapisu,
-- sprawdzamy, że kontrola daje dokładnie 1 naruszenie, i wycofujemy zmianę. Dane są syntetyczne.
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

-- Psuje dane poleceniem p_sql, sprawdza wynik kontroli p_code i cofa zmianę (blok z wyjątkiem = punkt zapisu).
CREATE FUNCTION pg_temp.detects(p_code text, p_sql text, p_label text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
    v_found bigint;
BEGIN
    BEGIN
        EXECUTE p_sql;
        SELECT violations INTO v_found FROM core.quality_check() WHERE rule_code = p_code;
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'cofnij', DETAIL = coalesce(v_found, -1)::text;
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'cofnij' THEN
            RAISE;
        END IF;
        GET STACKED DIAGNOSTICS p_sql = PG_EXCEPTION_DETAIL;
        v_found := p_sql::bigint;
    END;
    IF v_found <> 1 THEN
        RAISE EXCEPTION 'BŁĄD % : kontrola % znalazła % naruszeń zamiast 1', p_label, p_code, v_found;
    END IF;
    RETURN 'OK   ' || p_code || ' ' || p_label;
END $$;

\echo '--- Stan wyjściowy'
SELECT pg_temp.expect(count(*) = 43 AND sum(violations) = 0, 'dane demo: 43 kontrole, 0 naruszeń')
FROM core.quality_check();

\echo '--- Reguły z katalogu błędów'
SELECT pg_temp.detects('B-03',
    $$INSERT INTO core.rma_line (rma_case_id, line_no, order_line_id, quantity, fulfilment_method, reported_on)
      VALUES (3001, 2, 90012, 1, 'bank_transfer', DATE '2026-10-25')$$,
    'drugi zwrot tej samej sztuki: zwrócono 2 z 1 sprzedanej');
SELECT pg_temp.detects('B-03',
    $$INSERT INTO core.rma_line (rma_case_id, line_no, order_line_id, quantity, resolution_code, fulfilment_method,
                                 reported_on)
      VALUES (3001, 2, 90012, 1, 'rejected', 'none', DATE '2026-10-25');
      INSERT INTO core.rma_line (rma_case_id, line_no, order_line_id, quantity, fulfilment_method, reported_on)
      VALUES (3001, 3, 90012, 1, 'bank_transfer', DATE '2026-10-26')$$,
    'zwrot odrzucony się nie liczy, ale kolejny zwrot w toku już tak (2 z 1)');
SELECT pg_temp.detects('B-04',
    $$ALTER TABLE core.shipment_line DISABLE TRIGGER shipment_line_quantity_b04;
      INSERT INTO core.shipment_line (shipment_id, order_line_id, quantity) VALUES (1802, 90011, 1)$$,
    'dane sprzed wyzwalacza: 3 szt. w paczkach przy 2 w pozycji');
SELECT pg_temp.detects('B-07',
    $$INSERT INTO core.sales_order (order_id, channel_id, order_number, order_type, is_guest, rma_case_id, ordered_at,
                                    current_status, run_id)
      SELECT 99701, channel_id, 'T7-WYM-1', 'exchange', true, 3001, '2026-10-25 10:00+02', 'placed', 0
      FROM core.channel WHERE channel_code = 'SHOP';
      INSERT INTO core.sales_order_line (order_id, line_no, sku_id, source_sku_code, quantity, unit_price_net_pln,
                                         line_net_pln, unit_cost_pln, cost_status, run_id)
      VALUES (99701, 1, 202, 'OF-B', 1, 0.00, 0.00, 60.00, 'pełny', 0)$$,
    'pozycja wymiany bez pozycji pierwotnej');
SELECT pg_temp.detects('B-08',
    $$UPDATE core.shipment SET shipped_at = '2026-10-14 20:00+02' WHERE source_shipment_id = 'P1'$$,
    'paczka nadana przed złożeniem zamówienia');
SELECT pg_temp.detects('B-16',
    $$ALTER TABLE core.rma_case DISABLE TRIGGER rma_case_order_change_b16;
      UPDATE core.rma_case SET order_id = 9002 WHERE rma_case_id = 3001$$,
    'dane sprzed wyzwalacza: sprawa zamówienia SKL-000124 z pozycją zamówienia SKL-000123');

\echo '--- Spójność core'
SELECT pg_temp.detects('J-01',
    $$UPDATE core.sales_order SET paid_at = '2026-10-15 01:00+02' WHERE order_id = 9001$$,
    'paid_at późniejsze niż pierwsza płatność');
SELECT pg_temp.detects('J-02',
    $$UPDATE core.sales_order SET basket_discount_pln = 25.00 WHERE order_id = 9001$$,
    'rabat koszykowy 25 zł, a na pozycjach 20 zł');
SELECT pg_temp.detects('J-03',
    $$UPDATE core.sales_order SET source_commission_pln = 10.01 WHERE order_id = 9003$$,
    'prowizja ze źródła 10,01 zł, a na pozycjach 10,00 zł');
SELECT pg_temp.detects('J-04',
    $$UPDATE core.sales_order_line SET unit_cost_pln = 32.00 WHERE order_line_id = 90011$$,
    'koszt z wersji 15.10 przy zamówieniu z 14.10');

\echo '--- Spójność core i mart'
SELECT pg_temp.detects('J-05',
    $$UPDATE mart.fact_order SET sale_date_key = 20261014 WHERE order_id = 9001$$,
    'dzień sprzedaży = dzień złożenia zamiast dnia płatności');
SELECT pg_temp.detects('J-06',
    $$UPDATE mart.fact_sales_line SET product_key = 1102 WHERE order_line_id = 90011$$,
    'wersja produktu z 15.10 przy zamówieniu z 14.10');
SELECT pg_temp.detects('J-06',
    $$UPDATE mart.fact_sales_line SET customer_key = 5011 WHERE order_line_id = 90031$$,
    'segment B2C przy zamówieniu z 5.11, gdy klient jest już B2B');
SELECT pg_temp.detects('J-07',
    $$UPDATE mart.fact_order SET campaign_key = 801, session_id = 7002 WHERE order_id = 9002$$,
    'kampania przypisana z sesji bez zgody');
SELECT pg_temp.detects('J-08',
    $$DELETE FROM mart.fact_sales_line WHERE order_line_id = 90032$$,
    'pozycja opłacona zgubiona w mart');
SELECT pg_temp.detects('J-09',
    $$DELETE FROM mart.fact_order WHERE order_id = 9002$$,
    'zamówienie nieopłacone zgubione w fact_order');
SELECT pg_temp.detects('J-10',
    $$UPDATE mart.fact_sales_line SET shipment_cost_pln = 11.00 WHERE order_line_id = 90011$$,
    'koszt paczek na pozycjach 21 zł, a paczki kosztowały 22 zł');
SELECT pg_temp.detects('J-11',
    $$UPDATE core.rma_line SET decided_on = DATE '2026-10-25' WHERE rma_line_id = 30011$$,
    'decyzja przesunięta na 25.10, a korekta została z 24.10');
SELECT pg_temp.detects('J-12',
    $$INSERT INTO mart.fact_stock_daily (date_key, warehouse_key, product_key, qty_physical, qty_reserved, qty_available,
                                         qty_damaged, unit_cost_pln, stock_value_pln, is_available)
      VALUES (20261015, 901, 1101, 10, 2, 8, 0, 30.00, 300.00, true)$$,
    'drugi stan SKU A w W1 15.10, z wersji produktu ważnej do 14.10');
SELECT pg_temp.detects('J-13',
    $$UPDATE core.sales_order SET current_status = 'shipped' WHERE order_id = 9001$$,
    'status bieżący „wysłane”, a w historii ostatnie jest „doręczone”');
SELECT pg_temp.detects('J-14',
    $$UPDATE core.rma_line SET resolution_code = 'rejected' WHERE rma_line_id = 30011$$,
    'sprawa odrzucona, a korekta -90 zł została');
SELECT pg_temp.detects('J-15',
    $$ALTER TABLE core.sales_correction DISABLE TRIGGER sales_correction_rma_fr08;
      UPDATE core.sales_correction SET quantity = 5 WHERE correction_id = 4001$$,
    'dane sprzed wyzwalacza: korekta na 5 szt., a w sprawie 1 szt.');
SELECT pg_temp.detects('J-16',
    $$UPDATE mart.fact_sales_correction SET net_amount_pln = -45.00 WHERE correction_id = 4001$$,
    'korekta -45 zł w mart, a w core -90 zł');
SELECT pg_temp.detects('J-16',
    $$DELETE FROM mart.fact_sales_correction WHERE correction_id = 4001$$,
    'korekta z core zgubiona w mart');
SELECT pg_temp.detects('J-17',
    $$DELETE FROM mart.fact_sales_correction WHERE correction_id = 4001;
      DELETE FROM core.sales_correction WHERE correction_id = 4001$$,
    'zwrot 90 zł zatwierdzony 24.10, a korekty nie ma w core ani w mart');
SELECT pg_temp.detects('J-16',
    $$UPDATE mart.fact_sales_correction SET channel_key = 102 WHERE correction_id = 4001$$,
    'korekta zamówienia ze sklepu przypisana do marketplace');
SELECT pg_temp.detects('J-16',
    $$UPDATE mart.fact_sales_correction SET product_key = 1301 WHERE correction_id = 4001$$,
    'korekta SKU B przypisana do produktu SKU C');
SELECT pg_temp.detects('J-16',
    $$UPDATE mart.fact_sales_correction SET customer_key = 5012 WHERE correction_id = 4001$$,
    'korekta z wersją klienta ważną dopiero od 1.11, a zamówienie z 14.10');
SELECT pg_temp.detects('J-16',
    $$UPDATE mart.fact_sales_correction SET sale_date_key = 20261016 WHERE correction_id = 4001$$,
    'korekta z dniem sprzedaży 16.10, a płatność była 15.10');
SELECT pg_temp.detects('J-18',
    $$UPDATE core.sales_order_line SET commission_pln = 7.00 WHERE order_line_id = 90031$$,
    'prowizja pozycji 7 zł w core, a w mart nadal 8 zł');
SELECT pg_temp.detects('J-18',
    $$UPDATE mart.fact_order SET unassigned_commission_pln = 1.00 WHERE order_id = 9003$$,
    'prowizja nieprzypisana 1 zł w mart, a w core 0 zł');
SELECT pg_temp.detects('J-19',
    $$UPDATE core.sales_correction SET net_amount_pln = -1.00 WHERE correction_id = 4001;
      UPDATE mart.fact_sales_correction SET net_amount_pln = -1.00 WHERE correction_id = 4001$$,
    'ta sama zła kwota -1 zł w core i w mart, a zwrot sztuki za 90 zł to -90 zł');
SELECT pg_temp.detects('J-19',
    $$UPDATE core.sales_correction SET cost_amount_pln = -1.00 WHERE correction_id = 4001;
      UPDATE mart.fact_sales_correction SET cogs_reversal_pln = -1.00 WHERE correction_id = 4001$$,
    'odwrócenie kosztu -1 zł w core i w mart, a koszt sztuki to 60 zł');
SELECT pg_temp.detects('J-19',
    $$UPDATE core.sales_correction SET cost_amount_pln = NULL, returned_to_stock = FALSE WHERE correction_id = 4001;
      UPDATE mart.fact_sales_correction SET cogs_reversal_pln = NULL, returned_to_stock = FALSE WHERE correction_id = 4001$$,
    'sztuka wróciła do sprzedaży 24.10, a korekta mówi, że nie wróciła');
SELECT pg_temp.detects('J-20',
    $$UPDATE core.rma_line SET reported_reason_id = -1, verified_reason_id = -1 WHERE rma_line_id = 30011$$,
    'przyczyny zmienione na nieznaną tylko w core');

\echo '--- Po wycofaniu zmian'
SELECT pg_temp.expect(sum(violations) = 0, 'dane demo nadal bez naruszeń') FROM core.quality_check();

\echo 'Test e7_02 zakończony: wszystkie sprawdzenia OK'
ROLLBACK;
