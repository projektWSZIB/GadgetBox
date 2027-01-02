"""Syntetyczne dostawy kontraktowe GB-16 (GB-11 i GB-12) do testów importera.

To nie są dane generatorów. Wersja manifestu `GB16-fixture-*` jednoznacznie
odróżnia je od dostaw GB-11 v1.x i (jeszcze nieistniejącego) GB-12. Kształt
plików wynika wyłącznie z kontraktu GB-09 i rejestru `etl.config.contracts`.
Każdy test podaje własny `tag`, aby treść plików (i ich SHA-256) była unikalna.
"""
import csv
import hashlib
import io
import json
from pathlib import Path

from etl.config.contracts import STOCK, resolve
from etl.extract.delivery import sha256


def _csv_bytes(spec, rows, headers=None):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(headers or spec.headers),
                            lineterminator="\n", restval="",
                            extrasaction="ignore" if headers else "raise")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def _jsonl_bytes(rows):
    lines = [row if isinstance(row, str) else json.dumps(row, ensure_ascii=False) for row in rows]
    return "".join(line + "\n" for line in lines).encode("utf-8")


def encode(relative, rows, headers=None):
    """Bajty pliku i liczba rekordów według formatu kontraktu."""
    # Nazwa spoza rejestru (test negatywny) korzysta z układu pliku stanów.
    spec = (resolve(relative) or (STOCK, ""))[0]
    if isinstance(rows, (bytes, bytearray)):
        data = bytes(rows)
        count = (len(data.split(b"\n")) - (1 if data.endswith(b"\n") else 0)) if data else 0
        if spec.fmt == "csv":
            count = max(count - 1, 0)
        return data, count
    if spec.fmt == "jsonl":
        return _jsonl_bytes(rows), len(rows)
    return _csv_bytes(spec, rows, headers), len(rows)


def write_delivery(root, day, generator, files, *, version="GB16-fixture-1", seed=16,
                   manifest_patch=None, headers=None, synthetic=True):
    """Zapisuje katalog dostawy i manifest. files: ścieżka -> wiersze albo bajty."""
    directory = Path(root) / day
    directory.mkdir(parents=True, exist_ok=False)
    entries = []
    for relative, rows in files.items():
        data, count = encode(relative, rows, (headers or {}).get(relative))
        path = directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        entries.append({"path": relative, "rows": count, "sha256": sha256(data)})
    manifest = {"synthetic": synthetic, "generator": generator, "generator_version": version,
                "seed": seed, "data_day": day, "files": sorted(entries, key=lambda e: e["path"])}
    if manifest_patch:
        manifest_patch(manifest)
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return directory


def gb11_files(tag, day, warehouses=("W1", "W2", "W3")):
    """Poprawny komplet plików GB-11 dla jednego dnia (po 2–3 rekordy na plik)."""
    t = tag
    files = {
        "erp/warehouses.csv": [{"warehouse_code": w, "warehouse_name": f"Magazyn {w} Łódź {t}"}
                               for w in warehouses],
        "erp/goods_receipts.csv": [
            {"receipt_id": f"PZ-{t}-1", "warehouse_code": warehouses[0], "sku_code": f"SKU-{t}-A",
             "received_on": day, "quantity": "10", "unit_cost_pln": "34.00",
             "is_cost_complete": "true"},
            {"receipt_id": f"PZ-{t}-2", "warehouse_code": warehouses[-1], "sku_code": f"SKU-{t}-B",
             "received_on": day, "quantity": "5", "unit_cost_pln": "0.00",
             "is_cost_complete": "false"},
        ],
        "erp/shipments.csv": [
            {"shipment_id": f"P-{t}-1", "channel_code": "SHOP", "order_number": f"SKL-{t}-1",
             "warehouse_code": warehouses[0], "carrier_code": "KURIER-1",
             "delivery_method": "courier", "split_reason": ""},
            {"shipment_id": f"P-{t}-2", "channel_code": "MARKETPLACE",
             "order_number": f"MP-{t}-1", "warehouse_code": warehouses[-1],
             "carrier_code": "KURIER-2", "delivery_method": "parcel_locker",
             "split_reason": "stock_split"},
        ],
        "erp/shipment_lines.csv": [
            {"shipment_id": f"P-{t}-1", "line_no": "1", "quantity": "2"},
            {"shipment_id": f"P-{t}-2", "line_no": "1", "quantity": "1"},
        ],
        "erp/item_units.csv": [
            {"sku_code": f"SKU-{t}-A", "serial_number": f"SN-{t}-1", "shipment_id": f"P-{t}-1",
             "line_no": "1"},
        ],
        "web/sessions.jsonl": [
            {"session_id": f"S-{t}-1", "started_at": f"{day}T10:00:00+02:00", "device": "desktop",
             "utm_source": "search", "utm_medium": "cpc", "utm_campaign": f"K-{t}",
             "has_consent": True},
            {"session_id": f"S-{t}-2", "started_at": f"{day}T11:00:00+01:00", "device": "mobile",
             "utm_source": None, "utm_medium": None, "utm_campaign": None, "has_consent": False},
        ],
        "web/events.jsonl": [
            {"event_id": f"E-{t}-1", "session_id": f"S-{t}-1", "event_type": "session_start",
             "event_at": f"{day}T10:00:00+02:00", "offer_code": None, "cart_id": None,
             "order_number": None, "has_consent": True},
            {"event_id": f"E-{t}-2", "session_id": f"S-{t}-1", "event_type": "purchase",
             "event_at": f"{day}T10:05:00+02:00", "order_number": f"SKL-{t}-1",
             "has_consent": True},
            {"event_id": f"E-{t}-3", "session_id": f"S-{t}-2", "event_type": "session_start",
             "event_at": f"{day}T11:00:00+01:00", "has_consent": False},
        ],
        "web/carts.jsonl": [
            {"cart_id": f"C-{t}-1", "session_id": f"S-{t}-1", "created_at": f"{day}T10:02:00+02:00",
             "item_count": 0, "order_number": None},
            {"cart_id": f"C-{t}-2", "session_id": f"S-{t}-1", "created_at": f"{day}T10:03:00+02:00",
             "item_count": 3, "order_number": f"SKL-{t}-1"},
        ],
        "ads/campaigns.csv": [
            {"campaign_code": f"K-{t}", "platform": "google_ads", "campaign_name": "Jesień, \"wyprzedaż\"",
             "utm_source": "search", "utm_medium": "cpc"},
        ],
        "ads/campaign_costs.csv": [
            {"cost_date": day, "campaign_code": f"K-{t}", "cost_net_pln": "0.00"},
        ],
        "carrier/carriers.csv": [{"carrier_code": "KURIER-1", "carrier_name": f"Kurier {t}"}],
        "carrier/shipment_status.jsonl": [
            {"shipment_id": f"P-{t}-1", "carrier_code": "KURIER-1",
             "response_at": f"{day}T18:00:00+02:00", "shipped_at": f"{day}T12:00:00+02:00",
             "delivered_at": None, "promised_delivery_on": day, "region": "12",
             "cost_net_pln": "12.30"},
            {"shipment_id": f"P-{t}-2", "carrier_code": "KURIER-2",
             "response_at": f"{day}T19:00:00+02:00", "promised_delivery_on": day,
             "region": "32", "cost_net_pln": None},
        ],
    }
    for w in warehouses:
        files[f"erp/stock_{w}.csv"] = [
            {"snapshot_date": day, "warehouse_code": w, "sku_code": f"SKU-{t}-A",
             "qty_physical": "10", "qty_reserved": "2", "qty_available": "8", "qty_damaged": "0"},
            {"snapshot_date": day, "warehouse_code": w, "sku_code": f"SKU-{t}-B",
             "qty_physical": "0", "qty_reserved": "0", "qty_available": "0", "qty_damaged": "0"},
        ]
    return files


def gb12_files(tag, day):
    """Poprawny komplet plików RMA i planu (kontrakt GB-09 7–8)."""
    t = tag
    return {
        "rma/cases.csv": [
            {"case_number": f"RMA-{t}-1", "channel_code": "SHOP", "order_number": f"SKL-{t}-1",
             "case_type": "withdrawal", "source_type_code": "ODSTAPIENIE",
             "reported_at": f"{day}T10:00:00+02:00", "contact_name": "Zażółć Gęślą",
             "contact_email": "", "contact_phone": "", "description": "Opis, z przecinkiem"},
            {"case_number": f"RMA-{t}-1", "channel_code": "MARKETPLACE",
             "order_number": f"MP-{t}-1", "case_type": "complaint", "source_type_code": "REKL",
             "reported_at": f"{day}T11:00:00+02:00"},
        ],
        "rma/case_lines.csv": [
            {"channel_code": "SHOP", "case_number": f"RMA-{t}-1", "line_no": "1",
             "order_line_no": "2", "quantity": "1", "reported_reason_code": "ZMIANA-ZDANIA",
             "resolution_code": "refund", "fulfilment_method": "bank_transfer",
             "reported_on": day, "decided_on": day, "correction_net_pln": ""},
            {"channel_code": "MARKETPLACE", "case_number": f"RMA-{t}-1", "line_no": "1",
             "order_line_no": "1", "quantity": "1", "fulfilment_method": "none",
             "reported_on": day},
        ],
        "rma/case_status_history.csv": [
            {"channel_code": "SHOP", "case_number": f"RMA-{t}-1", "status_code": "reported",
             "changed_at": f"{day}T10:00:00+02:00"},
            {"channel_code": "SHOP", "case_number": f"RMA-{t}-1", "status_code": "decided",
             "changed_at": f"{day}T15:00:00+02:00"},
        ],
        "rma/reason_codes.csv": [
            {"source_system": "shop", "source_code": "ZMIANA-ZDANIA", "reason_code": f"R-{t}",
             "reason_name": "Zmiana zdania", "is_quality": "false"},
        ],
        "plan/sales_plan.csv": [
            {"plan_month": "2026-10-01", "channel_code": "SHOP", "plan_version": f"budzet-{t}",
             "net_plan_pln": "150000.00"},
            {"plan_month": "2026-10-01", "channel_code": "", "plan_version": f"budzet-{t}",
             "net_plan_pln": "200000.00"},
        ],
    }


def big_files(tag, day, events, stock_rows, warehouses):
    """Duże pliki do testu wydajności: events.jsonl i stock_<W>.csv."""
    files = {
        "web/events.jsonl": (
            {"event_id": f"E-{tag}-{i}", "session_id": f"S-{tag}-{i // 5}",
             "event_type": ("session_start", "product_view", "add_to_cart", "checkout",
                            "purchase")[i % 5],
             "event_at": f"{day}T{(i // 3600) % 24:02d}:{(i // 60) % 60:02d}:{i % 60:02d}+01:00",
             "offer_code": f"OF-{i % 997}" if i % 5 in (1, 2) else None,
             "cart_id": f"C-{tag}-{i // 5}" if i % 5 in (2, 3) else None,
             "order_number": f"SKL-{tag}-{i // 5}" if i % 5 == 4 else None,
             "has_consent": i % 7 != 0}
            for i in range(events)),
    }
    for w in warehouses:
        files[f"erp/stock_{w}.csv"] = _stock_rows(day, w, stock_rows)
    return files


def _stock_rows(day, warehouse, count):
    # Osobna funkcja wiąże kod magazynu od razu (generator w pętli widziałby ostatni kod).
    return ({"snapshot_date": day, "warehouse_code": warehouse, "sku_code": f"SKU-{i:07d}",
             "qty_physical": str(i % 50), "qty_reserved": "0", "qty_available": str(i % 50),
             "qty_damaged": "0"} for i in range(count))


def write_big_delivery(root, day, tag, events, stock_rows, warehouses):
    """Zapis strumieniowy bez trzymania całych plików w pamięci."""
    directory = Path(root) / day
    directory.mkdir(parents=True, exist_ok=False)
    entries = []
    for relative, rows in big_files(tag, day, events, stock_rows, warehouses).items():
        spec = STOCK if relative.startswith("erp/stock_") else resolve(relative)[0]
        path = directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        count = 0
        digest = hashlib.sha256()
        with path.open("wb") as stream:
            if spec.fmt == "csv":
                head = (",".join(spec.headers) + "\n").encode("utf-8")
                stream.write(head)
                digest.update(head)
            for row in rows:
                if spec.fmt == "csv":
                    line = ",".join(row[h] for h in spec.headers) + "\n"
                else:
                    line = json.dumps(row, ensure_ascii=False) + "\n"
                data = line.encode("utf-8")
                stream.write(data)
                digest.update(data)
                count += 1
        entries.append({"path": relative, "rows": count, "sha256": digest.hexdigest()})
    manifest = {"synthetic": True, "generator": "GB-11", "generator_version": "GB16-perf-1",
                "seed": 16, "data_day": day, "files": sorted(entries, key=lambda e: e["path"])}
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return directory, {e["path"]: e["rows"] for e in entries}
