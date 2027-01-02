-- GB-15 | test regresyjny reguly kwalifikacji statusu wzgledem pierwszej platnosci
-- Uruchom w PostgreSQL przez:
--   psql -X -v ON_ERROR_STOP=1 -d <baza_testowa> -f etl/tests/GB15_status_qualification_test.sql
-- Skrypt uzywa wyłącznie CTE/VALUES. Nie odczytuje ani nie zmienia tabel projektu.

\set ON_ERROR_STOP on

WITH test_cases (
    test_id,
    order_type,
    first_confirmed_at,
    first_cancelled_at,
    expected_decision
) AS (
    VALUES
        (
            'TC-10-CANCEL-BEFORE-THEN-PAID',
            'sale',
            TIMESTAMPTZ '2026-10-15 10:00:00+02',
            TIMESTAMPTZ '2026-10-15 09:00:00+02',
            'EXCLUDE_AND_REPORT_EXCEPTION'
        ),
        (
            'CANCEL-AFTER-PAID',
            'sale',
            TIMESTAMPTZ '2026-10-15 09:00:00+02',
            TIMESTAMPTZ '2026-10-15 10:00:00+02',
            'INCLUDE_SALE'
        ),
        (
            'PAID-NO-CANCEL',
            'sale',
            TIMESTAMPTZ '2026-10-15 09:00:00+02',
            NULL::timestamptz,
            'INCLUDE_SALE'
        ),
        (
            'CANCEL-NO-PAYMENT',
            'sale',
            NULL::timestamptz,
            TIMESTAMPTZ '2026-10-15 09:00:00+02',
            'EXCLUDE_NO_PAYMENT'
        ),
        (
            'CANCEL-AT-PAYMENT-TIMESTAMP',
            'sale',
            TIMESTAMPTZ '2026-10-15 09:00:00+02',
            TIMESTAMPTZ '2026-10-15 09:00:00+02',
            'EXCLUDE_AND_REPORT_EXCEPTION'
        ),
        (
            'EXCHANGE-WITH-PAYMENT',
            'exchange',
            TIMESTAMPTZ '2026-10-15 09:00:00+02',
            NULL::timestamptz,
            'EXCLUDE_NON_SALE'
        )
),
classified AS (
    SELECT
        test_id,
        expected_decision,
        CASE
            WHEN order_type <> 'sale' THEN 'EXCLUDE_NON_SALE'
            WHEN first_confirmed_at IS NULL THEN 'EXCLUDE_NO_PAYMENT'
            WHEN first_cancelled_at IS NOT NULL
             AND first_cancelled_at <= first_confirmed_at
                THEN 'EXCLUDE_AND_REPORT_EXCEPTION'
            ELSE 'INCLUDE_SALE'
        END AS actual_decision
    FROM test_cases
)
SELECT
    test_id,
    expected_decision,
    actual_decision,
    CASE WHEN actual_decision = expected_decision THEN 'PASS' ELSE 'FAIL' END AS test_result
FROM classified
ORDER BY test_id;

DO $gb15_status_test_assert$
DECLARE
    v_failures bigint;
BEGIN
    WITH test_cases (
        test_id,
        order_type,
        first_confirmed_at,
        first_cancelled_at,
        expected_decision
    ) AS (
        VALUES
            ('TC-10-CANCEL-BEFORE-THEN-PAID', 'sale', TIMESTAMPTZ '2026-10-15 10:00:00+02', TIMESTAMPTZ '2026-10-15 09:00:00+02', 'EXCLUDE_AND_REPORT_EXCEPTION'),
            ('CANCEL-AFTER-PAID', 'sale', TIMESTAMPTZ '2026-10-15 09:00:00+02', TIMESTAMPTZ '2026-10-15 10:00:00+02', 'INCLUDE_SALE'),
            ('PAID-NO-CANCEL', 'sale', TIMESTAMPTZ '2026-10-15 09:00:00+02', NULL::timestamptz, 'INCLUDE_SALE'),
            ('CANCEL-NO-PAYMENT', 'sale', NULL::timestamptz, TIMESTAMPTZ '2026-10-15 09:00:00+02', 'EXCLUDE_NO_PAYMENT'),
            ('CANCEL-AT-PAYMENT-TIMESTAMP', 'sale', TIMESTAMPTZ '2026-10-15 09:00:00+02', TIMESTAMPTZ '2026-10-15 09:00:00+02', 'EXCLUDE_AND_REPORT_EXCEPTION'),
            ('EXCHANGE-WITH-PAYMENT', 'exchange', TIMESTAMPTZ '2026-10-15 09:00:00+02', NULL::timestamptz, 'EXCLUDE_NON_SALE')
    ),
    classified AS (
        SELECT
            expected_decision,
            CASE
                WHEN order_type <> 'sale' THEN 'EXCLUDE_NON_SALE'
                WHEN first_confirmed_at IS NULL THEN 'EXCLUDE_NO_PAYMENT'
                WHEN first_cancelled_at IS NOT NULL
                 AND first_cancelled_at <= first_confirmed_at
                    THEN 'EXCLUDE_AND_REPORT_EXCEPTION'
                ELSE 'INCLUDE_SALE'
            END AS actual_decision
        FROM test_cases
    )
    SELECT COUNT(*)
      INTO v_failures
      FROM classified
     WHERE actual_decision <> expected_decision;

    IF v_failures > 0 THEN
        RAISE EXCEPTION 'GB-15 status qualification test: % failure(s).', v_failures;
    END IF;
END
$gb15_status_test_assert$;



\echo 'GB-15: kontrola pokrycia historii tylko dla opłaconych zamówień sale'
WITH guard_cases (
    test_id,
    order_type,
    has_confirmed_payment,
    has_status_history,
    expected_guard_decision
) AS (
    VALUES
        ('UNPAID_NO_HISTORY', 'sale', false, false, 'NO_HISTORY_REQUIRED_UNPAID'),
        ('UNPAID_WITH_HISTORY', 'sale', false, true, 'NO_HISTORY_REQUIRED_UNPAID'),
        ('PAID_WITH_HISTORY', 'sale', true, true, 'HISTORY_COVERED'),
        ('PAID_NO_HISTORY', 'sale', true, false, 'BLOCK_MISSING_HISTORY'),
        ('PAID_EXCHANGE_NO_HISTORY', 'exchange', true, false, 'NO_HISTORY_REQUIRED_NON_SALE')
),
classified AS (
    SELECT
        *,
        CASE
            WHEN order_type <> 'sale' THEN 'NO_HISTORY_REQUIRED_NON_SALE'
            WHEN NOT has_confirmed_payment THEN 'NO_HISTORY_REQUIRED_UNPAID'
            WHEN has_status_history THEN 'HISTORY_COVERED'
            ELSE 'BLOCK_MISSING_HISTORY'
        END AS actual_guard_decision
    FROM guard_cases
)
SELECT
    test_id,
    expected_guard_decision,
    actual_guard_decision,
    CASE WHEN expected_guard_decision = actual_guard_decision
         THEN 'PASS' ELSE 'FAIL' END AS test_result
FROM classified
ORDER BY test_id;

DO $gb15_status_coverage_assert$
DECLARE
    v_failures bigint;
BEGIN
    WITH guard_cases (
        order_type,
        has_confirmed_payment,
        has_status_history,
        expected_guard_decision
    ) AS (
        VALUES
            ('sale', false, false, 'NO_HISTORY_REQUIRED_UNPAID'),
            ('sale', false, true, 'NO_HISTORY_REQUIRED_UNPAID'),
            ('sale', true, true, 'HISTORY_COVERED'),
            ('sale', true, false, 'BLOCK_MISSING_HISTORY'),
            ('exchange', true, false, 'NO_HISTORY_REQUIRED_NON_SALE')
    ),
    classified AS (
        SELECT
            expected_guard_decision,
            CASE
                WHEN order_type <> 'sale' THEN 'NO_HISTORY_REQUIRED_NON_SALE'
                WHEN NOT has_confirmed_payment THEN 'NO_HISTORY_REQUIRED_UNPAID'
                WHEN has_status_history THEN 'HISTORY_COVERED'
                ELSE 'BLOCK_MISSING_HISTORY'
            END AS actual_guard_decision
        FROM guard_cases
    )
    SELECT COUNT(*)
      INTO v_failures
      FROM classified
     WHERE actual_guard_decision <> expected_guard_decision;

    IF v_failures > 0 THEN
        RAISE EXCEPTION 'GB-15 status history coverage test: % failure(s).', v_failures;
    END IF;
END
$gb15_status_coverage_assert$;

\echo 'GB-15: wszystkie testy reguly statusu i pokrycia historii zakonczone poprawnie.'
