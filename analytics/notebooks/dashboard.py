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
RAW_COLUMNS = ("event_id", "event_time", "mag", "depth_km", "longitude", "latitude",
               "country_id", "place", "country_name")
MAG_LABELS = ("M 4–<5", "M 5–<6", "M 6–<7", "M ≥7")
DEPTH_LABELS = ("<70 km", "70–<300 km", "≥300 km", "Sin dato")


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
# The 1:1 original is the archived USGS feature, never reconstructed JSON.
SQL_EVENTS = """
SELECT c.event_id, c.event_time, c.mag, c.depth_km,
       (o.original_jsonb #>> '{geometry,coordinates,0}')::double precision AS longitude,
       (o.original_jsonb #>> '{geometry,coordinates,1}')::double precision AS latitude,
       r.country_id,
       o.original_jsonb #>> '{properties,place}' AS place,
       COALESCE(r.name_es, r.name) AS country_name
FROM analytics_history.event_current AS c
JOIN analytics_history.event_original AS o
  ON o.event_id = c.event_id AND o.updated = c.updated
LEFT JOIN reference.country AS r ON r.country_id = c.country_id
WHERE c.event_time >= :start_ms AND c.event_time < :end_ms AND c.mag >= 4
ORDER BY c.event_time, c.event_id
"""

# Every KPI and bar is calculated by PostgreSQL across the complete period.
# The 2025 Jan-Nov count is a separate, like-for-like reference for 2026.
SQL_AGGREGATES = """
WITH catalog AS (
    SELECT event_time, mag, depth_km, country_id,
           CASE WHEN event_time < :start_2025_ms THEN 2024
                WHEN event_time < :start_2026_ms THEN 2025
                ELSE 2026 END AS year
    FROM analytics_history.event_current
    WHERE event_time >= :start_ms AND event_time < :end_ms AND mag >= 4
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
       count(*) FILTER (WHERE year = 2025 AND event_time < :compare_end_ms)
           AS count_to_november
FROM catalog
GROUP BY year ORDER BY year
"""


def read_database():
    """Read one repeatable, read-only snapshot and release its SQLAlchemy engine."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import URL

    params = query_parameters()
    url = URL.create(
        "postgresql+psycopg2",
        username=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"],
        host=os.environ["PGHOST"],
        port=int(os.environ["PGPORT"]),
        database=os.environ["PGDATABASE"],
    )
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            sql_user, queried_at = connection.execute(
                text("SELECT current_user, clock_timestamp()")
            ).one()
            if sql_user != "observatorio_reader":
                raise RuntimeError(f"Se exige observatorio_reader; conectado como {sql_user}")
            baseline = connection.execute(text("""
                SELECT count(*) FROM analytics_history.event_current
                WHERE event_time >= :start_ms AND event_time < :end_ms AND mag >= 4
            """), params).scalar_one()
            rows = [tuple(row) for row in connection.execute(text(SQL_EVENTS), params)]
            if len(rows) != baseline or any(row[4] is None or row[5] is None for row in rows):
                raise ValueError("El JOIN con originales/países perdió o duplicó eventos o faltan coordenadas JSON")
            aggregates = [tuple(row) for row in connection.execute(text(SQL_AGGREGATES), params)]
            connection.rollback()
        return rows, aggregates, sql_user, baseline, queried_at
    finally:
        engine.dispose()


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


def audit_rows(rows):
    """Inspect SQL rows before any cleaning or derived columns."""
    import pandas as pd

    frame = pd.DataFrame.from_records(rows, columns=RAW_COLUMNS)
    report = {
        "rows": len(frame),
        "unique_ids": int(frame["event_id"].nunique()),
        "duplicate_ids": int(frame["event_id"].duplicated().sum()),
        "types": {column: str(dtype) for column, dtype in frame.dtypes.items()},
        "nulls": {column: int(value) for column, value in frame.isna().sum().items()},
        "ranges": {column: (None if frame[column].dropna().empty else
                             [float(frame[column].min()), float(frame[column].max())])
                   for column in ("event_time", "mag", "depth_km", "longitude", "latitude")},
    }
    return frame, report


def prepare_events(raw):
    """Retain every SQL ID and derive UTC and labeled analytic categories."""
    import pandas as pd

    params = query_parameters()
    if raw["event_id"].isna().any() or raw["event_id"].duplicated().any():
        raise ValueError("ID ausente o duplicado antes de preparar")
    if (raw["event_time"].isna().any() or
            not raw["event_time"].between(params["start_ms"], params["end_ms"] - 1).all() or
            raw["mag"].isna().any() or not (raw["mag"] >= 4).all() or
            raw["longitude"].isna().any() or not raw["longitude"].between(-180, 180).all() or
            raw["latitude"].isna().any() or not raw["latitude"].between(-90, 90).all()):
        raise ValueError("Fecha, magnitud o coordenadas inválidas; no se descartan filas silenciosamente")
    if (raw["country_id"].notna() & raw["country_name"].isna()).any():
        raise ValueError("Código de país asignado sin nombre en reference.country")
    frame = raw.copy()
    frame["fecha_utc"] = pd.to_datetime(frame["event_time"], unit="ms", utc=True, errors="raise")
    frame["year"] = frame["fecha_utc"].dt.year
    frame["mes_utc"] = frame["fecha_utc"].dt.strftime("%Y-%m")
    frame["mag_range"] = pd.cut(frame["mag"], [4, 5, 6, 7, float("inf")],
                                labels=MAG_LABELS, right=False).astype(object)
    frame["depth_range"] = pd.cut(frame["depth_km"],
                                  [float("-inf"), 70, 300, float("inf")],
                                  labels=DEPTH_LABELS[:3], right=False).astype(object).fillna("Sin dato")
    frame["country_group"] = frame["country_id"].fillna("SIN_PAIS")
    frame["country_label"] = frame["country_name"].fillna(frame["country_id"]).fillna("Sin país asignado")
    frame["sample_rank"] = frame["event_id"].map(
        lambda value: int.from_bytes(hashlib.sha256(value.encode("utf-8")).digest()[:6], "big"))
    if (frame["mag_range"].isna().any() or len(frame) != len(raw) or
            set(frame["event_id"]) != set(raw["event_id"]) or
            not frame["depth_km"].isna().equals(raw["depth_km"].isna()) or
            not frame["country_id"].isna().equals(raw["country_id"].isna())):
        raise ValueError("La preparación perdió IDs o cambió los nulos originales")
    return frame


def filter_events(frame, period="2025", magnitude="all", country="all"):
    """Python oracle for the same three dimensions offered in the offline HTML."""
    selected = frame
    if period != "all":
        if period not in ("2024", "2025", "2026"):
            raise ValueError("Periodo inválido")
        selected = selected.loc[selected["year"] == int(period)]
    if magnitude != "all":
        if magnitude == "6plus":
            selected = selected.loc[selected["mag"] >= 6]
        elif magnitude in ("4", "5", "6", "7"):
            lower = int(magnitude)
            selected = selected.loc[(selected["mag"] >= lower) &
                                    (selected["mag"] < (lower + 1 if lower < 7 else float("inf")))]
        else:
            raise ValueError("Rango de magnitud inválido")
    if country == "NONE":
        selected = selected.loc[selected["country_id"].isna()]
    elif country != "all":
        selected = selected.loc[selected["country_id"] == country]
    return selected


def chart_frames(frame, period="2025", magnitude="all", country="all"):
    """Explicit aggregate DataFrame for each of the five visualizations."""
    import pandas as pd

    selected = filter_events(frame, period, magnitude, country)
    first, last = ("2024-01", "2026-11") if period == "all" else (
        f"{period}-01", f"{period}-{'11' if period == '2026' else '12'}")
    months = pd.period_range(first, last, freq="M").astype(str)
    monthly = selected.groupby("mes_utc").size().reindex(months, fill_value=0).rename_axis("mes_utc").reset_index(name="count")
    countries = (selected.groupby(["country_group", "country_label"]).size()
                 .reset_index(name="count").sort_values(["count", "country_label"], ascending=[False, True]))
    mag = (selected.groupby("mag_range").size().reindex(MAG_LABELS, fill_value=0)
           .rename_axis("mag_range").reset_index(name="count"))
    depth = (selected.groupby("depth_range").size().reindex(DEPTH_LABELS, fill_value=0)
             .rename_axis("depth_range").reset_index(name="count"))
    sample = selected.sort_values(["sample_rank", "event_id"]).head(MAP_SAMPLE_SIZE)
    if any(int(item["count"].sum()) != len(selected) for item in (monthly, countries, mag, depth)):
        raise ValueError("Un agregado no reconcilia con los IDs filtrados")
    if len(sample) != min(MAP_SAMPLE_SIZE, len(selected)):
        raise ValueError("Muestra del mapa incoherente")
    return {"selected": selected, "monthly": monthly, "countries": countries,
            "mag": mag, "depth": depth, "map": sample}


def conclusions(frame, period="2025", magnitude="all", country="all"):
    """Three conclusions tied to the chosen SQL snapshot and filtered universe."""
    selected = filter_events(frame, period, magnitude, country)
    total = len(selected)
    if period in ("2025", "2026"):
        previous = frame.loc[frame["year"] == int(period) - 1]
        if period == "2026":
            previous = previous.loc[previous["mes_utc"] < "2025-12"]
        previous = filter_events(previous, "all", magnitude, country)
        prior = len(previous)
        reference = "2024 completo" if period == "2025" else "enero–noviembre de 2025"
        comparison = (f"{(total / prior - 1) * 100:+.1f} % frente a {reference} ({prior} IDs)"
                      if prior else f"sin porcentaje: {reference} tiene 0 IDs")
    else:
        months = 35 if period == "all" else 12
        comparison = f"media {total / months:.1f} por mes en {months} meses; sin periodo previo comparable"
    strong = int((selected["mag"] >= 6).sum())
    known_depth = selected["depth_km"].dropna()
    depth_text = (f"mediana {known_depth.median():.1f} km entre {len(known_depth)} profundidades conocidas"
                  if len(known_depth) else "sin profundidad conocida")
    return [
        f"{total} eventos catalogados en el periodo y filtros elegidos; {comparison}. La cobertura puede variar.",
        f"{strong} de {total} eventos alcanzan M ≥6 ({strong / total * 100:.1f} % del conjunto filtrado)." if total else
        "No hay eventos con los filtros elegidos; no se calcula un porcentaje de magnitud.",
        f"Profundidad: {depth_text}; {total - len(known_depth)} sin dato. Esta distribución no mide exposición ni riesgo.",
    ]


def build_snapshot(frame, aggregate_rows, queried_at: datetime, generated_at: datetime | None = None):
    """Reconcile SQL totals, then embed complete compact facts for offline filters."""
    import pandas as pd

    stats = {}
    for result in aggregate_rows:
        (year, total, strong, maximum, median_depth, unassigned, *bins) = result
        mag, depth, to_november = list(bins[:4]), list(bins[4:8]), bins[8]
        if sum(mag) != total or sum(depth) != total or strong != mag[2] + mag[3]:
            raise ValueError(f"Los intervalos SQL no cuadran para {year}")
        stats[int(year)] = {"count": int(total), "strong": int(strong), "max": float(maximum),
                            "median": None if median_depth is None else float(median_depth),
                            "unassigned": int(unassigned), "mag": list(mag), "depth": list(depth),
                            "to_november": int(to_november)}
    if set(stats) != set(YEARS) or sum(value["count"] for value in stats.values()) != len(frame):
        raise ValueError("Los IDs preparados no coinciden con los agregados SQL")
    for year in YEARS:
        selected = frame.loc[frame["year"] == year]
        if (len(selected) != stats[year]["count"] or
                int(selected["country_id"].isna().sum()) != stats[year]["unassigned"] or
                [int((selected["mag_range"] == label).sum()) for label in MAG_LABELS] != stats[year]["mag"] or
                [int((selected["depth_range"] == label).sum()) for label in DEPTH_LABELS] != stats[year]["depth"]):
            raise ValueError(f"El DataFrame y SQL no reconcilian para {year}")
    if frame["event_id"].duplicated().any():
        raise ValueError("IDs duplicados antes de exportar")
    if queried_at.tzinfo is None:
        raise ValueError("La hora de consulta SQL debe incluir UTC")
    timestamp = generated_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        raise ValueError("La fecha de exportación debe incluir UTC")
    def utc(value):
        return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    countries = (frame.loc[frame["country_id"].notna(), ["country_id", "country_name"]]
                 .drop_duplicates().set_index("country_id")["country_name"].to_dict())
    facts = []
    for row in frame.itertuples(index=False):
        facts.append([int(row.event_time), float(row.mag),
                      None if pd.isna(row.depth_km) else float(row.depth_km),
                      float(row.longitude), float(row.latitude),
                      None if pd.isna(row.country_id) else row.country_id,
                      None if pd.isna(row.place) else row.place, int(row.sample_rank)])
    return {"queried_at": utc(queried_at), "generated_at": utc(timestamp), "cutoff": CUTOFF,
            "period_start": "2024-01-01T00:00:00Z", "stats": stats,
            "countries": countries, "events": facts,
            "fact_columns": ["event_time_ms", "mag", "depth_km", "longitude", "latitude",
                             "country_id", "place", "sample_rank"],
            "sample_method": "Hasta 360 IDs del conjunto filtrado con menor SHA-256 del ID (48 bits iniciales)",
            "public_note": ("HTML público publicado (comprobado el 2026-12-07): instantánea "
                            "generada el 2026-12-01 22:54 UTC. Esta nueva exportación no se publica automáticamente.")}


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
