# Orb usage ingestion

Reads sample usage events from `usage.tsv`, cleans them, and sends them to Orb's
ingestion API using the official Python SDK (`orb-billing`).

## Setup

Requires Python 3.9+ (developed on 3.11).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export ORB_API_KEY="<your Orb test-mode API key>"
```

The API key is read from the environment and is never stored in the repo.

## Usage

```bash
python ingest.py --dry-run      # build and print events, send nothing
python ingest.py --limit 1      # send only the first event (smoke test)
python ingest.py                # send everything
python ingest.py other.tsv      # use a different input file
```

The script exits with a non-zero status if Orb rejects any event.

## How it works

1. **Clean:** each row of `usage.tsv` becomes one Orb event (details below).
2. **Create a backfill** covering February 2026.
3. **Ingest** the events into that backfill in batches of 100.
4. **Close the backfill**, which is when Orb makes the events visible.

### Event shape

One event per CSV row:

| Orb field | Source |
| --- | --- |
| `event_name` | `transfer` (constant) |
| `idempotency_key` | `transaction_id` |
| `external_customer_id` | `account_id` |
| `timestamp` | `2026-02-01T00:00:00Z` (see below) |
| `properties` | `account_type`, `bank_id`, `standard`, `sameday` |

`standard` and `sameday` are the transfer counts per type. They are sent as numbers,
so a billable metric can sum each one separately.

## Decisions and data issues

- **Why a backfill?** The events are dated February 2026, which is older than the
  account's grace period. A normal `POST /ingest` returns a 400 asking for a backfill
  ("Event timestamp ... must be later than ... based on account grace period"), so
  the script ingests through Orb's backfill API instead.
- **Timestamp:** the CSV only has a month (`02-2026`), not a time. Every event is
  stamped with the start of that month. The backfill window is Feb 1 (inclusive)
  to Mar 1 (exclusive).
- **Corrupted transaction ID:** one row (`oscorp`, `8.90E+08`) has an ID that was
  turned into scientific notation by a spreadsheet. The original value cannot be
  recovered, and using it would risk a bad idempotency key, so the row is skipped
  and reported in the output.
- **Thousands separators:** values such as `1,290` and `23,980` are converted to
  plain integers.
- **Blank counts:** many rows leave `standard` or `sameday` empty. A blank is
  treated as "no value" and the property is omitted, rather than assumed to be `0`.
  Explicit zeros in the data are kept as `0`.
- **Defensive checks:** rows with a duplicate `transaction_id`, or with both counts
  blank, are skipped and reported. Neither occurs in the sample data.

## Re-running

Backfills use `replace_existing_events=true` (Orb's default), so running the script
again creates a new backfill that replaces the earlier events for the period.

Replaced events are not removed from the Events list. They stay with the status
`deprecated`, and only the latest run's events are `active`. In the Orb UI, set the
date range to cover February 2026 (the default "last day" filter hides these events)
and check the `status` column, or export the CSV and filter on `active`.

I checked this in the sandbox with a single-event run: after it, only that event
was `active` and the earlier runs' events were `deprecated`.

## Limitations

- The timestamp and backfill window are hard-coded to February 2026 rather than
  derived from the `month` column.
- If an error happens mid-run, the backfill is still closed so it does not stay
  pending. With replacement enabled, a partial run would therefore replace the
  previous events with only what was sent. A production version should handle this
  more carefully (for example by reverting the backfill on failure).
- Cleaning and delivery live in one script. They are separate functions
  (`build_events` vs. `ingest_batch` / `main`), and `--dry-run` shows the payload
  before anything is sent.
