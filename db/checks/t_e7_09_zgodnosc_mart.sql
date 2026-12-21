-- Etap 7, test 9: zgodność każdej tabeli mart z core (migracja 011, kontrole J-23–J-38).
-- Każdy przypadek psuje jedną rzecz w danych demo, sprawdza, że właściwa kontrola ją wykrywa, i cofa zmianę.
-- Dodatkowo funkcje terminowości wysyłki (FR-21): granica 14:00, weekend, święto i strefa czasu.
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

\echo '--- Dane demo'
SELECT pg_temp.expect(count(*) = 43 AND sum(violations) = 0, 'dane demo: 43 kontrole, 0 naruszeń') FROM core.quality_check();

\echo '--- Terminowość: dzień wysyłki i dni robocze (FR-21)'
SELECT pg_temp.expect(core.required_ship_day('2026-10-15 14:00:59+02') = date '2026-10-15',
                      'płatność w czwartek o 14:00: wysyłka tego dnia');
SELECT pg_temp.expect(core.required_ship_day('2026-10-15 14:01+02') = date '2026-10-16',
                      'płatność w czwartek o 14:01: wysyłka w piątek');
SELECT pg_temp.expect(core.required_ship_day('2026-10-15 12:00+00') = date '2026-10-15',
                      'płatność 12:00 UTC to 14:00 w Warszawie: wysyłka tego dnia');
SELECT pg_temp.expect(core.required_ship_day('2026-10-16 15:00+02') = date '2026-10-19',
                      'płatność w piątek po 14:00: wysyłka w poniedziałek');
SELECT pg_temp.expect(core.required_ship_day('2026-10-17 10:00+02') = date '2026-10-19',
                      'płatność w sobotę rano: wysyłka w poniedziałek');
SELECT pg_temp.expect(core.required_ship_day('2026-11-10 16:00+01') = date '2026-11-12',
                      'płatność 10.11 po 14:00: 11.11 to święto, wysyłka 12.11');
SELECT pg_temp.expect(core.required_ship_day(NULL) IS NULL, 'zamówienie bez płatności: brak wymaganego dnia');
SELECT pg_temp.expect(core.working_days_between(date '2026-10-16', date '2026-10-19') = 1,
                      'nadanie w piątek, doręczenie w poniedziałek: 1 dzień roboczy w drodze');
SELECT pg_temp.expect(core.working_days_between(date '2026-11-10', date '2026-11-12') = 1,
                      'nadanie 10.11, doręczenie 12.11: święto 11.11 się nie liczy');
SELECT pg_temp.expect(core.working_days_between(date '2026-10-16', NULL) IS NULL, 'paczka niedoręczona: brak liczby dni');

\echo '--- Sprzedaż w mart wiersz po wierszu (J-25, J-26)'
SELECT pg_temp.finds('J-25', $$DELETE FROM mart.fact_sales_line WHERE order_line_id = 90012$$,
    'opłacona pozycja bez wiersza w mart');
SELECT pg_temp.finds('J-25',
    $$INSERT INTO mart.fact_sales_line (order_line_id, order_id, order_number, sale_date_key, order_date_key, product_key,
                                        customer_key, channel_key, campaign_key, promotion_key, is_first_order, quantity,
                                        gross_value_pln, product_discount_pln, basket_discount_pln, line_net_pln,
                                        unit_cost_pln, cogs_pln, cost_status, commission_pln, shipment_cost_pln, run_id)
      SELECT 90021, 9002, 'SKL-000124', -1, 20261020, 1201, -1, 101, -1, -1, FALSE, 1, 100, 0, 0, 100, 60, 60,
             'pełny', NULL, NULL, 1$$,
    'pozycja zamówienia anulowanego przed płatnością w mart');
SELECT pg_temp.finds('J-25',
    $$UPDATE mart.fact_sales_line SET basket_discount_pln = 20.00, line_net_pln = 80.00 WHERE order_line_id = 90011;
      UPDATE mart.fact_sales_line SET basket_discount_pln = 0.00, line_net_pln = 100.00 WHERE order_line_id = 90012$$,
    'rabat koszykowy przesunięty między pozycjami, suma sprzedaży bez zmian (J-08 tego nie widzi)');
SELECT pg_temp.finds('J-25', $$UPDATE mart.fact_sales_line SET quantity = 1 WHERE order_line_id = 90011$$,
    'inna ilość w mart');
SELECT pg_temp.finds('J-25', $$UPDATE mart.fact_sales_line SET product_discount_pln = 5.00, basket_discount_pln = 5.00 WHERE order_line_id = 90011$$,
    'rabat koszykowy pokazany po części jako produktowy, wartość netto bez zmian');
SELECT pg_temp.finds('J-25', $$UPDATE mart.fact_sales_line SET cogs_pln = 61.00 WHERE order_line_id = 90011$$,
    'koszt sprzedaży inny niż ilość razy koszt jednostkowy');
SELECT pg_temp.finds('J-25', $$UPDATE mart.fact_sales_line SET cost_status = 'pełny' WHERE order_line_id = 90032$$,
    'koszt niepełny pokazany jako pełny');
SELECT pg_temp.finds('J-25', $$UPDATE mart.fact_sales_line SET channel_key = 102 WHERE order_line_id = 90011$$,
    'inny kanał pozycji');
SELECT pg_temp.finds('J-25', $$UPDATE mart.fact_sales_line SET is_first_order = TRUE WHERE order_line_id = 90031$$,
    'drugie zamówienie klienta oznaczone jako pierwsze (FR-15)');
SELECT pg_temp.finds('J-26',
    $$UPDATE mart.fact_sales_line SET shipment_cost_pln = 11.00 WHERE order_line_id = 90011;
      UPDATE mart.fact_sales_line SET shipment_cost_pln = 11.00 WHERE order_line_id = 90012$$,
    'koszt paczek przesunięty między pozycjami, suma bez zmian (J-10 tego nie widzi)');
SELECT pg_temp.finds('J-26', $$UPDATE mart.fact_sales_line SET shipment_cost_pln = 5.00 WHERE order_line_id = 90031$$,
    'koszt paczek na pozycji bez paczki');

\echo '--- Zamówienia (J-27)'
SELECT pg_temp.finds('J-27', $$UPDATE mart.fact_order SET is_cancelled_before_payment = FALSE WHERE order_id = 9002$$,
    'zamówienie anulowane przed płatnością bez flagi');
SELECT pg_temp.finds('J-27', $$UPDATE mart.fact_order SET customer_key = 5011 WHERE order_id = 9003$$,
    'zamówienie z 5.11 z wersją klienta B2C sprzed 1.11');
SELECT pg_temp.finds('J-27', $$UPDATE mart.fact_order SET channel_key = 101 WHERE order_id = 9003$$,
    'zamówienie marketplace w kanale sklepu');
SELECT pg_temp.finds('J-27', $$UPDATE mart.fact_order SET order_type = 'exchange' WHERE order_id = 9001$$,
    'sprzedaż oznaczona jako wymiana');

\echo '--- Paczki (J-28)'
SELECT pg_temp.finds('J-28', $$DELETE FROM mart.fact_shipment WHERE shipment_id = 1802$$, 'paczka bez wiersza w mart');
SELECT pg_temp.finds('J-28', $$UPDATE mart.fact_shipment SET shipped_by_cutoff = TRUE WHERE shipment_id = 1802$$,
    'paczka wysłana dzień po wymaganym dniu oznaczona jako na czas');
SELECT pg_temp.finds('J-28', $$UPDATE mart.fact_shipment SET is_on_time = FALSE WHERE shipment_id = 1801$$,
    'doręczenie przed obiecanym terminem oznaczone jako spóźnione');
SELECT pg_temp.finds('J-28', $$UPDATE mart.fact_shipment SET working_days_to_delivery = 2 WHERE shipment_id = 1801$$,
    'zła liczba dni roboczych w drodze');
SELECT pg_temp.finds('J-28', $$UPDATE mart.fact_shipment SET units = 1 WHERE shipment_id = 1801$$,
    'liczba sztuk inna niż w pozycjach paczki');
SELECT pg_temp.finds('J-28', $$UPDATE mart.fact_shipment SET carrier_key = 1702 WHERE shipment_id = 1801$$,
    'inny przewoźnik');
SELECT pg_temp.finds('J-28',
    $$UPDATE core.shipment SET delivered_at = NULL WHERE shipment_id = 1802$$,
    'paczka niedoręczona w core, a w mart z dniem doręczenia');

\echo '--- Przyjęcia, stany i pliki stanów (J-29, J-30)'
SELECT pg_temp.finds('J-29', $$DELETE FROM mart.fact_goods_receipt WHERE receipt_id = 1604$$, 'przyjęcie bez wiersza w mart');
SELECT pg_temp.finds('J-29', $$UPDATE mart.fact_goods_receipt SET product_key = 1101 WHERE receipt_id = 1604$$,
    'przyjęcie z 15.10 z wersją produktu ważną do 14.10');
SELECT pg_temp.finds('J-29', $$UPDATE mart.fact_goods_receipt SET quantity = 9 WHERE receipt_id = 1604$$, 'inna ilość');
SELECT pg_temp.finds('J-30', $$UPDATE mart.fact_stock_daily SET qty_reserved = 3 WHERE date_key = 20261015$$,
    'inna rezerwacja w migawce');
SELECT pg_temp.finds('J-30', $$UPDATE mart.fact_stock_daily SET stock_value_pln = 300.00 WHERE date_key = 20261015$$,
    'wartość zapasu inna niż stan razy koszt wersji');
SELECT pg_temp.finds('J-30', $$UPDATE mart.fact_stock_daily SET is_available = FALSE WHERE date_key = 20261015$$,
    'dostępność niezgodna z polami składowymi (RZ-06)');
SELECT pg_temp.finds('J-30', $$DELETE FROM mart.fact_stock_daily WHERE date_key = 20261015$$,
    'wiersz pliku stanów bez wiersza migawki');
SELECT pg_temp.finds('J-30',
    $$UPDATE mart.fact_stock_file SET file_status = 'brak', row_count = NULL, missing_rows = NULL
      WHERE date_key = 20261015 AND warehouse_key = 901$$,
    'plik W1 dostarczony, a w mart „brak”');
SELECT pg_temp.finds('J-30', $$DELETE FROM mart.fact_stock_file WHERE warehouse_key = 902$$,
    'dzień bez wiersza magazynu W2 (raport pokazałby zero zamiast „brak danych”)');

\echo '--- Sesje, lejek, koszyki (J-31, J-32, J-33)'
SELECT pg_temp.finds('J-31', $$DELETE FROM mart.fact_web_session WHERE session_id = 7002$$, 'sesja bez zgody zgubiona w mart');
SELECT pg_temp.finds('J-31', $$UPDATE mart.fact_web_session SET campaign_key = 801 WHERE session_id = 7002$$,
    'sesja bez zgody przypisana do kampanii (NFR-05)');
SELECT pg_temp.finds('J-31', $$UPDATE mart.fact_web_session SET reached_checkout = FALSE WHERE session_id = 7001$$,
    'etap lejka inny niż w zdarzeniach');
SELECT pg_temp.finds('J-31', $$UPDATE mart.fact_web_session SET event_count = 4 WHERE session_id = 7001$$,
    'inna liczba zdarzeń');
SELECT pg_temp.finds('J-32', $$UPDATE mart.fact_product_funnel_daily SET product_views = 2 WHERE product_key = 1101$$,
    'inna liczba wyświetleń karty');
SELECT pg_temp.finds('J-32', $$UPDATE mart.fact_product_funnel_daily SET purchased_lines = 2 WHERE product_key = 1201$$,
    'zakupy policzone w sztukach albo podwójnie');
SELECT pg_temp.finds('J-32',
    $$INSERT INTO core.web_event (source_event_id, session_id, event_type, event_at, sku_id, has_consent)
      VALUES ('T9-E1', 7001, 'product_view', '2026-10-14 23:36+02', 203, TRUE)$$,
    'wyświetlenie karty ze zgodą bez wiersza w lejku');
INSERT INTO core.web_event (source_event_id, session_id, event_type, event_at, sku_id, has_consent)
VALUES ('T9-E2', 7002, 'product_view', '2026-10-20 17:55+02', 203, FALSE);
SELECT pg_temp.expect(NOT EXISTS (SELECT 1 FROM core.quality_check() WHERE rule_code = 'J-32' AND violations > 0),
                      'wyświetlenie bez zgody nie trafia do lejka, więc lejek bez wiersza jest zgodny (NFR-05)');
DELETE FROM core.web_event WHERE source_event_id = 'T9-E2';
SELECT pg_temp.finds('J-33', $$UPDATE mart.fact_cart SET is_converted = FALSE, is_abandoned = TRUE WHERE cart_id = 7101$$,
    'koszyk z zamówieniem po 10 min oznaczony jako porzucony');
SELECT pg_temp.finds('J-33', $$UPDATE core.cart SET created_at = '2026-10-13 23:00+02' WHERE cart_id = 7101;
      UPDATE mart.fact_cart SET created_date_key = 20261013 WHERE cart_id = 7101$$,
    'zamówienie ponad 24 h po koszyku, a w mart koszyk zamieniony (R-09)');

\echo '--- Koszty kampanii, plan, wymiary (J-34, J-35, J-36)'
SELECT pg_temp.finds('J-34', $$UPDATE mart.fact_campaign_cost SET cost_net_pln = 40.00 WHERE date_key = 20261014$$,
    'inny koszt kampanii');
SELECT pg_temp.finds('J-34', $$DELETE FROM mart.fact_campaign_cost WHERE date_key = 20261015$$, 'dzień kosztu zgubiony w mart');
SELECT pg_temp.finds('J-35', $$UPDATE mart.fact_sales_plan SET net_plan_pln = 1 WHERE channel_key = 0$$,
    'inny plan całej firmy');
SELECT pg_temp.finds('J-35', $$UPDATE mart.fact_sales_plan SET channel_key = 102 WHERE channel_key = 101$$,
    'plan sklepu przypisany do marketplace');
SELECT pg_temp.finds('J-36', $$UPDATE mart.dim_customer SET segment = 'B2B' WHERE customer_key = 5011$$,
    'wersja klienta z segmentem innym niż w core');
SELECT pg_temp.finds('J-36', $$UPDATE mart.dim_product SET unit_cost_pln = 31.00 WHERE product_key = 1101$$,
    'wersja produktu z kosztem innym niż w core');
SELECT pg_temp.finds('J-36',
    $$UPDATE mart.dim_customer SET valid_from = date '2026-11-03' WHERE customer_key = 5012;
      UPDATE mart.dim_customer SET valid_to = date '2026-11-02' WHERE customer_key = 5011$$,
    'wersja B2C trwa po zmianie segmentu na B2B 1.11');

\echo '--- Braki w pliku stanów (J-30)'
SELECT pg_temp.finds('J-30', $$UPDATE mart.fact_stock_file SET missing_rows = 0 WHERE date_key = 20261015 AND warehouse_key = 901$$,
    'brak wiersza SKU B w pliku W1 niepoliczony w missing_rows');
SELECT pg_temp.finds('J-30', $$UPDATE mart.fact_stock_file SET missing_rows = 0 WHERE date_key = 20261015 AND warehouse_key = 902$$,
    'plik, który nie przyszedł, z liczbą braków');
SELECT pg_temp.finds('J-30',
    $$INSERT INTO staging.reject_log (run_id, load_file_id, step, source_system, table_name, record_key, kind, reason_code,
                                      reason_text)
      VALUES (1, 2, 'transform', 'erp', 'erp_stock', '2026-10-15|W1|SKU-C', 'odrzucenie', 'B-05',
              'w pliku stanów brakuje wiersza aktywnego SKU')$$,
    'drugi brak w rejestrze odrzuceń, a missing_rows dalej 1');

\echo '--- Wersje i atrybuty wymiarów (J-36)'
SELECT pg_temp.finds('J-36', $$UPDATE mart.dim_customer SET valid_from = date '2026-02-01' WHERE customer_key = 5011$$,
    'wersja klienta zaczyna się później niż wersja segmentu w core');
SELECT pg_temp.finds('J-36', $$UPDATE mart.dim_customer SET city = 'Warszawa' WHERE customer_key = 5012$$,
    'miasto klienta inne niż w core');
SELECT pg_temp.finds('J-36',
    $$INSERT INTO core.sku_cost_version (sku_id, valid_from, valid_to, is_current, unit_cost_pln, is_complete)
      VALUES (202, date '2026-07-01', date '2026-07-31', FALSE, 58.00, TRUE)$$,
    'wersja kosztu SKU B z lipca bez wersji produktu w mart');
SELECT pg_temp.finds('J-36', $$UPDATE mart.dim_product SET category_name = 'Słuchawki', subcategory_name = NULL
                               WHERE sku_id = 201$$,
    'podkategoria pokazana jako kategoria główna');
SELECT pg_temp.finds('J-36', $$UPDATE mart.dim_product SET is_active = FALSE WHERE sku_id = 202$$,
    'aktywny SKU pokazany jako wycofany');

\echo '--- Słowniki, kalendarz i rekordy specjalne (J-37)'
SELECT pg_temp.finds('J-37', $$UPDATE mart.dim_channel SET channel_name = 'Allegro' WHERE channel_code = 'MARKETPLACE'$$,
    'nazwa kanału inna niż w core');
SELECT pg_temp.finds('J-37', $$UPDATE mart.dim_date SET is_holiday = FALSE, is_working_day = TRUE WHERE date_key = 20261111$$,
    'święto 11.11 jako dzień roboczy w kalendarzu raportu');
SELECT pg_temp.finds('J-37', $$INSERT INTO core.warehouse (warehouse_id, warehouse_code, warehouse_name)
                               VALUES (903, 'W3', 'Magazyn demo W3')$$,
    'nowy magazyn z core bez wiersza wymiaru');
SELECT pg_temp.finds('J-37', $$UPDATE mart.dim_return_reason SET is_quality = TRUE WHERE reason_code = 'ZMIANA-ZDANIA'$$,
    'zmiana zdania liczona jako przyczyna jakościowa');
SELECT pg_temp.finds('J-37',
    $$UPDATE mart.dim_campaign SET campaign_name = 'Nieprzypisane (brak sesji lub zgody)' WHERE campaign_key = -1$$,
    'kampania -1 opisana bez nieznanego kodu (RZ-03)');
SELECT pg_temp.finds('J-37', $$UPDATE mart.dim_customer SET segment = 'B2C' WHERE customer_key = -1$$,
    'klient nieustalony z segmentem');
SELECT pg_temp.finds('J-37', $$UPDATE mart.dim_channel SET channel_name = 'Razem' WHERE channel_key = 0$$,
    'zmieniony rekord specjalny „Cała firma”');

\echo '--- Wyjaśnienie rozbieżności ze źródłem (J-38)'
SELECT pg_temp.finds('J-38', $$UPDATE mart.fact_source_reconciliation SET reported_amount_pln = 90.00, difference_pln = 110.00$$,
    'kwota raportu inna niż sprzedaż zamówienia w mart');
SELECT pg_temp.finds('J-38', $$UPDATE mart.fact_source_reconciliation SET month_date_key = 20261001$$,
    'zamówienie z listopada w październiku');
SELECT pg_temp.finds('J-38', $$UPDATE mart.fact_source_reconciliation SET channel_key = 101$$,
    'zamówienie marketplace w kanale sklepu');
SELECT pg_temp.finds('J-38', $$UPDATE mart.fact_source_reconciliation SET reason_code = 'T-04'$$,
    'przyczyna z rejestru odrzuceń bez wpisu dla tego rekordu');
SELECT pg_temp.finds('J-38', $$UPDATE mart.fact_source_reconciliation SET run_id = 2$$,
    'wiersz wyjaśnienia z innego przebiegu niż plik i wpis w rejestrze');
SELECT pg_temp.finds('J-38',
    $$UPDATE mart.fact_source_reconciliation SET reason_code = 'RZ-07', reported_amount_pln = 150.00, difference_pln = 50.00$$,
    'różnica sumy pozycji (RZ-07) z kwotą raportu inną niż sprzedaż zamówienia');
SELECT pg_temp.finds('J-38', $$UPDATE mart.fact_source_reconciliation SET record_type = 'korekta'$$,
    'zamówienie opisane jako korekta');
SELECT pg_temp.finds('J-38', $$UPDATE mart.fact_source_reconciliation SET row_no = 3$$,
    'wiersz spoza pliku (plik ma 2 wiersze)');
SELECT pg_temp.finds('J-38',
    $$INSERT INTO mart.fact_source_reconciliation (month_date_key, channel_key, record_type, source_record_id,
                                                   source_amount_pln, reported_amount_pln, difference_pln, reason_code,
                                                   reason_text, run_id, load_file_id, row_no)
      SELECT month_date_key, channel_key, record_type, source_record_id, source_amount_pln, reported_amount_pln,
             difference_pln, reason_code, reason_text, run_id, load_file_id, 1
      FROM mart.fact_source_reconciliation$$,
    'ten sam rekord źródłowy dwa razy w jednym przebiegu');

\echo '--- Fakt RMA: liczenie sztuk i pozostałe kolumny (J-23, J-24)'
SELECT pg_temp.finds('J-23', $$UPDATE mart.fact_rma_line SET counted_quantity = 0 WHERE rma_line_id = 30011$$,
    'zwrot jedynej sztuki niepoliczony we wskaźniku');
SELECT pg_temp.finds('J-24', $$UPDATE mart.fact_rma_line SET sale_date_key = 20261014 WHERE rma_line_id = 30011$$,
    'dzień sprzedaży z dnia złożenia zamiast pierwszej płatności (okna 45 i 90 dni)');
SELECT pg_temp.finds('J-24', $$UPDATE mart.fact_rma_line SET days_since_sale = 6 WHERE rma_line_id = 30011$$,
    'zła liczba dni od sprzedaży');
SELECT pg_temp.finds('J-24', $$UPDATE mart.fact_rma_line SET verify_date_key = 20261023 WHERE rma_line_id = 30011$$,
    'inny dzień weryfikacji');
SELECT pg_temp.finds('J-24', $$UPDATE mart.fact_rma_line SET original_net_value_pln = 100.00 WHERE rma_line_id = 30011$$,
    'wartość pierwotna przed rabatem koszykowym');
SELECT pg_temp.finds('J-24', $$UPDATE mart.fact_rma_line SET product_key = 1101 WHERE rma_line_id = 30011$$,
    'inny produkt niż w pierwotnej sprzedaży');

\echo '--- Stan po wszystkich próbach'
SELECT pg_temp.expect(sum(violations) = 0, 'dane demo po wszystkich próbach: 0 naruszeń') FROM core.quality_check();

\echo 'Test e7_09 zakończony: wszystkie sprawdzenia OK'
ROLLBACK;
