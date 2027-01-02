"""Jednorazowy retest GB-10 na nowej, pustej bazie. Bez odczytu danych osobowych do raportu."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

from psycopg import sql

from etl import __version__
from etl.config.contracts import CONTRACTS
from etl.staging.importer import connect, import_delivery


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def check_scope(days):
    # Wyłącznie scenariusz odbiorowy GB-10 v1.3.0. Importer obsługuje również podzbiory.
    require([d.name for d in days] == ['2026-10-31', '2026-11-30', '2026-12-01'],
            "Brak dnia lub dodatkowy dzień poza zakresem retestu GB-10.")
    for day in days:
        # GB-16 rejestruje też kontrakty GB-11/GB-12; scenariusz obejmuje wyłącznie pliki GB-10.
        expected = {p for p, spec in CONTRACTS.items() if 'GB-10' in spec.generators
                    and (day == days[0] or not p.endswith('/control_cases.csv'))}
        files = json.loads((day / 'manifest.json').read_text(encoding='utf-8'))['files']
        declared = {f['path'] for f in files}
        require(declared == expected and len(files) == len(expected),
                f"{day.name}: niezgodny zakres, brakuje {sorted(expected - declared)}")


def verify_cases(conn, first):
    cases = conn.execute("""SELECT source_system,file_name,record_key,expected_code
                            FROM staging.control_case ORDER BY 1,2,3,4""").fetchall()
    controls = []
    for path in sorted(first.glob('*/control_cases.csv')):
        with path.open(encoding='utf-8', newline='') as source:
            controls.extend((r['source_system'], r['file'], r['record_key'], r['expected_code'])
                            for r in csv.DictReader(source))
    require(Counter(controls) == Counter(cases), "Rozbieżność plików kontrolnych ze staging.control_case")
    expected = Counter()
    seen = 0
    missing = []
    for src, file, key, code in cases:
        spec = CONTRACTS[f"{src}/{file}"]
        if code.startswith('T-'):
            # GB-10 v1.3: każdy przypadek konfliktu T-04 to dwa sprzeczne rekordy.
            expected[src, spec.table, key, code] += 2 if code == 'T-04' else 1
            continue
        key_sql = sql.SQL(" || '|' || ").join(map(sql.Identifier, spec.keys))
        count = conn.execute(sql.SQL("SELECT count(*) FROM staging.{} WHERE {}=%s").format(
            sql.Identifier(spec.table), key_sql), (key,)).fetchone()[0]
        if count < (2 if code == 'RZ-08' else 1):
            missing.append([src, file, key, code])
        else:
            seen += 1
    # B-02 i RZ-01 są deklarowane na statusie/pozycji, a potrzebują też zamówienia.
    orders = dict(conn.execute("""SELECT o.order_number,count(*) FROM staging.marketplace_orders o
        JOIN staging.marketplace_customers c USING(customer_ref)
        WHERE o.order_number LIKE 'ERR-MP-%' GROUP BY o.order_number"""))
    parents = {f'ERR-MP-{case}-001': 2 if case == 'RZ08' else 1
               for case in ('RZ08','RZ07','B07','B02','RZ01','RZ10')}
    actual = conn.execute("""SELECT source_system,table_name,record_key,reason_code
        FROM staging.reject_log WHERE step='import' ORDER BY 1,2,3,4""").fetchall()
    return dict(control_cases=len(cases), technical_keys=len(expected), reject_rows=len(actual),
                technical_missing=sorted((expected - Counter(actual)).elements()),
                unexpected_rejections=sorted((Counter(actual) - expected).elements()),
                business_available=seen, business_missing=missing, marketplace_orders=orders,
                parents_ok=all(orders.get(k) == v for k,v in parents.items()))


def run(root, out):
    days = sorted(d for d in root.iterdir() if d.is_dir())
    require(len(days) > 0 and not out.exists(), "Podaj dostawy oraz nową nazwę raportu.")
    check_scope(days)
    details = []
    with connect() as conn:
        db, runs = conn.execute("SELECT current_database(),count(*) FROM staging.load_run").fetchone()
        require(db.startswith('gadgetbox_gb14_') and runs == 0, "Potrzebna nowa pusta baza GB-14.")
        for day in days:
            manifest = json.loads((day / 'manifest.json').read_text(encoding='utf-8'))
            start = perf_counter()
            result = import_delivery(conn, day)
            elapsed = round(perf_counter()-start, 3)
            require(result['status']=='succeeded', str(result.get('error')))
            files = {f['path']: f['rows'] for f in manifest['files']}
            totals = Counter()
            saved = conn.execute("""SELECT o.file_name,o.manifest_rows,o.skipped,o.table_name,
                c.rows_read,c.rows_accepted,c.rows_rejected,c.files_skipped,c.rows_skipped
                FROM staging.load_file_occurrence o JOIN staging.load_count c USING(run_id,table_name)
                WHERE c.step='import' AND o.delivery_id=%s ORDER BY 1""",(result['delivery_id'],)).fetchall()
            require({r[0]:r[1] for r in saved} == files, "Brak wystąpienia z manifestu")
            for name,n,skip,table,read,ok,bad,ns,rs in saved:
                # GB-10: jedno wystąpienie na tabelę danego źródła i dnia.
                require(n==read+rs and read==ok+bad and ns==int(skip) and rs==n*int(skip), name)
                totals.update(manifest=n,read=read,accepted=ok,rejected=bad,skipped=rs,files_skipped=ns)
                if table.endswith(('_orders','_order_lines')):
                    totals[table]=n
            replay = import_delivery(conn, day)
            require(replay['status'] == 'skipped_manifest' and
                    replay['original_run_ids'] == result['run_ids'] and
                    replay['original_skips'] == result['original_skips'] and
                    replay['completeness_requires_review'] == bool(totals['files_skipped']),
                    "Powtórzenie nie odtworzyło przebiegów i pominięć")
            details.append(dict(day=day.name, seconds=elapsed, files=len(files), totals=totals,
                          replay=replay['status'],
                          run_ids=result['run_ids'], manifest_hash=result['manifest_hash'],
                          completeness_requires_review=result['completeness_requires_review']))
            print(day.name, elapsed, totals, flush=True)
        checks = verify_cases(conn, days[0])
        passed = (checks['technical_keys'] == 15 and checks['business_available'] == 26
                  and checks['parents_ok'] and not any(checks[k] for k in
                  ['technical_missing','unexpected_rejections','business_missing']))
        report = dict(result='PASS' if passed else 'FAIL', etl=__version__, db=db,
                      postgres=conn.info.server_version, deliveries=details, cases=checks,
                      import_seconds=round(sum(d['seconds'] for d in details),3))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n', encoding='utf-8')
    print(report['result'], out)
    return passed


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(0 if run(args.root,args.out) else 1)
