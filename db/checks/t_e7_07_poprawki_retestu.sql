-- Etap 7, test 7: poprawki po reteście GB-09 z 20.12.2026 (migracja 010).
--   FR-08  korekta tylko do sprawy z refund, na tyle sztuk, ile w sprawie; późniejsza zmiana sprawy (DEF-RT02, DEF-RT04)
--   B-16   pozycja przeniesiona do innego zamówienia (DEF-RT01)
--   RZ-03, RZ-04, RZ-10: dopuszczone rozbieżności zapisują się i nie blokują publikacji, jeśli mart się z nimi zgadza
--   core.assert_quality() zatrzymuje publikację mart
--   uwagi z recenzji PR 11 (CR-01–CR-05): prowizja i przyczyny w mart, klucze i kwota korekty, dowolna kolejność zmian
-- Wyzwalacze na późniejsze zmiany działają przy COMMIT, dlatego test wymusza je przez SET CONSTRAINTS ALL IMMEDIATE.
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

-- Polecenie (razem ze sprawdzeniami odroczonymi do COMMIT) ma zostać odrzucone z komunikatem zawierającym p_message.
CREATE FUNCTION pg_temp.rejects(p_sql text, p_message text, p_label text) RETURNS text
LANGUAGE plpgsql AS $$
BEGIN
    BEGIN
        EXECUTE p_sql;
        SET CONSTRAINTS ALL IMMEDIATE;
    EXCEPTION WHEN check_violation THEN
        IF position(p_message IN SQLERRM) = 0 THEN
            RAISE EXCEPTION 'BŁĄD % : inny komunikat niż oczekiwany: %', p_label, SQLERRM;
        END IF;
        RETURN 'OK   ' || p_label;
    END;
    RAISE EXCEPTION 'BŁĄD % : polecenie przeszło, a miało zostać odrzucone', p_label;
END $$;

-- Polecenie ma przejść razem ze sprawdzeniami odroczonymi; potem cofamy zmianę (blok z wyjątkiem = punkt zapisu).
CREATE FUNCTION pg_temp.accepts(p_sql text, p_label text) RETURNS text
LANGUAGE plpgsql AS $$
BEGIN
    BEGIN
        EXECUTE p_sql;
        SET CONSTRAINTS ALL IMMEDIATE;
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'cofnij';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'cofnij' THEN
            RAISE;
        END IF;
    END;
    RETURN 'OK   ' || p_label;
END $$;

-- Psuje dane demo z pominięciem wyzwalaczy odroczonych i sprawdza, że blokada publikacji podaje kod p_code.
CREATE FUNCTION pg_temp.blocks_publication(p_sql text, p_code text, p_label text) RETURNS text
LANGUAGE plpgsql AS $$
BEGIN
    BEGIN
        EXECUTE p_sql;
        PERFORM core.assert_quality();
    EXCEPTION WHEN check_violation THEN
        IF SQLERRM NOT LIKE 'Publikacja mart zatrzymana%' || p_code || ': %' THEN
            RAISE EXCEPTION 'BŁĄD % : inny komunikat niż oczekiwany: %', p_label, SQLERRM;
        END IF;
        RETURN 'OK   ' || p_code || ' ' || p_label;
    END;
    RAISE EXCEPTION 'BŁĄD % : publikacja nie została zatrzymana', p_label;
END $$;

-- Psuje dane poleceniem p_sql, sprawdza, że kontrola p_code ma naruszenia, i cofa zmianę.
CREATE FUNCTION pg_temp.finds(p_code text, p_sql text, p_label text) RETURNS text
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
    IF v_found < 1 THEN
        RAISE EXCEPTION 'BŁĄD % : kontrola % nie znalazła naruszenia', p_label, p_code;
    END IF;
    RETURN 'OK   ' || p_code || ' ' || p_label;
END $$;

\echo '--- Blokada publikacji na danych demo'
SELECT core.assert_quality();
SELECT pg_temp.expect(TRUE, 'poprawne dane demo: publikacja przechodzi');
SELECT pg_temp.blocks_publication(
    $$UPDATE core.sales_order_line SET order_id = 9002, line_no = 77 WHERE order_line_id = 90012$$,
    'B-16', 'pozycja przeniesiona do zamówienia 9002 (DEF-RT01)');
SELECT pg_temp.blocks_publication(
    $$UPDATE core.rma_line SET decided_on = date '2026-11-02' WHERE rma_line_id = 30011$$,
    'J-11', 'decyzja 2.11, korekta z 24.10 (DEF-RT02)');
SELECT pg_temp.blocks_publication(
    $$UPDATE core.rma_line SET resolution_code = 'rejected' WHERE rma_line_id = 30011$$,
    'J-14', 'sprawa odrzucona po zapisaniu korekty (DEF-RT04)');
SELECT pg_temp.blocks_publication(
    $$DELETE FROM mart.fact_sales_correction WHERE correction_id = 4001$$,
    'J-16', 'korekta zgubiona w mart');
SELECT pg_temp.blocks_publication(
    $$DELETE FROM mart.fact_sales_correction WHERE correction_id = 4001;
      DELETE FROM core.sales_correction WHERE correction_id = 4001$$,
    'J-17', 'zatwierdzony zwrot pieniędzy bez korekty');
SELECT pg_temp.accepts(
    $$DELETE FROM mart.fact_sales_correction WHERE correction_id = 4001;
      DELETE FROM core.sales_correction WHERE correction_id = 4001;
      UPDATE core.rma_line SET decided_on = NULL WHERE rma_line_id = 30011;
      SELECT core.assert_quality()$$,
    'zwrot bez decyzji nie wymaga jeszcze korekty: publikacja przechodzi');

\echo '--- Dopuszczone rozbieżności nie blokują publikacji'
-- Nieznana kampania (RZ-03) i nieznana przyczyna (RZ-04) trafiają do core z rekordem -1, tak jak w mart.
SELECT pg_temp.accepts(
    $$SET LOCAL ROLE gb_transform;
      UPDATE core.web_session SET campaign_id = -1
      WHERE session_id = (SELECT session_id FROM core.sales_order WHERE order_id = 9001);
      UPDATE mart.fact_web_session SET campaign_key = -1
      WHERE session_id = (SELECT session_id FROM core.sales_order WHERE order_id = 9001);
      UPDATE mart.fact_order SET campaign_key = -1 WHERE order_id = 9001;
      UPDATE mart.fact_sales_line SET campaign_key = -1 WHERE order_id = 9001;
      SELECT core.assert_quality()$$,
    'nieznany kod kampanii (RZ-03): sesja i zamówienie „nieprzypisane”, publikacja przechodzi');
SELECT pg_temp.accepts(
    $$SET LOCAL ROLE gb_transform;
      UPDATE core.rma_line SET reported_reason_id = -1, verified_reason_id = -1, source_reason_code = 'T7-NIEZNANY'
      WHERE rma_line_id = 30011;
      UPDATE mart.fact_rma_line SET reported_reason_key = -1, verified_reason_key = -1 WHERE rma_line_id = 30011;
      SELECT core.assert_quality()$$,
    'nieznana przyczyna zwrotu (RZ-04): zapisana z kodem źródłowym w core i jako -1 w mart, publikacja przechodzi');
SELECT pg_temp.blocks_publication(
    $$UPDATE core.rma_line SET reported_reason_id = -1, verified_reason_id = -1, source_reason_code = 'T7-NIEZNANY'
      WHERE rma_line_id = 30011$$,
    'J-20', 'przyczyna nieznana w core, a w mart została stara (CR-04)');
SELECT pg_temp.blocks_publication(
    $$UPDATE mart.fact_rma_line SET verified_reason_key = -1 WHERE rma_line_id = 30011$$,
    'J-20', 'przyczyna zweryfikowana zmieniona tylko w mart (CR-04)');
SELECT pg_temp.expect(count(*) = 2, 'rekordy -1 w core mają te same kody co w mart')
FROM (SELECT c.campaign_code FROM core.campaign AS c
      JOIN mart.dim_campaign AS d ON d.campaign_key = c.campaign_id AND d.campaign_code = c.campaign_code
      WHERE c.campaign_id = -1
      UNION ALL
      SELECT r.reason_code FROM core.return_reason AS r
      JOIN mart.dim_return_reason AS d ON d.reason_key = r.reason_id AND d.reason_code = r.reason_code
      WHERE r.reason_id = -1) AS x;
-- Rozbieżność prowizji RZ-10: źródło podało 10 zł na zamówieniu, a na pozycjach 7 + 2 zł. Obowiązują pozycje,
-- więc core i mart raportują 9 zł, a uzgodnienie ma kwoty 10 i 9 zł oraz różnicę 1 zł.
SELECT pg_temp.blocks_publication(
    $$UPDATE core.sales_order_line SET commission_pln = 7.00 WHERE order_line_id = 90031;
      UPDATE mart.fact_sales_line SET commission_pln = 7.00 WHERE order_line_id = 90031$$,
    'J-03', 'różnica prowizji 1 zł bez wpisu w uzgodnieniu');
SELECT pg_temp.blocks_publication(
    $$UPDATE core.sales_order_line SET commission_pln = 7.00 WHERE order_line_id = 90031;
      UPDATE mart.fact_sales_line SET commission_pln = 7.00 WHERE order_line_id = 90031;
      INSERT INTO mart.fact_source_reconciliation (month_date_key, channel_key, record_type, source_record_id, source_amount_pln,
                                                   reported_amount_pln, difference_pln, reason_code, reason_text, run_id)
      VALUES (20261101, 102, 'zamówienie', 'MARKETPLACE|MP-000777', 10.00, 9.50, 0.50, 'RZ-10', 'inna suma prowizji', 0)$$,
    'J-03', 'różnica prowizji 1 zł, a w uzgodnieniu 0,50 zł');
SELECT pg_temp.blocks_publication(
    $$UPDATE core.sales_order_line SET commission_pln = 7.00 WHERE order_line_id = 90031;
      UPDATE mart.fact_sales_line SET commission_pln = 7.00 WHERE order_line_id = 90031;
      INSERT INTO mart.fact_source_reconciliation (month_date_key, channel_key, record_type, source_record_id, source_amount_pln,
                                                   reported_amount_pln, difference_pln, reason_code, reason_text, run_id)
      VALUES (20261101, 102, 'zamówienie', 'MARKETPLACE|MP-000777', 55.00, 54.00, 1.00, 'RZ-10', 'stary wpis', 0)$$,
    'J-03', 'wpis z różnicą 1 zł, ale z kwotami 55 i 54 zł (CR-01)');
SELECT pg_temp.blocks_publication(
    $$UPDATE core.sales_order_line SET commission_pln = 7.00 WHERE order_line_id = 90031;
      INSERT INTO mart.fact_source_reconciliation (month_date_key, channel_key, record_type, source_record_id, source_amount_pln,
                                                   reported_amount_pln, difference_pln, reason_code, reason_text, run_id)
      VALUES (20261101, 102, 'zamówienie', 'MARKETPLACE|MP-000777', 10.00, 9.00, 1.00, 'RZ-10', 'inna suma prowizji', 0)$$,
    'J-18', 'uzgodnienie poprawne, ale w mart nadal prowizja 8 zł (CR-01)');
SELECT pg_temp.accepts(
    $$SET LOCAL ROLE gb_transform;
      UPDATE core.sales_order_line SET commission_pln = 7.00 WHERE order_line_id = 90031;
      UPDATE mart.fact_sales_line SET commission_pln = 7.00 WHERE order_line_id = 90031;
      INSERT INTO mart.fact_source_reconciliation (month_date_key, channel_key, record_type, source_record_id, source_amount_pln,
                                                   reported_amount_pln, difference_pln, reason_code, reason_text, run_id)
      VALUES (20261101, 102, 'zamówienie', 'MARKETPLACE|MP-000777', 10.00, 9.00, 1.00, 'RZ-10', 'inna suma prowizji', 0);
      SELECT core.assert_quality()$$,
    'różnica prowizji RZ-10 w core, w mart i w uzgodnieniu: rola transformacji publikuje');
SELECT pg_temp.expect(has_function_privilege('gb_transform', 'core.assert_quality()', 'EXECUTE')
                      AND NOT has_function_privilege('gb_reader', 'core.assert_quality()', 'EXECUTE'),
                      'blokadę wywołuje transformacja, a czytelnik raportu nie');

\echo '--- Korekta w mart: klucze pierwotnej sprzedaży i kwota z pozycji (CR-02, CR-03)'
SELECT pg_temp.blocks_publication(
    $$UPDATE mart.fact_sales_correction SET channel_key = 102 WHERE correction_id = 4001$$,
    'J-16', 'korekta zamówienia ze sklepu przypisana do marketplace (CR-02)');
SELECT pg_temp.blocks_publication(
    $$UPDATE mart.fact_sales_correction SET product_key = 1301 WHERE correction_id = 4001$$,
    'J-16', 'korekta przypisana do innego produktu (CR-02)');
SELECT pg_temp.blocks_publication(
    $$UPDATE mart.fact_sales_correction SET customer_key = 5012 WHERE correction_id = 4001$$,
    'J-16', 'korekta z wersją klienta nieważną w dniu złożenia (CR-02)');
SELECT pg_temp.blocks_publication(
    $$UPDATE mart.fact_sales_correction SET sale_date_key = 20261016 WHERE correction_id = 4001$$,
    'J-16', 'korekta z innym dniem sprzedaży niż płatność (CR-02)');
SELECT pg_temp.blocks_publication(
    $$UPDATE core.sales_correction SET net_amount_pln = -1.00 WHERE correction_id = 4001;
      UPDATE mart.fact_sales_correction SET net_amount_pln = -1.00 WHERE correction_id = 4001$$,
    'J-19', 'ta sama zła kwota -1 zł w core i w mart zamiast -90 zł (CR-03)');
SELECT pg_temp.blocks_publication(
    $$UPDATE core.sales_correction SET cost_amount_pln = -6.00 WHERE correction_id = 4001;
      UPDATE mart.fact_sales_correction SET cogs_reversal_pln = -6.00 WHERE correction_id = 4001$$,
    'J-19', 'odwrócenie kosztu -6 zł zamiast -60 zł w obu warstwach (CR-03)');

-- Dwa zamówienia. Z1 ma pozycję (5 szt. po 100 zł) w paczce i w sprawie RMA z czterema różnymi rozstrzygnięciami.
INSERT INTO core.sales_order (order_id, channel_id, order_number, order_type, is_guest, ordered_at, paid_at,
                              current_status, run_id)
SELECT o.order_id, c.channel_id, o.order_number, 'sale', TRUE, '2026-10-20 10:00+02', '2026-10-20 10:05+02', 'paid', 0
FROM core.channel AS c,
     (VALUES (995001, 'T7-Z1'), (995002, 'T7-Z2')) AS o(order_id, order_number)
WHERE c.channel_code = 'SHOP';
INSERT INTO core.sales_order_line (order_line_id, order_id, line_no, sku_id, source_sku_code, quantity, unit_price_net_pln,
                                   line_net_pln, unit_cost_pln, cost_status, run_id)
VALUES (9950011, 995001, 1, 202, 'OF-B', 5, 100.00, 500.00, 60.00, 'pełny', 0);
INSERT INTO core.shipment (shipment_id, source_shipment_id, order_id, warehouse_id, carrier_id, delivery_method, shipped_at)
VALUES (995101, 'T7-P1', 995001, 901, 1701, 'courier', '2026-10-20 15:00+02');
INSERT INTO core.shipment_line (shipment_id, order_line_id, quantity) VALUES (995101, 9950011, 5);
INSERT INTO core.rma_case (rma_case_id, channel_id, source_case_id, order_id, case_type, source_type_code, reported_at)
SELECT 995201, channel_id, 'T7-R1', 995001, 'withdrawal', 'ODSTAPIENIE', '2026-10-24 18:00+02'
FROM core.channel WHERE channel_code = 'SHOP';
INSERT INTO core.rma_line (rma_line_id, rma_case_id, line_no, order_line_id, quantity, resolution_code, fulfilment_method,
                           reported_on, verified_on, decided_on)
VALUES (995211, 995201, 1, 9950011, 1, 'refund', 'bank_transfer', date '2026-10-24', date '2026-10-25', date '2026-10-26'),
       (995212, 995201, 2, 9950011, 1, 'rejected', 'none', date '2026-10-24', date '2026-10-25', date '2026-10-26'),
       (995213, 995201, 3, 9950011, 1, 'replacement', 'exchange_order', date '2026-10-24', date '2026-10-25', date '2026-10-26'),
       (995214, 995201, 4, 9950011, 1, 'repair', 'repair', date '2026-10-24', date '2026-10-25', date '2026-10-26');

\echo '--- FR-08: korekta tylko do refund (DEF-RT04)'
SELECT pg_temp.rejects(
    format($$INSERT INTO core.sales_correction (order_line_id, rma_line_id, approved_on, quantity, net_amount_pln, returned_to_stock)
             VALUES (9950011, %s, date '2026-10-26', 1, -45.00, FALSE)$$, r.rma_line_id),
    'wymagane jest refund', 'korekta do sprawy z rozstrzygnięciem ' || r.resolution_code || ' odrzucona')
FROM core.rma_line AS r WHERE r.rma_line_id IN (995212, 995213, 995214) ORDER BY r.rma_line_id;
SELECT pg_temp.rejects(
    $$INSERT INTO core.sales_correction (order_line_id, rma_line_id, approved_on, quantity, net_amount_pln, returned_to_stock)
      VALUES (9950011, 995211, date '2026-10-26', 5, -500.00, FALSE)$$,
    'korekta na 5 szt.', 'korekta na 5 szt. do sprawy o 1 szt. odrzucona');

-- Poprawna korekta wykonana z uprawnieniami transformacji, czyli tak jak zrobi to ETL.
SET LOCAL ROLE gb_transform;
INSERT INTO core.sales_correction (correction_id, order_line_id, rma_line_id, approved_on, quantity, net_amount_pln,
                                   returned_to_stock)
VALUES (995301, 9950011, 995211, date '2026-10-26', 1, -100.00, FALSE);
RESET ROLE;
-- Sprawdzenia odroczone wykonujemy od razu, tak jak przy COMMIT ładowania.
SET CONSTRAINTS ALL IMMEDIATE;
SET CONSTRAINTS ALL DEFERRED;
SELECT pg_temp.expect(count(*) = 1, 'korekta do refund przyjęta, zapisuje ją rola transformacji')
FROM core.sales_correction WHERE correction_id = 995301;

\echo '--- FR-08: późniejsza zmiana sprawy z korektą (DEF-RT02, DEF-RT04)'
SELECT pg_temp.rejects(
    $$UPDATE core.rma_line SET resolution_code = 'rejected' WHERE rma_line_id = 995211$$,
    'korekta 995301', 'refund zmieniony na rejected, korekta zostaje: odrzucone');
SELECT pg_temp.rejects(
    $$UPDATE core.rma_line SET resolution_code = NULL, decided_on = NULL WHERE rma_line_id = 995211$$,
    'korekta 995301', 'sprawa wraca do toku, korekta zostaje: odrzucone');
SELECT pg_temp.rejects(
    $$UPDATE core.rma_line SET decided_on = date '2026-11-02' WHERE rma_line_id = 995211$$,
    'korekta 995301', 'nowy dzień decyzji, korekta ze starym: odrzucone');
SELECT pg_temp.rejects(
    $$UPDATE core.rma_line SET quantity = 2 WHERE rma_line_id = 995211$$,
    'korekta 995301', 'nowa liczba sztuk w sprawie, korekta ze starą: odrzucone');
SELECT pg_temp.rejects(
    $$UPDATE core.sales_correction SET quantity = 2 WHERE correction_id = 995301$$,
    'korekta na 2 szt.', 'nowa liczba sztuk tylko w korekcie: odrzucone');
SELECT pg_temp.accepts(
    $$UPDATE core.rma_line SET decided_on = date '2026-11-02' WHERE rma_line_id = 995211;
      UPDATE core.sales_correction SET approved_on = date '2026-11-02' WHERE correction_id = 995301$$,
    'dzień decyzji i korekta zmienione w jednej transakcji: przyjęte');
SELECT pg_temp.accepts(
    $$UPDATE core.rma_line SET resolution_code = 'rejected' WHERE rma_line_id = 995211;
      DELETE FROM core.sales_correction WHERE correction_id = 995301$$,
    'sprawa odrzucona i korekta usunięta w jednej transakcji: przyjęte');
SELECT pg_temp.accepts(
    $$UPDATE core.rma_line SET resolution_code = 'repair' WHERE rma_line_id = 995212$$,
    'zmiana rozstrzygnięcia sprawy bez korekty: przyjęta');

\echo '--- B-16: pozycja przeniesiona do innego zamówienia (DEF-RT01)'
SELECT pg_temp.rejects(
    $$UPDATE core.sales_order_line SET order_id = 995002 WHERE order_line_id = 9950011$$,
    'B-16', 'pozycja w Z2, a paczka i sprawa w Z1: odrzucone');
SELECT pg_temp.rejects(
    $$UPDATE core.sales_order_line SET order_id = 995002 WHERE order_line_id = 9950011;
      UPDATE core.shipment SET order_id = 995002 WHERE shipment_id = 995101$$,
    'sprawa RMA 995201', 'pozycja i paczka w Z2, a sprawa w Z1: odrzucone');
SELECT pg_temp.accepts(
    $$UPDATE core.sales_order_line SET order_id = 995002 WHERE order_line_id = 9950011;
      UPDATE core.shipment SET order_id = 995002 WHERE shipment_id = 995101;
      UPDATE core.rma_case SET order_id = 995002 WHERE rma_case_id = 995201$$,
    'pozycja, paczka i sprawa przeniesione razem: przyjęte');


\echo '--- Dowolna kolejność zmian w jednej transakcji (CR-05)'
SELECT pg_temp.accepts(
    $$UPDATE core.sales_correction SET approved_on = date '2026-11-02' WHERE correction_id = 995301;
      UPDATE core.rma_line SET decided_on = date '2026-11-02' WHERE rma_line_id = 995211$$,
    'najpierw korekta, potem dzień decyzji w sprawie: przyjęte');
SELECT pg_temp.accepts(
    $$UPDATE core.sales_correction SET quantity = 2, net_amount_pln = -200.00 WHERE correction_id = 995301;
      UPDATE core.rma_line SET quantity = 2 WHERE rma_line_id = 995211$$,
    'najpierw liczba sztuk w korekcie, potem w sprawie: przyjęte');
SELECT pg_temp.accepts(
    $$UPDATE core.shipment SET order_id = 995002 WHERE shipment_id = 995101;
      UPDATE core.rma_case SET order_id = 995002 WHERE rma_case_id = 995201;
      UPDATE core.sales_order_line SET order_id = 995002 WHERE order_line_id = 9950011$$,
    'najpierw paczka i sprawa, potem pozycja: przyjęte');
SELECT pg_temp.accepts(
    $$UPDATE core.rma_case SET order_id = 995002 WHERE rma_case_id = 995201;
      UPDATE core.sales_order_line SET order_id = 995002 WHERE order_line_id = 9950011;
      UPDATE core.shipment SET order_id = 995002 WHERE shipment_id = 995101$$,
    'najpierw sprawa, potem pozycja i paczka: przyjęte');
SELECT pg_temp.rejects(
    $$UPDATE core.shipment SET order_id = 995002 WHERE shipment_id = 995101;
      UPDATE core.rma_case SET order_id = 995002 WHERE rma_case_id = 995201$$,
    'B-16', 'paczka i sprawa w Z2, a pozycja została w Z1: odrzucone');
SELECT pg_temp.rejects(
    $$UPDATE core.sales_correction SET approved_on = date '2026-11-02' WHERE correction_id = 995301$$,
    'decyzja w sprawie zapadła', 'nowy dzień tylko w korekcie, bez zmiany sprawy: odrzucone');

\echo '--- Kwota korekty przy kilku zwrotach jednej pozycji (CR-03)'
-- Pozycja: 3 szt. po 33,34 zł z rabatem 0,02 zł, razem 100 zł. Trzy zwroty po 1 szt. dają -33,33, -33,34 i -33,33 zł, razem dokładnie -100 zł.
INSERT INTO core.sales_order_line (order_line_id, order_id, line_no, sku_id, source_sku_code, quantity, unit_price_net_pln,
                                   product_discount_pln, line_net_pln, unit_cost_pln, cost_status, run_id)
VALUES (9950021, 995002, 1, 202, 'OF-B', 3, 33.34, 0.02, 100.00, 60.00, 'pełny', 0);
INSERT INTO core.rma_case (rma_case_id, channel_id, source_case_id, order_id, case_type, source_type_code, reported_at)
SELECT 995202, channel_id, 'T7-R2', 995002, 'withdrawal', 'ODSTAPIENIE', '2026-10-24 18:00+02'
FROM core.channel WHERE channel_code = 'SHOP';
INSERT INTO core.rma_line (rma_line_id, rma_case_id, line_no, order_line_id, quantity, resolution_code, fulfilment_method,
                           reported_on, verified_on, decided_on, returned_to_sale_on)
VALUES (995221, 995202, 1, 9950021, 1, 'refund', 'bank_transfer', date '2026-10-24', date '2026-10-25', date '2026-10-26',
        date '2026-10-25'),
       (995222, 995202, 2, 9950021, 1, 'refund', 'bank_transfer', date '2026-10-24', date '2026-10-25', date '2026-10-27',
        NULL),
       (995223, 995202, 3, 9950021, 1, 'refund', 'bank_transfer', date '2026-10-24', date '2026-10-25', date '2026-10-28',
        NULL);
INSERT INTO core.sales_correction (correction_id, order_line_id, rma_line_id, approved_on, quantity, net_amount_pln,
                                   cost_amount_pln, returned_to_stock)
VALUES (995311, 9950021, 995221, date '2026-10-26', 1, -33.33, -60.00, TRUE),
       (995312, 9950021, 995222, date '2026-10-27', 1, -33.34, NULL, FALSE),
       (995313, 9950021, 995223, date '2026-10-28', 1, -33.33, NULL, FALSE);
SET CONSTRAINTS ALL IMMEDIATE;
SET CONSTRAINTS ALL DEFERRED;
SELECT pg_temp.expect(violations = 0, 'trzy zwroty po 1 szt.: -33,33, -33,34 i -33,33 zł, razem -100 zł; koszt tylko przy powrocie do zapasu')
FROM core.quality_check() WHERE rule_code = 'J-19';
SELECT pg_temp.expect(sum(net_amount_pln) = -100.00, 'zwrot wszystkich sztuk daje całą wartość pozycji')
FROM core.sales_correction WHERE order_line_id = 9950021;
SELECT pg_temp.finds('J-19',
    $$UPDATE core.sales_correction SET net_amount_pln = -33.34 WHERE correction_id = 995313$$,
    'trzeci zwrot -33,34 zł: razem -100,01 zł, więcej niż pozycja');
SELECT pg_temp.finds('J-19',
    $$UPDATE core.sales_correction SET net_amount_pln = -33.33 WHERE correction_id = 995312$$,
    'drugi zwrot -33,33 zł: razem -99,99 zł, mniej niż pozycja');
SELECT pg_temp.finds('J-19',
    $$UPDATE core.sales_correction SET cost_amount_pln = -60.00, returned_to_stock = TRUE WHERE correction_id = 995312$$,
    'odwrócenie kosztu, choć sztuka nie wróciła do zapasu');
UPDATE core.sales_order_line SET cost_status = 'niepełny' WHERE order_line_id = 9950021;
SELECT pg_temp.finds('J-19',
    $$SELECT 1$$,
    'koszt niepełny, a korekta odwraca 60 zł');
UPDATE core.sales_correction SET cost_amount_pln = NULL WHERE correction_id = 995311;
SELECT pg_temp.expect(violations = 0, 'koszt niepełny: korekta bez odwrócenia kosztu jest poprawna')
FROM core.quality_check() WHERE rule_code = 'J-19';

SELECT pg_temp.expect(count(*) = 4 AND sum(violations) = 0, 'kontrole B-16, J-11, J-14 i J-15 po wszystkich próbach: 0 naruszeń')
FROM core.quality_check() WHERE rule_code IN ('B-16', 'J-11', 'J-14', 'J-15');

\echo 'Test e7_07 zakończony: wszystkie sprawdzenia OK'
ROLLBACK;
