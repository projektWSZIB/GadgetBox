"""Publiczny interfejs CLI GadgetBox: GB-14 implementuje polecenie import."""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

from etl.extract.delivery import DeliveryError, inspect_delivery, read_csv
from etl.validation.technical import validate


def _args():
    parser = argparse.ArgumentParser(prog="python -m etl")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("import", "validate"):
        p = sub.add_parser(name, help="Import do staging" if name == "import" else "Kontrola lokalna bez bazy")
        p.add_argument("--root", required=True, type=Path, help="Katalog dostawy/dni danych")
        p.add_argument("--from", dest="start", required=True, type=date.fromisoformat)
        p.add_argument("--to", dest="end", required=True, type=date.fromisoformat)
        p.add_argument("--report", type=Path, help="Raport JSON bez PII")
    return parser.parse_args()


def directories(args):
    if not args.root.is_dir() or args.start > args.end:
        raise ValueError("Niepoprawny katalog lub zakres dat.")
    result = []
    for path in args.root.iterdir():
        if not path.is_dir():
            continue
        try:
            day = date.fromisoformat(path.name)
        except ValueError:
            continue
        if day.isoformat() == path.name and args.start <= day <= args.end:
            result.append(path)
    if not result:
        raise ValueError("Brak dostaw w podanym przedziale.")
    return sorted(result)


def preview(directory):
    try:
        delivery = inspect_delivery(directory)
    except DeliveryError as exc:
        return {"day": directory.name, "status": "failed",
                "error": {"code": exc.code, "message": str(exc), "file": exc.key}}
    files = []
    for item in delivery.files:
        header, rows = read_csv(item)
        result = validate(item.spec, header, rows)
        codes = {}
        for reject in result.rejected:
            codes[reject.code] = codes.get(reject.code, 0) + 1
        files.append({"file": item.relative, "rows_read": result.count,
                      "rows_accepted": len(result.accepted), "rows_rejected": len(result.rejected),
                      "reject_codes": codes})
    return {"day": directory.name, "status": "validated", "generator_version": delivery.version,
            "seed": delivery.seed, "files": files}


def main():
    args = _args()
    reports = []
    try:
        paths = directories(args)
        if args.command == "import":
            from etl.staging.importer import connect, import_delivery
            with connect() as conn:
                for path in paths:
                    result = import_delivery(conn, path)
                    reports.append(result)
                    print(path.name, result["status"], result.get("run_ids", {}))
                    if result["status"] == "failed":
                        break
        else:
            for path in paths:
                result = preview(path)
                reports.append(result)
                print(path.name, result["status"])
    except Exception as exc:
        # Nie wypisujemy DSN, surowych danych ani komunikatu bazy z wartościami.
        print("Błąd:", type(exc).__name__, getattr(exc, "sqlstate", "") or "")
        if isinstance(exc, ValueError) and str(exc) in (
                "Niepoprawny katalog lub zakres dat.", "Brak dostaw w podanym przedziale."):
            print(str(exc))
        if isinstance(exc, RuntimeError) and str(exc).startswith("Import wymaga"):
            print(str(exc))
        reports.append({"status": "failed", "error": {"type": type(exc).__name__,
                                                        "sqlstate": getattr(exc, "sqlstate", None)}})
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(reports, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
        print("Raport:", args.report)
    return 1 if any(r["status"] == "failed" for r in reports) else 0


if __name__ == "__main__":
    sys.exit(main())
