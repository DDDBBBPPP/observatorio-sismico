"""Compare one current USGS feed snapshot with persisted live versions (read only)."""
import json
import os
import sys
from datetime import datetime, timezone
from urllib.request import Request, urlopen

sys.path.insert(0, "/app/src")
from persistence import connect  # noqa: E402


URL = os.environ.get(
    "USGS_FEED_URL",
    "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson",
)


def main() -> None:
    with urlopen(Request(URL, headers={"Accept": "application/geo+json"}), timeout=30) as response:
        payload = json.load(response)
    fetched_at = datetime.now(timezone.utc).isoformat()
    features = payload.get("features", [])
    earthquakes = [f for f in features if (f.get("properties") or {}).get("type") == "earthquake"]
    valid = [f for f in earthquakes if f.get("id") and isinstance((f.get("properties") or {}).get("updated"), int)]
    pairs = {(f["id"], f["properties"]["updated"]) for f in valid}
    ids = {event_id for event_id, _ in pairs}

    with connect() as conn, conn.cursor() as cursor:
        cursor.execute("""
            SELECT count(*), count(DISTINCT event_id)
            FROM event_version
            WHERE load_type='live_feed' AND source='usgs' AND NOT is_synthetic
        """)
        db_versions, db_ids = cursor.fetchone()
        cursor.execute("""
            SELECT event_id, updated FROM event_version
            WHERE load_type='live_feed' AND source='usgs' AND NOT is_synthetic
              AND event_id = ANY(%s)
        """, (list(ids),))
        persisted_pairs = set(cursor.fetchall())
        cursor.execute("""
            SELECT count(*) FROM event_current
            WHERE load_type='live_feed' AND source='usgs' AND NOT is_synthetic
        """)
        db_current = cursor.fetchone()[0]

    result = {
        "snapshot_utc": fetched_at,
        "feed_features_total": len(features),
        "feed_earthquakes": len(earthquakes),
        "feed_valid_earthquake_rows": len(valid),
        "feed_unique_ids": len(ids),
        "feed_unique_id_updated_pairs": len(pairs),
        "db_live_versions_total": db_versions,
        "db_live_unique_ids_total": db_ids,
        "db_live_additional_revisions_total": db_versions - db_ids,
        "db_live_current_ids_total": db_current,
        "snapshot_pairs_present_in_db": len(pairs & persisted_pairs),
        "snapshot_pairs_missing_in_db": len(pairs - persisted_pairs),
    }
    print(json.dumps(result, ensure_ascii=False))
    if len(pairs - persisted_pairs):
        print("La comparación es una instantánea; espere el siguiente ciclo y repita antes de concluir pérdida.", file=sys.stderr)


if __name__ == "__main__":
    main()
