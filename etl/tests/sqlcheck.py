"""Zapytania kontrolne GB-16 jako kod testowany.

- `contract_values()` renderuje z rejestru kontraktów blok VALUES używany w K11
  (plik -> tabela staging i kolumny klucza); test jednostkowy pilnuje, żeby blok w
  verify_gb16.sql był z nim identyczny.
- `section()` wycina z pliku verify_*.sql jedno zapytanie po znaczniku `\\echo '== K11.`,
  aby testy integracyjne wykonywały dokładnie SQL z repozytorium, a nie jego kopię.
"""
import re
from pathlib import Path

from etl.config.contracts import STOCK, all_contracts

ROOT = Path(__file__).resolve().parents[2]
VERIFY_GB16 = ROOT / "etl/tests/verify_gb16.sql"
VERIFY_GB10_GB11 = ROOT / "etl/tests/verify_gb10_gb11.sql"
BEGIN = "-- BEGIN contract (generowane: python -m etl.tests.sqlcheck)"
END = "-- END contract"


def _file_regex(spec):
    if spec is STOCK:
        return r"^stock_[A-Za-z0-9_-]{1,40}\.csv$"
    return "^" + re.escape(spec.filename) + "$"


def contract_values():
    rows = []
    for spec in sorted(all_contracts().values(), key=lambda s: (s.source, s.filename)):
        if spec.table == "control_case":
            continue
        aliases = dict(spec.aliases)
        columns = ", ".join("'" + aliases.get(k, k) + "'" for k in spec.keys)
        rows.append(f"        ('{spec.source}', '{_file_regex(spec)}', '{spec.table}', ARRAY[{columns}])")
    return "\n".join([BEGIN, "    contract (source_system, file_regex, table_name, key_columns) AS (",
                      "        VALUES", ",\n".join(rows), "    ),", END])


def embedded_values(path=VERIFY_GB16):
    text = path.read_text(encoding="utf-8")
    start = text.index(BEGIN)
    return text[start:text.index(END, start) + len(END)]


def section(path, label):
    """Zapytanie SQL sekcji `label` (np. "K11", "S2") bez poleceń psql."""
    text = path.read_text(encoding="utf-8")
    marker = f"\\echo '== {label}."
    start = text.index(marker)
    start = text.index("\n", start) + 1
    end = text.find("\\echo '== ", start)
    body = text[start:end if end != -1 else len(text)]
    return body.strip().rstrip(";")


if __name__ == "__main__":
    print(contract_values())
