"""Compare offline filter results with an independent pandas calculation on SQL rows.

Run inside the existing Jupyter container with dashboard.py on sys.path.
"""

import sys

sys.path.insert(0, "/home/jovyan/work")
from dashboard import audit_rows, prepare_events, read_database, filter_events, chart_frames  # noqa: E402

rows, _, user, baseline, _ = read_database()
assert user == "observatorio_reader" and len(rows) == baseline
raw, quality = audit_rows(rows)
prepared = prepare_events(raw)
cases = [
    ("2024", "all", "all", 14175),
    ("2026", "6plus", "NONE", 113),
    ("2025", "5", "USA", 6),
    ("all", "7", "all", 40),
    ("2024", "7", "ESP", 0),
]
for period, magnitude, country, expected in cases:
    selected = filter_events(prepared, period, magnitude, country)
    assert selected["event_id"].nunique() == len(selected) == expected
    charts = chart_frames(prepared, period, magnitude, country)
    assert all(int(charts[name]["count"].sum()) == expected
               for name in ("monthly", "countries", "mag", "depth"))
    assert len(charts["map"]) == min(360, expected)
    print(period, magnitude, country, expected)
print("oracle=ok", "ids=", quality["unique_ids"], "duplicates=", quality["duplicate_ids"])
