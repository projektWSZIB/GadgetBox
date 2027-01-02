#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Testy regresyjne GB-10 (DEF-01..DEF-12 oraz DEF-GB10-13..17).

Każdy test generuje próbkę do katalogu tymczasowego, w razie potrzeby celowo psuje dostawę
(i przelicza manifest, żeby błąd nie był maskowany przez T-06), a potem sprawdza, czy walidator
reaguje tak, jak powinien. Użycie: python test_regression.py   (kod wyjścia 0 = wszystkie zaliczone)
"""
import csv
import contextlib
import io
import hashlib
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generate_sales  # noqa: E402
import verify_contract  # noqa: E402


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
    mp = os.path.join(day_dir, "manifest.json")
    m = json.load(open(mp, encoding="utf-8"))
    for f in m["files"]:
        raw = open(os.path.join(day_dir, f["path"]), "rb").read()
        f["sha256"], f["rows"] = hashlib.sha256(raw).hexdigest(), max(raw.count(b"\n") - 1, 0)
    json.dump(m, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def check(rep, fragment):
    hit = [r for r in rep.rows if fragment in r[1]]
    assert hit, f"brak kontroli zawierającej: {fragment}"
    return all(r[2] for r in hit)


def gen(base, name, *extra):
    out = os.path.join(base, name)
    generate_sales.main(["--preset", "sample", "--out", out, *extra])
    return out


def t_clean(base):
    rep, _ = verify_contract.run(gen(base, "clean"))
    return not rep.failed, f"{len(rep.rows) - len(rep.failed)}/{len(rep.rows)}"


def t_def03(base):
    """Aktualizacja istniejącego zamówienia w późniejszej dostawie, bez ponownego wysłania pozycji."""
    out = gen(base, "def03")
    days = sorted(os.listdir(os.path.join(out, "dostawy")))
    h, first = rows(os.path.join(out, "dostawy", days[0], "shop", "orders.csv"))
    o = next(r for r in first if r["order_number"].startswith("SKL-1"))
    last = os.path.join(out, "dostawy", days[-1])
    h2, cur = rows(os.path.join(last, "shop", "orders.csv"))
    net = int(o["order_net_pln"].replace(".", "")) + 100
    upd = dict(o, order_net_pln=f"{net // 100}.{net % 100:02d}", updated_at=f"{days[-1]}T10:00:00+01:00")
    write(os.path.join(last, "shop", "orders.csv"), h2, cur + [upd])
    remanifest(last)
    rep, st = verify_contract.run(out)
    found = ("shop", "orders.csv", o["order_number"], "RZ-07") in st["observed_set"]
    return found and bool(rep.failed), f"{o['order_number']}: RZ-07 wykryty={found}, walidacja niezaliczona={bool(rep.failed)}"


def t_def04(base):
    """Usunięcie przypadków RZ-02 z control_cases.csv musi oblać walidację."""
    out = gen(base, "def04")
    d0 = os.path.join(out, "dostawy", sorted(os.listdir(os.path.join(out, "dostawy")))[0])
    for src in ("shop", "marketplace"):
        p = os.path.join(d0, src, "control_cases.csv")
        h, data = rows(p)
        write(p, h, [r for r in data if r["expected_code"] != "RZ-02"])
    remanifest(d0)
    rep, _ = verify_contract.run(out)
    ok = not check(rep, "RZ-02: przypadki istnieją")
    return ok and bool(rep.failed), f"kontrola RZ-02 niezaliczona={ok}"


def t_def01_02(base):
    """Zerowa korekta albo korekta bez rabatu koszyka w przekazaniu do GB-12 musi zostać wykryta."""
    out = gen(base, "def01")
    rep, _ = verify_contract.run(out)
    clean = check(rep, "kwoty dodatnie") and check(rep, "korekty płatności (kwota po FR-01")
    p = os.path.join(out, "przekazanie", "GB-12_sprawy_do_wygenerowania.csv")
    h, data = rows(p)
    pcs = [r for r in data if r["case_type"] == "payment_correction"]
    pcs[0]["correction_net_pln"] = "0.00"
    write(p, h, data)
    rep2, _ = verify_contract.run(out)
    caught = not check(rep2, "kwoty dodatnie") and not check(rep2, "korekty płatności (kwota po FR-01")
    return clean and caught, f"czyste dane OK={clean}, zepsuta korekta wykryta={caught} (korekt: {len(pcs)})"


def t_def05(base):
    """Niestandardowy, krótki okres: walidacja w całości zaliczona, jest co najmniej jedna zmiana SCD2."""
    out = gen(base, "def05", "--start", "2026-09-01", "--end", "2026-09-30")
    rep, _ = verify_contract.run(out)
    return not rep.failed and check(rep, "klienci zmieniający segment"), f"{len(rep.rows) - len(rep.failed)}/{len(rep.rows)}"


def t_t06(base):
    """Zmiana pliku bez przeliczenia manifestu: walidator zgłasza T-06."""
    out = gen(base, "t06")
    d = os.path.join(out, "dostawy", sorted(os.listdir(os.path.join(out, "dostawy")))[-1])
    with open(os.path.join(d, "shop", "orders.csv"), "a", encoding="utf-8") as f:
        f.write("\n")
    rep, _ = verify_contract.run(out)
    return bool(rep.failed), "dostawa ze zmienionym plikiem odrzucona"


def _g12(out):
    p = os.path.join(out, "przekazanie", "GB-12_sprawy_do_wygenerowania.csv")
    h, data = rows(p)
    return p, h, data


def _fails(out, fragment):
    rep, _ = verify_contract.run(out)
    return not check(rep, fragment) and bool(rep.failed)


def t_def06(base):
    """Przesunięcie 10 zł między pozycjami jednej korekty (suma bez zmian) oraz zmiana ilości: obie wykryte."""
    out = gen(base, "def06")
    p, h, data = _g12(out)
    pcs = [r for r in data if r["case_type"] == "payment_correction"]
    by = {}
    for r in pcs:
        by.setdefault(r["order_number"], []).append(r)
    onum, ls = next((k, v) for k, v in by.items() if len(v) >= 2)
    a, b = int(ls[0]["correction_net_pln"].replace(".", "")), int(ls[1]["correction_net_pln"].replace(".", ""))
    shift = min(1000, b - 1)
    ls[0]["correction_net_pln"] = f"{(a + shift) // 100}.{(a + shift) % 100:02d}"
    ls[1]["correction_net_pln"] = f"{(b - shift) // 100}.{(b - shift) % 100:02d}"
    write(p, h, data)
    r1 = _fails(out, "korekty płatności (kwota po FR-01")
    gen(base, "def06")
    p, h, data = _g12(out)
    pc = next(r for r in data if r["case_type"] == "payment_correction")
    pc["quantity"] = str(int(pc["quantity"]) + 1)
    write(p, h, data)
    r2 = _fails(out, "korekty płatności (kwota po FR-01")
    return r1 and r2, f"{onum}: przesunięcie kwot wykryte={r1}; zmiana ilości {pc['order_number']} wykryta={r2}"


def t_def07(base):
    """Usunięcie wszystkich korekt zamówienia i usunięcie pozycji z pliku dla GB-11: oba braki wykryte."""
    out = gen(base, "def07")
    p, h, data = _g12(out)
    onum = next(r["order_number"] for r in data if r["case_type"] == "payment_correction")
    write(p, h, [r for r in data if not (r["case_type"] == "payment_correction" and r["order_number"] == onum)])
    r1 = _fails(out, "korekty płatności (kwota po FR-01")
    gen(base, "def07")
    p11 = os.path.join(out, "przekazanie", "GB-11_zamowienia_do_paczek.csv")
    h, data = rows(p11)
    victim = data[0]
    write(p11, h, data[1:])
    r2 = _fails(out, "pozycje do paczek")
    return r1 and r2, f"brak korekt {onum} wykryty={r1}; brak {victim['order_number']}|{victim['line_no']} dla GB-11 wykryty={r2}"


def t_def08(base):
    """Lista pozycji bezpłatnych jest kompletem: nadmiarowy wpis wykryty; pełny zestaw sprawdza kontrola 1:1."""
    out = gen(base, "def08")
    p = os.path.join(out, "przekazanie", "GB-12_pozycje_bez_korekty.csv")
    h, data = rows(p)
    data.append(dict(channel_code="SHOP", order_number="SKL-100001", order_line_no="1", sku_code="X", quantity="1", reason="test"))
    write(p, h, data)
    return _fails(out, "pozycje bezpłatne"), "nadmiarowy wpis wykryty"


def t_def09(base):
    """Korekta z datą po ostatniej dostawie (anulowanie spoza horyzontu) zostaje wykryta."""
    out = gen(base, "def09")
    last = sorted(os.listdir(os.path.join(out, "dostawy")))[-1]
    p, h, data = _g12(out)
    pc = next(r for r in data if r["case_type"] == "payment_correction")
    pc["reported_on"] = "2099-01-01"
    write(p, h, data)
    return _fails(out, "nie wybiegają poza horyzont"), f"korekta {pc['order_number']} po {last} wykryta"



def _mutate_handoff(out, path, mutate, fragment):
    """Każda mutacja startuje z danych czystych; przywracamy plik nawet w razie wyjątku."""
    with open(path, "rb") as f:
        original = f.read()
    try:
        h, data = rows(path)
        mutate(h, data)
        write(path, h, data)
        return _fails(out, fragment)
    finally:
        with open(path, "wb") as f:
            f.write(original)


def _change_first(data, predicate, **changes):
    next(r for r in data if predicate(r)).update(changes)


def t_def10(base):
    """Nieznany typ, niespójne rozstrzygnięcia, błędna referencja i data wymiany."""
    out = gen(base, "def10")
    p, _, _ = _g12(out)
    pc = lambda r: r["case_type"] == "payment_correction"
    cx = lambda r: r["case_type"] == "complaint"

    def unknown(h, data):
        data.append(dict(next(r for r in data if pc(r)), case_number="RMA-999999", case_type="unsupported"))

    def missing_type(h, data):
        h.remove("case_type")
        for r in data:
            del r["case_type"]

    cases = [
        ("nieznany typ", unknown, "dopuszczalne typy spraw"),
        ("brak kolumny", missing_type, "GB-12_sprawy_do_wygenerowania.csv: plik i wymagane kolumny"),
        ("rozstrzygnięcie korekty", lambda h, d: _change_first(d, pc, resolution_code="replacement"), "korekty płatności: rozstrzygnięcie"),
        ("metoda korekty", lambda h, d: _change_first(d, pc, fulfilment_method="exchange_order"), "korekty płatności: rozstrzygnięcie"),
        ("zbędny numer wymiany", lambda h, d: _change_first(d, pc, exchange_order_number="QA-NONEXISTENT"), "korekty płatności: rozstrzygnięcie"),
        ("rozstrzygnięcie reklamacji", lambda h, d: _change_first(d, cx, resolution_code="refund"), "reklamacje z wymianą"),
        ("metoda reklamacji", lambda h, d: _change_first(d, cx, fulfilment_method="bank_transfer"), "reklamacje z wymianą"),
        ("kwota reklamacji", lambda h, d: _change_first(d, cx, correction_net_pln="1.00"), "reklamacje z wymianą"),
        ("nieistniejąca wymiana", lambda h, d: _change_first(d, cx, exchange_order_number="QA-NONEXISTENT"), "sprawy reklamacyjne dla wymian"),
        ("data reklamacji z przyszłości", lambda h, d: _change_first(d, cx, reported_on="2099-01-01"), "sprawy reklamacyjne dla wymian"),
    ]
    results = [(name, _mutate_handoff(out, p, mutate, fragment)) for name, mutate, fragment in cases]
    return all(ok for _, ok in results), "; ".join(f"{name}={ok}" for name, ok in results)


def t_def11(base):
    """Daty i typ z zamówienia/statusów oraz domeny i spójność pól logistycznych GB-11."""
    out = gen(base, "def11")
    p = os.path.join(out, "przekazanie", "GB-11_zamowienia_do_paczek.csv")
    paid = lambda r: bool(r["paid_at"])
    sale = lambda r: r["order_type"] == "sale"

    def inconsistent(h, data):
        by = {}
        for r in data:
            by.setdefault((r["channel_code"], r["order_number"]), []).append(r)
        r = next(rr[0] for rr in by.values() if len(rr) > 1)
        r["delivery_method"] = "courier" if r["delivery_method"] == "parcel_locker" else "parcel_locker"

    cases = [
        ("paid_at z przyszłości", lambda h, d: _change_first(d, paid, paid_at="2099-01-01T10:00:00+01:00"), "daty zdarzeń nie wybiegają"),
        ("brak paid_at", lambda h, d: _change_first(d, paid, paid_at=""), "pozycje do paczek"),
        ("ordered_at", lambda h, d: _change_first(d, sale, ordered_at="2099-01-01T10:00:00+01:00"), "pozycje do paczek"),
        ("order_type", lambda h, d: _change_first(d, sale, order_type="exchange"), "pozycje do paczek"),
        ("sposób dostawy", lambda h, d: _change_first(d, sale, delivery_method="unsupported"), "domena sposobu dostawy"),
        ("województwo/TERYT", lambda h, d: _change_first(d, sale, region_teryt="99"), "domena sposobu dostawy"),
        ("niepoprawna data obiecana", lambda h, d: _change_first(d, sale, promised_delivery_on="2026-02-30"), "domena sposobu dostawy"),
        ("niespójność pozycji", inconsistent, "dane logistyczne spójne"),
    ]
    results = [(name, _mutate_handoff(out, p, mutate, fragment)) for name, mutate, fragment in cases]
    return all(ok for _, ok in results), "; ".join(f"{name}={ok}" for name, ok in results)


def t_def12(base):
    """Pusty, źle sformatowany lub współdzielony przez różne sprawy numer RMA."""
    out = gen(base, "def12")
    p, _, _ = _g12(out)

    def set_pc_case(data, new_id):
        victim = next(r for r in data if r["case_type"] == "payment_correction")
        key = (victim["channel_code"], victim["order_number"])
        for r in data:
            if r["case_type"] == "payment_correction" and (r["channel_code"], r["order_number"]) == key:
                r["case_number"] = new_id

    def reuse_complaint(h, data):
        set_pc_case(data, next(r["case_number"] for r in data if r["case_type"] == "complaint"))

    cases = [
        ("pusty RMA", lambda h, d: set_pc_case(d, ""), "identyfikator RMA obowiązkowy"),
        ("niepoprawny format", lambda h, d: set_pc_case(d, "RMA-XYZ"), "identyfikator RMA obowiązkowy"),
        ("kolizja z reklamacją", reuse_complaint, "identyfikator RMA jednoznacznie"),
    ]
    results = [(name, _mutate_handoff(out, p, mutate, fragment)) for name, mutate, fragment in cases]
    return all(ok for _, ok in results), "; ".join(f"{name}={ok}" for name, ok in results)


def t_fr01(base):
    """Alokacja FR-01 w generatorze = niezależna implementacja walidatora; przykład z Model BI (20 zł na 100 i 100 zł -> 10/10)."""
    import random
    import export_contract
    rnd = random.Random(7)
    same = all(export_contract.allocate_largest_remainder(t, w) == verify_contract._fr01(t, w)
               for t, w in ((rnd.randint(0, 50000), [rnd.randint(0, 90000) for _ in range(rnd.randint(1, 6))]) for _ in range(20000)))
    ex = export_contract.allocate_largest_remainder(2000, [10000, 10000]) == [1000, 1000]
    return same and ex, f"20 000 losowych przypadków zgodnych={same}, przykład kontrolny={ex}"


def t_def13(base):
    """DEF-GB10-13 (M01, M03 z raportu QA i dodatkowe): mutacje pliku kosztów dla GB-11 muszą oblać walidację."""
    out = gen(base, "def13")
    p = os.path.join(out, "przekazanie", "GB-11_koszty_sku.csv")
    first_true = lambda r: r["has_receipts"] == "true" and not r["sku_code"].startswith("SKU-")
    missing = lambda r: r["has_receipts"] == "false"

    def drop_sku(h, data):
        sku = next(r for r in data if first_true(r))["sku_code"]
        data[:] = [r for r in data if r["sku_code"] != sku]

    def dup_row(h, data):
        data.append(dict(next(r for r in data if first_true(r))))

    def unknown_sku(h, data):
        data.append(dict(next(r for r in data if first_true(r)), sku_code="QA-UNKNOWN-SKU"))

    def drop_missing_flag(h, data):
        sku = next(r for r in data if missing(r))["sku_code"]
        data[:] = [r for r in data if r["sku_code"] != sku]

    cases = [
        ("M01 koszt ujemny", lambda h, d: _change_first(d, first_true, unit_cost_net_pln="-99.99"), "koszty SKU: flaga"),
        ("koszt zerowy", lambda h, d: _change_first(d, first_true, unit_cost_net_pln="0.00"), "koszty SKU: flaga"),
        ("koszt zmieniony na 0,01", lambda h, d: _change_first(d, first_true, unit_cost_net_pln="0.01"), "koszty SKU względem historii"),
        ("M03 usunięta historia SKU", drop_sku, "koszty SKU względem historii"),
        ("duplikat klucza", dup_row, "koszty SKU: klucz"),
        ("nieznane SKU", unknown_sku, "koszty SKU: klucz"),
        ("zła flaga", lambda h, d: _change_first(d, first_true, has_receipts="yes"), "koszty SKU: flaga"),
        ("zła data", lambda h, d: _change_first(d, first_true, valid_from="2025-13-40"), "koszty SKU: flaga"),
        ("koszt przy braku przyjęć", lambda h, d: _change_first(d, missing, unit_cost_net_pln="10.00"), "koszty SKU: flaga"),
        ("usunięte SKU MISSING_COST", drop_missing_flag, "koszty SKU względem historii"),
    ]
    results = [(name, _mutate_handoff(out, p, mutate, fragment)) for name, mutate, fragment in cases]
    return all(ok for _, ok in results), "; ".join(f"{name}={ok}" for name, ok in results)


def t_def14(base):
    """DEF-GB10-14 (M02 z raportu QA): ziarno w manifeście dostawy null, tekst, inna liczba, bool albo brak klucza."""
    out = gen(base, "def14")
    d0 = os.path.join(out, "dostawy", sorted(os.listdir(os.path.join(out, "dostawy")))[0])
    mp = os.path.join(d0, "manifest.json")
    original = open(mp, "rb").read()
    results = []
    for name, val in (("null", None), ("tekst", "20261201"), ("inna liczba", 20261202), ("bool", True), ("brak klucza", KeyError)):
        try:
            m = json.loads(original)
            if val is KeyError:
                del m["seed"]
            else:
                m["seed"] = val
            json.dump(m, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
            results.append((name, _fails(out, "manifest z \"synthetic\"")))
        finally:
            open(mp, "wb").write(original)
    return all(ok for _, ok in results), "; ".join(f"{name}={ok}" for name, ok in results)


def _with_mutation(paths, mutate, check_fn):
    """Przywróć dokładne bajty wszystkich plików po każdej mutacji."""
    originals = {}
    for path in paths:
        with open(path, "rb") as f:
            originals[path] = f.read()
    try:
        mutate()
        return check_fn()
    finally:
        for path, content in originals.items():
            with open(path, "wb") as f:
                f.write(content)


def _cost_path(out):
    return os.path.join(out, "przekazanie", "GB-11_koszty_sku.csv")


def _fail_detail(out, fragment, detail):
    rep, _ = verify_contract.run(out)
    return any(not ok and fragment in desc and detail in msg for _, desc, ok, msg in rep.rows)


def t_def15(base):
    """Zduplikowany nagłówek i nadmiarowe pole odrzucane przed parsowaniem pandas."""
    out = gen(base, "def15")
    p = _cost_path(out)
    h, data = rows(p)

    def duplicate_header():
        with open(p, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(h + ["unit_cost_net_pln"])
            w.writerows([[r[k] for k in h] + ["-99.99"] for r in data])

    def extra_field():
        with open(p, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(h)
            w.writerow([data[0][k] for k in h] + ["-99.99"])
            w.writerows([[r[k] for k in h] for r in data[1:]])

    results = []
    for name, mutate, detail in [("duplikat kolumny", duplicate_header, "zduplikowane kolumny"),
                                 ("nadmiarowe pole", extra_field, "pól zamiast")]:
        results.append((name, _with_mutation([p], mutate,
                        lambda: _fail_detail(out, "GB-11_koszty_sku.csv: plik", detail))))
    return all(ok for _, ok in results), "; ".join(f"{n}={ok}" for n, ok in results)


def t_def16(base):
    """Integralność obu wzorców i walidacja kluczy nawet po przeliczeniu manifestu."""
    out = gen(base, "def16")
    model_dir = os.path.join(out, "model_wewnetrzny")
    hist = os.path.join(model_dir, "erp_cost_history.csv")
    skus = os.path.join(model_dir, "skus.csv")
    manifest = os.path.join(model_dir, "manifest.json")
    handoff = _cost_path(out)

    def change_manifest(change):
        with open(manifest, encoding="utf-8") as f:
            m = json.load(f)
        change(m)
        with open(manifest, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=2)

    def update_hash_and_count(path):
        with open(path, "rb") as f:
            raw = f.read()
        name = os.path.basename(path)

        def change(m):
            m["sha256"][name] = hashlib.sha256(raw).hexdigest()
            m["row_counts"][name] = len(rows(path)[1])

        change_manifest(change)

    def duplicate_history(rehash=False):
        h, data = rows(hist)
        write(hist, h, data + [data[0]])
        if rehash:
            update_hash_and_count(hist)

    def coordinated_change():
        h, data = rows(hist)
        row = data[0]
        code = next(r["sku_code"] for r in rows(skus)[1] if r["sku_id"] == row["sku_id"])
        hh, hand = rows(handoff)
        target = next(r for r in hand if r["sku_code"] == code and r["valid_from"] == row["valid_from"])
        changed = "0.01" if row["unit_cost_net"] != "0.01" else "0.02"
        row["unit_cost_net"] = target["unit_cost_net_pln"] = changed
        write(hist, h, data)
        write(handoff, hh, hand)

    def changed_sku():
        h, data = rows(skus)
        data[0]["variant_name"] += "-QA"
        write(skus, h, data)

    def unknown_reference():
        h, data = rows(hist)
        data[0]["sku_id"] = "QA-UNKNOWN-ID"
        write(hist, h, data)
        update_hash_and_count(hist)

    def duplicate_sku_id():
        h, data = rows(skus)
        data[1]["sku_id"] = data[0]["sku_id"]
        write(skus, h, data)
        update_hash_and_count(skus)

    cases = [
        ("duplikat historii, stary SHA", duplicate_history, "erp_cost_history.csv: integralność", "SHA-256"),
        ("zmiana historii i przekazania", coordinated_change, "erp_cost_history.csv: integralność", "SHA-256"),
        ("zmiana katalogu SKU", changed_sku, "skus.csv: integralność", "SHA-256"),
        ("błędna liczność historii", lambda: change_manifest(
            lambda m: m["row_counts"].__setitem__("erp_cost_history.csv", 0)),
         "erp_cost_history.csv: integralność", "liczność z manifestu"),
        ("duplikat historii, nowy SHA", lambda: duplicate_history(True), "klucze wzorca kosztów", "duplikaty kosztów: 2"),
        ("nieznany sku_id, nowy SHA", unknown_reference, "klucze wzorca kosztów", "QA-UNKNOWN-ID"),
        ("duplikat sku_id, nowy SHA", duplicate_sku_id, "klucze wzorca kosztów", "błędne klucze SKU: True"),
    ]
    results = []
    for name, mutate, fragment, detail in cases:
        results.append((name, _with_mutation([hist, skus, manifest, handoff], mutate,
                        lambda: _fail_detail(out, fragment, detail))))
    return all(ok for _, ok in results), "; ".join(f"{n}={ok}" for n, ok in results)


def t_def17(base):
    """Uszkodzone wejście kończy się kodem 1 i raportem, a nie tracebackiem."""
    out = gen(base, "def17")
    p = _cost_path(out)
    model = os.path.join(out, "model_wewnetrzny")
    hist = os.path.join(model, "erp_cost_history.csv")
    manifest = os.path.join(model, "manifest.json")
    day = sorted(os.listdir(os.path.join(out, "dostawy")))[0]
    delivery = os.path.join(out, "dostawy", day, "manifest.json")
    report = os.path.join(base, "def17_report.md")

    def remove_column(col):
        h, data = rows(p)
        h.remove(col)
        write(p, h, [{k: r[k] for k in h} for r in data])

    def broken_parameters():
        with open(manifest, encoding="utf-8") as f:
            m = json.load(f)
        m["parameters"] = ["invalid"]
        with open(manifest, "w", encoding="utf-8") as f:
            json.dump(m, f)

    def broken_json(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write("{invalid json")

    def cli_fails(fragment):
        if os.path.exists(report):
            os.remove(report)
        with contextlib.redirect_stdout(io.StringIO()):
            rc = verify_contract.main([out, "--raport", report])
        if rc != 1 or not os.path.isfile(report):
            return False
        with open(report, encoding="utf-8") as f:
            return any(fragment in line and "✘" in line for line in f)

    cases = [
        ("brak has_receipts", lambda: remove_column("has_receipts"), "GB-11_koszty_sku.csv: plik"),
        ("brak sku_code", lambda: remove_column("sku_code"), "GB-11_koszty_sku.csv: plik"),
        ("brak pliku przekazania", lambda: os.remove(p), "GB-11_koszty_sku.csv: plik"),
        ("brak historii", lambda: os.remove(hist), "erp_cost_history.csv: integralność"),
        ("brak manifestu modelu", lambda: os.remove(manifest), "manifest modelu wewnętrznego"),
        ("parametry nie są obiektem", broken_parameters, "manifest modelu wewnętrznego"),
        ("błędny JSON modelu", lambda: broken_json(manifest), "manifest modelu wewnętrznego"),
        ("błędny JSON dostawy", lambda: broken_json(delivery), 'manifest z "synthetic"'),
    ]
    results = []
    for name, mutate, fragment in cases:
        results.append((name, _with_mutation([p, hist, manifest, delivery], mutate,
                        lambda: cli_fails(fragment))))
    return all(ok for _, ok in results), "; ".join(f"{n}={ok}" for n, ok in results)


def t_customer_ref(base):
    out = gen(base, "gb14_marketplace")
    day = os.path.join(out, "dostawy", min(os.listdir(os.path.join(out, "dostawy"))))
    path = os.path.join(day, "marketplace", "orders.csv")
    header, data = rows(path)
    refs = {r["customer_ref"] for r in rows(os.path.join(day, "marketplace", "customers.csv"))[1]}
    cases = [r for r in data if r["order_number"].startswith("ERR-MP-")]
    assert cases and all(r["customer_ref"] and r["customer_ref"] in refs for r in cases)
    key = "ERR-MP-RZ07-001"
    next(r for r in cases if r["order_number"] == key)["customer_ref"] = ""
    write(path, header, data)
    remanifest(day)
    rep, result = verify_contract.run(out)
    found = ("marketplace", "orders.csv", key, "T-03") in result["observed_set"]
    return found and bool(rep.failed), "Brak customer_ref w przypadku B/RZ wykryty jako T-03"


TESTS = [("dane czyste: wszystkie kontrole zaliczone", t_clean),
         ("GB-14: wymagany klient marketplace", t_customer_ref),
         ("DEF-01/02: korekty płatności GB-12 (FR-01, kwoty dodatnie)", t_def01_02),
         ("DEF-03: RZ-07 na stanie skumulowanym po dostawie przyrostowej", t_def03),
         ("DEF-04: RZ-02 bez przypadków kontrolnych = niezaliczone", t_def04),
         ("DEF-05: niestandardowy okres 2026-09-01..2026-09-30", t_def05),
         ("DEF-06: kwoty i ilości korekt sprawdzane na poziomie pozycji", t_def06),
         ("DEF-07: braki w plikach dla GB-11 i GB-12 wykrywane", t_def07),
         ("DEF-08: komplet pozycji bezpłatnych bez korekty", t_def08),
         ("DEF-09: korekty tylko w horyzoncie dostaw", t_def09),
         ("DEF-10: typy spraw i pola zależne GB-12", t_def10),
         ("DEF-11: zgodność zamówień i pól logistycznych GB-11", t_def11),
         ("DEF-12: obowiązkowość, format i unikalność RMA", t_def12),
         ("DEF-GB10-13: walidacja pliku kosztów dla GB-11 (M01, M03 i pokrewne)", t_def13),
         ("DEF-GB10-14: ziarno w manifeście dostawy (M02 i pokrewne)", t_def14),
         ("DEF-GB10-15: niejednoznaczny nagłówek i rekord CSV", t_def15),
         ("DEF-GB10-16: integralność i klucze wzorca kosztów", t_def16),
         ("DEF-GB10-17: kontrolowane odrzucanie uszkodzonego wejścia", t_def17),
         ("FR-01: alokacja rabatu koszyka (generator = walidator)", t_fr01),
         ("T-06: zmieniony plik bez przeliczenia manifestu", t_t06)]


def main():
    base = tempfile.mkdtemp(prefix="gb10_reg_")
    ok_all = True
    try:
        for name, fn in TESTS:
            try:
                ok, det = fn(base)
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
