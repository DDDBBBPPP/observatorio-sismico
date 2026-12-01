"""Read the observatory catalog directly and render a self-contained Plotly dashboard."""

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CUTOFF = "2026-12-01T00:00:00Z"
YEARS = (2024, 2025, 2026)
FIELDS = "event_id,event_time,mag,depth_km,longitude,latitude,country_id,country_name"


def read_snapshot():
    import psycopg

    with psycopg.connect() as conn, conn.cursor() as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cur.execute("SELECT current_user, to_regclass('analytics_history.event_current') IS NOT NULL")
        role, has_catalog = cur.fetchone()
        if role != "observatorio_reader":
            raise RuntimeError("Abre el cuaderno en Jupyter con el usuario SQL observatorio_reader")
        events = {"historical": []}
        coverage = []
        if has_catalog:
            cur.execute(f"SELECT {FIELDS} FROM analytics_history.event_current ORDER BY event_time,event_id")
            events["historical"] = cur.fetchall()
            cur.execute("""
                SELECT year,interval_start,interval_end,record_count,source_format
                FROM analytics_history.coverage ORDER BY interval_start
            """)
            coverage = cur.fetchall()
        cur.execute(f"""
            SELECT {FIELDS} FROM public.event_current
            WHERE source='usgs' AND load_type='live_feed' AND NOT is_synthetic
            ORDER BY event_time,event_id
        """)
        events["live"] = cur.fetchall()
        cur.execute(f"""
            SELECT {FIELDS} FROM public.replay_event_current
            WHERE NOT is_synthetic ORDER BY event_time,event_id
        """)
        events["replay"] = cur.fetchall()
    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "cutoff": CUTOFF, "years": YEARS, "coverage": coverage, "events": events}


def world_outline():
    source = Path("/home/jovyan/observatorio-data/paises.geojson")
    if not source.exists():
        source = HERE.parents[1] / "frontend/public/datos/paises.geojson"
    longitude, latitude = [], []
    for feature in json.loads(source.read_text(encoding="utf-8"))["features"]:
        geom = feature["geometry"]
        if geom["type"] not in ("Polygon", "MultiPolygon"):
            continue
        polygons = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        for polygon in polygons:
            ring = polygon[0]
            stride = max(1, len(ring) // 160)
            points = ring[::stride] + [ring[-1]]
            last_lon = None
            for lon, lat, *_ in points:
                if last_lon is not None and abs(lon - last_lon) > 180:
                    longitude.append(None)
                    latitude.append(None)
                longitude.append(round(lon, 3))
                latitude.append(round(lat, 3))
                last_lon = lon
            longitude.append(None)
            latitude.append(None)
    return [longitude, latitude]


def render(snapshot, outline=None):
    from plotly.offline import get_plotlyjs

    snapshot = {**snapshot, "outline": world_outline() if outline is None else outline}
    data = json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    template = (HERE / "dashboard.html").read_text(encoding="utf-8")
    logic = (HERE / "dashboard.js").read_text(encoding="utf-8")
    return (template.replace("/* DASHBOARD_SCRIPT */", logic).replace("/* PLOTLY_JS */", get_plotlyjs())
            .replace("<!-- DASHBOARD_DATA -->", data))


def export(snapshot, destination=Path("observatorio-dashboard.html")):
    html = render(snapshot)
    destination = Path(destination)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as file:
        temporary = Path(file.name)
        file.write(html)
    try:
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination, html
