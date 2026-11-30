"""Exercise replay's synthetic flag and existing version idempotence locally."""
import sys
from datetime import datetime, timezone
from uuid import uuid4

sys.path.insert(0, "/app/src")
from persistence import connect, persist_replay_event  # noqa: E402


event_id = "controlled-analytics-" + uuid4().hex
event = {
    "type": "Feature",
    "id": event_id,
    "properties": {"type": "earthquake", "time": 1735689600000, "updated": 1735689600000,
                   "mag": 4.5, "place": "Prueba replay"},
    "geometry": {"type": "Point", "coordinates": [0, 0, 10]},
}
payload = {"event_id": event_id, "updated": 1735689600000, "event": event,
           "replay_at": datetime.now(timezone.utc).isoformat()}
country = {"country_id": None, "country_name": None}
conn = connect()
try:
    assert persist_replay_event(conn, payload, country) == "accepted"
    assert persist_replay_event(conn, payload, country) == "duplicate_version"
    with conn.cursor() as cursor:
        cursor.execute("SELECT count(*), bool_and(is_synthetic) FROM replay_event_version WHERE event_id=%s", (event_id,))
        assert cursor.fetchone() == (1, True)
        cursor.execute("SELECT count(*), bool_and(is_synthetic) FROM replay_event_current WHERE event_id=%s", (event_id,))
        assert cursor.fetchone() == (1, True)
    print("replay_synthetic=excluded version_idempotence=ok")
finally:
    with conn.cursor() as cursor:
        cursor.execute("DELETE FROM replay_event_current WHERE event_id=%s", (event_id,))
        cursor.execute("DELETE FROM replay_event_version WHERE event_id=%s", (event_id,))
    conn.commit()
    conn.close()
