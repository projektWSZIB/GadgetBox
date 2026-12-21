"""Walidacja T-02–T-05; B/RZ należą do przyszłej transformacji."""
import re
from collections import defaultdict
from datetime import date, datetime
from dataclasses import dataclass

_CODE = re.compile(r"[A-Za-z0-9_/\-]{1,40}")
_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?[+-]\d{2}:\d{2}")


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
        return bool(re.fullmatch(r"-?[0-9]{1,10}", value)) and -(2**31) <= int(value) < 2**31
    if kind == "money":
        return bool(re.fullmatch(r"-?[0-9]{1,12}\.[0-9]{2}", value))
    if kind == "bool":
        return value in ("true", "false")
    if kind == "ean":
        if not re.fullmatch(r"[0-9]{13}", value):
            return False
        return sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(value)) % 10 == 0
    try:
        if kind == "date":
            return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)) and date.fromisoformat(value) is not None
        if kind == "time":
            return bool(_TIME.fullmatch(value)) and datetime.fromisoformat(value).utcoffset() is not None
    except ValueError:
        return False
    return False


@dataclass(frozen=True)
class Rejected:
    row_no: int
    key: str
    code: str
    reason: str


@dataclass
class Validation:
    accepted: list
    rejected: list[Rejected]

    @property
    def count(self):
        return len(self.accepted) + len(self.rejected)


def _key(spec, row, number):
    parts = [row.get(k, "") for k in spec.keys]
    # Klucz źródłowy, chyba że jest uszkodzony lub zawiera nieoczekiwane znaki.
    if all(parts) and all(re.fullmatch(r"[A-Za-z0-9_/|:.+\-]+", p) for p in parts):
        key = "|".join(parts)
        if len(key) <= 200:
            return key
    return f"row:{number}"


def validate(spec, header, rows):
    accepted, rejected, candidates = [], [], []
    groups = defaultdict(list)
    for number, values in enumerate(rows, 1):
        row = dict(zip(header, values))
        key = _key(spec, row, number)
        error = None
        if len(values) != len(header):
            error = ("T-02", "Liczba pól w rekordzie nie odpowiada nagłówkowi.")
        else:
            errors = []
            for field in spec.fields:
                value = row.get(field.name, "")
                if not value:
                    if field.required:
                        errors.append(("T-03", f"Puste wymagane pole: {field.name}."))
                elif not valid(value, field.kind):
                    errors.append(("T-02", f"Niezgodny typ pola: {field.name}."))
                elif field.allowed and value not in field.allowed:
                    errors.append(("T-05", f"Wartość poza słownikiem pola: {field.name}."))
            # Jeden powód na odrzucony rekord. Najpierw typ i słownik, potem brak pola;
            # konflikt T-04 ma pierwszeństwo (wszystkie wiersze z tym kluczem).
            if errors:
                order = {"T-02": 0, "T-05": 1, "T-03": 2}
                error = min(errors, key=lambda e: order[e[0]])
        # Konflikty identyfikujemy wśród wszystkich rekordów z poprawnym kluczem.
        key_fields = [f for f in spec.fields if f.name in spec.keys]
        natural = None
        if len(values) == len(header) and all(
            row.get(f.name) and valid(row[f.name], f.kind) for f in key_fields
        ):
            natural = tuple(row[k] for k in spec.keys)
            groups[natural].append(tuple(row.get(n, "") for n in spec.headers))
        candidates.append((number, key, natural, row, error))
    conflicts = {k for k, entries in groups.items() if len(set(entries)) > 1}
    for number, key, natural, row, error in candidates:
        if natural in conflicts:
            error = ("T-04", "Konflikt treści dla klucza naturalnego w tym samym pliku.")
        if error:
            rejected.append(Rejected(number, key, *error))
        else:
            # Identyczne powtórzenie przyjmujemy; RZ-08 powstaje w transformacji.
            accepted.append((number, spec.target_row(row)))
    return Validation(accepted, rejected)
