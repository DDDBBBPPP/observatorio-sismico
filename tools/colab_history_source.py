"""Reconcile archived USGS features and add a 1:1 JSONB source to history.

Run inside the consumer image with the repository's tools mounted read-only.
The operator must first make and restore-test a separate database backup.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

import psycopg

from usgs_history import YEARS, check, read_archive, read_plan


CATALOG_SHA256 = "6866c877d39cba9c357620878839b336d569f8c662d3cfab4cb1dbe2d39c977f"


def connect() -> psycopg.Connection:
    return psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=int(os.environ["POSTGRES_PORT"]),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )


def catalog_rows(path: Path) -> list[tuple[str, str, str | None, str]]:
    raw = path.read_bytes()
    # Git on Windows can turn the final LF into CRLF without changing the catalog.
    if raw.endswith(b"\r\n"):
        raw = raw[:-2] + b"\n"
    check(hashlib.sha256(raw).hexdigest() == CATALOG_SHA256, "Catálogo Natural Earth distinto del usado en EC2")
    features = json.loads(raw)["features"]
    rows = [(item["properties"]["ADM0_A3"], item["properties"]["NAME"],
             item["properties"].get("NAME_ES"), CATALOG_SHA256) for item in features]
    check(len(rows) == 177 == len({row[0] for row in rows}), "Claves de países duplicadas o catálogo incompleto")
    return rows


def source_windows(root: Path):
    return [(year, window) for year in YEARS for window in read_plan(root, year)]


def preflight(connection: psycopg.Connection, root: Path, countries):
    """Verify every archive, checkpoint and normalized DB version before writes."""
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cursor.execute("""
            SELECT event_id, updated, event_time, mag, depth_km,
                   longitude, latitude, country_id, country_name
            FROM analytics_history.event_version
        """)
        db = {(row[0], row[1]): row[2:] for row in cursor}
        check(len(db) == 47446, "Recuento de versiones históricas inesperado")
        cursor.execute("""
            SELECT interval_start, record_count, sha256, gzip_sha256, source_format
            FROM analytics_history.checkpoint
        """)
        checkpoints = {row[0]: row[1:] for row in cursor}
        cursor.execute("SELECT count(*), count(DISTINCT event_id) FROM analytics_history.event_current")
        check(cursor.fetchone() == (47446, 47446), "IDs actuales históricos inesperados")
        cursor.execute("""
            SELECT DISTINCT country_id FROM analytics_history.event_version
            WHERE country_id IS NOT NULL
        """)
        assigned = {row[0] for row in cursor}
    check(assigned <= {row[0] for row in countries}, "Hay country_id sin clave Natural Earth")

    seen = set()
    windows = source_windows(root)
    check(len(windows) == len(checkpoints) == 35, "Cobertura de 35 intervalos incompleta")
    for year, window in windows:
        meta, features, keys = read_archive(root, year, window)
        check(checkpoints.get(window.start) ==
              (meta["record_count"], meta["sha256"], meta["gzip_sha256"], meta["archive_format"]),
              f"Checkpoint distinto del original: {year}/{window.key}")
        for feature in features:
            props = feature["properties"]
            coord = feature["geometry"]["coordinates"]
            key = feature["id"], props["updated"]
            check(key not in seen and key in db, f"Par duplicado o ausente en PostgreSQL: {key}")
            seen.add(key)
            expected = (props["time"], props["mag"], coord[2] if len(coord) > 2 else None,
                        coord[0], coord[1])
            check(db[key][:5] == expected, f"Original y columnas normalizadas difieren: {key}")
        check(len(keys) == len(features), f"Original duplicado: {year}/{window.key}")
    check(seen == db.keys(), "PostgreSQL contiene versiones sin original verificado")
    connection.commit()
    return windows


def apply(connection: psycopg.Connection, root: Path, countries, windows, schema_sql: Path) -> dict:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(schema_sql.read_text(encoding="utf-8"))
            cursor.executemany("""
                INSERT INTO reference.country (country_id, name, name_es, source_sha256)
                VALUES (%s, %s, %s, %s) ON CONFLICT (country_id) DO NOTHING
            """, countries)
            cursor.execute("""
                SELECT country_id, name, name_es, source_sha256 FROM reference.country
            """)
            check(set(cursor) == set(countries), "La referencia difiere del catálogo verificado")
            cursor.execute("""
                CREATE TEMP TABLE colab_original_stage (
                    event_id text NOT NULL, updated bigint NOT NULL,
                    source_interval_start bigint NOT NULL, original_jsonb jsonb NOT NULL,
                    PRIMARY KEY (event_id, updated)
                ) ON COMMIT DROP
            """)
            with cursor.copy("""
                COPY colab_original_stage
                  (event_id, updated, source_interval_start, original_jsonb) FROM STDIN
            """) as copy:
                for _year, window in windows:
                    _meta, features, _keys = read_archive(root, _year, window)
                    for feature in features:
                        copy.write_row((feature["id"], feature["properties"]["updated"],
                                        window.start, json.dumps(feature, ensure_ascii=False)))
            cursor.execute("""
                INSERT INTO analytics_history.event_original
                    (event_id, updated, source_interval_start, original_jsonb)
                SELECT event_id, updated, source_interval_start, original_jsonb
                FROM colab_original_stage
                WHERE true
                ON CONFLICT (event_id, updated) DO NOTHING
            """)
            inserted = cursor.rowcount
            cursor.execute("""
                SELECT count(*) FROM colab_original_stage s
                FULL JOIN analytics_history.event_original o USING (event_id, updated)
                WHERE s.event_id IS NULL OR o.event_id IS NULL
                   OR s.source_interval_start IS DISTINCT FROM o.source_interval_start
                   OR s.original_jsonb IS DISTINCT FROM o.original_jsonb
            """)
            check(cursor.fetchone()[0] == 0, "JSONB existente o procedencia difiere del original")
            cursor.execute("""
                SELECT count(*) FROM analytics_history.event_current c
                LEFT JOIN reference.country r ON c.country_id = r.country_id
                WHERE c.country_id IS NOT NULL AND r.country_id IS NULL
            """)
            check(cursor.fetchone()[0] == 0, "País asignado sin referencia")
    return {"inserted_originals": inserted, "country_rows": len(countries)}


def verify(connection: psycopg.Connection) -> dict:
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cursor.execute("""
            SELECT count(*), count(DISTINCT v.event_id),
                   count(*) FILTER (WHERE o.event_id IS NULL),
                   count(*) FILTER (WHERE
                       (o.original_jsonb #>> '{geometry,coordinates,0}')::double precision
                           IS DISTINCT FROM v.longitude OR
                       (o.original_jsonb #>> '{geometry,coordinates,1}')::double precision
                           IS DISTINCT FROM v.latitude OR
                       (o.original_jsonb #>> '{geometry,coordinates,2}')::double precision
                           IS DISTINCT FROM v.depth_km)
            FROM analytics_history.event_version v
            LEFT JOIN analytics_history.event_original o USING (event_id, updated)
        """)
        versions, ids, missing, coordinate_mismatches = cursor.fetchone()
        cursor.execute("SELECT count(*) FROM reference.country")
        country_rows = cursor.fetchone()[0]
        cursor.execute("""
            SELECT count(*), count(DISTINCT c.event_id),
                   count(*) FILTER (WHERE c.country_id IS NULL),
                   count(*) FILTER (WHERE c.country_id IS NOT NULL AND r.country_id IS NULL)
            FROM analytics_history.event_current c
            LEFT JOIN reference.country r ON c.country_id = r.country_id
        """)
        joined, joined_ids, unassigned, unmatched = cursor.fetchone()
    connection.commit()
    check((versions, ids, missing, coordinate_mismatches, country_rows,
           joined, joined_ids, unassigned, unmatched) ==
          (47446, 47446, 0, 0, 177, 47446, 47446, 36374, 0),
          "La verificación final no conserva el catálogo completo")
    return {"versions": versions, "ids": ids, "missing_originals": missing,
            "coordinate_mismatches": coordinate_mismatches, "country_rows": country_rows,
            "joined_rows": joined, "joined_ids": joined_ids,
            "without_country": unassigned, "unmatched_country_codes": unmatched}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "apply", "verify"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--catalog", type=Path, default=Path("/app/catalog/paises.geojson"))
    parser.add_argument("--schema-sql", type=Path, default=Path("/migration.sql"))
    args = parser.parse_args()
    countries = catalog_rows(args.catalog)
    with connect() as connection:
        windows = preflight(connection, args.directory, countries)
        result = {"source_intervals": len(windows), "source_pairs": 47446,
                  "catalog_sha256": CATALOG_SHA256}
        if args.action == "apply":
            result.update(apply(connection, args.directory, countries, windows, args.schema_sql))
        if args.action in ("apply", "verify"):
            result.update(verify(connection))
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
