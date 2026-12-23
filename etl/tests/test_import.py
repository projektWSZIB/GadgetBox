"""Testy niezależne od bazy, standardowy unittest."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from etl.config.contracts import CONTRACTS, all_contracts
from etl.extract.delivery import DeliveryError, inspect_delivery, read_csv
from etl.tests.fixture import ORDER_A, make_fixture
from etl.validation.technical import valid, validate

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "GB-10_generator/dane_sample"


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.spec = CONTRACTS["shop/order_lines.csv"]
        self.header = list(self.spec.headers)
        self.row = ["A", "1", "OF-A", "1", "50.00", "10.00", "", "", "", "2026-10-15T10:00:00+02:00"]

    def test_types(self):
        for value, typ, ok in [
            ("12.00", "money", True), ("12,00", "money", False), ("12.0", "money", False),
            ("2147483648", "int", False), ("-2147483648", "int", True), ("1.5", "int", False),
            ("2026-02-30", "date", False), ("2026-02-28", "date", True),
            ("2026-10-15T00:20:00", "time", False),
            ("2026-10-15T00:20:00+02:00", "time", True), ("true", "bool", True),
            ("tak", "bool", False), ("5901234123457", "ean", True),
            ("5901234123450", "ean", False), (" X", "code", False),
        ]:
            with self.subTest(value=value, kind=typ):
                self.assertEqual(valid(value, typ), ok)

    def test_good_and_repeat(self):
        out = validate(self.spec, self.header, [self.row, self.row])
        self.assertEqual((len(out.accepted), len(out.rejected)), (2, 0))

    def test_conflict(self):
        bad = self.row.copy()
        bad[3] = "2"
        out = validate(self.spec, self.header, [self.row, bad])
        self.assertEqual([x.code for x in out.rejected], ["T-04", "T-04"])

    def test_type(self):
        bad = self.row.copy()
        bad[3] = "blad"
        out = validate(self.spec, self.header, [bad])
        self.assertEqual((out.rejected[0].key, out.rejected[0].code), ("A|1", "T-02"))

    def test_empty(self):
        bad = self.row.copy()
        bad[3] = ""
        self.assertEqual(validate(self.spec, self.header, [bad]).rejected[0].code, "T-03")

    def test_enum(self):
        spec = CONTRACTS["shop/orders.csv"]
        row = dict.fromkeys(spec.headers, "")
        row.update(order_number="TEST", order_type="unknown", ordered_at=self.row[-1],
                   basket_discount_pln="0.00", shipping_fee_pln="0.00", order_net_pln="10.00",
                   updated_at=self.row[-1])
        out = validate(spec, list(spec.headers), [[row[k] for k in spec.headers]])
        self.assertEqual(out.rejected[0].code, "T-05")

    def test_business_not_technical(self):
        spec = CONTRACTS["shop/order_status_history.csv"]
        out = validate(spec, list(spec.headers), [["NO-ORDER", "returned", self.row[-1]]])
        self.assertEqual(len(out.accepted), 1)  # B-01/B-02 in transform.

    def test_wrong_width(self):
        self.assertEqual(validate(self.spec, self.header, [self.row[:-1]]).rejected[0].code, "T-02")

    def test_marketplace_customer_required(self):
        self.assertTrue(next(f for f in CONTRACTS["marketplace/orders.csv"].fields
                             if f.name == "customer_ref").required)

    def test_contract_ddl(self):
        ddl = (ROOT / "db/migrations/003_staging_zrodla.sql").read_text(encoding="utf-8")
        ddl += (ROOT / "db/migrations/002_staging_rejestr.sql").read_text(encoding="utf-8")
        # GB-14: 22 typy plików GB-10; GB-16 dodaje 18 typów (stany jako wzorzec).
        self.assertEqual(sum(not p.endswith("control_cases.csv") and s.generators == ("GB-10",)
                             for p, s in CONTRACTS.items()), 22)
        self.assertEqual(sum(not p.endswith("control_cases.csv") for p in all_contracts()), 40)
        for path, spec in all_contracts().items():
            with self.subTest(path=path):
                match = re.search(r"CREATE TABLE IF NOT EXISTS staging\." + spec.table + r" \((.*?)\n\);",
                                  ddl, flags=re.S)
                self.assertIsNotNone(match)
                columns = set(re.findall(r"^\s+(\w+)\s+(?:text|bigint|integer)\b", match.group(1), re.M))
                self.assertEqual(columns, set(spec.target_columns) | {"load_file_id", "row_no", "run_id"})


class ManifestTests(unittest.TestCase):
    def test_sample(self):
        for directory in sorted((SAMPLE / "dostawy").iterdir()):
            delivery = inspect_delivery(directory)
            total = 0
            for item in delivery.files:
                header, rows = read_csv(item)
                r = validate(item.spec, header, rows)
                self.assertEqual(r.count, item.count)
                total += r.count
            self.assertGreater(total, 0)

    def test_negatives(self):
        for code in ("T-01", "T-06", "T-07"):
            with self.subTest(code=code):
                case = next((SAMPLE / "testy_negatywne").glob(code + "_*"))
                day = next((case / "dostawy").iterdir())
                with self.assertRaises(DeliveryError) as err:
                    inspect_delivery(day)
                self.assertEqual(err.exception.code, code)

    def test_fixture(self):
        with tempfile.TemporaryDirectory() as temp:
            path = make_fixture(Path(temp), SAMPLE)
            d = inspect_delivery(path)
            item = next(i for i in d.files if i.relative == "shop/order_lines.csv")
            header, rows = read_csv(item)
            out = validate(item.spec, header, rows)
            self.assertEqual((out.count, len(out.accepted), len(out.rejected)), (4, 3, 1))
            self.assertEqual((out.rejected[0].key, out.rejected[0].code), (ORDER_A + "|3", "T-02"))

    def test_path_escape(self):
        with tempfile.TemporaryDirectory() as temp:
            path = make_fixture(Path(temp), SAMPLE)
            mpath = path / "manifest.json"
            m = json.loads(mpath.read_text())
            m["files"][0]["path"] = "../outside.csv"
            mpath.write_text(json.dumps(m))
            with self.assertRaises(DeliveryError):
                inspect_delivery(path)

    def test_changed_after_preflight(self):
        with tempfile.TemporaryDirectory() as temp:
            d = inspect_delivery(make_fixture(Path(temp), SAMPLE))
            item = d.files[0]
            item.path.write_bytes(item.path.read_bytes() + b"\n")
            with self.assertRaises(DeliveryError) as exc:
                read_csv(item)
            self.assertEqual(exc.exception.code, "T-06")

    def test_manifest_count(self):
        with tempfile.TemporaryDirectory() as temp:
            path = make_fixture(Path(temp), SAMPLE)
            mpath = path / "manifest.json"
            m = json.loads(mpath.read_text())
            m["files"][0]["rows"] += 1
            mpath.write_text(json.dumps(m))
            with self.assertRaises(DeliveryError) as exc:
                inspect_delivery(path)
            self.assertEqual(exc.exception.code, "T-06")


if __name__ == "__main__":
    unittest.main()
