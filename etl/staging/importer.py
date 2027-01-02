"""Atomowy import manifestu do istniejącego staging. GB-14 (CSV), GB-16 (CSV i JSONL).

Jeden manifest = jedna transakcja danych. Dla każdego źródła manifestu powstaje
load_run zatwierdzany przed transakcją danych (etl-architecture.md, 4).
"""
import time
from collections import defaultdict
from datetime import datetime, timezone

from etl import __version__
from etl.config.contracts import GENERATORS, all_contracts
from etl.extract.delivery import DeliveryError, inspect_delivery, load_bytes, recheck_manifest, records, source_hints
from etl.validation.technical import validate_records

# Jeden klucz dla wspólnego potoku. Każdy zapis load_run (import, przyszła
# transformacja) musi trzymać tę blokadę, dopóki ma przebieg running. Dzięki temu
# przebieg running zastany po jej uzyskaniu jest osierocony (zerwane połączenie,
# zabity proces) i można go bezpiecznie zamknąć jako failed.
LOCK = 147140016
# Wartość load_run.importer (migracja 012). GB-16 rozszerza importer GB-14, więc jest
# jednym właścicielem: wznawiamy wyłącznie własne przebiegi, obce zostają bez zmian.
IMPORTER = "GB-14"

# Źródła, które generator może dostarczyć według GB-09 (raport "niedostarczone").
GENERATOR_SOURCES = {g: sorted({s.source for s in all_contracts().values()
                                if g in s.generators and s.table != "control_case"})
                     for g in GENERATORS}


def connect():
    import psycopg
    conn = psycopg.connect(autocommit=True)
    role, _database = conn.execute("SELECT current_user, current_database()").fetchone()
    if role != "gb_loader":
        conn.close()
        raise RuntimeError("Import wymaga PGOPTIONS=-c role=gb_loader.")
    return conn


def _runs(conn, sources):
    with conn.transaction():
        return {source: conn.execute(
            # importer (migracja 012): właściciel przebiegu, wspólny dla GB-14 i GB-16.
            "INSERT INTO staging.load_run (source_system, importer) VALUES (%s, %s) RETURNING run_id",
            (source, IMPORTER)).fetchone()[0] for source in sorted(sources)}


def _finish(conn, runs, status):
    for run in runs.values():
        conn.execute(
            "UPDATE staging.load_run SET status=%s, finished_at=clock_timestamp() WHERE run_id=%s",
            (status, run),
        )


def recover_orphans(conn):
    """Zamyka własne przebiegi running bez żywego właściciela. Wymaga trzymanej blokady LOCK.

    Tylko importer=IMPORTER (GB-14 QA): przebiegi innych procesów zostają bez zmian.
    """
    with conn.transaction():
        rows = conn.execute(
            """UPDATE staging.load_run SET status='failed', finished_at=clock_timestamp()
            WHERE status='running' AND importer=%s
            RETURNING run_id, source_system, started_at""", (IMPORTER,)).fetchall()
    return sorted(({"run_id": r[0], "source": r[1], "started_at": r[2].isoformat()} for r in rows),
                  key=lambda r: r["run_id"])


def _reject(conn, run, file_id, source, table, key, code, reason):
    conn.execute(
        """INSERT INTO staging.reject_log
        (run_id, load_file_id, step, source_system, table_name, record_key, kind, reason_code, reason_text)
        VALUES (%s,%s,'import',%s,%s,%s,'odrzucenie',%s,%s)""",
        (run, file_id, source, table, key, code, reason),
    )


def _copy(conn, spec, file_id, run, accepted, fault=None):
    from psycopg import sql
    columns = ("load_file_id", "row_no", "run_id") + spec.target_columns
    statement = sql.SQL("COPY staging.{} ({}) FROM STDIN").format(
        sql.Identifier(spec.table), sql.SQL(", ").join(map(sql.Identifier, columns)))
    written = 0
    with conn.cursor().copy(statement) as copy:
        for number, values in accepted:
            copy.write_row((file_id, number, run, *values))
            written += 1
            if fault is not None and written == 1:
                fault("copy")
    return written


def _copy_rejects(conn, run, file_id, spec, rejected):
    # Numer wiersza w opisie: reject_log nie ma kolumny row_no (DDL 002).
    columns = ("run_id", "load_file_id", "step", "source_system", "table_name",
               "record_key", "kind", "reason_code", "reason_text")
    with conn.cursor().copy(
            "COPY staging.reject_log ({}) FROM STDIN".format(", ".join(columns))) as copy:
        for item in rejected:
            copy.write_row((run, file_id, "import", spec.source, spec.table, item.key,
                            "odrzucenie", item.code, f"wiersz {item.row_no}: {item.reason}"[:500]))


def _counts(conn, counts):
    for (run, table), figures in sorted(counts.items()):
        if figures[0] != figures[1] + figures[2]:
            raise RuntimeError("Niezgodne liczności przed zatwierdzeniem.")
        # figures: rows_read, rows_accepted, rows_rejected, files_skipped, rows_skipped (012).
        conn.execute(
            """INSERT INTO staging.load_count
            (run_id, step, table_name, rows_read, rows_accepted, rows_rejected, files_skipped, rows_skipped)
            VALUES (%s,'import',%s,%s,%s,%s,%s,%s)""",
            (run, table, *figures),
        )


def _occurrences(conn, delivery_id, delivery, report):
    """Stan kompletności z trwałego rejestru wystąpień (GB-14, migracja 012).

    Ten sam wynik przy imporcie i przy ponowieniu manifestu (skipped_manifest).
    """
    records = conn.execute(
        """SELECT o.file_name, o.manifest_rows, o.skipped, o.run_id, o.load_file_id,
                  f.file_hash, f.file_name, f.data_date, f.run_id, r.source_system
        FROM staging.load_file_occurrence o
        JOIN staging.load_file f USING(load_file_id)
        JOIN staging.load_run r ON r.run_id=o.run_id
        WHERE o.delivery_id=%s ORDER BY o.file_name COLLATE "C" """, (delivery_id,)).fetchall()
    # Nie rekonstruujemy dat ani liczności dawnych pominięć sprzed migracji 012.
    if not records:
        report.update(completeness_requires_review=True, occurrence_state="legacy_unknown")
        return
    declared = sorted(((i.relative, i.count, i.digest) for i in delivery.files),
                      key=lambda x: x[0].encode("utf-8"))
    if [(r[0], r[1], r[5]) for r in records] != declared:
        raise RuntimeError("Rejestr wystąpień nie odpowiada manifestowi.")
    report.update(completeness_requires_review=any(r[2] for r in records),
                  occurrence_state="recorded",
                  original_run_ids={r[9]: r[3] for r in records},
                  original_skips=[dict(file=r[0], manifest_rows=r[1], run_id=r[3],
                                       previous_file_id=r[4], previous_file=r[6],
                                       previous_day=str(r[7]), previous_run_id=r[8])
                                  for r in records if r[2]])


def _file_entry(item, status, **extra):
    return {"file": item.relative, "status": status, "manifest_rows": item.count,
            "table": item.spec.table, "source": item.spec.source, "scope_code": item.scope,
            **extra}


def _settle_files(report, declared, error, stage):
    """Status każdego zadeklarowanego pliku po wycofaniu transakcji dostawy.

    loaded -> rolled_back (wiersze wycofane, nic nie zostało w staging),
    processing -> failed (plik, na którym wystąpił błąd),
    skipped_file bez zmian (pominięty plik niczego nie zapisał),
    plik bez wpisu -> not_processed (dostawa przerwana przed jego przetworzeniem).
    """
    files = []
    for item in report.get("files", []):
        entry = {k: v for k, v in item.items()
                 if k not in ("rows_read", "rows_accepted", "rows_rejected", "reject_codes",
                              "load_file_id")}  # identyfikator wycofany razem z transakcją
        if item["status"] == "loaded":
            entry.update(status="rolled_back", rows_rolled_back=item.get("rows_accepted", 0),
                         rejects_rolled_back=item.get("rows_rejected", 0))
        elif item["status"] == "processing":
            entry.update(status="failed", stage=item.get("stage", stage))
        files.append(entry)
    seen = {f["file"] for f in files}
    failed_key = getattr(error, "key", None)
    for item in declared:
        if item.relative in seen:
            continue
        if failed_key == item.relative and not any(f["status"] == "failed" for f in files):
            files.append(_file_entry(item, "failed", stage=stage))
        else:
            files.append(_file_entry(item, "not_processed", stage=stage))
    return files


def _failed(conn, runs, error, report, declared=(), stage="transaction"):
    # Dopiero po rollback: nie przypisujemy odrzuceń do nieistniejącego load_file.
    try:
        with conn.transaction():
            if isinstance(error, DeliveryError) and error.code and runs:
                source = error.source if error.source in runs else sorted(runs)[0]
                _reject(conn, runs[source], None, source, error.table,
                        error.key, error.code, str(error))
            _finish(conn, runs, "failed")
        report["diagnostics_saved"] = True
    except Exception as exc:  # noqa: BLE001 - utrata połączenia: zostaje running
        # Przebieg pozostaje running; zamknie go recover_orphans() przy kolejnym imporcie.
        report["diagnostics_saved"] = False
        report["diagnostics_error"] = {"type": type(exc).__name__,
                                       "sqlstate": getattr(exc, "sqlstate", None)}
    files = _settle_files(report, declared, error, stage)
    states = defaultdict(int)
    for item in files:
        states[item["status"]] += 1
    # counts=[]: nic z tej dostawy nie zostało zatwierdzone w staging.
    report.update(status="failed", run_ids=runs, files=files, counts=[],
                  file_statuses=dict(sorted(states.items())), committed_rows=0)
    if isinstance(error, DeliveryError):
        report["error"] = {"code": error.code, "message": str(error), "file": error.key,
                           "source": error.source}
    else:
        # Nie wypisujemy treści wyjątków DB ani danych wejściowych.
        report["error"] = {"type": type(error).__name__,
                           "sqlstate": getattr(error, "sqlstate", None),
                           "message": "Wycofano transakcję dostawy."}
    return report


def _existing(conn, item):
    return conn.execute(
        """SELECT f.load_file_id, f.file_name, f.data_date, f.run_id, r.status, f.scope_code, f.row_count
        FROM staging.load_file f JOIN staging.load_run r ON r.run_id=f.run_id
        WHERE f.source_system=%s AND f.file_hash=%s""",
        (item.spec.source, item.digest)).fetchone()


def _load_file(conn, delivery, delivery_id, run, item, raw, info, fault=None):
    """Walidacja (przejście 1) i zapis przyjętych rekordów (przejście 2) z tych samych bajtów."""
    from psycopg import sql
    spec = item.spec
    started = time.perf_counter()
    info["stage"] = "validate"
    result = validate_records(spec, records(item, raw), scope=item.scope, day=delivery.day)
    validated = time.perf_counter()
    info["stage"] = "load_file"
    file_id = conn.execute(
        """INSERT INTO staging.load_file
        (run_id,delivery_id,source_system,file_name,file_hash,scope_code,data_date,row_count)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING load_file_id""",
        (run, delivery_id, spec.source, item.relative, item.digest, item.scope,
         delivery.day, item.count)).fetchone()[0]
    info["stage"] = "before_copy"
    if fault is not None:
        fault("before_copy")
    info["stage"] = "copy"
    rejected_rows = result.rejected_rows
    written = _copy(conn, spec, file_id, run,
                    ((r.row_no, spec.target_row(r.values)) for r in records(item, raw)
                     if r.row_no not in rejected_rows), fault)
    if result.rejected:
        _copy_rejects(conn, run, file_id, spec, result.rejected)
    info["stage"] = "verify"
    figures = (result.count, result.accepted_count, len(result.rejected))
    # Potwierdzenie zapisu zapytaniem do bazy, nie tylko licznikiem klienta.
    actual = conn.execute(
        sql.SQL("SELECT count(*) FROM staging.{} WHERE load_file_id=%s").format(
            sql.Identifier(spec.table)), (file_id,)).fetchone()[0]
    logged = conn.execute(
        "SELECT count(*) FROM staging.reject_log WHERE run_id=%s AND load_file_id=%s",
        (run, file_id)).fetchone()[0]
    if (actual, logged) != figures[1:] or written != figures[1] or figures[0] != item.count:
        raise RuntimeError("Niezgodny zapis staging lub reject_log.")
    codes = defaultdict(int)
    for reject in result.rejected:
        codes[reject.code] += 1
    info.pop("stage", None)
    info.update(status="loaded", load_file_id=file_id, rows_read=figures[0],
                rows_accepted=figures[1], rows_rejected=figures[2], reject_codes=dict(codes),
                validate_s=round(validated - started, 4),
                write_s=round(time.perf_counter() - validated, 4))
    return figures


def _audit(conn, report, runs, delivery_id):
    """Trwały ślad każdego wystąpienia pliku i każdego przebiegu dostawy.

    UNIQUE (source_system, file_hash) w load_file pozostaje: pominięty identyczny plik
    nie dostaje własnego wiersza load_file. Od migracji 012 (GB-14) jego wystąpienie
    (dostawa, plik, przebieg, load_file_id oryginału) zapisuje load_file_occurrence,
    więc audyt opiera się na bazie, a nie tylko na raporcie JSON. Wywoływane w
    transakcji dostawy, po zapisaniu wystąpień.
    """
    recorded = {r[0]: r[1] for r in conn.execute(
        "SELECT file_name, run_id FROM staging.load_file_occurrence WHERE delivery_id=%s",
        (delivery_id,))}
    skipped = [{"file": f["file"], "scope_code": f["scope_code"], "table": f["table"],
                "previous_file_id": f["previous_file_id"], "previous_file": f["previous_file"],
                "previous_day": f["previous_day"], "previous_scope_code": f["previous_scope_code"],
                "different_occurrence": f["different_occurrence"]}
               for f in report["files"] if f["status"] == "skipped_file"]
    missing = sorted(f["file"] for f in report["files"] if f["file"] not in recorded)
    without = sorted(run for run in runs.values() if run not in set(recorded.values()))
    report["audit"] = {"skipped_occurrences": skipped,
                       "occurrences_recorded": len(recorded),
                       "occurrences_without_record": missing,
                       "runs_without_delivery_link": without,
                       "durable_audit_complete": not missing and not without}
    if missing or without:
        raise RuntimeError("Wystąpienie pliku lub przebieg bez trwałego zapisu.")


def import_delivery(conn, directory, *, _fail_after_files=None, _after_file=None, _fault=None):
    """Import jednej dostawy.

    Parametry z podkreśleniem służą wyłącznie testom awarii: _fail_after_files i
    _after_file (wyjątek albo zerwanie połączenia po zapisie części plików) oraz
    _fault(stage, index, conn) wywoływane na etapach "transaction" (przed pierwszym
    plikiem), "before_copy", "copy" (po pierwszym wierszu COPY) i "after_file".

    Wymaga osobnego połączenia autocommit poza transakcją (GB-14 QA): blokada sesyjna
    i zatwierdzone przed danymi load_run nie mogą zależeć od transakcji wywołującego.
    """
    clock = time.perf_counter()
    report = {"day": directory.name, "etl_version": __version__,
              "started_at": datetime.now(timezone.utc).isoformat(),
              "files": [], "counts": []}
    runs = {}
    if not conn.autocommit or conn.info.transaction_status != 0:
        raise RuntimeError("Wymagane osobne połączenie autocommit poza transakcją.")
    conn.execute("SELECT pg_advisory_lock(%s)", (LOCK,))
    try:
        orphans = recover_orphans(conn)
        report["recovered_run_ids"] = [o["run_id"] for o in orphans]
        if orphans:
            report["recovered_orphan_runs"] = orphans
        try:
            preflight = time.perf_counter()
            delivery = inspect_delivery(directory)
            report["preflight_s"] = round(time.perf_counter() - preflight, 4)
        except DeliveryError as exc:
            runs = _runs(conn, set(source_hints(directory)) | ({exc.source} if exc.source != "manifest" else set()))
            return _failed(conn, runs, exc, report, exc.declared, "preflight")
        report.update(manifest_hash=delivery.digest, generator=delivery.generator,
                      generator_version=delivery.version, seed=delivery.seed,
                      sources=delivery.sources,
                      sources_not_delivered=sorted(
                          set(GENERATOR_SOURCES[delivery.generator]) - set(delivery.sources)))
        previous = conn.execute(
            """SELECT d.delivery_id, r.run_id, r.status
            FROM staging.delivery d JOIN staging.load_run r ON r.run_id=d.run_id
            WHERE d.manifest_hash=%s""", (delivery.digest,)).fetchone()
        if previous:
            if previous[2] != "succeeded":
                raise RuntimeError("Manifest istnieje, lecz jego przebieg nie jest succeeded.")
            report.update(status="skipped_manifest", delivery_id=previous[0],
                          previous_run_id=previous[1], run_ids={})
            _occurrences(conn, previous[0], delivery, report)
            return report
        runs = _runs(conn, set(delivery.sources))
        counts = defaultdict(lambda: [0, 0, 0, 0, 0])
        try:
            with conn.transaction():
                recheck_manifest(delivery)
                delivery_run = runs[sorted(runs)[0]]
                delivery_id = conn.execute(
                    """INSERT INTO staging.delivery
                    (run_id, generator, generator_version, seed, data_date, manifest_hash, is_synthetic)
                    VALUES (%s,%s,%s,%s,%s,%s,true) RETURNING delivery_id""",
                    (delivery_run, delivery.generator, delivery.version,
                     delivery.seed, delivery.day, delivery.digest)).fetchone()[0]
                if _fault is not None:
                    _fault("transaction", 0, conn)
                for index, item in enumerate(delivery.files, 1):
                    spec = item.spec
                    run = runs[spec.source]
                    total = counts[(run, spec.table)]
                    info = {"file": item.relative, "hash": item.digest, "scope_code": item.scope,
                            "manifest_rows": item.count, "run_id": run, "table": spec.table,
                            "source": spec.source, "status": "processing", "stage": "recheck"}
                    report["files"].append(info)
                    # Ponowna kontrola SHA-256 w transakcji, także dla pomijanego pliku. Te same
                    # bajty co w preflight mają tę samą liczność i nagłówek (sprawdzone przed zapisem).
                    raw = load_bytes(item)
                    existing = _existing(conn, item)
                    if existing:
                        if existing[4] != "succeeded" and existing[3] != run:
                            raise RuntimeError("Plik z niezatwierdzonego przebiegu.")
                        if existing[6] != item.count:
                            raise RuntimeError("Liczność poprzedniego pliku nie odpowiada manifestowi.")
                        file_id = existing[0]
                        total[3] += 1
                        total[4] += item.count
                        info.pop("stage")
                        info.update(status="skipped_file", rows_skipped=item.count,
                                    previous_file_id=existing[0],
                                    previous_file=existing[1], previous_day=str(existing[2]),
                                    previous_run_id=existing[3], previous_scope_code=existing[5],
                                    different_occurrence=(
                                        existing[1] != item.relative or existing[2] != delivery.day
                                        or existing[5] != item.scope))
                    else:
                        fault = None
                        if _fault is not None:
                            def fault(stage, _index=index):
                                _fault(stage, _index, conn)
                        figures = _load_file(conn, delivery, delivery_id, run, item, raw, info, fault)
                        file_id = info["load_file_id"]
                        for j, value in enumerate(figures):
                            total[j] += value
                    # Trwałe wystąpienie każdego pliku manifestu, także pominiętej kopii (012).
                    conn.execute(
                        """INSERT INTO staging.load_file_occurrence
                        (delivery_id,file_name,run_id,table_name,load_file_id,manifest_rows,skipped)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                        (delivery_id, item.relative, run, spec.table, file_id, item.count, bool(existing)))
                    if _after_file is not None:
                        _after_file(index, conn)
                    if _fault is not None:
                        _fault("after_file", index, conn)
                    if _fail_after_files == index:
                        raise RuntimeError("Kontrolowana awaria testowa.")
                recheck_manifest(delivery)
                _counts(conn, counts)
                _occurrences(conn, delivery_id, delivery, report)
                if report["occurrence_state"] != "recorded":
                    raise RuntimeError("Brak wystąpień dostawy.")
                _audit(conn, report, runs, delivery_id)
                _finish(conn, runs, "succeeded")
            report.update(status="succeeded", delivery_id=delivery_id, run_ids=runs,
                          counts=[{"run_id": run, "table": table,
                                   "rows_read": figures[0], "rows_accepted": figures[1],
                                   "rows_rejected": figures[2], "files_skipped": figures[3],
                                   "rows_skipped": figures[4], "rows_observed": figures[0] + figures[4]}
                                  for (run, table), figures in sorted(counts.items())])
            return report
        except Exception as exc:  # noqa: BLE001 - każdy błąd wycofuje całą dostawę
            for field in ("completeness_requires_review", "occurrence_state", "original_skips",
                          "original_run_ids", "audit"):
                report.pop(field, None)
            return _failed(conn, runs, exc, report, delivery.files)
    finally:
        try:
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))
        except Exception:  # noqa: BLE001 - zerwane połączenie zwalnia blokadę samo
            report["lock_released_by_disconnect"] = True
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        report["elapsed_s"] = round(time.perf_counter() - clock, 4)
