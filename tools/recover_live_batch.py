"""Capture, recover or verify the first live batch from the November 30 EC2 run."""

import argparse
import asyncio
import base64
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

sys.path.insert(0, "/app/src")
from aiokafka import AIOKafkaConsumer, TopicPartition  # noqa: E402
from geography import CountryCatalog  # noqa: E402
from message_contract import ORIGINALS, original_for, validate_envelope  # noqa: E402
from persistence import connect, persist_live_event  # noqa: E402


TOPIC = "observatorio-usgs-live"
PARTITION = 0
BATCH_SIZE = 274
MISSING_IDS = 255
LATER_IDS = 19
RUN_ID = "run-cd2b302cdc824c85a0846139844051cd"
ORIGINAL = ORIGINALS / RUN_ID / "response.json"
LIVE = "source = 'usgs' AND load_type = 'live_feed' AND NOT is_synthetic"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


async def capture():
    records = []
    partition = TopicPartition(TOPIC, PARTITION)
    async with AIOKafkaConsumer(
        bootstrap_servers=os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092"),
        group_id=None,
        enable_auto_commit=False,
    ) as reader:
        reader.assign([partition])
        start = (await reader.beginning_offsets([partition]))[partition]
        end = (await reader.end_offsets([partition]))[partition]
        require(start == 0 and end >= BATCH_SIZE, f"Kafka has offsets [{start}, {end})")
        reader.seek(partition, 0)
        while len(records) < BATCH_SIZE:
            batch = await reader.getmany(partition, timeout_ms=1000, max_records=BATCH_SIZE - len(records))
            for message in batch.get(partition, []):
                require(message.offset == len(records), f"Unexpected Kafka offset {message.offset}")
                require(not message.headers, f"Unexpected headers at offset {message.offset}")
                records.append({
                    "offset": message.offset,
                    "timestamp": message.timestamp,
                    "timestamp_type": message.timestamp_type,
                    "key_base64": base64.b64encode(message.key).decode("ascii"),
                    "value_base64": base64.b64encode(message.value).decode("ascii"),
                })
    return {"topic": TOPIC, "partition": PARTITION, "records": records}


def load_batch(archive):
    require((archive["topic"], archive["partition"]) == (TOPIC, PARTITION), "Unexpected topic or partition")
    records = archive["records"]
    require([record["offset"] for record in records] == list(range(BATCH_SIZE)), "Expected offsets 0–273")
    payloads = {}
    response_ids = set()
    for record in records:
        offset = record["offset"]
        message = json.loads(base64.b64decode(record["value_base64"], validate=True))
        reason = validate_envelope(message, TOPIC, TOPIC, "observatorio-usgs-replay")
        require(reason is None, f"Invalid envelope at {offset}: {reason}")
        event_id = message["event_id"]
        require(base64.b64decode(record["key_base64"], validate=True) == event_id.encode(), f"Key mismatch at {offset}")
        require(event_id not in payloads, f"Duplicate ID at {offset}: {event_id}")
        provenance = message["provenance"]
        require(message["run_id"] == RUN_ID and provenance.get("load_type") == "live_feed", f"Unexpected run at {offset}")
        require(provenance.get("original_reference") == str(ORIGINAL) and "original" not in provenance,
                f"Unexpected original reference at {offset}")
        provenance["original"] = original_for(message)
        response_ids.add(provenance["source_response_id"])
        payloads[event_id] = message
    require(len(response_ids) == 1, "Expected one source response")
    return payloads


def snapshot(cursor, ids):
    cursor.execute(f"SELECT count(*), count(DISTINCT event_id) FROM event_version WHERE {LIVE}")
    versions_total, ids_total = cursor.fetchone()
    cursor.execute(f"SELECT count(*) FROM event_current WHERE {LIVE}")
    current_total = cursor.fetchone()[0]
    cursor.execute("SELECT count(*) FROM quarantine_record")
    quarantine = cursor.fetchone()[0]
    cursor.execute("""
        SELECT event_id, updated, event_version_id, run_id, source_response_id, source, load_type, is_synthetic
        FROM event_version WHERE event_id = ANY(%s)
    """, (ids,))
    versions = {(event_id, updated): tuple(row) for event_id, updated, *row in cursor}
    cursor.execute("""
        SELECT event_id, event_version_id, current_updated, event_time, source, load_type, is_synthetic
        FROM event_current WHERE event_id = ANY(%s)
    """, (ids,))
    current = {event_id: tuple(row) for event_id, *row in cursor}
    totals = {"versions": versions_total, "ids": ids_total, "current": current_total, "quarantine": quarantine}
    return totals, versions, current


def verify_complete(payloads, versions, current):
    require(current.keys() == payloads.keys(), "Missing target IDs in event_current")
    newest = {}
    for (event_id, updated), row in versions.items():
        if row[3:] == ("usgs", "live_feed", False) and updated > newest.get(event_id, (-1, None))[0]:
            newest[event_id] = (updated, row[0])
    for event_id, message in payloads.items():
        pair = (event_id, message["updated"])
        stored = versions.get(pair)
        require(stored and stored[1:] == (RUN_ID, message["provenance"]["source_response_id"], "usgs", "live_feed", False),
                f"Missing or misattributed version {pair}")
        version_id, updated, _, *origin = current[event_id]
        require(tuple(origin) == ("usgs", "live_feed", False) and (updated, version_id) == newest[event_id],
                f"Incorrect current revision for {event_id}")


def recover_or_verify(action, payloads):
    ids = list(payloads)
    pairs = {(event_id, message["updated"]) for event_id, message in payloads.items()}
    report = {"run_id": RUN_ID, "offset_range": [0, BATCH_SIZE - 1]}
    with connect() as connection, connection.cursor() as cursor:
        mode = "READ ONLY" if action == "verify" else "READ WRITE"
        cursor.execute(f"SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, {mode}")
        cursor.execute("SET LOCAL lock_timeout = '4s'")
        cursor.execute("SET LOCAL statement_timeout = '30s'")
        before, versions, current = snapshot(cursor, ids)
        if action == "verify" or pairs <= versions.keys():
            verify_complete(payloads, versions, current)
            report.update(status="verified" if action == "verify" else "already_recovered", after=before,
                          versions_added=0, ids_added=0, pairs_verified=len(pairs))
            return report, current

        require(not pairs & versions.keys(), "Unexpected partial recovery or existing target versions")
        require(len(current) == LATER_IDS, f"Expected {LATER_IDS} current revisions, got {len(current)}")
        absent = payloads.keys() - current.keys()
        require(len(absent) == MISSING_IDS, f"Expected {MISSING_IDS} absent IDs, got {len(absent)}")
        require(all(event_id not in absent for event_id, _ in versions), "An absent ID already has stored revisions")
        for event_id, (_, updated, _, *origin) in current.items():
            require(tuple(origin) == ("usgs", "live_feed", False) and updated > payloads[event_id]["updated"],
                    f"Expected a newer live version for {event_id}")

        catalog = CountryCatalog()
        for message in payloads.values():
            longitude, latitude, *_ = message["event"]["geometry"]["coordinates"]
            status = persist_live_event(connection, message, catalog.assign(float(longitude), float(latitude)), commit=False)
            require(status == "accepted", f"Unexpected persistence result for {message['event_id']}: {status}")

        after, final_versions, final_current = snapshot(cursor, ids)
        verify_complete(payloads, final_versions, final_current)
        require(versions.items() <= final_versions.items(), "Existing revisions changed")
        require(current.items() <= final_current.items(), "A current revision changed for one of the 19 existing IDs")
        require(all(final_current[event_id][1] == payloads[event_id]["updated"] for event_id in absent),
                "A recovered ID has the wrong current revision")
        require(after == {"versions": before["versions"] + BATCH_SIZE, "ids": before["ids"] + MISSING_IDS,
                          "current": before["current"] + MISSING_IDS, "quarantine": before["quarantine"]},
                f"Unexpected database delta: {before} -> {after}")
        report.update(status="applied", before=before, after=after, pairs_verified=len(pairs),
                      versions_added=BATCH_SIZE, ids_added=len(absent), current_revisions_preserved=len(current))
    return report, final_current


def check_api(base_url, current):
    def get(path):
        with urlopen(f"{base_url.rstrip('/')}{path}", timeout=10) as response:
            return json.load(response)

    health = get("/api/salud")
    require(health["state"] == "ready", "API is unhealthy")
    times = [datetime.fromtimestamp(row[2] / 1000, timezone.utc) for row in current.values()]
    start = min(times) - timedelta(days=1)
    end = max(times) + timedelta(days=1)
    params = {"mode": "live", "start": start.isoformat(), "end": end.isoformat(), "page_size": 5000}
    events = get(f"/api/eventos?{urlencode(params)}")
    require(not events["metadata"]["truncated"], "API returned a truncated window")
    api_revisions = {feature["id"]: feature["properties"]["updated"] for feature in events["features"]}
    require(all(api_revisions.get(event_id) == row[1] for event_id, row in current.items()),
            "API current revisions differ from the database snapshot")
    return {"health": health["state"], "quarantine_trace": health["trace"]["quarantined"],
            "ids_matched": len(current), "window_total": events["metadata"]["total"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "apply", "verify"))
    parser.add_argument("--api-url", help="Also compare current revisions with the API in verify mode")
    args = parser.parse_args()
    if args.api_url and args.action != "verify":
        parser.error("--api-url requires verify")
    if args.action == "capture":
        archive = asyncio.run(asyncio.wait_for(capture(), timeout=25))
        load_batch(archive)
        print(json.dumps(archive, separators=(",", ":")))
        return
    payloads = load_batch(json.load(sys.stdin))
    report, current = recover_or_verify(args.action, payloads)
    if args.api_url:
        report["api"] = check_api(args.api_url, current)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
