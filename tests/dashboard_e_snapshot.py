"""Exercise the PostgreSQL-to-HTML contract with a tiny local fixture."""

import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path

MODULE = Path("/home/jovyan/work/dashboard.py")
if not MODULE.exists():
    MODULE = Path(__file__).resolve().parents[1] / "analytics/notebooks/dashboard.py"
spec = importlib.util.spec_from_file_location("dashboard", MODULE)
dashboard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dashboard)

p = dashboard.query_parameters()
rows = [
    ("a", p["start_ms"] + 1000, 4.1, 10.0, -72.0, -30.0, None, "Lugar A", None),
    ("b", p["start_ms"] + 2000, 6.2, None, 130.0, 35.0, "JP", "Lugar B", "Japón"),
    ("c", p["start_2025_ms"] + 1000, 5.1, 100.0, -120.0, 40.0, "US", "Lugar C", "Estados Unidos"),
    ("d", p["compare_end_ms"] + 1000, 7.1, 350.0, 140.0, -4.0, "ID", "Lugar D", "Indonesia"),
    ("e", p["start_2026_ms"] + 1000, 4.5, 20.0, 22.0, 38.0, "GR", "Lugar E", "Grecia"),
    ("f", p["end_ms"] - 1000, 8.0, 400.0, 100.0, 5.0, "ID", "Lugar F", "Indonesia"),
]
aggregates = [
    (2024, 2, 1, 6.2, 10.0, 1, 1, 0, 1, 0, 1, 0, 0, 1, 0),
    (2025, 2, 1, 7.1, 225.0, 0, 0, 1, 0, 1, 0, 1, 1, 0, 1),
    (2026, 2, 1, 8.0, 210.0, 0, 1, 0, 0, 1, 1, 0, 1, 0, 0),
]
raw, quality = dashboard.audit_rows(rows)
assert quality["duplicate_ids"] == 0 and quality["nulls"]["depth_km"] == 1
prepared = dashboard.prepare_events(raw)
assert len(dashboard.filter_events(prepared, "2024", "6", "JP")) == 1
assert len(dashboard.filter_events(prepared, "2024", "4", "NONE")) == 1
assert len(dashboard.filter_events(prepared, "2024", "7", "JP")) == 0
for combo in (("2024", "all", "all"), ("2024", "6", "JP"), ("2024", "7", "JP")):
    frames = dashboard.chart_frames(prepared, *combo)
    assert all(int(frames[key]["count"].sum()) == len(frames["selected"])
               for key in ("monthly", "countries", "mag", "depth"))
snapshot = dashboard.build_snapshot(prepared, aggregates,
                                    datetime(2026, 12, 1, 11, 0, tzinfo=timezone.utc),
                                    datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc))
assert snapshot["stats"][2024]["depth"][3] == 1
assert sorted(point[1] for point in snapshot["events"][:2]) == [4.1, 6.2]
assert snapshot["generated_at"] == "2026-12-01T12:00:00Z"
try:
    dashboard.build_snapshot(prepared, [(*aggregates[0][:6], 2, *aggregates[0][7:]), *aggregates[1:]],
                             datetime.now(timezone.utc))
except ValueError:
    pass
else:
    raise AssertionError("Una barra que no cuadra debe impedir la exportación")

target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dashboard-e-fixture.html")
dashboard.export(snapshot, target)
html = target.read_text(encoding="utf-8")
assert "2026-12-01T12:00:00Z" in html
assert "<!-- DASHBOARD_DATA -->" not in html
assert "/* DASHBOARD_SCRIPT */" not in html
assert "<!-- MAP_LAND -->" not in html
assert "<script src=" not in html
print(f"snapshot_contract=ok html={target} bytes={target.stat().st_size}")
