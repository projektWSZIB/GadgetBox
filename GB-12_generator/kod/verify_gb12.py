#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GB-12 – walidator dostaw RMA i planu wg kontraktu źródeł (GB-09, etap 5) i powiązań z GB-10.

Odtwarza to, co zrobi import (GB-16): pola, typy i klucze (T-xx), reguły biznesowe (B-02, B-03, B-06,
B-10, B-11) i rozbieżności (RZ-04, RZ-08). Wykryte błędy muszą się równać `control_cases.csv`;
poza nimi dane mają być czyste. Sprawdza też spójność z GB-10 (zamówienia, pozycje, ilości, sprawy
i korekty z przekazania), numery seryjne wg reguły GB-11, przyrosty, historię statusów, kwoty
w pliku śledzenia oraz plan (wersje, okres, niezależność od sprzedaży).

Użycie:
    python verify_gb12.py --gb10 <katalog GB-10> --out <katalog GB-12> [--gb11 <katalog dostaw GB-11>] [--raport plik.md]
Kod wyjścia 0 = wszystkie kontrole zaliczone.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generate_rma as G  # noqa: E402  (stałe słowników, reguła numerów GB-11, plan z konfiguracji)

KOD, TXT, INT, KW, DATA, CZAS, FLAGA = "kod", "tekst", "liczba", "kwota", "data", "czas", "flaga"
SPEC = {
    "rma/cases.csv": [("case_number", KOD, 1), ("channel_code", KOD, 1), ("order_number", KOD, 1), ("case_type", KOD, 1),
                      ("source_type_code", KOD, 1), ("reported_at", CZAS, 1), ("contact_name", TXT, 0),
                      ("contact_email", TXT, 0), ("contact_phone", TXT, 0), ("description", TXT, 0)],
    "rma/case_lines.csv": [("channel_code", KOD, 1), ("case_number", KOD, 1), ("line_no", INT, 1), ("order_line_no", INT, 1),
                           ("quantity", INT, 1), ("serial_number", KOD, 0), ("reported_reason_code", KOD, 0),
                           ("verified_reason_code", KOD, 0), ("resolution_code", KOD, 0), ("fulfilment_method", KOD, 1),
                           ("reported_on", DATA, 1), ("verified_on", DATA, 0), ("decided_on", DATA, 0),
                           ("returned_to_sale_on", DATA, 0), ("correction_net_pln", KW, 0)],
    "rma/case_status_history.csv": [("channel_code", KOD, 1), ("case_number", KOD, 1), ("status_code", KOD, 1), ("changed_at", CZAS, 1)],
    "rma/reason_codes.csv": [("source_system", KOD, 1), ("source_code", KOD, 1), ("reason_code", KOD, 1), ("reason_name", TXT, 1),
                             ("is_quality", FLAGA, 1)],
    "plan/sales_plan.csv": [("plan_month", DATA, 1), ("channel_code", KOD, 0), ("plan_version", KOD, 1), ("net_plan_pln", KW, 1)],
}
KEYS = {"rma/cases.csv": ["channel_code", "case_number"], "rma/case_lines.csv": ["channel_code", "case_number", "line_no"],
        "rma/case_status_history.csv": ["channel_code", "case_number", "status_code", "changed_at"],
        "rma/reason_codes.csv": ["source_system", "source_code"], "plan/sales_plan.csv": ["plan_month", "channel_code", "plan_version"]}
CASE_TYPES = {"withdrawal", "complaint", "payment_correction"}
FULFIL = {"bank_transfer", "exchange_order", "repair", "none"}
RESOLUTION = {"refund", "replacement", "repair", "rejected", ""}
STATUSES = ["reported", "received", "in_verification", "decided", "closed"]
CHANNELS = {"SHOP", "MARKETPLACE"}
CONTROL_COLS = ["source_system", "file", "record_key", "expected_code", "description"]
EXPECT_FULFIL = {"refund": "bank_transfer", "replacement": "exchange_order", "repair": "repair", "rejected": "none", "": "none"}


def type_ok(v, t):
    if t == KOD:
        return re.fullmatch(r"[A-Za-z0-9_/\-]{1,40}", v) is not None
    if t == TXT:
        return len(v) <= 200
    if t == INT:
        return re.fullmatch(r"-?\d+", v) is not None
    if t == KW:
        return re.fullmatch(r"-?\d+\.\d{2}", v) is not None
    if t == FLAGA:
        return v in ("true", "false")
    if t == DATA:
        try:
            return re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) is not None and bool(dt.date.fromisoformat(v))
        except ValueError:
            return False
    try:
        return re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}", v) is not None and bool(dt.datetime.fromisoformat(v))
    except ValueError:
        return False


def read_csv(p):
    with open(p, encoding="utf-8", newline="") as f:
        r = csv.DictReader(f, strict=True)
        fields = r.fieldnames or []
        if not fields or len(fields) != len(set(fields)):
            raise ValueError(f"{p}: brak lub duplikat kolumny w nagłówku CSV")
        data = list(r)
        if any(None in row or None in row.values() for row in data):
            raise ValueError(f"{p}: liczba pól w rekordzie niezgodna z nagłówkiem CSV")
        return fields, data


class Report:
    def __init__(self):
        self.rows = []

    def add(self, grp, desc, ok, detail=""):
        self.rows.append((grp, desc, bool(ok), str(detail)))

    @property
    def failed(self):
        return [r for r in self.rows if not r[2]]


def key_of(row, file):
    return "|".join(str(row.get(k, "")) for k in KEYS[file])


def check_snapshot(g, cum, status_rows, day, sold, order_lines, observed, qty_bad, reason_bad, orphan_bad, state_bad):
    """Reguły GB-09 na stanie po KAŻDYM dniu dostawy (R-08)."""
    cases, lines, reasons, plan = cum["rma/cases.csv"], cum["rma/case_lines.csv"], cum["rma/reason_codes.csv"], cum["plan/sales_plan.csv"]
    mapped = {(r["source_system"], r["source_code"]) for r in reasons.values()}
    case_of = {(r["channel_code"], r["case_number"]): r for r in cases.values()}
    wd_sum = defaultdict(list)
    clean_refunds = defaultdict(int)
    clean_serials = Counter()
    for k, l in lines.items():
        c = case_of.get((l["channel_code"], l["case_number"]))
        src = "rma"
        if c is None:
            if "ERR-" not in k:
                orphan_bad.append((day, "case_lines.csv", k))
            continue
        ol = (l["channel_code"], c["order_number"], int(l["order_line_no"]))
        if (c["channel_code"], c["order_number"]) not in g.orders or ol not in order_lines:
            observed.add((src, "case_lines.csv", k, "B-10"))
            continue
        if "ERR-" not in k:
            q = int(l["quantity"])
            if l["resolution_code"] == "refund":
                clean_refunds[ol] += q
                if l["serial_number"]:
                    clean_serials[l["serial_number"]] += 1
            if q <= 0 or q > int(g.lines[ol]["quantity"]):
                qty_bad.append((day, k, q))
            if c["case_type"] != "payment_correction" and (l["verified_on"] or l["resolution_code"]) and not l["verified_reason_code"]:
                reason_bad.append((day, k))
            # Chronologia i sposób realizacji na każdej wersji, nie tylko końcowej.
            rep_d = dt.datetime.fromisoformat(c["reported_at"]).astimezone(G.TZ).date().isoformat()
            res = l["resolution_code"]
            if (l["reported_on"] != rep_d or bool(res) != bool(l["decided_on"])
                or (l["decided_on"] and l["decided_on"] < l["reported_on"])
                or (l["verified_on"] and l["verified_on"] < l["reported_on"])
                or (l["verified_on"] and l["decided_on"] and l["decided_on"] < l["verified_on"])
                or EXPECT_FULFIL.get(res) != l["fulfilment_method"]
                or (c["case_type"] != "payment_correction" and l["correction_net_pln"])
                or (c["case_type"] == "payment_correction" and
                    (not l["correction_net_pln"] or G.gr(l["correction_net_pln"]) <= 0 or res != "refund"
                     or not l["decided_on"] or l["returned_to_sale_on"]))
                or (l["returned_to_sale_on"] and (res != "refund" or l["returned_to_sale_on"] < l["reported_on"]))):
                state_bad.append((day, k))
            ol_serial = g.offer_sku.get((ol[0], g.lines[ol]["offer_code"]))
            sn = l["serial_number"]
            if c["case_type"] == "payment_correction":
                if sn:
                    state_bad.append((day, k, "korekta z numerem seryjnym"))
            elif ol_serial in g.serial_skus:
                if not sn or sn not in g.serials.get(ol, ()) or q != 1:
                    state_bad.append((day, k, "numer seryjny"))
            elif sn:
                state_bad.append((day, k, "numer seryjny"))
        if l["resolution_code"] not in RESOLUTION:
            observed.add((src, "case_lines.csv", k, "B-06"))
        for rc in (l["reported_reason_code"], l["verified_reason_code"]):
            if rc and (G.SRC_SYSTEM.get(l["channel_code"]), rc) not in mapped:
                observed.add((src, "case_lines.csv", k, "RZ-04"))
        if c["case_type"] == "withdrawal" and l["resolution_code"] != "rejected":
            wd_sum[ol].append((k, int(l["quantity"])))
    for ol, count in clean_refunds.items():
        if count > int(g.lines[ol]["quantity"]):
            qty_bad.append((day, ol, count, "suma refundacji"))
    for sn, count in clean_serials.items():
        if count > 1:
            state_bad.append((day, sn, "powtórzona refundacja seryjna"))
    for ol, items in wd_sum.items():
        if sum(q for _, q in items) > sold.get(ol, int(g.lines[ol]["quantity"])):
            for k, _ in items:
                observed.add(("rma", "case_lines.csv", k, "B-03"))
    for k, c in cases.items():
        if (c["channel_code"], c["order_number"]) not in g.orders:
            observed.add(("rma", "cases.csv", k, "B-10"))
    for r in status_rows:
        if "ERR-" not in r["case_number"] and (r["channel_code"], r["case_number"]) not in case_of:
            orphan_bad.append((day, "case_status_history.csv", key_of(r, "rma/case_status_history.csv")))
        if r["status_code"] not in STATUSES:
            observed.add(("rma", "case_status_history.csv", key_of(r, "rma/case_status_history.csv"), "B-02"))
    for k, p in plan.items():
        if not p["plan_month"].endswith("-01") or p["channel_code"] not in CHANNELS | {""}:
            observed.add(("plan", "sales_plan.csv", k, "B-11"))


def run(gb10, out, gb11=None, plan_config=None):
    """Błąd struktury/wejścia zwraca wynik FAIL i umożliwia zapis raportu."""
    rep = Report()
    try:
        return _run(rep, gb10, out, gb11, plan_config)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, csv.Error) as e:
        rep.add("Struktura / wejście", "Nieprawidłowa struktura danych lub metadanych (DEF-GB12-07/08)", False, f"{type(e).__name__}: {e}")
        return rep, dict(days=[], cases=0, lines=0, types={}, partial=0, serial=0, plan=0,
                         expected=0, observed=0, expected_set=set(), observed_set=set())


def _run(rep, gb10, out, gb11=None, plan_config=None):
    g = G.GB10(gb10, gb11)
    params = json.load(open(os.path.join(out, "parametry.json"), encoding="utf-8"))
    seed, version = params.get("seed"), params.get("generator_version")
    rep.add("Wejście", "parametry: generator GB-12, ziarno całkowite, źródło numerów seryjnych",
            params.get("generator") == "GB-12" and type(seed) is int
            and (params.get("serial_source") != "GB-11" or gb11 is not None),
            "Dane utworzone z --gb11 należy walidować również z --gb11")
    rep.add("Wejście", "parametry.json: odciski plików GB-10 zgodne z wejściem użytym do walidacji (te same dostawy i przekazanie)",
            params.get("gb10", {}).get("fingerprints") == g.fingerprints, f"GB-10 {g.version}, plików: {len(g.fingerprints)}")
    days = sorted(os.listdir(os.path.join(out, "dostawy")))
    rep.add("Dostawa", "dni dostaw GB-12 = dni dostaw GB-10 (ten sam horyzont i okna przyrostów)", days == g.days, days)
    horizon = dt.date.fromisoformat(days[-1])

    observed = set()
    cum = {f: {} for f in SPEC}            # upsert po kluczu; historia statusów: dopisywanie
    status_rows = []
    first_seen = {}                         # (plik, klucz) -> indeks dostawy
    line_versions = defaultdict(list)       # klucz pozycji -> [(dzień, wiersz)]
    window_bad = []
    plan_deliveries = defaultdict(list)
    qty_bad, reason_bad, orphan_bad, state_bad = [], [], [], []
    sold = {(r["channel_code"], r["order_number"], int(r["line_no"])): int(r["quantity"]) for r in g.parcels}
    order_lines = set(g.lines)
    for i, day in enumerate(days):
        d = os.path.join(out, "dostawy", day)
        m = json.load(open(os.path.join(d, "manifest.json"), encoding="utf-8"))
        listed = G.manifest_entries(m)
        actual = sorted(os.path.relpath(os.path.join(r, n), d).replace(os.sep, "/") for r, _, ns in os.walk(d) for n in ns if n != "manifest.json")
        bad = []
        for p in actual:
            raw = open(os.path.join(d, p), "rb").read()
            f = listed.get(p)
            if f is None or f["sha256"] != hashlib.sha256(raw).hexdigest() or type(f["rows"]) is not int or f["rows"] != max(raw.count(b"\n") - 1, 0):
                bad.append(p)
        bad += sorted(set(listed) - set(actual))
        rep.add("Dostawa", f"{day}: manifest z \"synthetic\": true, generatorem GB-12, wersją i ziarnem (liczba całkowita) zgodnymi z parametry.json, "
                           f"dniem danych; wiersze i SHA-256 plików zgodne (T-06/T-07)",
                m.get("synthetic") is True and m.get("generator") == "GB-12" and m.get("generator_version") == version
                and type(m.get("seed")) is int and m.get("seed") == seed and m.get("data_day") == day and not bad,
                f"plików: {len(listed)}, niezgodne: {bad[:3]}")
        lo = dt.date.fromisoformat(days[i - 1]) if i else None
        hi = dt.date.fromisoformat(day)
        for file, spec in SPEC.items():
            p = os.path.join(d, file)
            if not os.path.exists(p):
                rep.add("Pliki", f"{day}/{file} istnieje", False, "brak")
                continue
            hdr, rows = read_csv(p)
            names = [c for c, _, _ in spec]
            if sorted(hdr) != sorted(names):
                rep.add("Pliki", f"{day}/{file}: kolumny zgodne z kontraktem", False, f"brak {sorted(set(names) - set(hdr))}, nadmiar {sorted(set(hdr) - set(names))}")
                observed.add((file.split("/")[0], os.path.basename(file), "*", "T-01"))
                continue
            src, fn = file.split("/")
            good = []
            for r in rows:
                k = key_of(r, file)
                code = None
                for c, t, req in spec:
                    if req and r[c] == "":
                        code = "T-03"
                        break
                    if r[c] != "" and not type_ok(r[c], t):
                        code = "T-02"
                        break
                if code is None and file == "rma/cases.csv" and r["case_type"] not in CASE_TYPES:
                    code = "T-05"
                if code is None and file == "rma/case_lines.csv" and r["fulfilment_method"] not in FULFIL:
                    code = "T-05"
                if code:
                    observed.add((src, fn, k, code))
                else:
                    good.append(r)
            cnt = defaultdict(list)
            for r in good:
                cnt[key_of(r, file)].append(r)
            kept = []
            for k, rs in cnt.items():
                if len(rs) > 1:
                    distinct = {tuple(sorted(x.items())) for x in rs}
                    observed.add((src, fn, k, "T-04" if len(distinct) > 1 else "RZ-08"))
                    if len(distinct) > 1:
                        continue
                kept.append(rs[0])
            for r in kept:
                k = key_of(r, file)
                first_seen.setdefault((file, k), i)
                if file == "rma/case_status_history.csv":
                    status_rows.append(r)
                    t = dt.datetime.fromisoformat(r["changed_at"]).astimezone(G.TZ).date()
                    if t > hi or (lo and t <= lo):
                        window_bad.append((day, k))
                else:
                    cum[file][k] = r
                if file == "plan/sales_plan.csv" and not r["plan_version"].startswith("ERR-"):
                    plan_deliveries[k].append(day)
                if file == "rma/case_lines.csv":
                    line_versions[k].append((day, r))
                    for c in ("reported_on", "verified_on", "decided_on", "returned_to_sale_on"):
                        if r[c] and type_ok(r[c], DATA) and dt.date.fromisoformat(r[c]) > hi:
                            window_bad.append((day, k, c))
                if file == "rma/cases.csv":
                    t = dt.datetime.fromisoformat(r["reported_at"]).astimezone(G.TZ).date()
                    if t > hi or (lo and t <= lo):
                        window_bad.append((day, k))
        check_snapshot(g, cum, status_rows, day, sold, order_lines, observed, qty_bad, reason_bad, orphan_bad, state_bad)
    rep.add("Przyrost (R-08)", "sprawy i statusy są w dostawie okna, w którym powstały; pozycje nie zawierają dat późniejszych niż dzień dostawy",
            not window_bad, window_bad[:4])
    changed_only = all(a[1] != b[1] for v in line_versions.values() for a, b in zip(v, v[1:]))
    n_upd = sum(1 for v in line_versions.values() if len(v) > 1)
    rep.add("Przyrost (R-08)", "pozycja sprawy pojawia się w kolejnej dostawie tylko wtedy, gdy zmienił się jej stan (np. rozstrzygnięcie)",
            changed_only and (n_upd > 0 or len(days) < 2), f"pozycji zaktualizowanych w późniejszych dostawach: {n_upd}")

    # stan końcowy jest nadal używany do porównania raportów i przekazania.
    cases, lines, reasons, plan = (cum[f] for f in ("rma/cases.csv", "rma/case_lines.csv", "rma/reason_codes.csv", "plan/sales_plan.csv"))
    case_of = {(r["channel_code"], r["case_number"]): r for r in cases.values()}
    rep.add("Przyrost (R-08)", "DEF-GB12-02: każda ilość dodatnia, nie większa od ilości pozycji; limit refundacji w każdej dostawie", not qty_bad, qty_bad[:5])
    rep.add("Przyrost (R-08)", "DEF-GB12-03: każda wersja pozycji ma spójne daty, rozstrzygnięcie, metodę, kwotę i numer seryjny", not state_bad, state_bad[:5])
    rep.add("Przyrost (R-08)", "DEF-GB12-04: pozycje i historia statusów posiadają sprawę w momencie dostawy", not orphan_bad, orphan_bad[:5])
    rep.add("Przyczyny (FR-OBS-06)", "DEF-GB12-06: po weryfikacji lub rozstrzygnięciu przyczyna zweryfikowana jest wypełniona (bez obowiązku dla korekty płatności)", not reason_bad, reason_bad[:5])

    # ---------------------------------------------------------- przypadki kontrolne
    expected = set()
    for src in ("rma", "plan"):
        p = os.path.join(out, "dostawy", days[0], src, "control_cases.csv")
        hdr, rows = read_csv(p)
        rep.add("Przypadki kontrolne", f"{src}/control_cases.csv ma kolumny {CONTROL_COLS}", hdr == CONTROL_COLS, hdr)
        expected |= {(r["source_system"], r["file"], r["record_key"], r["expected_code"]) for r in rows}
    rep.add("Przypadki kontrolne", f"każdy z {len(expected)} oczekiwanych błędów wykryty z właściwym kodem", expected <= observed, sorted(expected - observed)[:5])
    rep.add("Przypadki kontrolne", "poza przypadkami kontrolnymi dane są czyste (brak nieoczekiwanych błędów)", observed <= expected, sorted(observed - expected)[:5])
    need = {"rma": {"B-10", "B-03", "B-06", "B-02", "RZ-04", "T-02", "T-03", "T-04", "T-05", "RZ-08"}, "plan": {"B-11", "T-02", "T-03", "T-04"}}
    for src, codes in need.items():
        have = {c for s, _, _, c in expected if s == src}
        rep.add("Przypadki kontrolne", f"{src}: co najmniej jeden przypadek na kod {sorted(codes)} (INT-05: błędne powiązanie, ilość ponad sprzedaną, nieznany kod rozstrzygnięcia)",
                codes <= have, sorted(codes - have))
    kp = os.path.join(out, "kontrola", "wykaz_przypadkow_kontrolnych.csv")
    _, wyk = read_csv(kp)
    pii = [r for r in wyk if r["expected_code"] == "NFR-OBS-01"]
    pii_ok = all((c := cases.get(r["record_key"])) and c["contact_name"] and c["contact_email"] and c["contact_phone"]
                 and (c["contact_phone"] in c["description"] or c["contact_email"] in c["description"]) for r in pii)
    rep.add("Przypadki kontrolne", "wykaz celowych błędów zawiera wszystkie przypadki z control_cases oraz sprawy z danymi osobowymi w polach i w opisie (NFR-OBS-01)",
            {(r["source_system"], r["file"], r["record_key"], r["expected_code"]) for r in wyk if r["expected_code"] != "NFR-OBS-01"} == expected
            and len(pii) >= 1 and pii_ok, f"przypadków z danymi osobowymi: {len(pii)}")

    # ---------------------------------------------------------- spójność danych czystych
    clean = lambda k: "ERR-" not in k
    C = {k: v for k, v in cases.items() if clean(k)}
    L = {k: v for k, v in lines.items() if clean(k)}
    S = [r for r in status_rows if clean(r["case_number"])]
    lines_by_case = defaultdict(list)
    for k, l in L.items():
        lines_by_case[l["channel_code"], l["case_number"]].append(l)
    ck = {(c["channel_code"], c["case_number"]) for c in C.values()}
    rep.add("Sprawy", "każda sprawa ma co najmniej jedną pozycję, każda pozycja ma sprawę; line_no od 1 bez przerw",
            ck == set(lines_by_case) and all(sorted(int(x["line_no"]) for x in v) == list(range(1, len(v) + 1)) for v in lines_by_case.values()),
            f"spraw: {len(C)}, pozycji: {len(L)}")
    lines_by_case = {k: v for k, v in lines_by_case.items() if k in ck}
    types = Counter(c["case_type"] for c in C.values())
    rep.add("Sprawy", "RMA odróżnia zwrot (withdrawal) i reklamację (complaint); są też korekty płatności z GB-10",
            types["withdrawal"] > 0 and types["complaint"] > 0, dict(types))
    rep.add("Sprawy", "kod źródłowy rodzaju sprawy zgodny z kanałem i rodzajem (np. SHOP/ODSTAPIENIE, MARKETPLACE/RETURN)",
            all(c["source_type_code"] == G.SOURCE_TYPE.get(c["channel_code"], {}).get(c["case_type"]) for c in C.values()), "")
    bad_dates, bad_fulfil, bad_corr, bad_ret = [], [], [], []
    for (ch, num), ls in lines_by_case.items():
        c = case_of[ch, num]
        rep_d = dt.datetime.fromisoformat(c["reported_at"]).astimezone(G.TZ).date().isoformat()
        for l in ls:
            res = l["resolution_code"]
            if l["reported_on"] != rep_d or (bool(res) != bool(l["decided_on"])) \
                    or (l["decided_on"] and l["decided_on"] < l["reported_on"]) or (l["verified_on"] and l["verified_on"] < l["reported_on"]) \
                    or (l["verified_on"] and l["decided_on"] and l["decided_on"] < l["verified_on"]) \
                    or any(l[x] and l[x] > horizon.isoformat() for x in ("reported_on", "verified_on", "decided_on", "returned_to_sale_on")):
                bad_dates.append((num, l["line_no"]))
            if l["fulfilment_method"] != EXPECT_FULFIL.get(res):
                bad_fulfil.append((num, l["line_no"], res, l["fulfilment_method"]))
            if c["case_type"] == "payment_correction":
                if not (l["correction_net_pln"] and int(l["correction_net_pln"].replace(".", "")) > 0 and res == "refund" and l["decided_on"]) \
                        or l["returned_to_sale_on"]:
                    bad_corr.append((num, l["line_no"]))
            elif l["correction_net_pln"]:
                bad_corr.append((num, l["line_no"]))
            if l["returned_to_sale_on"] and (res != "refund" or l["returned_to_sale_on"] < l["reported_on"]):
                bad_ret.append((num, l["line_no"]))
    rep.add("Pozycje", "daty: reported_on = dzień zgłoszenia sprawy; decided_on tylko z rozstrzygnięciem i nie wcześniej niż zgłoszenie i weryfikacja; nic po horyzoncie dostaw",
            not bad_dates, bad_dates[:4])
    rep.add("Pozycje", "sposób realizacji zgodny z rozstrzygnięciem (refund→bank_transfer, replacement→exchange_order, repair→repair, odrzucona lub w toku→none)",
            not bad_fulfil, bad_fulfil[:4])
    rep.add("Pozycje", "correction_net_pln tylko przy korekcie płatności, dodatnia, z refund i decided_on; zwroty sztuk bez kwoty (liczy transformacja)",
            not bad_corr, bad_corr[:4])
    rep.add("Pozycje", "returned_to_sale_on tylko przy zwrocie pieniędzy, nie przy korekcie płatności, nie wcześniej niż zgłoszenie", not bad_ret, bad_ret[:4])

    # powiązanie ze sprzedażą, ilości, częściowe zwroty, okna czasowe
    deliv = {}
    for r in g.parcels:
        deliv[r["channel_code"], r["order_number"]] = r
    bad_link, late_wd, early = [], [], []
    refunded = defaultdict(int)
    partial = 0
    for (ch, num), ls in lines_by_case.items():
        c = case_of[ch, num]
        for l in ls:
            ol = (ch, c["order_number"], int(l["order_line_no"]))
            if ol not in order_lines:
                bad_link.append((num, l["line_no"]))
                continue
            q_sold = int(g.lines[ol]["quantity"])
            if int(l["quantity"]) < q_sold and c["case_type"] in ("withdrawal", "complaint"):
                partial += 1
            if l["resolution_code"] == "refund":
                refunded[ol] += int(l["quantity"])
            if c["case_type"] != "payment_correction":
                d = deliv.get((ch, c["order_number"]))
                if not d or not d["delivered_at"] or l["reported_on"] < d["delivered_at"][:10]:
                    early.append((num, l["line_no"]))
                elif c["case_type"] == "withdrawal" and (dt.date.fromisoformat(l["reported_on"]) - dt.date.fromisoformat(d["delivered_at"][:10])).days > 14:
                    late_wd.append((num, l["line_no"]))
    over = [ol for ol, q in refunded.items() if q > int(g.lines[ol]["quantity"])]
    rep.add("Powiązanie ze sprzedażą", "każda pozycja sprawy wskazuje istniejącą pozycję zamówienia GB-10; zwroty pieniędzy ze wszystkich spraw nie przekraczają sprzedanej ilości",
            not bad_link and not over, f"błędne powiązania: {bad_link[:3]}, przekroczenia: {over[:3]}")
    rep.add("Powiązanie ze sprzedażą", "zwrot i reklamacja zgłoszone po doręczeniu; odstąpienie najpóźniej 14 dni po doręczeniu",
            not early and not late_wd, f"przed doręczeniem: {early[:3]}, po 14 dniach: {late_wd[:3]}")
    rep.add("Powiązanie ze sprzedażą", "częściowe zwroty i reklamacje (ilość w sprawie mniejsza niż sprzedana) występują", partial > 0, f"pozycji częściowych: {partial}")

    # numery seryjne (reguła GB-11) i opcjonalnie rzeczywiste item_units GB-11
    bad_sn, dup_sn = [], []
    refunded_sn = Counter()
    n_sn = 0
    for (ch, num), ls in lines_by_case.items():
        c = case_of[ch, num]
        for l in ls:
            ol = (ch, c["order_number"], int(l["order_line_no"]))
            sku = g.offer_sku.get((ch, g.lines[ol]["offer_code"])) if ol in g.lines else None
            if c["case_type"] == "payment_correction":
                if l["serial_number"]:
                    bad_sn.append((num, l["line_no"], "korekta z numerem"))
                continue
            if sku in g.serial_skus:
                n_sn += 1
                if not l["serial_number"] or l["serial_number"] not in g.serials.get(ol, []) or l["quantity"] != "1":
                    bad_sn.append((num, l["line_no"], l["serial_number"]))
                if l["resolution_code"] == "refund":
                    refunded_sn[sku, l["serial_number"]] += 1
            elif l["serial_number"]:
                bad_sn.append((num, l["line_no"], "numer przy SKU bez numeru"))
    dup_sn = [k for k, v in refunded_sn.items() if v > 1]
    rep.add("Numery seryjne", "numer seryjny tylko dla smartwatchy, słuchawek, głośników i powerbanków (kategorie z GB-11), po 1 szt. na pozycję, "
                              "zgodny z regułą GB-11 dla tej pozycji zamówienia; kable i akcesoria bez numeru; zwrot pieniędzy za sztukę najwyżej raz",
            not bad_sn and not dup_sn and n_sn > 0, f"pozycji z numerem: {n_sn}, błędne: {bad_sn[:3]}, podwójny zwrot: {dup_sn[:3]}")
    if gb11:
        rep.add("Numery seryjne", "pełny eksport GB-11: numery seryjne istnieją dla tego samego zamówienia, pozycji i SKU (bez filtrowania po dacie z numeru)",
                not bad_sn and not dup_sn, f"pozycji RMA z numerem: {n_sn}; sztuk GB-11: {sum(map(len, g.serials.values()))}")

    # przekazanie GB-10 -> GB-12 (1:1) i zamówienia wymian
    ho = defaultdict(list)
    for r in g.handoff:
        ho[r["channel_code"], r["case_number"]].append(r)
    bad_ho = []
    for (ch, num), rows in ho.items():
        c = case_of.get((ch, num))
        ls = sorted(lines_by_case.get((ch, num), []), key=lambda x: int(x["order_line_no"]))
        rows = sorted(rows, key=lambda x: int(x["order_line_no"]))
        if not c or c["order_number"] != rows[0]["order_number"] or c["case_type"] != rows[0]["case_type"] or len(ls) != len(rows):
            bad_ho.append(num)
            continue
        for r, l in zip(rows, ls):
            if (l["order_line_no"], l["quantity"], l["resolution_code"], l["fulfilment_method"], l["reported_on"]) != \
                    (r["order_line_no"], r["quantity"], r["resolution_code"], r["fulfilment_method"], r["reported_on"]) \
                    or l["correction_net_pln"] != r["correction_net_pln"]:
                bad_ho.append((num, l["line_no"]))
    rep.add("Przekazanie z GB-10", "sprawy z GB-12_sprawy_do_wygenerowania.csv odtworzone 1:1 (korekty płatności z kwotą, reklamacje z wymianą: pozycja, ilość, rozstrzygnięcie, data)",
            not bad_ho, f"spraw w przekazaniu: {len(ho)}, niezgodne: {bad_ho[:4]}")
    ex_bad = []
    for (ch, num), o in g.orders.items():
        if o["order_type"] == "exchange":
            c = case_of.get((ch, o["rma_case_number"]))
            if not c or c["case_type"] != "complaint":
                ex_bad.append(num)
                continue
            dec = [l["decided_on"] for l in lines_by_case.get((ch, o["rma_case_number"]), [])]
            if not dec or any(not d or d > o["ordered_at"][:10] for d in dec):
                ex_bad.append(num)
    rep.add("Przekazanie z GB-10", "każde zamówienie wymiany z GB-10 ma reklamację o numerze rma_case_number, rozstrzygniętą nie później niż złożenie wymiany (B-07)",
            not ex_bad, f"niezgodne: {ex_bad[:4]}")

    # historia statusów
    hist = defaultdict(list)
    for r in S:
        hist[r["channel_code"], r["case_number"]].append(r)
    bad_st = []
    for key, c in ((k_, case_of[k_]) for k_ in ck):
        h = sorted(hist.get(key, []), key=lambda r: r["changed_at"])
        codes = [r["status_code"] for r in h]
        times = [dt.datetime.fromisoformat(r["changed_at"]) for r in h]
        ls = lines_by_case.get(key, [])
        all_decided = all(l["resolution_code"] for l in ls)
        dec_day = max((l["decided_on"] for l in ls), default="")
        ok = bool(h) and codes[0] == "reported" and h[0]["changed_at"] == c["reported_at"] \
            and set(codes) <= set(STATUSES) and codes == sorted(codes, key=STATUSES.index) and len(set(codes)) == len(codes) \
            and times == sorted(times) and (("decided" in codes) == all_decided) \
            and (not all_decided or next(dt.datetime.fromisoformat(r["changed_at"]).astimezone(G.TZ).date().isoformat()
                                         for r in h if r["status_code"] == "decided") == dec_day) \
            and ("closed" not in codes or "decided" in codes)
        if not ok:
            bad_st.append(key[1])
    rep.add("Statusy (FR-OBS-07)", "historia statusów: zaczyna się od reported w chwili zgłoszenia, kolejność reported → received → in_verification → decided → closed, "
                                   "decided tylko gdy wszystkie pozycje mają rozstrzygnięcie i w dniu decyzji",
            not bad_st, f"spraw: {len(ck)}, niezgodne: {bad_st[:4]}")
    two = sum(1 for l in L.values() if l["reported_reason_code"] and l["verified_reason_code"] and l["reported_reason_code"] != l["verified_reason_code"])
    rep.add("Przyczyny (FR-OBS-06)", "pozycje mają przyczynę zgłoszoną i zweryfikowaną (kody źródłowe z mapowaniem w reason_codes.csv); część różni się po weryfikacji",
            two > 0 and all(l["reported_reason_code"] for l in L.values()), f"pozycji z inną przyczyną zweryfikowaną: {two}")
    rk = Counter((r["source_system"], r["source_code"]) for r in reasons.values())
    rep.add("Przyczyny (FR-OBS-06)", "reason_codes.csv: klucz unikalny, oba kanały, flaga is_quality, przyczyny jakościowe i niejakościowe",
            all(v == 1 for v in rk.values()) and {s for s, _ in rk} == {"shop", "marketplace"}
            and {r["is_quality"] for r in reasons.values()} == {"true", "false"}, f"kodów: {len(rk)}")

    # plik śledzenia: niezależne przeliczenie oczekiwanej kwoty korekty (zaokrąglenie narastające, etap 4)
    trace_header, trace = read_csv(os.path.join(out, "przeglad", "sledzenie_spraw.csv"))
    refunds = sorted(((l["decided_on"], num, int(l["line_no"]), ch, l) for (ch, num), ls in lines_by_case.items() for l in ls
                      if l["resolution_code"] == "refund" and case_of[ch, num]["case_type"] != "payment_correction"))
    done = defaultdict(int)
    exp_tr = {}
    for dec, num, ln, ch, l in refunds:
        ol = (ch, case_of[ch, num]["order_number"], int(l["order_line_no"]))
        if ol not in g.lines or ol not in g.line_net:
            continue                       # błędne powiązanie zgłasza kontrola „Powiązanie ze sprzedażą”
        net, qty = g.line_net[ol], int(g.lines[ol]["quantity"])
        before, after = done[ol], done[ol] + int(l["quantity"])
        exp_tr[ch, num, str(ln)] = G.money((2 * net * after + qty) // (2 * qty) - (2 * net * before + qty) // (2 * qty))
        done[ol] = after
    expected_trace = {}
    for (ch, num), ls in lines_by_case.items():
        c = case_of[ch, num]
        for l in ls:
            key = (ch, num, l["line_no"])
            ol = (ch, c["order_number"], int(l["order_line_no"]))
            if ol not in g.lines or ol not in g.line_net:
                continue
            qty = sold.get(ol) or int(g.lines[ol]["quantity"])
            sku = g.offer_sku.get((ch, g.lines[ol]["offer_code"]), "")
            expected_trace[key] = dict(
                channel_code=ch, case_number=num, case_type=c["case_type"], line_no=l["line_no"],
                order_number=c["order_number"], order_line_no=l["order_line_no"], sku_code=sku,
                quantity_sold=str(qty), quantity_rma=l["quantity"], partial="true" if int(l["quantity"]) < qty else "false",
                serial_number=l["serial_number"], line_net_pln=G.money(g.line_net[ol]), resolution_code=l["resolution_code"],
                decided_on=l["decided_on"], expected_correction_net_pln=l["correction_net_pln"] if c["case_type"] == "payment_correction"
                else exp_tr.get(key, ""))
    actual_trace = {(r["channel_code"], r["case_number"], r["line_no"]): r for r in trace}
    fields = set(next(iter(expected_trace.values()))) if expected_trace else set()
    different = [k for k in set(expected_trace) | set(actual_trace) if expected_trace.get(k) != actual_trace.get(k)]
    rep.add("Śledzenie (recenzja)", "DEF-GB12-05: przeglad/sledzenie_spraw.csv ma dokładnie jeden rekord na pozycję RMA i wszystkie pola zgodne z GB-10/RMA, w tym kwoty korekt płatności i refundacji",
            len(trace) == len(actual_trace) == len(L) and set(trace_header) == fields and not different,
            f"wierszy: {len(trace)}, niezgodne klucze/pola: {sorted(different)[:3]}")
    for num, ch, order, ln, q, exp in (("3001", "SHOP", "SKL-000123", 2, 1, "90.00"), ("3002", "SHOP", "SKL-000125", 1, 1, "45.00")):
        if (ch, order) in g.orders:
            l = next((x for x in lines_by_case.get((ch, num), [])), None)
            got = exp_tr.get((ch, num, "1"))
            rep.add("Przykłady", f"sprawa {num}: {order} pozycja {ln}, zwrot {q} szt., korekta {exp} zł (przykład z etapów 4–5)",
                    l is not None and l["order_line_no"] == str(ln) and l["quantity"] == str(q) and got == exp, f"wyliczono: {got}")

    # plan
    P = {k: p for k, p in plan.items() if not p["plan_version"].startswith("ERR-") and p["plan_month"].endswith("-01") and p["channel_code"] in CHANNELS | {""}}
    cfg = json.load(open(plan_config or os.path.join(os.path.dirname(os.path.abspath(__file__)), "plan_config.json"), encoding="utf-8"))
    ref_rows = G.build_plan(seed, cfg)
    ref = {f"{r['plan_month']}|{r['channel_code']}|{r['plan_version']}": r["net_plan_pln"] for r in ref_rows}
    ref_days = {f"{r['plan_month']}|{r['channel_code']}|{r['plan_version']}": [r["_delivery"] if r["_delivery"] in days else days[0]] for r in ref_rows}
    rep.add("Plan (FR-07/R-08)", "plan: wersja znajduje się w wyznaczonej dostawie, bez powtórzeń",
            dict(plan_deliveries) == ref_days,
            sorted(k for k in set(plan_deliveries) | set(ref_days) if plan_deliveries.get(k) != ref_days.get(k))[:5])
    got = {k: p["net_plan_pln"] for k, p in P.items()}
    rep.add("Plan (FR-07)", "plan = wynik konfiguracji planu i ziarna (te same klucze i kwoty); generator nie czyta sprzedaży, więc plan nie jest wyliczony wstecz z wykonania",
            got == ref, f"wierszy: {len(got)}, różnice: {sorted(set(got.items()) ^ set(ref.items()))[:3]}")
    cover_bad = []
    for v in cfg["wersje"]:
        for mth in v["miesiace"]:
            for scope in v["cele_roczne_pln"]:
                if f"{mth}-01|{'' if scope == 'FIRMA' else scope}|{v['wersja']}" not in P:
                    cover_bad.append((v["wersja"], mth, scope))
    vers = {p["plan_version"] for p in P.values()}
    months = sorted({p["plan_month"][:7] for p in P.values()})
    rep.add("Plan (FR-07)", "plan miesięczny według kanału i dla całej firmy (pusty kanał), każda wersja kompletna dla swoich miesięcy, kwoty ≥ 0",
            not cover_bad and all(int(p["net_plan_pln"].replace(".", "")) >= 0 for p in P.values()),
            f"wersje: {sorted(vers)}, okres: {months[0] if months else '-'}…{months[-1] if months else '-'}, braki: {cover_bad[:3]}")
    gm = sorted({o["ordered_at"][:7] for o in g.orders.values()})
    by_v = defaultdict(set)
    for p in P.values():
        by_v[p["plan_version"]].add(p["plan_month"][:7])
    covered = set().union(*[by_v[v] for v in by_v if v.startswith("budzet-")]) if by_v else set()
    rep.add("Plan (FR-07)", "każdy miesiąc sprzedaży GB-10 ma plan budżetowy (porównanie wykonania z planem jest możliwe w całym okresie)",
            set(gm) <= covered, f"miesiące bez planu: {sorted(set(gm) - covered)[:4]}")
    pe = P.get("2026-10-01|SHOP|budzet-2026")
    rep.add("Przykłady", "plan SHOP, październik 2026, wersja budzet-2026 odczytany z dostawy (przykład do odbioru)", pe is not None,
            f"{pe['net_plan_pln'] if pe else 'brak'} zł")
    stats = dict(days=days, cases=len(C), lines=len(L), types=dict(types), partial=partial, serial=n_sn, plan=len(P),
                 expected=len(expected), observed=len(observed), observed_set=observed, expected_set=expected)
    return rep, stats


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--gb10", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--gb11")
    ap.add_argument("--raport")
    a = ap.parse_args(argv)
    rep, st = run(a.gb10, a.out, a.gb11)
    ok = len(rep.rows) - len(rep.failed)
    print(f"Kontrole: {ok}/{len(rep.rows)} zaliczonych")
    for grp, desc, o, det in rep.rows:
        print(("  OK   " if o else "  BŁĄD ") + f"[{grp}] {desc}" + (f"  → {det}" if (not o or grp in ("Przykłady", "Sprawy")) and det else ""))
    if a.raport:
        L = ["# GB-12: wynik walidacji dostaw RMA i planu", "",
             f"Dostawy: {', '.join(st['days'])}. Kontrole zaliczone: **{ok}/{len(rep.rows)}**.", "",
             f"Sprawy: {st['cases']} ({', '.join(f'{k} {v}' for k, v in sorted(st['types'].items()))}), pozycje: {st['lines']}, "
             f"częściowe: {st['partial']}, z numerem seryjnym: {st['serial']}; plan: {st['plan']} wierszy. "
             f"Przypadki kontrolne: oczekiwane {st['expected']}, wykryte {st['observed']}.", "",
             "| Grupa | Kontrola | Wynik | Szczegół |", "| --- | --- | --- | --- |"]
        for grp, desc, o, det in rep.rows:
            L.append(f"| {grp} | {desc} | {'✔' if o else '✘'} | {str(det).replace('|', '/')} |")
        with open(a.raport, "w", encoding="utf-8") as f:
            f.write("\n".join(L) + "\n")
    return 0 if not rep.failed else 1


if __name__ == "__main__":
    sys.exit(main())
