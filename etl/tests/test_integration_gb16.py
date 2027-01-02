"""Testy integracyjne GB-14/16 na wydzielonej bazie PostgreSQL 17 (wszystkie migracje z db/migrations).

Uruchomienie (konfiguracja libpq konta administracyjnego testowej instancji):

    $env:GB16_INTEGRATION = '1'
    python -m unittest etl.tests.test_integration_gb16 -v

Test tworzy nową bazę gadgetbox_gb16_it_<losowe>, importuje rolą gb_loader
i usuwa bazę na końcu (GB16_KEEP_DB=1 ją zostawia). GB16_EVIDENCE=<plik>
zapisuje wyniki do dowodu odbioru. Bez GB16_INTEGRATION testy są pomijane.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from collections import Counter
from pathlib import Path

from etl.extract.delivery import inspect_delivery
from etl.tests import dbsetup
from etl.tests.fixture_gb16 import gb11_files, gb12_files, write_big_delivery, write_delivery
from etl.tests.sqlcheck import VERIFY_GB10_GB11, VERIFY_GB16, section

ROOT = Path(__file__).resolve().parents[2]
ENABLED = os.environ.get("GB16_INTEGRATION") == "1"
GB10_SAMPLE = ROOT / "GB-10_generator/dane_sample"
GB11_SAMPLE = Path(os.environ.get("GB16_GB11_SAMPLE", ROOT / "GB-11_generator/raporty/przyklad"))
GB12_SAMPLE = Path(os.environ.get("GB16_GB12_SAMPLE", ROOT / "GB-12_generator/dane_sample/dostawy"))
DAY = "2026-10-15"


@unittest.skipUnless(ENABLED, "Ustaw GB16_INTEGRATION=1 i konfigurację libpq bazy testowej.")
class IntegrationGb16(unittest.TestCase):
    evidence = {}

    @classmethod
    def setUpClass(cls):
        cls.db = f"{dbsetup.DISPOSABLE}{uuid.uuid4().hex[:10]}"
        cls.migrations = dbsetup.create(cls.db)
        os.environ["PGDATABASE"] = cls.db
        os.environ["PGOPTIONS"] = "-c role=gb_loader"
        from etl.staging.importer import connect
        cls.connect = staticmethod(connect)
        cls.admin = dbsetup.admin(cls.db)
        # Zapytania kontrolne z repozytorium wykonujemy rolą gb_transform (jak w README).
        cls.reader = dbsetup.admin(cls.db)
        cls.reader.execute("SET ROLE gb_transform")
        cls.conn = connect()
        cls.temp = tempfile.TemporaryDirectory(prefix="gb16_it_")
        cls.root = Path(cls.temp.name)
        cls.baseline = cls.core_mart()
        cls.evidence.update(database=cls.db, migrations=cls.migrations,
                            server=cls.admin.execute("SELECT version()").fetchone()[0])

    @classmethod
    def tearDownClass(cls):
        target = os.environ.get("GB16_EVIDENCE")
        if target:
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            Path(target).write_text(json.dumps(cls.evidence, ensure_ascii=False, indent=2,
                                               default=str) + "\n", encoding="utf-8")
        cls.conn.close()
        cls.reader.close()
        cls.admin.close()
        cls.temp.cleanup()
        if os.environ.get("GB16_KEEP_DB") != "1":
            dbsetup.drop(cls.db)

    # ------------------------------------------------------------ pomocnicze
    @classmethod
    def core_mart(cls):
        tables = cls.admin.execute(
            """SELECT format('%I.%I', schemaname, tablename) FROM pg_tables
            WHERE schemaname IN ('core','mart') ORDER BY 1""").fetchall()
        return {t: cls.admin.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for (t,) in tables}

    def q(self, sql, args=()):
        return self.admin.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        return self.admin.execute(sql, args).fetchone()[0]

    def deliver(self, name, generator, files, day=DAY, **kwargs):
        return write_delivery(self.root / name, day, generator, files, **kwargs)

    def run_import(self, directory, conn=None, **kwargs):
        from etl.staging.importer import import_delivery
        return import_delivery(conn or self.conn, directory, **kwargs)

    def assert_balanced(self, report):
        """Rejestr = raport, odczytane = przyjęte + odrzucone, zapis = staging."""
        for count in report["counts"]:
            row = self.q("""SELECT rows_read, rows_accepted, rows_rejected FROM staging.load_count
                         WHERE run_id=%s AND step='import' AND table_name=%s""",
                         (count["run_id"], count["table"]))[0]
            self.assertEqual(row, (count["rows_read"], count["rows_accepted"], count["rows_rejected"]))
            self.assertEqual(row[0], row[1] + row[2])
        for item in report["files"]:
            if item["status"] != "loaded":
                continue
            staged = self.one(f"SELECT count(*) FROM staging.{item['table']} WHERE load_file_id=%s",
                              (item["load_file_id"],))
            rejected = self.one("SELECT count(*) FROM staging.reject_log WHERE load_file_id=%s",
                                (item["load_file_id"],))
            self.assertEqual((staged, rejected), (item["rows_accepted"], item["rows_rejected"]))
            self.assertEqual(item["rows_read"], item["manifest_rows"])
            # Pochodzenie: run_id wiersza = run_id pliku, row_no 1..n bez luk wśród przyjętych.
            bad = self.one(
                f"""SELECT count(*) FROM staging.{item['table']} s JOIN staging.load_file f
                USING (load_file_id) WHERE s.load_file_id=%s AND s.run_id<>f.run_id""",
                (item["load_file_id"],))
            self.assertEqual(bad, 0)

    def assert_failure_report(self, report, delivery, expected):
        """Raport awarii: wszystkie pliki rozliczone, w bazie nic z tej dostawy."""
        self.assertEqual(report["status"], "failed")
        self.assertEqual(sorted(f["file"] for f in report["files"]), sorted(f.relative for f in delivery.files))
        self.assertEqual(report["file_statuses"], dict(sorted(expected.items())))
        self.assertEqual((report["counts"], report["committed_rows"]), ([], 0))
        self.assertTrue(all("load_file_id" not in f for f in report["files"]))
        self.assertEqual(self.one("SELECT count(*) FROM staging.delivery WHERE manifest_hash=%s",
                                  (delivery.digest,)), 0)
        self.assertEqual(self.one("SELECT count(*) FROM staging.load_file WHERE file_hash = ANY(%s)",
                                  ([f.digest for f in delivery.files],)), 0)
        runs = list(report["run_ids"].values())
        self.assertEqual(self.one("SELECT count(*) FROM staging.load_count WHERE run_id = ANY(%s)", (runs,)), 0)

    def sql(self, path, label):
        """Sekcja zapytań kontrolnych z repozytorium jako lista słowników."""
        cursor = self.reader.execute(section(path, label))
        names = [c.name for c in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def k11(self, delivery_ids):
        """K11 z verify_gb16.sql dla wskazanych dostaw (dopasowanie: dostawa, plik, przebieg, klucz)."""
        wanted = set(delivery_ids)
        return [r for r in self.sql(VERIFY_GB16, "K11") if r["delivery_id"] in wanted]

    # ------------------------------------------------------------ testy
    def test_01_gb10_sample_regression(self):
        """C: import trzech dostaw GB-10 v1.3.0 (regresja GB-14) z rozliczeniem."""
        reports = [self.run_import(d) for d in sorted((GB10_SAMPLE / "dostawy").iterdir())]
        self.assertEqual([r["status"] for r in reports], ["succeeded"] * 3)
        for r in reports:
            self.assert_balanced(r)
        totals = [sum(c[k] for r in reports for c in r["counts"])
                  for k in ("rows_read", "rows_accepted", "rows_rejected")]
        # Stały wynik poprawionej próbki GB-10 v1.3.0 po pominięciu identycznych plików.
        self.assertEqual(totals, [30_005, 29_986, 19])
        skipped = [f for f in reports[2]["files"] if f["status"] == "skipped_file"]
        self.assertEqual(len(skipped), 8)
        self.assertTrue(all(f["different_occurrence"] for f in skipped))
        cases = self.k11(r["delivery_id"] for r in reports)
        wrong = [c for c in cases if c["wynik"] != "OK"]
        self.assertEqual(len(cases), 41)
        self.assertFalse(wrong, wrong)
        # K11 nie obejmuje wszystkich zależności rodziców przypadków B/RZ.
        # Sprawdź również dokładny multizbiór odrzuceń i obecność zamówień/klientów.
        from etl.tests.reconcile import verify_cases

        qa = verify_cases(self.reader, sorted((GB10_SAMPLE / "dostawy").iterdir())[0])
        self.assertEqual(qa["technical_keys"], 15)
        self.assertEqual(qa["business_available"], 26)
        self.assertTrue(qa["parents_ok"], qa["marketplace_orders"])
        for key in ("technical_missing", "unexpected_rejections", "business_missing"):
            self.assertEqual(qa[key], [], key)
        self.evidence["gb10_sample"] = {
            "rows_read_accepted_rejected": totals,
            "skipped_identical_files_2026_12_01": len(skipped),
            "control_cases_k11": {"cases": len(cases), "ok": len(cases) - len(wrong),
                                  "niezgodne_wada_gb10": []},
            "technical_keys": qa["technical_keys"],
            "business_available": qa["business_available"],
            "parents_ok": qa["parents_ok"],
            "run_ids": [r["run_ids"] for r in reports]}

    def test_02_gb11_sample_delivery(self):
        """B/G: rzeczywiste dostawy przykładowe GB-11: scope_code, liczności, przypadki kontrolne."""
        self.assertTrue(GB11_SAMPLE.is_dir(), f"Brak obowiązkowej próbki GB-11: {GB11_SAMPLE}")
        reports = [self.run_import(d) for d in sorted(GB11_SAMPLE.iterdir())]
        self.assertEqual([r["status"] for r in reports], ["succeeded", "succeeded"])
        for r in reports:
            self.assert_balanced(r)
            self.assertEqual(r["generator"], "GB-11")
        first = reports[0]
        stock = [f for f in first["files"] if f["table"] == "erp_stock"]
        self.assertEqual(sorted(f["scope_code"] for f in stock), ["W1", "W2", "W3"])
        scopes = self.q("""SELECT scope_code, row_count FROM staging.load_file
                        WHERE delivery_id=%s AND file_name LIKE 'erp/stock_%%' ORDER BY 1""",
                        (first["delivery_id"],))
        self.assertEqual([s for s, _ in scopes], ["W1", "W2", "W3"])
        count = next(c for c in first["counts"] if c["table"] == "erp_stock")
        self.assertEqual(count["rows_read"], sum(f["rows_read"] for f in stock))
        # Wiersz stanu ma kod magazynu zgodny z load_file.scope_code.
        self.assertEqual(self.one(
            """SELECT count(*) FROM staging.erp_stock s JOIN staging.load_file f USING (load_file_id)
            WHERE f.delivery_id=%s AND s.warehouse_code<>f.scope_code""", (first["delivery_id"],)), 0)
        cases = self.k11(r["delivery_id"] for r in reports)
        # Aktualna próbka GB-11: 14 przypadków, w tym 4 techniczne (5 rekordów T).
        self.assertEqual(sorted(c["expected_code"] for c in cases),
                         ["B-05", "B-09", "B-13", "B-14", "B-15", "RZ-01", "RZ-03",
                          "RZ-06", "RZ-08", "RZ-09", "T-02", "T-03", "T-04", "T-05"])
        self.assertEqual({c["wynik"] for c in cases}, {"OK"})
        # B-15 pozostaje w staging (brak paczki jest regułą biznesową GB-18).
        carrier = next(f for f in first["files"] if f["file"] == "carrier/shipment_status.jsonl")
        self.assertEqual((carrier["status"], carrier["rows_read"], carrier["rows_accepted"]),
                         ("loaded", 1, 1))
        self.assertEqual(self.q("""SELECT shipment_id, cost_net_pln FROM staging.carrier_shipment_status
                              WHERE load_file_id=%s""", (carrier["load_file_id"],)), [("ERR-PARCEL", None)])
        # Pusty JSONL nadal ma osobną regresję w teście 17 (załadowanie/pominięcie).
        # Wierność danych: JSON boolean -> 'true'/'false', kwota tekstowa bez zmian, null -> NULL.
        flags = self.q("""SELECT DISTINCT has_consent FROM staging.web_sessions
                       WHERE run_id=%s ORDER BY 1""", (first["run_ids"]["web"],))
        self.assertEqual(flags, [("false",), ("true",)])
        self.assertGreater(self.one("""SELECT count(*) FROM staging.web_sessions
                                    WHERE run_id=%s AND utm_source IS NULL""", (first["run_ids"]["web"],)), 0)
        cost = self.one("""SELECT cost_net_pln FROM staging.carrier_shipment_status
                        WHERE run_id=%s AND row_no=1""", (reports[1]["run_ids"]["carrier"],))
        self.assertEqual(cost, "8.30")
        self.evidence["gb11_sample"] = {
            "run_ids": [r["run_ids"] for r in reports],
            "counts": [r["counts"] for r in reports],
            "control_cases_k11": [(c["expected_code"], c["file_name"], c["wynik"]) for c in cases]}

    def test_02b_real_gb12_sample_delivery(self):
        """AC5: rzeczywiste RMA i plan, rozliczenie, K11 oraz powtórzenie importu."""
        self.assertTrue(GB12_SAMPLE.is_dir(), f"Brak obowiązkowej próbki GB-12: {GB12_SAMPLE}")
        directories = sorted(GB12_SAMPLE.iterdir())
        reports = [self.run_import(d) for d in directories]
        self.assertEqual([r["status"] for r in reports], ["succeeded"] * 3)
        counts = Counter()
        rejects = Counter()
        for report in reports:
            self.assertEqual(report["generator"], "GB-12")
            self.assert_balanced(report)
            for item in report["files"]:
                if item["status"] == "loaded":
                    counts[item["table"]] += item["rows_accepted"]
                    rejects.update(item["reject_codes"])
        self.assertEqual(rejects, {"T-02": 2, "T-03": 2, "T-04": 4, "T-05": 2})
        for table in ("rma_cases", "rma_case_lines", "rma_case_status_history",
                      "rma_reason_codes", "plan_sales_plan"):
            self.assertGreater(counts[table], 0, table)
        cases = self.k11(r["delivery_id"] for r in reports)
        self.assertEqual(len(cases), 18)
        self.assertEqual(Counter(c["expected_code"] for c in cases),
                         {"B-02": 1, "B-03": 1, "B-06": 1, "B-10": 3, "B-11": 2,
                          "RZ-04": 1, "RZ-08": 1, "T-02": 2, "T-03": 2, "T-04": 2, "T-05": 2})
        self.assertEqual({c["wynik"] for c in cases}, {"OK"})
        before = {table: self.one(f"SELECT count(*) FROM staging.{table}") for table in counts}
        repeat = [self.run_import(d) for d in directories]
        self.assertEqual([r["status"] for r in repeat], ["skipped_manifest"] * 3)
        self.assertEqual(before, {table: self.one(f"SELECT count(*) FROM staging.{table}") for table in counts})
        self.evidence["gb12_sample"] = {"accepted": dict(counts), "reject_codes": dict(rejects),
                                        "control_cases_k11": [(c["expected_code"], c["file_name"],
                                                               c["wynik"]) for c in cases]}

    def test_03_all_gb16_sources_fixture(self):
        """B: wszystkie 18 tabel GB-16, metadane pochodzenia, NULL kontra zero."""
        r11 = self.run_import(self.deliver("all11", "GB-11", gb11_files("ALL", DAY)))
        r12 = self.run_import(self.deliver("all12", "GB-12", gb12_files("ALL", DAY)))
        self.assertEqual((r11["status"], r12["status"]), ("succeeded", "succeeded"))
        self.assert_balanced(r11)
        self.assert_balanced(r12)
        tables = {c["table"] for c in r11["counts"] + r12["counts"]} - {"control_case"}
        self.assertEqual(len(tables), 18)
        for r in (r11, r12):
            self.assertEqual(sorted(r["run_ids"]), r["sources"])
            first_run = r["run_ids"][sorted(r["run_ids"])[0]]
            self.assertEqual(self.one("SELECT run_id FROM staging.delivery WHERE delivery_id=%s",
                                      (r["delivery_id"],)), first_run)
            files = self.q("""SELECT source_system, run_id FROM staging.load_file
                           WHERE delivery_id=%s""", (r["delivery_id"],))
            self.assertTrue(all(r["run_ids"][s] == run for s, run in files))
            statuses = self.q("SELECT DISTINCT status FROM staging.load_run WHERE run_id = ANY(%s)",
                              (list(r["run_ids"].values()),))
            self.assertEqual(statuses, [("succeeded",)])
        self.assertEqual(r12["sources_not_delivered"], [])
        self.assertIn("erp", r11["sources"])
        # NULL, zero i brak klucza w JSON: '0', '0.00' i NULL pozostają rozróżnione.
        self.assertEqual(self.q("SELECT item_count, order_number FROM staging.web_carts WHERE cart_id='C-ALL-1'"),
                         [("0", None)])
        self.assertEqual(self.q("SELECT cost_net_pln FROM staging.ads_campaign_costs WHERE campaign_code='K-ALL'"),
                         [("0.00",)])
        self.assertEqual(self.q("""SELECT cost_net_pln, delivered_at, shipped_at FROM staging.carrier_shipment_status
                             WHERE shipment_id='P-ALL-2'"""), [(None, None, None)])
        # Polskie znaki, cytowanie i dane osobowe pozostają w staging (ADR-006).
        self.assertEqual(self.one("SELECT campaign_name FROM staging.ads_campaigns WHERE campaign_code='K-ALL'"),
                         'Jesień, "wyprzedaż"')
        self.assertEqual(self.one("""SELECT contact_name FROM staging.rma_cases
                                  WHERE case_number='RMA-ALL-1' AND channel_code='SHOP'"""), "Zażółć Gęślą")
        # Zgoda analityczna zachowana na sesji i zdarzeniu.
        self.assertEqual(self.q("""SELECT has_consent, count(*) FROM staging.web_events
                             WHERE event_id LIKE 'E-ALL-%%' GROUP BY 1 ORDER BY 1"""),
                         [("false", 1), ("true", 2)])
        # Pusty kanał planu jako NULL (plan całej firmy).
        self.assertEqual(self.q("""SELECT channel_code FROM staging.plan_sales_plan
                             WHERE plan_version='budzet-ALL' ORDER BY row_no"""), [("SHOP",), (None,)])
        self.evidence["all_sources_fixture"] = {"gb11": r11["counts"], "gb12": r12["counts"]}

    def test_04_technical_rejects(self):
        """A/D/G: kody T-02–T-05 w reject_log z kluczem, numerem wiersza i plikiem."""
        files = gb11_files("REJ", DAY)
        files["web/events.jsonl"] += [
            '{"event_id": "E-REJ-bad", ',
            {"event_id": "E-REJ-5", "session_id": "S-REJ-1", "event_at": f"{DAY}T10:00:00+02:00",
             "has_consent": True},
            {"event_id": "E-REJ-6", "session_id": "S-REJ-1", "event_type": "refund",
             "event_at": f"{DAY}T10:00:00+02:00", "has_consent": True},
            {"event_id": "E-REJ-7", "session_id": "S-REJ-1", "event_type": "checkout",
             "event_at": f"{DAY}T10:00:00+02:00", "has_consent": "tak"},
        ]
        files["erp/shipment_lines.csv"] += [{"shipment_id": "P-REJ-1", "line_no": "01", "quantity": "9"}]
        files["erp/stock_W2.csv"].append({**files["erp/stock_W2.csv"][0], "sku_code": "SKU-REJ-C",
                                          "warehouse_code": "W9"})
        files["carrier/shipment_status.jsonl"].append(
            {**files["carrier/shipment_status.jsonl"][0], "response_at": f"{DAY}T20:00:00+02:60"})
        report = self.run_import(self.deliver("rej", "GB-11", files))
        self.assertEqual(report["status"], "succeeded")
        self.assert_balanced(report)
        rows = self.q("""SELECT table_name, record_key, reason_code, reason_text FROM staging.reject_log
                      WHERE run_id = ANY(%s) ORDER BY table_name, reject_id""",
                      (list(report["run_ids"].values()),))
        got = sorted((t, k, c) for t, k, c, _ in rows)
        self.assertEqual(got, sorted([
            # Klucz źródłowy jest surowy (jak w control_cases), także z błędnym przesunięciem.
            ("carrier_shipment_status", f"P-REJ-1|{DAY}T20:00:00+02:60", "T-02"),
            ("erp_shipment_lines", "P-REJ-1|01", "T-04"),
            ("erp_shipment_lines", "P-REJ-1|1", "T-04"),
            ("erp_stock", f"{DAY}|W9|SKU-REJ-C", "T-05"),
            ("web_events", "E-REJ-5", "T-03"),
            ("web_events", "E-REJ-6", "T-05"),
            ("web_events", "E-REJ-7", "T-02"),
            ("web_events", "row:4", "T-02"),
        ]))
        self.assertTrue(all(text.startswith("wiersz ") for *_, text in rows))
        self.assertTrue(all(row[3] for row in rows))
        # Odrzucone rekordy nie trafiły do staging; poprawne tak.
        self.assertEqual(self.one("SELECT count(*) FROM staging.web_events WHERE event_id LIKE 'E-REJ-%%'"), 3)
        self.assertEqual(self.one("SELECT count(*) FROM staging.erp_shipment_lines WHERE shipment_id='P-REJ-1'"), 0)
        self.assertEqual(self.one("SELECT count(*) FROM staging.erp_stock WHERE warehouse_code='W9'"), 0)
        self.evidence["technical_rejects"] = got

    def test_05_idempotence(self):
        """E: manifest, plik, różne dni, puste pliki, wiele plików stanów."""
        first = self.deliver("idem1", "GB-11", gb11_files("IDM", DAY))
        r1 = self.run_import(first)
        self.assertEqual(r1["status"], "succeeded")
        before = self.one("SELECT count(*) FROM staging.erp_stock")
        # 1. Ponowny import ukończonego manifestu: no-op.
        r2 = self.run_import(first)
        self.assertEqual((r2["status"], r2["delivery_id"]), ("skipped_manifest", r1["delivery_id"]))
        self.assertEqual(self.one("SELECT count(*) FROM staging.erp_stock"), before)
        # 7. Wiele plików stanów jednej dostawy: trzy load_file, jedna pozycja load_count.
        stock = self.q("""SELECT scope_code FROM staging.load_file WHERE delivery_id=%s
                       AND file_name LIKE 'erp/stock_%%' ORDER BY 1""", (r1["delivery_id"],))
        self.assertEqual(stock, [("W1",), ("W2",), ("W3",)])
        self.assertEqual(self.q("""SELECT rows_read, rows_accepted, rows_rejected FROM staging.load_count
                             WHERE run_id=%s AND table_name='erp_stock'""", (r1["run_ids"]["erp"],)),
                         [(6, 6, 0)])
        # 2/4/5. Ten sam plik (ta sama treść) w innej dostawie i innym dniu.
        files = gb11_files("IDM2", "2026-10-16")
        same = gb11_files("IDM", DAY)
        files["erp/warehouses.csv"] = same["erp/warehouses.csv"]
        files["ads/campaigns.csv"] = same["ads/campaigns.csv"]
        # 6. Poprawne puste pliki o identycznym hashu w dwóch dostawach.
        files["erp/item_units.csv"] = []
        second = self.run_import(self.deliver("idem2", "GB-11", files, day="2026-10-16"))
        self.assertEqual(second["status"], "succeeded")
        skipped = {f["file"]: f for f in second["files"] if f["status"] == "skipped_file"}
        self.assertEqual(sorted(skipped), ["ads/campaigns.csv", "erp/warehouses.csv"])
        self.assertTrue(all(f["different_occurrence"] and f["previous_day"] == DAY
                            for f in skipped.values()))
        self.assertTrue(second["completeness_requires_review"])
        files3 = gb11_files("IDM3", "2026-10-17")
        files3["erp/item_units.csv"] = []
        third = self.run_import(self.deliver("idem3", "GB-11", files3, day="2026-10-17"))
        empty = next(f for f in third["files"] if f["file"] == "erp/item_units.csv")
        self.assertEqual((empty["status"], empty["previous_day"]), ("skipped_file", "2026-10-16"))
        # Pominięcie zostawia jawne 0/0/0 w load_count dla tabeli z manifestu.
        self.assertEqual(self.q("""SELECT rows_read, rows_accepted, rows_rejected FROM staging.load_count
                             WHERE run_id=%s AND table_name='erp_item_units'""", (third["run_ids"]["erp"],)),
                         [(0, 0, 0)])
        # 3. Ponowny import po awarii: patrz test_06 i test_08.
        # Ograniczenie modelu: wystąpienie pominiętego pliku nie ma trwałego wiersza.
        occurrences = self.one("""SELECT count(*) FROM staging.load_file
                               WHERE file_name='erp/item_units.csv' AND data_date='2026-10-17'""")
        self.assertEqual(occurrences, 0)
        # Przebieg źródła, którego wszystkie pliki pominięto (carrier), a które nie jest
        # pierwszym źródłem dostawy (ads), nie ma trwałego powiązania z dostawą.
        only = {"ads/campaign_costs.csv": gb11_files("IDM4", DAY)["ads/campaign_costs.csv"],
                "carrier/carriers.csv": gb11_files("IDM", DAY)["carrier/carriers.csv"]}
        orphan = self.run_import(self.deliver("idem4", "GB-11", only, day="2026-10-18"))
        self.assertEqual(orphan["status"], "succeeded")
        run = orphan["run_ids"]["carrier"]
        linked = self.one("""SELECT count(*) FROM staging.load_file WHERE run_id=%s""", (run,))
        linked_delivery = self.one("SELECT count(*) FROM staging.delivery WHERE run_id=%s", (run,))
        self.assertEqual((linked, linked_delivery), (0, 0))
        self.evidence["idempotence"] = {
            "repeat_manifest": r2["status"], "stock_files": [s for (s,) in stock],
            "skipped_other_day": {k: {x: v[x] for x in ("previous_day", "previous_file_id")}
                                  for k, v in skipped.items()},
            "empty_identical_hash_skipped": empty["status"],
            "limitation_occurrence_rows_for_skipped_file": occurrences,
            "limitation_unlinked_run": {"run_id": run, "load_files": linked,
                                        "delivery_rows": linked_delivery}}

    def test_06_rollback_multisource_and_retry(self):
        """E: kontrolowana awaria po zapisie części plików wieloźródłowego manifestu."""
        directory = self.deliver("rb", "GB-11", gb11_files("RB", DAY))
        delivery = inspect_delivery(directory)
        failed = self.run_import(directory, _fail_after_files=8)
        self.assertEqual(failed["status"], "failed")
        # DEF-GB16-06: raport rozlicza każdy zadeklarowany plik; nic nie jest zatwierdzone.
        self.assert_failure_report(failed, delivery, {"rolled_back": 8, "not_processed": len(delivery.files) - 8})
        self.assertEqual(self.one("SELECT count(*) FROM staging.delivery WHERE manifest_hash=%s",
                                  (delivery.digest,)), 0)
        hashes = [f.digest for f in delivery.files]
        self.assertEqual(self.one("SELECT count(*) FROM staging.load_file WHERE file_hash = ANY(%s)",
                                  (hashes,)), 0)
        self.assertEqual(self.one("SELECT count(*) FROM staging.web_events WHERE event_id LIKE 'E-RB-%%'"), 0)
        runs = list(failed["run_ids"].values())
        self.assertEqual(len(runs), 4)
        self.assertEqual(self.q("""SELECT DISTINCT status, finished_at IS NOT NULL FROM staging.load_run
                             WHERE run_id = ANY(%s)""", (runs,)), [("failed", True)])
        self.assertEqual(self.one("SELECT count(*) FROM staging.load_count WHERE run_id = ANY(%s)", (runs,)), 0)
        retry = self.run_import(directory)
        self.assertEqual(retry["status"], "succeeded")
        self.assert_balanced(retry)
        self.assertEqual(self.one("SELECT count(*) FROM staging.web_events WHERE event_id LIKE 'E-RB-%%'"), 3)
        self.evidence["rollback"] = {"failed_runs": runs, "retry_runs": retry["run_ids"]}

    def test_07_critical_errors_diagnostics(self):
        """D: T-01/T-06/T-07 i błędy bez kodu: failed, diagnostyka, bez fikcyjnej dostawy."""
        results = {}
        cases = {}
        files = gb11_files("T01", DAY)
        cases["T-01"] = self.deliver("t01", "GB-11", files, headers={"erp/warehouses.csv": ["warehouse_code"]})
        d = self.deliver("t06m", "GB-11", gb11_files("T06M", DAY))
        (d / "web/carts.jsonl").unlink()
        cases["T-06 brak pliku"] = d
        cases["T-06 hash"] = self.deliver("t06h", "GB-11", gb11_files("T06H", DAY),
                                          manifest_patch=lambda m: m["files"][0].update(sha256="a" * 64))
        cases["T-06 liczność"] = self.deliver("t06c", "GB-11", gb11_files("T06C", DAY),
                                              manifest_patch=lambda m: m["files"][0].update(rows=99))
        cases["T-07"] = self.deliver("t07", "GB-11", gb11_files("T07", DAY), synthetic=False)
        d = self.deliver("t07m", "GB-11", gb11_files("T07M", DAY))
        (d / "manifest.json").unlink()
        cases["T-07 brak manifestu"] = d
        cases["bez kodu: generator"] = self.deliver("own", "GB-12", gb11_files("OWN", DAY))
        cases["bez kodu: ścieżka"] = self.deliver(
            "esc", "GB-11", gb11_files("ESC", DAY),
            manifest_patch=lambda m: m["files"][0].update(path="../../outside.csv"))
        for code in ("T-01", "T-06", "T-07"):
            case = next((GB10_SAMPLE / "testy_negatywne").glob(code + "_*"))
            cases[f"GB-10 {code}"] = next((case / "dostawy").iterdir())
        deliveries = self.one("SELECT count(*) FROM staging.delivery")
        for name, directory in cases.items():
            report = self.run_import(directory)
            self.assertEqual(report["status"], "failed", name)
            self.assertTrue(report["diagnostics_saved"], name)
            code = report["error"]["code"]
            expected = name.split()[0] if name[0] == "T" else (name.split()[1] if name.startswith("GB-10") else None)
            self.assertEqual(code, expected, name)
            runs = list(report["run_ids"].values())
            logged = self.q("""SELECT reason_code, load_file_id, record_key FROM staging.reject_log
                            WHERE run_id = ANY(%s)""", (runs,))
            self.assertEqual([c for c, *_ in logged], [code] if code else [], name)
            self.assertTrue(all(f is None for _, f, _ in logged))
            self.assertEqual(self.q("SELECT DISTINCT status FROM staging.load_run WHERE run_id = ANY(%s)",
                                    (runs,)), [("failed",)])
            results[name] = {"code": code, "runs": runs, "logged": logged}
        self.assertEqual(self.one("SELECT count(*) FROM staging.delivery"), deliveries)
        self.evidence["critical_errors"] = results

    def test_08_connection_loss_and_orphan_recovery(self):
        """E: zerwanie połączenia w transakcji danych; przebieg running zamknięty przy ponowieniu."""
        directory = self.deliver("lost", "GB-11", gb11_files("LOST", DAY))
        conn = self.connect()
        pid = conn.info.backend_pid

        def kill(index, _conn):
            if index == 6:
                self.admin.execute("SELECT pg_terminate_backend(%s)", (pid,))

        report = self.run_import(directory, conn=conn, _after_file=kill)
        conn.close()
        self.assertEqual(report["status"], "failed")
        self.assertFalse(report["diagnostics_saved"])
        delivery = inspect_delivery(directory)
        # Pliki 1–6 wycofane, plik 7 przerwany (połączenie zerwane), reszta nieprzetworzona.
        self.assert_failure_report(report, delivery, {"rolled_back": 6, "failed": 1,
                                                      "not_processed": len(delivery.files) - 7})
        runs = list(report["run_ids"].values())
        self.assertEqual(self.q("SELECT DISTINCT status FROM staging.load_run WHERE run_id = ANY(%s)", (runs,)),
                         [("running",)])
        self.assertEqual(self.one("SELECT count(*) FROM staging.web_events WHERE event_id LIKE 'E-LOST-%%'"), 0)
        with self.connect() as fresh:
            retry = self.run_import(directory, conn=fresh)
        self.assertEqual(retry["status"], "succeeded")
        self.assertEqual(sorted(o["run_id"] for o in retry["recovered_orphan_runs"]), sorted(runs))
        self.assertEqual(self.q("SELECT DISTINCT status FROM staging.load_run WHERE run_id = ANY(%s)", (runs,)),
                         [("failed",)])
        self.assertEqual(self.one("SELECT count(*) FROM staging.web_events WHERE event_id LIKE 'E-LOST-%%'"), 3)
        self.evidence["connection_loss"] = {"orphan_runs": runs, "retry": retry["run_ids"]}

    def test_09_process_kill_during_copy(self):
        """E: fizyczne przerwanie procesu importu w trakcie COPY i ponowienie."""
        directory, rows = write_big_delivery(self.root / "kill", DAY, "KILL", events=150_000,
                                             stock_rows=60_000, warehouses=("W1", "W2", "W3"))
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        cmd = [sys.executable, "-m", "etl", "import", "--root", str(directory.parent),
               "--from", DAY, "--to", DAY]
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        locked = None
        deadline = time.time() + 120
        while time.time() < deadline and proc.poll() is None:
            locked = self.one(
                """SELECT max(l.pid) FROM pg_locks l JOIN pg_class c ON c.oid=l.relation
                JOIN pg_stat_activity a ON a.pid=l.pid
                WHERE c.relname IN ('erp_stock','web_events') AND l.mode='RowExclusiveLock'
                AND a.datname=current_database() AND a.pid<>pg_backend_pid()""")
            if locked:
                break
            time.sleep(0.05)
        self.assertTrue(locked, "Import nie doszedł do zapisu danych przed zakończeniem.")
        proc.kill()
        proc.wait(30)
        # Serwer kończy backend zabitego klienta i wycofuje jego transakcję.
        for _ in range(600):
            if not self.one("SELECT count(*) FROM pg_stat_activity WHERE pid=%s", (locked,)):
                break
            time.sleep(0.1)
        running = self.q("SELECT run_id FROM staging.load_run WHERE status='running'")
        self.assertTrue(running)
        self.assertEqual(self.one("SELECT count(*) FROM staging.web_events WHERE event_id LIKE 'E-KILL-%%'"), 0)
        self.assertEqual(self.one("SELECT count(*) FROM staging.erp_stock WHERE sku_code LIKE 'SKU-0%%' "
                                  "AND snapshot_date=%s", (DAY,)), 0)
        result = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True,
                                encoding="utf-8", timeout=600)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.q("SELECT run_id FROM staging.load_run WHERE status='running'"), [])
        self.assertEqual(self.one("SELECT count(*) FROM staging.web_events WHERE event_id LIKE 'E-KILL-%%'"),
                         rows["web/events.jsonl"])
        self.assertEqual(self.one("""SELECT status FROM staging.load_run WHERE run_id=%s""", (running[0][0],)),
                         "failed")
        self.evidence["process_kill"] = {"orphan_runs": [r for (r,) in running], "rows": rows}

    def test_10_parallel_same_delivery(self):
        """E: dwa równoległe importy tej samej dostawy: jeden zapis, jeden no-op."""
        directory = self.deliver("par", "GB-11", gb11_files("PAR", DAY))
        barrier = threading.Barrier(2)
        results = []

        def worker():
            conn = self.connect()
            try:
                barrier.wait()
                results.append(self.run_import(directory, conn=conn))
            finally:
                conn.close()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)
        self.assertEqual(sorted(r["status"] for r in results), ["skipped_manifest", "succeeded"])
        self.assertEqual(self.one("SELECT count(*) FROM staging.web_events WHERE event_id LIKE 'E-PAR-%%'"), 3)
        digest = inspect_delivery(directory).digest
        self.assertEqual(self.one("SELECT count(*) FROM staging.delivery WHERE manifest_hash=%s",
                                  (digest,)), 1)
        self.evidence["parallel"] = [r["status"] for r in results]

    def test_11_permissions(self):
        """B: gb_loader zapisuje tylko staging; nie zmienia ani nie usuwa wczytanych wierszy."""
        import psycopg
        denied = {}
        for name, sql in {
            "UPDATE staging": "UPDATE staging.web_events SET has_consent='true'",
            "DELETE staging": "DELETE FROM staging.web_events",
            "TRUNCATE staging": "TRUNCATE staging.web_events",
            "INSERT core": "INSERT INTO core.channel (channel_code) VALUES ('X')",
            "SELECT core": "SELECT count(*) FROM core.sales_order",
            "SELECT mart": "SELECT count(*) FROM mart.fact_sales_line",
            "UPDATE load_file": "UPDATE staging.load_file SET row_count=0",
            "DDL staging": "CREATE TABLE staging.gb16_x (a int)",
        }.items():
            with self.assertRaises(psycopg.errors.InsufficientPrivilege, msg=name):
                self.conn.execute(sql)
            denied[name] = "InsufficientPrivilege"
        self.assertEqual(self.conn.execute("SELECT current_user").fetchone()[0], "gb_loader")
        with dbsetup.admin(self.db) as reader:
            reader.execute("SET ROLE gb_reader")
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                reader.execute("SELECT count(*) FROM staging.web_events")
        denied["gb_reader SELECT staging"] = "InsufficientPrivilege"
        self.evidence["permissions"] = denied

    def test_12_strict_manifest(self):
        """DEF-GB16-02: niejednoznaczny lub uszkodzony manifest nie tworzy delivery, load_file ani danych."""
        def rewrite(directory, transform):
            path = directory / "manifest.json"
            path.write_text(transform(path.read_text(encoding="utf-8")), encoding="utf-8")
            return directory

        flag = '"synthetic": true'
        cases = {
            "T-07 synthetic false,true": lambda t: t.replace(flag, '"synthetic": false, ' + flag, 1),
            "T-07 synthetic true,false": lambda t: t.replace(flag, flag + ', "synthetic": false', 1),
            "T-07 synthetic NaN": lambda t: t.replace('"synthetic": true', '"synthetic": NaN', 1),
            "T-06 rows Infinity": lambda t: t.replace('"rows": 2', '"rows": Infinity', 1),
            "T-06 powtórzony seed": lambda t: t.replace('"seed": 16', '"seed": 17, "seed": 16', 1),
            "T-06 powtórzony sha256": lambda t: t.replace('"sha256":', '"sha256": "x", "sha256":', 1),
            "T-06 nieznany klucz": lambda t: t.replace('"synthetic": true', '"synthetic": true, "note": 1', 1),
        }
        before = (self.one("SELECT count(*) FROM staging.delivery"), self.one("SELECT count(*) FROM staging.load_file"))
        results = {}
        for index, (name, transform) in enumerate(cases.items()):
            directory = rewrite(self.deliver(f"sm{index}", "GB-11", gb11_files(f"SM{index}", DAY)), transform)
            report = self.run_import(directory)
            self.assertEqual((report["status"], report["error"]["code"]), ("failed", name.split()[0]), name)
            self.assertEqual(self.one("SELECT count(*) FROM staging.web_events WHERE event_id LIKE %s",
                                      (f"E-SM{index}-%",)), 0, name)
            results[name] = report["error"]["code"]
        after = (self.one("SELECT count(*) FROM staging.delivery"), self.one("SELECT count(*) FROM staging.load_file"))
        self.assertEqual(before, after)
        self.evidence["strict_manifest"] = {"cases": results, "delivery_load_file_before_after": [before, after]}

    def test_13_semantic_duplicates_and_extreme_timestamps(self):
        """DEF-GB16-03 i 05: 0.00/-0.00 przyjęte, konflikt T-04 w każdej kolejności, skrajne czasy bez awarii."""
        t = "SEM"
        files = gb11_files(t, DAY)
        files["ads/campaign_costs.csv"] = [
            {"cost_date": DAY, "campaign_code": f"K-{t}", "cost_net_pln": "0.00"},
            {"cost_date": DAY, "campaign_code": f"K-{t}", "cost_net_pln": "-0.00"},
            {"cost_date": DAY, "campaign_code": f"K-{t}-C", "cost_net_pln": "5.00"},
            {"cost_date": DAY, "campaign_code": f"K-{t}-C", "cost_net_pln": "5.01"},
        ]
        files["ads/campaigns.csv"].append({**files["ads/campaigns.csv"][0], "campaign_code": f"K-{t}-C"})
        base = files["web/events.jsonl"][0]
        files["web/events.jsonl"] += [
            {**base, "event_id": f"E-{t}-MIN", "event_at": "0001-01-01T00:30:00+01:00"},
            {**base, "event_id": f"E-{t}-MAX", "event_at": "9999-12-31T23:30:00-01:00"},
            {**base, "event_id": f"E-{t}-BAD", "event_at": "2026-02-29T10:00:00+01:00"},
        ]
        report = self.run_import(self.deliver("sem", "GB-11", files))
        self.assertEqual(report["status"], "succeeded")
        self.assert_balanced(report)
        costs = self.q("""SELECT campaign_code, cost_net_pln FROM staging.ads_campaign_costs
                       WHERE run_id=%s ORDER BY row_no""", (report["run_ids"]["ads"],))
        self.assertEqual(costs, [(f"K-{t}", "0.00"), (f"K-{t}", "-0.00")])
        rejects = self.q("""SELECT table_name, record_key, reason_code FROM staging.reject_log
                         WHERE run_id = ANY(%s) ORDER BY 1, 2, reason_text""", (list(report["run_ids"].values()),))
        self.assertEqual(rejects, [("ads_campaign_costs", f"{DAY}|K-{t}-C", "T-04")] * 2
                         + [("web_events", f"E-{t}-BAD", "T-02")])
        self.assertEqual(self.one("SELECT count(*) FROM staging.web_events WHERE event_id IN (%s, %s)",
                                  (f"E-{t}-MIN", f"E-{t}-MAX")), 2)
        self.evidence["semantic_duplicates"] = {"accepted_zero_pair": costs, "rejects": rejects}

    def test_14_failure_reports_every_stage(self):
        """DEF-GB16-06: preflight, przed plikami, przed COPY, w trakcie COPY i ponowienie."""
        results = {}
        # preflight: uszkodzony plik po zapisaniu manifestu (SHA-256 niezgodny).
        directory = self.deliver("fpre", "GB-11", gb11_files("FPRE", DAY))
        (directory / "web/carts.jsonl").write_bytes(b"{}\n{}\n")
        report = self.run_import(directory)
        self.assertEqual((report["status"], report["error"]["code"], report["error"]["file"]),
                         ("failed", "T-06", "web/carts.jsonl"))
        failed = [f for f in report["files"] if f["status"] == "failed"]
        self.assertEqual([(f["file"], f["stage"]) for f in failed], [("web/carts.jsonl", "preflight")])
        declared = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))["files"]
        self.assertEqual(len(report["files"]), len(declared))
        self.assertEqual(report["file_statuses"], {"failed": 1, "not_processed": len(declared) - 1})
        results["preflight"] = report["file_statuses"]

        def raise_at(stage_name, file_index):
            def fault(stage, index, _conn):
                if stage == stage_name and index == file_index:
                    raise RuntimeError(f"Kontrolowana awaria: {stage}.")
            return fault

        for name, stage, index, expected in (
                ("transaction", "transaction", 0, None),
                ("before_copy", "before_copy", 3, "before_copy"),
                ("copy", "copy", 3, "copy")):
            directory = self.deliver(f"f{name}", "GB-11", gb11_files(f"F{name.upper()}", DAY))
            delivery = inspect_delivery(directory)
            report = self.run_import(directory, _fault=raise_at(stage, index))
            if expected is None:
                self.assert_failure_report(report, delivery, {"not_processed": len(delivery.files)})
            else:
                self.assert_failure_report(report, delivery, {"rolled_back": index - 1, "failed": 1,
                                                              "not_processed": len(delivery.files) - index})
                self.assertEqual([f["stage"] for f in report["files"] if f["status"] == "failed"], [expected])
            self.assertTrue(report["diagnostics_saved"])
            results[name] = report["file_statuses"]
        # Ponowienie ostatniej dostawy: pełny import, raport bez wycofanych plików.
        retry = self.run_import(directory)
        self.assertEqual(retry["status"], "succeeded")
        self.assertEqual({f["status"] for f in retry["files"]}, {"loaded"})
        self.assertEqual(len(retry["files"]), len(delivery.files))
        self.assert_balanced(retry)
        results["retry"] = {"status": retry["status"], "files": len(retry["files"])}
        self.evidence["failure_reports"] = results

    # Logika K11 sprzed poprawki DEF-GB16-07 (klucz w całej dostawie, bez pliku i przebiegu).
    OLD_K11_MATCH = """SELECT cc.file_name, cc.record_key, cc.expected_code, EXISTS (
            SELECT 1 FROM staging.reject_log l JOIN staging.load_file f ON l.load_file_id = f.load_file_id
            WHERE l.source_system = cc.source_system AND l.record_key = cc.record_key
                AND f.delivery_id = cf.delivery_id AND l.reason_code = cc.expected_code) AS detected
        FROM staging.control_case cc JOIN staging.load_file cf ON cc.load_file_id = cf.load_file_id
        WHERE cf.delivery_id = %s"""

    def test_15_control_case_matching(self):
        """DEF-GB16-07: przypadek kontrolny pasuje tylko do pliku, magazynu, przebiegu i dostawy."""
        day_a, day_b, t = "2026-10-20", "2026-10-21", "CCA"
        files = gb11_files(t, day_a)
        files["erp/goods_receipts.csv"].append({**files["erp/goods_receipts.csv"][0], "receipt_id": f"PZ-{t}-X",
                                                "is_cost_complete": "maybe"})
        files["erp/stock_W2.csv"].append({**files["erp/stock_W2.csv"][0], "warehouse_code": "W1",
                                          "sku_code": f"SKU-{t}-Z"})

        def case(file, key, code):
            return {"source_system": "erp", "file": file, "record_key": key, "expected_code": code,
                    "description": "test"}

        files["erp/control_cases.csv"] = [
            case("item_units.csv", f"PZ-{t}-X", "T-02"),                 # inny plik niż odrzucenie
            case("goods_receipts.csv", f"PZ-{t}-X", "T-02"),             # właściwy plik
            case("stock_W1.csv", f"{day_a}|W1|SKU-{t}-Z", "T-05"),       # odrzucenie jest w stock_W2
            case("stock_W2.csv", f"{day_a}|W1|SKU-{t}-Z", "T-05"),       # właściwy magazyn
            case("stock_W1.csv", f"{day_a}|W1|SKU-{t}-A", "B-05"),       # wiersz jest, a miało go nie być
            case("stock_W1.csv", f"{day_a}|W1|SKU-{t}-MISSING", "B-05"),  # oczekiwana nieobecność
            case("shipments.csv", f"P-{t}-1", "B-01"),                   # B: wiersz w staging
            case("goods_receipts.csv", f"PZ-{t}-X", "B-12"),             # B, ale rekord odrzucony T-02
        ]
        first = self.run_import(self.deliver("cca", "GB-11", files, day=day_a))
        self.assertEqual(first["status"], "succeeded")
        files_b = gb11_files("CCB", day_b)
        files_b["erp/control_cases.csv"] = [case("goods_receipts.csv", f"PZ-{t}-X", "T-02")]  # błąd z dnia A
        second = self.run_import(self.deliver("ccb", "GB-11", files_b, day=day_b))
        self.assertEqual(second["status"], "succeeded")
        got = {(c["delivery_id"], c["file_name"], c["record_key"], c["expected_code"]): c["wynik"]
               for c in self.k11([first["delivery_id"], second["delivery_id"]])}
        a, b = first["delivery_id"], second["delivery_id"]
        expected = {
            (a, "item_units.csv", f"PZ-{t}-X", "T-02"): "NIEZGODNY",
            (a, "goods_receipts.csv", f"PZ-{t}-X", "T-02"): "OK",
            (a, "stock_W1.csv", f"{day_a}|W1|SKU-{t}-Z", "T-05"): "NIEZGODNY",
            (a, "stock_W2.csv", f"{day_a}|W1|SKU-{t}-Z", "T-05"): "OK",
            (a, "stock_W1.csv", f"{day_a}|W1|SKU-{t}-A", "B-05"): "NIEZGODNY",
            (a, "stock_W1.csv", f"{day_a}|W1|SKU-{t}-MISSING", "B-05"): "OK",
            (a, "shipments.csv", f"P-{t}-1", "B-01"): "OK",
            (a, "goods_receipts.csv", f"PZ-{t}-X", "B-12"): "NIEZGODNY",
            (b, "goods_receipts.csv", f"PZ-{t}-X", "T-02"): "NIEZGODNY",
        }
        self.assertEqual(got, expected)
        from etl.tests.performance import Verdict, _check_technical_cases
        verdict = Verdict()
        _check_technical_cases(verdict, self.k11([a, b]))
        self.assertEqual(verdict.result()["verdict"], "FAIL")
        self.assertEqual(verdict.checks[-1]["mismatched_count"], 3)
        # Ta sama sytuacja w starej logice: fałszywie pozytywne "wykryte" dla innego pliku i magazynu.
        old = {(f, k, c): d for f, k, c, d in self.q(self.OLD_K11_MATCH, (a,))}
        self.assertTrue(old[("item_units.csv", f"PZ-{t}-X", "T-02")])
        self.assertTrue(old[("stock_W1.csv", f"{day_a}|W1|SKU-{t}-Z", "T-05")])
        self.evidence["control_case_matching"] = {
            "k11": {f"{k[1]} {k[2]} {k[3]} (dostawa {'A' if k[0] == a else 'B'})": v for k, v in got.items()},
            "old_logic_false_positives": ["item_units.csv PZ-CCA-X T-02", "stock_W1.csv ...|W1|SKU-CCA-Z T-05"]}

    # S2 sprzed poprawki DEF-GB16-07: INNER JOIN ukrywał pozycje bez paczki.
    OLD_S2 = """WITH lines AS (
            SELECT 'SHOP' AS channel_code, order_number, line_no FROM staging.shop_order_lines
            UNION SELECT 'MARKETPLACE', order_number, line_no FROM staging.marketplace_order_lines)
        SELECT count(*), count(*) FILTER (WHERE l.order_number IS NULL)
        FROM staging.erp_shipment_lines AS sl
        INNER JOIN staging.erp_shipments AS s ON sl.shipment_id = s.shipment_id
        LEFT JOIN lines AS l ON l.channel_code = s.channel_code AND l.order_number = s.order_number
            AND l.line_no = sl.line_no"""

    def test_16_s1_s2_detect_orphans_and_wrong_channel(self):
        """DEF-GB16-07: S1/S2 wykrywają osierocone pozycje, brak paczki i zły kanał zamówienia."""
        self.run_import(sorted((GB10_SAMPLE / "dostawy").iterdir())[0])  # zamówienia SHOP (albo skipped_manifest)
        order, line = self.q("""SELECT o.order_number, min(l.line_no) FROM staging.shop_orders o
                             JOIN staging.shop_order_lines l USING (order_number)
                             WHERE NOT EXISTS (SELECT 1 FROM staging.marketplace_orders m
                                               WHERE m.order_number = o.order_number)
                             GROUP BY 1 ORDER BY 1 LIMIT 1""")[0]

        def s1():
            return {r["channel_code"]: r for r in self.sql(VERIFY_GB10_GB11, "S1")}

        before1, before2, old_before = s1(), self.sql(VERIFY_GB10_GB11, "S2")[0], self.q(self.OLD_S2)[0]
        t = "S2N"
        files = gb11_files(t, DAY)
        files["erp/shipments.csv"] = [{**files["erp/shipments.csv"][1], "shipment_id": f"P-{t}-X",
                                       "channel_code": "MARKETPLACE", "order_number": order}]
        files["erp/shipment_lines.csv"] = [{"shipment_id": f"P-{t}-X", "line_no": line, "quantity": "1"},
                                           {"shipment_id": f"P-{t}-ORPHAN", "line_no": "1", "quantity": "1"}]
        self.assertEqual(self.run_import(self.deliver("s2n", "GB-11", files))["status"], "succeeded")
        after1, after2, old_after = s1(), self.sql(VERIFY_GB10_GB11, "S2")[0], self.q(self.OLD_S2)[0]

        def delta(new, old, keys):
            return {k: new[k] - old.get(k, 0) for k in keys}

        mp_before = before1.get("MARKETPLACE", {"paczki": 0, "bez_zamowienia_w_kanale": 0,
                                                "zamowienie_w_innym_kanale": 0, "niejednoznaczny_shipment_id": 0})
        self.assertEqual(delta(after1["MARKETPLACE"], mp_before,
                               ("paczki", "bez_zamowienia_w_kanale", "zamowienie_w_innym_kanale")),
                         {"paczki": 1, "bez_zamowienia_w_kanale": 1, "zamowienie_w_innym_kanale": 1})
        self.assertEqual(delta(after2, before2, ("pozycje_paczek", "bez_paczki", "bez_pozycji_zamowienia",
                                                 "pozycja_w_innym_kanale")),
                         {"pozycje_paczek": 2, "bez_paczki": 1, "bez_pozycji_zamowienia": 1,
                          "pozycja_w_innym_kanale": 1})
        # Stara S2 widzi tylko 1 z 2 nowych pozycji: osierocona pozycja była niewidoczna.
        self.assertEqual((old_after[0] - old_before[0], old_after[1] - old_before[1]), (1, 1))
        self.evidence["s1_s2_negative"] = {"s2_delta_new": delta(after2, before2, ("pozycje_paczek", "bez_paczki")),
                                           "s2_delta_old": old_after[0] - old_before[0]}

    def test_17_audit_identical_file_occurrences(self):
        """Pkt 10: identyczne pliki w innym dniu, innym magazynie i innym pliku tego samego źródła."""
        t = "AUD"
        day_x, day_y = "2026-10-25", "2026-10-26"
        files = gb11_files(t, day_x)
        files["erp/stock_W1.csv"] = []          # sam nagłówek
        files["erp/stock_W2.csv"] = []          # te same bajty co W1 (inny magazyn)
        files["web/carts.jsonl"] = []           # pusty plik
        files["web/sessions.jsonl"] = []        # te same bajty co carts (inny plik źródła)
        files["carrier/shipment_status.jsonl"] = []
        x = self.run_import(self.deliver("audx", "GB-11", files, day=day_x))
        self.assertEqual(x["status"], "succeeded")
        skipped = {f["file"]: (f["previous_file"], f["previous_scope_code"], f["previous_day"])
                   for f in x["audit"]["skipped_occurrences"]}
        # Pusty plik i plik z samym nagłówkiem mają te same bajty niezależnie od dnia, magazynu i
        # nazwy, więc mogły zostać wczytane już wcześniej (inny test tej bazy). Wystąpienie W2 i
        # sessions.jsonl na pewno nie ma własnego load_file (UNIQUE source_system, file_hash).
        self.assertIn("erp/stock_W2.csv", skipped)
        self.assertIn("web/sessions.jsonl", skipped)
        self.assertNotEqual(skipped["erp/stock_W2.csv"], ("erp/stock_W2.csv", "W2", day_x))
        self.assertNotEqual(skipped["web/sessions.jsonl"], ("web/sessions.jsonl", "", day_x))
        self.assertEqual(self.one("""SELECT count(*) FROM staging.load_file WHERE delivery_id=%s
                                  AND file_name IN ('erp/stock_W2.csv', 'web/sessions.jsonl')""",
                                  (x["delivery_id"],)), 0)
        # Migracja 012 (GB-14): każde wystąpienie ma trwały wiersz w load_file_occurrence,
        # pominięta kopia wskazuje load_file oryginału. Audyt nie zależy od raportu JSON.
        declared = len(x["files"])
        self.assertEqual(x["audit"]["occurrences_recorded"], declared)
        self.assertEqual(x["audit"]["occurrences_without_record"], [])
        self.assertTrue(x["audit"]["durable_audit_complete"])
        self.assertTrue(x["completeness_requires_review"])
        stored = {r[0]: r[1:] for r in self.q(
            """SELECT file_name, skipped, load_file_id FROM staging.load_file_occurrence
            WHERE delivery_id=%s""", (x["delivery_id"],))}
        self.assertEqual(len(stored), declared)
        previous = {f["file"]: f["previous_file_id"] for f in x["audit"]["skipped_occurrences"]}
        for name in ("erp/stock_W2.csv", "web/sessions.jsonl"):
            self.assertEqual(stored[name], (True, previous[name]))
        def k13_counts():
            return {r["source_system"]: r["przebiegi_bez_powiazania"] for r in self.sql(VERIFY_GB16, "K13")}

        k13_before = k13_counts()
        files_y = gb11_files(t, day_y)
        files_y["carrier/shipment_status.jsonl"] = []   # carriers.csv i pusty status: całe źródło pominięte
        y = self.run_import(self.deliver("audy", "GB-11", files_y, day=day_y))
        self.assertEqual(y["status"], "succeeded")
        carrier = y["run_ids"]["carrier"]
        # Przebieg bez żadnego load_file jest powiązany z dostawą przez wystąpienia plików.
        self.assertEqual(self.one("SELECT count(*) FROM staging.load_file WHERE run_id=%s", (carrier,)), 0)
        self.assertEqual(self.q("""SELECT DISTINCT delivery_id, skipped FROM staging.load_file_occurrence
                                WHERE run_id=%s""", (carrier,)), [(y["delivery_id"], True)])
        self.assertEqual(y["audit"]["runs_without_delivery_link"], [])
        k13 = k13_counts()
        self.assertEqual(k13, k13_before)   # nowy przebieg carrier nie trafia do K13
        self.evidence["audit_identical_occurrences"] = {
            "different_warehouse_and_file": skipped,
            "carrier_run_linked_by_occurrence": carrier,
            "k13_legacy_runs": k13}

    def test_18_independent_jsonl_and_manifest_regression(self):
        """Błędy pojedynczego JSONL nie wycofują dostawy; zły manifest ma audyt."""
        from etl.tests.performance import Verdict, _check_technical_cases

        cart = {"cart_id": "PR14-C1", "session_id": "PR14-S1",
                "created_at": DAY + "T10:00:00+02:00", "item_count": 1}
        bad = json.dumps({**cart, "cart_id": "PR14-C2"}).replace(
            '"item_count": 1', '"item_count": 1e999999999999999999999999')
        huge_int = json.dumps({**cart, "cart_id": "PR14-C5"}).replace(
            '"item_count": 1', '"item_count": ' + "9" * 5000)
        directory = self.deliver("pr14-jsonl", "GB-11", {
            "web/carts.jsonl": [cart, bad, huge_int, {**cart, "cart_id": "PR14-C3"}],
            "web/control_cases.csv": [{"source_system": "web", "file": "carts.jsonl",
                                       "record_key": "PR14-C2", "expected_code": "T-02"},
                                      {"source_system": "web", "file": "carts.jsonl",
                                       "record_key": "PR14-C5", "expected_code": "T-02"}],
        })
        result = self.run_import(directory)
        self.assertEqual(result["status"], "succeeded")
        self.assert_balanced(result)
        item = next(f for f in result["files"] if f["file"] == "web/carts.jsonl")
        self.assertEqual((item["rows_read"], item["rows_accepted"], item["rows_rejected"]), (4, 2, 2))
        self.assertEqual(self.q("SELECT record_key, reason_code FROM staging.reject_log WHERE load_file_id=%s "
                                "ORDER BY record_key", (item["load_file_id"],)),
                         [("PR14-C2", "T-02"), ("PR14-C5", "T-02")])
        # Testujemy tę samą rolę i zapytanie, których używa bramka wolumenowa.
        cursor = self.conn.execute(section(VERIFY_GB16, "K11"))
        names = [c.name for c in cursor.description]
        cases = [dict(zip(names, row)) for row in cursor.fetchall()]
        verdict = Verdict()
        _check_technical_cases(verdict, [c for c in cases if c["delivery_id"] == result["delivery_id"]])
        self.assertEqual(verdict.result()["verdict"], "PASS")
        self.assertEqual(verdict.checks[-1]["cases"], 2)

        directory = self.deliver("pr14-manifest", "GB-11", {"web/carts.jsonl": [
            {**cart, "cart_id": "PR14-C4"}]})
        manifest = directory / "manifest.json"
        manifest.write_text(manifest.read_text(encoding="utf-8").replace('"seed": 16', '"seed": ' + "9" * 5000),
                            encoding="utf-8")
        failed = self.run_import(directory)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["error"]["code"], "T-06")
        self.assertTrue(failed["diagnostics_saved"])
        self.assertTrue(failed["run_ids"])
        run_ids = list(failed["run_ids"].values())
        self.assertEqual(self.one("SELECT count(*) FROM staging.reject_log WHERE run_id = ANY(%s) "
                                  "AND reason_code='T-06' AND load_file_id IS NULL", (run_ids,)), 1)
        self.assertEqual(self.one("SELECT count(*) FROM staging.load_run WHERE run_id = ANY(%s) "
                                  "AND status='failed'", (run_ids,)), len(run_ids))

    def test_99_core_and_mart_untouched(self):
        """AC1: import nie zasila core ani mart."""
        self.assertEqual(self.core_mart(), self.baseline)
        self.evidence["core_mart_rows_unchanged"] = True


@unittest.skipUnless(ENABLED, "Ustaw GB16_INTEGRATION=1 i konfigurację libpq bazy testowej.")
class VolumeGateIntegrationTests(unittest.TestCase):
    def test_partial_delivery_cannot_pass_full_ac5(self):
        """Regresja: poprzednia bramka zaliczała 24 miesiące na podstawie dwóch dat dostaw."""
        from etl.tests.fixture import make_fixture

        db = f"{dbsetup.DISPOSABLE}{uuid.uuid4().hex[:10]}"
        dbsetup.create(db)
        try:
            with tempfile.TemporaryDirectory(prefix="gb16_volume_gate_") as temp:
                root = Path(temp)
                make_fixture(root / "gb10", GB10_SAMPLE)
                for day, tag in (("2024-10-15", "OLD"), (DAY, "NEW")):
                    files = {k: v for k, v in gb11_files(tag, day, ("W1", "W2")).items()
                             if k.startswith(("erp/", "web/"))}
                    write_delivery(root / "gb11", day, "GB-11", files)
                write_delivery(root / "gb12", DAY, "GB-12", gb12_files("RMA", DAY))
                out = root / "volume.json"
                env = {**os.environ, "PGDATABASE": db, "PGOPTIONS": "-c role=gb_loader"}
                result = subprocess.run(
                    [sys.executable, "-m", "etl.tests.performance", "deliveries",
                     "--root", str(root / "gb10"), "--root", str(root / "gb11"),
                     "--root", str(root / "gb12"), "--from", "2024-10-15", "--to", DAY,
                     "--repeat", "--min-orders", "2", "--min-events", "6", "--min-months", "24",
                     "--min-warehouses", "2", "--min-rma-cases", "1", "--min-plan-rows", "1",
                     "--require-full-deliveries", "--out", str(out)],
                    env=env, cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                report = json.loads(out.read_text(encoding="utf-8"))
                self.assertEqual(report["verdict"], "FAIL")
                self.assertEqual(report["scale"]["history_months"], 1)
                checks = {c["check"]: c for c in report["checks"]}
                missing = checks["AC5: zaakceptowane dane każdej domeny każdego generatora"]["missing"]
                self.assertEqual(missing["GB-10"], ["erp", "marketplace"])
                self.assertEqual(missing["GB-11"], ["ads", "carrier"])
                self.assertEqual(checks["AC5: ciągłe miesiące historii sprzedaży, WWW i stanów magazynowych"]
                                 ["status"], "FAIL")
                self.assertEqual(checks["ponowny import: liczności bez zmian (brak duplikacji)"]["status"], "PASS")
        finally:
            dbsetup.drop(db)


if __name__ == "__main__":
    unittest.main()
