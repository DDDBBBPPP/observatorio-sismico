"""Import verified USGS slices into a separate analytics schema, from the consumer image."""

import argparse
import json
import sys
from pathlib import Path

from usgs_history import YEARS, check, read_archive, read_plan, storage, utc

sys.path.insert(0, "/app/src")
from geography import CountryCatalog  # noqa: E402
from persistence import connect  # noqa: E402

SCHEMA_SQL = Path(__file__).resolve().parents[1] / "analytics" / "history.sql"


def archived_meta(metadata):
    return tuple(metadata[k] for k in ("record_count", "sha256", "gzip_sha256", "archive_format"))


def checkpoint(cursor, window):
    cursor.execute("""
        SELECT record_count, sha256, gzip_sha256, source_format
        FROM analytics_history.checkpoint WHERE interval_start=%s
    """, (window.start,))
    return cursor.fetchone()


def check_keys(cursor, window, expected):
    cursor.execute("SELECT event_id, updated FROM analytics_history.interval_version WHERE interval_start=%s",
                   (window.start,))
    actual = set(cursor)
    check(actual == expected, f"Pares distintos del original en {window.key}")


def read_plans(cursor, plans, *, register):
    if register:
        cursor.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
    for year, windows in plans.items():
        if register:
            cursor.executemany("""
                INSERT INTO analytics_history.interval_plan (interval_start, interval_end, year)
                VALUES (%s,%s,%s) ON CONFLICT (interval_start) DO NOTHING
            """, [(w.start, w.end, year) for w in windows])
        cursor.execute("""
            SELECT interval_start, interval_end FROM analytics_history.interval_plan
            WHERE year=%s ORDER BY interval_start
        """, (year,))
        check(cursor.fetchall() == [(w.start, w.end) for w in windows], f"Plan SQL incompatible para {year}")


def rows(features, catalog):
    for event in features:
        props = event["properties"]
        lon, lat, *depth = event["geometry"]["coordinates"]
        country = catalog.assign(lon, lat)
        yield (event["id"], props["updated"], props["time"], props["mag"], depth[0] if depth else None,
               lon, lat, country["country_id"], country["country_name"])


def persist_interval(cursor, window, metadata, features, keys, catalog):
    cursor.execute("CREATE TEMP TABLE history_stage (LIKE analytics_history.event_version) ON COMMIT DROP")
    with cursor.copy("COPY history_stage FROM STDIN") as copy:
        for row in rows(features, catalog):
            copy.write_row(row)
    cursor.execute("""
        INSERT INTO analytics_history.event_version
        SELECT * FROM history_stage ON CONFLICT (event_id, updated) DO NOTHING
    """)
    inserted = cursor.rowcount
    cursor.execute("""
        SELECT s.event_id, s.updated
        FROM history_stage s JOIN analytics_history.event_version v USING (event_id, updated)
        WHERE ROW(s.event_time,s.mag,s.depth_km,s.longitude,s.latitude,s.country_id,s.country_name)
          IS DISTINCT FROM ROW(v.event_time,v.mag,v.depth_km,v.longitude,v.latitude,v.country_id,v.country_name)
        LIMIT 1
    """)
    conflict = cursor.fetchone()
    check(conflict is None, f"El mismo ID y versión tiene dos contenidos analíticos: {conflict}")
    cursor.execute("""
        INSERT INTO analytics_history.checkpoint
          (interval_start, record_count, source_url, source_format, source_received_at, sha256, gzip_sha256)
        VALUES (%s,%s,%s,%s,%s,%s,%s)
    """, (window.start, metadata["record_count"], metadata["url"], metadata["archive_format"],
          metadata["received_at"], metadata["sha256"], metadata["gzip_sha256"]))
    cursor.execute("""
        INSERT INTO analytics_history.interval_version (interval_start,event_id,updated)
        SELECT %s,event_id,updated FROM history_stage
    """, (window.start,))
    check_keys(cursor, window, keys)
    return inserted


def load(connection, root, plans, max_intervals):
    connection.autocommit = True
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(hashtextextended('observatorio analytics history',0))")
        check(cursor.fetchone()[0], "Hay otra carga analítica en marcha")
        with connection.transaction():
            read_plans(cursor, plans, register=True)
        catalog = None
        loaded = 0
        for year, windows in plans.items():
            for window in windows:
                if max_intervals is not None and loaded >= max_intervals:
                    return
                if not storage(root, year, window).exists():
                    continue
                source, features, keys = read_archive(root, year, window)
                previous = checkpoint(cursor, window)
                if previous is not None:
                    check(previous == archived_meta(source), f"Checkpoint distinto en {window.key}")
                    check_keys(cursor, window, keys)
                    continue
                if catalog is None:
                    catalog = CountryCatalog()
                with connection.transaction():
                    inserted = persist_interval(cursor, window, source, features, keys, catalog)
                print(json.dumps({"year": year, "from": utc(window.start), "until": utc(window.end),
                                  "records": len(keys), "new_versions": inserted,
                                  "duplicates": len(keys) - inserted}), flush=True)
                loaded += 1


def verify(connection, root, plans):
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        read_plans(cursor, plans, register=False)
        all_pairs = set()
        for year, windows in plans.items():
            year_pairs = set()
            source_records = 0
            for window in windows:
                source, _, keys = read_archive(root, year, window)
                check(checkpoint(cursor, window) == archived_meta(source), f"Checkpoint pendiente o distinto en {window.key}")
                check_keys(cursor, window, keys)
                year_pairs.update(keys)
                source_records += len(keys)
            all_pairs.update(year_pairs)
            calendar_start, calendar_end = windows[0].start, windows[-1].end
            cursor.execute("""
                SELECT count(*) FROM analytics_history.event_current
                WHERE event_time >= %s AND event_time < %s
            """, (calendar_start, calendar_end))
            current = cursor.fetchone()[0]
            print(json.dumps({"year": year, "verified_intervals": len(windows), "source_records": source_records,
                              "distinct_pairs": len(year_pairs), "distinct_ids": len({i for i, _ in year_pairs}),
                              "current_in_window": current}), flush=True)
        cursor.execute("""
            SELECT count(*) FROM analytics_history.event_version v
            WHERE NOT EXISTS (SELECT FROM analytics_history.interval_version i WHERE i.event_id=v.event_id AND i.updated=v.updated)
        """)
        check(cursor.fetchone()[0] == 0, "Hay versiones sin un intervalo de origen")
        print(json.dumps({"verified_distinct_pairs": len(all_pairs), "verified_distinct_ids": len({i for i, _ in all_pairs})}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("load", "verify"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--years", nargs="+", type=int, choices=YEARS, default=list(YEARS))
    parser.add_argument("--max-intervals", type=int)
    args = parser.parse_args()
    if args.max_intervals is not None and (args.max_intervals < 1 or args.action != "load"):
        parser.error("--max-intervals requiere load y un entero positivo")
    plans = {year: read_plan(args.directory, year) for year in sorted(set(args.years))}
    with connect() as connection:
        if args.action == "load":
            load(connection, args.directory, plans, args.max_intervals)
        else:
            verify(connection, args.directory, plans)


if __name__ == "__main__":
    main()
