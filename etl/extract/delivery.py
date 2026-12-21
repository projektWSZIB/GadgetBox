"""Odczyt i preflight manifestu. Bez zapisu do źródła."""
import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from etl.config.contracts import CONTRACTS, Contract


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


class DeliveryError(Exception):
    """Kontrolowany błąd bez wartości danych osobowych."""

    def __init__(self, code, message, source="manifest", table="delivery", key="manifest.json"):
        super().__init__(message)
        self.code, self.source, self.table, self.key = code, source, table, key


@dataclass(frozen=True)
class InputFile:
    relative: str
    path: Path
    digest: str
    count: int
    spec: Contract


@dataclass(frozen=True)
class Delivery:
    directory: Path
    digest: str
    day: date
    generator: str
    version: str
    seed: int
    files: tuple[InputFile, ...]


def source_hints(directory):
    sources = [s for s in ("erp", "marketplace", "shop") if (directory / s).is_dir()]
    return sources or ["manifest"]


def _file_error(code, item, message):
    return DeliveryError(code, message, item.spec.source, item.spec.table, item.relative)


def read_csv(item):
    """Czyta dokładnie te bajty, które deklaruje manifest; zwraca rekordy bez nagłówka."""
    try:
        # Kontrola także przy ponownym odczycie w transakcji.
        if item.path.is_symlink() or item.path.parent.is_symlink():
            raise _file_error("T-06", item, "Dowiązanie w ścieżce pliku.")
        raw = item.path.read_bytes()
    except OSError as exc:
        raise _file_error("T-06", item, "Nie można odczytać deklarowanego pliku.") from exc
    if sha256(raw) != item.digest:
        raise _file_error("T-06", item, "Niezgodny SHA-256.")
    try:
        if raw.startswith(b"\xef\xbb\xbf"):
            raise _file_error(None, item, "CSV ma BOM, kontrakt wymaga UTF-8 bez BOM.")
        reader = csv.reader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True)
        header = next(reader, [])
        rows = list(reader)
    except (UnicodeError, csv.Error) as exc:
        raise _file_error(None, item, "Niepoprawna składnia CSV albo kodowanie.") from exc
    if len(rows) != item.count:
        raise _file_error("T-06", item, "Liczba rekordów różna od manifestu.")
    required = {f.name for f in item.spec.fields if f.required}
    missing = required - set(header)
    if missing:
        raise _file_error("T-01", item, "Brak wymaganych kolumn: " + ", ".join(sorted(missing)))
    if len(header) != len(set(header)) or set(header) - set(item.spec.headers):
        raise _file_error(None, item, "Powtórzone lub nieznane nagłówki; wymagane uzgodnienie.")
    return header, rows


def inspect_delivery(directory):
    directory = Path(directory)
    mp = directory / "manifest.json"
    try:
        if directory.is_symlink() or mp.is_symlink():
            raise DeliveryError("T-06", "Dowiązanie w ścieżce dostawy.")
        raw = mp.read_bytes()
        manifest = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise DeliveryError("T-07", "Brak czytelnej deklaracji danych syntetycznych.") from exc
    if not isinstance(manifest, dict) or manifest.get("synthetic") is not True:
        raise DeliveryError("T-07", "Brak synthetic=true.")
    try:
        day = date.fromisoformat(manifest["data_day"])
        if day.isoformat() != directory.name or day.isoformat() != manifest["data_day"]:
            raise ValueError
        version, seed = manifest["generator_version"], manifest["seed"]
        if (not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", version)
                or type(seed) is not int or not -(2**63) <= seed < 2**63):
            raise ValueError
        if not isinstance(manifest["files"], list) or not manifest["files"]:
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise DeliveryError("T-06", "Niezgodne metadane manifestu lub dzień danych.") from exc
    if manifest.get("generator") != "GB-10":
        raise DeliveryError(None, "GB-14 obsługuje manifest GB-10; GB-16 rozszerzy adaptery.")
    files = []
    seen = set()
    for entry in manifest["files"]:
        if not isinstance(entry, dict):
            raise DeliveryError("T-06", "Nieprawidłowy wpis pliku w manifeście.")
        relative = entry.get("path")
        # Ścisła allowlista jednocześnie chroni przed ../ i ścieżkami bezwzględnymi.
        if not isinstance(relative, str) or relative not in CONTRACTS:
            raise DeliveryError(None, "Nieobsługiwany plik manifestu; nie pomijamy dostawy częściowo.")
        if relative in seen:
            raise DeliveryError("T-06", "Powtórzona ścieżka w manifeście.")
        seen.add(relative)
        digest, count = entry.get("sha256"), entry.get("rows")
        if (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or type(count) is not int or not 0 <= count < 2**31):
            raise DeliveryError("T-06", "Niepoprawny hash lub liczność manifestu.")
        path = directory / relative
        if not path.resolve().is_relative_to(directory.resolve()):
            raise DeliveryError("T-06", "Ścieżka poza katalogiem dostawy.")
        files.append(InputFile(relative, path, digest, count, CONTRACTS[relative]))
    actual = {p.relative_to(directory).as_posix() for p in directory.rglob("*")
              if p.is_file() and p != mp}
    if actual != seen:
        missing = sorted(seen - actual)
        if missing:
            item = next(f for f in files if f.relative == missing[0])
            raise _file_error("T-06", item, "Brak deklarowanego pliku.")
        raise DeliveryError("T-06", "Dostawa ma pliki nieujęte w manifeście.")
    delivery = Delivery(directory, sha256(raw), day, "GB-10", version, seed,
                        tuple(sorted(files, key=lambda x: x.relative)))
    for item in delivery.files:
        read_csv(item)
    return delivery


def recheck_manifest(delivery):
    try:
        raw = (delivery.directory / "manifest.json").read_bytes()
    except OSError as exc:
        raise DeliveryError("T-06", "Manifest zniknął podczas importu.") from exc
    if sha256(raw) != delivery.digest:
        raise DeliveryError("T-06", "Manifest zmieniono podczas importu.")
