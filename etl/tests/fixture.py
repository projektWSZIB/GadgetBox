"""Oddzielna, oznaczona syntetyczna próbka odbiorowa GB-14/15."""
import argparse
import csv
import json
from pathlib import Path

from etl.config.contracts import CONTRACTS
from etl.extract.delivery import sha256

DAY = "2026-10-15"
ORDER_A = "GB14-TEST-001"
ORDER_B = "GB14-TEST-002"
VERSION = "GB14-fixture-1"
STAMP = DAY + "T10:00:00+02:00"
PAID = DAY + "T10:10:00+02:00"
SHIPPED = DAY + "T12:00:00+02:00"
DELIVERED = DAY + "T18:00:00+02:00"


def make_fixture(root, gb10):
    """Kody ofert z GB-10; testowe zamówienia/kwoty są nową próbką, nie podmianą GB-10."""
    directory = Path(root) / DAY
    directory.mkdir(parents=True, exist_ok=False)
    sample_offers = Path(gb10) / "dostawy/2026-10-31/shop/offers.csv"
    with sample_offers.open(encoding="utf-8", newline="") as stream:
        offers = [r for r in csv.DictReader(stream) if not r["offer_code"].startswith("ERR")]
    chosen = offers[:3]
    if len(chosen) != 3:
        raise ValueError("Brakuje trzech ofert w próbce GB-10.")
    files = []

    def write(relative, data):
        data = list(data)
        path = directory / relative
        path.parent.mkdir(exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=CONTRACTS[relative].headers, lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
        files.append({"path": relative, "rows": len(data), "sha256": sha256(path.read_bytes())})

    order_rows = [
        {"order_number": order, "order_type": "sale", "ordered_at": STAMP,
         "basket_discount_pln": "0.00", "shipping_fee_pln": "0.00",
         "order_net_pln": amount, "guest_email": f"test-{index}@example.test",
         "updated_at": DELIVERED}
        for index, (order, amount) in enumerate(((ORDER_A, "100.00"), (ORDER_B, "80.00")), 1)
    ]
    write("shop/orders.csv", order_rows)
    line_rows = [
        {"order_number": order, "line_no": str(line), "offer_code": offer["offer_code"],
         "quantity": qty, "unit_price_net_pln": price, "product_discount_pln": discount,
         "updated_at": STAMP}
        for order, line, offer, qty, price, discount in (
            (ORDER_A, 1, chosen[0], "1", "50.00", "10.00"),
            (ORDER_A, 2, chosen[1], "1", "60.00", "0.00"),
            (ORDER_B, 1, chosen[2], "1", "90.00", "10.00"),
            (ORDER_A, 3, chosen[2], "blad", "1.00", "0.00"),
        )
    ]
    write("shop/order_lines.csv", line_rows)
    write("shop/payments.csv", [
        {"payment_id": f"GB14-PAY-{i}", "order_number": order, "confirmed_at": PAID,
         "amount_gross_pln": gross}
        for i, (order, gross) in enumerate(((ORDER_A, "123.00"), (ORDER_B, "98.40")), 1)
    ])
    write("shop/order_status_history.csv", [
        {"order_number": order, "status_code": status, "changed_at": timestamp}
        for order in (ORDER_A, ORDER_B)
        for status, timestamp in (("placed", STAMP), ("paid", PAID),
                                  ("shipped", SHIPPED), ("delivered", DELIVERED))
    ])
    write("shop/offers.csv", chosen)
    write("shop/control_cases.csv", [
        {"source_system": "shop", "file": "order_lines.csv", "record_key": ORDER_A + "|3",
         "expected_code": "T-02", "description": "Celowo niepoprawny typ quantity."}
    ])
    manifest = {"synthetic": True, "generator": "GB-10", "generator_version": VERSION,
                "seed": 20261201, "data_day": DAY,
                "files": sorted(files, key=lambda x: x["path"])}
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return directory


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--gb10", type=Path, default=Path("GB-10_generator/dane_sample"))
    a = p.parse_args()
    print(make_fixture(a.out, a.gb10))
