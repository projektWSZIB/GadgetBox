"""Testy jednostkowe GB-16: rejestr, adaptery CSV/JSONL, manifest, reguły T-02–T-05.

Bez bazy danych. Oczekiwany wynik każdego testu jest w asercjach.
"""
import json
import os
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from etl.config.contracts import CONTRACTS, STOCK, TERYT, all_contracts, resolve
from etl.extract.delivery import DeliveryError, check_file, inspect_delivery, records, sha256
from etl.extract.formats import WRONG_TYPE, JsonlReader
from etl.tests.fixture_gb16 import big_files, encode, gb11_files, gb12_files, write_delivery
from etl.validation.technical import typed, valid, validate_records

ROOT = Path(__file__).resolve().parents[2]
DAY = "2026-10-15"
# Próbki z rzeczywistych generatorów są obowiązkowe dla regresji po synchronizacji z main.
GB11_SAMPLE = Path(os.environ.get("GB16_GB11_SAMPLE", ROOT / "GB-11_generator/raporty/przyklad"))
GB12_SAMPLE = Path(os.environ.get("GB16_GB12_SAMPLE", ROOT / "GB-12_generator/dane_sample/dostawy"))


def run(relative, rows, day=DAY):
    """Waliduje bajty pliku tak jak importer (adapter + walidacja)."""
    spec, scope = resolve(relative)
    data, _ = encode(relative, rows)
    from etl.extract.formats import reader_for
    return validate_records(spec, reader_for(spec).records(spec, data), scope=scope, day=day)


def codes(result):
    return [(r.row_no, r.code) for r in result.rejected]


class RegistryTests(unittest.TestCase):
    def test_gb16_mapping(self):
        expected = {
            "web/sessions.jsonl": "web_sessions", "web/events.jsonl": "web_events",
            "web/carts.jsonl": "web_carts", "erp/warehouses.csv": "erp_warehouses",
            "erp/goods_receipts.csv": "erp_goods_receipts", "erp/stock_W1.csv": "erp_stock",
            "erp/shipments.csv": "erp_shipments", "erp/shipment_lines.csv": "erp_shipment_lines",
            "erp/item_units.csv": "erp_item_units", "ads/campaigns.csv": "ads_campaigns",
            "ads/campaign_costs.csv": "ads_campaign_costs",
            "carrier/carriers.csv": "carrier_carriers",
            "carrier/shipment_status.jsonl": "carrier_shipment_status",
            "rma/cases.csv": "rma_cases", "rma/case_lines.csv": "rma_case_lines",
            "rma/case_status_history.csv": "rma_case_status_history",
            "rma/reason_codes.csv": "rma_reason_codes", "plan/sales_plan.csv": "plan_sales_plan",
        }
        for path, table in expected.items():
            with self.subTest(path=path):
                self.assertEqual(resolve(path)[0].table, table)
        for source in ("web", "ads", "carrier", "rma", "plan", "erp"):
            self.assertEqual(resolve(f"{source}/control_cases.csv")[0].table, "control_case")

    def test_formats_and_owners(self):
        jsonl = {p for p, s in all_contracts().items() if s.fmt == "jsonl"}
        self.assertEqual(jsonl, {"web/sessions.jsonl", "web/events.jsonl", "web/carts.jsonl",
                                 "carrier/shipment_status.jsonl"})
        self.assertEqual(resolve("rma/cases.csv")[0].generators, ("GB-12",))
        self.assertEqual(resolve("web/events.jsonl")[0].generators, ("GB-11",))
        self.assertEqual(resolve("erp/skus.csv")[0].generators, ("GB-10",))
        self.assertEqual(resolve("erp/control_cases.csv")[0].generators, ("GB-10", "GB-11"))

    def test_stock_pattern_any_number_of_warehouses(self):
        for name, scope in (("erp/stock_W1.csv", "W1"), ("erp/stock_W10.csv", "W10"),
                            ("erp/stock_MAG-KRK_2.csv", "MAG-KRK_2")):
            spec, found = resolve(name)
            self.assertIs(spec, STOCK)
            self.assertEqual(found, scope)
        for bad in ("erp/stock_.csv", "erp/stock_W 1.csv", "erp/stock_W1.jsonl",
                    "erp/stock_../x.csv", "erp/stock_" + "W" * 41 + ".csv", "erp/Stock_W1.csv",
                    "../erp/stock_W1.csv", "erp/stock_W1.csv/x", None, 7):
            self.assertIsNone(resolve(bad), bad)

    def test_unknown_files_rejected(self):
        for bad in ("erp/orders.csv", "web/sessions.csv", "plan/plan.csv", "model_wewnetrzny/x.csv",
                    "przekazanie/GB-11_koszty_sku.csv", "/etc/passwd", "web\\events.jsonl"):
            self.assertIsNone(resolve(bad), bad)

    def test_enums(self):
        allowed = {(p, f.name): f.allowed for p, s in all_contracts().items()
                   for f in s.fields if f.allowed}
        self.assertEqual(allowed[("web/sessions.jsonl", "device")],
                         {"desktop", "mobile", "tablet", "unknown"})
        self.assertEqual(allowed[("carrier/shipment_status.jsonl", "region")], set(TERYT))
        self.assertEqual(len(TERYT), 16)
        # B-02, B-06, B-11: słowniki z regułą B nie są T-05.
        for path, name in (("rma/case_lines.csv", "resolution_code"),
                           ("rma/case_status_history.csv", "status_code"),
                           ("plan/sales_plan.csv", "channel_code"),
                           ("erp/shipments.csv", "channel_code")):
            self.assertNotIn((path, name), allowed)

    def test_keys(self):
        self.assertEqual(CONTRACTS["carrier/shipment_status.jsonl"].keys,
                         ("shipment_id", "response_at"))
        self.assertEqual(STOCK.keys, ("snapshot_date", "warehouse_code", "sku_code"))
        self.assertEqual(CONTRACTS["plan/sales_plan.csv"].keys,
                         ("plan_month", "channel_code", "plan_version"))


class TypeTests(unittest.TestCase):
    def test_offsets(self):
        for value, ok in (("2026-10-15T10:00:00+02:00", True), ("2026-10-15T10:00:00+02:60", False),
                          ("2026-10-15T10:00:00+02:99", False), ("2026-10-15T10:00:00+15:59", True),
                          ("2026-10-15T10:00:00-15:59", True), ("2026-10-15T10:00:00+16:00", False),
                          ("2026-10-15T10:00:00Z", False), ("2026-10-15T10:00:00.123456+01:00", True),
                          ("2026-10-15 10:00:00+01:00", False), ("2026-10-15T24:00:00+01:00", False)):
            with self.subTest(value=value):
                self.assertEqual(valid(value, "time"), ok)

    def test_typed_equivalence(self):
        self.assertEqual(typed("1", "int"), typed("01", "int"))
        self.assertEqual(typed("2026-10-15T10:00:00+02:00", "time"),
                         typed("2026-10-15T08:00:00+00:00", "time"))
        self.assertEqual(typed("12.30", "money"), Decimal("12.30"))
        self.assertNotEqual(typed("A", "code"), typed("a", "code"))
        self.assertEqual(typed("x", "int"), ("!", "x"))
        self.assertIsNone(typed("", "int"))

    def test_money_precision(self):
        self.assertTrue(valid("999999999999.99", "money"))
        self.assertFalse(valid("1.005", "money"))
        self.assertFalse(valid("1e3", "money"))
        self.assertFalse(valid("1 000.00", "money"))


class JsonlTests(unittest.TestCase):
    def test_types_and_nulls(self):
        out = run("web/carts.jsonl", [
            {"cart_id": "C1", "session_id": "S1", "created_at": "2026-10-15T10:00:00+02:00",
             "item_count": 0, "order_number": None},
        ])
        self.assertEqual((out.count, out.accepted_count, codes(out)), (1, 1, []))

    def test_errors_per_record(self):
        good = {"session_id": "S1", "started_at": "2026-10-15T10:00:00+02:00", "device": "mobile",
                "has_consent": True}
        rows = [
            good,                                                   # 1 ok
            '{"session_id": "S2", "started_at": ',                  # 2 składnia -> T-02
            {**good, "session_id": "S3", "device": "tv"},           # 3 słownik -> T-05
            {k: v for k, v in good.items() if k != "started_at"} | {"session_id": "S4"},  # T-03
            {**good, "session_id": "S5", "has_consent": "true"},    # 5 flaga jako tekst -> T-02
            {**good, "session_id": "S6", "started_at": None},       # 6 null wymagany -> T-03
            "",                                                     # 7 pusty wiersz -> T-02
            "[1, 2]",                                               # 8 nie obiekt -> T-02
            {**good, "session_id": "S9", "extra": 1},               # 9 pole spoza kontraktu -> T-02
            '{"session_id": "S10", "session_id": "S11"}',           # 10 powtórzony klucz -> T-02
            {**good, "session_id": 11},                             # 11 kod jako liczba -> T-02
            {**good, "session_id": "S12", "started_at": "2026-10-15T10:00:00+02:60"},  # T-02
        ]
        out = run("web/sessions.jsonl", rows)
        self.assertEqual(codes(out), [(2, "T-02"), (3, "T-05"), (4, "T-03"), (5, "T-02"),
                                      (6, "T-03"), (7, "T-02"), (8, "T-02"), (9, "T-02"),
                                      (10, "T-02"), (11, "T-02"), (12, "T-02")])
        self.assertEqual(out.count, out.accepted_count + len(out.rejected))
        self.assertEqual(next(r.key for r in out.rejected if r.row_no == 2), "row:2")
        self.assertEqual(next(r.key for r in out.rejected if r.row_no == 3), "S3")

    def test_money_as_number_rejected_and_decimal_kept(self):
        base = {"shipment_id": "P1", "carrier_code": "K", "response_at": "2026-10-15T10:00:00+02:00",
                "promised_delivery_on": DAY, "region": "12"}
        out = run("carrier/shipment_status.jsonl", [
            {**base, "cost_net_pln": "12.30"},
            {**base, "response_at": "2026-10-15T11:00:00+02:00", "cost_net_pln": 12.30},
            {**base, "response_at": "2026-10-15T12:00:00+02:00", "region": "03"},
        ])
        self.assertEqual(codes(out), [(2, "T-02"), (3, "T-05")])
        spec, _ = resolve("carrier/shipment_status.jsonl")
        values = next(JsonlReader().records(spec, b'{"cost_net_pln": 0.1}\n')).values
        self.assertEqual(values["cost_net_pln"], WRONG_TYPE)

    def test_invalid_utf8_line_only(self):
        spec, _ = resolve("web/carts.jsonl")
        good = json.dumps({"cart_id": "C1", "session_id": "S1",
                           "created_at": "2026-10-15T10:00:00+02:00", "item_count": 1})
        data = good.encode() + b"\n" + b'{"cart_id": "\xff"}\n'
        out = validate_records(spec, JsonlReader().records(spec, data))
        self.assertEqual(codes(out), [(2, "T-02")])

    def test_empty_file_and_trailing_newline(self):
        spec, _ = resolve("carrier/shipment_status.jsonl")
        self.assertEqual(JsonlReader().inspect(spec, b""), (0, None))
        self.assertEqual(JsonlReader().inspect(spec, b"{}\n{}"), (2, None))
        self.assertEqual(JsonlReader().inspect(spec, b"{}\n\n"), (2, None))

    def test_typed_key_conflict_jsonl(self):
        base = {"shipment_id": "P1", "carrier_code": "K", "promised_delivery_on": DAY,
                "region": "12"}
        out = run("carrier/shipment_status.jsonl", [
            {**base, "response_at": "2026-10-15T10:00:00+02:00", "cost_net_pln": "1.00"},
            {**base, "response_at": "2026-10-15T08:00:00+00:00", "cost_net_pln": "2.00"},
            {**base, "response_at": "2026-10-15T09:00:00+00:00", "cost_net_pln": "2.00"},
        ])
        self.assertEqual(codes(out), [(1, "T-04"), (2, "T-04")])


class CsvRuleTests(unittest.TestCase):
    def test_typed_composite_key_conflict(self):
        rows = [{"shipment_id": "P1", "line_no": "1", "quantity": "1"},
                {"shipment_id": "P1", "line_no": "01", "quantity": "2"},
                {"shipment_id": "P1", "line_no": "2", "quantity": "1"}]
        self.assertEqual(codes(run("erp/shipment_lines.csv", rows)), [(1, "T-04"), (2, "T-04")])

    def test_conflict_independent_of_order(self):
        rows = [{"shipment_id": "P1", "line_no": "2", "quantity": "1"},
                {"shipment_id": "P1", "line_no": "1", "quantity": "1"},
                {"shipment_id": "P1", "line_no": "2", "quantity": "1"},
                {"shipment_id": "P1", "line_no": "1", "quantity": "9"}]
        self.assertEqual(codes(run("erp/shipment_lines.csv", rows)), [(2, "T-04"), (4, "T-04")])
        self.assertEqual(codes(run("erp/shipment_lines.csv", rows[::-1])), [(1, "T-04"), (3, "T-04")])

    def test_identical_duplicates_accepted(self):
        rows = [{"shipment_id": "P1", "line_no": "1", "quantity": "1"}] * 3
        out = run("erp/shipment_lines.csv", rows)
        self.assertEqual((out.accepted_count, codes(out)), (3, []))
        # Ta sama treść po normalizacji typów to identyczne powtórzenie (RZ-08), nie T-04.
        out = run("erp/shipment_lines.csv", [{"shipment_id": "P1", "line_no": "1", "quantity": "1"},
                                             {"shipment_id": "P1", "line_no": "01", "quantity": "01"}])
        self.assertEqual(codes(out), [])

    def test_broken_row_with_same_key_rejects_both(self):
        spec = resolve("erp/shipment_lines.csv")[0]
        data = b"shipment_id,line_no,quantity\nP1,1,1\nP1,1\n"
        out = validate_records(spec, records_for(spec, data))
        self.assertEqual(codes(out), [(1, "T-04"), (2, "T-04")])
        data = b"shipment_id,line_no,quantity\nP1,1,1\nP1,1,blad\n"
        out = validate_records(spec, records_for(spec, data))
        self.assertEqual(codes(out), [(1, "T-04"), (2, "T-04")])

    def test_stock_scope_and_day(self):
        good = {"snapshot_date": DAY, "warehouse_code": "W1", "sku_code": "A", "qty_physical": "1",
                "qty_reserved": "0", "qty_available": "1", "qty_damaged": "0"}
        rows = [good, {**good, "sku_code": "B", "warehouse_code": "W2"},
                {**good, "sku_code": "C", "snapshot_date": "2026-10-14"},
                {**good, "sku_code": "D", "qty_reserved": "-1"},          # B-09, nie T
                {**good, "sku_code": "E", "qty_available": "7"}]          # RZ-06, nie T
        out = run("erp/stock_W1.csv", rows)
        self.assertEqual(codes(out), [(2, "T-05"), (3, "T-05")])
        self.assertEqual(out.rejected[0].key, f"{DAY}|W2|B")

    def test_plan_empty_channel_is_key(self):
        rows = [{"plan_month": "2026-10-01", "channel_code": "", "plan_version": "v1",
                 "net_plan_pln": "1.00"},
                {"plan_month": "2026-10-01", "channel_code": "", "plan_version": "v1",
                 "net_plan_pln": "2.00"},
                {"plan_month": "2026-10-01", "channel_code": "SHOP", "plan_version": "v1",
                 "net_plan_pln": "2.00"},
                {"plan_month": "2026-10-15", "channel_code": "XX", "plan_version": "v1",
                 "net_plan_pln": "2.00"},                                 # B-11, nie T
                {"plan_month": "2026-11-01", "channel_code": "SHOP", "plan_version": "",
                 "net_plan_pln": "2.00"}]                                 # T-03
        out = run("plan/sales_plan.csv", rows)
        self.assertEqual(codes(out), [(1, "T-04"), (2, "T-04"), (5, "T-03")])
        self.assertEqual(out.rejected[0].key, "2026-10-01||v1")
        self.assertEqual(out.rejected[-1].key, "2026-11-01|SHOP|")

    def test_partial_key_and_unreadable_key_audit(self):
        rows = [{"plan_month": "2026-10-01", "channel_code": "SHOP", "plan_version": "",
                 "net_plan_pln": "1.00"},
                {"plan_month": "", "channel_code": "", "plan_version": "", "net_plan_pln": "1.00"},
                {"plan_month": "2026-10-01", "channel_code": "", "plan_version": "bad key",
                 "net_plan_pln": ""}]
        out = run("plan/sales_plan.csv", rows)
        self.assertEqual([(r.row_no, r.code, r.key) for r in out.rejected],
                         [(1, "T-03", "2026-10-01|SHOP|"), (2, "T-03", "row:2"),
                          (3, "T-02", "row:3")])


    def test_rma_rules(self):
        files = gb12_files("U", DAY)
        lines = files["rma/case_lines.csv"] + [
            {**files["rma/case_lines.csv"][0], "line_no": "2", "resolution_code": "unknown"},  # B-06
            {**files["rma/case_lines.csv"][0], "line_no": "3", "fulfilment_method": "cash"},  # T-05
        ]
        self.assertEqual(codes(run("rma/case_lines.csv", lines)), [(4, "T-05")])
        cases = files["rma/cases.csv"] + [{**files["rma/cases.csv"][0], "case_number": "X",
                                           "case_type": "return"}]
        self.assertEqual(codes(run("rma/cases.csv", cases)), [(3, "T-05")])

    def test_polish_and_quotes_roundtrip(self):
        spec = resolve("ads/campaigns.csv")[0]
        data, _ = encode("ads/campaigns.csv", gb11_files("Q", DAY)["ads/campaigns.csv"])
        values = next(records_for(spec, data)).values
        self.assertEqual(values["campaign_name"], 'Jesień, "wyprzedaż"')


def records_for(spec, data):
    from etl.extract.formats import reader_for
    return reader_for(spec).records(spec, data)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def make(self, generator="GB-11", files=None, **kwargs):
        files = files if files is not None else gb11_files("M", DAY)
        return write_delivery(self.root / kwargs.pop("sub", "d"), DAY, generator, files, **kwargs)

    def error(self, directory):
        with self.assertRaises(DeliveryError) as ctx:
            inspect_delivery(directory)
        return ctx.exception

    def test_valid_gb11_and_gb12(self):
        d = inspect_delivery(self.make())
        self.assertEqual((d.generator, d.version), ("GB-11", "GB16-fixture-1"))
        scopes = sorted((f.relative, f.scope) for f in d.files if f.scope)
        self.assertEqual(scopes, [("erp/stock_W1.csv", "W1"), ("erp/stock_W2.csv", "W2"),
                                  ("erp/stock_W3.csv", "W3")])
        d = inspect_delivery(self.make("GB-12", gb12_files("M", DAY), sub="e"))
        self.assertEqual(d.sources, ["plan", "rma"])

    def test_wrong_owner(self):
        e = self.error(self.make("GB-10"))
        self.assertIsNone(e.code)
        e = self.error(self.make("GB-12", sub="e"))
        self.assertIsNone(e.code)

    def test_unknown_generator(self):
        self.assertIsNone(self.error(self.make("GB-99")).code)

    def test_synthetic_false_and_missing_manifest(self):
        self.assertEqual(self.error(self.make(synthetic=False)).code, "T-07")
        d = self.make(sub="e")
        (d / "manifest.json").unlink()
        self.assertEqual(self.error(d).code, "T-07")

    def test_metadata(self):
        for patch in (lambda m: m.update(data_day="2026-10-16"), lambda m: m.pop("seed"),
                      lambda m: m.update(seed="1"), lambda m: m.update(generator_version=""),
                      lambda m: m.update(files=[])):
            with self.subTest(patch=patch):
                sub = f"m{id(patch)}"
                self.assertEqual(self.error(self.make(sub=sub, manifest_patch=patch)).code, "T-06")

    def test_missing_declared_file_is_t06(self):
        d = self.make()
        (d / "web/carts.jsonl").unlink()
        e = self.error(d)
        self.assertEqual((e.code, e.key, e.table), ("T-06", "web/carts.jsonl", "web_carts"))

    def test_hash_count_duplicate_path(self):
        def bad_hash(m):
            m["files"][0]["sha256"] = "0" * 64
        def bad_rows(m):
            next(f for f in m["files"] if f["path"] == "web/events.jsonl")["rows"] += 1
        def duplicate(m):
            m["files"].append(dict(m["files"][0]))
        for i, patch in enumerate((bad_hash, bad_rows, duplicate)):
            self.assertEqual(self.error(self.make(sub=f"h{i}", manifest_patch=patch)).code, "T-06")

    def test_path_escape_and_undeclared(self):
        def escape(m):
            m["files"][0]["path"] = "../erp/warehouses.csv"
        self.assertIsNone(self.error(self.make(sub="a", manifest_patch=escape)).code)
        d = self.make(sub="b")
        (d / "web/notes.txt").write_text("x", encoding="utf-8")
        self.assertEqual(self.error(d).code, "T-06")

    def test_invalid_warehouse_file_name(self):
        files = gb11_files("M", DAY)
        files["erp/stock_W 4.csv"] = files.pop("erp/stock_W3.csv")
        self.assertIsNone(self.error(self.make(files=files)).code)

    def test_missing_required_column_t01(self):
        d = self.make(headers={"erp/goods_receipts.csv": [
            "receipt_id", "warehouse_code", "sku_code", "received_on", "quantity",
            "unit_cost_pln"]}, files={**gb11_files("M", DAY), "erp/goods_receipts.csv": [
                {"receipt_id": "X", "warehouse_code": "W1", "sku_code": "A",
                 "received_on": DAY, "quantity": "1", "unit_cost_pln": "1.00"}]})
        self.assertEqual(self.error(d).code, "T-01")

    def test_csv_bad_encoding_fails_file(self):
        files = gb11_files("M", DAY)
        files["erp/warehouses.csv"] = "warehouse_code,warehouse_name\nW1,\xff\n".encode("latin-1")
        e = self.error(self.make(files=files))
        self.assertIsNone(e.code)
        self.assertEqual(e.key, "erp/warehouses.csv")

    def test_file_changed_after_preflight(self):
        d = inspect_delivery(self.make())
        item = next(f for f in d.files if f.relative == "web/events.jsonl")
        item.path.write_bytes(item.path.read_bytes() + b"\n")
        with self.assertRaises(DeliveryError) as ctx:
            check_file(item)
        self.assertEqual(ctx.exception.code, "T-06")

    def test_records_use_verified_bytes(self):
        d = inspect_delivery(self.make())
        item = next(f for f in d.files if f.relative == "web/sessions.jsonl")
        raw = check_file(item)
        item.path.write_bytes(b"zmienione")
        self.assertEqual(sha256(raw), item.digest)
        self.assertEqual(len(list(records(item, raw))), 2)

    def test_big_fixture_stock_files_keep_their_warehouse(self):
        # Regresja: generator w pętli wiązał kod ostatniego magazynu dla wszystkich plików.
        files = big_files("T", DAY, 0, 2, ("W1", "W2"))
        for code in ("W1", "W2"):
            self.assertEqual({r["warehouse_code"] for r in files[f"erp/stock_{code}.csv"]}, {code})


class StrictManifestTests(ManifestTests):
    """DEF-GB16-02: ścisła struktura manifestu, powtórzone klucze, stałe i typy."""

    def rewrite(self, directory, transform):
        path = directory / "manifest.json"
        path.write_text(transform(path.read_text(encoding="utf-8")), encoding="utf-8")
        return directory

    def test_duplicate_synthetic_in_any_order_is_t07(self):
        for sub, text in (("a", '"synthetic": false, "synthetic": true'),
                          ("b", '"synthetic": true, "synthetic": false'),
                          ("c", '"synthetic": true, "synthetic": true')):
            with self.subTest(order=text):
                d = self.rewrite(self.make(sub=sub), lambda t, x=text: t.replace('"synthetic": true', x, 1))
                self.assertEqual(self.error(d).code, "T-07")

    def test_synthetic_must_be_boolean_true(self):
        for sub, value in (("a", "1"), ("b", '"true"'), ("c", "NaN"), ("d", "null")):
            with self.subTest(value=value):
                d = self.rewrite(self.make(sub=sub), lambda t, v=value: t.replace('"synthetic": true',
                                                                                  f'"synthetic": {v}', 1))
                self.assertEqual(self.error(d).code, "T-07")

    def test_invalid_json_and_bom_are_t07(self):
        for sub, transform in (("a", lambda t: t[:-5]), ("b", lambda t: "\ufeff" + t)):
            with self.subTest(sub=sub):
                self.assertEqual(self.error(self.rewrite(self.make(sub=sub), transform)).code, "T-07")

    def test_duplicate_metadata_keys_are_t06(self):
        for sub, key in (("a", "generator"), ("b", "seed"), ("c", "data_day"), ("d", "generator_version")):
            with self.subTest(key=key):
                d = self.rewrite(self.make(sub=sub), lambda t, k=key: t.replace(
                    f'"{k}":', f'"{k}": "X", "{k}":', 1))
                self.assertEqual(self.error(d).code, "T-06")

    def test_duplicate_file_entry_keys_are_t06(self):
        for sub, key in (("a", "path"), ("b", "sha256"), ("c", "rows")):
            with self.subTest(key=key):
                d = self.rewrite(self.make(sub=sub), lambda t, k=key: t.replace(
                    f'"{k}":', f'"{k}": 1, "{k}":', 1))
                self.assertEqual(self.error(d).code, "T-06")

    def test_forbidden_constants_in_metadata_are_t06(self):
        for sub, transform in (("a", lambda t: t.replace('"seed": 16', '"seed": NaN')),
                               ("b", lambda t: t.replace('"rows": 3', '"rows": Infinity', 1)),
                               ("c", lambda t: t.replace('"seed": 16', '"seed": -Infinity'))):
            with self.subTest(sub=sub):
                self.assertEqual(self.error(self.rewrite(self.make(sub=sub), transform)).code, "T-06")

    def test_unknown_or_missing_keys_and_types_are_t06(self):
        patches = {
            "extra": lambda m: m.update(comment="x"),
            "no_generator": lambda m: m.pop("generator"),
            "generator_int": lambda m: m.update(generator=11),
            "day_int": lambda m: m.update(data_day=20261015),
            "seed_bool": lambda m: m.update(seed=True),
            "seed_float": lambda m: m.update(seed=16.0),
            "files_dict": lambda m: m.update(files={"path": "x"}),
            "entry_extra": lambda m: m["files"][0].update(note="x"),
            "entry_missing": lambda m: m["files"][0].pop("rows"),
            "path_int": lambda m: m["files"][0].update(path=7),
            "sha_upper": lambda m: m["files"][0].update(sha256=m["files"][0]["sha256"].upper()),
            "rows_text": lambda m: m["files"][0].update(rows="3"),
            "rows_bool": lambda m: m["files"][0].update(rows=True),
            "rows_negative": lambda m: m["files"][0].update(rows=-1),
        }
        for name, patch in patches.items():
            with self.subTest(case=name):
                self.assertEqual(self.error(self.make(sub=name, manifest_patch=patch)).code, "T-06")

    def test_file_error_keeps_declared_files(self):
        d = self.make(sub="decl", manifest_patch=lambda m: m["files"][2].update(rows=99))
        e = self.error(d)
        self.assertEqual(e.code, "T-06")
        self.assertEqual(len(e.declared), len(gb11_files("M", DAY)))


class SemanticDuplicateTests(unittest.TestCase):
    """DEF-GB16-03: T-04 według równoważności semantycznej znormalizowanych typów."""

    COST = {"cost_date": DAY, "campaign_code": "K-1", "cost_net_pln": "0.00"}

    def test_zero_and_negative_zero_are_identical(self):
        out = run("ads/campaign_costs.csv", [self.COST, {**self.COST, "cost_net_pln": "-0.00"}])
        self.assertEqual((out.accepted_count, codes(out)), (2, []))

    def test_conflicting_amount_rejects_all_in_any_order(self):
        rows = [self.COST, {**self.COST, "cost_net_pln": "0.01"}, self.COST]
        for ordered in (rows, rows[::-1], [rows[1], rows[0], rows[2]]):
            out = run("ads/campaign_costs.csv", ordered)
            self.assertEqual(codes(out), [(1, "T-04"), (2, "T-04"), (3, "T-04")])

    def test_integer_with_leading_zero_is_same_key_and_content(self):
        line = {"shipment_id": "P-1", "line_no": "1", "quantity": "2"}
        out = run("erp/shipment_lines.csv", [line, {**line, "line_no": "01", "quantity": "02"}])
        self.assertEqual((out.accepted_count, codes(out)), (2, []))
        out = run("erp/shipment_lines.csv", [line, {**line, "line_no": "01", "quantity": "3"}])
        self.assertEqual(codes(out), [(1, "T-04"), (2, "T-04")])

    def test_equivalent_timestamps_and_null_versus_missing(self):
        event = {"event_id": "E-1", "session_id": "S-1", "event_type": "session_start",
                 "event_at": "2026-10-16T01:00:00+02:00", "offer_code": None, "has_consent": True}
        same = {"event_id": "E-1", "session_id": "S-1", "event_type": "session_start",
                "event_at": "2026-10-15T23:00:00.000000+00:00", "has_consent": True}
        out = run("web/events.jsonl", [event, same])
        self.assertEqual((out.accepted_count, codes(out)), (2, []))
        other = {**same, "event_at": "2026-10-15T23:00:01+00:00"}
        self.assertEqual(codes(run("web/events.jsonl", [event, other])), [(1, "T-04"), (2, "T-04")])

    def test_identical_duplicate_is_accepted(self):
        out = run("ads/campaign_costs.csv", [self.COST, self.COST])
        self.assertEqual((out.count, out.accepted_count, out.rejected), (2, 2, []))


class TimestampRobustnessTests(unittest.TestCase):
    """DEF-GB16-05: każda wartość przyjęta przez valid() ma typed() bez wyjątku."""

    VALID = ("0001-01-01T00:00:00+00:00", "0001-01-01T00:30:00+01:00", "0001-01-01T15:59:00+15:59",
             "9999-12-31T23:59:59.999999-15:59", "9999-12-31T23:30:00-01:00",
             "2024-02-29T23:30:00-02:00", "2026-12-31T23:59:59.5+00:00", "2026-03-29T02:30:00+02:00")
    INVALID = ("0000-01-01T00:00:00+00:00", "2026-02-29T00:00:00+00:00", "2026-12-31T23:59:60+00:00",
               "2026-01-01T00:00:00.1234567+00:00", "10000-01-01T00:00:00+00:00",
               "2026-01-01T00:00:00+16:00", "2026-01-01T00:00:00", "2026-01-01 00:00:00+00:00",
               "2026-01-01T24:00:00+00:00")

    def test_valid_values_never_raise(self):
        for value in self.VALID:
            with self.subTest(value=value):
                self.assertTrue(valid(value, "time"))
                self.assertEqual(typed(value, "time")[0], "t")

    def test_utc_normalization_crosses_day_year_and_leap_day(self):
        self.assertEqual(typed("2024-03-01T00:30:00+01:00", "time"), typed("2024-02-29T23:30:00+00:00", "time"))
        self.assertEqual(typed("0001-01-01T00:30:00+01:00", "time"),
                         typed("0001-01-01T00:00:00+00:00", "time")[:1] + (typed(
                             "0001-01-01T00:00:00+00:00", "time")[1] - 30 * 60 * 10**6,))
        self.assertNotEqual(typed("2026-01-01T00:00:00.000001+00:00", "time"),
                            typed("2026-01-01T00:00:00+00:00", "time"))

    def test_invalid_values_are_t02_not_exceptions(self):
        for value in self.INVALID:
            with self.subTest(value=value):
                self.assertFalse(valid(value, "time"))
                self.assertEqual(typed(value, "time"), ("!", value))

    def test_extreme_timestamp_rejects_only_its_record(self):
        good = {"session_id": "S-1", "started_at": "0001-01-01T00:30:00+01:00", "device": "mobile",
                "has_consent": True}
        bad = {**good, "session_id": "S-2", "started_at": "2026-02-29T00:00:00+00:00"}
        late = {**good, "session_id": "S-3", "started_at": "9999-12-31T23:30:00-01:00"}
        out = run("web/sessions.jsonl", [good, bad, late])
        self.assertEqual((out.count, out.accepted_count, codes(out)), (3, 2, [(2, "T-02")]))


class ValidateSummaryTests(unittest.TestCase):
    """DEF-GB16-04: validate rozlicza dostawy, pliki, tabele i kody; raport = summary."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def check(self, root, start, end):
        from etl.__main__ import main
        report = self.root / "out" / "validate.json"
        code = main(["validate", "--root", str(root), "--from", start, "--to", end, "--report", str(report)])
        detail = json.loads(report.read_text(encoding="utf-8"))
        summary = json.loads(report.with_name("validate.summary.json").read_text(encoding="utf-8"))
        files = [f for d in detail for f in d.get("files", []) if f["status"] == "validated"]
        self.assertEqual(summary["deliveries_total"], len(detail))
        self.assertEqual(summary["files_total"], sum(len(d.get("files", [])) for d in detail))
        for name in ("rows_read", "rows_accepted", "rows_rejected"):
            self.assertEqual(summary[name], sum(f[name] for f in files))
            self.assertEqual(summary[name], sum(t[name] for t in summary["tables"].values()))
        for table, figures in summary["tables"].items():
            self.assertEqual(figures["rows_read"], figures["rows_accepted"] + figures["rows_rejected"], table)
        codes_total = {}
        for f in files:
            for c, n in f["reject_codes"].items():
                codes_total[c] = codes_total.get(c, 0) + n
        self.assertEqual(summary["reject_codes"], codes_total)
        self.assertEqual(sum(codes_total.values()), summary["rows_rejected"])
        return code, detail, summary

    def test_fixture_with_rejects_is_not_a_delivery_failure(self):
        files = gb11_files("V", DAY)
        files["ads/campaign_costs.csv"].append({"cost_date": DAY, "campaign_code": "K-V", "cost_net_pln": "1.00"})
        write_delivery(self.root / "d", DAY, "GB-11", files)
        code, detail, summary = self.check(self.root / "d", DAY, DAY)
        self.assertEqual(code, 0)
        self.assertEqual(summary["deliveries"], {"validated": 1})
        self.assertEqual(summary["reject_codes"], {"T-04": 2})
        self.assertEqual(summary["tables"]["ads_campaign_costs"],
                         {"rows_read": 2, "rows_accepted": 0, "rows_rejected": 2})

    def test_failed_delivery_lists_declared_files(self):
        write_delivery(self.root / "d", DAY, "GB-11", gb11_files("F", DAY),
                       manifest_patch=lambda m: m["files"][0].update(rows=99))
        code, detail, summary = self.check(self.root / "d", DAY, DAY)
        self.assertEqual(code, 1)
        statuses = sorted({f["status"] for f in detail[0]["files"]})
        self.assertEqual(statuses, ["failed", "not_processed"])
        self.assertEqual(summary["files"]["failed"], 1)
        self.assertEqual(summary["rows_read"], 0)

    def test_real_gb11_sample(self):
        self.assertTrue(GB11_SAMPLE.is_dir(), f"Brak obowiązkowej próbki GB-11: {GB11_SAMPLE}")
        code, detail, summary = self.check(GB11_SAMPLE, "2024-01-01", "2027-01-01")
        self.assertEqual(code, 0)
        self.assertEqual(summary["deliveries"], {"validated": 2})
        self.assertGreater(summary["rows_read"], 3000)
        # Przypadki kontrolne T próbki: T-04 (2 rekordy konfliktu), T-02, T-03, T-05.
        self.assertEqual(summary["reject_codes"], {"T-02": 1, "T-03": 1, "T-04": 2, "T-05": 1})
        self.assertIn("erp_stock", summary["tables"])

    def test_real_gb12_sample(self):
        self.assertTrue(GB12_SAMPLE.is_dir(), f"Brak obowiązkowej próbki GB-12: {GB12_SAMPLE}")
        code, _, summary = self.check(GB12_SAMPLE, "2024-01-01", "2027-01-01")
        self.assertEqual(code, 0)
        self.assertEqual(summary["deliveries"], {"validated": 3})
        self.assertEqual(summary["reject_codes"], {"T-02": 2, "T-03": 2, "T-04": 4, "T-05": 2})
        self.assertEqual((summary["rows_read"], summary["rows_accepted"], summary["rows_rejected"]),
                         (1147, 1137, 10))
        for table in ("rma_cases", "rma_case_lines", "rma_case_status_history",
                      "rma_reason_codes", "plan_sales_plan"):
            self.assertGreater(summary["tables"][table]["rows_accepted"], 0, table)

    def test_real_gb12_technical_control_case_keys(self):
        import csv

        self.assertTrue(GB12_SAMPLE.is_dir(), f"Brak obowiązkowej próbki GB-12: {GB12_SAMPLE}")
        expected, actual = set(), set()
        for directory in sorted(GB12_SAMPLE.iterdir()):
            delivery = inspect_delivery(directory)
            for item in delivery.files:
                raw = check_file(item)
                if item.spec.table == "control_case":
                    for case in csv.DictReader(raw.decode("utf-8").splitlines()):
                        if case["expected_code"].startswith("T-"):
                            expected.add((directory.name, case["source_system"] + "/" + case["file"],
                                          case["record_key"], case["expected_code"]))
                else:
                    outcome = validate_records(item.spec, records(item, raw), scope=item.scope, day=delivery.day)
                    actual.update((directory.name, item.relative, r.key, r.code) for r in outcome.rejected)
        self.assertEqual(len(expected), 8)
        self.assertEqual(actual, expected)


class ControlSqlTests(unittest.TestCase):
    """DEF-GB16-07: mapowanie K11 wygenerowane z rejestru, sekcje SQL do testów."""

    def test_contract_block_matches_registry(self):
        from etl.tests.sqlcheck import contract_values, embedded_values
        self.assertEqual(embedded_values(), contract_values())

    def test_sections_are_single_statements(self):
        from etl.tests.sqlcheck import VERIFY_GB10_GB11, VERIFY_GB16, section
        for path, label in ((VERIFY_GB16, "K11"), (VERIFY_GB16, "K13"), (VERIFY_GB10_GB11, "S1"),
                            (VERIFY_GB10_GB11, "S2")):
            with self.subTest(label=label):
                text = section(path, label)
                self.assertTrue(text.startswith(("SELECT", "WITH", "--")))
                self.assertNotIn("\\echo", text)


class VolumeVerdictTests(unittest.TestCase):
    """DEF-GB16-08: brak danych źródła to SKIPPED, nie PASS; FAIL rozstrzyga werdykt."""

    def test_missing_source_is_skipped(self):
        from argparse import Namespace

        from etl.tests.performance import Verdict, _thresholds
        verdict = Verdict()
        scale = {"orders": 110000, "web_events": 0, "history_months": 24}
        _thresholds(verdict, scale, Namespace(min_orders=100000, min_events=1000000, min_months=24,
                                              min_warehouses=2), 0)
        statuses = {c["check"]: c["status"] for c in verdict.checks}
        self.assertEqual(statuses["skala: zamówienia ≥ 100000"], "PASS")
        self.assertEqual(statuses["skala: zdarzenia WWW ≥ 1000000"], "SKIPPED")
        self.assertEqual(statuses["skala: magazyny ≥ 2"], "SKIPPED")
        self.assertEqual(verdict.result()["verdict"], "INCOMPLETE")
        verdict.expect("x", False)
        self.assertEqual(verdict.result(), {**verdict.result(), "verdict": "FAIL", "failed": ["x"]})


    def test_gb12_required_sources(self):
        from argparse import Namespace

        from etl.tests.performance import Verdict, _thresholds
        args = Namespace(min_orders=0, min_events=0, min_months=0, min_warehouses=0,
                         min_rma_cases=1, min_plan_rows=1)
        for rma, plan, expected in ((0, 0, "INCOMPLETE"), (1, 0, "INCOMPLETE"),
                                    (0, 1, "INCOMPLETE"), (1, 1, "PASS")):
            with self.subTest(rma=rma, plan=plan):
                verdict = Verdict()
                _thresholds(verdict, {"orders": 0, "web_events": 0, "history_months": None,
                                      "rma_cases": rma, "plan_rows": plan}, args, 0)
                self.assertEqual(verdict.result()["verdict"], expected)


class Gb11SampleTests(unittest.TestCase):
    """Rzeczywiste dostawy przykładowe GB-11 (PR #10, raporty/przyklad)."""

    def test_sample_control_cases(self):
        self.assertTrue(GB11_SAMPLE.is_dir(), f"Brak obowiązkowej próbki GB-11: {GB11_SAMPLE}")
        found = {}
        for directory in sorted(GB11_SAMPLE.iterdir()):
            delivery = inspect_delivery(directory)
            for item in delivery.files:
                result = validate_records(item.spec, records(item, check_file(item)),
                                          scope=item.scope, day=delivery.day)
                self.assertEqual(result.count, item.count)
                for r in result.rejected:
                    found[(item.relative.split("/")[1], r.key, r.code)] = True
        self.assertIn(("events.jsonl", "ERR-E-STATUS", "T-05"), found)
        self.assertIn(("goods_receipts.csv", "ERR-PZ-FLAG", "T-02"), found)
        self.assertIn(("goods_receipts.csv", "ERR-PZ-QTY", "T-03"), found)
        self.assertIn(("campaign_costs.csv", "2026-08-01|SOCIAL-01", "T-04"), found)


if __name__ == "__main__":
    unittest.main()
