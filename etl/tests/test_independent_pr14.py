"""Regresje niezależnego review PR #14 (GB-16)."""
import csv
import json
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from etl.config.contracts import CONTRACTS
from etl.extract.delivery import DeliveryError, check_file, inspect_delivery, records
from etl.extract.formats import JsonlReader
from etl.tests.fixture_gb16 import gb12_files, write_delivery
from etl.tests.performance import Verdict
from etl.validation.technical import validate_records

DAY = "2026-10-15"
CART = {"cart_id": "C1", "session_id": "S1", "created_at": DAY + "T10:00:00+02:00", "item_count": 1}


class JsonlRegressionTests(unittest.TestCase):
    def test_extreme_exponent_rejects_only_its_record(self):
        spec = CONTRACTS["web/carts.jsonl"]
        bad = json.dumps({**CART, "cart_id": "C2"}).replace(
            '"item_count": 1', '"item_count": 1e999999999999999999999999')
        data = "\n".join([json.dumps(CART), bad, json.dumps({**CART, "cart_id": "C3"})]).encode()
        result = validate_records(spec, JsonlReader().records(spec, data), keep=True)
        self.assertEqual((result.count, result.accepted_count), (3, 2))
        self.assertEqual([(r.row_no, r.key, r.code) for r in result.rejected], [(2, "C2", "T-02")])

    def test_large_integer_does_not_lose_key_or_neighbouring_rows(self):
        spec = CONTRACTS["web/carts.jsonl"]
        rows = [json.dumps({**CART, "cart_id": f"C{i}", "item_count": number})
                for i, number in enumerate((2147483647, -2147483648, 1, 1))]
        rows[2] = rows[2].replace('"item_count": 1', '"item_count": ' + "9" * 5000)
        rows[3] = rows[3].replace('"item_count": 1', '"item_count": -' + "9" * 5000)
        result = validate_records(spec, JsonlReader().records(spec, "\n".join(rows).encode()), keep=True)
        self.assertEqual((result.count, result.accepted_count), (4, 2))
        self.assertEqual([(r.row_no, r.key, r.code) for r in result.rejected],
                         [(3, "C2", "T-02"), (4, "C3", "T-02")])

    def test_json_decoder_recursion_error_is_record_error(self):
        spec = CONTRACTS["web/carts.jsonl"]
        # Limit głębokości zależy od środowiska; symulujemy wyjątek dekodera,
        # aby test nie zależał od globalnego limitu rekurencji.
        with patch("etl.extract.formats.json.loads", side_effect=[RecursionError(), CART]):
            result = validate_records(spec, JsonlReader().records(spec, b"{}\n{}\n"))
        self.assertEqual((result.count, result.accepted_count), (2, 1))
        self.assertEqual([(r.row_no, r.code) for r in result.rejected], [(1, "T-02")])


class CsvRegressionTests(unittest.TestCase):
    def test_long_csv_field_is_record_error_and_limit_is_restored(self):
        previous = csv.field_size_limit()
        with tempfile.TemporaryDirectory() as temp:
            files = gb12_files("PR14", DAY)
            files["rma/cases.csv"][0]["description"] = "ż" * (previous + 1)
            directory = write_delivery(Path(temp), DAY, "GB-12", files)
            delivery = inspect_delivery(directory)
            item = next(f for f in delivery.files if f.relative == "rma/cases.csv")
            result = validate_records(item.spec, records(item, check_file(item)), keep=True)
            self.assertEqual((result.count, result.accepted_count), (2, 1))
            self.assertEqual([(r.key, r.code) for r in result.rejected],
                             [("SHOP|RMA-PR14-1", "T-02")])
        self.assertEqual(csv.field_size_limit(), previous)


class ManifestRegressionTests(unittest.TestCase):
    def test_oversized_integer_is_classified_not_unhandled(self):
        for field, expected in (("seed", "T-06"), ("rows", "T-06"), ("synthetic", "T-07")):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temp:
                directory = write_delivery(Path(temp), DAY, "GB-11", {"web/carts.jsonl": [CART]})
                path = directory / "manifest.json"
                raw = path.read_text(encoding="utf-8")
                raw = re.sub(rf'("{field}"\s*:\s*)(true|\d+)', lambda m: m[1] + "9" * 5000,
                             raw, count=1)
                path.write_text(raw, encoding="utf-8")
                with self.assertRaises(DeliveryError) as caught:
                    inspect_delivery(directory)
                self.assertEqual(caught.exception.code, expected)


    def test_symlink_loop_classified_and_declared_files_retained(self):
        for parent in (False, True):
            with self.subTest(parent=parent), tempfile.TemporaryDirectory() as temp:
                directory = write_delivery(Path(temp), DAY, "GB-11", {"web/carts.jsonl": [CART]})
                path = directory / "web/carts.jsonl"
                path.unlink()
                if parent:
                    path = path.parent
                    path.rmdir()
                try:
                    path.symlink_to(path.name, target_is_directory=parent)
                except OSError:
                    self.skipTest("Brak możliwości utworzenia dowiązania w środowisku testowym.")
                with self.assertRaises(DeliveryError) as caught:
                    inspect_delivery(directory)
                self.assertEqual((caught.exception.code, caught.exception.key), ("T-06", "web/carts.jsonl"))
                self.assertEqual(len(caught.exception.declared), 1)


class VolumeRegressionTests(unittest.TestCase):
    @staticmethod
    def _args(root, temp):
        return SimpleNamespace(root=[str(root)], start=DAY, end=DAY,
                               out=Path(temp) / "volume.json", repeat=True, generate_s=None,
                               min_orders=0, min_events=0, min_months=0, min_warehouses=0)

    def test_manifest_count_error_produces_fail_report(self):
        from etl.tests.performance import deliveries

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            directory = write_delivery(root, DAY, "GB-11", {"web/carts.jsonl": [CART]})
            manifest = directory / "manifest.json"
            manifest.write_text(re.sub(r'("rows"\s*:\s*)1', lambda m: m[1] + "9" * 5000,
                                       manifest.read_text(encoding="utf-8")), encoding="utf-8")
            run = {"exit_code": 1, "elapsed_s": 0.1, "summary": {"rows_read": 0, "tables": {}},
                   "_deliveries": [{"status": "failed", "files": []}]}
            with (patch("etl.tests.performance._import", return_value=run),
                  patch("etl.tests.performance._connect"),
                  patch("etl.tests.performance._database_checks", return_value={"warehouses": 0}),
                  patch("etl.tests.performance._scale", return_value={"orders": 0, "web_events": 0,
                        "history_months": None}),
                  patch("etl.tests.performance._repeat") as repeat):
                result = deliveries(self._args(root, temp))
            self.assertEqual(result["verdict"], "FAIL")
            self.assertTrue(any(c["check"].startswith("odczyt liczności") and c["status"] == "FAIL"
                                for c in result["checks"]))
            repeat.assert_not_called()

    def test_missing_roots_with_repeat_are_incomplete(self):
        from etl.tests.performance import deliveries

        with tempfile.TemporaryDirectory() as temp:
            with (patch("etl.tests.performance._connect"),
                  patch("etl.tests.performance._database_checks", return_value={"warehouses": 0}),
                  patch("etl.tests.performance._scale", return_value={"orders": 0, "web_events": 0,
                        "history_months": None}),
                  patch("etl.tests.performance._repeat") as repeat):
                result = deliveries(self._args(Path(temp) / "missing", temp))
            self.assertEqual(result["verdict"], "INCOMPLETE")
            repeat.assert_not_called()

    def test_manifest_counts_ignore_control_cases(self):
        from etl.tests.performance import _manifest_rows

        with tempfile.TemporaryDirectory() as temp:
            write_delivery(Path(temp), DAY, "GB-11", {"web/carts.jsonl": [CART],
                           "web/control_cases.csv": [{"source_system": "web", "file": "carts.jsonl",
                                                      "record_key": "C1", "expected_code": "T-02"}]})
            day = date.fromisoformat(DAY)
            self.assertEqual(_manifest_rows(temp, day, day), 1)

    def test_skipped_required_check_cannot_be_pass(self):
        verdict = Verdict()
        verdict.expect("GB-10", True)
        verdict.add("GB-11", "SKIPPED")
        self.assertEqual(verdict.result()["verdict"], "INCOMPLETE")

    def test_failed_check_has_priority_over_incomplete(self):
        verdict = Verdict()
        verdict.add("GB-11", "SKIPPED")
        verdict.expect("liczności", False)
        self.assertEqual(verdict.result()["verdict"], "FAIL")

    def test_no_missing_or_wrong_technical_control_case_can_pass(self):
        from etl.tests.performance import _check_technical_cases

        base = {"generator": "GB-11", "delivery_id": 1, "source_system": "web",
                "file_name": "events.jsonl", "expected_code": "T-02"}
        for status in ("OK", "NIEZGODNY", "NIEOCENIONY: plik nie wczytany w tej dostawie"):
            with self.subTest(status=status):
                verdict = Verdict()
                _check_technical_cases(verdict, [{**base, "wynik": status}])
                self.assertEqual(verdict.result()["verdict"], "PASS" if status == "OK" else "FAIL")

    def test_only_exact_rejection_match_can_be_accepted(self):
        from etl.tests.performance import _check_rejections

        cases = [
            (("T-02", "web/events.jsonl", True), "PASS"),
            (("T-03", "marketplace/orders.csv", True), "PASS"),
            (("T-03", "marketplace/orders.csv", False), "FAIL"),
            (("T-05", "web/events.jsonl", False), "FAIL"),
        ]
        for row, expected in cases:
            with self.subTest(row=row):
                verdict = Verdict()
                _check_rejections(verdict, [row])
                self.assertEqual(verdict.result()["verdict"], expected)

    def test_seven_unexpected_gb10_rejections_fail_volume_verdict(self):
        from etl.tests.performance import _check_rejections

        verdict = Verdict()
        rows = [("T-03", "marketplace/orders.csv", False)] * 7
        rows.extend([("T-04", "shop/orders.csv", True)] * 19)
        _check_rejections(verdict, rows)
        result = verdict.result()
        self.assertEqual(result["verdict"], "FAIL")
        self.assertEqual(result["checks"][0]["unexplained_count"], 7)
        self.assertEqual(result["checks"][0]["expected_t"], 19)

    def test_cli_returns_distinct_exit_codes(self):
        from etl.tests.performance import main

        for status, expected in (("PASS", 0), ("FAIL", 1), ("INCOMPLETE", 2)):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as temp:
                with patch("etl.tests.performance.deliveries",
                           return_value={"verdict": status, "checks": []}):
                    code = main(["deliveries", "--root", temp, "--from", DAY, "--to", DAY,
                                 "--out", str(Path(temp) / "volume.json")])
                self.assertEqual(code, expected)

    def test_business_case_is_not_reclassified_as_technical(self):
        from etl.tests.performance import _check_technical_cases

        verdict = Verdict()
        _check_technical_cases(verdict, [{"expected_code": "B-05", "wynik": "NIEZGODNY"}])
        self.assertEqual(verdict.result()["verdict"], "PASS")


class FullVolumeCoverageTests(unittest.TestCase):
    """AC5: poprawny import części danych nie jest odbiorem całej historii."""

    def test_complete_contracts_and_continuous_history(self):
        from etl.config.contracts import GENERATORS, all_contracts
        from etl.tests.performance import _full_coverage

        args = SimpleNamespace(start="2024-12-01", min_months=2)
        reports = [{"generator": g, "generator_version": "1.0.0", "status": "succeeded",
                    "files": [{"table": c.table, "source": c.source, "status": "loaded", "rows_accepted": 1}
                              for c in all_contracts().values() if g in c.generators]}
                   for g in GENERATORS]
        months = ["2024-12", "2025-01"]
        scale = {"months_by_domain": {d: months for d in ("sales", "web", "stock")}}
        verdict = Verdict()
        _full_coverage(verdict, reports, scale, args)
        self.assertEqual(verdict.result()["verdict"], "PASS")
        reports[1]["files"] = [f for f in reports[1]["files"] if f["source"] != "ads"]
        verdict = Verdict()
        _full_coverage(verdict, reports, scale, args)
        self.assertEqual(verdict.result()["verdict"], "FAIL")
        self.assertIn("ads", verdict.checks[1]["missing"]["GB-11"])

    def test_source_metrics_separate_loaded_and_skipped(self):
        from etl.tests.performance import _source_metrics

        loaded = {"status": "loaded", "source": "erp", "manifest_rows": 5,
                  "rows_read": 5, "rows_accepted": 4, "rows_rejected": 1,
                  "validate_s": 0.25, "write_s": 0.5}
        skipped = {"status": "skipped_file", "source": "erp", "manifest_rows": 7, "rows_skipped": 7}
        result = _source_metrics([{"status": "succeeded", "files": [loaded, skipped]},
                                  {"status": "failed", "files": [loaded]}])
        self.assertEqual(result["erp"], {"files_loaded": 1, "files_skipped": 1,
                                         "manifest_rows": 12, "rows_read": 5, "rows_accepted": 4,
                                         "rows_rejected": 1, "rows_skipped": 7,
                                         "validate_s": 0.25, "write_s": 0.5})

    def test_fixture_and_nonconsecutive_months_fail(self):
        from etl.tests.performance import _full_coverage

        verdict = Verdict()
        _full_coverage(verdict, [{"generator": "GB-11", "generator_version": "GB16-fixture-1",
                                 "status": "succeeded", "day": DAY, "files": []}],
                       {"months_by_domain": {"sales": ["2024-12", "2026-12"]}},
                       SimpleNamespace(start="2024-12-01", min_months=2))
        self.assertEqual(verdict.result()["verdict"], "FAIL")
        self.assertEqual(verdict.checks[-2]["status"], "FAIL")
        self.assertEqual(verdict.checks[-1]["missing"]["sales"], ["2025-01"])


if __name__ == "__main__":
    unittest.main()
