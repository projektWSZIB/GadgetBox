"""Publiczny interfejs CLI GadgetBox: polecenia import (GB-14/16) i validate."""
import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

from etl.extract.delivery import DeliveryError, check_file, inspect_delivery, records
from etl.validation.technical import validate_records


def _args(argv=None):
    parser = argparse.ArgumentParser(prog="python -m etl")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("import", "validate"):
        p = sub.add_parser(name, help="Import do staging" if name == "import" else "Kontrola lokalna bez bazy")
        p.add_argument("--root", required=True, type=Path,
                       help="Katalog dostaw jednego generatora (podkatalogi RRRR-MM-DD)")
        p.add_argument("--from", dest="start", required=True, type=date.fromisoformat)
        p.add_argument("--to", dest="end", required=True, type=date.fromisoformat)
        p.add_argument("--report", type=Path, help="Raport JSON bez PII")
    return parser.parse_args(argv)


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
    """Kontrola lokalna bez bazy: te same reguły i to samo rozliczenie co import."""
    started = time.perf_counter()
    try:
        delivery = inspect_delivery(directory)
    except DeliveryError as exc:
        files = [{"file": item.relative, "table": item.spec.table, "scope_code": item.scope,
                  "manifest_rows": item.count,
                  "status": "failed" if item.relative == exc.key else "not_processed"}
                 for item in exc.declared]
        return {"day": directory.name, "status": "failed", "files": files, "counts": [],
                "error": {"code": exc.code, "message": str(exc), "file": exc.key},
                "elapsed_s": round(time.perf_counter() - started, 4)}
    files = []
    tables = {}
    for item in delivery.files:
        result = validate_records(item.spec, records(item, check_file(item)),
                                  scope=item.scope, day=delivery.day)
        codes = {}
        for reject in result.rejected:
            codes[reject.code] = codes.get(reject.code, 0) + 1
        figures = (result.count, result.accepted_count, len(result.rejected))
        files.append({"file": item.relative, "table": item.spec.table, "scope_code": item.scope,
                      "manifest_rows": item.count, "status": "validated",
                      "rows_read": figures[0], "rows_accepted": figures[1],
                      "rows_rejected": figures[2], "reject_codes": dict(sorted(codes.items()))})
        total = tables.setdefault(item.spec.table, [0, 0, 0])
        for j, value in enumerate(figures):
            total[j] += value
    return {"day": directory.name, "status": "validated", "generator": delivery.generator,
            "generator_version": delivery.version, "seed": delivery.seed,
            "manifest_hash": delivery.digest, "files": files,
            "counts": [{"table": t, "rows_read": f[0], "rows_accepted": f[1], "rows_rejected": f[2]}
                       for t, f in sorted(tables.items())],
            "elapsed_s": round(time.perf_counter() - started, 4)}


FIGURES = ("rows_read", "rows_accepted", "rows_rejected")


def summary(reports, elapsed):
    """Rozliczenie przebiegu CLI z raportów dostaw (import i validate).

    Tabele liczymy wyłącznie z `counts`: dla importu to liczności zatwierdzone w
    staging (dostawa failed ma counts=[]), dla validate liczności sprawdzone lokalnie.
    """
    statuses, files, tables, codes = {}, {}, {}, {}
    for report in reports:
        statuses[report["status"]] = statuses.get(report["status"], 0) + 1
        for item in report.get("files", []):
            state = item.get("status", "validated")
            files[state] = files.get(state, 0) + 1
            if state in ("loaded", "validated"):
                for code, number in item.get("reject_codes", {}).items():
                    codes[code] = codes.get(code, 0) + number
        for count in report.get("counts", []):
            figures = tables.setdefault(count["table"], [0, 0, 0])
            for j, name in enumerate(FIGURES):
                figures[j] += count[name]
    totals = [sum(f[j] for f in tables.values()) for j in range(3)]
    if any(f[0] != f[1] + f[2] for f in tables.values()) or totals[0] != totals[1] + totals[2]:
        raise RuntimeError("Niezgodne podsumowanie: rows_read != rows_accepted + rows_rejected.")
    return {"deliveries": dict(sorted(statuses.items())), "deliveries_total": len(reports),
            "files": dict(sorted(files.items())), "files_total": sum(files.values()),
            "tables": {t: dict(zip(FIGURES, f)) for t, f in sorted(tables.items())},
            "reject_codes": dict(sorted(codes.items())),
            **dict(zip(FIGURES, totals)), "elapsed_s": round(elapsed, 3),
            "rows_per_s": round(totals[0] / elapsed, 1) if elapsed and totals[0] else None}


def main(argv=None):
    args = _args(argv)
    reports = []
    started = time.perf_counter()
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
                        print("  błąd:", json.dumps(result.get("error"), ensure_ascii=False))
                        # Kolejne dni nie są importowane: raport wymienia je jawnie.
                        reports.extend({"day": rest.name, "status": "not_processed",
                                        "reason": f"przerwano po błędzie dostawy {path.name}"}
                                       for rest in paths[paths.index(path) + 1:])
                        break
        else:
            for path in paths:
                result = preview(path)
                reports.append(result)
                print(path.name, result["status"])
    except Exception as exc:  # noqa: BLE001 - raport bez DSN i danych
        # Nie wypisujemy DSN, surowych danych ani komunikatu bazy z wartościami.
        print("Błąd:", type(exc).__name__, getattr(exc, "sqlstate", "") or "")
        if isinstance(exc, ValueError) and str(exc) in (
                "Niepoprawny katalog lub zakres dat.", "Brak dostaw w podanym przedziale."):
            print(str(exc))
        if isinstance(exc, RuntimeError) and str(exc).startswith("Import wymaga"):
            print(str(exc))
        reports.append({"status": "failed", "error": {"type": type(exc).__name__,
                                                        "sqlstate": getattr(exc, "sqlstate", None)}})
    total = summary(reports, time.perf_counter() - started)
    print("Podsumowanie:", json.dumps({k: total[k] for k in ("deliveries", "files", "rows_read",
                                                             "rows_accepted", "rows_rejected",
                                                             "reject_codes", "elapsed_s", "rows_per_s")},
                                      ensure_ascii=False))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        # Format GB-14 bez zmian (lista dostaw); podsumowanie w osobnym pliku obok.
        args.report.write_text(json.dumps(reports, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
        side = args.report.with_name(args.report.stem + ".summary.json")
        side.write_text(json.dumps(total, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("Raport:", args.report, side)
    return 1 if any(r["status"] == "failed" for r in reports) else 0


if __name__ == "__main__":
    sys.exit(main())
