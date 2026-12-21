-- Etap 7, test 10: test mutacyjny mart. Dla kilku wierszy każdej tabeli mart zmienia po kolei każdą kolumnę (inny klucz
-- wymiaru, liczba ±1, odwrócona flaga, inna dozwolona wartość tekstu, NULL) i sprawdza, że zmianę odrzuca ograniczenie
-- albo wykrywa kontrola jakości. Dzięki temu nowa kolumna albo nowa tabela mart bez kontroli zgodności z core od razu
-- zatrzymuje CI. Poza kontrolą zostają tylko pola techniczne: run_id, identyfikator wiersza wyjaśnienia rozbieżności
-- i numer wiersza pliku w obrębie pliku (staging jest czyszczony po przebiegu, więc nie ma z czym porównać).
-- Dane syntetyczne, wszystko w transakcji zakończonej ROLLBACK.
\set ON_ERROR_STOP on
BEGIN;
SET CONSTRAINTS ALL IMMEDIATE;
CREATE TEMP TABLE mutation_result (
    table_name text, column_name text, old_value text, new_value text, outcome text, rules text
);

DO $mutate$
DECLARE
    v_table record;
    v_column record;
    v_row record;
    v_fk record;
    v_old text;
    v_alt text;
    v_alts text[];
    v_rules text;
BEGIN
    FOR v_table IN SELECT tablename FROM pg_tables WHERE schemaname = 'mart' ORDER BY 1 LOOP
        FOR v_row IN EXECUTE format('SELECT ctid::text AS id FROM mart.%I ORDER BY ctid LIMIT 6', v_table.tablename) LOOP
            FOR v_column IN
                SELECT a.attname, format_type(a.atttypid, a.atttypmod) AS typ
                FROM pg_attribute AS a
                WHERE a.attrelid = ('mart.' || v_table.tablename)::regclass AND a.attnum > 0 AND NOT a.attisdropped
                ORDER BY a.attnum
            LOOP
                EXECUTE format('SELECT %I::text FROM mart.%I WHERE ctid = %L::tid',
                               v_column.attname, v_table.tablename, v_row.id) INTO v_old;
                v_alts := ARRAY[]::text[];
                SELECT cl.relname AS ref_table, ra.attname AS ref_column INTO v_fk
                FROM pg_constraint AS k
                JOIN pg_attribute AS la ON la.attrelid = k.conrelid AND la.attnum = k.conkey[1]
                JOIN pg_class AS cl ON cl.oid = k.confrelid
                JOIN pg_attribute AS ra ON ra.attrelid = k.confrelid AND ra.attnum = k.confkey[1]
                WHERE k.contype = 'f' AND k.conrelid = ('mart.' || v_table.tablename)::regclass
                  AND la.attname = v_column.attname AND cardinality(k.conkey) = 1
                LIMIT 1;
                IF FOUND THEN
                    EXECUTE format('SELECT array_agg(x) FROM (SELECT %I::text AS x FROM mart.%I '
                                   'WHERE %I::text IS DISTINCT FROM %L ORDER BY %I LIMIT 3) AS s',
                                   v_fk.ref_column, v_fk.ref_table, v_fk.ref_column, v_old, v_fk.ref_column)
                        INTO v_alts;
                ELSIF v_column.typ = 'boolean' THEN
                    v_alts := ARRAY[CASE WHEN v_old = 'true' THEN 'false' ELSE 'true' END, NULL];
                ELSIF v_column.typ LIKE 'numeric%' OR v_column.typ IN ('integer', 'bigint', 'smallint') THEN
                    v_alts := CASE WHEN v_old IS NULL THEN ARRAY['0', '1']
                                   ELSE ARRAY[(v_old::numeric + 1)::text, (v_old::numeric - 1)::text, NULL] END;
                ELSIF v_column.typ = 'date' THEN
                    v_alts := ARRAY[coalesce((v_old::date + 1)::text, '2026-10-15'), NULL];
                ELSE
                    SELECT array_agg(DISTINCT m.v[1]) INTO v_alts
                    FROM pg_constraint AS k
                    CROSS JOIN LATERAL regexp_matches(pg_get_constraintdef(k.oid), '''([^'']*)''', 'g') AS m (v)
                    WHERE k.conrelid = ('mart.' || v_table.tablename)::regclass AND k.contype = 'c'
                      AND pg_get_constraintdef(k.oid) LIKE '%' || v_column.attname || '%';
                    -- zmieniony ostatni znak, żeby tekst nie wyszedł poza długość kolumny
                    v_alts := coalesce(v_alts, ARRAY[]::text[])
                              || ARRAY[CASE WHEN coalesce(v_old, '') = '' THEN 'X'
                                            WHEN right(v_old, 1) = 'X' THEN left(v_old, -1) || 'Y'
                                            ELSE left(v_old, -1) || 'X' END,
                                       NULL];
                END IF;
                FOREACH v_alt IN ARRAY coalesce(v_alts, ARRAY[]::text[]) LOOP
                    CONTINUE WHEN v_alt IS NOT DISTINCT FROM v_old;
                    v_rules := NULL;
                    BEGIN
                        EXECUTE format('UPDATE mart.%I SET %I = %L::%s WHERE ctid = %L::tid',
                                       v_table.tablename, v_column.attname, v_alt, v_column.typ, v_row.id);
                        SELECT string_agg(q.rule_code, ',' ORDER BY q.rule_code) INTO v_rules
                        FROM core.quality_check() AS q
                        WHERE q.violations > 0;
                        RAISE EXCEPTION USING ERRCODE = 'P0099', MESSAGE = 'cofnij zmianę';
                    EXCEPTION
                        WHEN SQLSTATE 'P0099' THEN
                            INSERT INTO mutation_result
                            VALUES (v_table.tablename, v_column.attname, v_old, v_alt,
                                    CASE WHEN v_rules IS NULL THEN 'niewykryta' ELSE 'wykryta' END, v_rules);
                        WHEN OTHERS THEN
                            INSERT INTO mutation_result
                            VALUES (v_table.tablename, v_column.attname, v_old, v_alt, 'odrzucona', left(SQLERRM, 80));
                    END;
                END LOOP;
            END LOOP;
        END LOOP;
    END LOOP;
END $mutate$;

CREATE FUNCTION pg_temp.expect(p_ok boolean, p_label text) RETURNS text
LANGUAGE plpgsql AS $$
BEGIN
    IF p_ok IS NOT TRUE THEN
        RAISE EXCEPTION 'BŁĄD %', p_label;
    END IF;
    RETURN 'OK   ' || p_label;
END $$;

\echo '--- Każda zmiana wartości w mart jest odrzucana albo wykrywana'
SELECT pg_temp.expect(count(DISTINCT table_name) >= 23 AND count(*) > 1000,
                      'zmieniono ' || count(*) || ' wartości w ' || count(DISTINCT table_name) || ' tabelach mart')
FROM mutation_result;
SELECT pg_temp.expect(count(*) = 0,
                      'zmiany niewykryte poza polami technicznymi: '
                      || coalesce(string_agg(DISTINCT table_name || '.' || column_name, ', '), 'brak'))
FROM mutation_result
WHERE outcome = 'niewykryta'
  AND column_name <> 'run_id'
  AND (table_name, column_name) NOT IN (('fact_source_reconciliation', 'reconciliation_id'),
                                        ('fact_source_reconciliation', 'row_no'));
SELECT pg_temp.expect(count(*) FILTER (WHERE outcome = 'wykryta') > 500,
                      count(*) FILTER (WHERE outcome = 'wykryta') || ' zmian wykrytych przez kontrole jakości, '
                      || count(*) FILTER (WHERE outcome = 'odrzucona') || ' odrzuconych przez ograniczenia')
FROM mutation_result;

\echo 'Test e7_10 zakończony: wszystkie sprawdzenia OK'
ROLLBACK;
