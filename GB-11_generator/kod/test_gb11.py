"""Regresja na wejściu sample GB-10 z repozytorium."""
import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import Input, sha
from generate import generate
from verify import verify


class DatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.out = cls.root / "pierwszy"
        cls.src = Input(Path(__file__).resolve().parents[2] / "GB-10_generator/dane_sample")
        generate(cls.src, cls.out, 20261201, 20000)
        with contextlib.redirect_stdout(io.StringIO()):
            verify(cls.src, cls.out, False)
        cls.summary = json.loads((cls.out / "raport.json").read_bytes())
        cls.first = cls.out / "dostawy" / cls.src.start

    def test_repeat(self):
        second = self.root / "drugi"
        generate(self.src, second, 20261201, 20000)
        def hashes(root):
            return {p.relative_to(root):sha(p) for p in (root / "dostawy").rglob("*") if p.is_file()}
        self.assertEqual(hashes(self.out), hashes(second))

    def test_zero_and_missing(self):
        with (self.first / "erp/stock_W1.csv").open(encoding="utf-8") as f:
            stock = {r["sku_code"]:r["qty_physical"] for r in csv.DictReader(f)}
        self.assertEqual(stock[self.summary["zero"][2]], "0")
        self.assertNotIn(self.summary["absent"][2], stock)

    def test_order_and_cost(self):
        self.assertEqual(self.summary["example"]["order_number"], "SKL-000123")
        self.assertEqual(self.summary["example"]["sku"], ["SKU-A","SKU-B"])
        self.assertEqual(len(self.summary["excluded_from_receipts"]), 6)
        with (self.out / "dostawy/2026-10-15/erp/goods_receipts.csv").open(encoding="utf-8") as f:
            receipt = next(r for r in csv.DictReader(f) if r["receipt_id"] == "PZ-1015-A")
        self.assertEqual((receipt["quantity"],receipt["unit_cost_pln"]), ("10","34.00"))

    def test_no_overwrite(self):
        with self.assertRaisesRegex(ValueError, "Katalog istnieje"):
            generate(self.src, self.out, 20261201, 20000)

    def test_sha_mismatch(self):
        path = self.first / "web/events.jsonl"
        with patch("verify.sha", side_effect=lambda p:"zmiana" if p == path else sha(p)):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                verify(self.src, self.out, False)

    def test_invalid_funnel_even_when_hash_matches(self):
        path = self.first / "web/events.jsonl"
        manifest = self.first / "manifest.json"
        old = path.read_bytes()
        meta = manifest.read_bytes()
        try:
            path.write_bytes(old.replace(b'"purchase"', b'"checkout"', 1))
            manifest.write_bytes(meta.replace(sha_bytes(old), sha(path).encode()))
            with self.assertRaises(ValueError):
                verify(self.src, self.out, False)
        finally:
            path.write_bytes(old)
            manifest.write_bytes(meta)

    def test_controls(self):
        self.assertEqual({r["expected_code"] for r in self.summary["controls"]},
                         {"B-05","T-02","T-04","T-05"})
        self.assertGreater(self.summary["checks"]["no_consent"], 0)
        self.assertGreaterEqual(self.summary["valid_events"], 20000)


def sha_bytes(data):
    import hashlib
    return hashlib.sha256(data).hexdigest().encode()


if __name__ == "__main__":
    unittest.main()
