"""Wydzielona baza testowa PostgreSQL 17 ze wszystkimi migracjami z db/migrations, bez danych demo.

Połączenie administracyjne z konfiguracji libpq (PGHOST, PGPORT, PGUSER,
PGPASSFILE), z pominięciem PGOPTIONS ustawionego dla importu. Narzędzie nie
usuwa istniejących baz: odmawia pracy, gdy nazwa jest zajęta. Usunąć może
wyłącznie bazę testów integracyjnych z prefiksem gadgetbox_gb16_it_.

    python -m etl.tests.dbsetup create gadgetbox_gb16_full
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME = re.compile(r"gadgetbox_gb1[46]_[a-z0-9_]{1,40}")
DISPOSABLE = "gadgetbox_gb16_it_"


def admin(dbname="postgres"):
    import psycopg
    # role=none: połączenie administracyjne nie dziedziczy PGOPTIONS=-c role=gb_loader.
    return psycopg.connect(dbname=dbname, options="-c role=none", autocommit=True)


def create(name):
    if not NAME.fullmatch(name):
        raise ValueError("Nazwa bazy testowej musi mieć postać gadgetbox_gb14_* albo gadgetbox_gb16_*.")
    from psycopg import sql
    with admin() as conn:
        if conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
            raise ValueError(f"Baza {name} istnieje; wybierz nową nazwę, niczego nie usunięto.")
        version = conn.execute("SHOW server_version_num").fetchone()[0]
        if not str(version).startswith("17"):
            raise ValueError("Wymagany PostgreSQL 17.")
        conn.execute(sql.SQL("CREATE DATABASE {} ENCODING 'UTF8' TEMPLATE template0").format(
            sql.Identifier(name)))
    applied = []
    with admin(name) as conn:
        for path in sorted((ROOT / "db/migrations").glob("*.sql")):
            conn.execute(path.read_text(encoding="utf-8"))
            applied.append(path.name)
        runs = conn.execute("SELECT count(*) FROM staging.load_run").fetchone()[0]
    if runs:
        raise RuntimeError("Nowa baza ma przebiegi w staging.")
    return applied


def drop(name):
    if not name.startswith(DISPOSABLE) or not NAME.fullmatch(name):
        raise ValueError("Usuwamy tylko bazy testów integracyjnych gadgetbox_gb16_it_*.")
    from psycopg import sql
    with admin() as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("create", "drop"))
    parser.add_argument("name")
    args = parser.parse_args()
    try:
        if args.action == "create":
            print("Migracje:", ", ".join(create(args.name)))
            print("Utworzono pustą bazę testową:", args.name)
        else:
            drop(args.name)
            print("Usunięto bazę testową:", args.name)
    except (ValueError, RuntimeError) as exc:
        print("Błąd:", exc)
        sys.exit(1)
