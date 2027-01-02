-- GB-16: zapytania kontrolne importu do staging (tylko odczyt, bez PII).
-- Uruchomienie na bazie testowej po imporcie, rolą gb_transform (czyta staging, core i mart):
--   $env:PGOPTIONS = '-c role=gb_transform'
--   psql -X -w -P pager=off -f etl/tests/verify_gb16.sql
-- Każde zapytanie ma w komentarzu wynik oczekiwany dla poprawnego importu.

\echo '== K1. Dostawy per generator (oczekiwane: GB-10 3 dni, GB-11 731 dni dla pełnych danych)'
SELECT
    d.generator,
    d.generator_version,
    d.seed,
    count(*) AS dostawy,
    min(d.data_date) AS od,
    max(d.data_date) AS do,
    bool_and(d.is_synthetic) AS syntetyczne
FROM staging.delivery AS d
GROUP BY d.generator, d.generator_version, d.seed
ORDER BY d.generator;

\echo '== K2. Przebiegi per źródło i status (oczekiwane: brak running)'
SELECT
    r.source_system,
    r.status,
    count(*) AS przebiegi,
    count(*) FILTER (WHERE r.finished_at IS NULL) AS bez_konca
FROM staging.load_run AS r
GROUP BY r.source_system, r.status
ORDER BY r.source_system, r.status;

\echo '== K3. Mapowanie plików na dostawy i tabele (pliki, wiersze z manifestu, zakresy)'
SELECT
    d.generator,
    f.source_system,
    regexp_replace(f.file_name, 'stock_[^/]+[.]csv$', 'stock_<kod>.csv') AS plik,
    count(*) AS pliki,
    sum(f.row_count) AS wiersze_manifestu,
    count(DISTINCT f.scope_code) FILTER (WHERE f.scope_code <> '') AS zakresy
FROM staging.load_file AS f
INNER JOIN staging.delivery AS d ON f.delivery_id = d.delivery_id
GROUP BY d.generator, f.source_system, plik
ORDER BY d.generator, f.source_system, plik;

\echo '== K4. Rozliczenie load_count: odczytane = przyjęte + odrzucone (oczekiwane: niezgodne = 0)'
SELECT
    c.table_name,
    sum(c.rows_read) AS odczytane,
    sum(c.rows_accepted) AS przyjete,
    sum(c.rows_rejected) AS odrzucone,
    count(*) FILTER (WHERE c.rows_read <> c.rows_accepted + c.rows_rejected) AS niezgodne
FROM staging.load_count AS c
WHERE c.step = 'import'
GROUP BY c.table_name
ORDER BY c.table_name;

\echo '== K5. Przyjęte w load_count = wiersze w tabeli staging (oczekiwane: roznica = 0)'
WITH staged AS (
    SELECT
        t.table_name::text AS table_name,
        (xpath('/row/n/text()', query_to_xml(
            format('SELECT count(*) AS n FROM staging.%I', t.table_name), false, true, ''
        )))[1]::text::bigint AS wiersze
    FROM information_schema.tables AS t
    WHERE t.table_schema = 'staging'
        AND t.table_name NOT IN ('load_run', 'delivery', 'load_file', 'load_count', 'reject_log')
)

SELECT
    s.table_name,
    s.wiersze,
    coalesce(sum(c.rows_accepted), 0) AS przyjete,
    s.wiersze - coalesce(sum(c.rows_accepted), 0) AS roznica
FROM staged AS s
LEFT JOIN staging.load_count AS c ON s.table_name = c.table_name AND c.step = 'import'
GROUP BY s.table_name, s.wiersze
ORDER BY s.table_name;

\echo '== K6. Kody odrzuceń importu (tylko T-01..T-07, step=import, kind=odrzucenie)'
SELECT
    l.source_system,
    l.table_name,
    l.reason_code,
    count(*) AS rekordy,
    count(*) FILTER (WHERE l.load_file_id IS NULL) AS bez_pliku
FROM staging.reject_log AS l
GROUP BY l.source_system, l.table_name, l.reason_code
ORDER BY l.source_system, l.table_name, l.reason_code;

\echo '== K7. Brak duplikacji: manifest i plik najwyżej raz (oczekiwane: 0, 0)'
SELECT
    (
        SELECT count(*) FROM (
            SELECT d.manifest_hash FROM staging.delivery AS d
            GROUP BY d.manifest_hash HAVING count(*) > 1
        ) AS x
    ) AS powtorzone_manifesty,
    (
        SELECT count(*) FROM (
            SELECT f.source_system, f.file_hash FROM staging.load_file AS f
            GROUP BY f.source_system, f.file_hash HAVING count(*) > 1
        ) AS y
    ) AS powtorzone_pliki;

\echo '== K8. Rollback: nieudane przebiegi bez zatwierdzonych plików i liczności (oczekiwane: 0, 0, 0)'
SELECT
    count(f.load_file_id) AS pliki_failed,
    count(c.run_id) AS licznosci_failed,
    count(d.delivery_id) AS dostawy_failed
FROM staging.load_run AS r
LEFT JOIN staging.load_file AS f ON r.run_id = f.run_id
LEFT JOIN staging.load_count AS c ON r.run_id = c.run_id
LEFT JOIN staging.delivery AS d ON r.run_id = d.run_id
WHERE r.status = 'failed';

\echo '== K9. Metadane magazynowe: pliki stanów per magazyn (dni, wiersze, kod wiersza = scope_code)'
SELECT
    f.scope_code AS magazyn,
    count(*) AS pliki,
    count(DISTINCT f.data_date) AS dni,
    sum(f.row_count) AS wiersze_manifestu,
    (
        SELECT count(*) FROM staging.erp_stock AS s
        INNER JOIN staging.load_file AS g ON s.load_file_id = g.load_file_id
        WHERE g.scope_code = f.scope_code
            AND (s.warehouse_code <> g.scope_code OR s.snapshot_date <> g.data_date::text)
    ) AS niezgodne_wiersze
FROM staging.load_file AS f
WHERE f.file_name LIKE 'erp/stock\_%'
GROUP BY f.scope_code
ORDER BY f.scope_code;

\echo '== K10. Powiązania run_id i load_file_id wierszy staging (oczekiwane: niezgodne = 0)'
SELECT
    t.table_name,
    (xpath('/row/n/text()', query_to_xml(format(
        'SELECT count(*) AS n FROM staging.%I AS s JOIN staging.load_file AS f '
        'USING (load_file_id) WHERE s.run_id <> f.run_id', t.table_name
    ), false, true, '')))[1]::text::bigint AS niezgodne
FROM information_schema.tables AS t
WHERE t.table_schema = 'staging'
    AND t.table_name NOT IN ('load_run', 'delivery', 'load_file', 'load_count', 'reject_log')
ORDER BY t.table_name;

\echo '== K11. Przypadki kontrolne: ta sama dostawa, plik (z magazynem), przebieg, klucz i kod'
-- Jeden wiersz na przypadek z control_cases.csv. Dopasowanie wyłącznie do pliku tej
-- samej dostawy o nazwie <źródło>/<plik> (dla stanów nazwa zawiera kod magazynu, czyli
-- scope_code), do jego przebiegu i do klucza naturalnego. Ocena według kodu:
--   T-xx  : odrzucenie tym kodem, brak innych odrzuceń klucza, 0 wierszy w staging;
--   B-05  : wiersza nie ma w staging i nie ma odrzucenia (oczekiwana nieobecność);
--   RZ-08 : identyczne powtórzenie przyjęte, co najmniej 2 wiersze w staging;
--   inne B/RZ : wiersz w staging, bez odrzucenia technicznego (sprawdza transformacja).
-- NIEOCENIONY: plik pominięty jako identyczny albo nieobecny w tej dostawie.
WITH
-- BEGIN contract (generowane: python -m etl.tests.sqlcheck)
    contract (source_system, file_regex, table_name, key_columns) AS (
        VALUES
        ('ads', '^campaign_costs\.csv$', 'ads_campaign_costs', ARRAY['cost_date', 'campaign_code']),
        ('ads', '^campaigns\.csv$', 'ads_campaigns', ARRAY['campaign_code']),
        ('carrier', '^carriers\.csv$', 'carrier_carriers', ARRAY['carrier_code']),
        ('carrier', '^shipment_status\.jsonl$', 'carrier_shipment_status', ARRAY['shipment_id', 'response_at']),
        ('erp', '^brands\.csv$', 'erp_brands', ARRAY['brand_code']),
        ('erp', '^bundle_components\.csv$', 'erp_bundle_components', ARRAY['bundle_sku_code', 'component_sku_code']),
        ('erp', '^categories\.csv$', 'erp_categories', ARRAY['category_code']),
        ('erp', '^goods_receipts\.csv$', 'erp_goods_receipts', ARRAY['receipt_id']),
        ('erp', '^item_units\.csv$', 'erp_item_units', ARRAY['sku_code', 'serial_number']),
        ('erp', '^products\.csv$', 'erp_products', ARRAY['product_code']),
        ('erp', '^shipment_lines\.csv$', 'erp_shipment_lines', ARRAY['shipment_id', 'line_no']),
        ('erp', '^shipments\.csv$', 'erp_shipments', ARRAY['shipment_id']),
        ('erp', '^sku_ean\.csv$', 'erp_sku_ean', ARRAY['ean']),
        ('erp', '^skus\.csv$', 'erp_skus', ARRAY['sku_code']),
        ('erp', '^stock_[A-Za-z0-9_-]{1,40}\.csv$', 'erp_stock', ARRAY['snapshot_date', 'warehouse_code', 'sku_code']),
        ('erp', '^warehouses\.csv$', 'erp_warehouses', ARRAY['warehouse_code']),
        ('marketplace', '^customers\.csv$', 'marketplace_customers', ARRAY['customer_ref']),
        ('marketplace', '^offers\.csv$', 'marketplace_offers', ARRAY['offer_code']),
        ('marketplace', '^order_lines\.csv$', 'marketplace_order_lines', ARRAY['order_number', 'line_no']),
        ('marketplace', '^order_status_history\.csv$', 'marketplace_order_status_history', ARRAY['order_number', 'status_code', 'changed_at']),
        ('marketplace', '^orders\.csv$', 'marketplace_orders', ARRAY['order_number']),
        ('marketplace', '^payments\.csv$', 'marketplace_payments', ARRAY['payment_id']),
        ('marketplace', '^prices\.csv$', 'marketplace_prices', ARRAY['offer_code', 'valid_from']),
        ('marketplace', '^promotions\.csv$', 'marketplace_promotions', ARRAY['promotion_code']),
        ('plan', '^sales_plan\.csv$', 'plan_sales_plan', ARRAY['plan_month', 'channel_code', 'plan_version']),
        ('rma', '^case_lines\.csv$', 'rma_case_lines', ARRAY['channel_code', 'case_number', 'line_no']),
        ('rma', '^case_status_history\.csv$', 'rma_case_status_history', ARRAY['channel_code', 'case_number', 'status_code', 'changed_at']),
        ('rma', '^cases\.csv$', 'rma_cases', ARRAY['channel_code', 'case_number']),
        ('rma', '^reason_codes\.csv$', 'rma_reason_codes', ARRAY['source_system', 'source_code']),
        ('shop', '^customers\.csv$', 'shop_customers', ARRAY['customer_ref']),
        ('shop', '^offers\.csv$', 'shop_offers', ARRAY['offer_code']),
        ('shop', '^order_lines\.csv$', 'shop_order_lines', ARRAY['order_number', 'line_no']),
        ('shop', '^order_status_history\.csv$', 'shop_order_status_history', ARRAY['order_number', 'status_code', 'changed_at']),
        ('shop', '^orders\.csv$', 'shop_orders', ARRAY['order_number']),
        ('shop', '^payments\.csv$', 'shop_payments', ARRAY['payment_id']),
        ('shop', '^prices\.csv$', 'shop_prices', ARRAY['offer_code', 'valid_from']),
        ('shop', '^promotions\.csv$', 'shop_promotions', ARRAY['promotion_code']),
        ('web', '^carts\.jsonl$', 'web_carts', ARRAY['cart_id']),
        ('web', '^events\.jsonl$', 'web_events', ARRAY['event_id']),
        ('web', '^sessions\.jsonl$', 'web_sessions', ARRAY['session_id'])
    ),
-- END contract
cases AS (
    SELECT
        cc.source_system,
        cc.file_name,
        cc.record_key,
        cc.expected_code,
        d.generator,
        d.data_date,
        cf.delivery_id,
        c.table_name,
        c.key_columns,
        tf.load_file_id AS target_file_id,
        tf.run_id AS target_run_id
    FROM staging.control_case AS cc
    INNER JOIN staging.load_file AS cf ON cc.load_file_id = cf.load_file_id
    INNER JOIN staging.delivery AS d ON cf.delivery_id = d.delivery_id
    LEFT JOIN contract AS c
        ON cc.source_system = c.source_system AND cc.file_name ~ c.file_regex
    LEFT JOIN staging.load_file AS tf
        ON cf.delivery_id = tf.delivery_id
            AND cc.source_system = tf.source_system
            AND tf.file_name = cc.source_system || '/' || cc.file_name
),
evaluated AS (
    SELECT
        cases.*,
        (
            SELECT count(*) FROM staging.reject_log AS l
            WHERE l.load_file_id = cases.target_file_id
                AND l.run_id = cases.target_run_id
                AND l.record_key = cases.record_key
                AND l.step = 'import'
                AND l.kind = 'odrzucenie'
                AND l.reason_code = cases.expected_code
        ) AS rejects_expected,
        (
            SELECT count(*) FROM staging.reject_log AS l
            WHERE l.load_file_id = cases.target_file_id
                AND l.record_key = cases.record_key
        ) AS rejects_any,
        CASE WHEN cases.target_file_id IS NOT NULL AND cases.table_name IS NOT NULL THEN
            (xpath('/row/n/text()', query_to_xml(format(
                'SELECT count(*) AS n FROM staging.%I WHERE load_file_id = %s AND run_id = %s '
                'AND array_to_string(ARRAY[%s], ''|'') = %L',
                cases.table_name, cases.target_file_id, cases.target_run_id,
                (SELECT string_agg(format('coalesce(%I::text, '''')', k), ', ')
                    FROM unnest(cases.key_columns) AS k),
                cases.record_key), false, true, '')))[1]::text::bigint
        END AS staged
    FROM cases
)
SELECT
    generator,
    data_date,
    delivery_id,
    source_system,
    file_name,
    record_key,
    expected_code,
    rejects_expected AS odrzucenia_kodem,
    rejects_any AS odrzucenia_razem,
    staged AS wiersze_staging,
    CASE
        WHEN table_name IS NULL THEN 'NIEOCENIONY: plik spoza kontraktu'
        WHEN target_file_id IS NULL THEN 'NIEOCENIONY: plik nie wczytany w tej dostawie'
        WHEN expected_code LIKE 'T-%' THEN
            CASE WHEN rejects_expected > 0 AND rejects_any = rejects_expected AND staged = 0
                THEN 'OK' ELSE 'NIEZGODNY' END
        WHEN expected_code = 'B-05' THEN
            CASE WHEN rejects_any = 0 AND staged = 0 THEN 'OK' ELSE 'NIEZGODNY' END
        WHEN expected_code = 'RZ-08' THEN
            CASE WHEN rejects_any = 0 AND staged >= 2 THEN 'OK' ELSE 'NIEZGODNY' END
        ELSE CASE WHEN rejects_any = 0 AND staged >= 1 THEN 'OK' ELSE 'NIEZGODNY' END
    END AS wynik
FROM evaluated
ORDER BY generator, data_date, delivery_id, source_system, file_name, expected_code, record_key;

\echo '== K12. Import nie zasila core ani mart (oczekiwane: tylko wiersze słownikowe z migracji)'
SELECT
    t.table_schema,
    count(*) AS tabele,
    sum((xpath('/row/n/text()', query_to_xml(
        format('SELECT count(*) AS n FROM %I.%I', t.table_schema, t.table_name), false, true, ''
    )))[1]::text::bigint) AS wiersze
FROM information_schema.tables AS t
WHERE t.table_schema IN ('core', 'mart') AND t.table_type = 'BASE TABLE'
GROUP BY t.table_schema
ORDER BY t.table_schema;

\echo '== K13. Przebiegi succeeded bez load_file, delivery i wystąpienia pliku (oczekiwane: tylko sprzed migracji 012)'
-- UNIQUE (source_system, file_hash) w load_file nie pozwala zapisać kolejnego wystąpienia
-- identycznego pliku (np. pustego JSONL). Od migracji 012 (GB-14) takie wystąpienie ma wiersz
-- w load_file_occurrence z run_id i delivery_id. Wynik > 0 dotyczy wyłącznie przebiegów
-- zaimportowanych przed migracją 012.
SELECT
    r.source_system,
    count(*) AS przebiegi_bez_powiazania,
    min(r.started_at)::date AS od,
    max(r.started_at)::date AS do
FROM staging.load_run AS r
WHERE r.status = 'succeeded'
    AND NOT EXISTS (SELECT 1 FROM staging.load_file AS f WHERE f.run_id = r.run_id)
    AND NOT EXISTS (SELECT 1 FROM staging.delivery AS d WHERE d.run_id = r.run_id)
    AND NOT EXISTS (SELECT 1 FROM staging.load_file_occurrence AS o WHERE o.run_id = r.run_id)
GROUP BY r.source_system
ORDER BY r.source_system;
