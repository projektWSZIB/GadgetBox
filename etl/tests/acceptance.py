"""Rzeczywisty test integracyjny GB-14/15 na nowej, pustej strefie staging.

Nie usuwa baz ani danych; wymaga wcześniej przygotowanej bazy i roli gb_loader.
"""
import argparse
import csv
import json
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from etl.extract.delivery import inspect_delivery
from etl.staging.importer import connect, import_delivery
from etl.tests.fixture import make_fixture, DAY, ORDER_A, ORDER_B


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print("OK:", message)


def scalar(conn, sql, args=()):
    return conn.execute(sql, args).fetchone()[0]


def run(root, report_path):
    import psycopg

    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gb14_", dir=root) as temp:
        fixture = make_fixture(Path(temp), Path("GB-10_generator/dane_sample"))
        manifest = inspect_delivery(fixture)
        with connect() as conn:
            dbname = scalar(conn, "SELECT current_database()")
            check(dbname.startswith("gadgetbox_gb14_"), "Osobna baza testowa GB-14")
            check(scalar(conn, "SELECT count(*) FROM staging.load_run") == 0,
                  "Pusta strefa docelowa (brak przebiegów)")
            check(scalar(conn, "SELECT count(*) FROM staging.shop_orders") == 0
                  and scalar(conn, "SELECT count(*) FROM staging.shop_order_lines") == 0,
                  "Puste tabele zamówień i pozycji")
            check(not scalar(conn, "SELECT has_schema_privilege(current_user,'core','USAGE')")
                  and not scalar(conn, "SELECT has_schema_privilege(current_user,'mart','USAGE')"),
                  "gb_loader bez dostępu core/mart")
            check(not scalar(conn, "SELECT has_schema_privilege('gb_reader','staging','USAGE')"),
                  "gb_reader bez dostępu staging")

            # Awaria po zapisaniu części plików: cała dostawa wycofana.
            failed = import_delivery(conn, fixture, _fail_after_files=2)
            check(failed["status"] == "failed", "Kontrolowana awaria importu")
            check(scalar(conn, "SELECT count(*) FROM staging.delivery") == 0
                  and scalar(conn, "SELECT count(*) FROM staging.load_file") == 0
                  and scalar(conn, "SELECT count(*) FROM staging.shop_orders") == 0
                  and scalar(conn, "SELECT count(*) FROM staging.shop_order_lines") == 0
                  and scalar(conn, "SELECT count(*) FROM staging.control_case") == 0,
                  "Rollback manifestu, plików i danych")
            check(scalar(conn, "SELECT count(*) FROM staging.load_run WHERE status='failed'") == 1,
                  "Zachowano failed po rollback")

            result = import_delivery(conn, fixture)
            check(result["status"] == "succeeded", "Ponowienie po awarii zakończone sukcesem")
            run_id = result["run_ids"]["shop"]
            rows = conn.execute(
                """SELECT table_name, rows_read, rows_accepted, rows_rejected
                FROM staging.load_count WHERE run_id=%s AND step='import'""",
                (run_id,)).fetchall()
            counts = {table: tuple(figures) for table, *figures in rows}
            check(counts["shop_orders"] == (2, 2, 0), "Zamówienia: 2 = 2 + 0")
            check(counts["shop_order_lines"] == (4, 3, 1), "Pozycje: 4 = 3 + 1")
            check(all(a == b + c for a, b, c in counts.values()), "Wszystkie liczności są zgodne")
            rejected = conn.execute(
                """SELECT record_key, reason_code, reason_text
                FROM staging.reject_log WHERE run_id=%s AND table_name='shop_order_lines'""",
                (run_id,)).fetchall()
            check(len(rejected) == 1 and rejected[0][:2] == (ORDER_A + "|3", "T-02"),
                  "Odrzucona pozycja ma klucz, run_id i powód T-02")
            check(scalar(conn, "SELECT count(*) FROM staging.shop_order_lines WHERE run_id=%s",
                         (run_id,)) == 3, "W staging są 3 poprawne pozycje")
            check(scalar(conn, "SELECT count(*) FROM staging.control_case WHERE run_id=%s",
                         (run_id,)) == 1, "Wczytano przypadek kontrolny")
            # Uzgodnienie dokładnych kluczy i kwot z niezależnym odczytem źródła.
            with (fixture / "shop/orders.csv").open(newline="", encoding="utf-8") as f:
                expected_orders = sorted((r["order_number"], r["order_net_pln"]) for r in csv.DictReader(f))
            with (fixture / "shop/order_lines.csv").open(newline="", encoding="utf-8") as f:
                expected_lines = sorted(
                    (r["order_number"], r["line_no"], r["quantity"],
                     r["unit_price_net_pln"], r["product_discount_pln"])
                    for r in csv.DictReader(f) if r["quantity"].isdigit()
                )
            actual_orders = conn.execute(
                """SELECT order_number, order_net_pln FROM staging.shop_orders
                WHERE run_id=%s ORDER BY order_number""", (run_id,)).fetchall()
            actual_lines = conn.execute(
                """SELECT order_number, line_no, quantity, unit_price_net_pln, product_discount_pln
                FROM staging.shop_order_lines WHERE run_id=%s ORDER BY order_number,line_no""",
                (run_id,)).fetchall()
            check(actual_orders == expected_orders and actual_lines == expected_lines,
                  "Identyczne klucze i wartości źródło/staging")
            previous = import_delivery(conn, fixture)
            check(previous["status"] == "skipped_manifest"
                  and scalar(conn, "SELECT count(*) FROM staging.shop_order_lines") == 3,
                  "Ten sam manifest jest no-op")
            # Krytyczne przypadki techniczne z rzeczywistego generatora.
            negative = Path("GB-10_generator/dane_sample/testy_negatywne")
            failures = []
            for code in ("T-01", "T-06", "T-07"):
                case = next(negative.glob(code + "_*"))
                day = next((case / "dostawy").iterdir())
                rejected_delivery = import_delivery(conn, day)
                check(rejected_delivery["status"] == "failed"
                      and rejected_delivery["error"]["code"] == code,
                      "Odrzucenie dostawy " + code)
                check(scalar(conn, "SELECT count(*) FROM staging.delivery") == 1,
                      "Brak częściowego zapisu " + code)
                failures.append(rejected_delivery)

        # Prototyp GB-15 uruchamia rolą transform, bez dostępu do danych klienta w wyniku.
        with psycopg.connect(options="-c role=gb_transform", autocommit=True) as conn:
            check(scalar(conn, "SELECT current_user") == "gb_transform", "Rola demonstracji gb_transform")
            query = Path(__file__).with_name("demo_gb15.sql").read_text(encoding="utf-8").replace(
                ":run_id", str(int(run_id)))
            number, amount = conn.execute(query).fetchone()
            expected_amount = sum(Decimal(value) for _, value in expected_orders)
            check(number == 2 and amount == expected_amount == Decimal("180.00"),
                  "Demo GB-15: 2 zamówienia, 180,00 PLN")

        # Zachowujemy dokładne źródło do przekazania (bez danych niesyntetycznych).
        import shutil
        handoff = root / "gb15" / DAY
        handoff.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(fixture, handoff)
        report = {"result": "PASS", "database": dbname, "run_id": run_id,
                  "day": DAY, "source_orders": expected_orders, "source_lines": expected_lines,
                  "counts": counts, "rejects": rejected,
                  "gb15": {"orders": number, "net_pln": str(amount), "orders_ids": [ORDER_A, ORDER_B]},
                  "fixture_manifest_hash": manifest.digest, "rollback": failed,
                  "repeat": previous, "negative_cases": failures, "import": result}
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("PASS. run_id:", run_id, "Raport:", report_path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("data/gb14_acceptance"))
    args = parser.parse_args()
    try:
        # Osobny nowy katalog; nie nadpisuj dowodu poprzedniego testu.
        if (args.out / "gb15").exists() or (args.out / "acceptance.json").exists():
            raise ValueError("Użyj nowego --out.")
        run(args.out, args.out / "acceptance.json")
    except (AssertionError, ValueError) as exc:
        print("FAIL:", str(exc))
        sys.exit(1)
    except Exception as exc:
        print("FAIL:", type(exc).__name__, getattr(exc, "sqlstate", "") or "")
        sys.exit(1)
