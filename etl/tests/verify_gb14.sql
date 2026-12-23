-- Uruchomić przez psql -v run_id=<run_id shop>.
-- Bez PII, dane jednego przebiegu, nie całej bazy.
SELECT table_name, rows_read, rows_accepted, rows_rejected,
    rows_read = rows_accepted + rows_rejected AS zgodne
FROM staging.load_count
WHERE run_id = :run_id AND step = 'import'
ORDER BY table_name;

SELECT run_id, table_name, record_key, reason_code, reason_text
FROM staging.reject_log
WHERE run_id = :run_id AND record_key = 'GB14-TEST-001|3'
ORDER BY reject_id;

SELECT order_number, order_net_pln
FROM staging.shop_orders
WHERE run_id = :run_id AND order_number IN ('GB14-TEST-001', 'GB14-TEST-002')
ORDER BY order_number;

SELECT order_number, line_no, quantity, unit_price_net_pln, product_discount_pln
FROM staging.shop_order_lines
WHERE run_id = :run_id AND order_number IN ('GB14-TEST-001', 'GB14-TEST-002')
ORDER BY order_number, line_no;
