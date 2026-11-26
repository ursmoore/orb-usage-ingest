TBD

Events are dated February 2026, which is outside the account’s grace period. A normal ingest returns a 400, so the script ingests them through a backfill.
Re-running creates a new backfill with replace_existing_events=true, which deprecates the previous run’s events. Only the latest run’s events are active.
One row (8.90E+08) had a transaction ID corrupted by spreadsheet scientific notation, so it was skipped.
