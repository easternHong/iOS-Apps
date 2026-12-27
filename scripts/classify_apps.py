#!/usr/bin/env python3
"""Classify apps into up to 5 specific business sub-category tags.

Tags are stored in `app_business_tags` (source='auto'). Manual tags
(source='manual') are preserved across re-runs.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from init_db import DB_PATH

ROOT = Path(__file__).resolve().parent.parent
TAGS_CONFIG_PATH = ROOT / "config" / "business_tags.json"

GENRE_FALLBACK = {
    "Utilities": "实用小工具/订阅",
    "Productivity": "笔记/待办/日程",
    "Business": "B2B/专业垂直",
    "Finance": "记账/预算/AA",
    "Photo & Video": "视频/图片编辑",
    "Social Networking": "社交/约会",
    "Lifestyle": "社交/约会",
    "Entertainment": "影音/流媒体",
    "Education": "教育/语言学习",
}


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS app_business_tags (
            app_id      TEXT NOT NULL,
            tag         TEXT NOT NULL,
            confidence  REAL NOT NULL DEFAULT 1.0,
            source      TEXT NOT NULL DEFAULT 'auto',
            updated_at  TEXT NOT NULL,
            PRIMARY KEY (app_id, tag),
            FOREIGN KEY (app_id) REFERENCES apps(app_id) ON DELETE CASCADE
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_app_business_tags_tag ON app_business_tags(tag);")


import re


def keyword_matches(keyword: str, text_lower: str) -> bool:
    kw = keyword.lower().strip()
    if not kw:
        return False
    # Use word boundaries for pure ASCII words/phrases to avoid false positives (e.g. 'eth' in 'method', 'irs' in 'first')
    if kw.isascii():
        return re.search(rf"\b{re.escape(kw)}\b", text_lower) is not None
    return kw in text_lower


def score_app(
    name: str,
    description: str,
    primary_genre: str,
    tag_defs: list[dict],
    max_tags: int = 5,
) -> list[tuple[str, float]]:
    name_l = (name or "").lower()
    desc_l = (description or "").lower()

    scored: list[tuple[str, float]] = []
    for item in tag_defs:
        tag = item["tag"]
        name_hits = sum(1 for kw in item.get("name_keywords", []) if keyword_matches(kw, name_l))
        desc_hits = sum(1 for kw in item.get("desc_keywords", []) if keyword_matches(kw, desc_l))
        score = name_hits * 3.0 + min(desc_hits, 4) * 1.0
        if score > 0:
            scored.append((tag, round(score, 2)))

    scored.sort(key=lambda x: (-x[1], x[0]))

    if not scored:
        fallback = GENRE_FALLBACK.get(primary_genre or "", primary_genre or "其他")
        return [(fallback, 0.5)]

    return scored[:max_tags]


def classify_all(db_path: Path = DB_PATH) -> None:
    cfg = json.loads(TAGS_CONFIG_PATH.read_text(encoding="utf-8"))
    tag_defs = cfg["tags"]
    max_tags = int(cfg.get("max_tags_per_app", 5))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        ensure_table(conn)
        apps = conn.execute(
            "SELECT app_id, name, description, primary_genre FROM apps WHERE is_game = 0"
        ).fetchall()

        conn.execute("DELETE FROM app_business_tags WHERE source = 'auto'")

        total_links = 0
        for app_id, name, desc, genre in apps:
            manual_tags = {
                r[0]
                for r in conn.execute(
                    "SELECT tag FROM app_business_tags WHERE app_id = ? AND source = 'manual'",
                    (app_id,),
                ).fetchall()
            }
            remaining = max(0, max_tags - len(manual_tags))
            if remaining == 0:
                continue

            picks = score_app(name, desc or "", genre or "", tag_defs, max_tags=max_tags)
            added = 0
            for tag, conf in picks:
                if tag in manual_tags:
                    continue
                conn.execute(
                    """
                    INSERT OR REPLACE INTO app_business_tags (app_id, tag, confidence, source, updated_at)
                    VALUES (?, ?, ?, 'auto', ?)
                    """,
                    (app_id, tag, conf, now),
                )
                total_links += 1
                added += 1
                if added >= remaining:
                    break

        conn.commit()
    finally:
        conn.close()

    print(f"[OK] Classified {len(apps)} non-game apps -> {total_links} business tag links (max {max_tags}/app).")


if __name__ == "__main__":
    classify_all()
