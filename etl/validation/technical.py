"""Walidacja T-02–T-05 rekordów (GB-09, katalog błędów). B/RZ należą do transformacji.

T-01, T-06 i T-07 dotyczą pliku lub dostawy i obsługuje je `etl.extract.delivery`.
Wspólna dla CSV i JSONL: adapter formatu podaje rekordy z tekstowymi wartościami.
"""
import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from etl.extract.formats import Record

_CODE = re.compile(r"[A-Za-z0-9_/\-]{1,40}")
# ISO 8601 z przesunięciem strefy. PostgreSQL 17 przyjmuje przesunięcie do ±15:59
# (sprawdzone: +16:00 i +02:60 dają "time zone displacement out of range").
# Zakres kontraktu: rok 0001–9999 (4 cyfry), sekundy 00–59, do 6 cyfr ułamka.
# PostgreSQL przyjmuje też sekundę 60, więcej cyfr ułamka i rok 5-cyfrowy; import
# odrzuca je jako T-02 (ostrzej niż baza, bez niekontrolowanego wyjątku).
# re.ASCII (GB-14 QA): \d bez cyfr spoza ASCII, np. arabskich lub pełnej szerokości.
_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?[+-](?:0\d|1[0-5]):[0-5]\d", re.ASCII)
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_INT = re.compile(r"-?[0-9]{1,10}")
_MONEY = re.compile(r"-?[0-9]{1,12}\.[0-9]{2}")
_KEY_PART = re.compile(r"[A-Za-z0-9_/|:.+\-]+")
_ORDER = {"T-02": 0, "T-05": 1, "T-03": 2}


def valid(value, kind):
    if "\x00" in value:
        return False
    if kind == "code":
        return bool(_CODE.fullmatch(value))
    if kind == "text":
        return len(value) <= 200
    if kind == "longtext":
        return True
    if kind == "filename":
        return bool(re.fullmatch(r"[A-Za-z0-9_-]+\.(?:csv|jsonl)", value))
    if kind == "reason":
        return bool(re.fullmatch(r"(?:T|B|RZ)-[0-9]{2}", value))
    if kind == "int":
        return bool(_INT.fullmatch(value)) and -(2**31) <= int(value) < 2**31
    if kind == "money":
        return bool(_MONEY.fullmatch(value))
    if kind == "bool":
        return value in ("true", "false")
    if kind == "ean":
        if not re.fullmatch(r"[0-9]{13}", value):
            return False
        return sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(value)) % 10 == 0
    try:
        if kind == "date":
            return bool(_DATE.fullmatch(value)) and date.fromisoformat(value) is not None
        if kind == "time":
            return bool(_TIME.fullmatch(value)) and datetime.fromisoformat(value).utcoffset() is not None
    except ValueError:
        return False
    return False


_MICROSECOND = timedelta(microseconds=1)


def utc_microseconds(value):
    """Moment w mikrosekundach UTC liczony na liczbach całkowitych.

    datetime.astimezone() przekracza zakres lat 1–9999 dla wartości poprawnych w
    kontrakcie (np. 0001-01-01T00:30:00+01:00), a PostgreSQL 17 przyjmuje je jako
    rok 1 p.n.e. Liczba całkowita nie ma tego ograniczenia i zachowuje zmianę dnia.
    """
    moment = datetime.fromisoformat(value)
    naive = moment.replace(tzinfo=None)
    seconds = naive.toordinal() * 86400 + naive.hour * 3600 + naive.minute * 60 + naive.second
    return seconds * 1_000_000 + naive.microsecond - moment.utcoffset() // _MICROSECOND


def typed(value, kind):
    """Wartość porównawcza zgodna z semantyką typu (T-04, RZ-08).

    1 i 01 w polu liczbowym to ta sama liczba, 0.00 i -0.00 ta sama kwota (jak
    numeric w PostgreSQL), a 10:00+02:00 i 08:00+00:00 ten sam moment. Null i brak
    wartości opcjonalnej są równoważne. Wartość niepoprawna zostaje oznaczonym
    tekstem. Staging dostaje zawsze oryginalny tekst; normalizacja służy wyłącznie
    porównaniu. Każda wartość przyjęta przez valid() daje wynik bez wyjątku.
    """
    if value is None or value == "":
        return None
    if not valid(value, kind):
        return ("!", value)
    if kind == "int":
        return int(value)
    if kind == "money":
        # Unarny plus zamienia -0.00 na 0.00; skala jest stała (dwa miejsca).
        return +Decimal(value)
    if kind == "date":
        return date.fromisoformat(value)
    if kind == "time":
        return ("t", utc_microseconds(value))
    return value


@dataclass(frozen=True)
class Rejected:
    row_no: int
    key: str
    code: str
    reason: str


@dataclass
class Validation:
    accepted: list | None
    rejected: list[Rejected]
    rows: int = 0

    @property
    def count(self):
        return self.rows

    @property
    def accepted_count(self):
        return self.rows - len(self.rejected)

    @property
    def rejected_rows(self):
        return {r.row_no for r in self.rejected}


def _key(spec, row, number):
    """Klucz audytowy: surowe części jak w control_cases.csv, także brakująca część.

    Nie zmienia kompletności klucza naturalnego ani walidacji T-03/T-04.
    Gdy nie ma żadnej czytelnej części lub zapis jest niebezpieczny, użyj row:n.
    """
    parts = [row.get(k) or "" for k in spec.keys]
    if all(not p or _KEY_PART.fullmatch(p) for p in parts):
        key = "|".join(parts)
        if len(key) <= 200 and key.strip("|"):
            return key
    return f"row:{number}"


def _field_errors(spec, row, scope, day):
    errors = []
    for field in spec.fields:
        value = row.get(field.name)
        if value is None or value == "":
            if field.required:
                errors.append(("T-03", f"Puste wymagane pole: {field.name}."))
        elif not valid(value, field.kind):
            errors.append(("T-02", f"Niezgodny typ pola: {field.name}."))
        elif field.allowed and value not in field.allowed:
            errors.append(("T-05", f"Wartość poza słownikiem pola: {field.name}."))
        elif field.name == spec.scope_field and scope is not None and value != scope:
            # GB-09: kod magazynu taki sam w całym pliku i zgodny z nazwą pliku.
            errors.append(("T-05", f"Wartość {field.name} niezgodna z nazwą pliku."))
        elif field.name == spec.day_field and day is not None and value != day:
            # GB-09: snapshot_date taka sama w całym pliku i równa dniowi dostawy.
            errors.append(("T-05", f"Wartość {field.name} niezgodna z dniem dostawy."))
    return errors


def _digest(values):
    return hashlib.blake2b(repr(values).encode("utf-8"), digest_size=16).digest()


def validate_records(spec, records, *, scope=None, day=None, keep=False):
    """Jedno przejście po rekordach pliku; zwraca odrzucenia T-02–T-05.

    T-04: grupujemy po typowanym kluczu naturalnym wszystkie rekordy, których pola
    klucza są poprawne, także rekordy z innym błędem. Rekord o złej liczbie pól
    lub złym typie innego pola z tym samym kluczem i inną treścią czyni klucz
    niejednoznacznym, więc odrzucamy wszystkie rekordy tego klucza, niezależnie od
    kolejności (GB-09: "nie wiadomo, który jest prawdziwy"). Identyczne
    powtórzenie (ta sama treść po normalizacji typów) przyjmujemy; RZ-08 zapisze
    transformacja.

    keep=True zachowuje przyjęte wiersze docelowe (API GB-14, małe pliki);
    importer czyta przyjęte rekordy drugi raz z tych samych bajtów.
    """
    kinds = spec.kinds
    key_fields = [(k, kinds[k], next(f.required for f in spec.fields if f.name == k))
                  for k in spec.keys]
    scope = scope or None
    day = day.isoformat() if isinstance(day, date) else day
    errors = {}
    groups = {}
    accepted = [] if keep else None
    rows = 0
    for record in records:
        rows += 1
        number, row = record.row_no, record.values
        key = _key(spec, row, number)
        found = _field_errors(spec, row, scope, day)
        if record.error:
            found.append(record.error)
        error = min(found, key=lambda e: _ORDER[e[0]]) if found else None
        # Rekord o złej liczbie pól też uczestniczy w grupowaniu, jeżeli jego klucz
        # (odczytany pozycyjnie) jest poprawny: decyzja konserwatywna po review PR #9.
        natural = None
        parts = []
        for name, kind, required in key_fields:
            value = row.get(name)
            if value is None or value == "":
                if required:
                    break
                parts.append(None)
            elif valid(value, kind):
                parts.append(typed(value, kind))
            else:
                break
        else:
            natural = tuple(parts)
        if natural is not None:
            content = _digest((tuple(typed(row.get(f.name), f.kind) for f in spec.fields),
                               record.extra))
            entry = groups.get(natural)
            if entry is None:
                groups[natural] = (content, number, key)
            elif isinstance(entry, tuple):
                groups[natural] = [entry[0], entry[0] != content, [(entry[1], entry[2]), (number, key)]]
            else:
                entry[1] = entry[1] or entry[0] != content
                entry[2].append((number, key))
        if error:
            errors[number] = Rejected(number, key, *error)
        elif keep:
            accepted.append((number, spec.target_row(row)))
    for entry in groups.values():
        if isinstance(entry, list) and entry[1]:
            for number, key in entry[2]:
                errors[number] = Rejected(
                    number, key, "T-04", "Konflikt treści dla klucza naturalnego w tym samym pliku.")
    rejected = [errors[n] for n in sorted(errors)]
    if keep:
        accepted = [a for a in accepted if a[0] not in errors]
    return Validation(accepted, rejected, rows)


def validate(spec, header, rows, **context):
    """API GB-14: rekordy CSV jako listy wartości w kolejności nagłówka."""
    records = (Record(n, dict(zip(header, values)),
                      None if len(values) == len(header)
                      else ("T-02", "Liczba pól w rekordzie nie odpowiada nagłówkowi."),
                      tuple(values[len(header):]))
               for n, values in enumerate(rows, 1))
    return validate_records(spec, records, keep=True, **context)
