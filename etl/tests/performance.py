"""Test wolumenowy importu GB-16: pełne dostawy generatorów i duże pliki syntetyczne.

Kod wyjścia 0 importera nie wystarcza. Każdy tryb kończy się werdyktem z listą
kontroli wykonanych na bazie (PASS/FAIL/WARN/SKIPPED). FAIL daje kod wyjścia 1,
INCOMPLETE (pominięte kontrole bez FAIL) daje kod 2:

- liczności z manifestów (wygenerowane) = odczytane przez import,
- przyjęte w load_count = wiersze zapisane w PostgreSQL, odrzucone = reject_log,
- brak odrzuceń nieobjaśnionych przypadkami kontrolnymi generatora,
- metadane magazynowe: scope_code = kod z nazwy pliku = warehouse_code wierszy,
  snapshot_date = dzień dostawy,
- brak przebiegów running/failed,
- ponowny import: same skipped_manifest i liczności bez zmian (--repeat),
- progi skali (zamówienia, zdarzenia, miesiące historii, magazyny); źródło bez
  danych dostaje SKIPPED, nigdy PASS.

Uruchamia publiczne CLI w tym samym procesie, aby zmierzyć szczytową pamięć.
Wymaga konfiguracji libpq z rolą gb_loader (jak `python -m etl import`) i pustej
bazy z `python -m etl.tests.dbsetup create`.

    python -m etl.tests.performance deliveries --root data/gb10_full/dostawy \
        --root data/gb11_full/dostawy --from 2024-12-01 --to 2026-12-01 --repeat \
        --min-orders 100000 --min-events 1000000 --min-months 24 --out data/perf.json
    python -m etl.tests.performance synthetic --events 1000000 --stock-rows 600000 \
        --warehouses 5 --repeat --out data/perf_big.json
"""
import argparse
import json
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

NFR07 = ("Nie oceniono w całości: zmierzono generację (jeżeli podano --generate-s) i import do "
         "staging. Transformacja core/mart i publikacja nie należą do GB-16 i nie istnieją, "
         "więc czas uruchomienia od zera (NFR-07) wymaga pomiaru po GB-18/GB-25.")


def peak_rss_mb():
    """Szczytowa pamięć procesu (Windows: PeakWorkingSetSize, Linux: ru_maxrss)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        query = kernel32.K32GetProcessMemoryInfo
        query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        query.restype = wintypes.BOOL
        if not query(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return None
        return round(counters.PeakWorkingSetSize / 2**20, 1)
    import resource
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


class Verdict:
    def __init__(self):
        self.checks = []

    def add(self, name, status, **details):
        self.checks.append({"check": name, "status": status, **details})

    def expect(self, name, ok, **details):
        self.add(name, "PASS" if ok else "FAIL", **details)

    def result(self):
        failed = [c["check"] for c in self.checks if c["status"] == "FAIL"]
        skipped = [c["check"] for c in self.checks if c["status"] == "SKIPPED"]
        status = "FAIL" if failed else "INCOMPLETE" if skipped else "PASS"
        return {"verdict": status, "failed": failed, "skipped": skipped, "checks": self.checks}


def _import(root, start, end, report):
    from etl.__main__ import main
    began = time.perf_counter()
    code = main(["import", "--root", str(root), "--from", start, "--to", end, "--report", str(report)])
    elapsed = time.perf_counter() - began
    deliveries = json.loads(report.read_text(encoding="utf-8"))
    summary = json.loads(report.with_name(report.stem + ".summary.json").read_text(encoding="utf-8"))
    preflight = sum(d.get("preflight_s", 0) for d in deliveries)
    validate = sum(f.get("validate_s", 0) for d in deliveries for f in d.get("files", []))
    write = sum(f.get("write_s", 0) for d in deliveries for f in d.get("files", []))
    return {"root": str(root), "exit_code": code, "elapsed_s": round(elapsed, 2),
            "preflight_s": round(preflight, 2), "validate_s": round(validate, 2),
            "write_s": round(write, 2), "summary": summary,
            "rows_per_s": round(summary["rows_read"] / elapsed, 1) if elapsed else None,
            "_deliveries": deliveries}


def _manifest_rows(root, start, end):
    """Liczności zadeklarowane przez generator w manifestach zakresu (bez control_cases)."""
    total = 0
    for path in sorted(Path(root).iterdir()):
        try:
            day = date.fromisoformat(path.name)
        except ValueError:
            continue
        if start <= day <= end and (path / "manifest.json").is_file():
            manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
            if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
                raise ValueError("Niezgodna struktura manifestu.")
            for entry in manifest["files"]:
                if (not isinstance(entry, dict) or not isinstance(entry.get("path"), str)
                        or type(entry.get("rows")) is not int or not 0 <= entry["rows"] < 2**31):
                    raise ValueError("Niezgodna liczność lub ścieżka pliku manifestu.")
                if not entry["path"].endswith("control_cases.csv"):
                    total += entry["rows"]
    return total


def _snapshot(conn):
    from psycopg import sql
    tables = [r[0] for r in conn.execute(
        """SELECT table_name FROM information_schema.tables WHERE table_schema = 'staging'
        AND table_type = 'BASE TABLE' ORDER BY 1""").fetchall()]
    return {t: conn.execute(sql.SQL("SELECT count(*) FROM staging.{}").format(sql.Identifier(t))).fetchone()[0]
            for t in tables}


def _check_technical_cases(verdict, cases):
    """Sprawdzenie również w kierunku control_case → reject_log/staging.

    K11 już weryfikuje konkretną dostawę, plik, przebieg, klucz, kod i brak
    rekordu w staging. T-01/06/07 dotyczą dostawy, nie rekordów pełnej historii;
    ich odbiór odbywa się w odrębnych testach negatywnych.
    """
    technical = [c for c in cases if c["expected_code"] in ("T-02", "T-03", "T-04", "T-05")]
    fields = ("generator", "delivery_id", "source_system", "file_name", "expected_code", "wynik")
    bad = [{k: c[k] for k in fields} for c in technical if c["wynik"] != "OK"]
    verdict.expect("wszystkie techniczne przypadki kontrolne zgodne (K11)", not bad,
                   cases=len(technical), mismatched_count=len(bad), mismatched=bad[:20])


def _check_rejections(verdict, rows):
    """Rozróżnia zgodny kod, znaną wadę generatora i nieoczekiwane odrzucenie."""
    unexplained = [{"code": r[0], "file": r[1]} for r in rows if not r[2] and not r[3]]
    defect = [{"code": r[0], "file": r[1]} for r in rows if not r[2] and r[3]]
    verdict.expect("brak odrzuceń nieobjaśnionych przypadkami kontrolnymi", not unexplained,
                   rejects=len(rows), expected_t=sum(1 for r in rows if r[2]),
                   unexplained=unexplained[:20], unexplained_count=len(unexplained))
    if defect:
        verdict.add("znana wada GB-10: brak customer_ref w zamówieniu kontrolnym marketplace",
                    "WARN", count=len(defect), sample=defect[:10])


def _database_checks(conn, verdict, imported):
    """Kontrole stanu bazy po imporcie (rola gb_loader ma SELECT w staging)."""
    from psycopg import sql

    from etl.tests.sqlcheck import VERIFY_GB16, section

    accepted = dict(conn.execute(
        """SELECT c.table_name, sum(c.rows_accepted) FROM staging.load_count c
        JOIN staging.load_run r USING (run_id) WHERE r.status = 'succeeded' AND c.step = 'import'
        GROUP BY 1""").fetchall())
    mismatched = {}
    for table, expected in sorted(accepted.items()):
        stored = conn.execute(sql.SQL("SELECT count(*) FROM staging.{}").format(sql.Identifier(table))).fetchone()[0]
        if stored != expected:
            mismatched[table] = {"load_count": int(expected), "staging": stored}
    verdict.expect("przyjęte (load_count) = wiersze w PostgreSQL", not mismatched,
                   tables=len(accepted), mismatched=mismatched)
    rejected = conn.execute(
        "SELECT coalesce(sum(rows_rejected), 0) FROM staging.load_count WHERE step = 'import'").fetchone()[0]
    logged = conn.execute(
        "SELECT count(*) FROM staging.reject_log WHERE step = 'import' AND load_file_id IS NOT NULL").fetchone()[0]
    verdict.expect("odrzucone (load_count) = reject_log", rejected == logged,
                   load_count=int(rejected), reject_log=logged)
    # Tylko oczekiwany kod w tym samym pliku i dostawie jest zgodnym odrzuceniem.
    # Znana wada GB-10 jest wyłącznie wyjątkiem dla customer_ref w zamówieniu
    # kontrolnym marketplace; inne błędy nie dostają automatycznie WARN.
    rows = conn.execute(
        """SELECT l.reason_code, f.file_name,
            EXISTS (SELECT 1 FROM staging.control_case cc JOIN staging.load_file cf
                    ON cf.load_file_id = cc.load_file_id
                    WHERE cf.delivery_id = f.delivery_id AND cc.record_key = l.record_key
                    AND f.file_name = cc.source_system || '/' || cc.file_name
                    AND cc.expected_code = l.reason_code) AS expected,
            (f.file_name = 'marketplace/orders.csv' AND l.reason_code = 'T-03'
                AND l.reason_text LIKE 'wiersz %: Puste wymagane pole: customer_ref.'
                AND EXISTS (SELECT 1 FROM staging.control_case cc JOIN staging.load_file cf
                    ON cf.load_file_id = cc.load_file_id
                    WHERE cf.delivery_id = f.delivery_id AND cc.source_system = f.source_system
                    AND cc.expected_code ~ '^(B|RZ)-'
                    AND split_part(cc.record_key, '|', 1) = l.record_key)) AS known_defect
        FROM staging.reject_log l JOIN staging.load_file f USING (load_file_id)
        WHERE l.step = 'import'""").fetchall()
    _check_rejections(verdict, rows)
    cursor = conn.execute(section(VERIFY_GB16, "K11"))
    names = [c.name for c in cursor.description]
    _check_technical_cases(verdict, [dict(zip(names, row)) for row in cursor.fetchall()])
    stock = conn.execute(
        r"""SELECT count(*),
            count(*) FILTER (WHERE f.scope_code IS NULL
                OR f.file_name <> 'erp/stock_' || f.scope_code || '.csv'),
            count(DISTINCT f.scope_code)
        FROM staging.load_file f WHERE f.file_name LIKE 'erp/stock\_%'""").fetchone()
    rows_bad = conn.execute(
        """SELECT count(*) FROM staging.erp_stock s JOIN staging.load_file f USING (load_file_id)
        WHERE s.warehouse_code IS DISTINCT FROM f.scope_code
            OR s.snapshot_date IS DISTINCT FROM f.data_date::text""").fetchone()[0]
    if stock[0]:
        verdict.expect("metadane magazynowe (scope_code, warehouse_code, snapshot_date)",
                       stock[1] == 0 and rows_bad == 0, files=stock[0], warehouses=stock[2],
                       bad_files=stock[1], bad_rows=rows_bad)
    else:
        verdict.add("metadane magazynowe", "SKIPPED", reason="brak plików stanów w imporcie")
    runs = dict(conn.execute("SELECT status, count(*) FROM staging.load_run GROUP BY 1").fetchall())
    verdict.expect("brak przebiegów running/failed", set(runs) <= {"succeeded"}, runs=runs)
    failed = [d.get("day", "<nieustalona>") for d in imported if d["status"] not in ("succeeded", "skipped_manifest")]
    verdict.expect("wszystkie dostawy succeeded", not failed, failed=failed[:20])
    return {"warehouses": stock[2]}


def _scale(conn):
    orders = conn.execute(
        "SELECT (SELECT count(*) FROM staging.shop_orders) + (SELECT count(*) FROM staging.marketplace_orders)"
    ).fetchone()[0]
    events = conn.execute("SELECT count(*) FROM staging.web_events").fetchone()[0]
    stock = conn.execute("SELECT count(*) FROM staging.erp_stock").fetchone()[0]
    # Zakres historii: zamówienia (GB-10 dostarcza 24 miesiące w pierwszej dostawie) i dni dostaw.
    span = conn.execute(
        """SELECT min(d), max(d) FROM (
            SELECT min(ordered_at::timestamptz)::date AS d FROM staging.shop_orders
            UNION ALL SELECT max(ordered_at::timestamptz)::date FROM staging.shop_orders
            UNION ALL SELECT min(data_date) FROM staging.delivery
            UNION ALL SELECT max(data_date) FROM staging.delivery) AS x""").fetchone()
    months = None
    if span[0] and span[1]:
        months = (span[1].year - span[0].year) * 12 + span[1].month - span[0].month
    return {"orders": orders, "web_events": events, "stock_rows": stock,
            "history_from": str(span[0]) if span[0] else None,
            "history_to": str(span[1]) if span[1] else None, "history_months": months}


def _thresholds(verdict, scale, args, warehouses):
    for name, value, minimum in (("zamówienia", scale["orders"], args.min_orders),
                                 ("zdarzenia WWW", scale["web_events"], args.min_events),
                                 ("miesiące historii", scale["history_months"], args.min_months),
                                 ("magazyny", warehouses, args.min_warehouses)):
        if not minimum:
            continue
        if not value:
            # Brak danych źródła (np. generator nieobecny): nie PASS.
            verdict.add(f"skala: {name} ≥ {minimum}", "SKIPPED", value=value,
                        reason="brak danych tego źródła w imporcie")
        else:
            verdict.expect(f"skala: {name} ≥ {minimum}", value >= minimum, value=value)


def _repeat(conn, verdict, roots, start, end, out):
    before = _snapshot(conn)
    reports = []
    for index, root in enumerate(roots):
        report = out.with_name(f"{out.stem}_repeat_{index}.json")
        reports.append(_import(Path(root), start, end, report))
    after = _snapshot(conn)
    statuses = sorted({d["status"] for r in reports for d in r["_deliveries"]})
    verdict.expect("ponowny import: tylko skipped_manifest", statuses == ["skipped_manifest"],
                   statuses=statuses)
    changed = {t: (before[t], after[t]) for t in before if before[t] != after[t]}
    verdict.expect("ponowny import: liczności bez zmian (brak duplikacji)", not changed, changed=changed)
    return round(sum(r["elapsed_s"] for r in reports), 2)


def _connect():
    import psycopg
    return psycopg.connect(autocommit=True)


def deliveries(args):
    verdict = Verdict()
    results, imported, roots = [], [], []
    declared = 0
    manifest_counts_valid = True
    for index, root in enumerate(args.root):
        if not Path(root).is_dir():
            verdict.add(f"dostawy {root}", "SKIPPED", reason="katalog nie istnieje (generator niedostępny)")
            continue
        roots.append(root)
        report = args.out.with_name(f"{args.out.stem}_{index}_{Path(root).parent.name}.json")
        run = _import(Path(root), args.start, args.end, report)
        imported.extend(run.pop("_deliveries"))
        results.append(run)
        verdict.expect(f"import {root}: kod wyjścia 0", run["exit_code"] == 0,
                       exit_code=run["exit_code"])
        try:
            declared += _manifest_rows(root, date.fromisoformat(args.start), date.fromisoformat(args.end))
        except (OSError, ValueError, RecursionError) as exc:
            manifest_counts_valid = False
            verdict.add(f"odczyt liczności manifestów {root}", "FAIL", error_type=type(exc).__name__)
    files = [f for d in imported for f in d.get("files", []) if f["table"] != "control_case"]
    loaded = sum(f["manifest_rows"] for f in files if f["status"] == "loaded")
    skipped = sum(f["manifest_rows"] for f in files if f["status"] == "skipped_file")
    read = sum(r["summary"]["rows_read"] - r["summary"]["tables"].get("control_case", {}).get("rows_read", 0)
               for r in results)
    verdict.expect("liczności manifestów = odczytane + pominięte identyczne pliki",
                   manifest_counts_valid and declared == loaded + skipped and loaded == read,
                   manifests=declared if manifest_counts_valid else None,
                   read=read, skipped_identical=skipped)
    output = {"mode": "deliveries", "runs": results,
              "total_elapsed_s": round(sum(r["elapsed_s"] for r in results), 2),
              "total_rows_read": sum(r["summary"]["rows_read"] for r in results),
              "generate_s": dict(args.generate_s or [])}
    with _connect() as conn:
        meta = _database_checks(conn, verdict, imported)
        output["scale"] = _scale(conn)
        _thresholds(verdict, output["scale"], args, meta["warehouses"])
        if args.repeat:
            if not imported or any(r["exit_code"] != 0 for r in results):
                verdict.add("ponowny import", "SKIPPED", reason="brak poprawnego pierwszego importu")
                output["repeat_elapsed_s"] = None
            else:
                output["repeat_elapsed_s"] = _repeat(conn, verdict, roots, args.start, args.end, args.out)
    output["nfr07"] = NFR07
    output.update(verdict.result())
    return output


def synthetic(args):
    from etl.tests.fixture_gb16 import write_big_delivery
    verdict = Verdict()
    repeat = None
    with tempfile.TemporaryDirectory(prefix="gb16_perf_", dir=args.workdir) as temp:
        began = time.perf_counter()
        warehouses = tuple(f"W{i}" for i in range(1, args.warehouses + 1))
        directory, rows = write_big_delivery(Path(temp), args.day, args.tag, args.events,
                                             args.stock_rows, warehouses)
        generated = time.perf_counter() - began
        size = sum(p.stat().st_size for p in directory.rglob("*") if p.is_file())
        result = _import(directory.parent, args.day, args.day, args.out.with_name(args.out.stem + "_import.json"))
        imported = result.pop("_deliveries")
        tables = result["summary"]["tables"]
        expected = {"web_events": rows["web/events.jsonl"],
                    "erp_stock": sum(v for k, v in rows.items() if k.startswith("erp/stock_"))}
        got = {t: tables.get(t, {}).get("rows_read") for t in expected}
        verdict.expect("wygenerowane = odczytane", got == expected, generated=expected, read=got)
        rejected = {t: tables.get(t, {}).get("rows_rejected") for t in expected}
        verdict.expect("brak odrzuceń poprawnych danych", all(v == 0 for v in rejected.values()),
                       rejected=rejected)
        with _connect() as conn:
            stored = {t: v for t, v in _snapshot(conn).items() if t in expected}
            verdict.expect("wygenerowane = zapisane w PostgreSQL", stored == expected, stored=stored)
            meta = _database_checks(conn, verdict, imported)
            verdict.expect("liczba magazynów", meta["warehouses"] == len(warehouses),
                           expected=len(warehouses), stored=meta["warehouses"])
            if args.repeat:
                repeat = _repeat(conn, verdict, [directory.parent], args.day, args.day, args.out)
        result["root"] = "<katalog tymczasowy>"  # bez ścieżki konta użytkownika w raporcie
    output = {"mode": "synthetic", "rows": rows, "bytes": size, "generate_s": round(generated, 2),
              "run": result, "repeat_elapsed_s": repeat, "nfr07": NFR07}
    output.update(verdict.result())
    return output


def _seconds(text):
    name, _, value = text.partition("=")
    return name, float(value)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m etl.tests.performance")
    sub = parser.add_subparsers(dest="mode", required=True)
    full = sub.add_parser("deliveries")
    full.add_argument("--root", action="append", required=True)
    full.add_argument("--from", dest="start", required=True)
    full.add_argument("--to", dest="end", required=True)
    full.add_argument("--repeat", action="store_true", help="ponowny import i kontrola duplikacji")
    full.add_argument("--min-orders", type=int, default=0)
    full.add_argument("--min-events", type=int, default=0)
    full.add_argument("--min-months", type=int, default=0)
    full.add_argument("--min-warehouses", type=int, default=0)
    full.add_argument("--generate-s", type=_seconds, action="append",
                      help="czas generacji, np. GB-10=123.4 (raport)")
    full.add_argument("--out", type=Path, required=True)
    big = sub.add_parser("synthetic")
    big.add_argument("--events", type=int, default=1_000_000)
    big.add_argument("--stock-rows", type=int, default=600_000)
    big.add_argument("--warehouses", type=int, default=5)
    big.add_argument("--day", default="2026-12-15")
    big.add_argument("--tag", default="PERF")
    big.add_argument("--repeat", action="store_true")
    big.add_argument("--workdir", type=Path, default=None)
    big.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    result = deliveries(args) if args.mode == "deliveries" else synthetic(args)
    result["peak_rss_mb"] = peak_rss_mb()
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("runs", "run", "checks")},
                     ensure_ascii=False))
    for check in result["checks"]:
        print(f"  {check['status']:7} {check['check']}")
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
