"""Adaptery formatów dostaw: CSV (GB-14) i JSON Lines (GB-16).

Adapter zamienia surowe bajty pliku na rekordy z tekstowymi wartościami pól
kontraktu, tak jak zapisuje je staging (kolumny text). Typy sprawdza
`etl.validation.technical`. Adapter nie czyta pliku z dysku: działa na tych
samych bajtach, dla których policzono SHA-256, więc zmiana pliku po walidacji
nie może trafić do staging.

Rejestr `READERS` pozwala dodać kolejny format bez zmiany importera.
"""
import csv
import io
import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from threading import RLock

# Wartość pola o niezgodnym typie JSON. Znak NUL nie przechodzi żadnego typu
# GB-09, więc walidator odrzuci rekord jako T-02, a wartość nie trafi do staging.
WRONG_TYPE = "\x00"
_CSV_LIMIT_LOCK = RLock()


class FormatError(Exception):
    """Błąd całego pliku (nagłówek, kodowanie CSV). code=None: brak kodu w GB-09."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Record:
    row_no: int
    values: dict
    error: tuple | None = None
    # Wartości spoza nagłówka (CSV) lub pola spoza kontraktu (JSONL). Wchodzą do porównania
    # treści T-04 (GB-14 QA: bez utraty nadmiarowych pól), nie do staging.
    extra: tuple = ()


class CsvReader:
    """CSV UTF-8 bez BOM, `,`, `"`, nagłówek w pierwszym wierszu (GB-09)."""

    fmt = "csv"

    @staticmethod
    def _text(raw):
        if raw.startswith(b"\xef\xbb\xbf"):
            raise FormatError(None, "CSV ma BOM, kontrakt wymaga UTF-8 bez BOM.")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise FormatError(None, "Niepoprawne kodowanie CSV (wymagane UTF-8).") from exc

    def _rows(self, raw):
        # Limit csv jest globalny dla procesu. Pole poprawne składniowo, lecz
        # za długie dla kontraktu, musi trafić do walidacji rekordu (T-02).
        # Bajty pliku są już w pamięci, więc jego rozmiar ogranicza parser.
        with _CSV_LIMIT_LOCK:
            previous = csv.field_size_limit()
            csv.field_size_limit(max(previous, len(raw)))
            try:
                reader = csv.reader(io.StringIO(self._text(raw), newline=""), strict=True)
                header = next(reader, [])
                yield header
                yield from reader
            except csv.Error as exc:
                raise FormatError(None, "Niepoprawna składnia CSV.") from exc
            finally:
                csv.field_size_limit(previous)

    def inspect(self, spec, raw):
        """Liczba rekordów i ewentualny błąd nagłówka (T-01 albo bez kodu).

        Kolejność jak w GB-14: najpierw liczność (T-06), potem nagłówek.
        """
        rows = self._rows(raw)
        header = next(rows)
        count = sum(1 for _ in rows)
        required = {f.name for f in spec.fields if f.required}
        missing = required - set(header)
        if missing:
            return count, FormatError("T-01", "Brak wymaganych kolumn: " + ", ".join(sorted(missing)))
        if len(header) != len(set(header)) or set(header) - set(spec.headers):
            return count, FormatError(None, "Powtórzone lub nieznane nagłówki; wymagane uzgodnienie.")
        return count, None

    def records(self, spec, raw):
        rows = self._rows(raw)
        header = next(rows)
        for number, values in enumerate(rows, 1):
            error = (None if len(values) == len(header)
                     else ("T-02", "Liczba pól w rekordzie nie odpowiada nagłówkowi."))
            yield Record(number, dict(zip(header, values)), error, tuple(values[len(header):]))

    def header_rows(self, spec, raw):
        """Zgodność z API GB-14: nagłówek i lista rekordów."""
        rows = list(self._rows(raw))
        return rows[0], rows[1:]


class _Duplicate(ValueError):
    pass


def _pairs(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise _Duplicate("Powtórzony klucz obiektu JSON.")
    return dict(pairs)


def _constant(name):
    raise ValueError(f"Niedozwolona stała JSON {name}.")


def _integer(value):
    """Integer GB-09 ma najwyżej 10 cyfr; zachowaj klucz wadliwego rekordu."""
    if len(value.lstrip("-")) > 10:
        return WRONG_TYPE
    return int(value)


def _decimal(value):
    """Przepełnienie zakresu Decimal nie może przerwać odczytu pliku.

    Liczba zmiennoprzecinkowa JSON nie jest żadnym typem docelowym kontraktu.
    Zachowujemy pozostałe pola obiektu, w tym naturalny klucz rekordu.
    """
    try:
        return Decimal(value)
    except InvalidOperation:
        return WRONG_TYPE


def _json_text(value, kind):
    """Tekstowa postać wartości JSON zgodna z typem GB-09 albo WRONG_TYPE.

    Kwoty, daty, czasy i kody są tekstem (GB-09: kwoty jako tekst, żeby zachować
    dwa miejsca po kropce). Liczba całkowita to liczba JSON, flaga to true/false.
    """
    if value is None:
        return None
    if kind == "bool":
        return ("true" if value else "false") if isinstance(value, bool) else WRONG_TYPE
    if kind == "int":
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
        return WRONG_TYPE
    return value if isinstance(value, str) else WRONG_TYPE


class JsonlReader:
    """JSON Lines: jeden obiekt w wierszu (GB-09). Wiersz to rekord.

    Błąd składni, kodowania lub typu wartości: T-02 rekordu. Brak klucza albo
    null: brak wartości (T-03 dla pola wymaganego). Pole spoza kontraktu: T-02
    (import przyjmuje tylko to, co jest w kontrakcie). Liczby z kropką są
    parsowane jako Decimal, nigdy float.
    """

    fmt = "jsonl"

    @staticmethod
    def _lines(raw):
        if not raw:
            return []
        lines = raw.split(b"\n")
        if raw.endswith(b"\n"):
            lines.pop()
        return lines

    def inspect(self, spec, raw):
        # JSONL nie ma nagłówka: brak pola w obiekcie to T-03 rekordu, nie T-01.
        return len(self._lines(raw)), None

    def records(self, spec, raw):
        kinds = spec.kinds
        for number, line in enumerate(self._lines(raw), 1):
            try:
                text = line.decode("utf-8")
            except UnicodeDecodeError:
                yield Record(number, {}, ("T-02", "Niepoprawne kodowanie UTF-8 wiersza."))
                continue
            try:
                obj = json.loads(text, parse_float=_decimal, parse_int=_integer,
                                 parse_constant=_constant, object_pairs_hook=_pairs)
            except (ValueError, RecursionError):
                # Także pusty wiersz, BOM, powtórzony klucz i NaN/Infinity.
                yield Record(number, {}, ("T-02", "Niepoprawna składnia JSON wiersza."))
                continue
            if not isinstance(obj, dict):
                yield Record(number, {}, ("T-02", "Wiersz nie jest obiektem JSON."))
                continue
            values, error, extra = {}, None, []
            for key, value in obj.items():
                kind = kinds.get(key)
                if kind is None:
                    error = ("T-02", "Pole spoza kontraktu w obiekcie JSON.")
                    extra.append((key, json.dumps(value, sort_keys=True, default=str)))
                    continue
                values[key] = _json_text(value, kind)
            yield Record(number, values, error, tuple(sorted(extra)))


READERS = {reader.fmt: reader for reader in (CsvReader(), JsonlReader())}


def reader_for(spec):
    try:
        return READERS[spec.fmt]
    except KeyError as exc:
        raise FormatError(None, f"Brak adaptera formatu {spec.fmt}.") from exc
