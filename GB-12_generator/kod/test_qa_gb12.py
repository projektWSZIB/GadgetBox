#!/usr/bin/env python3
"""Regresja niezależnego review PR #17 (GB-12). Uruchom: python test_qa_gb12.py."""
import argparse
import csv
import json
import random
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import generate_rma as G
import verify_gb12 as V
from test_gb12 import GB10_DEFAULT, rows, write, remanifest


def first_day(out):
    return sorted((out / "dostawy").iterdir())[0]


def versions(out):
    seen = defaultdict(list)
    for day in sorted((out / "dostawy").iterdir()):
        p = day / "rma/case_lines.csv"
        h, data = rows(p)
        for r in data:
            if not r["case_number"].startswith("ERR-"):
                seen[tuple(r[k] for k in ("channel_code", "case_number", "line_no"))].append((day, p, h, data, r))
    return seen


def line(out, pred, change):
    _, trace = rows(out / "przeglad/sledzenie_spraw.csv")
    r = next(x for x in trace if pred(x))
    key = tuple(r[k] for k in ("channel_code", "case_number", "line_no"))
    for d, p, h, data, x in versions(out)[key]:
        change(x)
        write(p, h, data)
        remanifest(d)


def early(out):
    v = next(v for v in versions(out).values() if len(v) > 1 and not v[0][-1]["resolution_code"])
    d, p, h, data, x = v[0]
    x["resolution_code"] = "voucher"
    write(p, h, data)
    remanifest(d)


def orphan(out):
    d = first_day(out)
    p = d / "rma/case_status_history.csv"
    h, data = rows(p)
    x = dict(next(r for r in data if r["status_code"] == "reported" and not r["case_number"].startswith("ERR-")))
    x["case_number"] = "QA-NO-CASE"
    data.append(x)
    write(p, h, data)
    remanifest(d)


def trace(out, pred, changes):
    p = out / "przeglad/sledzenie_spraw.csv"
    h, data = rows(p)
    next(r for r in data if pred(r)).update(changes)
    write(p, h, data)


def short(out):
    d = first_day(out)
    p = d / "rma/case_lines.csv"
    with p.open(encoding="utf-8", newline="") as f:
        data = list(csv.reader(f))
    data[1] = data[1][:-1]
    with p.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows(data)
    remanifest(d)


def duplicate_manifest(out):
    p = first_day(out) / "manifest.json"
    m = json.loads(p.read_text(encoding="utf-8"))
    m["files"].insert(0, dict(m["files"][0], sha256="0" * 64))
    p.write_text(json.dumps(m), encoding="utf-8")


def plan_delivery(out):
    d1, d2, *_ = sorted((out / "dostawy").iterdir())
    p = d2 / "plan/sales_plan.csv"
    h, data = rows(p)
    x = next(r for r in data if r["plan_version"] == "budzet-2027")
    data.remove(x)
    write(p, h, data)
    remanifest(d2)
    p = d1 / "plan/sales_plan.csv"
    h, data = rows(p)
    data.append(x)
    write(p, h, data)
    remanifest(d1)


def must_fail(gb10, out, message, gb11=None):
    rep, _ = V.run(str(gb10), str(out), str(gb11) if gb11 else None)
    assert any(message in r[1] for r in rep.failed), (message, rep.failed)


def integration(gb10, code, base, clean):
    # Faktyczny GB-11: użycie jego planowania paczek i funkcji logistycznej.
    sys.path.insert(0, str(code))
    import common
    import parcels
    import generate
    src = common.Input(Path(gb10))
    plan = parcels.plan(src, 20261201)
    f, replies = defaultdict(list), defaultdict(list)
    for day, entries in plan.items():
        generate.logistics(day, src, f, replies, random.Random(20261201), entries)
    gb11 = base / "gb11"
    for path in ("erp/shipments.csv", "erp/item_units.csv"):
        generate.write_file(gb11 / path, f[path])
    ships = {s[0]: s[1:3] for s in f["erp/shipments.csv"]}
    units = {(ships[p][0], ships[p][1], str(ln), sn) for _, sn, p, ln in f["erp/item_units.csv"]}
    def check_export(out):
        serials = [x for x in rows(out / "przeglad/sledzenie_spraw.csv")[1] if x["serial_number"]]
        assert serials and all((x["channel_code"], x["order_number"], x["order_line_no"], x["serial_number"]) in units for x in serials)
        rep, _ = V.run(str(gb10), str(out), str(gb11))
        assert not rep.failed, rep.failed
        return len(serials), len(rep.rows)
    n, controls = check_export(clean)
    external = base / "external"
    G.main(["--gb10", str(gb10), "--gb11", str(gb11), "--out", str(external)])
    n2, _ = check_export(external)
    must_fail(gb10, external, "źródło numerów seryjnych")
    p = gb11 / "erp/item_units.csv"
    h, data = rows(p)
    data.pop()
    write(p, h, data)
    must_fail(gb10, external, "Nieprawidłowa struktura danych", gb11)
    print(f"OK GB-11 rzeczywisty: domyślne {n}/{n}, --gb11 {n2}/{n2}, walidacja {controls}/{controls}; brak źródła i sztuki odrzucony")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gb10", type=Path, default=Path(GB10_DEFAULT))
    ap.add_argument("--gb11-code", type=Path, default=Path(__file__).resolve().parents[2] / "GB-11_generator/kod")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="gb12_qa_") as tmp:
        base = Path(tmp)
        clean = base / "clean"
        G.main(["--gb10", str(a.gb10), "--out", str(clean)])
        rep, _ = V.run(str(a.gb10), str(clean))
        assert not rep.failed, rep.failed
        tr = {r["case_number"]: r["serial_number"] for r in rows(clean / "przeglad/sledzenie_spraw.csv")[1] if r["case_number"] in ("3001", "3002")}
        assert tr == {"3001": "SN-P2-2-1", "3002": "SN-P3-1-1"}, tr
        print("OK DEF-01: referencyjne paczki P2/P3")
        tests = []
        rejected = lambda r: r["case_type"] == "complaint" and r["resolution_code"] == "rejected" and not r["serial_number"]
        for q in ("0", "-1", "999"):
            tests.append((f"DEF-02 quantity={q}", lambda o, q=q: line(o, rejected, lambda r: r.update(quantity=q)), "DEF-GB12-02"))
        tests += [
            ("DEF-03 nadpisana stara wersja", early, "DEF-GB12-03"),
            ("DEF-04 osierocony status", orphan, "DEF-GB12-04"),
            ("DEF-05 śledzenie kluczy i kwot", lambda o: trace(o, lambda r: r["case_number"] == "3002", dict(order_number="QA-NO-ORDER", sku_code="QA-NO-SKU", quantity_rma="999", quantity_sold="999", line_net_pln="999999.99")), "DEF-GB12-05"),
            ("DEF-05 kwota korekty płatności", lambda o: trace(o, lambda r: r["case_type"] == "payment_correction", dict(expected_correction_net_pln="999999.99")), "DEF-GB12-05"),
            ("DEF-06 brak przyczyny", lambda o: line(o, lambda r: r["case_type"] == "complaint" and r["resolution_code"] == "repair", lambda r: r.update(verified_reason_code="")), "DEF-GB12-06"),
            ("DEF-07 duplikat manifestu", duplicate_manifest, "Nieprawidłowa struktura danych"),
            ("DEF-08 za krótki wiersz", short, "Nieprawidłowa struktura danych"),
            ("Plan w niewłaściwej dostawie", plan_delivery, "plan: wersja znajduje się"),
        ]
        for i, (name, mutate, message) in enumerate(tests):
            out = base / f"mutation_{i}"
            shutil.copytree(clean, out)
            mutate(out)
            must_fail(a.gb10, out, message)
            if mutate is short:
                report = base / "fail.md"
                result = subprocess.run([sys.executable, str(Path(V.__file__)), "--gb10", str(a.gb10), "--out", str(out), "--raport", str(report)], capture_output=True, text=True)
                assert result.returncode == 1 and report.exists() and "Nieprawidłowa struktura danych" in report.read_text(encoding="utf-8") and "Traceback" not in result.stderr
            print(f"OK {name}")
        bad_input = base / "gb10_tampered"
        shutil.copytree(a.gb10, bad_input)
        with (first_day(bad_input) / "shop/offers.csv").open("ab") as f:
            f.write(b"\n")
        must_fail(bad_input, clean, "Nieprawidłowa struktura danych")
        try:
            G.GB10(str(bad_input))
        except ValueError:
            pass
        else:
            raise AssertionError("generator zaakceptował uszkodzone offers.csv")
        print("OK DEF-07 SHA-256 GB-10 offers.csv (generator i walidator)")
        print(f"Wynik: {len(tests) + 2}/{len(tests) + 2} testów QA próby; czyste dane: {len(rep.rows)}/{len(rep.rows)}")
        if a.gb11_code.is_dir():
            integration(a.gb10, a.gb11_code, base, clean)
        else:
            print("SKIP integracja rzeczywista GB-11: brak kodu (PR #10); użyj --gb11-code.")


if __name__ == "__main__":
    main()
