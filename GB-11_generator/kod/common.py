"""Źródła i kontrakty GB-09 / GB-10. Tylko standardowa biblioteka Pythona i tzdata."""
import csv
import hashlib
import json
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Europe/Warsaw")
VERSION = "1.0.0"
CONFIG = Path(__file__).with_name("slowniki.json")
CODES = json.loads(CONFIG.read_text(encoding="utf-8"))
WH = [r[0] for r in CODES["warehouses"]]
CARRIERS = [r[0] for r in CODES["carriers"]]
CAMPS = CODES["campaigns"]
SCHEMA = {
    "warehouses": "warehouse_code,warehouse_name",
    "stock": "snapshot_date,warehouse_code,sku_code,qty_physical,qty_reserved,qty_available,qty_damaged",
    "goods_receipts": "receipt_id,warehouse_code,sku_code,received_on,quantity,unit_cost_pln,is_cost_complete",
    "shipments": "shipment_id,channel_code,order_number,warehouse_code,carrier_code,delivery_method,split_reason",
    "shipment_lines": "shipment_id,line_no,quantity",
    "item_units": "sku_code,serial_number,shipment_id,line_no",
    "carriers": "carrier_code,carrier_name",
    "campaigns": "campaign_code,platform,campaign_name,utm_source,utm_medium",
    "campaign_costs": "cost_date,campaign_code,cost_net_pln",
    "control_cases": "source_system,file,record_key,expected_code,description",
    "sessions": "session_id,started_at,device,utm_source,utm_medium,utm_campaign,has_consent",
    "events": "event_id,session_id,event_type,event_at,offer_code,cart_id,order_number,has_consent",
    "carts": "cart_id,session_id,created_at,item_count,order_number",
    "shipment_status": "shipment_id,carrier_code,response_at,shipped_at,delivered_at,promised_delivery_on,region,cost_net_pln"
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def money(n):
    return f"{n // 100}.{n % 100:02d}"


def dates(start, end):
    d = date.fromisoformat(start)
    while d.isoformat() <= end:
        yield d.isoformat()
        d += timedelta(days=1)


class Input:
    def __init__(self, root):
        model = root / "model_wewnetrzny"
        info = json.loads((model / "manifest.json").read_bytes())
        par = info["parameters"]
        self.start, self.end = par["start"], par["end"]
        self.days = list(dates(self.start, self.end))
        self.version = info["generator_version"]
        self.preset = par["preset"]
        self.fingerprints = {"slowniki.json": sha(CONFIG)}
        self.skus, self.offers, self.serial = {}, {}, set()
        products = {p["product_id"]: p for p in read(model / "products.csv")}
        for s in read(model / "skus.csv"):
            p = products[s["product_id"]]
            self.skus[s["sku_code"]] = (p["launch_date"], p["discontinued_date"] or "9999-12-31")
        self.bundles = defaultdict(list)
        categories, product_map, aliases, orders, lines = {}, {}, {}, {}, {}
        for folder in sorted((root / "dostawy").iterdir()):
            if not folder.is_dir():
                continue
            manifest = folder / "manifest.json"
            m = json.loads(manifest.read_bytes())
            require(m["synthetic"] is True and m["generator"] == "GB-10", "Nieznane źródło GB-10")
            self.fingerprints[str(manifest.relative_to(root).as_posix())] = sha(manifest)
            hashes = {e["path"]:e["sha256"] for e in m["files"]}

            def source(name):
                require(sha(folder / name) == hashes[name], "GB-10 SHA-256: " + name)
                yield from read(folder / name)

            for r in source("erp/products.csv"):
                categories[r["product_code"]] = r["category_code"]
            for r in source("erp/skus.csv"):
                sku = r["sku_code"]
                if sku.startswith("ERR-"):
                    continue
                product_map[sku] = r["product_code"]
                if sku not in self.skus:  # demonstracyjne A, B i C
                    self.skus[sku] = (r["updated_at"][:10], r["withdrawn_on"] or "9999-12-31")
            for r in source("erp/bundle_components.csv"):
                if not any(r[k].startswith("ERR-") for k in ("bundle_sku_code", "component_sku_code")):
                    self.bundles[r["bundle_sku_code"]].append((r["component_sku_code"], int(r["quantity"])))
            for channel in ("shop", "marketplace"):
                for r in source(channel + "/offers.csv"):
                    aliases[channel, r["offer_code"]] = r["sku_code"]
                for r in source(channel + "/orders.csv"):
                    orders[channel, r["order_number"]] = (r["order_type"], r["ordered_at"])
                for r in source(channel + "/order_lines.csv"):
                    lines[channel, r["order_number"], r["line_no"]] = (r["offer_code"], r["quantity"])
        require(set(self.skus) == set(product_map), "Niezgodne klucze SKU modelu i eksportu")
        self.serial = {s for s,p in product_map.items() if categories[p] in CODES["serial_categories"]}
        for (ch, code), sku in aliases.items():
            if ch == "shop" and sku in self.skus and not code.startswith("ERR-"):
                self.offers[sku] = code
        pk = root / "przekazanie"
        cost_file = pk / "GB-11_koszty_sku.csv"
        handoff = pk / "GB-11_zamowienia_do_paczek.csv"
        for f in (cost_file, handoff, model / "manifest.json", model / "products.csv", model / "skus.csv"):
            self.fingerprints[f.relative_to(root).as_posix()] = sha(f)
        self.costs, self.missing = defaultdict(dict), set()
        for r in read(cost_file):
            sku = r["sku_code"]
            require(sku in self.skus, sku)
            if r["has_receipts"] == "false":
                self.missing.add(sku)
            else:
                day = r["valid_from"]
                require(day not in self.costs[sku], f"Powtórzony koszt {day} {sku}")
                self.costs[sku][day] = int(Decimal(r["unit_cost_net_pln"]) * 100)
        require(not self.missing.intersection(self.costs), "Sprzeczna flaga kosztu")
        require(set(self.skus) == set(self.costs) | set(self.bundles) | self.missing, "Brak wzorca kosztów")
        self.purchases, self.dispatch = defaultdict(list), defaultdict(list)
        grouped = {}
        for row in read(handoff):
            channel = row["channel_code"].lower()
            key = channel, row["order_number"]
            k = (*key, row["line_no"])
            require(orders.get(key) == (row["order_type"], row["ordered_at"]), str(key))
            require(lines.pop(k, None) == (row["offer_code"], row["quantity"]), str(k))
            sku = row["sku_code"]
            require(sku in self.skus and aliases[channel, row["offer_code"]] == sku, sku)
            if key not in grouped:
                grouped[key] = (row, [])
            grouped[key][1].append((int(row["line_no"]), sku, row["offer_code"], int(row["quantity"])))
        for (ch, number), (row, items) in grouped.items():
            if ch == "shop" and row["order_type"] == "sale" and row["paid_at"]:
                self.purchases[row["ordered_at"][:10]].append((row, items))
            if row["shipped_at"]:
                self.dispatch[row["shipped_at"][:10]].append((row, items))
        require(set(self.purchases) <= set(self.days), "Zakupy poza historią")
        self.tail = max([self.end, *self.dispatch, *(o["delivered_at"][:10] for v in self.dispatch.values() for o,_ in v)])
        self.active = sorted(self.skus)

    def catalog(self, day):
        return [s for s in self.active if self.skus[s][0] <= day < self.skus[s][1]]
