import argparse
import csv
import os
import sys

import orb
from orb import Orb

# The CSV only has a month ("02-2026"), so every event gets the start of that month.
TIMESTAMP = "2026-02-01T00:00:00Z"

# Orb rejects events older than the account's grace period unless they are ingested
# through a backfill. The window covers February 2026 (start inclusive, end exclusive).
BACKFILL_START = "2026-02-01T00:00:00Z"
BACKFILL_END = "2026-03-01T00:00:00Z"

BATCH_SIZE = 100


def to_int(value):
    """'1,290' -> 1290, '' -> None."""
    value = (value or "").strip().replace(",", "")
    return int(value) if value else None


def build_events(path):
    events, skipped, seen = [], [], set()
    with open(path, newline="") as f:
        header = f.readline()
        f.seek(0)
        delimiter = "\t" if "\t" in header else ","
        for row in csv.DictReader(f, delimiter=delimiter):
            txn = row["transaction_id"].strip()

            # Excel turned this id into scientific notation; the original is unrecoverable.
            if "E+" in txn.upper():
                skipped.append((txn, "corrupted transaction_id"))
                continue
            if txn in seen:
                skipped.append((txn, "duplicate transaction_id"))
                continue
            seen.add(txn)

            standard, sameday = to_int(row["standard"]), to_int(row["sameday"])
            if standard is None and sameday is None:
                skipped.append((txn, "no usage values"))
                continue

            properties = {
                "account_type": row["account_type"].strip(),
                "bank_id": row["bank_id"].strip(),
            }
            if standard is not None:
                properties["standard"] = standard
            if sameday is not None:
                properties["sameday"] = sameday

            events.append({
                "idempotency_key": txn,
                "external_customer_id": row["account_id"].strip(),
                "event_name": "transfer",
                "timestamp": TIMESTAMP,
                "properties": properties,
            })
    return events, skipped


def as_dict(item):
    return item if isinstance(item, dict) else item.model_dump()


def ingest_batch(client, batch, backfill_id):
    """Send one batch; return the list of events Orb rejected."""
    try:
        resp = client.events.ingest(events=batch, backfill_id=backfill_id)
        return [as_dict(x) for x in resp.validation_failed]
    except orb.BadRequestError as err:
        # The API answers 400 when events fail validation; the details are in the body.
        body = err.body if isinstance(err.body, dict) else {}
        failed = body.get("validation_failed")
        if not failed:
            raise
        return [as_dict(x) for x in failed]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("file", nargs="?", default="usage.tsv")
    parser.add_argument("--dry-run", action="store_true", help="build events, don't send")
    parser.add_argument("--limit", type=int, help="only send the first N events (for testing)")
    args = parser.parse_args()

    events, skipped = build_events(args.file)
    if args.limit is not None:
        events = events[:args.limit]
    print(f"{len(events)} events built, {len(skipped)} skipped")
    for txn, reason in skipped:
        print(f"  skipped {txn}: {reason}")

    if args.dry_run:
        for e in events[:3]:
            print(e)
        return

    client = Orb(api_key=os.environ["ORB_API_KEY"])

    backfill = client.events.backfills.create(
        timeframe_start=BACKFILL_START,
        timeframe_end=BACKFILL_END,
    )
    print(f"created backfill {backfill.id} (status: {backfill.status})")

    failed_total = []
    try:
        for i in range(0, len(events), BATCH_SIZE):
            batch = events[i:i + BATCH_SIZE]
            failed = ingest_batch(client, batch, backfill.id)
            failed_total.extend(failed)
            print(f"batch {i // BATCH_SIZE + 1}: sent {len(batch)}, validation failures {len(failed)}")
            for item in failed[:5]:
                print("  ", item.get("idempotency_key"), item.get("validation_errors"))
    finally:
        # Backfilled events only become visible once the backfill is closed. Closing in
        # `finally` also avoids leaving a pending backfill that blocks the next run.
        closed = client.events.backfills.close(backfill.id)
        print(f"closed backfill {closed.id} (status: {closed.status})")

    print(f"done. total validation failures: {len(failed_total)}")
    if failed_total:
        sys.exit(1)


if __name__ == "__main__":
    main()
