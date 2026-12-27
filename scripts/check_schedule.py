#!/usr/bin/env python3
"""Check whether today's scheduled snapshot should run.

Policy:
- First 5 snapshots (snapshot_count < 5): run every 2 days.
- Once 5 snapshots are recorded (snapshot_count >= 5): run every 7 days (weekly).
- If DB has no snapshots yet: run immediately.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone

from init_db import DB_PATH


def evaluate_schedule(today_str: str | None = None) -> tuple[bool, str]:
    today = (
        datetime.strptime(today_str, "%Y-%m-%d").date()
        if today_str
        else datetime.now(timezone.utc).date()
    )

    if not DB_PATH.exists():
        return True, "Database does not exist yet; run initial snapshot."

    conn = sqlite3.connect(DB_PATH)
    try:
        count, last_date_str = conn.execute(
            "SELECT COUNT(DISTINCT snapshot_date), MAX(snapshot_date) FROM rank_snapshots"
        ).fetchone()
    finally:
        conn.close()

    if not count or not last_date_str:
        return True, "No snapshots recorded yet; run initial snapshot."

    last_date = datetime.strptime(last_date_str, "%Y-%m-%d").date()
    days_since = (today - last_date).days
    required_days = 2 if count < 5 else 7
    mode = "bootstrap (every 2 days)" if count < 5 else "steady-state (weekly)"

    should_run = days_since >= required_days
    reason = (
        f"snapshots={count}, last={last_date_str}, days_since={days_since}, "
        f"mode={mode}, required_interval={required_days}d -> "
        f"{'RUN' if should_run else 'SKIP'}"
    )
    return should_run, reason


def main() -> None:
    should_run, reason = evaluate_schedule()
    print(f"[SCHEDULE] {reason}")

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as f:
            f.write(f"should_run={'true' if should_run else 'false'}\n")
            f.write(f"reason={reason}\n")


if __name__ == "__main__":
    main()
