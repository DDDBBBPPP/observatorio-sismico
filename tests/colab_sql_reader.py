"""Run inside the Jupyter image against the private read-only PostgreSQL role."""

import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError

sys.path.insert(0, str(Path.cwd()))  # /home/jovyan/work in the Jupyter image
from dashboard import audit_rows, prepare_events, build_snapshot, export, read_database  # noqa: E402


rows, aggregates, sql_user, baseline, queried_at = read_database()
assert sql_user == "observatorio_reader"
assert baseline == len(rows) == 47446
raw, quality = audit_rows(rows)
assert quality["duplicate_ids"] == 0
snapshot = build_snapshot(prepare_events(raw), aggregates, queried_at)
assert [snapshot["stats"][year]["count"] for year in (2024, 2025, 2026)] == [14175, 18302, 14969]
assert sum(snapshot["stats"][year]["unassigned"] for year in (2024, 2025, 2026)) == 36374

with TemporaryDirectory() as directory:
    html = export(snapshot, Path(directory) / "observatorio-004-check.html")
    rendered = html.read_text(encoding="utf-8")
    assert snapshot["generated_at"] in rendered
    assert html.stat().st_size > 100_000

url = URL.create(
    "postgresql+psycopg2", username=os.environ["PGUSER"], password=os.environ["PGPASSWORD"],
    host=os.environ["PGHOST"], port=int(os.environ["PGPORT"]), database=os.environ["PGDATABASE"],
)
engine = create_engine(url)
try:
    with engine.connect() as connection:
        checks = connection.execute(text("""
            SELECT current_user,
                   has_table_privilege(current_user, 'analytics_history.event_original', 'SELECT'),
                   has_table_privilege(current_user, 'reference.country', 'SELECT'),
                   has_table_privilege(current_user, 'reference.country', 'INSERT')
        """)).one()
        assert tuple(checks) == ("observatorio_reader", True, True, False)
        connection.rollback()
        try:
            connection.execute(text("""
                INSERT INTO reference.country (country_id, name, source_sha256)
                VALUES ('__reader_probe__', 'probe', :source_sha256)
            """), {"source_sha256": "0" * 64})
        except DBAPIError:
            connection.rollback()
        else:
            connection.rollback()
            raise AssertionError("El lector pudo escribir en reference.country")
finally:
    engine.dispose()

print("reader_sql=ok user=observatorio_reader rows=47446 years=14175,18302,14969 "
      "without_country=36374 writes=denied html=generated engine=disposed")
