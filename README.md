# Orb usage ingestion

Reads sample usage events from `usage.tsv`, cleans them, and sends them to Orb
with the official Python SDK (`orb-billing`).

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export ORB_API_KEY="<your Orb test-mode API key>"

python ingest.py --dry-run   # print events, send nothing
python ingest.py --limit 1   # send one event (smoke test)
python ingest.py             # send everything
```

Python 3.9+ (developed on 3.11). The script exits non-zero if Orb rejects any event.

## What it does

One event per CSV row, sent through an Orb backfill:

| Orb field | Source |
| --- | --- |
| `event_name` | `transfer` |
| `idempotency_key` | `transaction_id` |
| `external_customer_id` | `account_id` |
| `timestamp` | `2026-02-01T00:00:00Z` |
| `properties` | `account_type`, `bank_id`, `standard`, `sameday` |

**Why a backfill:** the events are from February 2026, outside the account's grace
period, so a normal ingest returns a 400 asking for a backfill. The script creates
a backfill for February, ingests into it in batches, then closes it (events become
visible on close).

## Data decisions

- **Timestamp:** the CSV only has a month, so every event gets the start of it.
- **Corrupted ID:** `8.90E+08` (oscorp) was mangled by a spreadsheet and can't be
  recovered. The row is skipped and reported rather than guessed.
- **Thousands separators** (`1,290`) are converted to integers.
- **Blank counts** are omitted, not turned into `0`. Real zeros are kept.
- Duplicate IDs and rows with no counts are skipped too (none in this data).

## Re-running

Each run creates a backfill that replaces the previous events for the period.
Replaced events stay in Orb's Events list as `deprecated`; only the latest run's
events are `active`. Set the UI date range to February 2026 to see them (the
default "last day" filter hides them).

## Notes

- Cleaning and delivery share one script on purpose, since the data is small and
  `--dry-run` shows the payload before sending. At scale I would split them.
- Next steps: derive the backfill window from the `month` column, avoid closing
  the backfill after a failed run, and add unit tests.
- I used an AI assistant (Claude) for SDK details, a first draft of the script and
  debugging, and ran and tested everything against the Orb sandbox myself.
