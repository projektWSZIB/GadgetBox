# ETL

Existing `db/checks/t_e7_04_powtorny_import.sql` exercises repeated synthetic seed import.
Full source-file parsing, rejects, partial failure, restart and staging → core → mart
integration cases must be implemented alongside GB-14/GB-16/GB-18; there is no executable ETL here yet.

The mart publication step must call `SELECT core.assert_quality();` once, after all mart tables are
loaded, as the last statement before `COMMIT` (migration 010, ADR-005). It raises an exception when
any quality check reports violations, so the whole load rolls back. The ETL integration tests should
cover that rollback.
