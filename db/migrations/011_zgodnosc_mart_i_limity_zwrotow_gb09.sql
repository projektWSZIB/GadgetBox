-- Poprawki po teście wykonawczym GB-09 z 20.12.2026 (raport QA, sekcja 12):
--   DEF-RT05  korekta płatności ma kwotę ze źródła (rma_line.correction_net_pln), a nie proporcję sztuk
--   DEF-RT06  suma zwrotów pieniędzy jednej pozycji nie przekracza sprzedanych sztuk ani wartości pozycji,
--             a ta sama sztuka (numer seryjny) nie dostaje dwóch zwrotów; niezależnie od rodzaju sprawy
--   DEF-RT07  counted_quantity w fact_rma_line liczy każdą sztukę pozycji raz (FR-27)
--   DEF-RT08  każda pozycja sprawy z core ma jeden wiersz w fact_rma_line z tymi samymi danymi i odwrotnie
-- Przegląd po teście: każda tabela mart ma teraz kontrolę zgodności z core wiersz po wierszu (J-25–J-38), tak jak
-- DEF-RT08 wymusił to dla faktu RMA: sprzedaż, koszt paczek na pozycji, zamówienia, paczki, przyjęcia, stany i pliki
-- stanów, sesje, lejek produktu, koszyki, koszty kampanii, plan, wyjaśnienie rozbieżności ze źródłem oraz wszystkie
-- wymiary z rekordami specjalnymi. Poza kontrolą zostaje tylko techniczny run_id.
-- Reguła kwoty korekty (etap 4): zwrot sztuk to proporcja wartości pozycji z zaokrągleniem narastającym, ale nigdy
-- więcej niż wartość pozycji pozostała po wcześniejszych korektach; korekta płatności to minus kwota ze źródła.
-- Limit zwrotów pilnuje wyzwalacz przy COMMIT i kontrola J-22 w bramce publikacji. Wyzwalacz limitu zwrotów i
-- wyzwalacz paczek (B-04) blokują wiersz pozycji i przyjmują zapis tylko przy READ COMMITTED, więc dwie równoległe
-- transakcje nie przekroczą limitu razem. Kontrole jakości: 25 + J-21–J-38 = 43.
-- Migracja jest idempotentna: ADD COLUMN IF NOT EXISTS, CREATE OR REPLACE i DROP TRIGGER IF EXISTS.
BEGIN;
SET LOCAL client_min_messages TO warning;

-- Kwota korekty płatności ze źródła (DEF-RT05) -----------------------------------------------------
-- Pole correction_net_pln z rma/case_lines.csv (etap 5). Zostaje w core, żeby kwotę korekty można było sprawdzić
-- i uzgodnić ze źródłem. W mart flaga odróżnia korektę płatności od zwrotu sztuk.

ALTER TABLE core.rma_line ADD COLUMN IF NOT EXISTS correction_net_pln numeric(14,2);
ALTER TABLE mart.fact_sales_correction ADD COLUMN IF NOT EXISTS is_payment_correction boolean NOT NULL DEFAULT FALSE;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'rma_line_correction_net_pln_check') THEN
        ALTER TABLE core.rma_line
            ADD CONSTRAINT rma_line_correction_net_pln_check CHECK (correction_net_pln > 0);
    END IF;
END $$;

-- Opis niezgodności pozycji sprawy z rodzajem sprawy; NULL, gdy pozycja jest poprawna. Wspólne dla wyzwalacza i J-21.
CREATE OR REPLACE FUNCTION core.payment_correction_issue(p_case_type varchar, p_correction_net_pln numeric,
                                                         p_resolution_code varchar, p_decided_on date,
                                                         p_returned_to_sale_on date)
RETURNS text
LANGUAGE sql IMMUTABLE
AS $$
    SELECT CASE
               WHEN p_case_type <> 'payment_correction' AND p_correction_net_pln IS NOT NULL
                   THEN format('kwota korekty płatności %s zł w sprawie typu %s', p_correction_net_pln, p_case_type)
               WHEN p_case_type <> 'payment_correction'
                   THEN NULL
               WHEN p_resolution_code IN ('replacement', 'repair')
                   THEN format('korekta płatności rozstrzygnięta jako %s', p_resolution_code)
               WHEN p_returned_to_sale_on IS NOT NULL
                   THEN 'korekta płatności z przekazaniem sztuki do sprzedaży'
               WHEN p_resolution_code = 'refund' AND p_decided_on IS NOT NULL AND p_correction_net_pln IS NULL
                   THEN 'zatwierdzona korekta płatności bez kwoty ze źródła'
           END
$$;

CREATE OR REPLACE FUNCTION core.check_rma_payment_correction() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_line   bigint;
    v_issue  text;
BEGIN
    SELECT x.rma_line_id, x.issue INTO v_line, v_issue
    FROM (SELECT r.rma_line_id,
                 core.payment_correction_issue(c.case_type, r.correction_net_pln, r.resolution_code, r.decided_on,
                                               r.returned_to_sale_on) AS issue
          FROM core.rma_line AS r
          JOIN core.rma_case AS c USING (rma_case_id)
          WHERE r.rma_case_id = NEW.rma_case_id) AS x
    WHERE x.issue IS NOT NULL
    ORDER BY x.rma_line_id
    LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION 'FR-08: pozycja sprawy %: %', v_line, v_issue USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS rma_line_payment_correction_fr08 ON core.rma_line;
CREATE CONSTRAINT TRIGGER rma_line_payment_correction_fr08
    AFTER INSERT OR UPDATE OF rma_case_id, correction_net_pln, resolution_code, decided_on, returned_to_sale_on
    ON core.rma_line
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION core.check_rma_payment_correction();

DROP TRIGGER IF EXISTS rma_case_payment_correction_fr08 ON core.rma_case;
CREATE CONSTRAINT TRIGGER rma_case_payment_correction_fr08
    AFTER UPDATE OF case_type ON core.rma_case
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION core.check_rma_payment_correction();

-- Pozycje sprzedaży po zamówieniu: kontrole J-05, J-07, J-10 i J-38 oraz raporty zamówienia szukają pozycji po order_id.
-- Bez indeksu każda z nich przeszukiwała cały fakt dla każdego zamówienia (przy 100 tys. zamówień ponad 2 minuty).
CREATE INDEX IF NOT EXISTS fsl_order_idx ON mart.fact_sales_line (order_id);

-- Kampania -1 w mart to każde zamówienie bez jednoznacznej kampanii: brak sesji, brak zgody albo nieznany kod (RZ-03).
-- Nazwa z migracji 006 mówiła tylko o sesji i zgodzie, więc zamówienie z nieznanym kodem było w raporcie źle opisane.
UPDATE mart.dim_campaign
SET campaign_name = 'Nieprzypisane (brak sesji, brak zgody albo nieznany kod)'
WHERE campaign_key = -1 AND campaign_name <> 'Nieprzypisane (brak sesji, brak zgody albo nieznany kod)';

-- Terminowość wysyłki i dostawy (FR-21) -------------------------------------------------------------
-- Wspólne dla transformacji i kontroli J-28. Płatność w dniu roboczym do 14:00 włącznie: wysyłka tego dnia,
-- później albo w dzień wolny: w najbliższym dniu roboczym po dniu płatności.

CREATE OR REPLACE FUNCTION core.required_ship_day(p_paid_at timestamptz) RETURNS date
LANGUAGE sql STABLE
AS $$
    SELECT min(d.date_day)
    FROM core.calendar_day AS d
    WHERE d.is_working_day
      AND (d.date_day > core.warsaw_date(p_paid_at)
           OR (d.date_day = core.warsaw_date(p_paid_at)
               AND (p_paid_at AT TIME ZONE 'Europe/Warsaw')::time < time '14:01'))
$$;

-- Dni robocze w drodze: od dnia nadania włącznie do dnia doręczenia bez niego; brak daty daje NULL.
CREATE OR REPLACE FUNCTION core.working_days_between(p_from date, p_to date) RETURNS integer
LANGUAGE sql STABLE
AS $$
    SELECT CASE WHEN p_from IS NOT NULL AND p_to IS NOT NULL THEN
               (SELECT count(*)::integer FROM core.calendar_day AS d
                WHERE d.is_working_day AND d.date_day >= p_from AND d.date_day < p_to)
           END
$$;

-- Blokada pozycji przed sprawdzeniem limitu wielu wierszy (B-04, FR-08) ----------------------------------
-- Blokada wiersza pozycji wystarcza przy READ COMMITTED: druga transakcja czeka na COMMIT pierwszej i w następnym
-- zapytaniu widzi jej zapis. Przy REPEATABLE READ i SERIALIZABLE druga transakcja widzi dane z początku transakcji,
-- więc razem z transakcją READ COMMITTED mogłaby przekroczyć limit (sprawdzone na dwóch sesjach). Dlatego paczki
-- i korekty sprzedaży zapisuje się tylko przy READ COMMITTED, domyślnym poziomie PostgreSQL. Pusta zmiana wiersza
-- pozycji też by to rozwiązała, ale ładowanie 100 tys. paczek trwało wtedy 11–17 s zamiast 3 s.

CREATE OR REPLACE FUNCTION core.lock_order_line(p_order_line_id bigint) RETURNS void
LANGUAGE plpgsql
AS $$
BEGIN
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION 'B-04, FR-08: paczki i korekty sprzedaży zapisuje się przy READ COMMITTED, a transakcja ma %',
                        upper(current_setting('transaction_isolation'))
              USING ERRCODE = 'object_not_in_prerequisite_state';
    END IF;
    PERFORM 1 FROM core.sales_order_line WHERE order_line_id = p_order_line_id FOR NO KEY UPDATE;
END $$;

-- Wyzwalacz B-04 zapamiętuje plan zapytania. Przy pierwszym ładowaniu tabela paczek jest prawie pusta, więc plan
-- czytał ją całą dla każdego wiersza i 100 tys. paczek ładowało się ponad 90 s (czas rósł z kwadratem liczby
-- paczek). Wyzwalacz zawsze sprawdza jedną pozycję, więc wymuszam odczyt przez indeks: 100 tys. paczek w 4 s.
CREATE OR REPLACE FUNCTION core.check_shipment_line_quantity() RETURNS trigger
LANGUAGE plpgsql
SET enable_seqscan = off
AS $$
DECLARE
    v_ordered  integer;
    v_shipped  integer;
BEGIN
    PERFORM core.lock_order_line(NEW.order_line_id);
    -- Osobne zapytanie po blokadzie widzi paczki zatwierdzone przez transakcję, na którą czekało.
    SELECT quantity INTO v_ordered
    FROM core.sales_order_line
    WHERE order_line_id = NEW.order_line_id;

    SELECT coalesce(sum(quantity), 0) INTO v_shipped
    FROM core.shipment_line
    WHERE order_line_id = NEW.order_line_id
      -- Bez wiersza o tym samym kluczu: przy UPDATE to jego stara wersja, a przy INSERT powtórka z powtórnego
      -- importu, którą i tak zatrzyma klucz główny albo ON CONFLICT (wyzwalacz BEFORE działa przed konfliktem).
      AND shipment_id <> NEW.shipment_id
      AND NOT (TG_OP = 'UPDATE' AND shipment_id = OLD.shipment_id AND order_line_id = OLD.order_line_id);

    IF v_shipped + NEW.quantity > v_ordered THEN
        RAISE EXCEPTION 'B-04: w paczkach % szt., a w pozycji % szt. (order_line_id %)',
                        v_shipped + NEW.quantity, v_ordered, NEW.order_line_id
              USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

-- Limit zwrotów pieniędzy na pozycji sprzedaży (DEF-RT06) -------------------------------------------
-- Pozycja wymiany wskazuje pozycję pierwotną (K-07), więc zwroty liczą się na pozycji pierwotnej. Sztuki liczą tylko
-- zwroty sztuk; korekta płatności zmniejsza wartość, ale nie zabiera sztuki. Kilka spraw tej samej sztuki jest
-- dozwolonych (reklamacja, naprawa, potem zwrot), ale pieniądze za nią można zwrócić tylko raz.

CREATE OR REPLACE FUNCTION core.refund_balance(p_order_line_id bigint DEFAULT NULL)
RETURNS TABLE (order_line_id bigint, sold_quantity integer, line_net_pln numeric, refunded_quantity bigint,
               refunded_net_pln numeric, repeated_units bigint)
LANGUAGE sql STABLE
AS $$
    -- Bez argumentu wszystkie korekty (kontrola J-22). Z argumentem tylko korekty tej pozycji i pozycji wymiany, które
    -- na nią wskazują, czytane przez indeksy: wyzwalacz woła funkcję dla każdej korekty, także przy dużym ładowaniu.
    WITH k AS (
        SELECT coalesce(l.original_order_line_id, l.order_line_id) AS base_id, k.rma_line_id, k.quantity,
               k.net_amount_pln
        FROM core.sales_correction AS k
        JOIN core.sales_order_line AS l ON l.order_line_id = k.order_line_id
        WHERE p_order_line_id IS NULL
        UNION ALL
        SELECT l.order_line_id, k.rma_line_id, k.quantity, k.net_amount_pln
        FROM core.sales_correction AS k
        JOIN core.sales_order_line AS l ON l.order_line_id = k.order_line_id
        WHERE k.order_line_id = p_order_line_id AND l.original_order_line_id IS NULL
        UNION ALL
        SELECT x.original_order_line_id, k.rma_line_id, k.quantity, k.net_amount_pln
        FROM core.sales_order_line AS x
        JOIN core.sales_correction AS k ON k.order_line_id = x.order_line_id
        WHERE x.original_order_line_id = p_order_line_id
    )
    SELECT b.order_line_id, b.quantity, b.line_net_pln,
           coalesce(sum(k.quantity) FILTER (WHERE c.case_type <> 'payment_correction'), 0),
           -sum(k.net_amount_pln),
           count(r.unit_id) FILTER (WHERE c.case_type <> 'payment_correction')
               - count(DISTINCT r.unit_id) FILTER (WHERE c.case_type <> 'payment_correction')
    FROM k
    JOIN core.rma_line AS r ON r.rma_line_id = k.rma_line_id
    JOIN core.rma_case AS c ON c.rma_case_id = r.rma_case_id
    JOIN core.sales_order_line AS b ON b.order_line_id = k.base_id
    GROUP BY b.order_line_id, b.quantity, b.line_net_pln
$$;

CREATE OR REPLACE FUNCTION core.check_refund_limit() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_base  bigint;
    v       record;
BEGIN
    SELECT * INTO NEW FROM core.sales_correction WHERE correction_id = NEW.correction_id;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    SELECT coalesce(l.original_order_line_id, l.order_line_id) INTO v_base
    FROM core.sales_order_line AS l
    WHERE l.order_line_id = NEW.order_line_id;
    -- Równoległa korekta tej samej pozycji czeka na COMMIT tej transakcji i potem widzi jej korekty.
    PERFORM core.lock_order_line(v_base);

    SELECT * INTO v FROM core.refund_balance(v_base);
    IF v.refunded_quantity > v.sold_quantity THEN
        RAISE EXCEPTION 'FR-08: zwroty pieniędzy za % szt. pozycji %, a sprzedano % szt.',
                        v.refunded_quantity, v_base, v.sold_quantity
              USING ERRCODE = 'check_violation';
    END IF;
    IF v.refunded_net_pln > v.line_net_pln THEN
        RAISE EXCEPTION 'FR-08: zwroty pieniędzy pozycji % to razem % zł, a jej wartość netto to % zł',
                        v_base, v.refunded_net_pln, v.line_net_pln
              USING ERRCODE = 'check_violation';
    END IF;
    IF v.repeated_units > 0 THEN
        RAISE EXCEPTION 'FR-08: ta sama sztuka pozycji % ma więcej niż jeden zwrot pieniędzy', v_base
              USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS sales_correction_limit_fr08 ON core.sales_correction;
CREATE CONSTRAINT TRIGGER sales_correction_limit_fr08
    AFTER INSERT OR UPDATE OF order_line_id, rma_line_id, quantity, net_amount_pln ON core.sales_correction
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION core.check_refund_limit();

-- Kontrole jakości (R-07: co najmniej 10, jest 43) -------------------------------------------------
-- Pełna definicja z 010: J-16 sprawdza też flagę korekty płatności, J-19 ma regułę kwoty dla korekty płatności
-- i limitu wartości, a na końcu są nowe kontrole J-21–J-24 (DEF-RT05–DEF-RT08) i J-25–J-38 (zgodność mart z core).
-- Kody B-xx pochodzą z katalogu błędów (etap 5), kody J-xx to kontrole spójności core i mart.
CREATE OR REPLACE FUNCTION core.quality_check()
RETURNS TABLE (rule_code varchar, rule_name text, violations bigint, example text)
LANGUAGE sql STABLE
AS $$
    -- B-03: zwrot większy niż sprzedaż. Zwrot odrzucony nie zabiera sztuki, a sprawa w toku tak (OB-02).
    SELECT 'B-03'::varchar, 'zwrot (odstąpienie) większy niż sprzedana ilość', count(*), min(x.order_line_id)::text
    FROM (SELECT l.order_line_id
          FROM core.rma_line AS r
          JOIN core.rma_case AS c USING (rma_case_id)
          JOIN core.sales_order_line AS l USING (order_line_id)
          WHERE c.case_type = 'withdrawal' AND r.resolution_code IS DISTINCT FROM 'rejected'
          GROUP BY l.order_line_id, l.quantity
          HAVING sum(r.quantity) > l.quantity) AS x
    UNION ALL
    -- B-04: paczki większe niż pozycja (na wypadek danych sprzed wyzwalacza)
    SELECT 'B-04', 'suma ilości w paczkach większa niż ilość w pozycji', count(*), min(x.order_line_id)::text
    FROM (SELECT l.order_line_id
          FROM core.shipment_line AS s
          JOIN core.sales_order_line AS l USING (order_line_id)
          GROUP BY l.order_line_id, l.quantity
          HAVING sum(s.quantity) > l.quantity) AS x
    UNION ALL
    -- B-07: pozycja zamówienia wymiany bez pozycji pierwotnej
    SELECT 'B-07', 'pozycja zamówienia wymiany bez pozycji pierwotnej', count(*), min(l.order_line_id)::text
    FROM core.sales_order_line AS l
    JOIN core.sales_order AS o USING (order_id)
    WHERE o.order_type = 'exchange' AND l.original_order_line_id IS NULL
    UNION ALL
    -- B-08: nadanie przed złożeniem zamówienia (doręczenie przed nadaniem blokuje CHECK w core.shipment)
    SELECT 'B-08', 'nadanie paczki przed złożeniem zamówienia', count(*), min(s.source_shipment_id)
    FROM core.shipment AS s
    JOIN core.sales_order AS o USING (order_id)
    WHERE s.shipped_at < o.ordered_at
    UNION ALL
    -- B-16: paczka, sprawa RMA albo korekta wskazuje pozycję innego zamówienia (na wypadek danych sprzed wyzwalacza)
    SELECT 'B-16', 'paczka, sprawa RMA albo korekta z pozycją innego zamówienia', count(*), min(x.order_line_id)::text
    FROM (SELECT sl.order_line_id
          FROM core.shipment_line AS sl
          JOIN core.shipment AS s USING (shipment_id)
          JOIN core.sales_order_line AS l USING (order_line_id)
          WHERE s.order_id <> l.order_id
          UNION ALL
          SELECT r.order_line_id
          FROM core.rma_line AS r
          JOIN core.rma_case AS c USING (rma_case_id)
          JOIN core.sales_order_line AS l USING (order_line_id)
          WHERE c.order_id <> l.order_id
          UNION ALL
          SELECT k.order_line_id
          FROM core.sales_correction AS k
          JOIN core.rma_line AS r USING (rma_line_id)
          WHERE k.order_line_id <> r.order_line_id) AS x
    UNION ALL
    -- J-01: dzień sprzedaży to pierwsza potwierdzona płatność (ADR-003)
    SELECT 'J-01', 'paid_at różne od najwcześniejszej płatności (ADR-003)', count(*), min(o.order_number)
    FROM core.sales_order AS o
    LEFT JOIN (SELECT order_id, min(confirmed_at) AS first_paid FROM core.sales_payment GROUP BY order_id) AS p
           USING (order_id)
    WHERE o.paid_at IS DISTINCT FROM p.first_paid
    UNION ALL
    -- J-02: przydział rabatu koszykowego sumuje się do rabatu zamówienia (FR-01)
    SELECT 'J-02', 'suma przydziału rabatu koszykowego różna od rabatu zamówienia (FR-01)', count(*), min(x.order_number)
    FROM (SELECT o.order_number
          FROM core.sales_order AS o
          JOIN core.sales_order_line AS l USING (order_id)
          GROUP BY o.order_id, o.order_number, o.basket_discount_pln
          HAVING sum(l.basket_discount_alloc_pln) <> o.basket_discount_pln) AS x
    UNION ALL
    -- J-03: prowizja pozycji i nieprzypisana równa prowizji zamówienia ze źródła, co do grosza (FR-29).
    -- Gdy źródło podało obie kwoty i się różnią, obowiązują pozycje (RZ-10). Taka różnica nie jest naruszeniem,
    -- jeśli to zamówienie jest w uzgodnieniu dla finansów (FR-30) z tymi samymi kwotami: źródłową, raportowaną i różnicą.
    -- Wpis z inną kwotą, np. stary z poprzedniego ładowania, nie wystarcza (CR-01).
    SELECT 'J-03', 'prowizja pozycji + nieprzypisana różna od prowizji ze źródła (FR-29)', count(*), min(x.order_number)
    FROM (SELECT c.channel_code, o.order_number, o.source_commission_pln,
                 coalesce(sum(l.commission_pln), 0) + o.unassigned_commission_pln AS reported_pln,
                 o.source_commission_pln - coalesce(sum(l.commission_pln), 0) - o.unassigned_commission_pln AS difference_pln
          FROM core.sales_order AS o
          JOIN core.channel AS c USING (channel_id)
          JOIN core.sales_order_line AS l USING (order_id)
          WHERE o.source_commission_pln IS NOT NULL
          GROUP BY c.channel_code, o.order_id, o.order_number, o.source_commission_pln, o.unassigned_commission_pln) AS x
    WHERE x.difference_pln <> 0
      AND NOT EXISTS (SELECT 1 FROM mart.fact_source_reconciliation AS u
                      JOIN mart.dim_channel AS d USING (channel_key)
                      WHERE u.reason_code = 'RZ-10'
                        AND d.channel_code = x.channel_code
                        AND u.source_record_id = x.channel_code || '|' || x.order_number
                        AND u.source_amount_pln = x.source_commission_pln
                        AND u.reported_amount_pln = x.reported_pln
                        AND u.difference_pln = x.difference_pln)
    UNION ALL
    -- J-04: koszt pozycji z wersji ważnej w dniu złożenia, status zgodny z pełnością kosztu (ADR-004, FR-04)
    SELECT 'J-04', 'koszt pozycji inny niż wersja z dnia złożenia albo zły status kosztu (ADR-004, FR-04)',
           count(*), min(l.order_line_id)::text
    FROM core.sales_order_line AS l
    JOIN core.sales_order AS o USING (order_id)
    LEFT JOIN LATERAL core.sku_cost_on(l.sku_id, core.warsaw_date(o.ordered_at)) AS v ON true
    WHERE l.unit_cost_pln IS DISTINCT FROM v.unit_cost_pln
       OR l.cost_status <> coalesce(v.cost_status, 'brak')
    UNION ALL
    -- J-05: dni sprzedaży i złożenia w mart zgodne z core, w czasie warszawskim (ADR-003)
    SELECT 'J-05', 'dzień sprzedaży albo złożenia w mart inny niż w core (ADR-003)', count(*), min(o.order_number)
    FROM core.sales_order AS o
    JOIN mart.fact_order AS f USING (order_id)
    WHERE f.order_date_key <> core.date_key(core.warsaw_date(o.ordered_at))
       OR f.sale_date_key <> core.date_key(core.warsaw_date(o.paid_at))
       OR EXISTS (SELECT 1 FROM mart.fact_sales_line AS s
                  WHERE s.order_id = o.order_id
                    AND (s.order_date_key <> f.order_date_key OR s.sale_date_key <> f.sale_date_key))
    UNION ALL
    -- J-06: wersja produktu i klienta w fakcie sprzedaży ważna w dniu złożenia (ADR-004, granica SCD2)
    SELECT 'J-06', 'wersja produktu albo klienta w fact_sales_line nieważna w dniu złożenia (ADR-004)',
           count(*), min(f.order_line_id)::text
    FROM mart.fact_sales_line AS f
    JOIN core.sales_order_line AS l USING (order_line_id)
    JOIN core.sales_order AS o ON o.order_id = l.order_id
    JOIN mart.dim_product AS p ON p.product_key = f.product_key
    JOIN mart.dim_customer AS c ON c.customer_key = f.customer_key
    WHERE p.sku_id <> l.sku_id
       OR NOT (core.warsaw_date(o.ordered_at) BETWEEN p.valid_from AND coalesce(p.valid_to, 'infinity'))
       OR c.customer_id <> coalesce(o.customer_id, -1)
       OR (c.customer_key <> -1
           AND NOT (core.warsaw_date(o.ordered_at) BETWEEN c.valid_from AND coalesce(c.valid_to, 'infinity')))
    UNION ALL
    -- J-07: atrybucja tylko z jednoznacznej sesji ze zgodą (FR-14, NFR-05)
    SELECT 'J-07', 'kampania albo sesja zamówienia niezgodna z regułą atrybucji (FR-14)', count(*), min(f.order_number)
    FROM mart.fact_order AS f
    JOIN core.sales_order AS o USING (order_id)
    JOIN mart.dim_campaign AS d ON d.campaign_key = f.campaign_key
    LEFT JOIN core.web_session AS s ON s.session_id = o.session_id
    WHERE d.campaign_code <> core.attributed_campaign_code(o.session_id)
       OR f.session_id IS DISTINCT FROM (CASE WHEN s.has_consent THEN s.session_id END)
       OR EXISTS (SELECT 1 FROM mart.fact_sales_line AS l
                  WHERE l.order_id = f.order_id AND l.campaign_key <> f.campaign_key)
    UNION ALL
    -- J-08: sprzedaż opłacona w core i w mart: ta sama liczba pozycji i suma co do grosza (NFR-02)
    SELECT 'J-08', 'liczba albo suma opłaconych pozycji sprzedaży w mart różna od core (NFR-02)',
           CASE WHEN c.n = m.n AND c.v = m.v THEN 0 ELSE 1 END,
           format('core %s poz. / %s zł, mart %s poz. / %s zł', c.n, c.v, m.n, m.v)
    FROM (SELECT count(*) AS n, coalesce(sum(l.line_net_pln), 0) AS v
          FROM core.sales_order_line AS l
          JOIN core.sales_order AS o USING (order_id)
          WHERE o.order_type = 'sale' AND o.paid_at IS NOT NULL) AS c,
         (SELECT count(*) AS n, coalesce(sum(line_net_pln), 0) AS v FROM mart.fact_sales_line) AS m
    UNION ALL
    -- J-09: każde złożone zamówienie jest w fact_order i nic ponad to (FR-12)
    SELECT 'J-09', 'zamówienie z core bez wiersza w fact_order albo odwrotnie (FR-12)', count(*),
           min(coalesce(o.order_number, f.order_number))
    FROM core.sales_order AS o
    FULL JOIN mart.fact_order AS f USING (order_id)
    WHERE o.order_id IS NULL OR f.order_id IS NULL
    UNION ALL
    -- J-10: koszt paczek przypisany do pozycji sumuje się do kosztu paczek zamówienia (FR-20, FR-29)
    SELECT 'J-10', 'suma kosztu paczek na pozycjach różna od kosztu paczek zamówienia (FR-29)', count(*),
           min(x.order_number)
    FROM (SELECT o.order_number
          FROM core.sales_order AS o
          JOIN (SELECT order_id, sum(shipment_cost_pln) AS cost
                FROM core.shipment
                GROUP BY order_id
                HAVING count(*) = count(shipment_cost_pln)) AS s USING (order_id)
          JOIN (SELECT order_id, sum(shipment_cost_pln) AS cost
                FROM mart.fact_sales_line
                GROUP BY order_id) AS f USING (order_id)
          WHERE f.cost IS DISTINCT FROM s.cost) AS x
    UNION ALL
    -- J-11: korekta sprzedaży w dniu decyzji w sprawie RMA (FR-08, DEF-03)
    SELECT 'J-11', 'korekta sprzedaży bez decyzji albo z dniem innym niż decyzja w sprawie (FR-08)', count(*),
           min(k.correction_id)::text
    FROM core.sales_correction AS k
    JOIN core.rma_line AS r USING (rma_line_id)
    WHERE k.approved_on IS DISTINCT FROM r.decided_on
    UNION ALL
    -- J-12: jedna migawka SKU w magazynie na dzień, z wersji produktu ważnej w tym dniu (ziarno migawki, TC-46)
    SELECT 'J-12', 'migawka zapasu z wersją produktu nieważną w tym dniu albo dwie migawki jednego SKU', count(*),
           min(x.date_key)::text
    FROM (SELECT f.date_key, f.warehouse_key, p.sku_id
          FROM mart.fact_stock_daily AS f
          JOIN mart.dim_date AS d USING (date_key)
          JOIN mart.dim_product AS p USING (product_key)
          WHERE NOT (d.date_day BETWEEN p.valid_from AND coalesce(p.valid_to, 'infinity'))
          UNION
          SELECT f.date_key, f.warehouse_key, p.sku_id
          FROM mart.fact_stock_daily AS f
          JOIN mart.dim_product AS p USING (product_key)
          GROUP BY f.date_key, f.warehouse_key, p.sku_id
          HAVING count(*) > 1) AS x
    UNION ALL
    -- J-13: status bieżący zgodny z historią statusów, także przy remisie czasu (K-06, OB-05)
    SELECT 'J-13', 'status bieżący zamówienia inny niż ostatnia zmiana w historii (K-06)', count(*), min(o.order_number)
    FROM core.sales_order AS o
    WHERE EXISTS (SELECT 1 FROM core.sales_order_status AS s WHERE s.order_id = o.order_id)
      AND o.current_status <> core.current_order_status(o.order_id)
    UNION ALL
    -- J-14: korekta tylko z rozstrzygnięcia refund (FR-08, DEF-RT04)
    SELECT 'J-14', 'korekta sprzedaży do sprawy rozstrzygniętej inaczej niż zwrot pieniędzy (FR-08)', count(*),
           min(k.correction_id)::text
    FROM core.sales_correction AS k
    JOIN core.rma_line AS r USING (rma_line_id)
    WHERE r.resolution_code IS DISTINCT FROM 'refund'
    UNION ALL
    -- J-15: korekta obejmuje tyle sztuk, ile pozycja sprawy (FR-08)
    SELECT 'J-15', 'liczba sztuk w korekcie inna niż w pozycji sprawy (FR-08)', count(*), min(k.correction_id)::text
    FROM core.sales_correction AS k
    JOIN core.rma_line AS r USING (rma_line_id)
    WHERE k.quantity <> r.quantity
    UNION ALL
    -- J-16: korekty w mart takie same jak w core: komplet wierszy, pozycja, dzień, sztuki i kwoty (NFR-02).
    -- Kanał, produkt, klient i dzień sprzedaży jak w pierwotnej pozycji: wersja produktu i klienta z dnia złożenia,
    -- dzień sprzedaży z pierwszej płatności (ADR-003, ADR-004, CR-02).
    SELECT 'J-16', 'korekta w mart inna niż w core albo brak jednej z nich (NFR-02)', count(*),
           min(coalesce(k.correction_id, f.correction_id))::text
    FROM core.sales_correction AS k
    FULL JOIN mart.fact_sales_correction AS f USING (correction_id)
    LEFT JOIN core.sales_order_line AS l ON l.order_line_id = k.order_line_id
    LEFT JOIN core.sales_order AS o ON o.order_id = l.order_id
    LEFT JOIN core.channel AS ch ON ch.channel_id = o.channel_id
    LEFT JOIN core.rma_line AS rl ON rl.rma_line_id = k.rma_line_id
    LEFT JOIN core.rma_case AS rc ON rc.rma_case_id = rl.rma_case_id
    WHERE k.correction_id IS NULL
       OR f.correction_id IS NULL
       OR f.order_line_id <> k.order_line_id
       OR f.approval_date_key <> core.date_key(k.approved_on)
       OR f.quantity <> k.quantity
       OR f.net_amount_pln <> k.net_amount_pln
       OR f.cogs_reversal_pln IS DISTINCT FROM k.cost_amount_pln
       OR f.returned_to_stock <> k.returned_to_stock
       OR f.is_payment_correction IS DISTINCT FROM (rc.case_type = 'payment_correction')
       OR f.sale_date_key IS DISTINCT FROM core.date_key(core.warsaw_date(o.paid_at))
       OR NOT EXISTS (SELECT 1 FROM mart.dim_channel AS d
                      WHERE d.channel_key = f.channel_key AND d.channel_code = ch.channel_code)
       OR NOT EXISTS (SELECT 1 FROM mart.dim_product AS p
                      WHERE p.product_key = f.product_key
                        AND p.sku_id = l.sku_id
                        AND core.warsaw_date(o.ordered_at) BETWEEN p.valid_from AND coalesce(p.valid_to, 'infinity'))
       OR NOT EXISTS (SELECT 1 FROM mart.dim_customer AS c
                      WHERE c.customer_key = f.customer_key
                        AND c.customer_id = coalesce(o.customer_id, -1)
                        AND (c.customer_key = -1
                             OR core.warsaw_date(o.ordered_at) BETWEEN c.valid_from AND coalesce(c.valid_to, 'infinity')))
    UNION ALL
    -- J-17: zatwierdzony zwrot pieniędzy ma korektę; bez niej sprzedaż po korektach jest za wysoka (FR-08).
    -- Pozycja bez decided_on jeszcze nie ma korekty i to nie jest błąd.
    SELECT 'J-17', 'zatwierdzony zwrot pieniędzy bez korekty sprzedaży (FR-08)', count(*), min(r.rma_line_id)::text
    FROM core.rma_line AS r
    LEFT JOIN core.sales_correction AS k USING (rma_line_id)
    WHERE r.resolution_code = 'refund'
      AND r.decided_on IS NOT NULL
      AND k.correction_id IS NULL
    UNION ALL
    -- J-18: prowizja w mart taka sama jak w core: na pozycji, ze źródła i nieprzypisana (FR-29, NFR-02, CR-01)
    SELECT 'J-18', 'prowizja w mart inna niż w core (FR-29, NFR-02)', count(*), min(x.record_id)
    FROM (SELECT l.order_line_id::text AS record_id
          FROM mart.fact_sales_line AS f
          JOIN core.sales_order_line AS l USING (order_line_id)
          WHERE f.commission_pln IS DISTINCT FROM l.commission_pln
          UNION ALL
          SELECT o.order_number
          FROM mart.fact_order AS f
          JOIN core.sales_order AS o USING (order_id)
          WHERE f.source_commission_pln IS DISTINCT FROM o.source_commission_pln
             OR f.unassigned_commission_pln <> o.unassigned_commission_pln) AS x
    UNION ALL
    -- J-19: kwota, koszt i powrót do zapasu zgodne z regułą korekty (FR-08, CR-03, DEF-RT05, etap 4).
    -- Korekta płatności to minus kwota ze źródła. Zwrot sztuk to wartość pozycji razy zwrócone sztuki przez sprzedane,
    -- w groszach, z zaokrągleniem narastającym (kolejno dniem decyzji i numerem korekty), ale nie więcej niż wartość
    -- pozycji pozostała po wcześniejszych korektach. Zwroty liczą się na pozycji pierwotnej (K-07). Koszt jest odwracany
    -- przy powrocie do zapasu sprzedażnego i pełnym koszcie; przy koszcie niepełnym albo jego braku zostaje pusty.
    SELECT 'J-19', 'kwota, koszt albo powrót do zapasu w korekcie niezgodne z regułą korekty (FR-08)', count(*),
           min(x.correction_id)::text
    FROM (SELECT k.correction_id, k.quantity, k.net_amount_pln, k.cost_amount_pln, k.returned_to_stock,
                 c.case_type = 'payment_correction' AS is_payment, r.correction_net_pln, r.returned_to_sale_on,
                 b.quantity AS line_quantity, b.line_net_pln, b.unit_cost_pln, b.cost_status,
                 sum(CASE WHEN c.case_type <> 'payment_correction' THEN k.quantity ELSE 0 END) OVER w AS returned_quantity,
                 b.line_net_pln + coalesce(sum(k.net_amount_pln) OVER (w ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),
                                           0) AS remaining_net
          FROM core.sales_correction AS k
          JOIN core.rma_line AS r ON r.rma_line_id = k.rma_line_id
          JOIN core.rma_case AS c ON c.rma_case_id = r.rma_case_id
          JOIN core.sales_order_line AS l ON l.order_line_id = k.order_line_id
          JOIN core.sales_order_line AS b ON b.order_line_id = coalesce(l.original_order_line_id, l.order_line_id)
          WINDOW w AS (PARTITION BY b.order_line_id ORDER BY k.approved_on, k.correction_id)) AS x
    WHERE x.net_amount_pln IS DISTINCT FROM
              -(CASE WHEN x.is_payment THEN x.correction_net_pln
                     ELSE greatest(least(round(x.line_net_pln * x.returned_quantity / x.line_quantity, 2)
                                         - round(x.line_net_pln * (x.returned_quantity - x.quantity) / x.line_quantity, 2),
                                         x.remaining_net), 0)
                END)
       OR x.returned_to_stock <> (x.returned_to_sale_on IS NOT NULL)
       OR x.cost_amount_pln IS DISTINCT FROM (CASE WHEN x.returned_to_stock AND x.cost_status = 'pełny'
                                                   THEN -x.unit_cost_pln * x.quantity END)
    UNION ALL
    -- J-20: przyczyna zgłoszona i zweryfikowana w mart taka sama jak w core, rekord -1 dla nieznanej (RZ-04, CR-04)
    SELECT 'J-20', 'przyczyna zwrotu w mart inna niż w core (NFR-02)', count(*), min(f.rma_line_id)::text
    FROM mart.fact_rma_line AS f
    JOIN core.rma_line AS r USING (rma_line_id)
    WHERE f.reported_reason_key <> coalesce(r.reported_reason_id, -1)
       OR f.verified_reason_key <> coalesce(r.verified_reason_id, -1)
    UNION ALL
    -- J-21: kwota korekty płatności tylko w sprawie korekty płatności; zatwierdzona korekta płatności ma kwotę ze
    -- źródła, nie ma wymiany ani naprawy i nie oddaje sztuki do sprzedaży (DEF-RT05, etap 5)
    SELECT 'J-21', 'pozycja sprawy niezgodna z rodzajem sprawy: kwota korekty płatności (FR-08, FR-25)', count(*),
           min(r.rma_line_id)::text
    FROM core.rma_line AS r
    JOIN core.rma_case AS c USING (rma_case_id)
    WHERE core.payment_correction_issue(c.case_type, r.correction_net_pln, r.resolution_code, r.decided_on,
                                        r.returned_to_sale_on) IS NOT NULL
    UNION ALL
    -- J-22: zwroty pieniędzy pozycji nie większe niż sprzedaż: sztuki, wartość netto i każda sztuka z numerem
    -- seryjnym najwyżej raz, niezależnie od rodzaju sprawy (FR-08, NFR-OBS-02, DEF-RT06)
    SELECT 'J-22', 'zwroty pieniędzy większe niż sprzedaż pozycji albo dwa zwroty tej samej sztuki (FR-08)', count(*),
           min(b.order_line_id)::text
    FROM core.refund_balance() AS b
    WHERE b.refunded_quantity > b.sold_quantity
       OR b.refunded_net_pln > b.line_net_pln
       OR b.repeated_units > 0
    UNION ALL
    -- J-23: counted_quantity w fact_rma_line według FR-27 (DEF-RT07). Sztuka z numerem seryjnym liczy się raz, w pierwszej
    -- sprawie (dzień zgłoszenia, numer pozycji sprawy). Bez numeru pozycja liczy tyle zgłoszonych sztuk, ile się da, ale
    -- razem ze sztukami z numerem najwyżej tyle, ile sprzedano. Korekta płatności nie jest zwrotem ani reklamacją: 0.
    SELECT 'J-23', 'counted_quantity w fact_rma_line niezgodne z regułą liczenia sztuki raz (FR-27)', count(*),
           min(x.order_line_id)::text
    FROM (SELECT s.order_line_id
          FROM (SELECT f.order_line_id, f.counted_quantity,
                       row_number() OVER (PARTITION BY f.order_line_id, f.serial_number
                                          ORDER BY f.report_date_key, f.rma_line_id) AS n
                FROM mart.fact_rma_line AS f
                WHERE f.serial_number IS NOT NULL AND f.case_type <> 'payment_correction') AS s
          WHERE s.counted_quantity <> CASE WHEN s.n = 1 THEN 1 ELSE 0 END
          UNION ALL
          SELECT f.order_line_id
          FROM mart.fact_rma_line AS f
          WHERE f.case_type = 'payment_correction' AND f.counted_quantity <> 0
          UNION ALL
          SELECT g.order_line_id
          FROM (SELECT f.order_line_id,
                       sum(f.counted_quantity) FILTER (WHERE f.serial_number IS NULL
                                                         AND f.case_type <> 'payment_correction') AS counted,
                       sum(f.quantity) FILTER (WHERE f.serial_number IS NULL
                                                 AND f.case_type <> 'payment_correction') AS reported,
                       count(DISTINCT f.serial_number) FILTER (WHERE f.case_type <> 'payment_correction') AS serials
                FROM mart.fact_rma_line AS f
                GROUP BY f.order_line_id) AS g
          JOIN core.sales_order_line AS l ON l.order_line_id = g.order_line_id
          WHERE g.reported IS NOT NULL
            AND g.counted <> least(g.reported, greatest(l.quantity - g.serials, 0))) AS x
    UNION ALL
    -- J-24: każda pozycja sprawy z core ma jeden wiersz w fact_rma_line i odwrotnie, z tą samą sprawą, rodzajem,
    -- pozycją pierwotnej sprzedaży (K-07), sztukami, rozstrzygnięciem, sposobem realizacji, numerem seryjnym, dniami
    -- zgłoszenia i weryfikacji, dniem sprzedaży (pierwsza płatność), dniami od sprzedaży, wartością pierwotną oraz
    -- kanałem, produktem i klientem pierwotnej sprzedaży (FR-26, FR-27, NFR-02, DEF-RT08)
    SELECT 'J-24', 'pozycja sprawy RMA w core bez wiersza w fact_rma_line albo odwrotnie, albo z innymi danymi (NFR-02)',
           count(*), min(coalesce(r.rma_line_id, f.rma_line_id))::text
    FROM (SELECT r.rma_line_id, r.rma_case_id, c.case_type, b.order_line_id AS sale_line_id, r.quantity,
                 r.resolution_code, r.fulfilment_method, u.serial_number, r.reported_on, r.verified_on,
                 b.quantity AS sold_quantity, b.line_net_pln, b.sku_id, o.paid_at, o.ordered_at, o.customer_id,
                 ch.channel_code
          FROM core.rma_line AS r
          JOIN core.rma_case AS c ON c.rma_case_id = r.rma_case_id
          JOIN core.sales_order_line AS l ON l.order_line_id = r.order_line_id
          JOIN core.sales_order_line AS b ON b.order_line_id = coalesce(l.original_order_line_id, l.order_line_id)
          JOIN core.sales_order AS o ON o.order_id = b.order_id
          JOIN core.channel AS ch ON ch.channel_id = o.channel_id
          LEFT JOIN core.item_unit AS u ON u.unit_id = r.unit_id) AS r
    FULL JOIN mart.fact_rma_line AS f ON f.rma_line_id = r.rma_line_id
    WHERE r.rma_line_id IS NULL
       OR f.rma_line_id IS NULL
       OR f.rma_case_id <> r.rma_case_id
       OR f.case_type <> r.case_type
       OR f.order_line_id <> r.sale_line_id
       OR f.quantity <> r.quantity
       OR f.resolution_code IS DISTINCT FROM r.resolution_code
       OR f.fulfilment_method <> r.fulfilment_method
       OR f.serial_number IS DISTINCT FROM r.serial_number
       OR f.report_date_key <> core.date_key(r.reported_on)
       OR f.verify_date_key <> core.date_key(r.verified_on)
       OR f.sale_date_key <> core.date_key(core.warsaw_date(r.paid_at))
       OR f.days_since_sale IS DISTINCT FROM r.reported_on - core.warsaw_date(r.paid_at)
       OR f.original_net_value_pln <> round(r.line_net_pln * r.quantity / r.sold_quantity, 2)
       OR NOT EXISTS (SELECT 1 FROM mart.dim_channel AS d
                      WHERE d.channel_key = f.channel_key AND d.channel_code = r.channel_code)
       OR NOT EXISTS (SELECT 1 FROM mart.dim_product AS p
                      WHERE p.product_key = f.product_key
                        AND p.sku_id = r.sku_id
                        AND core.warsaw_date(r.ordered_at) BETWEEN p.valid_from AND coalesce(p.valid_to, 'infinity'))
       OR NOT EXISTS (SELECT 1 FROM mart.dim_customer AS c
                      WHERE c.customer_key = f.customer_key
                        AND c.customer_id = coalesce(r.customer_id, -1)
                        AND (c.customer_key = -1
                             OR core.warsaw_date(r.ordered_at) BETWEEN c.valid_from AND coalesce(c.valid_to, 'infinity')))
    UNION ALL
    -- J-25: każda opłacona pozycja sprzedaży z core ma jeden wiersz w fact_sales_line i odwrotnie, z tym samym
    -- zamówieniem, kanałem, promocją, ilością, kwotami, kosztem i flagą pierwszego zamówienia klienta (FR-01, FR-04,
    -- FR-15, NFR-02). Pierwsze zamówienie: brak wcześniej opłaconego zamówienia sprzedaży tego klienta; gość: nie.
    SELECT 'J-25', 'pozycja sprzedaży w core bez wiersza w fact_sales_line albo odwrotnie, albo z innymi danymi (NFR-02)',
           count(*), min(coalesce(c.order_line_id, f.order_line_id))::text
    FROM (SELECT l.order_line_id, l.order_id, o.order_number, ch.channel_code, pr.promotion_code, l.quantity,
                 l.unit_price_net_pln, l.product_discount_pln, l.basket_discount_alloc_pln, l.line_net_pln,
                 l.unit_cost_pln, l.cost_status,
                 (o.customer_id IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM core.sales_order AS p
                                  WHERE p.customer_id = o.customer_id AND p.order_type = 'sale'
                                    AND p.paid_at IS NOT NULL
                                    AND (p.paid_at, p.order_id) < (o.paid_at, o.order_id))) AS is_first_order
          FROM core.sales_order_line AS l
          JOIN core.sales_order AS o ON o.order_id = l.order_id
          JOIN core.channel AS ch ON ch.channel_id = o.channel_id
          LEFT JOIN core.promotion AS pr ON pr.promotion_id = l.promotion_id
          WHERE o.order_type = 'sale' AND o.paid_at IS NOT NULL) AS c
    FULL JOIN mart.fact_sales_line AS f ON f.order_line_id = c.order_line_id
    LEFT JOIN mart.dim_channel AS dc ON dc.channel_key = f.channel_key
    LEFT JOIN mart.dim_promotion AS dp ON dp.promotion_key = f.promotion_key
    WHERE c.order_line_id IS NULL
       OR f.order_line_id IS NULL
       OR f.order_id <> c.order_id
       OR f.order_number <> c.order_number
       OR dc.channel_code IS DISTINCT FROM c.channel_code
       OR dp.promotion_code IS DISTINCT FROM coalesce(c.promotion_code, 'BEZ-PROMOCJI')
       OR f.is_first_order <> c.is_first_order
       OR f.quantity <> c.quantity
       OR f.gross_value_pln <> c.quantity * c.unit_price_net_pln
       OR f.product_discount_pln <> c.product_discount_pln
       OR f.basket_discount_pln <> c.basket_discount_alloc_pln
       OR f.line_net_pln <> c.line_net_pln
       OR f.unit_cost_pln IS DISTINCT FROM c.unit_cost_pln
       OR f.cogs_pln IS DISTINCT FROM c.quantity * c.unit_cost_pln
       OR f.cost_status <> c.cost_status
    UNION ALL
    -- J-26: koszt paczek na pozycji to podział kosztu każdej paczki według wartości netto części pozycji w tej paczce,
    -- co do grosza (core.allocate_amount); pozycja bez paczki ma koszt pusty. Pozycje z paczką bez kosztu pomijamy (FR-29).
    SELECT 'J-26', 'koszt paczek na pozycji w fact_sales_line inny niż podział kosztu paczek (FR-29)', count(*),
           min(f.order_line_id)::text
    FROM mart.fact_sales_line AS f
    LEFT JOIN (WITH part AS (
                   SELECT s.shipment_id, s.shipment_cost_pln, sl.order_line_id,
                          l.line_net_pln / l.quantity * sl.quantity AS part_value,
                          row_number() OVER (PARTITION BY s.shipment_id ORDER BY l.line_no) AS i
                   FROM core.shipment AS s
                   JOIN core.shipment_line AS sl ON sl.shipment_id = s.shipment_id
                   JOIN core.sales_order_line AS l ON l.order_line_id = sl.order_line_id),
               alloc AS (
                   SELECT part.shipment_id,
                          core.allocate_amount(part.shipment_cost_pln, array_agg(part.part_value ORDER BY part.i)) AS cost
                   FROM part
                   GROUP BY part.shipment_id, part.shipment_cost_pln)
               SELECT p.order_line_id, sum(a.cost[p.i]) AS cost, bool_and(p.shipment_cost_pln IS NOT NULL) AS all_costed
               FROM part AS p
               JOIN alloc AS a ON a.shipment_id = p.shipment_id
               GROUP BY p.order_line_id) AS e ON e.order_line_id = f.order_line_id
    WHERE (e.order_line_id IS NULL AND f.shipment_cost_pln IS NOT NULL)
       OR (e.all_costed AND f.shipment_cost_pln IS DISTINCT FROM e.cost)
    UNION ALL
    -- J-27: zamówienie w fact_order ma numer, typ, płatność, anulowanie przed płatnością, kanał i wersję klienta z core
    -- (FR-02, FR-12). Komplet wierszy sprawdza J-09, dni J-05, atrybucję J-07, prowizję J-18.
    SELECT 'J-27', 'zamówienie w fact_order z innym numerem, typem, płatnością, anulowaniem, kanałem albo klientem (FR-12)',
           count(*), min(o.order_number)
    FROM core.sales_order AS o
    JOIN mart.fact_order AS f ON f.order_id = o.order_id
    JOIN core.channel AS ch ON ch.channel_id = o.channel_id
    LEFT JOIN mart.dim_channel AS dc ON dc.channel_key = f.channel_key
    LEFT JOIN mart.dim_customer AS du ON du.customer_key = f.customer_key
    WHERE f.order_number <> o.order_number
       OR f.order_type <> o.order_type
       OR f.is_paid <> (o.paid_at IS NOT NULL)
       OR f.is_cancelled_before_payment <> (o.current_status = 'cancelled' AND o.paid_at IS NULL)
       OR dc.channel_code IS DISTINCT FROM ch.channel_code
       OR du.customer_id IS DISTINCT FROM coalesce(o.customer_id, -1)
       OR (du.customer_key <> -1
           AND NOT (core.warsaw_date(o.ordered_at) BETWEEN du.valid_from AND coalesce(du.valid_to, 'infinity')))
    UNION ALL
    -- J-28: każda paczka z core ma jeden wiersz w fact_shipment i odwrotnie, z tym samym zamówieniem, kanałem,
    -- magazynem, przewoźnikiem, dniami (brak daty to -1), regionem, sposobem dostawy, kosztem, liczbą sztuk
    -- i terminowością: wysyłka w wymaganym dniu, doręczenie w obiecanym terminie, dni robocze w drodze (FR-20, FR-21)
    SELECT 'J-28', 'paczka w core bez wiersza w fact_shipment albo odwrotnie, albo z innymi danymi i terminami (FR-21)',
           count(*), min(coalesce(c.shipment_id, f.shipment_id))::text
    FROM (SELECT s.shipment_id, s.order_id, ch.channel_code, w.warehouse_code, ca.carrier_code, s.delivery_method,
                 s.region, s.shipment_cost_pln,
                 core.date_key(core.warsaw_date(o.ordered_at)) AS order_date_key,
                 core.date_key(core.warsaw_date(s.shipped_at)) AS ship_date_key,
                 core.date_key(core.warsaw_date(s.delivered_at)) AS delivery_date_key,
                 core.date_key(s.promised_delivery_on) AS promised_date_key,
                 core.warsaw_date(s.shipped_at) <= core.required_ship_day(o.paid_at) AS shipped_by_cutoff,
                 core.warsaw_date(s.delivered_at) <= s.promised_delivery_on AS is_on_time,
                 core.working_days_between(core.warsaw_date(s.shipped_at), core.warsaw_date(s.delivered_at))
                     AS working_days,
                 (SELECT sum(sl.quantity) FROM core.shipment_line AS sl WHERE sl.shipment_id = s.shipment_id) AS units
          FROM core.shipment AS s
          JOIN core.sales_order AS o ON o.order_id = s.order_id
          JOIN core.channel AS ch ON ch.channel_id = o.channel_id
          JOIN core.warehouse AS w ON w.warehouse_id = s.warehouse_id
          JOIN core.carrier AS ca ON ca.carrier_id = s.carrier_id) AS c
    FULL JOIN mart.fact_shipment AS f ON f.shipment_id = c.shipment_id
    LEFT JOIN mart.dim_channel AS dc ON dc.channel_key = f.channel_key
    LEFT JOIN mart.dim_warehouse AS dw ON dw.warehouse_key = f.warehouse_key
    LEFT JOIN mart.dim_carrier AS dk ON dk.carrier_key = f.carrier_key
    WHERE c.shipment_id IS NULL
       OR f.shipment_id IS NULL
       OR f.order_id <> c.order_id
       OR dc.channel_code IS DISTINCT FROM c.channel_code
       OR dw.warehouse_code IS DISTINCT FROM c.warehouse_code
       OR dk.carrier_code IS DISTINCT FROM c.carrier_code
       OR f.order_date_key <> c.order_date_key
       OR f.ship_date_key <> c.ship_date_key
       OR f.delivery_date_key <> c.delivery_date_key
       OR f.promised_date_key <> c.promised_date_key
       OR f.region IS DISTINCT FROM c.region
       OR f.delivery_method <> c.delivery_method
       OR f.shipment_cost_pln IS DISTINCT FROM c.shipment_cost_pln
       OR f.units IS DISTINCT FROM c.units
       OR f.shipped_by_cutoff IS DISTINCT FROM c.shipped_by_cutoff
       OR f.is_on_time IS DISTINCT FROM c.is_on_time
       OR f.working_days_to_delivery IS DISTINCT FROM c.working_days
    UNION ALL
    -- J-29: każde przyjęcie towaru z core ma jeden wiersz w fact_goods_receipt i odwrotnie, z tym samym dniem, magazynem,
    -- SKU w wersji ważnej w dniu przyjęcia, ilością i kosztem (FR-24)
    SELECT 'J-29', 'przyjęcie towaru w core bez wiersza w fact_goods_receipt albo odwrotnie, albo z innymi danymi (FR-24)',
           count(*), min(coalesce(c.receipt_id, f.receipt_id))::text
    FROM (SELECT g.receipt_id, g.received_on, w.warehouse_code, g.sku_id, g.quantity, g.unit_cost_pln
          FROM core.goods_receipt AS g
          JOIN core.warehouse AS w ON w.warehouse_id = g.warehouse_id) AS c
    FULL JOIN mart.fact_goods_receipt AS f ON f.receipt_id = c.receipt_id
    LEFT JOIN mart.dim_warehouse AS dw ON dw.warehouse_key = f.warehouse_key
    LEFT JOIN mart.dim_product AS dp ON dp.product_key = f.product_key
    WHERE c.receipt_id IS NULL
       OR f.receipt_id IS NULL
       OR f.date_key <> core.date_key(c.received_on)
       OR dw.warehouse_code IS DISTINCT FROM c.warehouse_code
       OR dp.sku_id IS DISTINCT FROM c.sku_id
       OR NOT (c.received_on BETWEEN dp.valid_from AND coalesce(dp.valid_to, 'infinity'))
       OR f.quantity <> c.quantity
       OR f.unit_cost_pln <> c.unit_cost_pln
    UNION ALL
    -- J-30: migawka i pliki stanów zgodne z core (FR-19, FR-22, FR-23). Każdy wiersz pliku ma jeden wiersz w
    -- fact_stock_daily i odwrotnie, z tymi samymi ilościami (RZ-06: wartości ze źródła), kosztem wersji produktu z tego
    -- dnia, wartością zapasu i dostępnością z pól składowych. Każdy plik z core to wiersz „dostarczony” z tą samą liczbą
    -- wierszy, a każdy dzień w fact_stock_file ma wiersz dla każdego magazynu; „brak” tylko wtedy, gdy pliku nie ma.
    SELECT 'J-30', 'stan albo plik stanów w mart inny niż w core, albo dzień bez wiersza magazynu (FR-19, FR-23)',
           count(*), min(x.date_key)::text
    FROM (SELECT coalesce(c.date_key, f.date_key) AS date_key
          FROM (SELECT core.date_key(sf.snapshot_date) AS date_key, w.warehouse_code, ss.sku_id, ss.qty_physical,
                       ss.qty_reserved, ss.qty_available, ss.qty_damaged
                FROM core.stock_snapshot AS ss
                JOIN core.stock_file AS sf ON sf.stock_file_id = ss.stock_file_id
                JOIN core.warehouse AS w ON w.warehouse_id = sf.warehouse_id) AS c
          FULL JOIN (SELECT d.date_key, dw.warehouse_code, dp.sku_id, dp.unit_cost_pln AS version_cost, d.qty_physical,
                            d.qty_reserved, d.qty_available, d.qty_damaged, d.unit_cost_pln, d.stock_value_pln,
                            d.is_available
                     FROM mart.fact_stock_daily AS d
                     JOIN mart.dim_warehouse AS dw ON dw.warehouse_key = d.warehouse_key
                     JOIN mart.dim_product AS dp ON dp.product_key = d.product_key) AS f
                 ON f.date_key = c.date_key AND f.warehouse_code = c.warehouse_code AND f.sku_id = c.sku_id
          WHERE c.date_key IS NULL
             OR f.date_key IS NULL
             OR f.qty_physical <> c.qty_physical
             OR f.qty_reserved <> c.qty_reserved
             OR f.qty_available <> c.qty_available
             OR f.qty_damaged <> c.qty_damaged
             OR f.unit_cost_pln IS DISTINCT FROM f.version_cost
             OR f.stock_value_pln IS DISTINCT FROM f.qty_physical * f.version_cost
             OR f.is_available <> (f.qty_physical - f.qty_reserved - f.qty_damaged > 0)
          UNION ALL
          SELECT coalesce(c.date_key, f.date_key)
          FROM (SELECT core.date_key(sf.snapshot_date) AS date_key, w.warehouse_code, sf.row_count
                FROM core.stock_file AS sf
                JOIN core.warehouse AS w ON w.warehouse_id = sf.warehouse_id) AS c
          FULL JOIN (SELECT s.date_key, dw.warehouse_code, s.row_count
                     FROM mart.fact_stock_file AS s
                     JOIN mart.dim_warehouse AS dw ON dw.warehouse_key = s.warehouse_key
                     WHERE s.file_status = 'dostarczony') AS f
                 ON f.date_key = c.date_key AND f.warehouse_code = c.warehouse_code
          WHERE c.date_key IS NULL OR f.date_key IS NULL OR f.row_count <> c.row_count
          UNION ALL
          SELECT d.date_key
          FROM (SELECT DISTINCT s.date_key FROM mart.fact_stock_file AS s) AS d
          CROSS JOIN core.warehouse AS w
          WHERE NOT EXISTS (SELECT 1
                            FROM mart.fact_stock_file AS s
                            JOIN mart.dim_warehouse AS dw ON dw.warehouse_key = s.warehouse_key
                            WHERE s.date_key = d.date_key AND dw.warehouse_code = w.warehouse_code)
          UNION ALL
          -- missing_rows: liczba braków wierszy aktywnych SKU (B-05) z rejestru odrzuceń dla tego dnia i magazynu,
          -- klucz rekordu to „dzień|magazyn|SKU”; plik, który nie przyszedł, nie ma liczby wierszy ani braków
          SELECT s.date_key
          FROM mart.fact_stock_file AS s
          JOIN mart.dim_warehouse AS dw ON dw.warehouse_key = s.warehouse_key
          JOIN mart.dim_date AS dd ON dd.date_key = s.date_key
          LEFT JOIN (SELECT split_part(r.record_key, '|', 1) AS day_text, split_part(r.record_key, '|', 2) AS warehouse_code,
                            count(DISTINCT r.record_key)::integer AS missing
                     FROM staging.reject_log AS r
                     WHERE r.reason_code = 'B-05'
                     GROUP BY 1, 2) AS m
                 ON m.day_text = to_char(dd.date_day, 'YYYY-MM-DD') AND m.warehouse_code = dw.warehouse_code
          WHERE (s.file_status = 'dostarczony' AND s.missing_rows IS DISTINCT FROM coalesce(m.missing, 0))
             OR (s.file_status = 'brak' AND s.missing_rows IS NOT NULL)) AS x
    UNION ALL
    -- J-31: każda sesja z core ma jeden wiersz w fact_web_session i odwrotnie, z tym samym dniem, urządzeniem, źródłem
    -- (puste jako „(brak)”), zgodą, kampanią według reguły atrybucji, etapami lejka ze zdarzeń sesji i liczbą zdarzeń
    -- (FR-11, FR-13, NFR-05)
    SELECT 'J-31', 'sesja w core bez wiersza w fact_web_session albo odwrotnie, albo z innymi danymi i lejkiem (FR-11)',
           count(*), min(coalesce(c.session_id, f.session_id))::text
    FROM (SELECT s.session_id, core.date_key(core.warsaw_date(s.started_at)) AS date_key, s.device,
                 coalesce(s.traffic_source, '(brak)') AS traffic_source, coalesce(s.medium, '(brak)') AS medium,
                 s.has_consent, core.attributed_campaign_code(s.session_id) AS campaign_code,
                 coalesce(bool_or(e.event_type = 'product_view'), FALSE) AS reached_product_view,
                 coalesce(bool_or(e.event_type = 'add_to_cart'), FALSE) AS reached_add_to_cart,
                 coalesce(bool_or(e.event_type = 'checkout'), FALSE) AS reached_checkout,
                 coalesce(bool_or(e.event_type = 'purchase'), FALSE) AS placed_order,
                 count(e.event_id) AS event_count
          FROM core.web_session AS s
          LEFT JOIN core.web_event AS e ON e.session_id = s.session_id
          GROUP BY s.session_id) AS c
    FULL JOIN mart.fact_web_session AS f ON f.session_id = c.session_id
    LEFT JOIN mart.dim_campaign AS dc ON dc.campaign_key = f.campaign_key
    WHERE c.session_id IS NULL
       OR f.session_id IS NULL
       OR f.date_key <> c.date_key
       OR f.device <> c.device
       OR f.traffic_source <> c.traffic_source
       OR f.medium <> c.medium
       OR f.has_consent <> c.has_consent
       OR dc.campaign_code IS DISTINCT FROM c.campaign_code
       OR f.reached_product_view <> c.reached_product_view
       OR f.reached_add_to_cart <> c.reached_add_to_cart
       OR f.reached_checkout <> c.reached_checkout
       OR f.placed_order <> c.placed_order
       OR f.event_count <> c.event_count
    UNION ALL
    -- J-32: lejek karty produktu dzień × SKU zgodny ze zdarzeniami ze zgodą i z pozycjami zamówień sprzedaży złożonych
    -- w sesji ze zgodą, według dnia złożenia (FR-18, NFR-05); wersja produktu ważna w tym dniu, bez dwóch wierszy SKU
    SELECT 'J-32', 'lejek karty produktu w mart inny niż zdarzenia i zamówienia ze zgodą w core (FR-18)', count(*),
           min(coalesce(c.date_key, f.date_key))::text
    FROM (SELECT x.date_key, x.sku_id, sum(x.views) AS views, sum(x.carts) AS carts, sum(x.lines) AS lines
          FROM (SELECT core.date_key(core.warsaw_date(e.event_at)) AS date_key, e.sku_id,
                       count(*) FILTER (WHERE e.event_type = 'product_view') AS views,
                       count(*) FILTER (WHERE e.event_type = 'add_to_cart') AS carts, 0 AS lines
                FROM core.web_event AS e
                WHERE e.has_consent AND e.event_type IN ('product_view', 'add_to_cart')
                GROUP BY 1, 2
                UNION ALL
                SELECT core.date_key(core.warsaw_date(o.ordered_at)), l.sku_id, 0, 0, count(*)
                FROM core.sales_order AS o
                JOIN core.web_session AS s ON s.session_id = o.session_id
                JOIN core.sales_order_line AS l ON l.order_id = o.order_id
                WHERE o.order_type = 'sale' AND s.has_consent
                GROUP BY 1, 2) AS x
          GROUP BY x.date_key, x.sku_id) AS c
    FULL JOIN (SELECT p.date_key, dp.sku_id, p.product_views, p.add_to_cart, p.purchased_lines,
                      d.date_day BETWEEN dp.valid_from AND coalesce(dp.valid_to, 'infinity') AS version_ok,
                      count(*) OVER (PARTITION BY p.date_key, dp.sku_id) AS rows_per_sku
               FROM mart.fact_product_funnel_daily AS p
               JOIN mart.dim_product AS dp ON dp.product_key = p.product_key
               JOIN mart.dim_date AS d ON d.date_key = p.date_key) AS f
           ON f.date_key = c.date_key AND f.sku_id = c.sku_id
    WHERE c.date_key IS NULL
       OR f.date_key IS NULL
       OR f.product_views <> c.views
       OR f.add_to_cart <> c.carts
       OR f.purchased_lines <> c.lines
       OR NOT f.version_ok
       OR f.rows_per_sku > 1
    UNION ALL
    -- J-33: każdy koszyk z core ma jeden wiersz w fact_cart i odwrotnie; zamieniony na zamówienie, gdy zamówienie
    -- powstało w ciągu 24 h, porzucony, gdy ma produkt, a zamówienia w tym czasie nie było (R-09)
    SELECT 'J-33', 'koszyk w core bez wiersza w fact_cart albo odwrotnie, albo z inną zamianą lub porzuceniem (R-09)',
           count(*), min(coalesce(c.cart_id, f.cart_id))::text
    FROM (SELECT k.cart_id, core.date_key(core.warsaw_date(k.created_at)) AS date_key, k.item_count,
                 coalesce(o.ordered_at <= k.created_at + interval '24 hours', FALSE) AS is_converted
          FROM core.cart AS k
          LEFT JOIN core.sales_order AS o ON o.order_id = k.order_id) AS c
    FULL JOIN mart.fact_cart AS f ON f.cart_id = c.cart_id
    WHERE c.cart_id IS NULL
       OR f.cart_id IS NULL
       OR f.created_date_key <> c.date_key
       OR f.item_count <> c.item_count
       OR f.is_converted <> c.is_converted
       OR f.is_abandoned <> (c.item_count > 0 AND NOT c.is_converted)
    UNION ALL
    -- J-34: koszt kampanii dziennie taki sam w core i w mart, komplet wierszy w obie strony (FR-17)
    SELECT 'J-34', 'koszt kampanii w core bez wiersza w fact_campaign_cost albo odwrotnie, albo z inną kwotą (FR-17)',
           count(*), min(coalesce(c.campaign_code, m.campaign_code))
    FROM (SELECT core.date_key(k.cost_date) AS date_key, g.campaign_code, k.cost_net_pln
          FROM core.campaign_cost AS k
          JOIN core.campaign AS g ON g.campaign_id = k.campaign_id) AS c
    FULL JOIN (SELECT f.date_key, d.campaign_code, f.cost_net_pln
               FROM mart.fact_campaign_cost AS f
               JOIN mart.dim_campaign AS d ON d.campaign_key = f.campaign_key) AS m
           ON m.date_key = c.date_key AND m.campaign_code = c.campaign_code
    WHERE c.date_key IS NULL OR m.date_key IS NULL OR m.cost_net_pln <> c.cost_net_pln
    UNION ALL
    -- J-35: plan sprzedaży taki sam w core i w mart; plan całej firmy (pusty kanał) to kanał 0 „Cała firma” (K-17)
    SELECT 'J-35', 'plan sprzedaży w core bez wiersza w fact_sales_plan albo odwrotnie, albo z inną kwotą (K-17)',
           count(*), min(coalesce(c.plan_version, m.plan_version))
    FROM (SELECT core.date_key(p.plan_month) AS month_date_key, coalesce(ch.channel_code, 'ALL') AS channel_code,
                 p.plan_version, p.net_plan_pln
          FROM core.sales_plan AS p
          LEFT JOIN core.channel AS ch ON ch.channel_id = p.channel_id) AS c
    FULL JOIN (SELECT f.month_date_key, d.channel_code, f.plan_version, f.net_plan_pln
               FROM mart.fact_sales_plan AS f
               JOIN mart.dim_channel AS d ON d.channel_key = f.channel_key) AS m
           ON m.month_date_key = c.month_date_key AND m.channel_code = c.channel_code
          AND m.plan_version = c.plan_version
    WHERE c.plan_version IS NULL OR m.plan_version IS NULL OR m.net_plan_pln <> c.net_plan_pln
    UNION ALL
    -- J-36: wersje klienta i produktu w mart odpowiadają historii w core jeden do jednego (ADR-004). Wersja klienta to
    -- wersja segmentu (ten sam początek, koniec i segment), a klient bez historii segmentu ma jedną otwartą wersję
    -- „nieustalony”. Wersja produktu to wersja kosztu SKU (ten sam początek, koniec i koszt), a SKU bez kosztu ma jedną
    -- otwartą wersję bez kosztu. Atrybuty SCD1 (miasto, kod, nazwy, marka, kategoria, flagi) są jak w core we wszystkich
    -- wersjach, a wersja bieżąca to ta bez końca.
    SELECT 'J-36', 'wersja klienta albo produktu w mart niezgodna z core: okres, segment, koszt albo atrybuty (ADR-004)',
           count(*), min(x.dim_key)::text
    FROM (SELECT coalesce(d.customer_key, v.customer_id) AS dim_key
          FROM (SELECT c.customer_key, c.customer_id, c.segment, c.valid_from, c.valid_to
                FROM mart.dim_customer AS c
                WHERE c.customer_key <> -1
                  AND EXISTS (SELECT 1 FROM core.customer_segment_version AS s WHERE s.customer_id = c.customer_id)) AS d
          FULL JOIN core.customer_segment_version AS v
                 ON v.customer_id = d.customer_id AND v.valid_from = d.valid_from
          WHERE d.customer_key IS NULL
             OR v.customer_id IS NULL
             OR d.valid_to IS DISTINCT FROM v.valid_to
             OR d.segment <> v.segment
          UNION ALL
          SELECT c.customer_id
          FROM core.customer AS c
          WHERE NOT EXISTS (SELECT 1 FROM core.customer_segment_version AS s WHERE s.customer_id = c.customer_id)
            AND (SELECT count(*) FILTER (WHERE d.segment = 'nieustalony' AND d.valid_to IS NULL) || '/' || count(*)
                 FROM mart.dim_customer AS d
                 WHERE d.customer_id = c.customer_id) <> '1/1'
          UNION ALL
          SELECT d.customer_key
          FROM mart.dim_customer AS d
          LEFT JOIN core.customer AS c ON c.customer_id = d.customer_id
          WHERE d.customer_key <> -1
            AND (c.customer_id IS NULL
                 OR d.city IS DISTINCT FROM c.city
                 OR d.postal_code IS DISTINCT FROM c.postal_code
                 OR d.is_current <> (d.valid_to IS NULL))
          UNION ALL
          SELECT coalesce(d.product_key, v.sku_id)
          FROM (SELECT p.product_key, p.sku_id, p.unit_cost_pln, p.valid_from, p.valid_to
                FROM mart.dim_product AS p
                WHERE EXISTS (SELECT 1 FROM core.sku_cost_version AS s WHERE s.sku_id = p.sku_id)) AS d
          FULL JOIN core.sku_cost_version AS v ON v.sku_id = d.sku_id AND v.valid_from = d.valid_from
          WHERE d.product_key IS NULL
             OR v.sku_id IS NULL
             OR d.valid_to IS DISTINCT FROM v.valid_to
             OR d.unit_cost_pln IS DISTINCT FROM v.unit_cost_pln
          UNION ALL
          SELECT s.sku_id
          FROM core.sku AS s
          WHERE NOT EXISTS (SELECT 1 FROM core.sku_cost_version AS v WHERE v.sku_id = s.sku_id)
            AND (SELECT count(*) FILTER (WHERE d.unit_cost_pln IS NULL AND d.valid_to IS NULL) || '/' || count(*)
                 FROM mart.dim_product AS d
                 WHERE d.sku_id = s.sku_id) <> '1/1'
          UNION ALL
          SELECT d.product_key
          FROM mart.dim_product AS d
          LEFT JOIN core.sku AS s ON s.sku_id = d.sku_id
          LEFT JOIN core.product AS p ON p.product_id = s.product_id
          LEFT JOIN core.brand AS b ON b.brand_id = p.brand_id
          LEFT JOIN core.category AS k ON k.category_id = p.category_id
          LEFT JOIN core.category AS u ON u.category_id = k.parent_category_id
          WHERE s.sku_id IS NULL
             OR d.sku_code <> s.sku_code
             OR d.sku_name <> s.variant_name
             OR d.product_name IS DISTINCT FROM p.product_name
             OR d.brand_name IS DISTINCT FROM b.brand_name
             OR d.category_id IS DISTINCT FROM p.category_id
             OR d.category_name IS DISTINCT FROM coalesce(u.category_name, k.category_name)
             OR d.subcategory_name IS DISTINCT FROM CASE WHEN u.category_id IS NOT NULL THEN k.category_name END
             OR d.is_bundle <> s.is_bundle
             OR d.is_seasonal <> s.is_seasonal
             OR d.is_active <> s.is_active
             OR d.is_current <> (d.valid_to IS NULL)) AS x
    UNION ALL
    -- J-37: wymiary słownikowe i kalendarz są takie jak w core, komplet w obie strony według kodu (SCD1), a rekordy
    -- specjalne mają klucze, kody i nazwy z etapu 4: kanał 0 „Cała firma”, -1 nieznany, kampanie -1 i -2, brak promocji,
    -- nieznany magazyn, przewoźnik, przyczyna, SKU, klient nieustalony i dzień -1 bez daty.
    SELECT 'J-37', 'wymiar w mart niezgodny ze słownikiem albo kalendarzem w core, albo zmieniony rekord specjalny', count(*),
           min(x.code)
    FROM (SELECT coalesce(d.channel_code, c.channel_code) AS code
          FROM (SELECT * FROM mart.dim_channel WHERE channel_key NOT IN (0, -1)) AS d
          FULL JOIN core.channel AS c ON c.channel_code = d.channel_code
          WHERE d.channel_code IS NULL OR c.channel_code IS NULL OR d.channel_name <> c.channel_name
          UNION ALL
          SELECT coalesce(d.campaign_code, c.campaign_code)
          FROM (SELECT * FROM mart.dim_campaign WHERE campaign_key NOT IN (-1, -2)) AS d
          FULL JOIN (SELECT * FROM core.campaign WHERE campaign_id <> -1) AS c ON c.campaign_code = d.campaign_code
          WHERE d.campaign_code IS NULL
             OR c.campaign_code IS NULL
             OR d.campaign_name <> c.campaign_name
             OR d.platform <> c.platform
             OR d.source <> c.source
             OR d.medium <> c.medium
          UNION ALL
          SELECT coalesce(d.promotion_code, c.promotion_code)
          FROM (SELECT * FROM mart.dim_promotion WHERE promotion_key <> -1) AS d
          FULL JOIN core.promotion AS c ON c.promotion_code = d.promotion_code
          WHERE d.promotion_code IS NULL OR c.promotion_code IS NULL OR d.promotion_name <> c.promotion_name
          UNION ALL
          SELECT coalesce(d.warehouse_code, c.warehouse_code)
          FROM (SELECT * FROM mart.dim_warehouse WHERE warehouse_key <> -1) AS d
          FULL JOIN core.warehouse AS c ON c.warehouse_code = d.warehouse_code
          WHERE d.warehouse_code IS NULL OR c.warehouse_code IS NULL OR d.warehouse_name <> c.warehouse_name
          UNION ALL
          SELECT coalesce(d.carrier_code, c.carrier_code)
          FROM (SELECT * FROM mart.dim_carrier WHERE carrier_key <> -1) AS d
          FULL JOIN core.carrier AS c ON c.carrier_code = d.carrier_code
          WHERE d.carrier_code IS NULL OR c.carrier_code IS NULL OR d.carrier_name <> c.carrier_name
          UNION ALL
          SELECT coalesce(d.reason_code, c.reason_code)
          FROM (SELECT * FROM mart.dim_return_reason WHERE reason_key <> -1) AS d
          FULL JOIN (SELECT * FROM core.return_reason WHERE reason_id <> -1) AS c ON c.reason_code = d.reason_code
          WHERE d.reason_code IS NULL
             OR c.reason_code IS NULL
             OR d.reason_name <> c.reason_name
             OR d.is_quality <> c.is_quality
          UNION ALL
          SELECT coalesce(d.date_day, c.date_day)::text
          FROM (SELECT * FROM mart.dim_date WHERE date_key <> -1) AS d
          FULL JOIN core.calendar_day AS c ON c.date_day = d.date_day
          WHERE d.date_key IS NULL
             OR c.date_day IS NULL
             OR d.date_key <> core.date_key(c.date_day)
             OR d.iso_week IS DISTINCT FROM c.iso_week
             OR d.month_start IS DISTINCT FROM c.month_start
             OR d.year IS DISTINCT FROM c.year
             OR d.is_working_day <> c.is_working_day
             OR d.is_holiday <> c.is_holiday
          UNION ALL
          SELECT s.dim || ' ' || s.dim_key
          FROM (VALUES ('channel', 0, 'ALL|Cała firma'),
                       ('channel', -1, 'NIEZNANY|Nieznany kanał'),
                       ('campaign', -1, 'NIEPRZYPISANE|Nieprzypisane (brak sesji, brak zgody albo nieznany kod)|brak|brak|brak'),
                       ('campaign', -2, 'BRAK-KAMPANII|Brak kampanii|brak|brak|brak'),
                       ('promotion', -1, 'BEZ-PROMOCJI|Bez promocji'),
                       ('warehouse', -1, 'NIEZNANY|Nieznany magazyn'),
                       ('carrier', -1, 'NIEZNANY|Nieznany przewoźnik'),
                       ('reason', -1, 'NIEZNANA|Nieznana przyczyna|f'),
                       ('product', -1, '-1|NIEZNANY|Nieznany SKU|1900-01-01'),
                       ('customer', -1, '-1|nieustalony|||t|1900-01-01|'),
                       ('date', -1, '||||f|f')) AS s (dim, dim_key, attrs)
          WHERE NOT EXISTS (
              SELECT 1
              FROM (SELECT 'channel' AS dim, channel_key AS dim_key, concat_ws('|', channel_code, channel_name) AS attrs
                    FROM mart.dim_channel
                    UNION ALL
                    SELECT 'campaign', campaign_key, concat_ws('|', campaign_code, campaign_name, platform, source, medium)
                    FROM mart.dim_campaign
                    UNION ALL
                    SELECT 'promotion', promotion_key, concat_ws('|', promotion_code, promotion_name) FROM mart.dim_promotion
                    UNION ALL
                    SELECT 'warehouse', warehouse_key, concat_ws('|', warehouse_code, warehouse_name) FROM mart.dim_warehouse
                    UNION ALL
                    SELECT 'carrier', carrier_key, concat_ws('|', carrier_code, carrier_name) FROM mart.dim_carrier
                    UNION ALL
                    SELECT 'reason', reason_key, concat_ws('|', reason_code, reason_name, CASE WHEN is_quality THEN 't' ELSE 'f' END)
                    FROM mart.dim_return_reason
                    UNION ALL
                    SELECT 'product', product_key, concat_ws('|', sku_id, sku_code, sku_name, valid_from) FROM mart.dim_product
                    UNION ALL
                    SELECT 'customer', customer_key,
                           concat(customer_id, '|', segment, '|', city, '|', postal_code, '|',
                                  CASE WHEN is_current THEN 't' ELSE 'f' END, '|', valid_from, '|', valid_to)
                    FROM mart.dim_customer
                    UNION ALL
                    SELECT 'date', date_key,
                           concat(date_day, '|', iso_week, '|', month_start, '|', year, '|',
                                  CASE WHEN is_working_day THEN 't' ELSE 'f' END, '|', CASE WHEN is_holiday THEN 't' ELSE 'f' END)
                    FROM mart.dim_date) AS d
              WHERE d.dim = s.dim AND d.dim_key = s.dim_key AND d.attrs = s.attrs)) AS x
    UNION ALL
    -- J-38: wyjaśnienie rozbieżności ze źródłem (FR-30). Wiersze powstają z rejestru odrzuceń i z uzgodnienia kwot
    -- zamówienia (etap 4). Przyczyna z rejestru (każda poza RZ-07, RZ-10 i BRAK) ma w nim wpis z tym samym kluczem,
    -- kodem, opisem, rodzajem rekordu, przebiegiem i plikiem. Plik i wiersz pliku są podane razem, wiersz mieści się
    -- w pliku, a plik pochodzi z tego przebiegu. Rekord źródłowy ma jeden wiersz na przyczynę w przebiegu. Rozbieżność
    -- zamówienia wskazuje zamówienie z core („KANAŁ|numer”), ma jego kanał i miesiąc sprzedaży (płatności, a bez niej
    -- złożenia). Przy różnicy wartości (RZ-07, RZ-08) kwota raportu to wartość netto pozycji zamówienia w
    -- fact_sales_line; kwoty różnicy prowizji (RZ-10) sprawdza J-03.
    SELECT 'J-38', 'wiersz wyjaśnienia rozbieżności niezgodny z rejestrem odrzuceń, plikiem, zamówieniem albo raportem (FR-30)',
           count(*), min(f.source_record_id)
    FROM (SELECT r.*, count(*) OVER (PARTITION BY r.run_id, r.record_type, r.source_record_id, r.reason_code) AS rows_per_record
          FROM mart.fact_source_reconciliation AS r) AS f
    LEFT JOIN mart.dim_channel AS dc ON dc.channel_key = f.channel_key
    LEFT JOIN staging.load_file AS lf ON lf.load_file_id = f.load_file_id
    LEFT JOIN (SELECT o.order_id, ch.channel_code, ch.channel_code || '|' || o.order_number AS record_key,
                      core.date_key(date_trunc('month', core.warsaw_date(coalesce(o.paid_at, o.ordered_at)))::date)
                          AS month_date_key
               FROM core.sales_order AS o
               JOIN core.channel AS ch ON ch.channel_id = o.channel_id
               WHERE (ch.channel_code, o.order_number) IN (
                   SELECT split_part(r.source_record_id, '|', 1), split_part(r.source_record_id, '|', 2)
                   FROM mart.fact_source_reconciliation AS r
                   WHERE r.record_type = 'zamówienie')) AS o
           ON f.record_type = 'zamówienie' AND o.record_key = f.source_record_id
    LEFT JOIN (SELECT s.order_id, sum(s.line_net_pln) AS net
               FROM mart.fact_sales_line AS s
               GROUP BY s.order_id) AS sl ON sl.order_id = o.order_id
    WHERE f.rows_per_record > 1
       OR (f.reason_code NOT IN ('BRAK', 'RZ-07', 'RZ-10')
           AND NOT EXISTS (SELECT 1 FROM staging.reject_log AS r
                           WHERE r.record_key = f.source_record_id
                             AND r.reason_code = f.reason_code
                             AND r.run_id = f.run_id
                             AND r.load_file_id IS NOT DISTINCT FROM f.load_file_id
                             AND left(r.reason_text, length(f.reason_text)) = f.reason_text
                             AND (r.table_name IN ('shop_orders', 'marketplace_orders', 'shop_order_lines',
                                                   'marketplace_order_lines')) = (f.record_type = 'zamówienie')))
       OR ((f.load_file_id IS NULL) <> (f.row_no IS NULL))
       OR (f.row_no IS NOT NULL AND (lf.load_file_id IS NULL OR f.row_no > lf.row_count))
       OR (f.load_file_id IS NOT NULL AND lf.run_id IS DISTINCT FROM f.run_id)
       OR (f.record_type = 'zamówienie'
           AND (o.record_key IS NULL
                OR dc.channel_code IS DISTINCT FROM o.channel_code
                OR f.month_date_key <> o.month_date_key
                OR (f.reason_code IN ('RZ-07', 'RZ-08') AND f.reported_amount_pln <> coalesce(sl.net, 0))))
$$;

-- Uprawnienia: funkcje core są dla transformacji (ADR-002) ---------------------------------------

REVOKE ALL ON FUNCTION core.required_ship_day(timestamptz), core.working_days_between(date, date),
                       core.lock_order_line(bigint),
                       core.payment_correction_issue(varchar, numeric, varchar, date, date),
                       core.check_rma_payment_correction(), core.refund_balance(bigint), core.check_refund_limit(),
                       core.quality_check()
    FROM public;
GRANT EXECUTE ON FUNCTION core.required_ship_day(timestamptz), core.working_days_between(date, date),
                          core.lock_order_line(bigint),
                          core.payment_correction_issue(varchar, numeric, varchar, date, date),
                          core.check_rma_payment_correction(), core.refund_balance(bigint), core.check_refund_limit(),
                          core.quality_check()
    TO gb_transform;

-- Opisy (NFR-12) ----------------------------------------------------------------------------------

COMMENT ON COLUMN core.rma_line.correction_net_pln IS
    'Kwota netto korekty płatności ze źródła, większa od 0; tylko w sprawie payment_correction (etap 5, DEF-RT05)';
COMMENT ON COLUMN mart.fact_sales_correction.is_payment_correction IS
    'Korekta płatności (kwota ze źródła, bez zwrotu sztuk) zamiast zwrotu sztuk (FR-08)';
COMMENT ON FUNCTION core.required_ship_day(timestamptz) IS
    'Dzień, w którym paczka powinna wyjść: dzień płatności, jeśli roboczy i do 14:00 włącznie, inaczej następny roboczy (FR-21)';
COMMENT ON FUNCTION core.working_days_between(date, date) IS
    'Dni robocze od dnia nadania włącznie do dnia doręczenia bez niego; brak daty daje NULL (FR-21)';
COMMENT ON FUNCTION core.payment_correction_issue(varchar, numeric, varchar, date, date) IS
    'Opis niezgodności pozycji sprawy z rodzajem sprawy (kwota korekty płatności); NULL, gdy pozycja jest poprawna';
COMMENT ON FUNCTION core.check_rma_payment_correction() IS
    'Wyzwalacz FR-08 (przy COMMIT): kwota korekty płatności tylko w sprawie korekty płatności i obowiązkowa po decyzji';
COMMENT ON FUNCTION core.lock_order_line(bigint) IS
    'Blokada pozycji zamówienia przed sprawdzeniem limitu (B-04, FR-08); zapis tylko przy READ COMMITTED';
COMMENT ON FUNCTION core.check_shipment_line_quantity() IS
    'Wyzwalacz B-04: suma sztuk pozycji we wszystkich paczkach nie większa niż w pozycji; pozycja zablokowana przed sumą';
COMMENT ON FUNCTION core.refund_balance(bigint) IS
    'Zwroty pieniędzy na pozycji pierwotnej: sprzedane i zwrócone sztuki, wartość, powtórzone sztuki (FR-08, DEF-RT06)';
COMMENT ON FUNCTION core.check_refund_limit() IS
    'Wyzwalacz FR-08 (przy COMMIT): zwroty pieniędzy pozycji nie przekraczają sprzedanych sztuk ani wartości pozycji';
COMMENT ON FUNCTION core.quality_check() IS
    'Kontrole jakości B-03, B-04, B-07, B-08, B-16 i J-01–J-38: reguły i zgodność każdej tabeli mart z core (R-07, NFR-02)';

COMMIT;
