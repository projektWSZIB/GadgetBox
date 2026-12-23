"""Jawne mapowania GB-09: plik dostawy -> tabela staging (migracje 002/003/009/010).

GB-14: shop, marketplace i katalog ERP (GB-10 v1.3).
GB-16: magazyn i paczki ERP, web, ads, carrier (GB-11) oraz rma i plan (GB-12).

Nie importujemy implementacji generatorów. Nieznana nazwa pliku nie może
utworzyć tabeli: `resolve()` zwraca kontrakt wyłącznie dla ścieżek z rejestru
(albo wzorca `erp/stock_<kod>.csv`) i tylko dla generatora, który jest ich
właścicielem według GB-09 ("Kody źródeł").
"""
import re
from dataclasses import dataclass, replace

# Typy logiczne z GB-09 ("Typy danych") i typy pomocnicze rejestru.
KINDS = ("code", "text", "longtext", "filename", "reason", "int", "money", "bool",
         "ean", "date", "time")

GENERATORS = ("GB-10", "GB-11", "GB-12")
SOURCES = ("ads", "carrier", "erp", "marketplace", "plan", "rma", "shop", "web")

# Województwa jako kody TERYT od 02 do 32 (GB-09, carrier.region, K-16).
TERYT = tuple(f"{n:02d}" for n in range(2, 33, 2))


@dataclass(frozen=True)
class Field:
    name: str
    kind: str
    required: bool
    allowed: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Contract:
    source: str
    filename: str
    table: str
    fields: tuple[Field, ...]
    keys: tuple[str, ...]
    aliases: tuple[tuple[str, str], ...] = ()
    ignored: tuple[str, ...] = ()
    fmt: str = "csv"
    generators: tuple[str, ...] = ()
    # Plik o zakresie (stany magazynu): pole równe kodowi z nazwy pliku i pole
    # równe dniowi dostawy. Kod trafia do load_file.scope_code.
    scope_field: str | None = None
    day_field: str | None = None

    @property
    def headers(self):
        return tuple(f.name for f in self.fields)

    @property
    def target_columns(self):
        aliases = dict(self.aliases)
        return tuple(aliases.get(n, n) for n in self.headers if n not in self.ignored)

    def target_row(self, row):
        return tuple(row.get(n) or None for n in self.headers if n not in self.ignored)

    @property
    def kinds(self):
        return {f.name: f.kind for f in self.fields}


def _fields(description, enums=None):
    enums = enums or {}
    fields = []
    for token in description.split():
        name, kind = token.split(":")
        base = kind.rstrip("?")
        if base not in KINDS:
            raise ValueError(f"Nieznany typ {base} w kontrakcie pola {name}.")
        fields.append(Field(name, base, not kind.endswith("?"),
                            frozenset(enums.get(name, ()))))
    return tuple(fields)


def _contract(source, name, description, keys, enums=None, *, ext="csv", **kwargs):
    spec = Contract(source, f"{name}.{ext}", kwargs.pop("table", source + "_" + name),
                    _fields(description, enums), tuple(keys.split()), fmt=ext, **kwargs)
    unknown = set(spec.keys) - set(spec.headers)
    if unknown:
        raise ValueError(f"Klucz spoza pól: {unknown}")
    return spec


CONTRACTS = {}


def _register(spec):
    path = f"{spec.source}/{spec.filename}"
    if path in CONTRACTS:
        raise ValueError(f"Powtórzony kontrakt {path}")
    CONTRACTS[path] = spec


# ---------------------------------------------------------------- GB-14 / GB-10
_ORDERS = (
    "order_number:code order_type:code rma_case_number:code? customer_ref:code? "
    "guest_email:text? ordered_at:time basket_discount_pln:money "
    "shipping_fee_pln:money order_net_pln:money delivery_name:text? "
    "delivery_phone:text? delivery_street:text? delivery_city:text? "
    "delivery_postal_code:code? updated_at:time"
)
_LINES = (
    "order_number:code line_no:int offer_code:code quantity:int "
    "unit_price_net_pln:money product_discount_pln:money promotion_code:code? "
    "original_order_number:code? original_line_no:int? updated_at:time"
)
_CUSTOMERS = (
    "customer_ref:code email:text first_name:text? last_name:text? phone:text? "
    "street:text? city:text? postal_code:code? segment:code segment_since:date "
    "updated_at:time"
)

for _source in ("shop", "marketplace"):
    _mp = _source == "marketplace"
    _orders = _ORDERS
    if _mp:
        _orders = (_orders.replace("customer_ref:code?", "customer_ref:code")
                   .replace("guest_email:text? ", "") + " order_commission_net_pln:money?")
    for _spec in (
        _contract(_source, "orders", _orders, "order_number",
                  {"order_type": ("sale", "exchange")}, generators=("GB-10",)),
        _contract(_source, "order_lines",
                  _LINES + (" commission_net_pln:money?" if _mp else ""),
                  "order_number line_no", generators=("GB-10",)),
        _contract(_source, "payments",
                  "payment_id:code order_number:code confirmed_at:time amount_gross_pln:money",
                  "payment_id", generators=("GB-10",)),
        # Nieznany status jest B-02 (transformacja), a nie T-05.
        _contract(_source, "order_status_history",
                  "order_number:code status_code:code changed_at:time",
                  "order_number status_code changed_at", generators=("GB-10",)),
        _contract(_source, "customers",
                  _CUSTOMERS.replace("email:text ", "email:text? ") if _mp else _CUSTOMERS,
                  "customer_ref", {"segment": ("B2B", "B2C")}, generators=("GB-10",)),
        _contract(_source, "offers", "offer_code:code sku_code:code", "offer_code",
                  generators=("GB-10",)),
        _contract(_source, "prices", "offer_code:code valid_from:date list_price_net_pln:money",
                  "offer_code valid_from", generators=("GB-10",)),
        _contract(_source, "promotions",
                  "promotion_code:code promotion_name:text valid_from:date valid_to:date?",
                  "promotion_code", generators=("GB-10",)),
    ):
        _register(_spec)

for _spec in (
    _contract("erp", "categories",
              "category_code:code category_name:text is_active:bool parent_category_code:code? "
              "slow_moving_days:int?", "category_code"),
    _contract("erp", "brands", "brand_code:code brand_name:text", "brand_code"),
    _contract("erp", "products",
              "product_code:code product_name:text category_code:code brand_code:code",
              "product_code"),
    _contract("erp", "skus",
              "sku_code:code product_code:code variant_name:text is_bundle:bool is_seasonal:bool "
              "is_active:bool withdrawn_on:date? updated_at:time", "sku_code"),
    _contract("erp", "bundle_components",
              "bundle_sku_code:code component_sku_code:code quantity:int",
              "bundle_sku_code component_sku_code"),
    _contract("erp", "sku_ean", "ean:ean sku_code:code", "ean"),
):
    _register(replace(_spec, generators=("GB-10",)))

# ---------------------------------------------------------------- GB-16 / GB-11
# Magazyn, przyjęcia i paczki ERP (GB-09 3, "Magazyn, przyjęcia i paczki").
# Zakresy liczb (np. "od 0 w górę") nie są regułą T: ujemny stan to B-09,
# a dla pozostałych pól katalog GB-09 nie przewiduje kodu importu.
for _spec in (
    _contract("erp", "warehouses", "warehouse_code:code warehouse_name:text",
              "warehouse_code"),
    _contract("erp", "goods_receipts",
              "receipt_id:code warehouse_code:code sku_code:code received_on:date "
              "quantity:int unit_cost_pln:money is_cost_complete:bool", "receipt_id"),
    _contract("erp", "shipments",
              "shipment_id:code channel_code:code order_number:code warehouse_code:code "
              "carrier_code:code delivery_method:code split_reason:code?", "shipment_id",
              {"delivery_method": ("courier", "parcel_locker", "pickup_point"),
               "split_reason": ("stock_split", "size", "customer_request")}),
    _contract("erp", "shipment_lines", "shipment_id:code line_no:int quantity:int",
              "shipment_id line_no"),
    _contract("erp", "item_units",
              "sku_code:code serial_number:code shipment_id:code line_no:int",
              "sku_code serial_number"),
):
    _register(replace(_spec, generators=("GB-11",)))

# Jeden plik = jeden magazyn i jeden dzień (K-09). Nazwa erp/stock_<warehouse_code>.csv.
STOCK = _contract(
    "erp", "stock_{scope}",
    "snapshot_date:date warehouse_code:code sku_code:code qty_physical:int "
    "qty_reserved:int qty_available:int qty_damaged:int",
    "snapshot_date warehouse_code sku_code", table="erp_stock", generators=("GB-11",),
    scope_field="warehouse_code", day_field="snapshot_date")
# Kod magazynu z nazwy pliku: typ "kod" bez "/" (ścieżka), 1–40 znaków.
STOCK_PATH = re.compile(r"erp/stock_([A-Za-z0-9_-]{1,40})\.csv")

for _spec in (
    _contract("web", "sessions",
              "session_id:code started_at:time device:code utm_source:code? "
              "utm_medium:code? utm_campaign:code? has_consent:bool", "session_id",
              {"device": ("desktop", "mobile", "tablet", "unknown")}, ext="jsonl"),
    # Warunkowe wymagania offer_code/order_number zależne od event_type nie mają
    # kodu w katalogu GB-09; nie dopisujemy własnej reguły (do uzgodnienia z C).
    _contract("web", "events",
              "event_id:code session_id:code event_type:code event_at:time offer_code:code? "
              "cart_id:code? order_number:code? has_consent:bool", "event_id",
              {"event_type": ("session_start", "product_view", "add_to_cart", "checkout",
                              "purchase")}, ext="jsonl"),
    _contract("web", "carts",
              "cart_id:code session_id:code created_at:time item_count:int order_number:code?",
              "cart_id", ext="jsonl"),
    _contract("ads", "campaigns",
              "campaign_code:code platform:code campaign_name:text utm_source:code "
              "utm_medium:code", "campaign_code"),
    _contract("ads", "campaign_costs", "cost_date:date campaign_code:code cost_net_pln:money",
              "cost_date campaign_code"),
    _contract("carrier", "carriers", "carrier_code:code carrier_name:text", "carrier_code"),
    _contract("carrier", "shipment_status",
              "shipment_id:code carrier_code:code response_at:time shipped_at:time? "
              "delivered_at:time? promised_delivery_on:date region:code cost_net_pln:money?",
              "shipment_id response_at", {"region": TERYT}, ext="jsonl"),
):
    _register(replace(_spec, generators=("GB-11",)))

# ---------------------------------------------------------------- GB-16 / GB-12
for _spec in (
    _contract("rma", "cases",
              "case_number:code channel_code:code order_number:code case_type:code "
              "source_type_code:code reported_at:time contact_name:text? contact_email:text? "
              "contact_phone:text? description:text?", "channel_code case_number",
              {"case_type": ("withdrawal", "complaint", "payment_correction")}),
    # Nieznany resolution_code to B-06, nie T-05 (GB-09 7).
    _contract("rma", "case_lines",
              "channel_code:code case_number:code line_no:int order_line_no:int quantity:int "
              "serial_number:code? reported_reason_code:code? verified_reason_code:code? "
              "resolution_code:code? fulfilment_method:code reported_on:date verified_on:date? "
              "decided_on:date? returned_to_sale_on:date? correction_net_pln:money?",
              "channel_code case_number line_no",
              {"fulfilment_method": ("bank_transfer", "exchange_order", "repair", "none")}),
    # Nieznany status sprawy to B-02 (transformacja).
    _contract("rma", "case_status_history",
              "channel_code:code case_number:code status_code:code changed_at:time",
              "channel_code case_number status_code changed_at"),
    _contract("rma", "reason_codes",
              "source_system:code source_code:code reason_code:code reason_name:text "
              "is_quality:bool", "source_system source_code",
              {"source_system": ("shop", "marketplace")}),
    # Pusty kanał to plan całej firmy i część klucza (NULLS NOT DISTINCT);
    # nieznany kanał i miesiąc inny niż 1. dzień to B-11 (transformacja).
    _contract("plan", "sales_plan",
              "plan_month:date channel_code:code? plan_version:code net_plan_pln:money",
              "plan_month channel_code plan_version"),
):
    _register(replace(_spec, generators=("GB-12",)))

# ---------------------------------------------------------------- przypadki kontrolne
# Wykaz celowych błędów generatora; nie jest filtrem danych (GB-09, ADR-005).
_OWNERS = {"shop": ("GB-10",), "marketplace": ("GB-10",), "erp": ("GB-10", "GB-11"),
           "web": ("GB-11",), "ads": ("GB-11",), "carrier": ("GB-11",),
           "rma": ("GB-12",), "plan": ("GB-12",)}
for _source in SOURCES:
    _register(_contract(_source, "control_cases",
                        "source_system:code file:filename record_key:text expected_code:reason "
                        "description:longtext?",
                        "source_system file record_key expected_code", table="control_case",
                        aliases=(("file", "file_name"),), ignored=("description",),
                        enums={"source_system": (_source,)}, generators=_OWNERS[_source]))


def resolve(relative):
    """Zwraca (kontrakt, scope_code) dla ścieżki z manifestu albo None."""
    if not isinstance(relative, str):
        return None
    spec = CONTRACTS.get(relative)
    if spec is not None:
        return spec, ""
    match = STOCK_PATH.fullmatch(relative)
    if match:
        return STOCK, match.group(1)
    return None


def all_contracts():
    """Kontrakty typów plików, w tym wzorzec stanów magazynowych."""
    return {**CONTRACTS, "erp/stock_<warehouse_code>.csv": STOCK}
