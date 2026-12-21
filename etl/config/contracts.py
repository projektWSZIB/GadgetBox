"""Jawne mapowania GB-09 (GB-10 v1.3, migracje 002/003/009).

Nie importujemy implementacji generatora. Nieznana nazwa pliku nie może
utworzyć tabeli. GB-16 rozszerzy rejestr oraz czytnik JSONL.
"""
from dataclasses import dataclass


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

    @property
    def headers(self):
        return tuple(f.name for f in self.fields)

    @property
    def target_columns(self):
        aliases = dict(self.aliases)
        return tuple(aliases.get(n, n) for n in self.headers if n not in self.ignored)

    def target_row(self, row):
        return tuple(row.get(n) or None for n in self.headers if n not in self.ignored)


def _fields(description, enums=None):
    enums = enums or {}
    fields = []
    for token in description.split():
        name, kind = token.split(":")
        fields.append(Field(name, kind.rstrip("?"), not kind.endswith("?"),
                            frozenset(enums.get(name, ()))))
    return tuple(fields)


def _contract(source, name, description, keys, enums=None, **kwargs):
    return Contract(source, name + ".csv", kwargs.pop("table", source + "_" + name),
                    _fields(description, enums), tuple(keys.split()), **kwargs)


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
CONTRACTS = {}

for source in ("shop", "marketplace"):
    mp = source == "marketplace"
    orders = _ORDERS
    if mp:
        orders = (orders.replace("customer_ref:code?", "customer_ref:code")
                  .replace("guest_email:text? ", "") + " order_commission_net_pln:money?")
    sales = [
        _contract(source, "orders", orders, "order_number",
                  {"order_type": ("sale", "exchange")}),
        _contract(source, "order_lines",
                  _LINES + (" commission_net_pln:money?" if mp else ""),
                  "order_number line_no"),
        _contract(source, "payments",
                  "payment_id:code order_number:code confirmed_at:time amount_gross_pln:money",
                  "payment_id"),
        # Nieznany status jest B-02 (transformacja), a nie T-05.
        _contract(source, "order_status_history",
                  "order_number:code status_code:code changed_at:time",
                  "order_number status_code changed_at"),
        _contract(source, "customers",
                  _CUSTOMERS.replace("email:text ", "email:text? ") if mp else _CUSTOMERS,
                  "customer_ref", {"segment": ("B2B", "B2C")}),
        _contract(source, "offers", "offer_code:code sku_code:code", "offer_code"),
        _contract(source, "prices", "offer_code:code valid_from:date list_price_net_pln:money",
                  "offer_code valid_from"),
        _contract(source, "promotions",
                  "promotion_code:code promotion_name:text valid_from:date valid_to:date?",
                  "promotion_code"),
    ]
    for spec in sales:
        CONTRACTS[f"{source}/{spec.filename}"] = spec

for spec in (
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
    CONTRACTS[f"erp/{spec.filename}"] = spec

for source in ("erp", "marketplace", "shop"):
    spec = _contract(source, "control_cases",
                     "source_system:code file:filename record_key:text expected_code:reason "
                     "description:longtext?",
                     "source_system file record_key expected_code", table="control_case",
                     aliases=(("file", "file_name"),), ignored=("description",),
                     enums={"source_system": (source,)})
    CONTRACTS[f"{source}/{spec.filename}"] = spec
