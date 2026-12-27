#!/usr/bin/env python3
"""Initialize the SQLite database and seed markets/categories from config/markets.json."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "markets.json"
SCHEMA_PATH = ROOT / "db" / "schema.sql"
DB_PATH = ROOT / "db" / "ios_apps.db"


def init_db(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(schema_sql)

        for m in config["markets"]:
            conn.execute(
                """
                INSERT INTO markets (country, name, name_zh, region_group, currency, wtp_tier, rationale)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(country) DO UPDATE SET
                    name = excluded.name,
                    name_zh = excluded.name_zh,
                    region_group = excluded.region_group,
                    currency = excluded.currency,
                    wtp_tier = excluded.wtp_tier,
                    rationale = excluded.rationale
                """,
                (
                    m["country"],
                    m["name"],
                    m["name_zh"],
                    m["region_group"],
                    m["currency"],
                    m["wtp_tier"],
                    m.get("rationale", ""),
                ),
            )

        for c in config["categories"]:
            conn.execute(
                """
                INSERT INTO categories (genre_id, name, name_zh, track_group, notes)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(genre_id) DO UPDATE SET
                    name = excluded.name,
                    name_zh = excluded.name_zh,
                    track_group = excluded.track_group,
                    notes = excluded.notes
                """,
                (
                    str(c["genre_id"]),
                    c["name"],
                    c["name_zh"],
                    c["track_group"],
                    c.get("notes", ""),
                ),
            )

        conn.commit()
    finally:
        conn.close()

    print(f"[OK] Initialized database at {db_path}")
    print(f"     Markets seeded: {len(config['markets'])}, Categories seeded: {len(config['categories'])}")


if __name__ == "__main__":
    init_db()
