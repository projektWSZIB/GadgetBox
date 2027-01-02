\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE missing text[];
BEGIN
 SELECT array_agg(code) INTO missing
 FROM unnest(ARRAY['B-03','B-04','B-07','B-08','J-01','J-02','J-03','J-04',
                   'J-05','J-06','J-07','J-08','J-09','J-10',
                   'B-16','J-11','J-12','J-13','J-14','J-15','J-16','J-17',
                   'J-18','J-19','J-20','J-21','J-22','J-23','J-24',
                   'J-25','J-26','J-27','J-28','J-29','J-30','J-31','J-32','J-33','J-34','J-35','J-36','J-37','J-38','J-39','J-40']) AS t(code)
 WHERE NOT EXISTS (SELECT 1 FROM core.quality_check() q WHERE q.rule_code=code);
 IF missing IS NOT NULL THEN RAISE EXCEPTION 'Missing DQ rules: %', missing; END IF;
 IF EXISTS (SELECT 1 FROM core.quality_check() WHERE violations IS NULL OR violations<>0)
 OR EXISTS (SELECT 1 FROM core.quality_check() GROUP BY rule_code HAVING count(*)<>1)
 THEN RAISE EXCEPTION 'Invalid results or duplicate DQ rule'; END IF;
END $$;
ROLLBACK;
