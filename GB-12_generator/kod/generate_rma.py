#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GB-12 – generator danych RMA (zwroty, reklamacje, korekty płatności) i planu sprzedaży GadgetBox.

Wejście: katalog wynikowy GB-10 (dostawy, przekazanie, model_wewnetrzny).
Wyjście (zgodne z kontraktem źródeł GB-09, etap 5, źródła `rma` i `plan`):

    dostawy/<dzień danych>/manifest.json
    dostawy/<dzień danych>/rma/   cases.csv, case_lines.csv, case_status_history.csv, reason_codes.csv, control_cases.csv
    dostawy/<dzień danych>/plan/  sales_plan.csv, control_cases.csv
    przeglad/                     sledzenie_spraw.csv (sprawa -> pozycja sprzedaży, oczekiwana kwota), przyklady.md
    kontrola/                     wykaz_przypadkow_kontrolnych.csv (błędy i dane osobowe do testu NFR-OBS-01)
    parametry.json                ziarno, wersja, odciski wejścia GB-10, liczności

Dni dostaw są takie same jak w GB-10. Dostawa zawiera sprawy zgłoszone w jej oknie oraz pozycje spraw,
których stan zmienił się w tym oknie (np. rozstrzygnięcie), a historia statusów jest tylko dopisywana.
Plan powstaje wyłącznie z konfiguracji (`plan_config.json`) i ziarna, bez czytania sprzedaży.

Użycie:
    python generate_rma.py --gb10 ../../GB-10_generator/dane_sample --out out/sample
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import random
import sys
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

GENERATOR_VERSION = "1.0.1"
DEFAULT_SEED = 20261201
TZ = ZoneInfo("Europe/Warsaw")
HERE = os.path.dirname(os.path.abspath(__file__))

# Kategorie z numerem seryjnym: smartwatche, słuchawki, głośniki, powerbanki (karta GB-12, K-12).
# Ta sama lista co w GB-11 (slowniki.json, serial_categories), więc numery wskazują te same sztuki.
SERIAL_CATEGORIES = {"SMW-01", "SMW-04", "LAD-03", "SLU-01", "SLU-02", "SLU-03", "SLU-04",
                     "GLO-01", "GLO-02", "GLO-03", "GLO-04"}

# Zamówienia przykładowe, które GB-11 (parcels.py, REFERENCE) dzieli na stałe paczki P1-P4:
# {(kanał, zamówienie): [(paczka, {pozycja: ilość})]}. Zgodność z GB-11 sprawdza CI (verify_gb12.py --gb11).
REFERENCE_PARCELS = {("SHOP", "SKL-000123"): [("P1", {1: 2}), ("P2", {2: 1})],
                     ("SHOP", "SKL-000125"): [("P3", {1: 1}), ("P4", {1: 1, 2: 1})]}

CASES = ["case_number", "channel_code", "order_number", "case_type", "source_type_code", "reported_at",
         "contact_name", "contact_email", "contact_phone", "description"]
LINES = ["channel_code", "case_number", "line_no", "order_line_no", "quantity", "serial_number",
         "reported_reason_code", "verified_reason_code", "resolution_code", "fulfilment_method",
         "reported_on", "verified_on", "decided_on", "returned_to_sale_on", "correction_net_pln"]
STATUS = ["channel_code", "case_number", "status_code", "changed_at"]
REASONS = ["source_system", "source_code", "reason_code", "reason_name", "is_quality"]
PLAN = ["plan_month", "channel_code", "plan_version", "net_plan_pln"]
CONTROL = ["source_system", "file", "record_key", "expected_code", "description"]

SOURCE_TYPE = {"SHOP": {"withdrawal": "ODSTAPIENIE", "complaint": "REKLAMACJA", "payment_correction": "KOREKTA-PLATNOSCI"},
               "MARKETPLACE": {"withdrawal": "RETURN", "complaint": "COMPLAINT", "payment_correction": "PAYMENT-ADJUSTMENT"}}

# Słownik wspólny przyczyn (FR-25) i kody źródłowe kanałów.
COMMON = {"ZMIANA_ZDANIA": ("Zmiana decyzji klienta", False), "NIEDOPASOWANIE": ("Produkt nie pasuje", False),
          "NIEZGODNOSC_Z_OPISEM": ("Niezgodność z opisem", True), "WADA_PRODUKTU": ("Wada produktu", True),
          "USZKODZENIE_W_TRANSPORCIE": ("Uszkodzenie w transporcie", True), "BRAK_WADY": ("Nie stwierdzono wady", False),
          "USZKODZENIE_PRZEZ_KLIENTA": ("Uszkodzenie przez klienta", False), "ANULOWANIE_ZAMOWIENIA": ("Anulowanie zamówienia", False)}
SRC_REASON = {"SHOP": {"ZMIANA_ZDANIA": "ZMIANA-ZDANIA", "NIEDOPASOWANIE": "NIE-PASUJE", "NIEZGODNOSC_Z_OPISEM": "NIEZGODNY-OPIS",
                       "WADA_PRODUKTU": "WADA", "USZKODZENIE_W_TRANSPORCIE": "USZKODZENIE-TRANSPORT", "BRAK_WADY": "BRAK-WADY",
                       "USZKODZENIE_PRZEZ_KLIENTA": "USZKODZENIE-KLIENT", "ANULOWANIE_ZAMOWIENIA": "ANULOWANIE"},
              "MARKETPLACE": {"ZMIANA_ZDANIA": "CHANGED_MIND", "NIEDOPASOWANIE": "NOT_FIT", "NIEZGODNOSC_Z_OPISEM": "NOT_AS_DESCRIBED",
                              "WADA_PRODUKTU": "DEFECTIVE", "USZKODZENIE_W_TRANSPORCIE": "DAMAGED_IN_TRANSIT", "BRAK_WADY": "NO_DEFECT_FOUND",
                              "USZKODZENIE_PRZEZ_KLIENTA": "CUSTOMER_DAMAGE", "ANULOWANIE_ZAMOWIENIA": "ORDER_CANCELLED"}}
SRC_SYSTEM = {"SHOP": "shop", "MARKETPLACE": "marketplace"}
UNMAPPED_REASON = "WRONG_COLOR_X"      # przypadek kontrolny RZ-04 (kod bez mapowania)

DEMO_ORDERS = {"SKL-000123", "SKL-000125", "MP-000777"}


# ------------------------------------------------------------------ narzędzia
def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        fields = reader.fieldnames or []
        if not fields or len(fields) != len(set(fields)):
            raise ValueError(f"{path}: brak lub duplikat kolumny w nagłówku CSV")
        rows = list(reader)
        if any(None in r or None in r.values() for r in rows):
            raise ValueError(f"{path}: liczba pól w rekordzie niezgodna z nagłówkiem CSV")
        return rows


def manifest_entries(manifest):
    """Jeden jednoznaczny wpis na plik; bez powtórzeń ścieżek."""
    entries = manifest["files"]
    if not isinstance(entries, list):
        raise ValueError("manifest: files nie jest listą")
    result = {}
    for entry in entries:
        name = entry["path"]
        if not isinstance(name, str) or name in result:
            raise ValueError(f"manifest: nieprawidłowa lub zduplikowana ścieżka {name!r}")
        result[name] = entry
    return result


def checked_csv(path, entry):
    rows = read_csv(path)
    if sha_file(path) != entry["sha256"] or type(entry["rows"]) is not int or len(rows) != entry["rows"]:
        raise ValueError(f"SHA-256 lub liczba wierszy niezgodna z manifestem: {path}")
    return rows


def write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, header, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in header})


def sha_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def money(gr):
    sign = "-" if gr < 0 else ""
    gr = abs(gr)
    return f"{sign}{gr // 100}.{gr % 100:02d}"


def gr(text):
    return int(text.replace(".", ""))


def iso(t):
    return t.astimezone(TZ).isoformat(timespec="seconds")


def parse(ts):
    return dt.datetime.fromisoformat(ts)


def local(d, h, m=0, s=0):
    return dt.datetime(d.year, d.month, d.day, h, m, s, tzinfo=TZ)


def fr01(total, weights):
    """FR-01: podział kwoty proporcjonalnie do wag metodą największych reszt; remis -> niższy indeks."""
    W = sum(weights)
    if total <= 0 or W <= 0:
        return [0] * len(weights)
    base = [total * w // W for w in weights]
    for i in sorted(range(len(weights)), key=lambda i: (-(total * weights[i] % W), i))[:total - sum(base)]:
        base[i] += 1
    return base


# ------------------------------------------------------------------ wejście GB-10
class GB10:
    """Skumulowany stan dostaw GB-10 i pliki przekazania. Sprawdza skróty SHA-256 z manifestów."""

    def __init__(self, root, gb11=None):
        self.root = root
        self.days = sorted(d for d in os.listdir(os.path.join(root, "dostawy")) if len(d) == 10)
        self.fingerprints = {}
        self.orders, self.lines, self.status, self.customers = {}, {}, defaultdict(dict), {}
        products, skus = {}, {}
        self.offer_sku = {}
        for day in self.days:
            d = os.path.join(root, "dostawy", day)
            m = json.load(open(os.path.join(d, "manifest.json"), encoding="utf-8"))
            if m.get("synthetic") is not True or m.get("generator") != "GB-10":
                raise ValueError(f"{day}: to nie jest syntetyczna dostawa GB-10")
            self.fingerprints[f"dostawy/{day}/manifest.json"] = sha_file(os.path.join(d, "manifest.json"))
            entries = manifest_entries(m)

            def src(name):
                p = os.path.join(d, name)
                return checked_csv(p, entries[name])

            for r in src("erp/products.csv"):
                if not r["product_code"].startswith("ERR-"):
                    products[r["product_code"]] = r["category_code"]
            for r in src("erp/skus.csv"):
                if not r["sku_code"].startswith("ERR-"):
                    skus[r["sku_code"]] = r["product_code"]
            for ch, folder in (("SHOP", "shop"), ("MARKETPLACE", "marketplace")):
                for r in src(f"{folder}/orders.csv"):
                    if not r["order_number"].startswith("ERR-"):
                        self.orders[ch, r["order_number"]] = r
                for r in src(f"{folder}/order_lines.csv"):
                    if not r["order_number"].startswith("ERR-"):
                        self.lines[ch, r["order_number"], int(r["line_no"])] = r
                for r in src(f"{folder}/order_status_history.csv"):
                    if not r["order_number"].startswith("ERR-"):
                        self.status[ch, r["order_number"]][r["status_code"]] = r["changed_at"]
                for r in src(f"{folder}/customers.csv"):
                    if not r["customer_ref"].startswith("ERR-"):
                        self.customers[ch, r["customer_ref"]] = r
                for r in src(f"{folder}/offers.csv"):
                    self.offer_sku[ch, r["offer_code"]] = r["sku_code"]
        self.serial_skus = {s for s, p in skus.items() if products.get(p) in SERIAL_CATEGORIES}
        pk = os.path.join(root, "przekazanie")
        for f in ("GB-11_zamowienia_do_paczek.csv", "GB-12_sprawy_do_wygenerowania.csv", "GB-12_pozycje_bez_korekty.csv"):
            self.fingerprints[f"przekazanie/{f}"] = sha_file(os.path.join(pk, f))
        self.parcels = read_csv(os.path.join(pk, "GB-11_zamowienia_do_paczek.csv"))
        self.handoff = read_csv(os.path.join(pk, "GB-12_sprawy_do_wygenerowania.csv"))
        mm = json.load(open(os.path.join(root, "model_wewnetrzny", "manifest.json"), encoding="utf-8"))
        self.version, self.params = mm.get("generator_version"), mm.get("parameters", {})
        self.serials = self._serials_from_gb11(gb11) if gb11 else self._serials()
        self.line_net = self._line_net()

    def _serials(self):
        """Tryb zgodności z PR #10 (cb60afd), gdy GB-11 nie jest jeszcze dostępny.
        Licznik zajmuje także zamówienie referencyjne; podział P1–P4 pochodzi z
        GB-11/kod/parcels.py. Po integracji preferuj rzeczywiste pliki --gb11.
        """
        grouped = {}
        for r in self.parcels:
            key = (r["channel_code"], r["order_number"])
            grouped.setdefault(key, (r, []))[1].append(r)
        per_day = defaultdict(int)
        out = defaultdict(list)
        for key, (first, rows) in grouped.items():
            if not first["shipped_at"]:
                continue
            day = first["shipped_at"][:10]
            per_day[day] += 1
            by_line = {int(r["line_no"]): r for r in rows}
            qty = {ln: int(r["quantity"]) for ln, r in by_line.items()}
            if key in REFERENCE_PARCELS:
                if qty != {1: 2, 2: 1}:
                    raise ValueError(f"GB-11: zmienione zamówienie referencyjne {key}")
                parts = REFERENCE_PARCELS[key]
            else:
                parts = [(f"P-{day}-{per_day[day]}", qty)]
            for pid, quantities in parts:
                for ln, n in quantities.items():
                    if by_line[ln]["sku_code"] in self.serial_skus:
                        out[(*key, ln)].extend(f"SN-{pid}-{ln}-{u}" for u in range(1, n + 1))
        return dict(out)

    def _serials_from_gb11(self, root):
        """Rzeczywiste sztuki GB-11, bez zgadywania daty w numerze seryjnym.
        Wymagany kompletny zestaw logistyczny dla tego samego wejścia GB-10.
        """
        root = os.fspath(root)
        delivery = os.path.join(root, "dostawy")
        source = delivery if os.path.isdir(delivery) else root
        paths = {name: [] for name in ("shipments.csv", "item_units.csv")}
        for folder, dirs, names in os.walk(source):
            dirs[:] = sorted(d for d in dirs if d != "testy_negatywne")
            for name in paths:
                if name in names and os.path.basename(folder) == "erp":
                    paths[name].append(os.path.join(folder, name))
        if not all(paths.values()):
            raise ValueError("GB-11: brak shipments.csv lub item_units.csv")
        def logistics_rows(path):
            manifest_path = os.path.join(os.path.dirname(os.path.dirname(path)), "manifest.json")
            if os.path.isfile(manifest_path):
                with open(manifest_path, encoding="utf-8") as f:
                    manifest = json.load(f)
                if manifest.get("generator") != "GB-11" or manifest.get("synthetic") is not True:
                    raise ValueError(f"GB-11: nieprawidłowy manifest {manifest_path}")
                return checked_csv(path, manifest_entries(manifest)["erp/" + os.path.basename(path)])
            # Dopuszczalny jest również sam kompletny eksport logistyczny, bez pozostałych źródeł.
            return read_csv(path)

        shipments = {}
        for path in sorted(paths["shipments.csv"]):
            for r in logistics_rows(path):
                pid = r["shipment_id"]
                if pid.startswith("ERR-"):
                    continue
                if pid in shipments:
                    raise ValueError(f"GB-11: zduplikowana paczka {pid}")
                shipments[pid] = (r["channel_code"], r["order_number"])
        expected = {}
        for r in self.parcels:
            if r["shipped_at"] and r["sku_code"] in self.serial_skus:
                expected[(r["channel_code"], r["order_number"], int(r["line_no"]))] = (r["sku_code"], int(r["quantity"]))
        found = defaultdict(list)
        seen = set()
        for path in sorted(paths["item_units.csv"]):
            for r in logistics_rows(path):
                pid = r["shipment_id"]
                if pid.startswith("ERR-"):
                    continue
                if pid not in shipments:
                    raise ValueError(f"GB-11: sztuka bez paczki {pid}")
                key = (*shipments[pid], int(r["line_no"]))
                serial = r["serial_number"]
                if key not in expected or r["sku_code"] != expected[key][0] or not serial or serial in seen:
                    raise ValueError(f"GB-11: niezgodna lub zduplikowana sztuka {key}, {serial}")
                seen.add(serial)
                found[key].append(serial)
        missing = [k for k, (_, n) in expected.items() if len(found.get(k, [])) != n]
        if missing:
            raise ValueError(f"GB-11: niekompletny zestaw sztuk dla GB-10, przykłady: {missing[:3]}")
        # Sortowanie stabilne, niezależne od fizycznej kolejności plików i wierszy.
        return {k: sorted(v, key=lambda sn: (sn.rsplit("-", 1)[0], int(sn.rsplit("-", 1)[1]))
                          if sn.rsplit("-", 1)[-1].isdigit() else (sn, 0)) for k, v in found.items()}

    def _line_net(self):
        """Wartość netto pozycji po rabacie produktowym i przydzielonym rabacie koszyka (FR-01), w groszach."""
        by_order = defaultdict(list)
        for (ch, num, ln), r in self.lines.items():
            by_order[ch, num].append((ln, gr(r["unit_price_net_pln"]) * int(r["quantity"]) - gr(r["product_discount_pln"])))
        out = {}
        for key, ls in by_order.items():
            ls.sort()
            o = self.orders.get(key)
            disc = gr(o["basket_discount_pln"]) if o else 0
            for (ln, n), a in zip(ls, fr01(disc, [n for _, n in ls])):
                out[(*key, ln)] = n - a
        return out


# ------------------------------------------------------------------ plan (niezależny od sprzedaży)
def build_plan(seed, config):
    """Plan miesięczny z celów rocznych, profilu sezonowego i drobnej korekty planisty (ziarno GB-12).
    Funkcja nie dostaje żadnych danych sprzedaży, więc plan nie może być wyliczony wstecz z wykonania."""
    rnd = random.Random(f"{seed}:plan")
    weights = config["sezonowosc"]
    total_w = sum(weights)
    rows = []
    for ver in config["wersje"]:
        for m in ver["miesiace"]:
            y, mo = map(int, m.split("-"))
            for ch_code, annual in ver["cele_roczne_pln"].items():
                base = annual * weights[mo - 1] / total_w
                factor = 1.0 + ver.get("korekta", {}).get(ch_code, 0.0)
                noise = 1.0 + rnd.uniform(-0.02, 0.02)
                value = int(round(base * factor * noise / 1000.0)) * 1000
                rows.append(dict(plan_month=f"{y:04d}-{mo:02d}-01", channel_code="" if ch_code == "FIRMA" else ch_code,
                                 plan_version=ver["wersja"], net_plan_pln=money(value * 100), _delivery=ver["dostawa"]))
    return rows


# ------------------------------------------------------------------ RMA
class Case:
    def __init__(self, ch, number, order, ctype, reported_at):
        self.ch, self.number, self.order, self.type, self.reported_at = ch, number, order, ctype, reported_at
        self.contact = ("", "", "")
        self.description = ""
        self.lines = []           # dict z polami pozycji + daty zdarzeń
        self.events = []          # (status, czas)
        self.control = False


def gen_rma(g, seed, horizon):
    rnd = random.Random(f"{seed}:rma")
    cases = []
    used_units = defaultdict(set)      # (ch, order, line) -> zajęte numery sztuk (1..qty)
    sold = {}
    deliv = {}
    for r in g.parcels:
        k = (r["channel_code"], r["order_number"], int(r["line_no"]))
        sold[k] = int(r["quantity"])
        deliv[k] = r

    def take_units(k, n):
        free = [u for u in range(1, sold[k] + 1) if u not in used_units[k]]
        got = free[:n]
        used_units[k].update(got)
        return got

    def serial_of(k, unit):
        s = g.serials.get(k)
        return s[unit - 1] if s else ""

    def contact_for(case, pii_in_description=False):
        o = g.orders[case.ch, case.order]
        cust = g.customers.get((case.ch, o["customer_ref"])) if o.get("customer_ref") else None
        if cust and cust.get("first_name"):
            name, email, phone = f"{cust['first_name']} {cust['last_name']}".strip(), cust["email"], cust["phone"]
        else:
            name, email, phone = o.get("delivery_name", ""), o.get("guest_email", "") or (cust or {}).get("email", ""), o.get("delivery_phone", "")
        case.contact = (name, email, phone)
        if pii_in_description and (phone or email):
            case.description = f"Proszę o kontakt: {name}, tel. {phone}, e-mail {email}."[:200]

    def add_status(case, code, t):
        case.events.append((code, t))

    # numeracja: kontynuacja numerów RMA-xxxxxx z GB-10
    used_numbers = {r["case_number"] for r in g.handoff}
    nxt = [max([int(n.split("-")[1]) for n in used_numbers if n.startswith("RMA-")] + [0]) + 1]

    def new_number():
        n = f"RMA-{nxt[0]:06d}"
        nxt[0] += 1
        return n

    # 1) korekty płatności i reklamacje z wymianą – 1:1 z przekazania GB-10
    by_case = defaultdict(list)
    for r in g.handoff:
        by_case[r["channel_code"], r["case_number"]].append(r)
    for (ch, num), rows in by_case.items():
        first = rows[0]
        if first["case_type"] == "payment_correction":
            t_c = parse(g.status[ch, first["order_number"]]["cancelled"])
            c = Case(ch, num, first["order_number"], "payment_correction", t_c)
            # decyzja i zamknięcie tego samego dnia co anulowanie (decided_on = dzień anulowania z GB-10)
            room = local(t_c.astimezone(TZ).date(), 23, 59, 59) - t_c
            t_cd = t_c + min(dt.timedelta(minutes=30), room / 3)
            add_status(c, "reported", t_c)
            add_status(c, "decided", t_cd)
            add_status(c, "closed", t_c + min(dt.timedelta(hours=2), room * 2 / 3))
            for i, r in enumerate(sorted(rows, key=lambda x: int(x["order_line_no"])), 1):
                rc = SRC_REASON[ch]["ANULOWANIE_ZAMOWIENIA"]
                c.lines.append(dict(line_no=i, order_line_no=int(r["order_line_no"]), quantity=int(r["quantity"]), serial_number="",
                                    reported_reason_code=rc, verified_reason_code=rc, resolution_code="refund",
                                    fulfilment_method="bank_transfer", reported_on=r["reported_on"], verified_on="",
                                    decided_on=r["reported_on"], returned_to_sale_on="", correction_net_pln=r["correction_net_pln"],
                                    _decided_at=t_cd))
        else:   # reklamacja zakończona wymianą (zamówienie exchange w GB-10)
            r = first
            k = (ch, r["order_number"], int(r["order_line_no"]))
            ex = g.orders[ch, r["exchange_order_number"]]
            t_ex = parse(ex["ordered_at"])
            rep_d = dt.date.fromisoformat(r["reported_on"])
            t_rep = local(rep_d, 10, 0)
            if t_rep >= t_ex - dt.timedelta(minutes=20):
                t_rep = local(rep_d, 0, 5)
            t_dec = t_ex - dt.timedelta(minutes=2)
            t_rec = t_rep + (t_dec - t_rep) / 3
            t_ver = t_rep + (t_dec - t_rep) * 2 / 3
            c = Case(ch, r["case_number"], r["order_number"], "complaint", t_rep)
            contact_for(c)
            for code, t in (("reported", t_rep), ("received", t_rec), ("in_verification", t_ver), ("decided", t_dec)):
                add_status(c, code, t)
            unit = take_units(k, 1)
            q = SRC_REASON[ch]["WADA_PRODUKTU"]
            c.lines.append(dict(line_no=1, order_line_no=k[2], quantity=1, serial_number=serial_of(k, unit[0]) if unit else "",
                                reported_reason_code=q, verified_reason_code=q, resolution_code="replacement",
                                fulfilment_method="exchange_order", reported_on=t_rep.astimezone(TZ).date().isoformat(),
                                verified_on=t_ver.astimezone(TZ).date().isoformat(), decided_on=t_dec.astimezone(TZ).date().isoformat(),
                                returned_to_sale_on="", correction_net_pln="", _decided_at=t_dec,
                                _verified_at=t_ver))
            add_status(c, "closed", t_ex + dt.timedelta(hours=1))
        cases.append(c)

    # 2) przykłady z etapów 4 i 5 (gdy są w danych GB-10)
    demo = []
    if ("SHOP", "SKL-000123") in g.orders and ("SHOP", "SKL-000123", 2) in sold:
        c = Case("SHOP", "3001", "SKL-000123", "withdrawal", local(dt.date(2026, 10, 20), 10, 0))
        for code, t in (("reported", c.reported_at), ("received", local(dt.date(2026, 10, 23), 12)),
                        ("in_verification", local(dt.date(2026, 10, 24), 9)), ("decided", local(dt.date(2026, 10, 24), 15)),
                        ("closed", local(dt.date(2026, 10, 24), 16))):
            add_status(c, code, t)
        u3001 = take_units(("SHOP", "SKL-000123", 2), 1)
        rc = SRC_REASON["SHOP"]["ZMIANA_ZDANIA"]
        c.lines.append(dict(line_no=1, order_line_no=2, quantity=1, serial_number=serial_of(("SHOP", "SKL-000123", 2), u3001[0]),
                            reported_reason_code=rc, verified_reason_code=rc,
                            resolution_code="refund", fulfilment_method="bank_transfer", reported_on="2026-10-20",
                            verified_on="2026-10-24", decided_on="2026-10-24", returned_to_sale_on="2026-10-24",
                            correction_net_pln="", _decided_at=local(dt.date(2026, 10, 24), 15), _verified_at=local(dt.date(2026, 10, 24), 9),
                            _returned_at=local(dt.date(2026, 10, 24), 15)))
        cases.append(c)
        demo.append(("3001", "SHOP", "SKL-000123", 2, 1))
    if ("SHOP", "SKL-000125") in g.orders and ("SHOP", "SKL-000125", 1) in sold:
        c = Case("SHOP", "3002", "SKL-000125", "withdrawal", local(dt.date(2026, 10, 26), 10, 0))
        for code, t in (("reported", c.reported_at), ("received", local(dt.date(2026, 10, 27), 12)),
                        ("in_verification", local(dt.date(2026, 10, 28), 9)), ("decided", local(dt.date(2026, 10, 28), 15)),
                        ("closed", local(dt.date(2026, 10, 28), 16))):
            add_status(c, code, t)
        u3002 = take_units(("SHOP", "SKL-000125", 1), 1)
        rc = SRC_REASON["SHOP"]["ZMIANA_ZDANIA"]
        c.lines.append(dict(line_no=1, order_line_no=1, quantity=1, serial_number=serial_of(("SHOP", "SKL-000125", 1), u3002[0]),
                            reported_reason_code=rc, verified_reason_code=rc,
                            resolution_code="refund", fulfilment_method="bank_transfer", reported_on="2026-10-26",
                            verified_on="2026-10-28", decided_on="2026-10-28", returned_to_sale_on="2026-10-28",
                            correction_net_pln="", _decided_at=local(dt.date(2026, 10, 28), 15), _verified_at=local(dt.date(2026, 10, 28), 9),
                            _returned_at=local(dt.date(2026, 10, 28), 15)))
        cases.append(c)
        demo.append(("3002", "SHOP", "SKL-000125", 1, 1))

    # 3) odstąpienia i reklamacje generowane z doręczonych pozycji sprzedaży
    orders = defaultdict(list)
    for r in g.parcels:
        if r["order_type"] == "sale" and r["delivered_at"] and not r["order_number"].startswith("CTL-") \
                and r["order_number"] not in DEMO_ORDERS:
            orders[r["channel_code"], r["order_number"]].append(r)
    reserve = sorted(orders)[:8]           # zamówienia zostawione na przypadki kontrolne
    for key in sorted(orders)[8:]:
        rows = sorted(orders[key], key=lambda x: int(x["line_no"]))
        ch, num = key
        d_del = parse(rows[0]["delivered_at"])
        u = rnd.random()
        p_w = 0.042 if ch == "SHOP" else 0.035
        if u < p_w:
            _withdrawal(rnd, c_new := Case(ch, new_number(), num, "withdrawal", None), rows, d_del, horizon,
                        take_units, serial_of, add_status, contact_for)
            if c_new.lines:
                cases.append(c_new)
            else:
                nxt[0] -= 1
        if rnd.random() < 0.016:
            c_new = Case(ch, new_number(), num, "complaint", None)
            _complaint(rnd, c_new, rows, d_del, horizon, take_units, serial_of, add_status, contact_for)
            if c_new.lines:
                cases.append(c_new)
            else:
                nxt[0] -= 1
    return cases, demo, reserve, sold, deliv, used_units, new_number


def _rand_time(rnd, d, h0=8, h1=21):
    return local(d, rnd.randint(h0, h1), rnd.randint(0, 59), rnd.randint(0, 59))


def _withdrawal(rnd, c, rows, d_del, horizon, take_units, serial_of, add_status, contact_for):
    rep_d = d_del.astimezone(TZ).date() + dt.timedelta(days=rnd.randint(1, 14))
    if rep_d > horizon:
        return
    c.reported_at = _rand_time(rnd, rep_d)
    contact_for(c, pii_in_description=rnd.random() < 0.08)
    if not c.description and rnd.random() < 0.5:
        c.description = rnd.choice(["Rezygnuję z zakupu.", "Produkt nie spełnia moich oczekiwań.", "Zamówiłem omyłkowo.",
                                    "Kolor inny niż na zdjęciu.", "Paczka przyszła uszkodzona."])
    chosen = rows if (len(rows) > 1 and rnd.random() < 0.25) else [rnd.choice(rows)]
    reason = rnd.choices(["ZMIANA_ZDANIA", "NIEDOPASOWANIE", "NIEZGODNOSC_Z_OPISEM", "USZKODZENIE_W_TRANSPORCIE"], [50, 30, 12, 8])[0]
    t_rec = c.reported_at + dt.timedelta(days=rnd.randint(2, 6), hours=rnd.randint(0, 5))
    t_ver = t_rec + dt.timedelta(days=rnd.randint(0, 4), hours=rnd.randint(1, 4))
    t_dec = t_ver + dt.timedelta(days=rnd.choice([0, 0, 0, 1, 2, 3]), hours=1)
    t_close = t_dec + dt.timedelta(days=rnd.randint(0, 2), hours=2)
    rejected = rnd.random() < 0.05
    ln = 0
    for r in chosen:
        k = (r["channel_code"], r["order_number"], int(r["line_no"]))
        qty = int(r["quantity"])
        n = qty if qty == 1 or rnd.random() < 0.6 else rnd.randint(1, qty - 1)     # częściowy zwrot
        units = take_units(k, n)
        if not units:
            continue
        serial = bool(serial_of(k, units[0]))
        groups = [[u] for u in units] if serial else [units]
        for grp in groups:
            ln += 1
            src = SRC_REASON[c.ch]
            c.lines.append(dict(line_no=ln, order_line_no=k[2], quantity=len(grp), serial_number=serial_of(k, grp[0]) if serial else "",
                                reported_reason_code=src[reason],
                                verified_reason_code=src["USZKODZENIE_PRZEZ_KLIENTA"] if rejected else src[reason],
                                resolution_code="rejected" if rejected else "refund",
                                fulfilment_method="none" if rejected else "bank_transfer",
                                reported_on=c.reported_at.astimezone(TZ).date().isoformat(), _verified_at=t_ver, _decided_at=t_dec,
                                _returned_at=t_ver if (not rejected and reason != "USZKODZENIE_W_TRANSPORCIE" and rnd.random() < 0.88) else None,
                                correction_net_pln=""))
    if c.lines:
        for code, t in (("reported", c.reported_at), ("received", t_rec), ("in_verification", t_rec + dt.timedelta(minutes=30)),
                        ("decided", t_dec), ("closed", t_close)):
            add_status(c, code, t)


def _complaint(rnd, c, rows, d_del, horizon, take_units, serial_of, add_status, contact_for):
    delay = min(int(rnd.expovariate(1 / 90)) + 3, 700)
    rep_d = d_del.astimezone(TZ).date() + dt.timedelta(days=delay)
    if rep_d > horizon:
        return
    r = rnd.choice(rows)
    k = (r["channel_code"], r["order_number"], int(r["line_no"]))
    units = take_units(k, 1)
    if not units:
        return
    c.reported_at = _rand_time(rnd, rep_d)
    contact_for(c, pii_in_description=rnd.random() < 0.15)
    if not c.description:
        c.description = rnd.choice(["Urządzenie przestało działać.", "Nie ładuje się.", "Trzeszczy przy pracy.",
                                    "Ekran nie reaguje.", "Brak dźwięku w jednej słuchawce.", ""])
    reason = rnd.choices(["WADA_PRODUKTU", "USZKODZENIE_W_TRANSPORCIE"], [80, 20])[0]
    outcome = rnd.choices(["repair", "refund", "rejected"], [45, 25, 30])[0]
    t_rec = c.reported_at + dt.timedelta(days=rnd.randint(3, 8), hours=rnd.randint(0, 5))
    t_ver = t_rec + dt.timedelta(days=rnd.randint(3, 14), hours=rnd.randint(1, 4))
    t_dec = t_ver + dt.timedelta(days=rnd.randint(0, 5), hours=1)
    t_close = t_dec + dt.timedelta(days=rnd.randint(1, 10), hours=2)
    src = SRC_REASON[c.ch]
    c.lines.append(dict(line_no=1, order_line_no=k[2], quantity=1, serial_number=serial_of(k, units[0]),
                        reported_reason_code=src[reason], verified_reason_code=src["BRAK_WADY"] if outcome == "rejected" else src[reason],
                        resolution_code=outcome, fulfilment_method={"repair": "repair", "refund": "bank_transfer", "rejected": "none"}[outcome],
                        reported_on=c.reported_at.astimezone(TZ).date().isoformat(), _verified_at=t_ver, _decided_at=t_dec,
                        _returned_at=None, correction_net_pln=""))
    for code, t in (("reported", c.reported_at), ("received", t_rec), ("in_verification", t_rec + dt.timedelta(hours=2)),
                    ("decided", t_dec), ("closed", t_close)):
        add_status(c, code, t)


def line_state(c, line, day_end):
    """Stan pozycji sprawy widoczny na koniec dnia `day_end` (zdarzenia późniejsze nie są jeszcze znane)."""
    d = lambda t: t is not None and t.astimezone(TZ).date() <= day_end
    st = {k: v for k, v in line.items() if not k.startswith("_")}
    if c.type == "payment_correction":
        return st
    st["verified_on"] = line["_verified_at"].astimezone(TZ).date().isoformat() if d(line.get("_verified_at")) else ""
    decided = d(line.get("_decided_at"))
    st["decided_on"] = line["_decided_at"].astimezone(TZ).date().isoformat() if decided else ""
    if not decided:
        st["resolution_code"], st["fulfilment_method"], st["verified_reason_code"] = "", "none", \
            (line["verified_reason_code"] if st["verified_on"] else "")
    st["returned_to_sale_on"] = line["_returned_at"].astimezone(TZ).date().isoformat() \
        if (decided and d(line.get("_returned_at"))) else ""
    return st


# ------------------------------------------------------------------ przypadki kontrolne
def add_controls(g, rnd, reserve, sold, deliv, new_number, horizon):
    """Celowe błędy z INT-05 i kontraktu. Każdy ma numer sprawy z prefiksem ERR-RMA-."""
    C, L, S, CC, PII = [], [], [], [], []
    keys = sorted(reserve)
    if len(keys) < 6:
        raise SystemExit("Za mało zamówień do przypadków kontrolnych RMA (potrzeba co najmniej 6 doręczonych zamówień)")
    first_day = g.days[0]
    day0 = min(dt.date.fromisoformat(first_day), horizon)

    def case_row(num, ch, order, ctype="withdrawal", **kw):
        r = dict(case_number=num, channel_code=ch, order_number=order, case_type=ctype, source_type_code=SOURCE_TYPE[ch].get(ctype, "INNY"),
                 reported_at=iso(local(day0, 9)), contact_name="", contact_email="", contact_phone="", description="Kontrola")
        r.update(kw)
        return r

    def line_row(num, ch, line_no=1, order_line_no=1, qty=1, **kw):
        rc = SRC_REASON[ch]["ZMIANA_ZDANIA"]
        r = dict(channel_code=ch, case_number=num, line_no=line_no, order_line_no=order_line_no, quantity=qty, serial_number="",
                 reported_reason_code=rc, verified_reason_code="", resolution_code="", fulfilment_method="none",
                 reported_on=day0.isoformat(), verified_on="", decided_on="", returned_to_sale_on="", correction_net_pln="")
        r.update(kw)
        return r

    def cc(file, key, code, desc, src="rma"):
        CC.append(dict(source_system=src, file=file, record_key=key, expected_code=code, description=desc))

    def status_row(num, ch, code="reported"):
        return dict(channel_code=ch, case_number=num, status_code=code, changed_at=iso(local(day0, 9)))

    k = iter(keys)
    # B-10: nieznane zamówienie (sprawa i jej pozycja)
    ch, order = next(k)
    C.append(case_row("ERR-RMA-B10-ORD", ch, "SKL-999999" if ch == "SHOP" else "MP-999999"))
    L.append(line_row("ERR-RMA-B10-ORD", ch))
    S.append(status_row("ERR-RMA-B10-ORD", ch))
    cc("cases.csv", f"{ch}|ERR-RMA-B10-ORD", "B-10", "sprawa do nieistniejącego zamówienia (błędne powiązanie ze sprzedażą)")
    cc("case_lines.csv", f"{ch}|ERR-RMA-B10-ORD|1", "B-10", "pozycja sprawy do nieistniejącego zamówienia")
    # B-10: nieznana pozycja zamówienia
    ch, order = next(k)
    C.append(case_row("ERR-RMA-B10-LINE", ch, order))
    L.append(line_row("ERR-RMA-B10-LINE", ch, order_line_no=99))
    S.append(status_row("ERR-RMA-B10-LINE", ch))
    cc("case_lines.csv", f"{ch}|ERR-RMA-B10-LINE|1", "B-10", f"pozycja 99 nie istnieje w zamówieniu {order}")
    # B-03: zwrot ponad sprzedaną ilość
    ch, order = next(k)
    ln = min(l for (c_, o_, l) in sold if (c_, o_) == (ch, order))
    C.append(case_row("ERR-RMA-B03", ch, order))
    L.append(line_row("ERR-RMA-B03", ch, order_line_no=ln, qty=sold[ch, order, ln] + 1))
    S.append(status_row("ERR-RMA-B03", ch))
    cc("case_lines.csv", f"{ch}|ERR-RMA-B03|1", "B-03", f"zwrot {sold[ch, order, ln] + 1} szt. przy sprzedanych {sold[ch, order, ln]}")
    # B-06: nieznany kod rozstrzygnięcia; RZ-04: kod przyczyny bez mapowania; T-02: zła data; T-05: zły sposób realizacji
    ch, order = next(k)
    ln = min(l for (c_, o_, l) in sold if (c_, o_) == (ch, order))
    C.append(case_row("ERR-RMA-MIX", ch, order, ctype="complaint"))   # reklamacja: nie wlicza się do limitu odstąpień (B-03)
    S.append(status_row("ERR-RMA-MIX", ch))
    L.append(line_row("ERR-RMA-MIX", ch, 1, ln, resolution_code="voucher", fulfilment_method="bank_transfer",
                      decided_on=day0.isoformat(), verified_on=day0.isoformat()))
    cc("case_lines.csv", f"{ch}|ERR-RMA-MIX|1", "B-06", "kod rozstrzygnięcia spoza słownika (voucher)")
    L.append(line_row("ERR-RMA-MIX", ch, 2, ln, reported_reason_code=UNMAPPED_REASON))
    cc("case_lines.csv", f"{ch}|ERR-RMA-MIX|2", "RZ-04", f"kod przyczyny {UNMAPPED_REASON} bez mapowania na wspólny słownik")
    L.append(line_row("ERR-RMA-MIX", ch, 3, ln, reported_on="2026-13-01"))
    cc("case_lines.csv", f"{ch}|ERR-RMA-MIX|3", "T-02", "data zgłoszenia 2026-13-01 (zły typ)")
    L.append(line_row("ERR-RMA-MIX", ch, 4, ln, fulfilment_method="voucher"))
    cc("case_lines.csv", f"{ch}|ERR-RMA-MIX|4", "T-05", "sposób realizacji spoza listy (voucher)")
    # T-03, T-04, T-05 na sprawach; B-02 i RZ-08 w historii statusów
    ch, order = next(k)
    C.append(case_row("ERR-RMA-T03", ch, ""))
    cc("cases.csv", f"{ch}|ERR-RMA-T03", "T-03", "puste wymagane pole order_number")
    C.append(case_row("ERR-RMA-T04", ch, order, description="Wersja 1"))
    C.append(case_row("ERR-RMA-T04", ch, order, description="Wersja 2"))
    cc("cases.csv", f"{ch}|ERR-RMA-T04", "T-04", "ten sam klucz sprawy dwa razy z inną treścią")
    C.append(case_row("ERR-RMA-T05", ch, order, ctype="exchange_request"))
    cc("cases.csv", f"{ch}|ERR-RMA-T05", "T-05", "rodzaj sprawy spoza listy (exchange_request)")
    ch2, order2 = next(k)
    C.append(case_row("ERR-RMA-STAT", ch2, order2))
    ln2 = min(l for (c_, o_, l) in sold if (c_, o_) == (ch2, order2))
    L.append(line_row("ERR-RMA-STAT", ch2, order_line_no=ln2))
    S.append(status_row("ERR-RMA-STAT", ch2))
    bad = dict(channel_code=ch2, case_number="ERR-RMA-STAT", status_code="lost_in_mail", changed_at=iso(local(day0, 10)))
    S.append(bad)
    cc("case_status_history.csv", f"{ch2}|ERR-RMA-STAT|lost_in_mail|{bad['changed_at']}", "B-02", "status sprawy spoza słownika")
    dup = dict(channel_code=ch2, case_number="ERR-RMA-STAT", status_code="received", changed_at=iso(local(day0, 11)))
    S.extend([dup, dict(dup)])
    cc("case_status_history.csv", f"{ch2}|ERR-RMA-STAT|received|{dup['changed_at']}", "RZ-08", "identyczny wiersz statusu powtórzony")
    return C, L, S, CC


def plan_controls():
    P = [dict(plan_month="2026-10-15", channel_code="SHOP", plan_version="ERR-B11-MIESIAC", net_plan_pln="1000.00"),
         dict(plan_month="2026-10-01", channel_code="ALLEGRO", plan_version="ERR-B11-KANAL", net_plan_pln="1000.00"),
         dict(plan_month="2026-10-01", channel_code="SHOP", plan_version="", net_plan_pln="1000.00"),
         dict(plan_month="2026-10-01", channel_code="SHOP", plan_version="ERR-T04", net_plan_pln="100.00"),
         dict(plan_month="2026-10-01", channel_code="SHOP", plan_version="ERR-T04", net_plan_pln="200.00"),
         dict(plan_month="2026-10-01", channel_code="SHOP", plan_version="ERR-T02", net_plan_pln="1 000,00")]
    CC = [dict(source_system="plan", file="sales_plan.csv", record_key="2026-10-15|SHOP|ERR-B11-MIESIAC", expected_code="B-11",
               description="miesiąc planu inny niż pierwszy dzień miesiąca"),
          dict(source_system="plan", file="sales_plan.csv", record_key="2026-10-01|ALLEGRO|ERR-B11-KANAL", expected_code="B-11",
               description="nieznany kanał planu"),
          dict(source_system="plan", file="sales_plan.csv", record_key="2026-10-01|SHOP|", expected_code="T-03",
               description="plan bez wersji"),
          dict(source_system="plan", file="sales_plan.csv", record_key="2026-10-01|SHOP|ERR-T04", expected_code="T-04",
               description="powtórzony klucz miesiąc × kanał × wersja z inną kwotą"),
          dict(source_system="plan", file="sales_plan.csv", record_key="2026-10-01|SHOP|ERR-T02", expected_code="T-02",
               description="kwota z przecinkiem i spacją")]
    return P, CC


# ------------------------------------------------------------------ zapis
def write_manifest(d, day, seed, files):
    m = dict(synthetic=True, generator="GB-12", generator_version=GENERATOR_VERSION, seed=seed, data_day=day, files=[])
    for rel in files:
        raw = open(os.path.join(d, rel), "rb").read()
        m["files"].append(dict(path=rel, rows=max(raw.count(b"\n") - 1, 0), sha256=hashlib.sha256(raw).hexdigest()))
    with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(m, f, ensure_ascii=False, indent=2)
        f.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gb10", required=True, help="katalog wynikowy GB-10 (dostawy, przekazanie, model_wewnetrzny)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--gb11", help="kompletny katalog logistyczny GB-11 dla tego samego GB-10")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--plan-config", default=os.path.join(HERE, "plan_config.json"))
    a = ap.parse_args(argv)
    if os.path.exists(a.out) and os.listdir(a.out):
        raise SystemExit(f"Katalog wynikowy {a.out} nie jest pusty")
    g = GB10(a.gb10, a.gb11)
    days = g.days
    horizon = dt.date.fromisoformat(days[-1])
    cases, demo, reserve, sold, deliv, used, new_number = gen_rma(g, a.seed, horizon)
    C_err, L_err, S_err, CC_rma = add_controls(g, random.Random(f"{a.seed}:ctl"), reserve, sold, deliv, new_number, horizon)
    config = json.load(open(a.plan_config, encoding="utf-8"))
    plan = build_plan(a.seed, config)
    P_err, CC_plan = plan_controls()

    # okna dostaw: (poprzedni dzień, dzień]
    bounds = [dt.date.fromisoformat(d) for d in days]

    def window(t):
        dd = t.astimezone(TZ).date() if isinstance(t, dt.datetime) else t
        for i, b in enumerate(bounds):
            if dd <= b:
                return i
        return None

    out_cases = defaultdict(list)
    out_lines = defaultdict(list)
    out_status = defaultdict(list)
    for c in cases:
        w = window(c.reported_at)
        if w is None:
            continue
        out_cases[w].append(dict(case_number=c.number, channel_code=c.ch, order_number=c.order, case_type=c.type,
                                 source_type_code=SOURCE_TYPE[c.ch][c.type], reported_at=iso(c.reported_at),
                                 contact_name=c.contact[0], contact_email=c.contact[1], contact_phone=c.contact[2],
                                 description=c.description))
        for code, t in sorted(c.events, key=lambda e: e[1]):
            wt = window(t)
            if wt is not None:
                out_status[wt].append(dict(channel_code=c.ch, case_number=c.number, status_code=code, changed_at=iso(t)))
        for line in c.lines:
            prev = None
            for i, b in enumerate(bounds):
                if i < w:
                    continue
                st = line_state(c, line, b)
                if st != prev:
                    out_lines[i].append(dict(st, channel_code=c.ch, case_number=c.number))
                prev = st
    out_cases[0].extend(C_err)
    out_lines[0].extend(L_err)
    out_status[0].extend(S_err)

    reasons = [dict(source_system=SRC_SYSTEM[ch], source_code=src, reason_code=common, reason_name=COMMON[common][0],
                    is_quality="true" if COMMON[common][1] else "false")
               for ch in ("SHOP", "MARKETPLACE") for common, src in SRC_REASON[ch].items()]
    plan_by = defaultdict(list)
    for p in plan:
        plan_by[days.index(p["_delivery"]) if p["_delivery"] in days else 0].append(p)
    plan_by[0].extend(P_err)

    for i, day in enumerate(days):
        d = os.path.join(a.out, "dostawy", day)
        files = {"rma/cases.csv": (CASES, out_cases[i]), "rma/case_lines.csv": (LINES, out_lines[i]),
                 "rma/case_status_history.csv": (STATUS, out_status[i]),
                 "rma/reason_codes.csv": (REASONS, reasons if i == 0 else []),
                 "plan/sales_plan.csv": (PLAN, plan_by[i])}
        if i == 0:
            files["rma/control_cases.csv"] = (CONTROL, CC_rma)
            files["plan/control_cases.csv"] = (CONTROL, CC_plan)
        for rel, (hdr, rows) in files.items():
            write_csv(os.path.join(d, rel), hdr, rows)
        write_manifest(d, day, a.seed, sorted(files))

    # ---------------------------------------------------------- przegląd: śledzenie i przykłady
    trace = []
    refunded_value = defaultdict(int)
    refunded_units = defaultdict(int)
    flat = sorted(((c, l) for c in cases for l in c.lines), key=lambda x: (x[1]["_decided_at"] if x[1].get("_decided_at") else dt.datetime.max.replace(tzinfo=TZ), x[0].number, x[1]["line_no"]))
    for c, l in flat:
        k = (c.ch, c.order, l["order_line_no"])
        net = g.line_net.get(k)
        qty = sold.get(k) or (int(g.lines[k]["quantity"]) if k in g.lines else None)
        st = line_state(c, l, horizon)
        expected = ""
        if st["resolution_code"] == "refund" and c.type != "payment_correction" and net is not None and qty:
            before = refunded_units[k]
            after = before + l["quantity"]
            v_before = (net * before * 2 + qty) // (2 * qty)
            v_after = (net * after * 2 + qty) // (2 * qty)
            expected = money(v_after - v_before)
            refunded_units[k] = after
        trace.append(dict(channel_code=c.ch, case_number=c.number, case_type=c.type, line_no=l["line_no"], order_number=c.order,
                          order_line_no=l["order_line_no"], sku_code=g.offer_sku.get((c.ch, g.lines[k]["offer_code"])) if k in g.lines else "",
                          quantity_sold=qty or "", quantity_rma=l["quantity"], partial="true" if qty and l["quantity"] < qty else "false",
                          serial_number=l["serial_number"], line_net_pln=money(net) if net is not None else "",
                          resolution_code=st["resolution_code"], decided_on=st["decided_on"],
                          expected_correction_net_pln=expected if c.type != "payment_correction" else l["correction_net_pln"]))
    trace.sort(key=lambda r: (r["channel_code"], r["case_number"], int(r["line_no"])))
    write_csv(os.path.join(a.out, "przeglad", "sledzenie_spraw.csv"), list(trace[0].keys()) if trace else ["case_number"], trace)

    pii = [dict(source_system="rma", file="cases.csv", record_key=f"{c.ch}|{c.number}", expected_code="NFR-OBS-01",
                description="dane osobowe w polach kontaktu i w opisie: mają zostać tylko w staging, nie w core")
           for c in cases if all(c.contact) and c.description.startswith("Proszę o kontakt")][:5]
    write_csv(os.path.join(a.out, "kontrola", "wykaz_przypadkow_kontrolnych.csv"), CONTROL, CC_rma + CC_plan + pii)

    examples = []
    for num, ch, order, ln, q in demo:
        t = next(r for r in trace if r["case_number"] == num)
        tot = sum(v for (c_, o_, _), v in sold.items() if (c_, o_) == (ch, order))
        examples.append(f"- Sprawa {num} ({ch}, {order}, pozycja {ln}; zamówienie ma {tot} szt.): zwrot {q} z {t['quantity_sold']} szt. pozycji, "
                        f"wartość pozycji netto {t['line_net_pln']} zł, oczekiwana korekta {t['expected_correction_net_pln']} zł "
                        f"z dniem {t['decided_on']}.")
    pe = next((p for p in plan if p["plan_month"] == "2026-10-01" and p["channel_code"] == "SHOP" and p["plan_version"] == "budzet-2026"), None)
    lines_md = ["# GB-12: przykłady do sprawdzenia przy odbiorze", "",
                "## Zwroty (częściowy zwrot pozycji)", ""] + (examples or ["- brak przykładów: okres GB-10 nie obejmuje 2026-10"]) + [
                "", "## Plan", "",
                f"- Plan sklepu (SHOP) na październik 2026, wersja budzet-2026: {pe['net_plan_pln'] if pe else 'brak'} zł netto.", ""]
    os.makedirs(os.path.join(a.out, "przeglad"), exist_ok=True)
    open(os.path.join(a.out, "przeglad", "przyklady.md"), "w", encoding="utf-8").write("\n".join(lines_md))

    clean_lines = [l for c in cases for l in c.lines]
    params = dict(generator="GB-12", generator_version=GENERATOR_VERSION, seed=a.seed, deliveries=days,
                  gb10=dict(path=os.path.basename(os.path.abspath(a.gb10)), generator_version=g.version, parameters=g.params,
                            fingerprints=g.fingerprints),
                  plan_config_sha256=sha_file(a.plan_config),
                  serial_source="GB-11" if a.gb11 else "GB-11 PR10 cb60afd layout",
                  counts=dict(cases=len(cases), lines=len(clean_lines),
                              by_type={t: sum(1 for c in cases if c.type == t) for t in ("withdrawal", "complaint", "payment_correction")},
                              partial_lines=sum(1 for r in trace if r["partial"] == "true"),
                              serial_lines=sum(1 for l in clean_lines if l["serial_number"]),
                              plan_rows=len(plan), control_rma=len(CC_rma), control_plan=len(CC_plan)))
    with open(os.path.join(a.out, "parametry.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(params, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    print(f"GB-12 {GENERATOR_VERSION}: spraw {len(cases)} (odstąpienia {params['counts']['by_type']['withdrawal']}, "
          f"reklamacje {params['counts']['by_type']['complaint']}, korekty płatności {params['counts']['by_type']['payment_correction']}), "
          f"pozycji {len(clean_lines)}, plan {len(plan)} wierszy; dostawy: {', '.join(days)}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as e:
        print(f"BŁĄD wejścia: {e}", file=sys.stderr)
        sys.exit(1)
