-- Etap 7, test 8: limity zwrotów pieniędzy i fakt RMA po teście wykonawczym GB-09 z 20.12.2026 (migracja 011).
--   DEF-RT05  korekta płatności: kwota ze źródła, bez odwrócenia kosztu i powrotu do zapasu (TC-51)
--   DEF-RT06  zwroty pieniędzy pozycji nie większe niż sprzedane sztuki i wartość, sztuka seryjna raz (TC-52)
--   DEF-RT07  counted_quantity liczy każdą sztukę pozycji raz (TC-53)
--   DEF-RT08  pozycja sprawy z core ma wiersz w fact_rma_line z tymi samymi danymi i odwrotnie (TC-54)
-- Pozycje demo: 90012 to 1 szt. za 90 zł (koszt 60 zł), 90011 to 2 szt. za 90 zł (koszt 30 zł za sztukę).
-- Sprawa 3001 z demo to odstąpienie z pełnym zwrotem 90012 (korekta 4001, -90 zł, sztuka wróciła do zapasu).
-- Wyzwalacze działają przy COMMIT, dlatego test wymusza je przez SET CONSTRAINTS ALL IMMEDIATE.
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

-- Dodaje sprawę z jedną pozycją w core i w mart, a przy p_amount także korektę w core i w mart, tak jak zrobiłaby
-- to transformacja. p_amount to kwota korekty (ujemna); p_source to kwota korekty płatności ze źródła.
CREATE FUNCTION pg_temp.sprawa(p_case bigint, p_type text, p_order_line bigint, p_qty integer, p_res text,
                               p_day date, p_counted integer, p_amount numeric DEFAULT NULL,
                               p_source numeric DEFAULT NULL, p_returned boolean DEFAULT FALSE,
                               p_unit bigint DEFAULT NULL) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    v_line  bigint := p_case * 10 + 1;
    v_cost  numeric;
BEGIN
    INSERT INTO core.rma_case (rma_case_id, channel_id, source_case_id, order_id, case_type, source_type_code, reported_at)
    SELECT p_case, o.channel_id, 'T8-' || p_case, o.order_id, p_type, upper(p_type), p_day::timestamptz + interval '10 hours'
    FROM core.sales_order_line AS l JOIN core.sales_order AS o USING (order_id)
    WHERE l.order_line_id = p_order_line;
    INSERT INTO core.rma_line (rma_line_id, rma_case_id, line_no, order_line_id, unit_id, quantity, resolution_code,
                               fulfilment_method, reported_reason_id, verified_reason_id, reported_on, verified_on,
                               decided_on, returned_to_sale_on, correction_net_pln)
    VALUES (v_line, p_case, 1, p_order_line, p_unit, p_qty, p_res,
            CASE p_res WHEN 'refund' THEN 'bank_transfer' WHEN 'repair' THEN 'repair' ELSE 'none' END,
            1901, 1901, p_day, p_day, CASE WHEN p_res IS NOT NULL THEN p_day END,
            CASE WHEN p_returned THEN p_day END, p_source);
    INSERT INTO mart.fact_rma_line (rma_line_id, rma_case_id, case_type, order_line_id, report_date_key, verify_date_key,
                                    sale_date_key, product_key, customer_key, channel_key, reported_reason_key,
                                    verified_reason_key, resolution_code, fulfilment_method, serial_number, quantity,
                                    counted_quantity, original_net_value_pln, days_since_sale)
    SELECT v_line, p_case, p_type, p_order_line, core.date_key(p_day), core.date_key(p_day), f.sale_date_key,
           f.product_key, f.customer_key, f.channel_key, 1901, 1901, p_res,
           CASE p_res WHEN 'refund' THEN 'bank_transfer' WHEN 'repair' THEN 'repair' ELSE 'none' END,
           (SELECT serial_number FROM core.item_unit WHERE unit_id = p_unit), p_qty, p_counted,
           f.line_net_pln * p_qty / f.quantity, p_day - date '2026-10-15'
    FROM mart.fact_sales_line AS f
    WHERE f.order_line_id = p_order_line;
    IF p_amount IS NOT NULL THEN
        SELECT CASE WHEN p_returned AND l.cost_status = 'pełny' THEN -l.unit_cost_pln * p_qty END INTO v_cost
        FROM core.sales_order_line AS l WHERE l.order_line_id = p_order_line;
        INSERT INTO core.sales_correction (correction_id, order_line_id, rma_line_id, approved_on, quantity,
                                           net_amount_pln, cost_amount_pln, returned_to_stock)
        VALUES (p_case, p_order_line, v_line, p_day, p_qty, p_amount, v_cost, p_returned);
        INSERT INTO mart.fact_sales_correction (correction_id, order_line_id, approval_date_key, sale_date_key,
                                                product_key, customer_key, channel_key, quantity, net_amount_pln,
                                                cogs_reversal_pln, returned_to_stock, is_payment_correction)
        SELECT p_case, p_order_line, core.date_key(p_day), f.sale_date_key, f.product_key, f.customer_key,
               f.channel_key, p_qty, p_amount, v_cost, p_returned, p_type = 'payment_correction'
        FROM mart.fact_sales_line AS f
        WHERE f.order_line_id = p_order_line;
    END IF;
END $$;

-- Sprawa 3001 z demo zamieniona na korektę płatności pozycji 90012 o kwocie p_source, z korektą p_amount.
CREATE FUNCTION pg_temp.korekta_platnosci_3001(p_source numeric, p_amount numeric) RETURNS void
LANGUAGE sql AS $$
    UPDATE core.rma_case SET case_type = 'payment_correction', source_type_code = 'KOREKTA' WHERE rma_case_id = 3001;
    UPDATE core.rma_line SET returned_to_sale_on = NULL, correction_net_pln = p_source WHERE rma_line_id = 30011;
    UPDATE core.sales_correction SET net_amount_pln = p_amount, cost_amount_pln = NULL, returned_to_stock = FALSE
    WHERE correction_id = 4001;
    UPDATE mart.fact_sales_correction
    SET net_amount_pln = p_amount, cogs_reversal_pln = NULL, returned_to_stock = FALSE, is_payment_correction = TRUE
    WHERE correction_id = 4001;
    UPDATE mart.fact_rma_line SET case_type = 'payment_correction', counted_quantity = 0 WHERE rma_line_id = 30011;
$$;

-- Wszystkie kontrole mają zero naruszeń (bez wyzwalaczy już sprawdzonych w poleceniu).
CREATE FUNCTION pg_temp.clean(p_label text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
    v_failed text;
BEGIN
    SELECT string_agg(rule_code || '=' || violations, ', ') INTO v_failed FROM core.quality_check() WHERE violations <> 0;
    IF v_failed IS NOT NULL THEN
        RAISE EXCEPTION 'BŁĄD % : naruszenia %', p_label, v_failed;
    END IF;
    RETURN 'OK   ' || p_label;
END $$;

-- Polecenie przechodzi razem z wyzwalaczami przy COMMIT, a potem bramka publikacji nie ma naruszeń.
CREATE FUNCTION pg_temp.publishes(p_sql text, p_label text) RETURNS text
LANGUAGE plpgsql AS $$
BEGIN
    BEGIN
        EXECUTE p_sql;
        SET CONSTRAINTS ALL IMMEDIATE;
        PERFORM pg_temp.clean(p_label);
        PERFORM core.assert_quality();
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'cofnij';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'cofnij' THEN
            RAISE;
        END IF;
    END;
    RETURN 'OK   ' || p_label;
END $$;

-- Dwie sztuki pozycji 90011 z numerami seryjnymi
INSERT INTO core.item_unit (unit_id, sku_id, serial_number, order_line_id)
SELECT 99801, sku_id, 'T8-SN-1', 90011 FROM core.sales_order_line WHERE order_line_id = 90011
UNION ALL
SELECT 99802, sku_id, 'T8-SN-2', 90011 FROM core.sales_order_line WHERE order_line_id = 90011;

\echo '--- Dane demo'
SELECT pg_temp.expect(count(*) = 43 AND sum(violations) = 0, 'dane demo: 43 kontrole, 0 naruszeń') FROM core.quality_check();

\echo '--- DEF-RT05: korekta płatności (TC-51)'
SELECT pg_temp.publishes($$SELECT pg_temp.korekta_platnosci_3001(10.00, -10.00)$$,
    'RT05-01: korekta płatności 10 zł z kwotą -10 zł, bez kosztu i powrotu do zapasu, przechodzi');
SELECT pg_temp.blocks_publication($$SELECT pg_temp.korekta_platnosci_3001(10.00, -90.00)$$,
    'J-19', 'RT05-02: źródło 10 zł, a w core i mart -90 zł');
SELECT pg_temp.blocks_publication(
    $$SELECT pg_temp.korekta_platnosci_3001(10.00, -10.00);
      UPDATE core.sales_correction SET cost_amount_pln = -60.00, returned_to_stock = TRUE WHERE correction_id = 4001;
      UPDATE mart.fact_sales_correction SET cogs_reversal_pln = -60.00, returned_to_stock = TRUE WHERE correction_id = 4001$$,
    'J-19', 'korekta płatności z odwróconym kosztem i powrotem do zapasu');
SELECT pg_temp.blocks_publication(
    $$SELECT pg_temp.korekta_platnosci_3001(10.00, -10.00);
      UPDATE mart.fact_sales_correction SET is_payment_correction = FALSE WHERE correction_id = 4001$$,
    'J-16', 'w mart korekta płatności oznaczona jako zwrot sztuk');
SELECT pg_temp.rejects(
    $$SELECT pg_temp.korekta_platnosci_3001(NULL, -10.00)$$,
    'bez kwoty ze źródła', 'zatwierdzona korekta płatności bez kwoty ze źródła');
SELECT pg_temp.rejects(
    $$UPDATE core.rma_line SET correction_net_pln = 10.00 WHERE rma_line_id = 30011$$,
    'kwota korekty płatności 10.00 zł w sprawie typu withdrawal', 'kwota korekty płatności w odstąpieniu');
SELECT pg_temp.rejects(
    $$SELECT pg_temp.korekta_platnosci_3001(10.00, -10.00);
      UPDATE core.rma_line SET returned_to_sale_on = date '2026-10-24' WHERE rma_line_id = 30011$$,
    'z przekazaniem sztuki do sprzedaży', 'korekta płatności oddaje sztukę do sprzedaży');
SELECT pg_temp.rejects(
    $$SELECT pg_temp.korekta_platnosci_3001(10.00, -10.00);
      UPDATE core.rma_line SET resolution_code = 'repair', correction_net_pln = 10.00 WHERE rma_line_id = 30011;
      DELETE FROM mart.fact_sales_correction WHERE correction_id = 4001;
      DELETE FROM core.sales_correction WHERE correction_id = 4001$$,
    'rozstrzygnięta jako repair', 'korekta płatności rozstrzygnięta jako naprawa');
SELECT pg_temp.blocks_publication(
    $$ALTER TABLE core.rma_line DISABLE TRIGGER rma_line_payment_correction_fr08;
      UPDATE core.rma_line SET correction_net_pln = 10.00 WHERE rma_line_id = 30011$$,
    'J-21', 'dane sprzed wyzwalacza: kwota korekty płatności w odstąpieniu');
SELECT pg_temp.blocks_publication(
    $$ALTER TABLE core.rma_line DISABLE TRIGGER rma_line_payment_correction_fr08;
      SELECT pg_temp.korekta_platnosci_3001(10.00, -10.00);
      UPDATE core.rma_line SET returned_to_sale_on = date '2026-10-24' WHERE rma_line_id = 30011$$,
    'J-21', 'dane sprzed wyzwalacza: korekta płatności oddaje sztukę do sprzedaży');
SELECT pg_temp.rejects(
    $$UPDATE core.rma_line SET correction_net_pln = 0 WHERE rma_line_id = 30011$$,
    'rma_line_correction_net_pln_check', 'kwota korekty płatności 0 zł');
SELECT pg_temp.rejects(
    $$UPDATE core.rma_line SET returned_to_sale_on = NULL WHERE rma_line_id = 30011;
      UPDATE core.rma_case SET case_type = 'payment_correction' WHERE rma_case_id = 3001$$,
    'bez kwoty ze źródła', 'zmiana rodzaju sprawy na korektę płatności bez kwoty');
SELECT pg_temp.publishes(
    $$SELECT pg_temp.korekta_platnosci_3001(10.00, -10.00);
      SELECT pg_temp.sprawa(93003, 'withdrawal', 90012, 1, 'refund', date '2026-10-28', 1, -80.00, NULL, TRUE)$$,
    'korekta płatności 10 zł, potem zwrot sztuki: zwrot -80 zł (pozostała wartość), razem 90 zł');
SELECT pg_temp.blocks_publication(
    $$SELECT pg_temp.korekta_platnosci_3001(10.00, -10.00);
      SELECT pg_temp.sprawa(93003, 'withdrawal', 90012, 1, 'refund', date '2026-10-28', 1, -90.00, NULL, TRUE)$$,
    'J-19', 'korekta płatności 10 zł, potem zwrot -90 zł zamiast -80 zł');
SELECT pg_temp.rejects(
    $$SELECT pg_temp.korekta_platnosci_3001(10.00, -10.00);
      SELECT pg_temp.sprawa(93003, 'withdrawal', 90012, 1, 'refund', date '2026-10-28', 1, -90.00, NULL, TRUE)$$,
    'to razem 100.00 zł, a jej wartość netto to 90.00 zł', 'korekta płatności i pełny zwrot: 100 zł z 90 zł');
SELECT pg_temp.rejects(
    $$SELECT pg_temp.sprawa(93003, 'payment_correction', 90012, 1, 'refund', date '2026-10-28', 0, -10.00, 10.00)$$,
    'to razem 100.00 zł', 'korekta płatności po pełnym zwrocie');

\echo '--- DEF-RT06: limit zwrotów pieniędzy (TC-52)'
SELECT pg_temp.publishes(
    $$UPDATE core.rma_case SET case_type = 'complaint' WHERE rma_case_id = 3001;
      UPDATE mart.fact_rma_line SET case_type = 'complaint' WHERE rma_line_id = 30011$$,
    'RT06-01: jedna reklamacja ze zwrotem -90 zł przechodzi');
SELECT pg_temp.rejects(
    $$UPDATE core.rma_case SET case_type = 'complaint' WHERE rma_case_id = 3001;
      UPDATE mart.fact_rma_line SET case_type = 'complaint' WHERE rma_line_id = 30011;
      SELECT pg_temp.sprawa(93002, 'complaint', 90012, 1, 'refund', date '2026-10-28', 0, -90.00)$$,
    'zwroty pieniędzy za 2 szt. pozycji 90012, a sprzedano 1 szt.', 'RT06-02: dwie reklamacje ze zwrotem jednej sztuki');
SELECT pg_temp.blocks_publication(
    $$UPDATE core.rma_case SET case_type = 'complaint' WHERE rma_case_id = 3001;
      UPDATE mart.fact_rma_line SET case_type = 'complaint' WHERE rma_line_id = 30011;
      SELECT pg_temp.sprawa(93002, 'complaint', 90012, 1, 'refund', date '2026-10-28', 0, -90.00)$$,
    'J-22', 'RT06-02: ten sam przypadek zatrzymuje publikację');
SELECT pg_temp.rejects(
    $$SELECT pg_temp.sprawa(93002, 'complaint', 90012, 1, 'refund', date '2026-10-28', 0, -90.00)$$,
    'za 2 szt. pozycji 90012', 'RT06-03: odstąpienie i reklamacja ze zwrotem jednej sztuki');
SELECT pg_temp.blocks_publication(
    $$SELECT pg_temp.sprawa(93002, 'complaint', 90012, 1, 'refund', date '2026-10-28', 0, -90.00)$$,
    'J-22', 'RT06-03: ten sam przypadek zatrzymuje publikację');
SELECT pg_temp.rejects(
    $$SELECT pg_temp.sprawa(93002, 'withdrawal', 90012, 1, 'refund', date '2026-10-28', 0, -90.00)$$,
    'za 2 szt. pozycji 90012', 'RT06-04: dwa odstąpienia ze zwrotem jednej sztuki');
SELECT pg_temp.blocks_publication(
    $$SELECT pg_temp.sprawa(93002, 'withdrawal', 90012, 1, 'refund', date '2026-10-28', 0, -90.00)$$,
    'B-03', 'RT06-04: dwa odstąpienia zatrzymują publikację');
SELECT pg_temp.publishes(
    $$SELECT pg_temp.sprawa(93004, 'complaint', 90011, 1, 'refund', date '2026-10-26', 1, -45.00);
      SELECT pg_temp.sprawa(93005, 'complaint', 90011, 1, 'refund', date '2026-11-03', 1, -45.00)$$,
    'dwa częściowe zwroty po 1 z 2 szt.: -45 i -45 zł');
SELECT pg_temp.publishes(
    $$UPDATE core.rma_case SET case_type = 'complaint' WHERE rma_case_id = 3001;
      UPDATE core.rma_line SET resolution_code = 'repair', fulfilment_method = 'repair', returned_to_sale_on = NULL
      WHERE rma_line_id = 30011;
      DELETE FROM mart.fact_sales_correction WHERE correction_id = 4001;
      DELETE FROM core.sales_correction WHERE correction_id = 4001;
      UPDATE mart.fact_rma_line SET case_type = 'complaint', resolution_code = 'repair', fulfilment_method = 'repair'
      WHERE rma_line_id = 30011;
      SELECT pg_temp.sprawa(93002, 'withdrawal', 90012, 1, 'refund', date '2026-10-28', 0, -90.00, NULL, TRUE)$$,
    'reklamacja z naprawą, potem zwrot tej samej sztuki: jeden zwrot pieniędzy');
SELECT pg_temp.rejects(
    $$SELECT pg_temp.sprawa(93004, 'complaint', 90011, 1, 'refund', date '2026-10-26', 1, -45.00, NULL, FALSE, 99801);
      SELECT pg_temp.sprawa(93005, 'complaint', 90011, 1, 'refund', date '2026-11-03', 0, -45.00, NULL, FALSE, 99801)$$,
    'ta sama sztuka pozycji 90011', 'dwa zwroty pieniędzy za sztukę T8-SN-1 przy 2 sprzedanych');
SELECT pg_temp.publishes(
    $$SELECT pg_temp.sprawa(93004, 'complaint', 90011, 1, 'refund', date '2026-10-26', 1, -45.00, NULL, FALSE, 99801);
      SELECT pg_temp.sprawa(93005, 'complaint', 90011, 1, 'refund', date '2026-11-03', 1, -45.00, NULL, FALSE, 99802)$$,
    'zwroty dwóch różnych sztuk z numerami seryjnymi');
SELECT pg_temp.publishes(
    $$SELECT pg_temp.sprawa(93004, 'complaint', 90011, 2, NULL, date '2026-10-26', 2);
      SELECT pg_temp.sprawa(93005, 'complaint', 90011, 2, 'rejected', date '2026-11-03', 0)$$,
    'sprawy w toku i odrzucone nie zabierają limitu zwrotów pieniędzy');

\echo '--- DEF-RT07: każda sztuka liczona raz (TC-53)'
SELECT pg_temp.blocks_publication(
    $$SELECT pg_temp.sprawa(93002, 'complaint', 90012, 1, 'repair', date '2026-10-28', 1)$$,
    'J-23', 'RT07-01: dwie sprawy jednej sztuki, obie z counted_quantity 1');
SELECT pg_temp.publishes(
    $$SELECT pg_temp.sprawa(93002, 'complaint', 90012, 1, 'repair', date '2026-10-28', 0)$$,
    'RT07-02: druga sprawa tej samej sztuki z counted_quantity 0');
SELECT pg_temp.blocks_publication(
    $$SELECT pg_temp.sprawa(93004, 'complaint', 90011, 1, 'repair', date '2026-10-26', 1, NULL, NULL, FALSE, 99801);
      SELECT pg_temp.sprawa(93005, 'complaint', 90011, 1, 'replacement', date '2026-11-03', 1, NULL, NULL, FALSE, 99801)$$,
    'J-23', 'ta sama sztuka seryjna liczona dwa razy, choć pozycja ma 2 szt.');
SELECT pg_temp.publishes(
    $$SELECT pg_temp.sprawa(93004, 'complaint', 90011, 1, 'repair', date '2026-10-26', 1, NULL, NULL, FALSE, 99801);
      SELECT pg_temp.sprawa(93005, 'complaint', 90011, 1, 'replacement', date '2026-11-03', 0, NULL, NULL, FALSE, 99801)$$,
    'sztuka seryjna: liczy się tylko pierwsza sprawa');
SELECT pg_temp.blocks_publication(
    $$SELECT pg_temp.korekta_platnosci_3001(10.00, -10.00);
      UPDATE mart.fact_rma_line SET counted_quantity = 1 WHERE rma_line_id = 30011$$,
    'J-23', 'korekta płatności liczona jako zwrot sztuki');

\echo '--- DEF-RT08: komplet faktu RMA (TC-54)'
SELECT pg_temp.blocks_publication($$DELETE FROM mart.fact_rma_line WHERE rma_line_id = 30011$$,
    'J-24', 'RT08-01: pozycja sprawy z core bez wiersza w fact_rma_line');
SELECT pg_temp.blocks_publication(
    $$SELECT pg_temp.sprawa(93002, 'complaint', 90012, 1, 'repair', date '2026-10-28', 0);
      DELETE FROM core.rma_line WHERE rma_line_id = 930021$$,
    'J-24', 'wiersz fact_rma_line bez pozycji sprawy w core');
SELECT pg_temp.blocks_publication($$UPDATE mart.fact_rma_line SET case_type = 'complaint' WHERE rma_line_id = 30011$$,
    'J-24', 'inny rodzaj sprawy w mart');
SELECT pg_temp.blocks_publication($$UPDATE mart.fact_rma_line SET order_line_id = 90011 WHERE rma_line_id = 30011$$,
    'J-24', 'inna pozycja sprzedaży w mart');
SELECT pg_temp.blocks_publication($$UPDATE mart.fact_rma_line SET resolution_code = NULL WHERE rma_line_id = 30011$$,
    'J-24', 'inne rozstrzygnięcie w mart');
SELECT pg_temp.blocks_publication($$UPDATE mart.fact_rma_line SET report_date_key = 20261021 WHERE rma_line_id = 30011$$,
    'J-24', 'inny dzień zgłoszenia w mart');

\echo '--- Stan po wszystkich próbach'
SELECT pg_temp.clean('dane demo po wszystkich próbach: 0 naruszeń');

\echo 'Test e7_08 zakończony: wszystkie sprawdzenia OK'
ROLLBACK;

-- Limit paczek i zwrotów pilnuje blokada wiersza pozycji, która chroni tylko transakcje READ COMMITTED. Przy innym
-- poziomie izolacji zapis paczki albo korekty sprzedaży jest odrzucany (sprawdzone na dwóch sesjach, dokument 07).
\echo '--- Zapis paczek i korekt tylko przy READ COMMITTED (B-04, FR-08)'
BEGIN;
SET LOCAL transaction_isolation TO 'repeatable read';
DO $$
BEGIN
    BEGIN
        INSERT INTO core.shipment_line (shipment_id, order_line_id, quantity) VALUES (1801, 90031, 1);
        RAISE EXCEPTION 'BŁĄD: paczka zapisana przy REPEATABLE READ';
    EXCEPTION WHEN object_not_in_prerequisite_state THEN
        NULL;
    END;
    BEGIN
        UPDATE core.sales_correction SET net_amount_pln = net_amount_pln WHERE correction_id = 4001;
        SET CONSTRAINTS ALL IMMEDIATE;
        RAISE EXCEPTION 'BŁĄD: korekta sprzedaży zapisana przy REPEATABLE READ';
    EXCEPTION WHEN object_not_in_prerequisite_state THEN
        NULL;
    END;
END $$;
SELECT 'OK   paczka i korekta przy REPEATABLE READ odrzucone' AS expect;
ROLLBACK;
BEGIN;
SET LOCAL transaction_isolation TO 'serializable';
DO $$
BEGIN
    INSERT INTO core.shipment_line (shipment_id, order_line_id, quantity) VALUES (1801, 90031, 1);
    RAISE EXCEPTION 'BŁĄD: paczka zapisana przy SERIALIZABLE';
EXCEPTION WHEN object_not_in_prerequisite_state THEN
    NULL;
END $$;
SELECT 'OK   paczka przy SERIALIZABLE odrzucona' AS expect;
ROLLBACK;
