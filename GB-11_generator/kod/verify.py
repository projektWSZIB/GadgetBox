"""Ponowny odczyt plików zapisanych na dysku, uzgodnienie z GB-10."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from common import CAMPS, CARRIERS, CODES, SCHEMA, VERSION, WH, Input, read, require, save, sha


def read_day(folder, totals, seed):
    m = json.loads((folder / "manifest.json").read_bytes())
    require(m["synthetic"] is True and m["data_day"] == folder.name and m["generator"] == "GB-11"
            and m["seed"] == seed and m["generator_version"] == VERSION, str(folder))
    files = {f.relative_to(folder).as_posix() for f in folder.glob("*/*") if f.is_file()}
    require(len(m["files"]) == len(files) and files == {f["path"] for f in m["files"]}, "Pliki manifestu")
    data = {}
    for f in m["files"]:
        path = folder / f["path"]
        require(sha(path) == f["sha256"], "SHA-256 " + str(path))
        fields = SCHEMA["stock" if path.stem.startswith("stock_") else path.stem].split(",")
        with path.open(encoding="utf-8", newline="") as stream:
            if path.suffix == ".csv":
                reader = csv.reader(stream)
                require(next(reader) == fields, "Nagłówek " + str(path))
                rows = list(reader)
                require(all(len(r) == len(fields) for r in rows), str(path))
            else:
                rows = [json.loads(line) for line in stream]
                require(all(set(r) == set(fields) for r in rows), str(path))
        require(len(rows) == f["rows"], "Liczność " + str(path))
        data[f["path"]] = rows
        totals[f["path"]] += len(rows)
    return data


def check_web(d, day, src, stats, example):
    sessions = {s["session_id"]:s for s in d["web/sessions.jsonl"]}
    carts = {c["cart_id"]:c for c in d["web/carts.jsonl"]}
    require(len(sessions) == len(d["web/sessions.jsonl"]) and len(carts) == len(d["web/carts.jsonl"]), "Duplikat")
    expected = {o["order_number"]:(o, items) for o,items in src.purchases[day]}
    grouped = defaultdict(list)
    ids = set()
    for e in d["web/events.jsonl"]:
        if e["event_id"] == "ERR-E-STATUS":
            require(day == src.start and e["event_type"] == "invalid_status", "T-05")
            stats["T-05"] += 1
            continue
        sid = e["session_id"]
        require(sid in sessions and e["event_id"].startswith(f"E-{sid}-") and e["event_id"] not in ids, sid)
        ids.add(e["event_id"])
        grouped[sid].append(e)
    require(grouped.keys() == sessions.keys(), day)
    campaigns = {c[0]:c[3:] for c in CAMPS}
    for sid, events in grouped.items():
        s = sessions[sid]
        require(sid.startswith("S-" + day + "-") and s["device"] in ("desktop","mobile","tablet","unknown"), sid)
        times = [datetime.fromisoformat(e["event_at"]) for e in events]
        require(events[0]["event_at"] == s["started_at"] and times == sorted(times)
                and all(t.tzinfo and t.date().isoformat() == day for t in times), sid)
        kinds = [e["event_type"] for e in events]
        require(kinds[0] == "session_start" and all(e["has_consent"] is s["has_consent"] for e in events), sid)
        if s["has_consent"] is False:
            require(len(events) == 1 and all(s[k] is None for k in ("utm_source","utm_medium","utm_campaign")), sid)
            stats["no_consent"] += 1
            continue
        require(s["has_consent"] is True, sid)
        if s["utm_campaign"]:
            require(campaigns[s["utm_campaign"]] == [s["utm_source"], s["utm_medium"]], sid)
        seen = [e["offer_code"] for e in events if e["event_type"] == "product_view"]
        added = [e["offer_code"] for e in events if e["event_type"] == "add_to_cart"]
        require(seen and set(added) <= set(seen), sid)
        require(all(code in src.web_codes for code in seen), sid)
        shape = ["session_start"] + ["product_view"]*len(seen) + ["add_to_cart"]*len(added)
        if "checkout" in kinds:
            require(added, sid)
            shape.append("checkout")
        num = events[-1]["order_number"]
        if num:
            require("checkout" in kinds and num in expected, sid)
            shape.append("purchase")
            order, items = expected.pop(num)
            require(seen == added == [it[2] for it in items] and events[-1]["event_at"] == order["ordered_at"], num)
            stats["purchase"] += 1
            if not example or num == "SKL-000123":
                example.update(day=day, session_id=sid, order_number=num, offer_code=seen, sku=[it[1] for it in items])
        require(shape == kinds and all(e["order_number"] is None for e in events[:-1]), sid)
        if added:
            cart = carts.pop("C-" + sid)
            require(cart["session_id"] == sid and cart["order_number"] == num
                    and cart["created_at"] == events[kinds.index("add_to_cart")]["event_at"]
                    and cart["item_count"] == (sum(i[3] for i in items) if num else 1)
                    and all(e["cart_id"] == cart["cart_id"] for e in events
                            if e["event_type"] in ("add_to_cart","checkout")), sid)
        stats[kinds[-1] + "_end"] += 1
    require(not expected and not carts, "Niezgodne zakupy lub koszyki")


def verify(src, out, full):
    params = json.loads((out / "parametry.json").read_bytes())
    require(params["input_hashes"] == src.fingerprints, "Zmienione wejście GB-10")
    src.web_codes = set(src.offers.values())
    totals, stats, example = Counter(), Counter(), {}
    costs, previous, responses = {}, Counter(), {}
    controls, expected_changes = [], defaultdict(dict)
    for sku, versions in src.costs.items():
        for day, cost in sorted(versions.items()):
            if max(day, src.start) < src.skus[sku][1]:
                expected_changes[max(day, src.start)][sku] = cost
    root = out / "dostawy"
    folders = sorted(p for p in root.iterdir() if p.is_dir())
    require([p.name for p in folders if p.name <= src.end] == src.days, "Historia")
    for folder in folders:
        day = folder.name
        require(day <= src.tail, "Poza horyzontem")
        d = read_day(folder, totals, params["seed"])
        if day == src.start:
            for name in ("warehouses","campaigns","carriers"):
                require(next(v for k,v in d.items() if k.endswith("/"+name+".csv")) == CODES[name], name)
            for k, rows in d.items():
                if k.endswith("/control_cases.csv"):
                    controls.extend(rows)
        expected = {(o["channel_code"],o["order_number"]):(o,it) for o,it in src.dispatch[day]}
        lines, units = set(), set()
        for pid,ch,num,w,carrier,method,_ in d.get("erp/shipments.csv", []):
            o, items = expected.pop((ch,num))
            require(pid.startswith("P-"+day+"-") and method == o["delivery_method"]
                    and w in WH and carrier in CARRIERS, pid)
            for line,sku,_,n in items:
                lines.add((pid,str(line),str(n)))
                if sku in src.serial:
                    units.update((sku,f"SN-{pid}-{line}-{i}",pid,str(line)) for i in range(1,n+1))
            for stamp in {o["shipped_at"],o["delivered_at"]} - {""}:
                responses[pid,stamp] = (carrier, o)
        require(not expected, "Brak paczek")
        for table, rows in (("shipment_lines",lines), ("item_units",units)):
            actual = d.get("erp/"+table+".csv", [])
            require(len(actual) == len(rows) and set(map(tuple,actual)) == rows, table + day)
        for r in d.get("carrier/shipment_status.jsonl", []):
            carrier, o = responses.pop((r["shipment_id"],r["response_at"]))
            require(r["carrier_code"] == carrier and r["response_at"][:10] == day and r["region"] == o["region_teryt"]
                    and r["shipped_at"] == o["shipped_at"] and r["promised_delivery_on"] == o["promised_delivery_on"]
                    and r["delivered_at"] == (o["delivered_at"] if r["response_at"] == o["delivered_at"] else None), day)
        if day > src.end:
            continue
        check_web(d, day, src, stats, example)
        campaigns = defaultdict(list)
        for date_,code,amount in d["ads/campaign_costs.csv"]:
            require(date_ == day and Decimal(amount) >= 0, day)
            campaigns[code].append(amount)
        require(set(campaigns) == {c[0] for c in CAMPS}, day)
        for code, values in campaigns.items():
            if day == src.start and code == CAMPS[1][0]:
                require(len(values) == len(set(values)) == 2, "T-04")
                stats["T-04"] += 1
            else:
                require(len(values) == 1, code)
        ids = set()
        for rid,w,sku,date_,qty,price,flag in d["erp/goods_receipts.csv"]:
            if rid == "ERR-PZ-FLAG":
                require(day == src.start and flag == "invalid", "T-02")
                stats["T-02"] += 1
                continue
            require(sku in src.costs and sku not in src.missing and flag == "true" and int(qty) > 0
                    and w in WH and date_ == day and rid not in ids, rid)
            ids.add(rid)
            cents = int(Decimal(price)*100)
            old = costs.get(sku, cents)
            new = Decimal(previous[sku]*old + int(qty)*cents) / (previous[sku]+int(qty))
            target = expected_changes[day].pop(sku, old)
            require(new == target, f"Średnia ważona {day} {sku} {new} != {target}")
            costs[sku] = target
        require(not expected_changes[day], "Brak przyjęcia " + day)
        active = set(src.catalog(day))
        previous = Counter()
        for wh in WH:
            pending = active.copy()
            for date_,w,sku,q,res,avail,dam in d[f"erp/stock_{wh}.csv"]:
                require(w == wh and date_ == day and sku in pending, f"Klucz {date_} {w} {sku}")
                pending.remove(sku)
                q,res,avail,dam = map(int,(q,res,avail,dam))
                require(min(q,res,avail,dam) >= 0 and q-res-dam == avail, sku)
                previous[sku] += q
                if [day,w,sku] == params["zero"]:
                    require(q == 0, "Oczekiwano zera")
                    stats["zero_example"] += 1
            if [day,wh] == params["absent"][:2]:
                require(pending == {params["absent"][2]}, "B-05")
                stats["B-05"] += 1
            else:
                require(not pending, "Niezaplanowany brak " + day)
    require(not responses and all(not src.dispatch[k] or (root/k).exists() for k in src.dispatch), "Brak danych logistycznych")
    require(all(stats[k] == 1 for k in ("T-02","T-04","T-05","B-05","zero_example")), "Kontrole")
    listed = list(read(out / "control_cases.csv"))
    require(sorted(controls) == sorted(list(r.values()) for r in listed), "Listy kontroli")
    require({r["expected_code"]:r["record_key"] for r in listed} == {
        "T-02":"ERR-PZ-FLAG", "T-04":src.start+"|"+CAMPS[1][0],
        "T-05":"ERR-E-STATUS", "B-05":"|".join(params["absent"])}, "Klucze kontroli")
    n = totals["web/events.jsonl"] - stats["T-05"]
    stocks = sum(totals[f"erp/stock_{w}.csv"] for w in WH)
    require(n >= params["minimum"] and stats["purchase"] and stats["no_consent"], "Wolumen WWW")
    if full:
        require(src.preset == "full" and len(src.days) >= 730 and n >= 1_000_000 and stocks >= 4_380_000,
                "Nie osiągnięto pełnej skali")
    result = dict(result="PASS", full_check=full, gb10=src.version, gb11=VERSION, seed=params["seed"],
                  first=src.start, last=src.end, last_logistics=src.tail, stock_days=len(src.days),
                  stock_files=len(src.days)*len(WH), stock_rows=stocks, valid_events=n,
                  raw_rows=dict(sorted(totals.items())), checks=dict(stats), example=example,
                  zero=params["zero"], absent=params["absent"], controls=listed,
                  excluded_from_receipts=sorted(src.missing), manifests=len(folders),
                  manifest_list_sha256=manifest_digest(folders), input_hashes=src.fingerprints)
    save(out / "raport.json", result)
    print("PASS", src.start, src.end, "zdarzenia poprawne:", n, "migawki:", stocks, "zakupy:", stats["purchase"])


def manifest_digest(folders):
    import hashlib
    return hashlib.sha256("".join(sha(f/"manifest.json") for f in folders).encode()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--gb10", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    verify(Input(args.gb10), args.out, args.full)
