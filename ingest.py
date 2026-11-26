import argparse
import csv
import os

from orb import Orb

# The CSV only has a month ("02-2026"), so every event gets the start of that month.
TIMESTAMP = "2026-02-01T00:00:00Z"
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("file", nargs="?", default="usage.tsv")
    parser.add_argument("--dry-run", action="store_true", help="build events, don't send")
    args = parser.parse_args()

    events, skipped = build_events(args.file)
    print(f"{len(events)} events built, {len(skipped)} skipped")
    for txn, reason in skipped:
        print(f"  skipped {txn}: {reason}")

    if args.dry_run:
        for e in events[:3]:
            print(e)
        return

    client = Orb(api_key=os.environ["ORB_API_KEY"])
    total_failed = 0
    for i in range(0, len(events), BATCH_SIZE):
        batch = events[i:i + BATCH_SIZE]
        resp = client.events.ingest(events=batch)
        failed = resp.validation_failed
        total_failed += len(failed)
        print(f"batch {i // BATCH_SIZE + 1}: sent {len(batch)}, validation failures {len(failed)}")
        for item in failed:
            print("  ", item)
    print(f"done. total validation failures: {total_failed}")


if __name__ == "__main__":
    main()
