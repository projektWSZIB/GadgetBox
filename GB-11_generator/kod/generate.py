"""GB-11. Generacja dziennych dostaw. Wyniki powstają w nowym katalogu."""
import argparse
import csv
import json
import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common import (CAMPS, CARRIERS, CODES, SCHEMA, VERSION, WH, ZONE,
                    Input, dates, money, require, save, sha)


def fields(path):
    name = Path(path).stem
    return SCHEMA["stock" if name.startswith("stock_") else name].split(",")


def write_file(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    names = fields(path)
    with path.open("w", encoding="utf-8", newline="") as f:
        if path.suffix == ".csv":
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(names)
            writer.writerows(rows)
        else:
            for row in rows:
                obj = dict(zip(names, row, strict=True))
                f.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")


def web(day, src, active, files, rng, minimum):
    visits = files["web/sessions.jsonl"]
    events = files["web/events.jsonl"]
    carts = files["web/carts.jsonl"]
    offers = [src.offers[s] for s in active if s in src.offers]
    require(len(offers) >= 3, "Za mało aktywnych ofert " + day)
    base = datetime.fromisoformat(day + "T00:00:00").replace(tzinfo=ZONE)

    def visit(order=None, items=None, consent=True, organic=False):
        sid = f"S-{day}-{len(visits)+1}"
        number = order["order_number"] if order else None
        codes = [it[2] for it in items] if order else rng.sample(offers, rng.randint(1, 3))
        steps = [("session_start", None)]
        if consent:
            steps += [("product_view", code) for code in codes]
            if order or rng.random() < 0.62:
                steps += [("add_to_cart", code) for code in (codes if order else codes[:1])]
                if order or rng.random() < 0.65:
                    steps.append(("checkout", None))
            if order:
                steps.append(("purchase", None))
        source = medium = campaign = None
        if consent:
            if organic or rng.random() < 0.3:
                source, medium = "search", "organic"
            elif rng.random() < 0.85:
                campaign, _, _, source, medium = rng.choice(CAMPS)
        if order:
            end = datetime.fromisoformat(order["ordered_at"])
        else:
            end = base.replace(hour=rng.randrange(6, 24), minute=rng.randrange(60))
        utc = end.astimezone(timezone.utc)
        times = [max(base.astimezone(timezone.utc), utc - timedelta(seconds=30*i))
                 .astimezone(ZONE).isoformat() for i in reversed(range(len(steps)))]
        visits.append((sid, times[0], rng.choice(["desktop", "mobile", "mobile", "tablet", "unknown"]),
                       source, medium, campaign, consent))
        cart = None
        for i, ((kind, offer), stamp) in enumerate(zip(steps, times)):
            if kind == "add_to_cart" and not cart:
                cart = "C-" + sid
                carts.append((cart, sid, stamp, sum(t[3] for t in items) if order else 1, number))
            events.append((f"E-{sid}-{i}", sid, kind, stamp, offer,
                           cart if kind in ("checkout", "add_to_cart") else None,
                           number if kind == "purchase" else None, consent))

    visit(consent=False)
    for i, (order, items) in enumerate(src.purchases[day]):
        visit(order, items, organic=i == 0)
    while len(events) < minimum:
        visit(consent=rng.random() >= 0.1)
    if day == src.start:
        ref = next((v for v in visits if v[-1]), None)
        if ref is None:
            visit()
            ref = visits[-1]
        events.append(("ERR-E-STATUS", ref[0], "invalid_status", ref[1], None, None, None, True))


def logistics(day, src, files, replies, rng):
    used = Counter()
    for i, (order, items) in enumerate(src.dispatch[day], 1):
        pid = f"P-{day}-{i}"
        wh, carrier = order["dispatch_warehouse"], rng.choice(CARRIERS)
        files["erp/shipments.csv"].append((pid, order["channel_code"], order["order_number"],
                                           wh, carrier, order["delivery_method"], ""))
        for line, sku, _, qty in items:
            files["erp/shipment_lines.csv"].append((pid, line, qty))
            for part, mult in src.bundles.get(sku, [(sku, 1)]):
                used[wh, part] += qty * mult
            if sku in src.serial:
                for unit in range(1, qty + 1):
                    files["erp/item_units.csv"].append((sku, f"SN-{pid}-{line}-{unit}", pid, line))
        sent, done = order["shipped_at"], order["delivered_at"] or None
        for stamp in dict.fromkeys([sent, done] if done else [sent]):
            final = stamp == done
            replies[stamp[:10]].append((pid, carrier, stamp, sent, done if final else None,
                                        order["promised_delivery_on"], order["region_teryt"],
                                        money(rng.randint(650, 2200)) if final else None))
    files["carrier/shipment_status.jsonl"] = replies.pop(day, [])
    return used


class Stock:
    def __init__(self, src, seed):
        self.src, self.qty, self.prices = src, Counter(), {}
        self.opening = Counter()
        route = random.Random(seed + 11)
        for day in sorted(src.dispatch):
            for order, items in src.dispatch[day]:
                wh = order["dispatch_warehouse"] = route.choice(WH)
                for _, sku, _, n in items:
                    for part, mult in src.bundles.get(sku, [(sku, 1)]):
                        if part in src.missing:
                            self.opening[wh, part] += n * mult
        self.changes = defaultdict(dict)
        for sku, versions in src.costs.items():
            for day, cost in sorted(versions.items()):
                self.changes[max(src.start, day)][sku] = cost
        first = src.catalog(src.start)
        self.zero = next(s for s in first if s in src.costs and s != "SKU-A")
        self.absent = next(s for s in first if s in src.missing or s in src.bundles)

    def snapshot(self, day, active, files, used, rng):
        receipts = files["erp/goods_receipts.csv"]
        for sku in active:
            target = self.changes[day].get(sku)
            previous = sum(self.qty[w, sku] for w in WH)
            if target is not None:
                # q_in = q_old daje średnią (koszt stary + koszt nowej dostawy) / 2.
                amount = previous or (10 if sku == "SKU-A" else rng.randint(18, 60))
                price = 2 * target - self.prices.get(sku, target)
                require(price > 0, "Nieosiągalny koszt " + sku)
                self.prices[sku] = target
                w = WH[0]
                self.qty[w, sku] += amount
                rid = "PZ-1015-A" if sku == "SKU-A" and day == "2026-10-15" else f"PZ-{day}-{len(receipts)+1}"
                receipts.append((rid, w, sku, day, amount, money(price), "true"))
                if not previous and sku != "SKU-A":
                    # Rozdział otwarcia pomiędzy magazyny.
                    share = amount // len(WH)
                    for other in WH[1:]:
                        self.qty[w, sku] -= share
                        self.qty[other, sku] += share
            elif sku in self.src.missing and not previous:
                for w in WH:
                    self.qty[w, sku] = self.opening[w, sku] + 5
            if sku in self.src.bundles:
                continue
            for w in WH:
                n = used[w, sku]
                if n and self.qty[w, sku] < n and sku in self.prices:
                    q = n + 15
                    self.qty[w, sku] += q
                    receipts.append((f"PZ-{day}-{len(receipts)+1}", w, sku, day, q,
                                     money(self.prices[sku]), "true"))
                self.qty[w, sku] -= n
                require(self.qty[w, sku] >= 0, "Niedobór: " + sku)
        for wh in WH:
            rows = files[f"erp/stock_{wh}.csv"]
            for sku in active:
                if day == self.src.start and wh == WH[0] and sku == self.absent:
                    continue
                if sku in self.src.bundles:
                    q = min(self.qty[wh, p] // n for p,n in self.src.bundles[sku])
                else:
                    q = self.qty[wh, sku]
                if day == self.src.start and wh == WH[0] and sku == self.zero:
                    self.qty[WH[1], sku] += q
                    q = 0
                    self.qty[wh, sku] = 0
                reserved = rng.randint(0, min(4, q))
                damaged = int(q > reserved and rng.random() < .02)
                rows.append((day, wh, sku, q, reserved, q-reserved-damaged, damaged))


def controls(day, stock, files):
    wh = WH[0]
    costs = files["ads/campaign_costs.csv"]
    costs.append((day, CAMPS[1][0], "999.99"))
    receipts = files["erp/goods_receipts.csv"]
    receipts.append(("ERR-PZ-FLAG", wh, receipts[0][2], day, 1, "10.00", "invalid"))
    cases = [
        ("erp", f"stock_{wh}.csv", f"{day}|{wh}|{stock.absent}", "B-05", "Brak aktywnego SKU, nie zero"),
        ("ads", "campaign_costs.csv", f"{day}|{CAMPS[1][0]}", "T-04", "Konflikt kwoty, odrzucić oba rekordy"),
        ("web", "events.jsonl", "ERR-E-STATUS", "T-05", "Niepoprawny typ zdarzenia invalid_status"),
        ("erp", "goods_receipts.csv", "ERR-PZ-FLAG", "T-02", "Niepoprawny status kompletności kosztu")
    ]
    for row in cases:
        files[row[0] + "/control_cases.csv"].append(row)
    return cases


def generate(src, out, seed, minimum):
    require(not out.exists(), "Katalog istnieje, wybierz nowy --out")
    rng = random.Random(seed)
    stock = Stock(src, seed)
    replies = defaultdict(list)
    cases = []
    for day in dates(src.start, src.tail):
        files = defaultdict(list)
        if day == src.start:
            for group, key in (("erp","warehouses"), ("ads","campaigns"), ("carrier","carriers")):
                files[f"{group}/{key}.csv"] = CODES[key]
        used = logistics(day, src, files, replies, rng)
        if day <= src.end:
            active = src.catalog(day)
            web(day, src, active, files, rng, (minimum + len(src.days)-1) // len(src.days))
            files["ads/campaign_costs.csv"] = [(day, c[0], "0.00" if day == src.start and not j
                                              else money(rng.randint(1500, 25000))) for j,c in enumerate(CAMPS)]
            stock.snapshot(day, active, files, used, rng)
            if day == src.start:
                cases = controls(day, stock, files)
        folder = out / "dostawy" / day
        manifest = []
        for name, rows in sorted(files.items()):
            if not rows and day > src.end:
                continue
            path = folder / name
            write_file(path, rows)
            manifest.append(dict(path=name, rows=len(rows), sha256=sha(path)))
        if manifest:
            save(folder / "manifest.json", dict(synthetic=True, generator="GB-11", generator_version=VERSION,
                 seed=seed, data_day=day, files=manifest))
    write_file(out / "control_cases.csv", cases)
    save(out / "parametry.json", dict(seed=seed, minimum=minimum, version=VERSION,
         start=src.start, end=src.end, input_hashes=src.fingerprints, gb10=src.version,
         zero=[src.start, WH[0], stock.zero], absent=[src.start, WH[0], stock.absent]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--gb10", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20261201)
    parser.add_argument("--events", type=int, default=1_000_000)
    args = parser.parse_args()
    require(args.events >= 1, "Dodatni próg zdarzeń")
    source = Input(args.gb10)
    generate(source, args.out, args.seed, args.events)
    print("Zapisano:", args.out, "Uruchom verify.py.")
