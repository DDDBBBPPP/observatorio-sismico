"""Plan, archive and verify bounded slices of the USGS earthquake catalog."""

import argparse
import gzip
import hashlib
import json
import math
import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE_URL = "https://earthquake.usgs.gov/fdsnws/event/1"
YEARS = (2024, 2025, 2026)
CUTOFF = datetime(2026, 12, 1, tzinfo=timezone.utc)
LIMIT = 5000
FILTERS = {"minmagnitude": 4, "eventtype": "earthquake"}


def milliseconds(value):
    return int(value.timestamp() * 1000)


def utc(value):
    return datetime.fromtimestamp(value / 1000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True)
class Window:
    start: int
    end: int

    @property
    def key(self):
        return f"{self.start}-{self.end}"

    def parameters(self):
        # USGS endtime is inclusive and origin time has millisecond precision.
        return {**FILTERS, "starttime": utc(self.start), "endtime": utc(self.end - 1)}


def months(year):
    start = datetime(year, 1, 1, tzinfo=timezone.utc)
    stop = min(datetime(year + 1, 1, 1, tzinfo=timezone.utc), CUTOFF)
    while start < stop:
        after = datetime(start.year + (start.month == 12), start.month % 12 + 1, 1, tzinfo=timezone.utc)
        end = min(after, stop)
        yield Window(milliseconds(start), milliseconds(end))
        start = end


def request(method, parameters):
    url = f"{BASE_URL}/{method}?{urlencode(parameters)}"
    for attempt in range(3):
        try:
            requested_at = now()
            with urlopen(Request(url, headers={"User-Agent": "observatorio-sismico/analytics-history"}), timeout=45) as reply:
                raw = reply.read(40_000_001)
                check(len(raw) <= 40_000_000, "Respuesta USGS demasiado grande")
                return raw, {"url": url, "requested_at": requested_at, "received_at": now(),
                             "http_status": reply.status}
        except HTTPError as exc:
            if exc.code not in {408, 429, 500, 502, 503, 504} or attempt == 2:
                raise
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        sleep(2 ** (attempt + 1))
    raise AssertionError("Reintentos agotados")


def source_count(window):
    raw, _ = request("count", window.parameters())
    count = int(raw)
    check(count >= 0, f"Recuento negativo {window.key}")
    return count


def split(window):
    if source_count(window) < LIMIT:
        yield window
        return
    middle = (window.start + window.end) // 2
    check(window.start < middle < window.end, f"No se puede subdividir {window.key}")
    yield from split(Window(window.start, middle))
    yield from split(Window(middle, window.end))


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def durable_file(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def sync_folder(path):
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def plan_path(root, year):
    return root / str(year) / "plan.json"


def save_plan(root, year, windows):
    path = plan_path(root, year)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"year": year, "filters": FILTERS, "intervals": [[w.start, w.end] for w in windows]}
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".plan-") as temporary:
        staged = Path(temporary) / "plan.json"
        durable_file(staged, json_bytes(data))
        staged.replace(path)
        sync_folder(path.parent)
    return windows


def read_plan(root, year):
    data = json.loads(plan_path(root, year).read_bytes())
    check(data["year"] == year and data["filters"] == FILTERS, f"Plan incompatible {year}")
    windows = [Window(*bounds) for bounds in data["intervals"]]
    expected = list(months(year))
    check(windows and windows[0].start == expected[0].start and windows[-1].end == expected[-1].end,
          f"Cobertura incompleta en el plan {year}")
    check(all(w.start < w.end for w in windows) and all(a.end == b.start for a, b in zip(windows, windows[1:])),
          f"Hueco o solape en el plan {year}")
    check({w.end for w in expected} <= {w.end for w in windows}, f"El plan {year} cruza un límite mensual")
    return windows


def storage(root, year, window):
    return plan_path(root, year).parent / window.key


def features_from(raw, archive_format, status):
    if status == 204 and not raw:
        return [], None
    document = json.loads(raw)
    payload = document["payload"] if archive_format == "legacy-2025" else document
    check(payload.get("type") == "FeatureCollection", "El original no contiene una colección GeoJSON")
    return payload["features"], (payload.get("metadata") or {}).get("count")


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def validate_features(features, window):
    pairs = set()
    for item in features:
        properties = item["properties"]
        geometry = item["geometry"]
        longitude, latitude, *depth = geometry["coordinates"]
        event_id, updated, event_time, mag = item["id"], properties["updated"], properties["time"], properties["mag"]
        check(properties["type"] == "earthquake" and number(mag) and mag >= 4, f"Evento fuera del filtro: {event_id}")
        check(type(event_time) is int and window.start <= event_time < window.end, f"Origen fuera de intervalo: {event_id}")
        check(isinstance(event_id, str) and event_id and type(updated) is int, "Par ID/versión inválido")
        check(geometry["type"] == "Point" and number(longitude) and -180 <= longitude <= 180 and
              number(latitude) and -90 <= latitude <= 90 and (not depth or depth[0] is None or number(depth[0])),
              f"Coordenadas o profundidad inválidas: {event_id}")
        pairs.add((event_id, updated))
    check(len(pairs) == len(features), f"Pares duplicados dentro de {window.key}")
    return pairs


def seal(root, year, window, raw, metadata):
    path = storage(root, year, window)
    compressed = gzip.compress(raw, mtime=0)
    bundle = {**metadata, "year": year, "bounds": [window.start, window.end], "filters": FILTERS,
              "sha256": digest(raw), "gzip_sha256": digest(compressed)}
    staged = Path(tempfile.mkdtemp(dir=path.parent, prefix=f".{path.name}."))
    try:
        durable_file(staged / "original.geojson.gz", compressed)
        durable_file(staged / "metadata.json", json_bytes(bundle))
        sync_folder(staged)
        staged.rename(path)
        sync_folder(path.parent)
    finally:
        if staged.exists():
            shutil.rmtree(staged)


def read_archive(root, year, window):
    path = storage(root, year, window)
    metadata = json.loads((path / "metadata.json").read_bytes())
    check(metadata["year"] == year and metadata["bounds"] == [window.start, window.end] and metadata["filters"] == FILTERS,
          f"Metadatos incompatibles {window.key}")
    check(metadata["archive_format"] in {"geojson", "legacy-2025"}, "Formato de archivo desconocido")
    compressed = (path / "original.geojson.gz").read_bytes()
    check(digest(compressed) == metadata["gzip_sha256"], f"SHA-256 comprimido incorrecto {window.key}")
    raw = gzip.decompress(compressed)
    check(digest(raw) == metadata["sha256"], f"SHA-256 original incorrecto {window.key}")
    features, reported = features_from(raw, metadata["archive_format"], metadata["http_status"])
    count = len(features)
    check(count == metadata["record_count"] < LIMIT and reported in (None, count), f"Recuento incorrecto {window.key}")
    check(metadata["count_before"] == metadata["count_after"] == count, f"Reconciliación de fuente incompleta {window.key}")
    return metadata, features, validate_features(features, window)


def fetch(root, year, windows, remaining):
    fetched = 0
    for window in windows:
        if storage(root, year, window).exists():
            read_archive(root, year, window)
            continue
        if remaining is not None and fetched >= remaining:
            break
        before = source_count(window)
        check(before < LIMIT, f"El catálogo ha superado el margen en {window.key}")
        raw, response = request("query", {**window.parameters(), "format": "geojson", "orderby": "time-asc", "limit": LIMIT})
        features, reported = features_from(raw, "geojson", response["http_status"])
        after = source_count(window)
        check(before == len(features) == after and reported in (None, before), f"USGS cambió durante {window.key}; repetir el intervalo")
        validate_features(features, window)
        seal(root, year, window, raw, {**response, "archive_format": "geojson", "record_count": before,
                                     "count_before": before, "count_after": after, "metadata_count": reported})
        fetched += 1
        print(json.dumps({"year": year, "start_utc": utc(window.start), "end_utc": utc(window.end), "records": before}), flush=True)
    return fetched


def migrate_2025(root, manifest):
    data = json.loads(manifest.read_bytes())
    check(data["year"] == 2025 and all(data["filters"][k] == v for k, v in FILTERS.items()), "Manifiesto 2025 incompatible")
    windows = list(months(2025))
    items = sorted(data["intervals"], key=lambda item: item["interval_start"])
    check(len(items) == len(windows), "El manifiesto legado no contiene los doce meses")
    pairs = {}
    originals = []
    for item, window in zip(items, windows, strict=True):
        expected = [milliseconds(datetime.fromisoformat(item[k])) for k in ("interval_start", "interval_end")]
        check(expected == [window.start, window.end], "Ventana no mensual en el manifiesto legado")
        parent = Path(item["path"].replace("\\", "/")).parent.name
        source = (manifest.parent / "minmag4-earthquake" / parent / "response.json").resolve()
        check(source.is_relative_to(manifest.parent.resolve()), "Original legado fuera del directorio del manifiesto")
        raw = source.read_bytes()
        meta = json.loads(raw)["metadata"]
        features, reported = features_from(raw, "legacy-2025", meta["http_status"])
        count = len(features)
        check(meta["http_status"] == 200 and count == item["record_count"] == meta["record_count"] and
              count < LIMIT and reported in (None, count), "Recuento legado incompatible")
        for event_id, updated in validate_features(features, window):
            key = f"{event_id}:{updated}"
            check(key not in pairs, f"Par legado duplicado {key}")
            pairs[key] = {k: item[k] for k in ("interval_start", "interval_end")}
        originals.append((window, raw, {"url": meta["url"], "requested_at": meta["requested_at"],
                         "received_at": meta["received_at"], "http_status": 200, "metadata_count": reported,
                         "archive_format": "legacy-2025", "record_count": count, "count_before": count,
                         "count_after": count, "legacy_manifest_sha256": digest(manifest.read_bytes())}))
    check(pairs == data["versions"], "El índice de versiones legado no coincide con los originales")
    if plan_path(root, 2025).exists():
        check(read_plan(root, 2025) == windows, "Plan 2025 distinto del legado")
    else:
        save_plan(root, 2025, windows)
    for window, raw, metadata in originals:
        path = storage(root, 2025, window)
        if path.exists():
            current, _, _ = read_archive(root, 2025, window)
            check(current["sha256"] == digest(raw), f"2025 contiene un archivo distinto en {window.key}")
        else:
            seal(root, 2025, window, raw, metadata)
    print(json.dumps({"legacy_year": 2025, "intervals": len(originals), "pairs": len(pairs)}, ensure_ascii=False))


def report(root, year, windows):
    records = 0
    pairs = set()
    completed = 0
    for window in windows:
        if storage(root, year, window).exists():
            metadata, _, keys = read_archive(root, year, window)
            records += metadata["record_count"]
            pairs.update(keys)
            completed += 1
    return {"year": year, "intervals_verified": completed, "intervals_planned": len(windows),
            "records": records, "distinct_pairs": len(pairs), "distinct_ids": len({event_id for event_id, _ in pairs})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "fetch", "verify", "migrate-2025"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--years", nargs="+", type=int, choices=YEARS, default=list(YEARS))
    parser.add_argument("--max-intervals", type=int)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    if args.action == "migrate-2025":
        if args.manifest is None:
            parser.error("migrate-2025 requiere --manifest")
        migrate_2025(args.directory, args.manifest)
        return
    remaining = args.max_intervals
    if remaining is not None and (remaining < 1 or args.action != "fetch"):
        parser.error("--max-intervals requiere fetch y un entero positivo")
    for year in sorted(set(args.years)):
        if args.action == "plan" and not plan_path(args.directory, year).exists():
            save_plan(args.directory, year, [part for month in months(year) for part in split(month)])
        windows = read_plan(args.directory, year)
        if args.action == "fetch":
            added = fetch(args.directory, year, windows, remaining)
            if remaining is not None:
                remaining -= added
        result = report(args.directory, year, windows)
        print(json.dumps(result), flush=True)
        if args.action == "verify" and result["intervals_verified"] != result["intervals_planned"]:
            raise SystemExit(f"Archivo incompleto en {year}")


if __name__ == "__main__":
    main()
