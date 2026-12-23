"""Odczyt i preflight manifestu dostawy GB-10/11/12. Bez zapisu do źródła."""
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from etl.config.contracts import GENERATORS, SOURCES, Contract, resolve
from etl.extract.formats import FormatError, reader_for


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


class DeliveryError(Exception):
    """Kontrolowany błąd bez wartości danych osobowych."""

    def __init__(self, code, message, source="manifest", table="delivery", key="manifest.json"):
        super().__init__(message)
        self.code, self.source, self.table, self.key = code, source, table, key
        self.declared = ()  # pliki poprawnego manifestu, jeżeli błąd dotyczy pliku


@dataclass(frozen=True)
class InputFile:
    relative: str
    path: Path
    digest: str
    count: int
    spec: Contract
    scope: str = ""


@dataclass(frozen=True)
class Delivery:
    directory: Path
    digest: str
    day: date
    generator: str
    version: str
    seed: int
    files: tuple[InputFile, ...]

    @property
    def sources(self):
        return sorted({f.spec.source for f in self.files})


def source_hints(directory):
    sources = [s for s in SOURCES if (Path(directory) / s).is_dir()]
    return sources or ["manifest"]


def _file_error(code, item, message):
    return DeliveryError(code, message, item.spec.source, item.spec.table, item.relative)


def load_bytes(item):
    """Bajty pliku zgodne z hashem manifestu; ponowna kontrola także w transakcji."""
    try:
        if item.path.is_symlink() or item.path.parent.is_symlink():
            raise _file_error("T-06", item, "Dowiązanie w ścieżce pliku.")
        raw = item.path.read_bytes()
    except OSError as exc:
        raise _file_error("T-06", item, "Nie można odczytać deklarowanego pliku.") from exc
    if sha256(raw) != item.digest:
        raise _file_error("T-06", item, "Niezgodny SHA-256.")
    return raw


def check_file(item):
    """Hash, liczność i nagłówek (T-01/T-06). Zwraca zweryfikowane bajty."""
    raw = load_bytes(item)
    try:
        count, header_error = reader_for(item.spec).inspect(item.spec, raw)
    except FormatError as exc:
        raise _file_error(exc.code, item, str(exc)) from exc
    if count != item.count:
        raise _file_error("T-06", item, "Liczba rekordów różna od manifestu.")
    if header_error is not None:
        raise _file_error(header_error.code, item, str(header_error))
    return raw


def records(item, raw):
    """Rekordy pliku z bajtów zwróconych przez check_file()."""
    return reader_for(item.spec).records(item.spec, raw)


def read_csv(item):
    """Zgodność z API GB-14: nagłówek i rekordy CSV po pełnej kontroli pliku."""
    raw = check_file(item)
    return reader_for(item.spec).header_rows(item.spec, raw)


MANIFEST_KEYS = frozenset({"synthetic", "generator", "generator_version", "seed", "data_day", "files"})
FILE_KEYS = frozenset({"path", "sha256", "rows"})


class _Object(dict):
    """Obiekt JSON z listą powtórzonych kluczy (json.loads zostawia ostatnią wartość)."""

    duplicates = ()


class _Constant:
    """Niedozwolona stała JSON lub liczba całkowita poza zakresem manifestu."""


def _manifest_int(value):
    """W manifeście największy dozwolony typ to bigint (19 cyfr plus znak).

    Nie konwertujemy dowolnie długiej liczby, aby zachować jednoznaczne T-06
    dla metadanych i T-07 dla pola synthetic, także powyżej limitu Pythona.
    """
    if len(value.lstrip("-")) > 19:
        return _Constant()
    return int(value)


def _pairs(pairs):
    obj = _Object()
    duplicates = []
    for key, value in pairs:
        if key in obj:
            duplicates.append(key)
        obj[key] = value
    obj.duplicates = tuple(duplicates)
    return obj


def _manifest(directory, mp):
    """Odczyt manifestu bez niejednoznaczności.

    GB-09: dostawa bez jednoznacznego "synthetic": true to T-07; dotyczy to także
    manifestu nieczytelnego, z powtórzonym kluczem synthetic (json.loads wziąłby
    ostatnią wartość, więc false+true przeszłoby zależnie od kolejności) i z
    niedozwoloną stałą. Pozostałe naruszenia struktury manifestu to T-06
    (niezgodny manifest), jak w GB-14.
    """
    try:
        if directory.is_symlink() or mp.is_symlink():
            raise DeliveryError("T-06", "Dowiązanie w ścieżce dostawy.")
        raw = mp.read_bytes()
        manifest = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                              parse_int=_manifest_int, parse_constant=lambda _name: _Constant())
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise DeliveryError("T-07", "Brak czytelnej deklaracji danych syntetycznych.") from exc
    if not isinstance(manifest, dict) or "synthetic" in manifest.duplicates:
        raise DeliveryError("T-07", "Niejednoznaczna deklaracja synthetic.")
    if manifest.get("synthetic") is not True:
        raise DeliveryError("T-07", "Brak synthetic=true.")
    if manifest.duplicates:
        raise DeliveryError("T-06", "Powtórzony klucz w manifeście.")
    if set(manifest) != MANIFEST_KEYS:
        raise DeliveryError("T-06", "Brak wymaganego albo nieznany klucz manifestu.")
    return raw, manifest


def inspect_delivery(directory):
    """Pełny preflight: manifest, ścieżki, właściciel pliku, hash, liczność, nagłówki."""
    directory = Path(directory)
    mp = directory / "manifest.json"
    raw, manifest = _manifest(directory, mp)
    try:
        if not isinstance(manifest["data_day"], str):
            raise TypeError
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
    generator = manifest.get("generator")
    if not isinstance(generator, str):
        raise DeliveryError("T-06", "Niezgodne metadane manifestu: generator nie jest tekstem.")
    if generator not in GENERATORS:
        # Kod generatora nie należy do T-06/T-07; dostawa nie jest importowana.
        raise DeliveryError(None, "Nieznany generator manifestu (GB-09: GB-10, GB-11, GB-12).")
    files = []
    seen = set()
    for entry in manifest["files"]:
        if not isinstance(entry, dict) or entry.duplicates or set(entry) != FILE_KEYS:
            raise DeliveryError("T-06", "Nieprawidłowy wpis pliku w manifeście (klucze path, sha256, rows).")
        relative = entry.get("path")
        if not isinstance(relative, str):
            raise DeliveryError("T-06", "Ścieżka pliku w manifeście nie jest tekstem.")
        # Ścisła allowlista jednocześnie chroni przed ../ i ścieżkami bezwzględnymi.
        resolved = resolve(relative)
        if resolved is None:
            raise DeliveryError(None, "Nieobsługiwany plik manifestu; nie pomijamy dostawy częściowo.")
        spec, scope = resolved
        if generator not in spec.generators:
            raise DeliveryError(None, "Plik nie należy do generatora manifestu według GB-09.",
                                spec.source, spec.table, relative)
        if relative in seen:
            raise DeliveryError("T-06", "Powtórzona ścieżka w manifeście.")
        seen.add(relative)
        digest, count = entry.get("sha256"), entry.get("rows")
        if (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or type(count) is not int or not 0 <= count < 2**31):
            raise DeliveryError("T-06", "Niepoprawny hash lub liczność manifestu.")
        path = directory / relative
        files.append(InputFile(relative, path, digest, count, spec, scope))
    delivery = Delivery(directory, sha256(raw), day, generator, version, seed,
                        tuple(sorted(files, key=lambda x: x.relative)))
    try:
        for item in delivery.files:
            try:
                if item.path.is_symlink() or item.path.parent.is_symlink():
                    raise _file_error("T-06", item, "Dowiązanie w ścieżce pliku.")
                if not item.path.resolve().is_relative_to(directory.resolve()):
                    raise _file_error("T-06", item, "Ścieżka poza katalogiem dostawy.")
            except (OSError, RuntimeError) as exc:
                raise _file_error("T-06", item, "Nie można rozwiązać ścieżki pliku.") from exc
        actual = {p.relative_to(directory).as_posix() for p in directory.rglob("*")
                  if p.is_file() and p != mp}
        if actual != seen:
            missing = sorted(seen - actual)
            if missing:
                item = next(f for f in files if f.relative == missing[0])
                raise _file_error("T-06", item, "Brak deklarowanego pliku.")
            raise DeliveryError("T-06", "Dostawa ma pliki nieujęte w manifeście.")
        # Walidacja krytyczna wszystkich plików przed zapisem danych.
        for item in delivery.files:
            check_file(item)
    except DeliveryError as exc:
        # Manifest jest poprawny: raport awarii rozlicza wszystkie zadeklarowane pliki.
        exc.declared = delivery.files
        raise
    return delivery


def recheck_manifest(delivery):
    try:
        raw = (delivery.directory / "manifest.json").read_bytes()
    except OSError as exc:
        raise DeliveryError("T-06", "Manifest zniknął podczas importu.") from exc
    if sha256(raw) != delivery.digest:
        raise DeliveryError("T-06", "Manifest zmieniono podczas importu.")
