"""Rysuje diagramy ERD modelu logicznego GadgetBox (etap 4, GB-09).

Źródłem prawdy jest słownik TABELE (kolumny, klucze, typy logiczne) i lista DIAGRAMY.
Uruchomienie (wymaga Pillow: pip install pillow):

    python docs/data-model/diagramy/rysuj_model_logiczny.py

Zapis kolumny: "nazwa typ [PK] [UK|UK1|UK2] [FK tabela | FK? tabela] [?]"
  PK  - część klucza głównego,   UK/UK1 - klucz unikalny (ta sama cyfra = klucz złożony),
  FK  - klucz obcy NOT NULL,     FK?    - klucz obcy opcjonalny,   ? - wartość opcjonalna.
Typy logiczne: id, klucz, kod, tekst, data, czas, kwota, liczba, flaga (fizyczne typy w etapie 6).
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rysuj_model_koncepcyjny import (  # noqa: E402
    AREAS, LINE, MUTED, S, TEXT, dashed_rect, font, line, marker, sc,
)

OUT = Path(__file__).resolve().parent

F_TITLE = font("segoeuib.ttf", 24)
F_SUB = font("segoeui.ttf", 14)
F_HEAD = font("segoeuib.ttf", 14)
F_COL = font("segoeui.ttf", 12)
F_KEY = font("segoeuib.ttf", 10)
F_TYPE = font("segoeuii.ttf", 11)
F_LEG = font("segoeui.ttf", 13)

W = 330
HEAD = 32
ROW = 21

STREFY = {
    **{k: (v[0], v[1], v[2]) for k, v in AREAS.items()},
    "FAKT": ("mart: fakt", (222, 235, 255), (7, 71, 166)),
    "WYM": ("mart: wymiar", (227, 252, 239), (0, 102, 68)),
}

# ------------------------------------------------------------------ tabele
TABELE: dict[str, tuple[str, list[str]]] = {
    # --- A: produkt i asortyment
    "core.category": ("A", [
        "category_id id PK", "category_code kod UK", "category_name tekst",
        "parent_category_id id FK? core.category", "slow_moving_days liczba ?", "is_active flaga"]),
    "core.brand": ("A", ["brand_id id PK", "brand_code kod UK", "brand_name tekst"]),
    "core.product": ("A", [
        "product_id id PK", "product_code kod UK", "product_name tekst",
        "category_id id FK core.category", "brand_id id FK core.brand"]),
    "core.sku": ("A", [
        "sku_id id PK", "sku_code kod UK", "product_id id FK core.product", "variant_name tekst",
        "is_bundle flaga", "is_seasonal flaga", "is_active flaga", "withdrawn_on data ?"]),
    "core.sku_alias": ("A", [
        "sku_alias_id id PK", "source_system kod UK1", "alias_type kod UK1", "alias_code kod UK1",
        "sku_id id FK core.sku"]),
    "core.bundle_component": ("A", [
        "bundle_sku_id id PK FK core.sku", "component_sku_id id PK FK core.sku", "quantity liczba"]),
    "core.sku_cost_version": ("A", [
        "sku_cost_version_id id PK", "sku_id id UK1 FK core.sku", "valid_from data UK1",
        "valid_to data ?", "is_current flaga", "unit_cost_pln kwota", "is_complete flaga"]),
    "core.sku_price_version": ("A", [
        "sku_price_version_id id PK", "sku_id id UK1 FK core.sku", "channel_id id UK1 FK core.channel",
        "valid_from data UK1", "valid_to data ?", "is_current flaga", "list_price_net_pln kwota"]),
    # --- B: sprzedaż
    "core.channel": ("B", ["channel_id id PK", "channel_code kod UK", "channel_name tekst"]),
    "core.sales_order": ("B", [
        "order_id id PK", "channel_id id UK1 FK core.channel", "order_number kod UK1", "order_type kod",
        "is_guest flaga", "customer_id id FK? core.customer", "session_id id FK? core.web_session",
        "rma_case_id id FK? core.rma_case", "ordered_at czas", "paid_at czas ?", "current_status kod",
        "basket_discount_pln kwota", "shipping_fee_pln kwota", "source_commission_pln kwota ?",
        "unassigned_commission_pln kwota", "run_id id"]),
    "core.sales_payment": ("B", [
        "payment_id id PK", "order_id id UK1 FK core.sales_order", "source_payment_id kod UK1",
        "confirmed_at czas", "amount_pln kwota", "run_id id"]),
    "core.sales_order_status": ("B", [
        "order_status_id id PK", "order_id id UK1 FK core.sales_order", "status_code kod UK1", "changed_at czas UK1",
        "run_id id"]),
    "core.sales_order_line": ("B", [
        "order_line_id id PK", "order_id id UK1 FK core.sales_order", "line_no liczba UK1",
        "sku_id id FK core.sku", "source_sku_code kod", "promotion_id id FK? core.promotion",
        "original_order_line_id id FK? core.sales_order_line", "quantity liczba",
        "unit_price_net_pln kwota", "product_discount_pln kwota", "basket_discount_alloc_pln kwota",
        "line_net_pln kwota", "unit_cost_pln kwota ?", "cost_status kod", "commission_pln kwota ?", "run_id id"]),
    "core.promotion": ("B", [
        "promotion_id id PK", "promotion_code kod UK", "promotion_name tekst", "valid_from data",
        "valid_to data ?"]),
    "core.sales_correction": ("B", [
        "correction_id id PK", "order_line_id id FK core.sales_order_line", "rma_line_id id UK FK core.rma_line",
        "approved_on data", "quantity liczba", "net_amount_pln kwota", "cost_amount_pln kwota ?",
        "returned_to_stock flaga"]),
    "core.sales_plan": ("B", [
        "plan_id id PK", "plan_month data UK1", "channel_id id UK1 FK? core.channel", "plan_version kod UK1",
        "net_plan_pln kwota"]),
    # --- C: klienci, ruch, marketing
    "core.customer": ("C", [
        "customer_id id PK", "customer_hash kod UK", "city tekst ?", "postal_code kod ?",
        "first_paid_at czas ?"]),
    "core.customer_segment_version": ("C", [
        "customer_segment_version_id id PK", "customer_id id UK1 FK core.customer", "valid_from data UK1",
        "valid_to data ?", "is_current flaga", "segment kod"]),
    "core.customer_channel_account": ("C", [
        "account_id id PK", "channel_id id UK1 FK core.channel", "account_hash kod UK1",
        "customer_id id FK core.customer"]),
    "core.web_session": ("C", [
        "session_id id PK", "source_session_id kod UK", "started_at czas", "device kod",
        "traffic_source kod ?", "medium kod ?", "campaign_id id FK? core.campaign", "has_consent flaga"]),
    "core.web_event": ("C", [
        "event_id id PK", "source_event_id kod UK", "session_id id FK core.web_session", "event_type kod",
        "event_at czas", "sku_id id FK? core.sku", "has_consent flaga"]),
    "core.cart": ("C", [
        "cart_id id PK", "source_cart_id kod UK", "session_id id FK core.web_session",
        "order_id id UK FK? core.sales_order", "created_at czas", "item_count liczba"]),
    "core.campaign": ("C", [
        "campaign_id id PK", "campaign_code kod UK", "platform kod", "campaign_name tekst", "source kod",
        "medium kod"]),
    "core.campaign_cost": ("C", [
        "campaign_id id PK FK core.campaign", "cost_date data PK", "cost_net_pln kwota", "run_id id"]),
    # --- D: magazyn i logistyka
    "core.warehouse": ("D", ["warehouse_id id PK", "warehouse_code kod UK", "warehouse_name tekst"]),
    "core.stock_file": ("D", [
        "stock_file_id id PK", "warehouse_id id UK1 FK core.warehouse", "snapshot_date data UK1",
        "load_file_id id FK staging.load_file", "row_count liczba"]),
    "core.stock_snapshot": ("D", [
        "stock_file_id id PK FK core.stock_file", "sku_id id PK FK core.sku", "qty_physical liczba",
        "qty_reserved liczba", "qty_available liczba", "qty_damaged liczba"]),
    "core.goods_receipt": ("D", [
        "receipt_id id PK", "source_receipt_id kod UK", "warehouse_id id FK core.warehouse",
        "sku_id id FK core.sku", "received_on data", "quantity liczba", "unit_cost_pln kwota",
        "is_cost_complete flaga"]),
    "core.carrier": ("D", ["carrier_id id PK", "carrier_code kod UK", "carrier_name tekst"]),
    "core.shipment": ("D", [
        "shipment_id id PK", "source_shipment_id kod UK", "order_id id FK core.sales_order",
        "warehouse_id id FK core.warehouse", "carrier_id id FK core.carrier", "delivery_method kod",
        "split_reason kod ?", "shipped_at czas ?", "delivered_at czas ?", "promised_delivery_on data",
        "region kod", "shipment_cost_pln kwota ?"]),
    "core.shipment_line": ("D", [
        "shipment_id id PK FK core.shipment", "order_line_id id PK FK core.sales_order_line", "quantity liczba"]),
    # --- E: zwroty i reklamacje
    "core.rma_case": ("E", [
        "rma_case_id id PK", "channel_id id UK1 FK core.channel", "source_case_id kod UK1",
        "order_id id FK core.sales_order", "case_type kod", "source_type_code kod", "reported_at czas"]),
    "core.rma_line": ("E", [
        "rma_line_id id PK", "rma_case_id id UK1 FK core.rma_case", "line_no liczba UK1",
        "order_line_id id FK core.sales_order_line", "unit_id id FK? core.item_unit", "quantity liczba",
        "resolution_code kod ?", "fulfilment_method kod", "reported_reason_id id FK? core.return_reason",
        "verified_reason_id id FK? core.return_reason", "source_reason_code kod ?", "reported_on data",
        "verified_on data ?", "decided_on data ?", "returned_to_sale_on data ?",
        "correction_net_pln kwota ?"]),
    "core.rma_status": ("E", [
        "rma_status_id id PK", "rma_case_id id UK1 FK core.rma_case", "status_code kod UK1", "changed_at czas UK1"]),
    "core.return_reason": ("E", [
        "reason_id id PK", "reason_code kod UK", "reason_name tekst", "is_quality flaga"]),
    "core.item_unit": ("E", [
        "unit_id id PK", "sku_id id UK1 FK core.sku", "serial_number kod UK1",
        "order_line_id id FK? core.sales_order_line"]),
    # --- F: ładowanie i dane wspólne
    "staging.load_run": ("F", [
        "run_id id PK", "source_system kod", "started_at czas", "finished_at czas ?", "status kod"]),
    "staging.load_count": ("F", [
        "run_id id PK FK staging.load_run", "step kod PK", "table_name kod PK", "rows_read liczba",
        "rows_accepted liczba", "rows_rejected liczba"]),
    "staging.load_file": ("F", [
        "load_file_id id PK", "run_id id FK staging.load_run", "source_system kod UK1", "file_name tekst",
        "file_hash kod UK1", "scope_code kod", "data_date data", "row_count liczba"]),
    "staging.reject_log": ("F", [
        "reject_id id PK", "run_id id FK staging.load_run", "step kod", "source_system kod", "table_name kod",
        "record_key tekst", "kind kod", "reason_code kod", "reason_text tekst", "logged_at czas"]),
    "core.source_completeness": ("F", [
        "completeness_id id PK", "source_system kod UK1", "channel_id id UK1 FK? core.channel",
        "complete_through data", "updated_run_id id"]),
    "core.calendar_day": ("F", [
        "date_day data PK", "iso_week liczba", "month_start data", "year liczba", "is_working_day flaga",
        "is_holiday flaga", "holiday_name tekst ?"]),
    # --- mart: wymiary
    "mart.dim_date": ("WYM", [
        "date_key klucz PK", "date_day data UK", "iso_week liczba", "month_start data", "year liczba",
        "is_working_day flaga", "is_holiday flaga"]),
    "mart.dim_product": ("WYM", [
        "product_key klucz PK", "sku_id id UK1", "sku_code kod", "sku_name tekst", "product_name tekst",
        "brand_name tekst", "category_id id", "category_name tekst", "subcategory_name tekst ?",
        "is_bundle flaga", "is_seasonal flaga", "is_active flaga", "unit_cost_pln kwota ?",
        "valid_from data UK1", "valid_to data ?", "is_current flaga"]),
    "mart.dim_customer": ("WYM", [
        "customer_key klucz PK", "customer_id id UK1", "segment kod", "city tekst ?", "postal_code kod ?",
        "valid_from data UK1", "valid_to data ?", "is_current flaga"]),
    "mart.dim_channel": ("WYM", ["channel_key klucz PK", "channel_code kod UK", "channel_name tekst"]),
    "mart.dim_campaign": ("WYM", [
        "campaign_key klucz PK", "campaign_code kod UK", "platform kod", "campaign_name tekst",
        "source kod", "medium kod"]),
    "mart.dim_promotion": ("WYM", ["promotion_key klucz PK", "promotion_code kod UK", "promotion_name tekst"]),
    "mart.dim_warehouse": ("WYM", ["warehouse_key klucz PK", "warehouse_code kod UK", "warehouse_name tekst"]),
    "mart.dim_carrier": ("WYM", ["carrier_key klucz PK", "carrier_code kod UK", "carrier_name tekst"]),
    "mart.dim_return_reason": ("WYM", [
        "reason_key klucz PK", "reason_code kod UK", "reason_name tekst", "is_quality flaga"]),
    # --- mart: fakty
    "mart.fact_sales_line": ("FAKT", [
        "order_line_id id PK", "order_id id", "order_number kod", "sale_date_key klucz FK mart.dim_date",
        "order_date_key klucz FK mart.dim_date", "product_key klucz FK mart.dim_product",
        "customer_key klucz FK mart.dim_customer", "channel_key klucz FK mart.dim_channel",
        "campaign_key klucz FK mart.dim_campaign", "promotion_key klucz FK mart.dim_promotion",
        "is_first_order flaga", "quantity liczba", "gross_value_pln kwota", "product_discount_pln kwota",
        "basket_discount_pln kwota", "line_net_pln kwota", "unit_cost_pln kwota ?", "cogs_pln kwota ?",
        "cost_status kod", "commission_pln kwota ?", "shipment_cost_pln kwota ?", "run_id id"]),
    "mart.fact_order": ("FAKT", [
        "order_id id PK", "order_number kod", "order_type kod", "order_date_key klucz FK mart.dim_date",
        "sale_date_key klucz FK mart.dim_date", "channel_key klucz FK mart.dim_channel",
        "customer_key klucz FK mart.dim_customer", "campaign_key klucz FK mart.dim_campaign",
        "session_id id ?", "is_paid flaga", "is_cancelled_before_payment flaga",
        "source_commission_pln kwota ?", "unassigned_commission_pln kwota", "run_id id"]),
    "mart.fact_source_reconciliation": ("FAKT", [
        "reconciliation_id id PK", "month_date_key klucz FK mart.dim_date",
        "channel_key klucz FK mart.dim_channel", "record_type kod", "source_record_id kod",
        "source_amount_pln kwota", "reported_amount_pln kwota", "difference_pln kwota", "reason_code kod",
        "reason_text tekst", "run_id id", "load_file_id id ?", "row_no liczba ?"]),
    "mart.fact_sales_correction": ("FAKT", [
        "correction_id id PK", "order_line_id id", "approval_date_key klucz FK mart.dim_date",
        "sale_date_key klucz FK mart.dim_date", "product_key klucz FK mart.dim_product",
        "customer_key klucz FK mart.dim_customer", "channel_key klucz FK mart.dim_channel",
        "quantity liczba", "net_amount_pln kwota", "cogs_reversal_pln kwota ?", "returned_to_stock flaga",
        "is_payment_correction flaga"]),
    "mart.fact_stock_daily": ("FAKT", [
        "date_key klucz PK FK mart.dim_date", "warehouse_key klucz PK FK mart.dim_warehouse",
        "product_key klucz PK FK mart.dim_product", "qty_physical liczba", "qty_reserved liczba",
        "qty_available liczba", "qty_damaged liczba", "unit_cost_pln kwota ?", "stock_value_pln kwota ?",
        "is_available flaga"]),
    "mart.fact_stock_file": ("FAKT", [
        "date_key klucz PK FK mart.dim_date", "warehouse_key klucz PK FK mart.dim_warehouse",
        "file_status kod", "row_count liczba ?", "missing_rows liczba ?"]),
    "mart.fact_goods_receipt": ("FAKT", [
        "receipt_id id PK", "date_key klucz FK mart.dim_date", "warehouse_key klucz FK mart.dim_warehouse",
        "product_key klucz FK mart.dim_product", "quantity liczba", "unit_cost_pln kwota"]),
    "mart.fact_shipment": ("FAKT", [
        "shipment_id id PK", "order_id id", "channel_key klucz FK mart.dim_channel",
        "warehouse_key klucz FK mart.dim_warehouse", "carrier_key klucz FK mart.dim_carrier",
        "order_date_key klucz FK mart.dim_date", "ship_date_key klucz FK mart.dim_date",
        "delivery_date_key klucz FK mart.dim_date", "promised_date_key klucz FK mart.dim_date",
        "region kod", "delivery_method kod", "shipped_by_cutoff flaga ?", "is_on_time flaga ?",
        "working_days_to_delivery liczba ?", "shipment_cost_pln kwota ?", "units liczba"]),
    "mart.fact_sales_plan": ("FAKT", [
        "month_date_key klucz PK FK mart.dim_date", "channel_key klucz PK FK mart.dim_channel",
        "plan_version kod PK", "net_plan_pln kwota"]),
    "mart.fact_web_session": ("FAKT", [
        "session_id id PK", "date_key klucz FK mart.dim_date", "campaign_key klucz FK mart.dim_campaign",
        "device kod", "traffic_source kod", "medium kod", "has_consent flaga", "reached_product_view flaga",
        "reached_add_to_cart flaga", "reached_checkout flaga", "placed_order flaga", "event_count liczba"]),
    "mart.fact_product_funnel_daily": ("FAKT", [
        "date_key klucz PK FK mart.dim_date", "product_key klucz PK FK mart.dim_product",
        "product_views liczba", "add_to_cart liczba", "purchased_lines liczba"]),
    "mart.fact_cart": ("FAKT", [
        "cart_id id PK", "created_date_key klucz FK mart.dim_date", "item_count liczba",
        "is_converted flaga", "is_abandoned flaga"]),
    "mart.fact_campaign_cost": ("FAKT", [
        "date_key klucz PK FK mart.dim_date", "campaign_key klucz PK FK mart.dim_campaign",
        "cost_net_pln kwota"]),
    "mart.fact_rma_line": ("FAKT", [
        "rma_line_id id PK", "rma_case_id id", "case_type kod", "order_line_id id",
        "report_date_key klucz FK mart.dim_date", "verify_date_key klucz FK mart.dim_date",
        "sale_date_key klucz FK mart.dim_date", "product_key klucz FK mart.dim_product",
        "customer_key klucz FK mart.dim_customer", "channel_key klucz FK mart.dim_channel",
        "reported_reason_key klucz FK mart.dim_return_reason",
        "verified_reason_key klucz FK mart.dim_return_reason", "resolution_code kod ?",
        "fulfilment_method kod", "serial_number kod ?", "quantity liczba", "counted_quantity liczba",
        "original_net_value_pln kwota", "days_since_sale liczba"]),
}


def parse(col: str) -> dict:
    t = col.split()
    c = {"nazwa": t[0], "typ": t[1], "pk": False, "uk": "", "fk": None, "opc": False}
    i = 2
    while i < len(t):
        tok = t[i]
        if tok == "PK":
            c["pk"] = True
        elif tok.startswith("UK"):
            c["uk"] = tok
        elif tok in ("FK", "FK?"):
            c["fk"] = t[i + 1]
            c["opc"] = c["opc"] or tok == "FK?"
            i += 1
        elif tok == "?":
            c["opc"] = True
        i += 1
    return c


KOLUMNY = {name: [parse(c) for c in cols] for name, (_, cols) in TABELE.items()}


def height(name: str, zewn: bool) -> float:
    n = sum(1 for c in KOLUMNY[name] if c["pk"]) if zewn else len(KOLUMNY[name])
    return HEAD + ROW * n + 6


def visible_cols(name: str, zewn: bool):
    return [c for c in KOLUMNY[name] if c["pk"]] if zewn else KOLUMNY[name]


def draw_table(d, name, x, y, zewn):
    area = TABELE[name][0]
    _, fill, border = STREFY[area]
    h = height(name, zewn)
    rect = (x, y, x + W, y + h)
    d.rectangle(sc(rect), fill="white")
    d.rectangle(sc((x, y, x + W, y + HEAD)), fill=fill)
    if zewn:
        dashed_rect(d, rect, border)
    else:
        d.rectangle(sc(rect), outline=border, width=2 * S)
    d.line(sc((x, y + HEAD, x + W, y + HEAD)), fill=border, width=S)
    d.text(sc((x + 10, y + 6)), name, font=F_HEAD, fill=TEXT)
    for i, c in enumerate(visible_cols(name, zewn)):
        cy = y + HEAD + 3 + i * ROW
        keys = []
        if c["pk"]:
            keys.append("PK")
        if c["fk"]:
            keys.append("FK")
        if c["uk"] and not c["pk"]:
            keys.append(c["uk"].replace("UK", "U") if c["uk"] != "UK" else "U")
        d.text(sc((x + 8, cy + 3)), " ".join(keys), font=F_KEY, fill=border)
        nm = c["nazwa"] + ("" if not c["opc"] else " ?")
        d.text(sc((x + 62, cy + 1)), nm, font=F_COL, fill=TEXT if not c["opc"] else MUTED)
        tw = F_TYPE.getlength(c["typ"]) / S
        d.text(sc((x + W - 10 - tw, cy + 2)), c["typ"], font=F_TYPE, fill=MUTED)
    return rect


def col_y(name, zewn, y, col_name):
    for i, c in enumerate(visible_cols(name, zewn)):
        if c["nazwa"] == col_name:
            return y + HEAD + 3 + i * ROW + ROW / 2
    return y + HEAD / 2


def render(diag):
    pos = diag["tabele"]
    zewn = set(diag.get("zewn", []))
    karty = diag.get("karty", {})
    rects = {n: (x, y, x + W, y + height(n, n in zewn)) for n, (x, y) in pos.items()}
    w = max(r[2] for r in rects.values()) + 120
    h = max(r[3] for r in rects.values()) + 110
    img = Image.new("RGB", (int(w * S), int(h * S)), "white")
    d = ImageDraw.Draw(img)
    d.text(sc((40, 28)), diag["tytul"], font=F_TITLE, fill=TEXT)
    d.text(sc((40, 66)), diag["podtytul"], font=F_SUB, fill=MUTED)

    # krawędzie: tylko z tabel narysowanych w pełni
    edges = []
    for child in pos:
        if child in zewn:
            continue
        for c in KOLUMNY[child]:
            if c["fk"] and c["fk"] in pos:
                edges.append((child, c, c["fk"]))
    # rozłożenie wejść na bokach tabeli nadrzędnej
    incoming = defaultdict(list)
    plan = []
    for child, c, parent in edges:
        cr, pr = rects[child], rects[parent]
        y1 = col_y(child, False, cr[1], c["nazwa"])
        if child == parent:
            side_c = side_p = diag.get("trasy", {}).get((child, c["nazwa"]), "l")
        elif pr[0] >= cr[2] + 20:
            side_c, side_p = "r", "l"
        elif pr[2] <= cr[0] - 20:
            side_c, side_p = "l", "r"
        else:
            side_c = side_p = diag.get("trasy", {}).get((child, c["nazwa"]), "r")
        plan.append((child, c, parent, y1, side_c, side_p))
        if child != parent:
            incoming[(parent, side_p)].append(len(plan) - 1)
    outgoing = defaultdict(list)
    for child, c, parent, y1, side_c, side_p in plan:
        outgoing[(child, side_c)].append(y1)
    ends = {}
    for (parent, side), idxs in incoming.items():
        pr = rects[parent]
        idxs.sort(key=lambda k: plan[k][3])
        n = len(idxs)
        busy = outgoing.get((parent, side), [])
        top, bot = pr[1] + HEAD, pr[3]
        m = n + len(busy)
        slots = [top + (j + 1) * (bot - top) / (m + 1) for j in range(m)]
        for yb in busy:
            slots.remove(min(slots, key=lambda v: abs(v - yb)))
        for j, k in enumerate(idxs):
            ends[k] = slots[j]
    corridor = defaultdict(int)
    loops = defaultdict(int)
    for k, (child, c, parent, y1, side_c, side_p) in enumerate(plan):
        cr, pr = rects[child], rects[parent]
        y2 = ends[k] if child != parent else col_y(parent, False, pr[1], next(x['nazwa'] for x in KOLUMNY[parent] if x['pk']))
        x1 = cr[2] if side_c == "r" else cr[0]
        x2 = pr[2] if side_p == "r" else pr[0]
        if side_c == side_p:  # pętla boczna (ta sama kolumna)
            sign = 1 if side_c == "r" else -1
            key = (round(max(cr[2], pr[2]) if sign > 0 else min(cr[0], pr[0])), sign)
            off = (22 if child == parent else 30) + 14 * loops[key]
            loops[key] += 1
            xm = (max(x1, x2) + off) if sign > 0 else (min(x1, x2) - off)
        else:
            key = (round(min(x1, x2)), round(max(x1, x2)))
            idx = corridor[key]
            corridor[key] += 1
            xm = (x1 + x2) / 2 + ((idx + 1) // 2) * 14 * (1 if idx % 2 else -1)
        pts = [(x1, y1), (xm, y1), (xm, y2), (x2, y2)]
        for p, q in zip(pts, pts[1:]):
            line(d, p, q)
        kc = karty.get((child, c["nazwa"]), "0..1" if c["uk"] == "UK" else "0..N")
        kp = "0..1" if c["opc"] else "1"
        marker(d, pts[0], pts[1], kc)
        marker(d, pts[-1], pts[-2], kp)

    for n, (x, y) in pos.items():
        draw_table(d, n, x, y, n in zewn)

    # legenda
    lx, ly = 40, h - 50
    used = []
    for n in pos:
        a = TABELE[n][0]
        if a not in used:
            used.append(a)
    for a in used:
        nm, fill, border = STREFY[a]
        d.rectangle(sc((lx, ly, lx + 26, ly + 18)), fill=fill, outline=border, width=2 * S)
        d.text(sc((lx + 34, ly)), nm, font=F_LEG, fill=MUTED)
        lx += 34 + F_LEG.getlength(nm) / S + 26
    txt = "PK klucz główny · FK klucz obcy · U/U1 klucz unikalny · ? wartość opcjonalna · ramka przerywana: tabela z innego diagramu"
    d.text(sc((lx + 10, ly)), txt, font=F_LEG, fill=MUTED)
    img.save(OUT / diag["plik"], optimize=True)
    return diag["plik"]


X = [80, 560, 1040, 1520]
XM = [80, 660, 1240]  # mart: szersze korytarze na wiele kluczy obcych

DIAGRAMY = [
    {
        "plik": "L1-core-produkt.png",
        "tytul": "Model logiczny · core · A: produkt i asortyment",
        "podtytul": "Kategoria z kategorią nadrzędną, SKU z aliasami i składnikami zestawu, koszt i cena w wersjach SCD2.",
        "tabele": {
            "core.category": (X[0], 130), "core.brand": (X[0], 380),
            "core.product": (X[1], 130), "core.sku": (X[1], 360),
            "core.sku_alias": (X[2], 130), "core.bundle_component": (X[2], 310),
            "core.sku_cost_version": (X[2], 450), "core.sku_price_version": (X[2], 650),
            "core.channel": (X[3], 760),
        },
        "zewn": ["core.channel"],
        "karty": {("core.sku", "product_id"): "1..N"},
    },
    {
        "plik": "L2-core-sprzedaz.png",
        "tytul": "Model logiczny · core · B: sprzedaż",
        "podtytul": "Zamówienie z płatnościami i historią statusów, pozycja z rabatami i kosztem, korekta z pozycji sprawy RMA, plan.",
        "tabele": {
            "core.channel": (X[0], 130), "core.sales_plan": (X[0], 290), "core.customer": (X[0], 500),
            "core.web_session": (X[0], 600), "core.rma_case": (X[0], 700),
            "core.sales_order": (X[1], 130), "core.sales_payment": (X[1], 520), "core.sales_order_status": (X[1], 730),
            "core.sales_order_line": (X[2], 130), "core.sales_correction": (X[2], 560),
            "core.sku": (X[3], 130), "core.promotion": (X[3], 250), "core.rma_line": (X[3], 640),
        },
        "zewn": ["core.customer", "core.web_session", "core.rma_case", "core.sku", "core.rma_line"],
        "karty": {("core.sales_order_line", "order_id"): "1..N", ("core.sales_order_status", "order_id"): "1..N"},
    },
    {
        "plik": "L3-core-klienci-ruch.png",
        "tytul": "Model logiczny · core · C: klienci, ruch na stronie i marketing",
        "podtytul": "Klient jako klucz pseudonimizowany z kontami w kanałach i segmentem SCD2; sesje, zdarzenia, koszyki, kampanie.",
        "tabele": {
            "core.customer_segment_version": (X[0], 130), "core.channel": (X[0], 360),
            "core.customer": (X[1], 130), "core.customer_channel_account": (X[1], 330),
            "core.web_session": (X[2], 130), "core.cart": (X[2], 400), "core.sales_order": (X[2], 640),
            "core.campaign": (X[3], 130), "core.campaign_cost": (X[3], 340), "core.web_event": (X[3], 520),
            "core.sku": (X[3], 780),
        },
        "zewn": ["core.channel", "core.sales_order", "core.sku"],
        "karty": {("core.customer_channel_account", "customer_id"): "1..N", ("core.web_event", "session_id"): "1..N"},
    },
    {
        "plik": "L4-core-magazyn.png",
        "tytul": "Model logiczny · core · D: magazyn i logistyka",
        "podtytul": "Migawka należy do dostarczonego pliku (brak pliku ≠ brak wiersza); paczka łączy się z pozycjami przez shipment_line.",
        "tabele": {
            "core.stock_snapshot": (X[0], 130), "core.goods_receipt": (X[0], 360),
            "core.stock_file": (X[1], 130), "core.warehouse": (X[1], 330), "core.sku": (X[1], 520),
            "staging.load_file": (X[2], 130), "core.shipment": (X[2], 260),
            "core.carrier": (X[3], 130), "core.sales_order": (X[3], 290), "core.shipment_line": (X[3], 420),
            "core.sales_order_line": (X[3], 610),
        },
        "zewn": ["core.sku", "staging.load_file", "core.sales_order", "core.sales_order_line"],
        "karty": {("core.shipment_line", "shipment_id"): "1..N"},
    },
    {
        "plik": "L5-core-zwroty.png",
        "tytul": "Model logiczny · core · E: zwroty i reklamacje",
        "podtytul": "Sprawa dotyczy jednego zamówienia; pozycja sprawy wskazuje pozycję zamówienia, opcjonalnie sztukę i dwie przyczyny.",
        "tabele": {
            "core.channel": (X[0], 130), "core.rma_status": (X[0], 250),
            "core.rma_case": (X[1], 130), "core.sales_order": (X[1], 400),
            "core.rma_line": (X[2], 130), "core.sales_correction": (X[2], 540),
            "core.return_reason": (X[3], 130), "core.item_unit": (X[3], 300),
            "core.sales_order_line": (X[3], 480), "core.sku": (X[3], 600),
        },
        "zewn": ["core.channel", "core.sales_order", "core.sales_order_line", "core.sku"],
        "karty": {("core.rma_line", "rma_case_id"): "1..N", ("core.rma_status", "rma_case_id"): "1..N",
                  ("core.sales_correction", "rma_line_id"): "0..1"},
    },
    {
        "plik": "L6-ladowanie-i-wspolne.png",
        "tytul": "Model logiczny · ładowanie danych i dane wspólne",
        "podtytul": "Przebieg ładowania z licznościami, dostarczone pliki, rejestr odrzuceń i rozbieżności; kompletność źródeł i kalendarz.",
        "tabele": {
            "staging.load_run": (X[0], 130),
            "staging.load_count": (X[1], 130), "staging.load_file": (X[1], 330), "staging.reject_log": (X[1], 560),
            "core.source_completeness": (X[2], 130), "core.channel": (X[2], 330), "core.calendar_day": (X[2], 460),
        },
        "zewn": ["core.channel"],
        "karty": {("staging.load_count", "run_id"): "1..N"},
    },
    {
        "plik": "M1-mart-sprzedaz.png",
        "tytul": "Model logiczny · mart · sprzedaż i korekty",
        "podtytul": "Ziarno: pozycja opłaconego zamówienia sprzedaży; korekta: jedna zatwierdzona pozycja sprawy RMA.",
        "tabele": {
            "mart.dim_date": (XM[0], 130), "mart.dim_channel": (XM[0], 400),
            "mart.dim_campaign": (XM[2], 840), "mart.dim_promotion": (XM[2], 1040),
            "mart.fact_sales_line": (XM[1], 130), "mart.fact_sales_correction": (XM[1], 650),
            "mart.dim_product": (XM[2], 130), "mart.dim_customer": (XM[2], 560),
        },
    },
    {
        "plik": "M2-mart-magazyn.png",
        "tytul": "Model logiczny · mart · magazyn",
        "podtytul": "Migawka dzienna (dzień × magazyn × SKU), status pliku (dzień × magazyn) i przyjęcia towaru.",
        "tabele": {
            "mart.dim_date": (XM[0], 130), "mart.dim_warehouse": (XM[0], 380),
            "mart.fact_stock_daily": (XM[1], 130), "mart.fact_stock_file": (XM[1], 420),
            "mart.fact_goods_receipt": (XM[1], 580),
            "mart.dim_product": (XM[2], 130),
        },
    },
    {
        "plik": "M3-mart-logistyka-plan.png",
        "tytul": "Model logiczny · mart · logistyka i plan",
        "podtytul": "Paczka (jeden wiersz = jedna przesyłka) i plan (miesiąc × kanał × wersja; kanał „cała firma” dla planu firmy).",
        "tabele": {
            "mart.dim_date": (XM[0], 130), "mart.dim_channel": (XM[0], 400),
            "mart.fact_shipment": (XM[1], 130), "mart.fact_sales_plan": (XM[1], 560),
            "mart.dim_warehouse": (XM[2], 130), "mart.dim_carrier": (XM[2], 300),
        },
    },
    {
        "plik": "M4-mart-ruch.png",
        "tytul": "Model logiczny · mart · ruch na stronie i marketing",
        "podtytul": "Sesja (lejek, konwersja, atrybucja), lejek karty produktu dziennie, koszyk i koszt kampanii dziennie.",
        "tabele": {
            "mart.dim_date": (XM[0], 130),
            "mart.fact_web_session": (XM[1], 130), "mart.fact_product_funnel_daily": (XM[1], 440),
            "mart.fact_cart": (XM[1], 600), "mart.fact_campaign_cost": (XM[1], 760),
            "mart.dim_campaign": (XM[2], 130), "mart.dim_product": (XM[2], 360),
        },
    },
    {
        "plik": "M5-mart-zwroty.png",
        "tytul": "Model logiczny · mart · zwroty i reklamacje",
        "podtytul": "Ziarno: pozycja sprawy RMA; daty zgłoszenia, weryfikacji i pierwotnej sprzedaży dla okien 45 i 90 dni.",
        "tabele": {
            "mart.dim_date": (XM[0], 130), "mart.dim_channel": (XM[0], 400),
            "mart.fact_rma_line": (XM[1], 130),
            "mart.dim_product": (XM[2], 130), "mart.dim_customer": (XM[2], 530), "mart.dim_return_reason": (XM[2], 760),
        },
    },
    {
        "plik": "M6-mart-zamowienia-uzgodnienie.png",
        "tytul": "Model logiczny · mart · zamówienia złożone i uzgodnienie ze źródłem",
        "podtytul": "Zamówienie złożone, także nieopłacone (konwersja FR-12, prowizja nieprzypisana); rekord źródłowy z różnicą kwoty (FR-30).",
        "tabele": {
            "mart.dim_date": (XM[0], 130), "mart.dim_channel": (XM[0], 400),
            "mart.fact_order": (XM[1], 130), "mart.fact_source_reconciliation": (XM[1], 600),
            "mart.dim_customer": (XM[2], 130), "mart.dim_campaign": (XM[2], 420),
        },
    },
]

if __name__ == "__main__":
    for diag in DIAGRAMY:
        print("zapisano", render(diag))
