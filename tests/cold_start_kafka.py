"""Publish before a fresh consumer group starts, then verify its first records."""
import asyncio
import json
import sys
from uuid import uuid4

from aiokafka import AIOKafkaProducer

sys.path.insert(0, "/app/src")
from main import BOOTSTRAP, TOPIC, make_consumer  # noqa: E402


async def check() -> None:
    group = f"observatorio-cold-start-{uuid4().hex}"
    marker = uuid4().hex
    producer = AIOKafkaProducer(bootstrap_servers=BOOTSTRAP)
    await producer.start()
    try:
        for index in range(2):
            await producer.send_and_wait(TOPIC, json.dumps({"marker": marker, "index": index}).encode())
    finally:
        await producer.stop()

    # The group has no committed offsets. Both writes precede its creation.
    consumer = make_consumer(group_id=group, topics=(TOPIC,))
    await consumer.start()
    seen = set()
    try:
        deadline = asyncio.get_running_loop().time() + 20
        while len(seen) < 2 and asyncio.get_running_loop().time() < deadline:
            batches = await consumer.getmany(timeout_ms=1000)
            for messages in batches.values():
                for message in messages:
                    try:
                        payload = json.loads(message.value)
                    except (ValueError, UnicodeDecodeError):
                        continue
                    if payload.get("marker") == marker:
                        seen.add(payload["index"])
        assert seen == {0, 1}, f"pre-start messages not recovered: {seen}"
        print(json.dumps({"result": "passed", "messages_before_start": len(seen), "group": group}))
    finally:
        await consumer.stop()


if __name__ == "__main__":
    asyncio.run(check())
