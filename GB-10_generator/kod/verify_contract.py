# -*- coding: utf-8 -*-
"""
GB-10 – walidator dostaw wg kontraktu źródeł (etap 5) i modelu logicznego (etap 4).

Niezależnie od generatora odtwarza to, co zrobi import (GB-14): sprawdza pola, typy i klucze (błędy T-xx),
reguły biznesowe (B-xx), rozbieżności (RZ-xx), a potem porównuje wykryte błędy z `control_cases.csv`.
Poza przypadkami kontrolnymi dane mają być czyste. Sprawdza też spójność między plikami i dostawami
(ceny, płatności, historia statusów, SCD2 segmentu, ładowanie przyrostowe).

Użycie:
    python -I verify_contract.py <katalog_wyjściowy_generatora> [--full] [--raport plik.md]
Kod wyjścia 0 = wszystkie kontrole zaliczone.
"""
import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
from collections import Counter

import pandas as pd

KOD = r"[A-Za-z0-9_/\-]{1,40}"
T_KOD, T_TXT, T_INT, T_KW, T_DATA, T_CZAS, T_FLAGA, T_EAN = "kod", "tekst", "liczba", "kwota", "data", "czas", "flaga", "ean"

ORD_SHOP = [("order_number", T_KOD, 1), ("order_type", T_KOD, 1), ("rma_case_number", T_KOD, 0), ("customer_ref", T_KOD, 0),
            ("guest_email", T_TXT, 0), ("ordered_at", T_CZAS, 1), ("basket_discount_pln", T_KW, 1),
            ("shipping_fee_pln", T_KW, 1), ("order_net_pln", T_KW, 1), ("delivery_name", T_TXT, 0),
            ("delivery_phone", T_TXT, 0), ("delivery_street", T_TXT, 0), ("delivery_city", T_TXT, 0),
            ("delivery_postal_code", T_KOD, 0), ("updated_at", T_CZAS, 1)]
ORD_MP = [(n, t, 1 if n == "customer_ref" else req)
          for n, t, req in ORD_SHOP if n != "guest_email"] + [("order_commission_net_pln", T_KW, 0)]
LIN_SHOP = [("order_number", T_KOD, 1), ("line_no", T_INT, 1), ("offer_code", T_KOD, 1), ("quantity", T_INT, 1),
            ("unit_price_net_pln", T_KW, 1), ("product_discount_pln", T_KW, 1), ("promotion_code", T_KOD, 0),
            ("original_order_number", T_KOD, 0), ("original_line_no", T_INT, 0), ("updated_at", T_CZAS, 1)]
LIN_MP = LIN_SHOP + [("commission_net_pln", T_KW, 0)]
PAY = [("payment_id", T_KOD, 1), ("order_number", T_KOD, 1), ("confirmed_at", T_CZAS, 1), ("amount_gross_pln", T_KW, 1)]
STA = [("order_number", T_KOD, 1), ("status_code", T_KOD, 1), ("changed_at", T_CZAS, 1)]
CUS_SHOP = [("customer_ref", T_KOD, 1), ("email", T_TXT, 1), ("first_name", T_TXT, 0), ("last_name", T_TXT, 0),
            ("phone", T_TXT, 0), ("street", T_TXT, 0), ("city", T_TXT, 0), ("postal_code", T_KOD, 0),
            ("segment", T_KOD, 1), ("segment_since", T_DATA, 1), ("updated_at", T_CZAS, 1)]
CUS_MP = [(c, t, 0 if c == "email" else r) for c, t, r in CUS_SHOP]
OFF = [("offer_code", T_KOD, 1), ("sku_code", T_KOD, 1)]
PRI = [("offer_code", T_KOD, 1), ("valid_from", T_DATA, 1), ("list_price_net_pln", T_KW, 1)]
PRO = [("promotion_code", T_KOD, 1), ("promotion_name", T_TXT, 1), ("valid_from", T_DATA, 1), ("valid_to", T_DATA, 0)]
CAT = [("category_code", T_KOD, 1), ("category_name", T_TXT, 1), ("is_active", T_FLAGA, 1),
       ("parent_category_code", T_KOD, 0), ("slow_moving_days", T_INT, 0)]
BRA = [("brand_code", T_KOD, 1), ("brand_name", T_TXT, 1)]
PRD = [("product_code", T_KOD, 1), ("product_name", T_TXT, 1), ("category_code", T_KOD, 1), ("brand_code", T_KOD, 1)]
SKU = [("sku_code", T_KOD, 1), ("product_code", T_KOD, 1), ("variant_name", T_TXT, 1), ("is_bundle", T_FLAGA, 1),
       ("is_seasonal", T_FLAGA, 1), ("is_active", T_FLAGA, 1), ("withdrawn_on", T_DATA, 0), ("updated_at", T_CZAS, 1)]
BUN = [("bundle_sku_code", T_KOD, 1), ("component_sku_code", T_KOD, 1), ("quantity", T_INT, 1)]
EAN = [("ean", T_EAN, 1), ("sku_code", T_KOD, 1)]

SPEC = {
    "shop": {"orders.csv": ORD_SHOP, "order_lines.csv": LIN_SHOP, "payments.csv": PAY, "order_status_history.csv": STA,
             "customers.csv": CUS_SHOP, "offers.csv": OFF, "prices.csv": PRI, "promotions.csv": PRO},
    "marketplace": {"orders.csv": ORD_MP, "order_lines.csv": LIN_MP, "payments.csv": PAY, "order_status_history.csv": STA,
                    "customers.csv": CUS_MP, "offers.csv": OFF, "prices.csv": PRI, "promotions.csv": PRO},
    "erp": {"categories.csv": CAT, "brands.csv": BRA, "products.csv": PRD, "skus.csv": SKU,
            "bundle_components.csv": BUN, "sku_ean.csv": EAN},
}
KEYS = {"orders.csv": ["order_number"], "order_lines.csv": ["order_number", "line_no"], "payments.csv": ["payment_id"],
        "order_status_history.csv": ["order_number", "status_code", "changed_at"], "customers.csv": ["customer_ref"],
        "offers.csv": ["offer_code"], "prices.csv": ["offer_code", "valid_from"], "promotions.csv": ["promotion_code"],
        "categories.csv": ["category_code"], "brands.csv": ["brand_code"], "products.csv": ["product_code"],
        "skus.csv": ["sku_code"], "bundle_components.csv": ["bundle_sku_code", "component_sku_code"], "sku_ean.csv": ["ean"]}
STATUSY = {"placed", "paid", "shipped", "delivered", "cancelled"}
ONLY_CONTROL = {"RZ-02"}        # sprawdza etap 7 (wymaga przyjęć z GB-11), nie ten walidator
CONTROL_COLS = ["source_system", "file", "record_key", "expected_code", "description"]

# Kontrakt przekazania GB-10 -> GB-11 / GB-12 (nie importujemy kodu generatora).
HANDOFF11 = ["channel_code", "order_number", "order_type", "line_no", "sku_code", "offer_code", "quantity",
             "ordered_at", "paid_at", "shipped_at", "delivered_at", "promised_delivery_on", "delivery_method",
             "delivery_voivodeship", "region_teryt"]
HANDOFF12 = ["case_number", "channel_code", "order_number", "order_line_no", "sku_code", "quantity", "case_type",
             "resolution_code", "fulfilment_method", "reported_on", "exchange_order_number", "correction_net_pln"]
HANDOFF_FREE = ["channel_code", "order_number", "order_line_no", "sku_code", "quantity", "reason"]
TERYT_VOI = {"dolnośląskie": "02", "kujawsko-pomorskie": "04", "lubelskie": "06", "lubuskie": "08", "łódzkie": "10",
             "małopolskie": "12", "mazowieckie": "14", "opolskie": "16", "podkarpackie": "18", "podlaskie": "20",
             "pomorskie": "22", "śląskie": "24", "świętokrzyskie": "26", "warmińsko-mazurskie": "28",
             "wielkopolskie": "30", "zachodniopomorskie": "32"}


def ean_ok(x):
    if not re.fullmatch(r"\d{13}", x):
        return False
    s = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(x[:12]))
    return (10 - s % 10) % 10 == int(x[12])


def bad_mask(s, typ):
    """True tam, gdzie niepusta wartość nie pasuje do typu."""
    ne = s != ""
    if typ == T_KOD:
        ok = s.str.fullmatch(KOD)
    elif typ == T_TXT:
        ok = s.str.len() <= 200
    elif typ == T_INT:
        ok = s.str.fullmatch(r"-?\d+")
    elif typ == T_KW:
        ok = s.str.fullmatch(r"-?\d+\.\d{2}")
    elif typ == T_FLAGA:
        ok = s.isin(["true", "false"])
    elif typ == T_EAN:
        ok = s.map(ean_ok)
    elif typ == T_DATA:
        ok = s.str.fullmatch(r"\d{4}-\d{2}-\d{2}") & pd.to_datetime(s, format="%Y-%m-%d", errors="coerce").notna()
    else:
        ok = s.str.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}") & \
             pd.to_datetime(s, format="ISO8601", utc=True, errors="coerce").notna()
    return ne & ~ok.fillna(False).astype(bool)


def grosze(s):
    return s.str.replace(".", "", regex=False).astype("int64")


def key_str(df, cols):
    if len(cols) == 1:
        return df[cols[0]]
    out = df[cols[0]]
    for c in cols[1:]:
        out = out + "|" + df[c]
    return out


class Report:
    def __init__(self):
        self.rows = []

    def add(self, grp, desc, ok, detail=""):
        self.rows.append((grp, desc, bool(ok), str(detail)))

    @property
    def failed(self):
        return [r for r in self.rows if not r[2]]


def read_csv(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


def file_level(d, rep, grp, expect_clean=True):
    """T-01, T-06, T-07 dla dostawy. Zwraca zbiór kodów wykrytych na poziomie pliku/dostawy."""
    codes = set()
    mp = os.path.join(d, "manifest.json")
    try:
        with open(mp, encoding="utf-8") as fh:
            m = json.load(fh)
    except (OSError, UnicodeError, ValueError):
        return {"T-07"}, None
    if not isinstance(m, dict):
        return {"T-07"}, None
    files = m.get("files")
    if not isinstance(files, list) or any(
        not isinstance(f, dict) or not isinstance(f.get("path"), str)
        or not isinstance(f.get("sha256"), str) or type(f.get("rows")) is not int
        for f in files
    ):
        return {"T-07"}, None
    if m.get("synthetic") is not True:
        codes.add("T-07")
    listed = {f["path"]: f for f in files}
    if len(listed) != len(files):
        codes.add("T-06")
    actual = []
    for root, _, names in os.walk(d):
        for n in names:
            if n != "manifest.json":
                actual.append(os.path.relpath(os.path.join(root, n), d).replace(os.sep, "/"))
    for p in actual:
        f = listed.get(p)
        full = os.path.join(d, p)
        if f is None:
            codes.add("T-06")
            continue
        with open(full, "rb") as fh:
            raw = fh.read()
        rows = max(raw.count(b"\n") - 1, 0)
        if f["sha256"] != hashlib.sha256(raw).hexdigest() or f["rows"] != rows:
            codes.add("T-06")
    if set(listed) - set(actual):
        codes.add("T-06")
    return codes, m


def run(root, full=False):
    rep = Report()
    model = _read_model_manifest(root, rep)
    model_seed = model["parameters"]["seed"] if model is not None else None
    model_version = model["generator_version"] if model is not None else None
    ddir = os.path.join(root, "dostawy")
    days = sorted(os.listdir(ddir))
    rep.add("Dostawa", "katalogi dostaw nazwane dniem danych RRRR-MM-DD, rosnąco", all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", x) for x in days), days)

    observed = set()            # (źródło, plik, klucz, kod)
    cum = {s: {} for s in SPEC}  # skumulowane tabele (po T-xx), upsert po kluczu
    firsts = {}                  # zapamiętane wiersze do późniejszych kontroli
    prev_day = None
    n_rows_total = {}
    window_viol = []
    for k, day in enumerate(days):
        d = os.path.join(ddir, day)
        codes, m = file_level(d, rep, "Dostawa")
        rep.add("Dostawa", f"{day}: manifest z \"synthetic\": true, generatorem GB-10, wersją i ziarnem (liczba całkowita) zgodnymi z modelem wewnętrznym, dniem danych; liczba wierszy i SHA-256 plików zgodne (T-06/T-07)",
                not codes and m is not None and m.get("generator") == "GB-10" and m.get("data_day") == day and type(m.get("seed")) is int and m["seed"] == model_seed
                and model is not None and m.get("generator_version") == model_version,
                sorted(codes) if codes else (f"plików w manifeście: {len(m['files'])}, wersja {m.get('generator_version')} "
                f"(model wewnętrzny: {model_version}), ziarno {m.get('seed')!r} (model: {model_seed!r})") if m else "brak manifestu")
        day_end = dt.date.fromisoformat(day)
        lo = dt.date.fromisoformat(prev_day) if prev_day else None
        new = {}
        for src, files in SPEC.items():
            for fn, spec in files.items():
                p = os.path.join(d, src, fn)
                if not os.path.exists(p):
                    rep.add("Pliki", f"{day}/{src}/{fn} istnieje", False, "brak pliku")
                    continue
                df = read_csv(p)
                need = [c for c, _, r_ in spec if r_]
                missing = [c for c in need if c not in df.columns]
                extra = [c for c in df.columns if c not in [x[0] for x in spec]]
                if missing or extra:
                    rep.add("Pliki", f"{day}/{src}/{fn}: kolumny zgodne z kontraktem (brak {missing}, nadmiarowe {extra})", False, "T-01")
                    continue
                n_rows_total[(src, fn)] = n_rows_total.get((src, fn), 0) + len(df)
                # --- T-02 / T-03 / T-05 ---
                rej = pd.Series(False, index=df.index)
                for c, t, rq in spec:
                    if c not in df.columns:
                        continue
                    empty = (df[c] == "") & bool(rq)
                    badt = bad_mask(df[c], t)
                    for i in df.index[empty & ~rej]:
                        observed.add((src, fn, key_str(df.loc[[i]], KEYS[fn]).iloc[0], "T-03"))
                    for i in df.index[badt & ~rej & ~empty]:
                        observed.add((src, fn, key_str(df.loc[[i]], KEYS[fn]).iloc[0], "T-02"))
                    rej |= empty | badt
                lists = {("orders.csv", "order_type"): {"sale", "exchange"}, ("customers.csv", "segment"): {"B2C", "B2B"}}
                for (f_, c), allowed in lists.items():
                    if f_ == fn:
                        bad = ~df[c].isin(allowed) & ~rej
                        for i in df.index[bad]:
                            observed.add((src, fn, key_str(df.loc[[i]], KEYS[fn]).iloc[0], "T-05"))
                        rej |= bad
                good = df[~rej].copy()
                # --- duplikaty: T-04 (różna treść) i RZ-08 (identyczne) ---
                kc = KEYS[fn]
                good["__k"] = key_str(good, kc)
                dup = good[good.duplicated("__k", keep=False)]
                if len(dup):
                    uniq = dup.drop_duplicates(subset=[c for c in good.columns if c != "__k"])
                    n_distinct = uniq.groupby("__k").size()
                    for kk, nd in n_distinct.items():
                        observed.add((src, fn, kk, "T-04" if nd > 1 else "RZ-08"))
                    t04 = set(n_distinct[n_distinct > 1].index)
                    good = good[~good["__k"].isin(t04)]
                good = good.drop_duplicates(subset="__k", keep="first")
                new[(src, fn)] = good
                # okno czasowe przyrostu (R-08)
                tcols = {"orders.csv": "updated_at", "order_lines.csv": "updated_at", "payments.csv": "confirmed_at",
                         "order_status_history.csv": "changed_at", "customers.csv": "updated_at", "skus.csv": "updated_at"}
                if fn in tcols and len(good):
                    ld = pd.to_datetime(good[tcols[fn]].str[:10], format="%Y-%m-%d").dt.date
                    bad = ((ld > day_end) | ((ld <= lo) if lo else False))
                    window_viol.append((day, src, fn, int(bad.sum())))
        # --- reguły biznesowe po wczytaniu całej dostawy (kolejność: erp, potem kanały) ---
        # katalog (B-12)
        cats_seen = set(cum["erp"].get("categories.csv", pd.DataFrame(columns=["category_code"]))["category_code"]) if "categories.csv" in cum["erp"] else set()
        c_new = new.get(("erp", "categories.csv"), pd.DataFrame())
        for _, rw in c_new.iterrows():
            par = rw["parent_category_code"]
            if par and par not in cats_seen and par not in set(c_new["category_code"][: c_new.index.get_loc(rw.name)] if rw.name in c_new.index else []):
                observed.add(("erp", "categories.csv", rw["category_code"], "B-12"))
            cats_seen.add(rw["category_code"])
        _upsert(cum, "erp", "categories.csv", new, KEYS["categories.csv"])
        _upsert(cum, "erp", "brands.csv", new, KEYS["brands.csv"])
        cats_all = set(cum["erp"]["categories.csv"]["category_code"]) if "categories.csv" in cum["erp"] else set()
        brands_all = set(cum["erp"]["brands.csv"]["brand_code"]) if "brands.csv" in cum["erp"] else set()
        pn = new.get(("erp", "products.csv"), pd.DataFrame())
        for _, rw in pn.iterrows():
            if rw["category_code"] not in cats_all or rw["brand_code"] not in brands_all:
                observed.add(("erp", "products.csv", rw["product_code"], "B-12"))
        _upsert(cum, "erp", "products.csv", new, KEYS["products.csv"])
        prods_all = set(cum["erp"]["products.csv"]["product_code"])
        sn = new.get(("erp", "skus.csv"), pd.DataFrame())
        for _, rw in sn.iterrows():
            if rw["product_code"] not in prods_all:
                observed.add(("erp", "skus.csv", rw["sku_code"], "B-12"))
        _upsert(cum, "erp", "skus.csv", new, KEYS["skus.csv"])
        skus_all = set(cum["erp"]["skus.csv"]["sku_code"])
        bn = new.get(("erp", "bundle_components.csv"), pd.DataFrame())
        for _, rw in bn.iterrows():
            if rw["bundle_sku_code"] not in skus_all or rw["component_sku_code"] not in skus_all:
                observed.add(("erp", "bundle_components.csv", rw["__k"], "B-12"))
        _upsert(cum, "erp", "bundle_components.csv", new, KEYS["bundle_components.csv"])
        _upsert(cum, "erp", "sku_ean.csv", new, KEYS["sku_ean.csv"])
        # kanały
        for src in ("shop", "marketplace"):
            for fn in ("offers.csv", "prices.csv", "promotions.csv", "customers.csv", "orders.csv"):
                pass
            on = new.get((src, "offers.csv"), pd.DataFrame())
            for _, rw in on.iterrows():
                if rw["sku_code"] not in skus_all:
                    observed.add((src, "offers.csv", rw["offer_code"], "RZ-01"))
            _upsert(cum, src, "offers.csv", new, KEYS["offers.csv"])
            offers_all = set(cum[src]["offers.csv"]["offer_code"]) if "offers.csv" in cum[src] else set()
            for fn in ("prices.csv", "promotions.csv", "customers.csv"):
                _upsert(cum, src, fn, new, KEYS[fn])
            # zamówienia, pozycje, płatności, statusy
            o_new = new.get((src, "orders.csv"), pd.DataFrame())
            _upsert(cum, src, "orders.csv", new, KEYS["orders.csv"])
            orders_all = set(cum[src]["orders.csv"]["order_number"]) if "orders.csv" in cum[src] else set()
            l_new = new.get((src, "order_lines.csv"), pd.DataFrame())
            for kk in l_new.loc[~l_new["order_number"].isin(orders_all), "__k"]:
                observed.add((src, "order_lines.csv", kk, "B-01"))
            for kk in l_new.loc[~l_new["offer_code"].isin(offers_all), "__k"]:
                observed.add((src, "order_lines.csv", kk, "RZ-01"))
            p_new = new.get((src, "payments.csv"), pd.DataFrame())
            for kk in p_new.loc[~p_new["order_number"].isin(orders_all), "__k"]:
                observed.add((src, "payments.csv", kk, "B-01"))
            s_new = new.get((src, "order_status_history.csv"), pd.DataFrame())
            for kk in s_new.loc[~s_new["order_number"].isin(orders_all), "__k"]:
                observed.add((src, "order_status_history.csv", kk, "B-01"))
            for kk in s_new.loc[~s_new["status_code"].isin(STATUSY), "__k"]:
                observed.add((src, "order_status_history.csv", kk, "B-02"))
            for fn in ("order_lines.csv", "payments.csv", "order_status_history.csv"):
                _upsert(cum, src, fn, new, KEYS[fn])
            # DEF-03: reguły zamówienia liczone na stanie SKUMULOWANYM (po zastosowaniu dostawy),
            # dla każdego zamówienia, którego nagłówek albo pozycje zmieniły się w tej dostawie
            touched = set(o_new["order_number"]) if len(o_new) else set()
            if len(l_new):
                touched |= set(l_new["order_number"])
            if touched and "orders.csv" in cum[src] and len(cum[src]["orders.csv"]):
                chk = cum[src]["orders.csv"]
                chk = chk[chk["order_number"].isin(touched)].copy()
                lg = cum[src].get("order_lines.csv", pd.DataFrame(columns=["order_number"]))
                lg = lg[lg["order_number"].isin(touched)].copy()
                lg["__net"] = grosze(lg["unit_price_net_pln"]) * lg["quantity"].astype("int64") - grosze(lg["product_discount_pln"])
                sums = lg.groupby("order_number")["__net"].sum()
                chk["__sum"] = chk["order_number"].map(sums).fillna(0).astype("int64")
                chk["__calc"] = chk["__sum"] - grosze(chk["basket_discount_pln"])
                chk["__exp"] = grosze(chk["order_net_pln"])
                for kk in chk.loc[(chk["__calc"] != chk["__exp"]) & chk["order_number"].isin(sums.index), "order_number"]:
                    observed.add((src, "orders.csv", kk, "RZ-07"))
                ex = chk[chk["order_type"] == "exchange"]
                if len(ex):
                    miss_line = lg[(lg["original_order_number"] == "") | (lg["original_line_no"] == "")]["order_number"]
                    bad = ex[(ex["rma_case_number"] == "") | ex["order_number"].isin(set(miss_line))]
                    for kk in bad["order_number"]:
                        observed.add((src, "orders.csv", kk, "B-07"))
                if src == "marketplace":
                    lc = lg[lg["commission_net_pln"] != ""].copy()
                    lc["__c"] = grosze(lc["commission_net_pln"])
                    cs = lc.groupby("order_number")["__c"].sum()
                    oc = chk[chk["order_commission_net_pln"] != ""].copy()
                    oc["__oc"] = grosze(oc["order_commission_net_pln"])
                    oc["__ls"] = oc["order_number"].map(cs)
                    for kk in oc.loc[oc["__ls"].notna() & (oc["__ls"] != oc["__oc"]), "order_number"]:
                        observed.add((src, "orders.csv", kk, "RZ-10"))
        prev_day = day

    # ------------------------------------------------------------------ przypadki kontrolne
    expected = set()
    rz02 = []
    cc_rows = 0
    for src in SPEC:
        p = os.path.join(ddir, days[0], src, "control_cases.csv")
        if not os.path.exists(p):
            rep.add("Przypadki kontrolne", f"{src}/control_cases.csv istnieje", False, "brak")
            continue
        cc = read_csv(p)
        rep.add("Przypadki kontrolne", f"{src}/control_cases.csv ma kolumny {CONTROL_COLS}", list(cc.columns) == CONTROL_COLS, list(cc.columns))
        cc_rows += len(cc)
        for _, rw in cc.iterrows():
            if rw["expected_code"] in ONLY_CONTROL:
                rz02.append((rw["source_system"], rw["file"], rw["record_key"]))
            else:
                expected.add((rw["source_system"], rw["file"], rw["record_key"], rw["expected_code"]))
    miss = expected - observed
    extra = observed - expected
    rep.add("Przypadki kontrolne", f"każdy z {len(expected)} oczekiwanych błędów został wykryty z właściwym kodem", not miss, sorted(miss)[:6])
    rep.add("Przypadki kontrolne", "poza przypadkami kontrolnymi dane są czyste (brak nieoczekiwanych błędów T/B/RZ)", not extra, sorted(extra)[:6])
    # DEF-04: RZ-02 uznany za pokryty tylko, gdy przypadek istnieje w control_cases.csv i wskazuje
    # pozycję zamówienia z SKU, które w przekazaniu do GB-11 ma has_receipts=false (MISSING_COST)
    rz02_ok = set()
    # Jeden sprawdzony odczyt dla RZ-02 i DEF-GB10-13 (DEF-GB10-15/17).
    kc = _read_handoff(os.path.join(root, "przekazanie"), "GB-11_koszty_sku.csv", COST_COLS, rep)
    no_cost = set(kc.loc[kc["has_receipts"] == "false", "sku_code"]) if kc is not None else set()
    rz02_det = []
    for src_, fn_, key_ in rz02:
        if fn_ != "order_lines.csv" or src_ not in ("shop", "marketplace"):
            rz02_det.append((src_, key_, "zły plik")); continue
        L_ = cum[src_].get("order_lines.csv", pd.DataFrame(columns=["__k", "offer_code"]))
        hit = L_[L_["__k"] == key_]
        offs = cum[src_].get("offers.csv", pd.DataFrame(columns=["offer_code", "sku_code"])).set_index("offer_code")["sku_code"]
        sku_ = offs.get(hit["offer_code"].iloc[0]) if len(hit) else None
        if sku_ is not None and sku_ in no_cost:
            rz02_ok.add(src_)
        else:
            rz02_det.append((src_, key_, sku_))
    rep.add("Przypadki kontrolne", "RZ-02: przypadki istnieją w kanałach shop i marketplace i wskazują pozycje z SKU bez przyjęć "
            "(has_receipts=false); faktyczny brak wersji kosztu potwierdza etap 7 po integracji z GB-11",
            rz02_ok == {"shop", "marketplace"} and not rz02_det and len(no_cost) > 0,
            f"SKU bez kosztu: {len(no_cost)}, przypadków RZ-02: {len(rz02)}" + (f", błędne: {rz02_det[:4]}" if rz02_det else ""))
    need = {"shop": {"T-02", "T-03", "T-04", "T-05", "B-01", "B-02", "B-07", "RZ-01", "RZ-02", "RZ-07", "RZ-08"},
            "marketplace": {"T-02", "T-03", "T-04", "T-05", "B-01", "B-02", "B-07", "RZ-01", "RZ-02", "RZ-07", "RZ-08", "RZ-10"},
            "erp": {"T-02", "T-03", "T-04", "B-12"}}
    for src, codes in need.items():
        have = {c for s_, f, k_, c in expected if s_ == src} | ({"RZ-02"} if src in rz02_ok else set())
        rep.add("Przypadki kontrolne", f"{src}: co najmniej jeden przypadek na kod {sorted(codes)}", codes <= have, sorted(codes - have))
    neg = os.path.join(root, "testy_negatywne")
    got_neg = {}
    if os.path.isdir(neg):
        for name in sorted(os.listdir(neg)):
            nd = os.path.join(neg, name, "dostawy")
            dd = os.path.join(nd, sorted(os.listdir(nd))[0])
            codes, _ = file_level(dd, rep, "Negatywne")
            sh = os.path.join(dd, "shop", "orders.csv")
            hdr = list(read_csv(sh).columns)
            if "order_net_pln" not in hdr:
                codes.add("T-01")
            got_neg[name] = codes
        want = {"T-01_brak_wymaganej_kolumny": {"T-01"}, "T-06_zly_skrot_pliku": {"T-06"}, "T-07_manifest_bez_synthetic": {"T-07"}}
        for n_, w in want.items():
            rep.add("Przypadki kontrolne", f"dostawa negatywna {n_} wywołuje kod {sorted(w)}", got_neg.get(n_) == w, got_neg.get(n_))
    else:
        rep.add("Przypadki kontrolne", "katalog testy_negatywne istnieje", False, "brak")

    # ------------------------------------------------------------------ ładowanie przyrostowe
    rep.add("Przyrost (R-08)", "w dostawie dnia D są tylko wiersze zmienione po poprzedniej dostawie i nie późniejsze niż D",
            all(v == 0 for *_, v in window_viol), [x for x in window_viol if x[3]][:4])

    # ------------------------------------------------------------------ spójność danych czystych
    clean = lambda df, col="order_number": df[~df[col].str.startswith("ERR-")]
    for src in ("shop", "marketplace"):
        C = cum[src]
        O = clean(C["orders.csv"]).copy()
        L = clean(C["order_lines.csv"]).copy()
        Pm = clean(C["payments.csv"]).copy()
        S = clean(C["order_status_history.csv"]).copy()
        label = f"{src}"
        rep.add("Klucze", f"{label}: order_number unikalny, kanał dopisuje import", O["order_number"].is_unique, len(O))
        rep.add("Klucze", f"{label}: każda pozycja ma zamówienie, każda płatność i status też (B-01)",
                L["order_number"].isin(O["order_number"]).all() and Pm["order_number"].isin(O["order_number"]).all() and S["order_number"].isin(O["order_number"]).all(), "")
        L["__q"] = L["quantity"].astype("int64"); L["__p"] = grosze(L["unit_price_net_pln"]); L["__d"] = grosze(L["product_discount_pln"])
        rep.add("Pozycje", f"{label}: quantity > 0; rabat produktowy między 0 a wartością pozycji; cena ≥ 0",
                ((L["__q"] > 0) & (L["__d"] >= 0) & (L["__d"] <= L["__q"] * L["__p"]) & (L["__p"] >= 0)).all(), "")
        ln = L.assign(l=L["line_no"].astype(int)).groupby("order_number")["l"].agg(["min", "max", "count"])
        rep.add("Pozycje", f"{label}: line_no od 1 bez przerw", ((ln["min"] == 1) & (ln["max"] == ln["count"])).all(), "")
        rep.add("Pozycje", f"{label}: każde zamówienie ma co najmniej jedną pozycję", O["order_number"].isin(L["order_number"]).all(), "")
        # oferty i ceny
        offers = C["offers.csv"]
        sk_all = set(cum["erp"]["skus.csv"]["sku_code"])
        rep.add("Oferty", f"{label}: kod oferty unikalny, wszystkie oferty wskazują SKU z katalogu (RZ-01)",
                offers["offer_code"].is_unique and offers[~offers["offer_code"].str.startswith("ERR-")]["sku_code"].isin(sk_all).all(), len(offers))
        rep.add("Oferty", f"{label}: pozycje wskazują tylko oferty ze słownika", L["offer_code"].isin(offers["offer_code"]).all(), "")
        pr = C["prices.csv"].copy()
        pr["__vf"] = pd.to_datetime(pr["valid_from"]); pr["__pr"] = grosze(pr["list_price_net_pln"])
        LL = L[~L["order_number"].str.startswith("CTL-")].merge(O[["order_number", "ordered_at"]], on="order_number")
        LL["__od"] = pd.to_datetime(LL["ordered_at"].str[:10])
        LL = LL.sort_values("__od")
        mg = pd.merge_asof(LL, pr.sort_values("__vf")[["offer_code", "__vf", "__pr"]], left_on="__od", right_on="__vf", by="offer_code")
        bad_pr = mg[(mg["__pr"].isna()) | (mg["__pr"] != mg["__p"])]
        rep.add("Ceny", f"{label}: cena przed rabatem w pozycji = cena z prices.csv obowiązująca w dniu zamówienia (poza kontrolnymi CTL-)", len(bad_pr) == 0, f"niezgodnych: {len(bad_pr)} z {len(mg)}")
        # promocje
        promos = set(C["promotions.csv"]["promotion_code"])
        pc = set(L.loc[L["promotion_code"] != "", "promotion_code"])
        rep.add("Promocje", f"{label}: kody promocji z pozycji istnieją w promotions.csv" + (", kody marketplace zaczynają się od MP-" if src == "marketplace" else ", kody sklepu nie zaczynają się od MP-"),
                pc <= promos and all((c.startswith("MP-") if src == "marketplace" else not c.startswith("MP-")) for c in promos), sorted(pc - promos)[:5])
        # płatności
        net = O.set_index("order_number")
        lnet = (L["__q"] * L["__p"] - L["__d"]).groupby(L["order_number"]).sum()
        onet = lnet - grosze(net["basket_discount_pln"]).reindex(lnet.index)
        ship = grosze(net["shipping_fee_pln"]).reindex(onet.index)
        exp_gross = ((onet + ship) * 123 + 50) // 100
        P2 = Pm.set_index("order_number")
        got = grosze(P2["amount_gross_pln"])
        cmp = pd.concat([got, exp_gross.rename("e")], axis=1, join="inner")
        ctl_pay = cmp[~cmp.index.str.startswith("CTL-")] if True else cmp
        rep.add("Płatności", f"{label}: kwota brutto = (netto zamówienia + dostawa) × 1,23, zaokrąglenie do grosza; kwota > 0",
                (cmp["amount_gross_pln"] == cmp["e"]).all() and (got > 0).all(), f"płatności: {len(Pm)}")
        rep.add("Płatności", f"{label}: wymiany nie mają płatności; płatność tylko do zamówień sprzedaży",
                not Pm["order_number"].isin(O.loc[O["order_type"] == "exchange", "order_number"]).any(), "")
        # statusy
        S["__t"] = pd.to_datetime(S["changed_at"], format="ISO8601", utc=True)
        dupl = S.duplicated(["order_number", "status_code"]).sum()
        rep.add("Statusy", f"{label}: najwyżej jedno przejście na status", dupl == 0, f"powtórzeń: {dupl}")
        pv = S.pivot(index="order_number", columns="status_code", values="__t")
        for c_ in ("placed", "paid", "shipped", "delivered", "cancelled"):
            if c_ not in pv.columns:
                pv[c_] = pd.NaT
        O2 = O.set_index("order_number")
        pv = pv.reindex(O2.index)
        ordt = pd.to_datetime(O2["ordered_at"], format="ISO8601", utc=True)
        payt = pd.to_datetime(Pm.set_index("order_number")["confirmed_at"], format="ISO8601", utc=True).reindex(O2.index)
        rep.add("Statusy", f"{label}: każde zamówienie ma status placed o czasie złożenia", (pv["placed"] == ordt).all(), "")
        rep.add("Statusy", f"{label}: status paid = potwierdzenie płatności (czas z payments.csv); płatność ma status paid",
                ((pv["paid"] == payt) | (pv["paid"].isna() & payt.isna())).all(), "")
        okt = ((pv["shipped"].isna() | (pv["shipped"] > pv["placed"])) & (pv["delivered"].isna() | (pv["delivered"] >= pv["shipped"]))
               & (pv["cancelled"].isna() | (pv["cancelled"] > pv["placed"])) & ~(pv["cancelled"].notna() & pv["shipped"].notna())
               & (pv["delivered"].isna() | pv["shipped"].notna()))
        rep.add("Statusy", f"{label}: kolejność czasu (wysyłka po złożeniu, doręczenie po wysyłce, anulowanie bez wysyłki)", okt.all(), f"naruszeń: {(~okt).sum()}")
        rep.add("Statusy", f"{label}: płatność nie wcześniej niż złożenie zamówienia", (payt.dropna() >= ordt.reindex(payt.dropna().index)).all(), "")
        # klienci
        cu = C["customers.csv"]
        refs = set(O.loc[O["customer_ref"] != "", "customer_ref"])
        rep.add("Klienci", f"{label}: customer_ref z zamówień istnieje w customers.csv", refs <= set(cu["customer_ref"]), sorted(refs - set(cu["customer_ref"]))[:5])
        if src == "shop":
            g = O[O["customer_ref"] == ""]
            rep.add("Klienci", "shop: gość (puste customer_ref) ma e-mail w guest_email", (g["guest_email"] != "").all(), f"gości: {len(g)}")
        else:
            rep.add("Klienci", "marketplace: każde zamówienie ma login kupującego (brak gości)", (O["customer_ref"] != "").all(), "")
            rep.add("Klienci", "marketplace: część klientów bez e-maila (maskowanie)", (cu["email"] == "").any(), f"bez e-maila: {(cu['email']=='').sum()}")
        # wymiany
        ex = O[O["order_type"] == "exchange"]
        exl = L[L["order_number"].isin(ex["order_number"])]
        orig = exl.merge(L[["order_number", "line_no", "offer_code"]], left_on=["original_order_number", "original_line_no"],
                         right_on=["order_number", "line_no"], how="left", suffixes=("", "_o"))
        rep.add("Wymiany", f"{label}: {len(ex)} wymian, każda z numerem sprawy RMA i pozycją pierwotną istniejącą w danych, ta sama oferta",
                (ex["rma_case_number"] != "").all() and orig["offer_code_o"].notna().all() and (orig["offer_code"] == orig["offer_code_o"]).all()
                and (exl["__p"] * exl["__q"] - exl["__d"] == 0).all(), "")
        if src == "marketplace":
            hasl = (L["commission_net_pln"] != "") if "commission_net_pln" in L else pd.Series(False, index=L.index)
            ord_c = O["order_commission_net_pln"] != ""
            rep.add("Prowizja (FR-29)", "marketplace: prowizja podana na zamówieniu, na pozycjach, w obu miejscach albo wcale",
                    ord_c.any() and hasl.any() and (~ord_c).any(), f"zamówienia z prowizją: {ord_c.sum()}, pozycje z prowizją: {hasl.sum()}, zamówienia bez prowizji zamówienia: {(~ord_c).sum()}")
    # SCD2 segmentu
    allcu = []
    for day in days:
        p = os.path.join(ddir, day, "shop", "customers.csv")
        t = read_csv(p); t["__day"] = day; allcu.append(t)
    A = pd.concat(allcu)
    A = A[~A["customer_ref"].str.startswith("ERR-")]
    multi = A.groupby("customer_ref").filter(lambda x: len(x) > 1)
    chg = multi.groupby("customer_ref").filter(lambda x: x["segment"].nunique() > 1)
    ok_scd = True
    for ref, grp in chg.groupby("customer_ref"):
        grp = grp.sort_values("__day")
        ok_scd &= grp["segment_since"].is_monotonic_increasing and grp["updated_at"].str[:10].is_monotonic_increasing
    rep.add("SCD2 segmentu", "klienci zmieniający segment mają w kolejnych dostawach późniejszą datę segment_since i updated_at", ok_scd and (chg["customer_ref"].nunique() > 0 or len(days) < 2), f"klientów ze zmianą segmentu: {chg['customer_ref'].nunique()}, dostaw: {len(days)}")
    _handoff_checks(root, cum, rep)
    _cost_checks(root, cum, rep, kc, model)
    if "K-501" in set(A["customer_ref"]):
        k5 = A[A["customer_ref"] == "K-501"].sort_values("__day")
        rep.add("SCD2 segmentu", "klient K-501: B2C do 31.10, B2B od 1.11 (przykład z etapu 4)", list(zip(k5["segment"], k5["segment_since"])) == [("B2C", "2026-01-10"), ("B2B", "2026-11-01")], list(zip(k5["segment"], k5["segment_since"])))
    # katalog
    E = cum["erp"]
    cat_ = E["categories.csv"]; cat_ = cat_[~cat_["category_code"].str.startswith("ERR-")]
    prd = E["products.csv"]; prd = prd[~prd["product_code"].str.startswith("ERR-")]
    sku = E["skus.csv"]; sku = sku[~sku["sku_code"].str.startswith("ERR-")]
    brd = E["brands.csv"]
    ean = E["sku_ean.csv"]; ean = ean[ean["ean"] != "5901234123450"]
    top = cat_[cat_["parent_category_code"] == ""]
    rep.add("Katalog", "kategorie: nadrzędna występuje wcześniej, próg zalegania slow_moving_days > 0", (cat_["slow_moving_days"].astype(int) > 0).all(), f"kategorii głównych: {len(top)}, podkategorii: {len(cat_) - len(top)}")
    rep.add("Katalog", "każdy produkt ma co najmniej jeden wariant, kody SKU i produktu unikalne", prd["product_code"].isin(sku["product_code"]).all() and sku["sku_code"].is_unique and prd["product_code"].is_unique, f"produktów: {len(prd)}, SKU: {len(sku)}")
    rep.add("Katalog", "EAN: 13 cyfr z poprawną cyfrą kontrolną, każdy wskazuje SKU z katalogu; SKU z wymianą EAN ma dwa aliasy",
            ean["sku_code"].isin(sku["sku_code"]).all() and ean["ean"].is_unique and (ean.groupby("sku_code").size() > 1).any(), f"aliasów EAN: {len(ean)}")
    bu = E["bundle_components.csv"]; bu = bu[~bu["component_sku_code"].str.startswith("ERR-")]
    rep.add("Katalog", "zestaw nie jest własnym składnikiem; składniki istnieją", (bu["bundle_sku_code"] != bu["component_sku_code"]).all() and bu["component_sku_code"].isin(sku["sku_code"]).all(), f"składników zestawów: {len(bu)}")
    wd = sku[sku["is_active"] == "false"]
    rep.add("Katalog", "wycofane SKU: is_active=false z datą withdrawn_on (FR-10), wiersz nie jest usuwany", (wd["withdrawn_on"] != "").all() and (len(wd) > 0 or not full), f"wycofanych: {len(wd)}")
    # skala
    all_o = pd.concat([cum["shop"]["orders.csv"].assign(ch="shop"), cum["marketplace"]["orders.csv"].assign(ch="marketplace")])
    all_o = clean(all_o)
    all_l = pd.concat([cum["shop"]["order_lines.csv"], cum["marketplace"]["order_lines.csv"]])
    all_l = clean(all_l)
    months = sorted(all_o["ordered_at"].str[:7].unique())
    first = all_o["ordered_at"].str[:10].min(); last = all_o["ordered_at"].str[:10].max()
    n_sale = int((all_o["order_type"] == "sale").sum())
    scale = (f"zamówień: {len(all_o)} (sprzedaż {n_sale}, wymiany {len(all_o) - n_sale}), pozycji: {len(all_l)}, "
             f"produktów: {len(prd)}, SKU: {len(sku)}, kategorii głównych: {len(top)}, marek: {len(brd)}, okres: {first} … {last} ({len(months)} mies.)")
    rep.add("Skala", "podsumowanie skali" + (" (kryteria karty GB-10: 24 miesiące, ≥100 000 zamówień, ≥2 000 produktów, 8 kategorii, 30 marek)" if full else ""),
            (not full) or (n_sale >= 100000 and len(prd) >= 2000 and len(top) == 8 and len(brd) == 30 and len(months) >= 24 and len(sku) >= 2000), scale)
    stats = dict(scale=scale, days=days, rows=n_rows_total, observed=len(observed), expected=len(expected),
                 observed_set=observed, expected_set=expected)
    return rep, stats


def _read_model_manifest(root, rep):
    """DEF-GB10-14/17: odczyt manifestu raz; błąd struktury to FAIL, nie wyjątek."""
    p = os.path.join(root, "model_wewnetrzny", "manifest.json")
    desc = "manifest modelu wewnętrznego: poprawny JSON, parametry, wersja i seed"
    try:
        with open(p, encoding="utf-8") as fh:
            model = json.load(fh)
        if not isinstance(model, dict):
            raise ValueError("manifest nie jest obiektem JSON")
        params = model.get("parameters")
        if not isinstance(params, dict) or type(params.get("seed")) is not int:
            raise ValueError("parameters musi być obiektem z całkowitym seed (nie bool)")
        version = model.get("generator_version")
        if not isinstance(version, str) or not version.strip():
            raise ValueError("brak poprawnego generator_version")
        if not isinstance(model.get("sha256"), dict) or not isinstance(model.get("row_counts"), dict):
            raise ValueError("sha256 i row_counts muszą być obiektami JSON")
    except (OSError, UnicodeError, ValueError) as exc:
        rep.add("Model wewnętrzny", desc, False, str(exc))
        return None
    rep.add("Model wewnętrzny", desc, True, f"wersja {version}, ziarno {params['seed']}")
    return model


def _fr01(total, weights):
    """FR-01 liczone niezależnie od generatora: podział metodą największych reszt, remis -> niższy numer pozycji."""
    W = sum(weights)
    if total <= 0 or W <= 0:
        return [0] * len(weights)
    base = [total * w // W for w in weights]
    for i in sorted(range(len(weights)), key=lambda i: (-(total * weights[i] % W), i))[:total - sum(base)]:
        base[i] += 1
    return base


def _cmp_sets(rep, grp, name, expected, actual_rows, keyf, fields):
    """Porównanie oczekiwanego kompletu rekordów z plikiem: braki, nadmiar, duplikaty, wartości pól."""
    act, dup = {}, []
    for rw in actual_rows:
        k = keyf(rw)
        if k in act:
            dup.append(k)
        act[k] = rw
    miss = [k for k in expected if k not in act]
    extra = [k for k in act if k not in expected]
    bad = [(k, f) for k in expected if k in act for f in fields if str(act[k][f]) != str(expected[k][f])]
    rep.add(grp, f"{name}: komplet rekordów (brakujące, nadmiarowe, zduplikowane) i zgodność pól {fields}",
            not (miss or extra or dup or bad),
            f"oczekiwanych: {len(expected)}, w pliku: {len(actual_rows)}, brak: {len(miss)} {miss[:3]}, nadmiar: {len(extra)} {extra[:3]}, "
            f"duplikaty: {len(dup)} {dup[:3]}, różne pola: {len(bad)} {bad[:3]}")


def _parse_required_csv(raw, columns):
    """Sprawdza surowy CSV przed pandas (który sam zmienia zduplikowane nagłówki)."""
    with io.StringIO(raw.decode("utf-8"), newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, None)
        if not header:
            raise ValueError("brak nagłówka CSV")
        duplicates = sorted(name for name, count in Counter(header).items() if count > 1)
        if duplicates:
            raise ValueError(f"zduplikowane kolumny: {duplicates}")
        missing = sorted(set(columns) - set(header))
        if missing:
            raise ValueError(f"brakujące kolumny: {missing}")
        for row in reader:
            if len(row) != len(header):
                raise ValueError(f"wiersz kończący się w linii {reader.line_num}: "
                                 f"{len(row)} pól zamiast {len(header)}")
    df = read_csv(io.BytesIO(raw))
    # Odrzucamy również rozbieżności interpretacji nagłówka przez parsery.
    if list(df.columns) != header:
        raise ValueError("nagłówek CSV odczytany niejednoznacznie")
    return df


def _read_handoff(pk, filename, columns, rep):
    """Brak pliku, błędny CSV lub nagłówek to niezaliczona kontrola."""
    desc = f"{filename}: plik i wymagane kolumny"
    try:
        with open(os.path.join(pk, filename), "rb") as fh:
            df = _parse_required_csv(fh.read(), columns)
    except (OSError, UnicodeError, ValueError, csv.Error, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        rep.add("Przekazanie", desc, False, str(exc))
        return None
    rep.add("Przekazanie", desc, True, f"wierszy: {len(df)}, nagłówek unikalny")
    return df


def _read_model_csv(mdir, filename, columns, model, rep):
    """DEF-GB10-16/17: sprawdź integralność i schemat przed użyciem wzorca."""
    desc = f"{filename}: integralność pliku referencyjnego (SHA-256, liczba wierszy, kolumny)"
    try:
        with open(os.path.join(mdir, filename), "rb") as fh:
            raw = fh.read()
        if model is None:
            raise ValueError("brak poprawnego manifestu modelu")
        sha = model["sha256"].get(filename)
        if not isinstance(sha, str) or hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("brak lub niezgodność SHA-256 z manifestem modelu")
        df = _parse_required_csv(raw, columns)
        count = model["row_counts"].get(filename)
        if type(count) is not int or count != len(df):
            raise ValueError(f"liczność z manifestu: {count!r}, rzeczywista: {len(df)}")
    except (OSError, UnicodeError, ValueError, csv.Error, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        rep.add("Model wewnętrzny", desc, False, str(exc))
        return None
    rep.add("Model wewnętrzny", desc, True, f"wierszy: {len(df)}, SHA-256 zgodny")
    return df


# Koszty przykładów z etapu 4 (SKU-A/B/C): dodawane przez eksport poza modelem wewnętrznym, jawnie wyliczone.
DEMO_COSTS = {("SKU-A", "2026-09-01"): "30.00", ("SKU-A", "2026-10-15"): "32.00",
              ("SKU-B", "2026-08-01"): "60.00", ("SKU-C", "2026-08-01"): "12.00"}
COST_COLS = ["sku_code", "valid_from", "unit_cost_net_pln", "has_receipts", "uwaga"]


def _cost_checks(root, cum, rep, kc, model):
    """DEF-GB10-13/15..17: koszty, klucze i komplet względem zweryfikowanego wzorca."""
    grp = "Przekazanie GB-11"
    # Nawet przy uszkodzonym przekazaniu sprawdź oba pliki referencyjne.
    mdir = os.path.join(root, "model_wewnetrzny")
    sk = _read_model_csv(mdir, "skus.csv", ["sku_id", "sku_code", "edge_case"], model, rep)
    ch = _read_model_csv(mdir, "erp_cost_history.csv", ["sku_id", "valid_from", "unit_cost_net"], model, rep)
    if kc is None:
        return
    rows = [r for _, r in kc.iterrows()]
    t = [r for r in rows if r["has_receipts"] == "true"]
    f = [r for r in rows if r["has_receipts"] == "false"]
    bad_flag = [r["sku_code"] for r in rows if r["has_receipts"] not in ("true", "false")]
    bad_t = [(r["sku_code"], r["valid_from"], r["unit_cost_net_pln"]) for r in t
             if not (_cost_date_ok(r["valid_from"]) and _positive_cost_ok(r["unit_cost_net_pln"]))]
    bad_f = [r["sku_code"] for r in f if r["valid_from"] != "" or r["unit_cost_net_pln"] != ""]
    rep.add(grp, "koszty SKU: flaga has_receipts true/false; przy true data RRRR-MM-DD i koszt dodatni w formacie kwoty; przy false puste data i koszt",
            not (bad_flag or bad_t or bad_f), f"wierszy: {len(rows)} (true {len(t)}, false {len(f)}); zła flaga: {bad_flag[:3]}, złe true: {bad_t[:3]}, złe false: {bad_f[:3]}")
    keys = [(r["sku_code"], r["valid_from"]) for r in rows]
    dup = sorted(k for k, n in Counter(keys).items() if n > 1)
    both = sorted({r["sku_code"] for r in t} & {r["sku_code"] for r in f})
    erp = set(cum["erp"]["skus.csv"]["sku_code"]) if "skus.csv" in cum["erp"] else set()
    unknown = sorted({r["sku_code"] for r in rows} - erp)
    rep.add(grp, "koszty SKU: klucz (SKU, valid_from) unikalny, SKU nie ma jednocześnie kosztu i flagi braku przyjęć, każde SKU istnieje w katalogu ERP",
            not (dup or both or unknown), f"duplikaty: {dup[:3]}, sprzeczne flagi: {both[:3]}, SKU spoza katalogu: {unknown[:3]}")
    if sk is None or ch is None:
        return
    # Słownik oczekiwanych rekordów nie może po cichu zgubić duplikatów.
    bad_sku = not (sk["sku_id"].is_unique and sk["sku_code"].is_unique) or (
        (sk["sku_id"] == "") | (sk["sku_code"] == "")).any()
    dup_cost = ch.duplicated(["sku_id", "valid_from"], keep=False)
    unknown_id = sorted(set(ch["sku_id"]) - set(sk["sku_id"]))
    bad_cost = [(i, vf, c) for i, vf, c in zip(ch["sku_id"], ch["valid_from"], ch["unit_cost_net"])
                if not (_cost_date_ok(vf) and _positive_cost_ok(c))]
    missing_ids = set(sk.loc[sk["edge_case"] == "MISSING_COST", "sku_id"])
    both_model = sorted(set(ch["sku_id"]) & missing_ids)
    ref_ok = not (bad_sku or dup_cost.any() or unknown_id or bad_cost or both_model)
    rep.add("Model wewnętrzny", "klucze wzorca kosztów: unikalność SKU i (sku_id, valid_from), poprawne referencje, daty i kwoty",
            ref_ok, f"błędne klucze SKU: {bad_sku}, duplikaty kosztów: {int(dup_cost.sum())}, "
            f"nieznane sku_id: {unknown_id[:3]}, błędne koszty: {bad_cost[:3]}, "
            f"historia dla MISSING_COST: {both_model[:3]}")
    if not ref_ok:
        return
    code_of = dict(zip(sk["sku_id"], sk["sku_code"]))
    # Kwoty są już kanonicznymi tekstami z dwoma miejscami po przecinku;
    # porównanie bez float nie maskuje błędnego formatu lub zaokrąglenia.
    exp = {(code_of[i], vf): dict(unit_cost_net_pln=c, has_receipts="true")
           for i, vf, c in zip(ch["sku_id"], ch["valid_from"], ch["unit_cost_net"])}
    for c in sk.loc[sk["edge_case"] == "MISSING_COST", "sku_code"]:
        exp[(c, "")] = dict(unit_cost_net_pln="", has_receipts="false")
    if {"SKU-A", "SKU-B", "SKU-C"} <= erp:
        for k, v in DEMO_COSTS.items():
            exp[k] = dict(unit_cost_net_pln=v, has_receipts="true")
    _cmp_sets(rep, grp, "koszty SKU względem historii kosztu modelu wewnętrznego, SKU MISSING_COST i przykładów SKU-A/B/C (DEF-GB10-13)",
              exp, rows, lambda r: (r["sku_code"], r["valid_from"]), ["unit_cost_net_pln", "has_receipts"])


def _cost_date_ok(value):
    return bool(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) and _date_ok(value))


def _positive_cost_ok(value):
    return bool(re.fullmatch(r"[0-9]+\.[0-9]{2}", value) and any(c in "123456789" for c in value))


def _date_ok(x):
    try:
        dt.date.fromisoformat(x)
        return True
    except ValueError:
        return False


def _handoff_checks(root, cum, rep):
    """Oczekiwane rekordy GB-11 i GB-12 wyznaczone niezależnie z dostaw (DEF-01, 02, 06-12)."""
    pk = os.path.join(root, "przekazanie")
    g11 = _read_handoff(pk, "GB-11_zamowienia_do_paczek.csv", HANDOFF11, rep)
    g12 = _read_handoff(pk, "GB-12_sprawy_do_wygenerowania.csv", HANDOFF12, rep)
    fr = _read_handoff(pk, "GB-12_pozycje_bez_korekty.csv", HANDOFF_FREE, rep)
    if any(df is None for df in (g11, g12, fr)):
        return
    chan = {"SHOP": "shop", "MARKETPLACE": "marketplace"}
    last_day = sorted(os.listdir(os.path.join(root, "dostawy")))[-1]
    exp11, exp_pc, exp_free, exp_cx = {}, {}, {}, {}
    for ch, src in chan.items():
        C = cum[src]
        O = C["orders.csv"]
        O = O[~O["order_number"].str.startswith("ERR-")]
        L = C["order_lines.csv"]
        L = L[L["order_number"].isin(set(O["order_number"]))]
        sku_of = dict(zip(C["offers.csv"]["offer_code"], C["offers.csv"]["sku_code"]))
        S = C["order_status_history.csv"]
        st = {}
        for onum, code, ts in zip(S["order_number"], S["status_code"], S["changed_at"]):
            st.setdefault(onum, {})[code] = ts
        paid = set(C["payments.csv"]["order_number"])
        lines_by = {}
        for rw in L.itertuples(index=False):
            lines_by.setdefault(rw.order_number, []).append(rw)
        Oi = O.set_index("order_number")
        for onum, ls in lines_by.items():
            ls.sort(key=lambda x: int(x.line_no))
            so = st.get(onum, {})
            cancelled = "cancelled" in so
            o = Oi.loc[onum]
            if not cancelled:      # GB-11: każda pozycja zamówienia, które w horyzoncie dostaw nie jest anulowane
                for x in ls:
                    exp11[(ch, onum, x.line_no)] = dict(quantity=x.quantity, sku_code=sku_of.get(x.offer_code), offer_code=x.offer_code,
                                                        order_type=o["order_type"], ordered_at=o["ordered_at"], paid_at=so.get("paid", ""),
                                                        shipped_at=so.get("shipped", ""), delivered_at=so.get("delivered", ""))
            if cancelled and onum in paid and o["order_type"] == "sale":   # GB-12: korekta płatności po anulowaniu
                nets = [int(x.unit_price_net_pln.replace(".", "")) * int(x.quantity) - int(x.product_discount_pln.replace(".", "")) for x in ls]
                alloc = _fr01(int(o["basket_discount_pln"].replace(".", "")), nets)
                for x, n, a in zip(ls, nets, alloc):
                    row = dict(quantity=x.quantity, sku_code=sku_of.get(x.offer_code), reported_on=so["cancelled"][:10])
                    if n - a > 0:
                        exp_pc[(ch, onum, x.line_no)] = dict(row, correction_net_pln=f"{(n - a) // 100}.{(n - a) % 100:02d}")
                    else:
                        exp_free[(ch, onum, x.line_no)] = dict(quantity=x.quantity, sku_code=sku_of.get(x.offer_code))
            if o["order_type"] == "exchange":
                for x in ls:
                    exp_cx[(ch, x.original_order_number, x.original_line_no)] = dict(
                        case_number=o["rma_case_number"], exchange_order_number=onum,
                        sku_code=sku_of.get(x.offer_code), quantity=x.quantity,
                        reported_on=(dt.date.fromisoformat(o["ordered_at"][:10]) - dt.timedelta(days=1)).isoformat())
    g12k = lambda r: (r["channel_code"], r["order_number"], r["order_line_no"])
    invalid_type = ~g12["case_type"].isin(["payment_correction", "complaint"])
    rep.add("Przekazanie GB-12", "dopuszczalne typy spraw (DEF-10)", not invalid_type.any(),
            g12.loc[invalid_type, ["case_number", "case_type"]].head(4).to_dict("records"))
    pc = [r for _, r in g12[g12["case_type"] == "payment_correction"].iterrows()]
    cx = [r for _, r in g12[g12["case_type"] == "complaint"].iterrows()]
    # Typ sprawy wyznacza rozstrzygnięcie, metodę realizacji i pola wymagane/puste.
    bad_pc = [g12k(r) for r in pc if (r["resolution_code"], r["fulfilment_method"], r["exchange_order_number"])
              != ("refund", "bank_transfer", "")]
    bad_cx = [g12k(r) for r in cx if (r["resolution_code"], r["fulfilment_method"], r["correction_net_pln"])
              != ("replacement", "exchange_order", "") or not r["exchange_order_number"]]
    rep.add("Przekazanie GB-12", "korekty płatności: rozstrzygnięcie refund, bank_transfer, brak zamówienia wymiany (DEF-10)",
            not bad_pc, bad_pc[:4])
    rep.add("Przekazanie GB-12", "reklamacje z wymianą: replacement, exchange_order, numer wymiany, brak kwoty korekty (DEF-10)",
            not bad_cx, bad_cx[:4])
    invalid_id = ~g12["case_number"].str.fullmatch(r"RMA-[0-9]{6,}")
    rep.add("Przekazanie GB-12", "identyfikator RMA obowiązkowy i w formacie generatora (DEF-12)", not invalid_id.any(),
            g12.loc[invalid_id, ["order_number", "case_number"]].head(4).to_dict("records"))
    # Jeden numer może być na wielu pozycjach tej samej sprawy, ale nie może
    # wskazywać innego zamówienia, typu sprawy ani zamówienia wymiany.
    owners = g12[["case_number", "case_type", "channel_code", "order_number", "exchange_order_number"]].drop_duplicates()
    collisions = owners[owners["case_number"].duplicated(keep=False)]
    rep.add("Przekazanie GB-12", "identyfikator RMA jednoznacznie wskazuje sprawę w obu kanałach i typach (DEF-12)",
            collisions.empty, collisions.head(4).to_dict("records"))
    rep.add("Przekazanie GB-12", "korekty płatności: kwoty dodatnie w formacie kwoty (DEF-02)",
            all(re.fullmatch(r"\d+\.\d{2}", r["correction_net_pln"]) and grosze(pd.Series([r["correction_net_pln"]]))[0] > 0 for r in pc),
            f"korekt: {len(pc)}")
    _cmp_sets(rep, "Przekazanie GB-12", "korekty płatności (kwota po FR-01 dla każdej pozycji, ilość, SKU, data = dzień anulowania; DEF-01, DEF-06, DEF-07)",
              exp_pc, pc, g12k, ["correction_net_pln", "quantity", "sku_code", "reported_on"])
    bad_case = {}
    for r in pc:
        bad_case.setdefault((r["channel_code"], r["order_number"]), set()).add(r["case_number"])
    nums = [next(iter(v)) for v in bad_case.values() if len(v) == 1]
    rep.add("Przekazanie GB-12", "korekty płatności: jedna sprawa na zamówienie, numery spraw unikalne między zamówieniami",
            all(len(v) == 1 for v in bad_case.values()) and len(nums) == len(set(nums)), f"zamówień z korektą: {len(bad_case)}")
    cancel_after = [r for r in pc if r["reported_on"] > last_day]
    rep.add("Przekazanie GB-12", f"korekty płatności nie wybiegają poza horyzont dostaw (ostatnia dostawa {last_day}; DEF-09)",
            not cancel_after, [(r["order_number"], r["reported_on"]) for r in cancel_after[:4]])
    _cmp_sets(rep, "Przekazanie GB-12", "sprawy reklamacyjne dla wymian (numer RMA, pozycja pierwotna, zamówienie wymiany, SKU, data; DEF-10)",
              exp_cx, cx, g12k, ["case_number", "exchange_order_number", "sku_code", "quantity", "reported_on"])
    _cmp_sets(rep, "Przekazanie GB-12", "pozycje bezpłatne pominięte w korektach (DEF-08)",
              exp_free, [r for _, r in fr.iterrows()], g12k, ["quantity", "sku_code"])
    _cmp_sets(rep, "Przekazanie GB-11", "pozycje do paczek (nieanulowane zamówienia; dane zamówienia i czasy zdarzeń = dostawy; DEF-07, DEF-11)",
              exp11, [r for _, r in g11.iterrows()], lambda r: (r["channel_code"], r["order_number"], r["line_no"]),
              ["quantity", "sku_code", "offer_code", "order_type", "ordered_at", "paid_at", "shipped_at", "delivered_at"])
    # Pola planistyczne i logistyczne nie występują w orders.csv: sprawdzamy
    # domeny, spójność między pozycjami i poprawność planowanej daty.
    future = g11[["ordered_at", "paid_at", "shipped_at", "delivered_at"]].apply(
        lambda c: c.str[:10] > last_day).any(axis=1)
    rep.add("Przekazanie GB-11", "daty zdarzeń nie wybiegają poza horyzont dostaw (DEF-11)",
            not future.any(), g11.loc[future, ["order_number", "line_no"]].head(4).to_dict("records"))
    bad_delivery = (~g11["delivery_method"].isin(["courier", "parcel_locker"])
                    | (g11["delivery_voivodeship"].map(TERYT_VOI) != g11["region_teryt"])
                    | (g11["promised_delivery_on"] == "")
                    | bad_mask(g11["promised_delivery_on"], T_DATA)
                    | (g11["promised_delivery_on"] < g11["ordered_at"].str[:10]))
    rep.add("Przekazanie GB-11", "domena sposobu dostawy, zgodność województwa z TERYT i data obiecana (DEF-11)",
            not bad_delivery.any(), g11.loc[bad_delivery, ["order_number", "line_no"]].head(4).to_dict("records"))
    delivery_fields = ["promised_delivery_on", "delivery_method", "delivery_voivodeship", "region_teryt"]
    logistics = g11[["channel_code", "order_number"] + delivery_fields].drop_duplicates()
    inconsistent = logistics[logistics.duplicated(["channel_code", "order_number"], keep=False)]
    rep.add("Przekazanie GB-11", "dane logistyczne spójne między pozycjami zamówienia (DEF-11)",
            inconsistent.empty, inconsistent.head(4).to_dict("records"))


def _upsert(cum, src, fn, new, kc):
    df = new.get((src, fn))
    if df is None or not len(df):
        cum[src].setdefault(fn, pd.DataFrame(columns=[c for c in (df.columns if df is not None else [])]))
        return
    old = cum[src].get(fn)
    both = df if old is None or not len(old) else pd.concat([old, df])
    if "__k" not in both.columns:
        both["__k"] = key_str(both, kc)
    cum[src][fn] = both.drop_duplicates("__k", keep="last")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--full", action="store_true", help="sprawdź kryteria wolumenowe karty GB-10")
    ap.add_argument("--raport")
    a = ap.parse_args(argv)
    rep, st = run(a.root, a.full)
    ok = sum(1 for r in rep.rows if r[2])
    print(f"Kontrole: {ok}/{len(rep.rows)} zaliczonych")
    for g_, d_, o_, det in rep.rows:
        print(("  OK   " if o_ else "  BŁĄD ") + f"[{g_}] {d_}" + (f"  → {det}" if (not o_ or g_ == 'Skala') and det else ""))
    if a.raport:
        L = [f"# GB-10: wynik walidacji dostaw z kontraktem (etap 5)\n", f"Katalog: `{os.path.basename(os.path.abspath(a.root))}`. Dostawy: {', '.join(st['days'])}. "
             f"Kontrole zaliczone: **{ok}/{len(rep.rows)}**.\n", f"Skala: {st['scale']}.\n",
             f"Przypadki kontrolne: oczekiwane {st['expected']}, wykryte {st['observed']} (w tym błędy poza listą oczekiwanych: patrz kontrola „dane są czyste”).\n",
             "| Grupa | Kontrola | Wynik | Szczegół |", "|---|---|---|---|"]
        for g_, d_, o_, det in rep.rows:
            L.append(f"| {g_} | {d_} | {'✔' if o_ else '✘'} | {str(det).replace('|', '/')} |")
        open(a.raport, "w", encoding="utf-8").write("\n".join(L) + "\n")
    return 0 if not rep.failed else 1


if __name__ == "__main__":
    sys.exit(main())
