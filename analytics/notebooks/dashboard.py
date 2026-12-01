"""Export the PostgreSQL historical snapshot as an autonomous E dashboard."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
YEARS = (2024, 2025, 2026)
CUTOFF = "2026-12-01T00:00:00Z"
MAP_SAMPLE_SIZE = 360


def milliseconds(value: str) -> int:
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)


def query_parameters() -> dict[str, int]:
    return {
        "start_ms": milliseconds("2024-01-01T00:00:00Z"),
        "start_2025_ms": milliseconds("2025-01-01T00:00:00Z"),
        "start_2026_ms": milliseconds("2026-01-01T00:00:00Z"),
        "compare_end_ms": milliseconds("2025-12-01T00:00:00Z"),
        "end_ms": milliseconds(CUTOFF),
    }


# event_current retains the latest version per USGS ID. Epochs are UTC ms.
SQL_EVENTS = """
SELECT event_id, event_time, mag, depth_km, longitude, latitude, country_id
FROM analytics_history.event_current
WHERE event_time >= %(start_ms)s AND event_time < %(end_ms)s AND mag >= 4
ORDER BY event_time, event_id
"""

# Every KPI and bar is calculated by PostgreSQL across the complete period.
# The 2025 Jan-Nov count is a separate, like-for-like reference for 2026.
SQL_AGGREGATES = """
WITH catalog AS (
    SELECT event_time, mag, depth_km, country_id,
           CASE WHEN event_time < %(start_2025_ms)s THEN 2024
                WHEN event_time < %(start_2026_ms)s THEN 2025
                ELSE 2026 END AS year
    FROM analytics_history.event_current
    WHERE event_time >= %(start_ms)s AND event_time < %(end_ms)s AND mag >= 4
)
SELECT year,
       count(*) AS total,
       count(*) FILTER (WHERE mag >= 6) AS strong,
       max(mag) AS maximum,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY depth_km) AS median_depth,
       count(*) FILTER (WHERE country_id IS NULL) AS unassigned,
       count(*) FILTER (WHERE mag >= 4 AND mag < 5) AS mag_4,
       count(*) FILTER (WHERE mag >= 5 AND mag < 6) AS mag_5,
       count(*) FILTER (WHERE mag >= 6 AND mag < 7) AS mag_6,
       count(*) FILTER (WHERE mag >= 7) AS mag_7,
       count(*) FILTER (WHERE depth_km < 70) AS depth_shallow,
       count(*) FILTER (WHERE depth_km >= 70 AND depth_km < 300) AS depth_mid,
       count(*) FILTER (WHERE depth_km >= 300) AS depth_deep,
       count(*) FILTER (WHERE depth_km IS NULL) AS depth_unknown,
       count(*) FILTER (WHERE year = 2025 AND event_time < %(compare_end_ms)s)
           AS count_to_november
FROM catalog
GROUP BY year ORDER BY year
"""


def xy(lon: float, lat: float) -> tuple[float, float]:
    return ((lon + 180) * 1000 / 360, (90 - lat) * 500 / 180)


def world_outline() -> str:
    source = Path("/home/jovyan/observatorio-data/paises.geojson")
    if not source.exists():
        source = HERE.parents[1] / "frontend/public/datos/paises.geojson"
    commands: list[str] = []
    for feature in json.loads(source.read_text(encoding="utf-8"))["features"]:
        geom = feature["geometry"]
        polygons = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        for polygon in polygons:
            ring = polygon[0]
            stride = max(1, len(ring) // 200)
            sample = ring[::stride]
            if sample[-1] != ring[-1]:
                sample.append(ring[-1])
            previous = None
            for lon, lat, *_ in sample:
                x, y = xy(lon, lat)
                commands.append(f"{'M' if previous is None or abs(x-previous)>500 else 'L'}{x:.1f},{y:.1f}")
                previous = x
            commands.append("Z")
    return " ".join(commands)


def build_snapshot(rows, aggregate_rows, generated_at: datetime | None = None):
    """Use SQL aggregates for totals and a stable hash of real IDs for the map."""
    stats = {}
    for result in aggregate_rows:
        (year, total, strong, maximum, median_depth, unassigned, *bins) = result
        mag, depth, to_november = list(bins[:4]), list(bins[4:8]), bins[8]
        if sum(mag) != total or sum(depth) != total or strong != mag[2] + mag[3]:
            raise ValueError(f"Los intervalos SQL no cuadran para {year}")
        stats[year] = {"count": total, "strong": strong, "max": maximum,
                       "median": median_depth, "unassigned": unassigned,
                       "mag": mag, "depth": depth, "to_november": to_november}
    if set(stats) != set(YEARS):
        raise ValueError("La consulta no devolvió los tres años históricos")
    if sum(value["count"] for value in stats.values()) != len(rows):
        raise ValueError("El número de registros no coincide con los agregados SQL")
    if stats[2025]["to_november"] > stats[2025]["count"]:
        raise ValueError("La referencia enero–noviembre de 2025 es inválida")

    params = query_parameters()
    candidates = {year: [] for year in YEARS}
    for event_id, event_time, mag, depth, lon, lat, _country_id in rows:
        if not (params["start_ms"] <= event_time < params["end_ms"]) or mag < 4:
            raise ValueError("Registro fuera del corte histórico o bajo M4")
        year = 2024 if event_time < params["start_2025_ms"] else 2025 if event_time < params["start_2026_ms"] else 2026
        if lon is None or lat is None:
            continue
        digest = hashlib.sha256(event_id.encode("utf-8")).digest()
        candidates[year].append((digest, event_id, [lon, lat, mag, depth]))
    samples = {}
    for year, items in candidates.items():
        items.sort(key=lambda item: (item[0], item[1]))
        samples[year] = [item[2] for item in items[:MAP_SAMPLE_SIZE]]

    timestamp = generated_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        raise ValueError("La fecha de generación debe incluir UTC")
    return {
        "generated_at": timestamp.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "cutoff": CUTOFF,
        "stats": stats,
        "comparison": {2024: None,
                       2025: {"reference": stats[2024]["count"], "label": "2024 completo"},
                       2026: {"reference": stats[2025]["to_november"], "label": "ene–nov 2025"}},
        "points": samples,
        "sample_method": "360 IDs por año con menor SHA-256 del ID; selección determinista por ID",
    }


def render(snapshot, outline: str | None = None) -> str:
    data = json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    template = (HERE / "dashboard.html").read_text(encoding="utf-8")
    logic = (HERE / "dashboard.js").read_text(encoding="utf-8")
    for marker in ("<!-- DASHBOARD_DATA -->", "/* DASHBOARD_SCRIPT */", "<!-- MAP_LAND -->"):
        if template.count(marker) != 1:
            raise ValueError(f"Marcador de plantilla ausente o repetido: {marker}")
    return (template.replace("<!-- DASHBOARD_DATA -->", data)
            .replace("/* DASHBOARD_SCRIPT */", logic)
            .replace("<!-- MAP_LAND -->", outline if outline is not None else world_outline()))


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
    return destination
