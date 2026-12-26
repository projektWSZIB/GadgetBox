#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Testy GB-12: dane czyste, powtarzalność, niezależność planu od sprzedaży, krótki okres GB-10
oraz mutacje (każda celowo psuje dostawę i walidator musi ją wykryć właściwą kontrolą).

Użycie: python test_gb12.py [--gb10 ../../GB-10_generator/dane_sample]   (kod wyjścia 0 = wszystkie zaliczone)
"""
import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import generate_rma  # noqa: E402
import verify_gb12  # noqa: E402

GB10_DEFAULT = os.path.normpath(os.path.join(HERE, "..", "..", "GB-10_generator", "dane_sample"))
GB10_CODE = os.path.normpath(os.path.join(HERE, "..", "..", "GB-10_generator", "kod", "generate_sales.py"))


def rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        r = csv.DictReader(f)
        return r.fieldnames, list(r)


def write(path, header, data):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, header, lineterminator="\n")
        w.writeheader()
        w.writerows(data)


def remanifest(day_dir):
    """Przelicza manifest po mutacji, żeby błąd nie był maskowany przez niezgodny skrót (T-06)."""
    mp = os.path.join(day_dir, "manifest.json")
    m = json.load(open(mp, encoding="utf-8"))
    for f in m["files"]:
        raw = open(os.path.join(day_dir, f["path"]), "rb").read()
        f["sha256"], f["rows"] = hashlib.sha256(raw).hexdigest(), max(raw.count(b"\n") - 1, 0)
    json.dump(m, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def tree(root):
    return {os.path.relpath(os.path.join(d, n), root): hashlib.sha256(open(os.path.join(d, n), "rb").read()).hexdigest()
            for d, _, ns in os.walk(root) for n in ns}


def check(rep, fragment):
    hit = [r for r in rep.rows if fragment in r[1]]
    assert hit, f"brak kontroli: {fragment}"
    return all(r[2] for r in hit)


class Ctx:
    def __init__(self, base, gb10):
        self.base, self.gb10 = base, gb10
        self.clean = os.path.join(base, "clean")
        generate_rma.main(["--gb10", gb10, "--out", self.clean])

    def copy(self, name):
        dst = os.path.join(self.base, name)
        shutil.copytree(self.clean, dst)
        return dst

    def run(self, out, gb10=None):
        return verify_gb12.run(gb10 or self.gb10, out)


def first_day(out):
    return os.path.join(out, "dostawy", sorted(os.listdir(os.path.join(out, "dostawy")))[0])


def find_line(out, pred):
    """Pierwsza pozycja sprawy spełniająca warunek: (katalog dnia, nagłówek, wiersze, wiersz)."""
    for day in sorted(os.listdir(os.path.join(out, "dostawy"))):
        d = os.path.join(out, "dostawy", day)
        h, data = rows(os.path.join(d, "rma", "case_lines.csv"))
        for r in data:
            if pred(r):
                return d, h, data, r
    raise AssertionError("brak pozycji do mutacji")


def cases_by_type(out):
    t = {}
    for day in sorted(os.listdir(os.path.join(out, "dostawy"))):
        for r in rows(os.path.join(out, "dostawy", day, "rma", "cases.csv"))[1]:
            t[r["channel_code"], r["case_number"]] = r["case_type"]
    return t


# ------------------------------------------------------------------ testy
def t_clean(ctx):
    rep, st = ctx.run(ctx.clean)
    return not rep.failed, f"{len(rep.rows) - len(rep.failed)}/{len(rep.rows)}; spraw {st['cases']}, pozycji {st['lines']}"


def t_repro(ctx):
    a, b, c = (os.path.join(ctx.base, n) for n in ("rep_a", "rep_b", "rep_c"))
    generate_rma.main(["--gb10", ctx.gb10, "--out", a])
    generate_rma.main(["--gb10", ctx.gb10, "--out", b])
    generate_rma.main(["--gb10", ctx.gb10, "--out", c, "--seed", "999"])
    ta, tb, tc = tree(a), tree(b), tree(c)
    diff_seed = sum(1 for k in ta if k.endswith(".csv") and tc.get(k) != ta[k])
    return ta == tb and diff_seed > 0, f"identyczne pliki: {sum(ta[k] == tb.get(k) for k in ta)}/{len(ta)}; inny seed zmienia {diff_seed} plików CSV"


def t_plan_independent(ctx):
    """Inne dane sprzedaży GB-10 (inny okres i wolumen) -> identyczny plan. Plan nie zależy od wykonania."""
    if not os.path.exists(GB10_CODE):
        return True, "pominięty: brak kodu GB-10"
    alt = os.path.join(ctx.base, "gb10_alt")
    subprocess.run([sys.executable, GB10_CODE, "--preset", "sample", "--start", "2026-09-01", "--end", "2026-09-30",
                    "--orders", "900", "--out", alt], check=True, stdout=subprocess.DEVNULL)
    out = os.path.join(ctx.base, "plan_alt")
    generate_rma.main(["--gb10", alt, "--out", out])

    def plan_rows(o):
        res = set()
        for day in os.listdir(os.path.join(o, "dostawy")):
            res |= {tuple(r.values()) for r in rows(os.path.join(o, "dostawy", day, "plan", "sales_plan.csv"))[1]}
        return res
    same = plan_rows(out) == plan_rows(ctx.clean)
    rep, _ = verify_gb12.run(alt, out)
    return same and not rep.failed, f"plan identyczny przy innych danych sprzedaży={same}; walidacja okresu 2026-09: {len(rep.rows) - len(rep.failed)}/{len(rep.rows)}"


def mutate_line(ctx, name, pred, change, fragment):
    out = ctx.copy(name)
    d, h, data, r = find_line(out, pred)
    change(r)
    write(os.path.join(d, "rma", "case_lines.csv"), h, data)
    remanifest(d)
    rep, _ = ctx.run(out)
    return not check(rep, fragment) and bool(rep.failed)


def t_mutations(ctx):
    types = cases_by_type(ctx.clean)
    sold = {}
    g = generate_rma.GB10(ctx.gb10)
    serial_case = lambda r: r["serial_number"] and "ERR-" not in r["case_number"]
    wd = lambda r: types.get((r["channel_code"], r["case_number"])) == "withdrawal" and "ERR-" not in r["case_number"] and not r["serial_number"]
    res = {}
    res["błędne powiązanie (pozycja 99)"] = mutate_line(ctx, "m_link", wd, lambda r: r.update(order_line_no="99"), "dane są czyste")
    res["ilość ponad sprzedaną"] = mutate_line(ctx, "m_qty", wd, lambda r: r.update(quantity="999"), "dane są czyste")
    res["nieznany kod rozstrzygnięcia"] = mutate_line(ctx, "m_res", wd, lambda r: r.update(resolution_code="voucher"), "dane są czyste")
    res["numer seryjny innej sztuki"] = mutate_line(ctx, "m_sn", serial_case, lambda r: r.update(serial_number="SN-P-2099-01-01-1-1-1"), "numer seryjny tylko")
    res["kwota korekty płatności"] = mutate_line(ctx, "m_corr", lambda r: r["correction_net_pln"] != "",
                                                 lambda r: r.update(correction_net_pln="1.00"), "odtworzone 1:1")
    res["kwota przy zwrocie sztuk"] = mutate_line(ctx, "m_amt", wd, lambda r: r.update(correction_net_pln="10.00"), "correction_net_pln tylko")
    res["decyzja przed zgłoszeniem"] = mutate_line(ctx, "m_date", lambda r: wd(r) and r["decided_on"],
                                                   lambda r: r.update(decided_on="2020-01-01"), "daty:")
    res["zły sposób realizacji"] = mutate_line(ctx, "m_ful", lambda r: wd(r) and r["resolution_code"] == "refund",
                                               lambda r: r.update(fulfilment_method="repair"), "sposób realizacji zgodny")

    # brak reklamacji dla zamówienia wymiany
    out = ctx.copy("m_ex")
    ex_cases = {(r["channel_code"], r["case_number"]) for r in g.handoff if r["case_type"] == "complaint"}
    for day in os.listdir(os.path.join(out, "dostawy")):
        d = os.path.join(out, "dostawy", day)
        for f in ("cases.csv", "case_lines.csv", "case_status_history.csv"):
            h, data = rows(os.path.join(d, "rma", f))
            write(os.path.join(d, "rma", f), h, [r for r in data if (r["channel_code"], r["case_number"]) not in ex_cases])
        remanifest(d)
    rep, _ = ctx.run(out)
    res["brak reklamacji dla wymiany (B-07)"] = not check(rep, "każde zamówienie wymiany") if ex_cases else True

    # usunięty status decided
    out = ctx.copy("m_status")
    done = False
    for day in sorted(os.listdir(os.path.join(out, "dostawy"))):
        d = os.path.join(out, "dostawy", day)
        h, data = rows(os.path.join(d, "rma", "case_status_history.csv"))
        idx = next((i for i, r in enumerate(data) if r["status_code"] == "decided" and "ERR-" not in r["case_number"]), None)
        if idx is not None and not done:
            del data[idx]
            write(os.path.join(d, "rma", "case_status_history.csv"), h, data)
            remanifest(d)
            done = True
    rep, _ = ctx.run(out)
    res["brak statusu decided"] = not check(rep, "historia statusów")

    # usunięty przypadek kontrolny z listy
    out = ctx.copy("m_cc")
    d = first_day(out)
    h, data = rows(os.path.join(d, "rma", "control_cases.csv"))
    write(os.path.join(d, "rma", "control_cases.csv"), h, [r for r in data if r["expected_code"] != "B-03"])
    remanifest(d)
    rep, _ = ctx.run(out)
    res["usunięty przypadek B-03 z control_cases"] = not check(rep, "dane są czyste") and not check(rep, "co najmniej jeden przypadek")

    # plan: zmieniona kwota i usunięty miesiąc
    out = ctx.copy("m_plan")
    d = first_day(out)
    h, data = rows(os.path.join(d, "plan", "sales_plan.csv"))
    real = [r for r in data if r["plan_version"] == "budzet-2026"]
    real[0]["net_plan_pln"] = "1.00"
    write(os.path.join(d, "plan", "sales_plan.csv"), h, data)
    remanifest(d)
    rep, _ = ctx.run(out)
    res["zmieniona kwota planu"] = not check(rep, "plan = wynik konfiguracji")
    out = ctx.copy("m_plan2")
    d = first_day(out)
    h, data = rows(os.path.join(d, "plan", "sales_plan.csv"))
    gone = next(r for r in data if r["plan_version"] == "budzet-2025")
    write(os.path.join(d, "plan", "sales_plan.csv"), h, [r for r in data if r is not gone])
    remanifest(d)
    rep, _ = ctx.run(out)
    res["brak miesiąca w wersji planu"] = not check(rep, "każda wersja kompletna")

    # manifest: ziarno null
    out = ctx.copy("m_seed")
    d = first_day(out)
    m = json.load(open(os.path.join(d, "manifest.json"), encoding="utf-8"))
    m["seed"] = None
    json.dump(m, open(os.path.join(d, "manifest.json"), "w", encoding="utf-8"))
    rep, _ = ctx.run(out)
    res["ziarno null w manifeście"] = not check(rep, "manifest z")

    # plik śledzenia: zła oczekiwana kwota
    out = ctx.copy("m_trace")
    p = os.path.join(out, "przeglad", "sledzenie_spraw.csv")
    h, data = rows(p)
    t = next(r for r in data if r["expected_correction_net_pln"] and r["case_type"] != "payment_correction")
    t["expected_correction_net_pln"] = "0.01"
    write(p, h, data)
    rep, _ = ctx.run(out)
    res["zła kwota w pliku śledzenia"] = not check(rep, "sledzenie_spraw.csv")

    # dane osobowe usunięte z opisu sprawy kontrolnej NFR-OBS-01
    out = ctx.copy("m_pii")
    pii = {r["record_key"] for r in rows(os.path.join(out, "kontrola", "wykaz_przypadkow_kontrolnych.csv"))[1] if r["expected_code"] == "NFR-OBS-01"}
    for day in os.listdir(os.path.join(out, "dostawy")):
        d = os.path.join(out, "dostawy", day)
        h, data = rows(os.path.join(d, "rma", "cases.csv"))
        for r in data:
            if f"{r['channel_code']}|{r['case_number']}" in pii:
                r["description"] = "Bez danych."
        write(os.path.join(d, "rma", "cases.csv"), h, data)
        remanifest(d)
    rep, _ = ctx.run(out)
    res["brak danych osobowych w opisie (NFR-OBS-01)"] = not check(rep, "danymi osobowymi")
    ok = all(res.values())
    return ok, f"{sum(res.values())}/{len(res)} wykrytych; " + "; ".join(f"{k}={v}" for k, v in res.items())


TESTS = [("dane czyste: wszystkie kontrole zaliczone", t_clean),
         ("powtarzalność: ten sam seed = identyczne pliki, inny seed = inne dane", t_repro),
         ("plan niezależny od sprzedaży i krótki okres GB-10 (2026-09)", t_plan_independent),
         ("mutacje: walidator wykrywa celowe uszkodzenia", t_mutations)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--gb10", default=GB10_DEFAULT)
    a = ap.parse_args(argv)
    base = tempfile.mkdtemp(prefix="gb12_test_")
    ok_all = True
    try:
        ctx = Ctx(base, a.gb10)
        for name, fn in TESTS:
            try:
                ok, det = fn(ctx)
            except AssertionError as e:
                ok, det = False, f"wyjątek: {e}"
            ok_all &= ok
            print(("  OK   " if ok else "  BŁĄD ") + f"{name}  → {det}")
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print("Wynik:", "ZALICZONY" if ok_all else "NIEZALICZONY")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
