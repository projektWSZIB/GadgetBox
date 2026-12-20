-- Poprawki po reteście GB-09 (20.12.2026):
--   FR-08  korekta sprzedaży tylko do sprawy rozstrzygniętej jako refund, na tyle sztuk, ile w sprawie (DEF-RT04)
--   FR-08  zmiana rozstrzygnięcia, dnia decyzji, pozycji albo liczby sztuk nie zostawia starej korekty (DEF-RT02, DEF-RT04)
--   B-16   przeniesienie pozycji do innego zamówienia nie zostawia jej w paczce ani sprawie starego (DEF-RT01)
--   J-14–J-20 nowe kontrole jakości: korekty, ich klucze i kwoty, prowizja i przyczyny zwrotu w mart (CR-01–CR-04)
--   RZ-03, RZ-04 rekordy -1 w core dla nieznanej kampanii i nieznanej przyczyny zwrotu
--   J-03   rozbieżność prowizji RZ-10 wpisana do uzgodnienia z właściwymi kwotami nie jest naruszeniem
--   core.assert_quality() zatrzymuje publikację mart, gdy którakolwiek kontrola ma naruszenia (DEF-RT01, DEF-RT02)
-- Wyzwalacze B-16 i FR-08 działają przy COMMIT (DEFERRABLE INITIALLY DEFERRED) i sprawdzają stan końcowy (CR-05).
-- Transformacja może więc zmienić sprawę i korektę albo pozycję, paczkę i sprawę w dowolnej kolejności,
-- a transakcja, która zostawia niespójny stan, zostanie odrzucona.
-- Migracja jest idempotentna: CREATE OR REPLACE i DROP TRIGGER IF EXISTS.
BEGIN;
SET LOCAL client_min_messages TO warning;

-- Rekordy specjalne dla rozbieżności RZ-03 i RZ-04 (etap 5) ----------------------------------------
-- Kody takie same jak w mart.dim_campaign i mart.dim_return_reason, więc transformacja nie musi ich tłumaczyć.

INSERT INTO core.campaign (campaign_id, campaign_code, platform, campaign_name, source, medium)
VALUES (-1, 'NIEPRZYPISANE', 'brak', 'Nieprzypisane (nieznany kod kampanii)', 'brak', 'brak')
ON CONFLICT DO NOTHING;
INSERT INTO core.return_reason (reason_id, reason_code, reason_name, is_quality)
VALUES (-1, 'NIEZNANA', 'Nieznana przyczyna', FALSE) ON CONFLICT DO NOTHING;

-- Korekta sprzedaży zgodna z pozycją sprawy (B-16, FR-08, DEF-RT04) ---------------------------------
-- Sprawdzamy stan z końca transakcji: korekta mogła się w niej zmienić kilka razy albo zostać usunięta.
-- FOR SHARE: równoległa zmiana rozstrzygnięcia czeka, aż korekta zostanie zapisana, i odwrotnie.

CREATE OR REPLACE FUNCTION core.check_sales_correction() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_rma  core.rma_line%ROWTYPE;
BEGIN
    SELECT * INTO NEW FROM core.sales_correction WHERE correction_id = NEW.correction_id;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    SELECT * INTO v_rma FROM core.rma_line WHERE rma_line_id = NEW.rma_line_id FOR SHARE;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    IF v_rma.order_line_id <> NEW.order_line_id THEN
        RAISE EXCEPTION 'B-16: korekta dotyczy pozycji %, a pozycja sprawy RMA to %', NEW.order_line_id, v_rma.order_line_id
              USING ERRCODE = 'check_violation';
    END IF;
    IF v_rma.resolution_code IS DISTINCT FROM 'refund' THEN
        RAISE EXCEPTION 'FR-08: korekta do pozycji sprawy % z rozstrzygnięciem %, a wymagane jest refund',
                        NEW.rma_line_id, coalesce(v_rma.resolution_code, 'brak')
              USING ERRCODE = 'check_violation';
    END IF;
    IF v_rma.decided_on IS NULL THEN
        RAISE EXCEPTION 'FR-08: korekta do pozycji sprawy % bez decyzji (decided_on)', NEW.rma_line_id
              USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.approved_on <> v_rma.decided_on THEN
        RAISE EXCEPTION 'FR-08: korekta z dniem %, a decyzja w sprawie zapadła %', NEW.approved_on, v_rma.decided_on
              USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.quantity <> v_rma.quantity THEN
        RAISE EXCEPTION 'FR-08: korekta na % szt., a pozycja sprawy % ma % szt.',
                        NEW.quantity, NEW.rma_line_id, v_rma.quantity
              USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS sales_correction_rma_fr08 ON core.sales_correction;
CREATE CONSTRAINT TRIGGER sales_correction_rma_fr08
    AFTER INSERT OR UPDATE OF order_line_id, rma_line_id, approved_on, quantity ON core.sales_correction
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION core.check_sales_correction();

-- Późniejsza zmiana pozycji sprawy, do której jest już korekta (DEF-RT02, DEF-RT04) ------------------
-- Sprawdzamy stan z końca transakcji, a nie NEW, bo wiersz mógł się w niej zmienić kilka razy.

CREATE OR REPLACE FUNCTION core.check_rma_change_keeps_correction() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_correction  bigint;
BEGIN
    SELECT k.correction_id INTO v_correction
    FROM core.rma_line AS r
    JOIN core.sales_correction AS k USING (rma_line_id)
    WHERE r.rma_line_id = NEW.rma_line_id
      AND (r.resolution_code IS DISTINCT FROM 'refund'
           OR r.decided_on IS DISTINCT FROM k.approved_on
           OR r.order_line_id <> k.order_line_id
           OR r.quantity <> k.quantity);
    IF FOUND THEN
        RAISE EXCEPTION 'FR-08: po zmianie pozycji sprawy % korekta % jest z nią niezgodna; popraw albo usuń ją w tej samej transakcji',
                        NEW.rma_line_id, v_correction
              USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS rma_line_change_fr08 ON core.rma_line;
CREATE CONSTRAINT TRIGGER rma_line_change_fr08
    AFTER UPDATE OF resolution_code, decided_on, order_line_id, quantity ON core.rma_line
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION core.check_rma_change_keeps_correction();

-- Pozycja, paczka i sprawa z tego samego zamówienia (B-16, DEF-RT01, CR-05) ---------------------------
-- Jedna funkcja dla pięciu tabel. Działa przy COMMIT i sprawdza stan końcowy wokół zmienionego wiersza, więc
-- pozycję, paczkę i sprawę można przenieść do innego zamówienia w dowolnej kolejności. Zastępuje wyzwalacze
-- BEFORE z migracji 009, które odrzucały pierwszą z tych zmian, zanim transakcja doszła do spójnego stanu.

CREATE OR REPLACE FUNCTION core.check_same_order_b16() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_row       jsonb := to_jsonb(NEW);
    v_line      bigint := (v_row ->> 'order_line_id')::bigint;
    v_shipment  bigint := (v_row ->> 'shipment_id')::bigint;
    v_case      bigint := (v_row ->> 'rma_case_id')::bigint;
    v_problem   record;
BEGIN
    SELECT x.parent, x.order_line_id, x.parent_order, x.line_order INTO v_problem
    FROM (SELECT format('paczka %s', s.shipment_id) AS parent, l.order_line_id, s.order_id AS parent_order,
                 l.order_id AS line_order
          FROM core.shipment_line AS sl
          JOIN core.shipment AS s USING (shipment_id)
          JOIN core.sales_order_line AS l USING (order_line_id)
          WHERE s.order_id <> l.order_id
            AND (sl.shipment_id = v_shipment OR sl.order_line_id = v_line)
          UNION ALL
          SELECT format('sprawa RMA %s', c.rma_case_id), l.order_line_id, c.order_id, l.order_id
          FROM core.rma_line AS r
          JOIN core.rma_case AS c USING (rma_case_id)
          JOIN core.sales_order_line AS l USING (order_line_id)
          WHERE c.order_id <> l.order_id
            AND (r.rma_case_id = v_case OR r.order_line_id = v_line)) AS x
    LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION 'B-16: % należy do zamówienia %, a jej pozycja % do zamówienia %',
                        v_problem.parent, v_problem.parent_order, v_problem.order_line_id, v_problem.line_order
              USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS shipment_line_same_order_b16 ON core.shipment_line;
CREATE CONSTRAINT TRIGGER shipment_line_same_order_b16
    AFTER INSERT OR UPDATE OF shipment_id, order_line_id ON core.shipment_line
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION core.check_same_order_b16();

DROP TRIGGER IF EXISTS rma_line_same_order_b16 ON core.rma_line;
CREATE CONSTRAINT TRIGGER rma_line_same_order_b16
    AFTER INSERT OR UPDATE OF rma_case_id, order_line_id ON core.rma_line
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION core.check_same_order_b16();

DROP TRIGGER IF EXISTS shipment_order_change_b16 ON core.shipment;
CREATE CONSTRAINT TRIGGER shipment_order_change_b16
    AFTER UPDATE OF order_id ON core.shipment
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION core.check_same_order_b16();

DROP TRIGGER IF EXISTS rma_case_order_change_b16 ON core.rma_case;
CREATE CONSTRAINT TRIGGER rma_case_order_change_b16
    AFTER UPDATE OF order_id ON core.rma_case
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION core.check_same_order_b16();

DROP TRIGGER IF EXISTS sales_order_line_order_change_b16 ON core.sales_order_line;
CREATE CONSTRAINT TRIGGER sales_order_line_order_change_b16
    AFTER UPDATE OF order_id ON core.sales_order_line
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION core.check_same_order_b16();

-- Funkcje poprzednich wyzwalaczy B-16 nie są już używane.
DROP FUNCTION IF EXISTS core.check_line_same_order();
DROP FUNCTION IF EXISTS core.check_order_change_keeps_lines();
DROP FUNCTION IF EXISTS core.check_line_order_change();

-- Kontrole jakości (R-07: co najmniej 10, mamy 25) ------------------------------------------------
-- Pełna definicja z 009 z siedmioma nowymi kontrolami na końcu (od J-14 do J-20) i dopuszczoną rozbieżnością RZ-10 w J-03.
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
    WHERE k.correction_id IS NULL
       OR f.correction_id IS NULL
       OR f.order_line_id <> k.order_line_id
       OR f.approval_date_key <> core.date_key(k.approved_on)
       OR f.quantity <> k.quantity
       OR f.net_amount_pln <> k.net_amount_pln
       OR f.cogs_reversal_pln IS DISTINCT FROM k.cost_amount_pln
       OR f.returned_to_stock <> k.returned_to_stock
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
    -- J-19: kwota i koszt korekty wyliczone z pozycji (FR-08, CR-03). Kwota to wartość netto pozycji razy zwrócone sztuki
    -- przez sprzedane, w groszach. Przy kilku zwrotach jednej pozycji zaokrąglamy narastająco (kolejno dniem decyzji
    -- i numerem korekty), więc zwrot wszystkich sztuk daje dokładnie całą wartość pozycji. Koszt odwracamy tylko przy
    -- powrocie do zapasu sprzedażnego i pełnym koszcie; przy koszcie niepełnym albo jego braku zostaje pusty.
    SELECT 'J-19', 'kwota, koszt albo powrót do zapasu w korekcie niezgodne z pozycją sprawy (FR-08)', count(*),
           min(x.correction_id)::text
    FROM (SELECT k.correction_id, k.quantity, k.net_amount_pln, k.cost_amount_pln, k.returned_to_stock,
                 l.quantity AS line_quantity, l.line_net_pln, l.unit_cost_pln, l.cost_status, r.returned_to_sale_on,
                 sum(k.quantity) OVER (PARTITION BY k.order_line_id ORDER BY k.approved_on, k.correction_id) AS returned_quantity
          FROM core.sales_correction AS k
          JOIN core.sales_order_line AS l USING (order_line_id)
          JOIN core.rma_line AS r USING (rma_line_id)) AS x
    WHERE x.net_amount_pln <> round(x.line_net_pln * (x.returned_quantity - x.quantity) / x.line_quantity, 2)
                              - round(x.line_net_pln * x.returned_quantity / x.line_quantity, 2)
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
$$;

-- Blokada publikacji (DEF-RT01, DEF-RT02) ----------------------------------------------------------
-- Ostatnie polecenie publikacji przed COMMIT, w tej samej transakcji co ładowanie całego mart. Wyjątek wycofuje
-- całe ładowanie mart, więc raport widzi dalej poprzednią, poprawną wersję danych (ADR-005, GB-31).

CREATE OR REPLACE FUNCTION core.assert_quality() RETURNS void
LANGUAGE plpgsql STABLE
AS $$
DECLARE
    v_failed  text;
BEGIN
    SELECT string_agg(format('%s: %s (np. %s)', rule_code, violations, coalesce(example, 'brak klucza')), '; ' ORDER BY rule_code)
    INTO v_failed
    FROM core.quality_check()
    WHERE violations <> 0;
    IF v_failed IS NOT NULL THEN
        RAISE EXCEPTION 'Publikacja mart zatrzymana, naruszenia kontroli jakości: %', v_failed
              USING ERRCODE = 'check_violation';
    END IF;
END $$;

-- Uprawnienia: funkcje core są dla transformacji (ADR-002) ---------------------------------------

REVOKE ALL ON FUNCTION core.check_sales_correction(), core.check_rma_change_keeps_correction(),
                       core.check_same_order_b16(), core.quality_check(), core.assert_quality()
    FROM public;
GRANT EXECUTE ON FUNCTION core.check_sales_correction(), core.check_rma_change_keeps_correction(),
                          core.check_same_order_b16(), core.quality_check(), core.assert_quality()
    TO gb_transform;

-- Opisy (NFR-12) ----------------------------------------------------------------------------------

COMMENT ON FUNCTION core.check_sales_correction() IS
    'Wyzwalacz B-16 i FR-08 (przy COMMIT): korekta tylko do pozycji sprawy z refund, z jej dniem decyzji i liczbą sztuk';
COMMENT ON FUNCTION core.check_rma_change_keeps_correction() IS
    'Wyzwalacz FR-08 (przy COMMIT): zmiana pozycji sprawy nie zostawia niezgodnej z nią korekty';
COMMENT ON FUNCTION core.check_same_order_b16() IS
    'Wyzwalacz B-16 (przy COMMIT): pozycja, jej paczka i sprawa RMA należą do tego samego zamówienia po każdej zmianie';
COMMENT ON FUNCTION core.quality_check() IS
    'Kontrole jakości B-03, B-04, B-07, B-08, B-16 i J-01–J-20; poprawny przebieg ma same zera (R-07, NFR-02)';
COMMENT ON FUNCTION core.assert_quality() IS
    'Blokada publikacji: wyjątek, gdy którakolwiek kontrola jakości ma naruszenia; wywołanie na końcu ładowania mart (ADR-005)';

COMMIT;
