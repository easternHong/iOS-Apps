#!/usr/bin/env python3
"""Collect public Apple App Store customer reviews to mine user pain points and needs."""

from __future__ import annotations

import argparse
import sqlite3
import time
from datetime import datetime, timezone

from collect_charts import fetch_json
from init_db import DB_PATH


def sentiment_from_rating(rating: int) -> str:
    if rating <= 2:
        return "negative"
    if rating == 3:
        return "neutral"
    return "positive"


def fetch_reviews(country: str, app_id: str, pages: int = 1) -> list[dict]:
    rows: list[dict] = []
    for page in range(1, pages + 1):
        url = (
            f"https://itunes.apple.com/{country}/rss/customerreviews/"
            f"page={page}/id={app_id}/sortby=mostrecent/json"
        )
        try:
            payload = fetch_json(url, timeout=15, retries=2)
        except Exception as exc:
            print(f"  [WARN] reviews {country} app={app_id} page={page}: {exc}")
            break
        entries = payload.get("feed", {}).get("entry", [])
        if isinstance(entries, dict):
            entries = [entries]
        if not entries:
            break
        for entry in entries:
            # Skip metadata entry (no rating)
            rating_str = entry.get("im:rating", {}).get("label")
            if not rating_str:
                continue
            review_id = entry.get("id", {}).get("label")
            content = entry.get("content", {}).get("label", "").strip()
            if not review_id or not content:
                continue
            rating = int(rating_str)
            rows.append(
                {
                    "review_id": str(review_id),
                    "app_id": str(app_id),
                    "country": country,
                    "rating": rating,
                    "title": entry.get("title", {}).get("label", "").strip(),
                    "content": content,
                    "author": entry.get("author", {}).get("name", {}).get("label", ""),
                    "version": entry.get("im:version", {}).get("label", ""),
                    "updated_at": entry.get("updated", {}).get("label", ""),
                    "sentiment_hint": sentiment_from_rating(rating),
                }
            )
        time.sleep(0.3)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch App Store reviews for top non-game apps.")
    parser.add_argument("--country", default="us", help="Storefront code (default: us)")
    parser.add_argument("--app-ids", nargs="+", help="Specific app IDs to fetch")
    parser.add_argument("--top-n", type=int, default=10, help="Fetch reviews for top N non-game candidates")
    parser.add_argument("--pages", type=int, default=1, help="RSS pages per app (1 page ~= 50 reviews)")
    args = parser.parse_args()

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    collected_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    try:
        if args.app_ids:
            targets = [(aid, aid) for aid in args.app_ids]
        else:
            targets = conn.execute(
                """
                SELECT app_id, app_name
                FROM v_opportunity_candidates
                LIMIT ?
                """,
                (args.top_n,),
            ).fetchall()

        total_saved = 0
        for app_id, app_name in targets:
            reviews = fetch_reviews(args.country, app_id, pages=args.pages)
            for r in reviews:
                conn.execute(
                    """
                    INSERT INTO reviews (
                        review_id, app_id, country, rating, title, content,
                        author, version, updated_at, sentiment_hint, collected_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(review_id) DO UPDATE SET
                        rating = excluded.rating,
                        title = excluded.title,
                        content = excluded.content,
                        updated_at = excluded.updated_at,
                        sentiment_hint = excluded.sentiment_hint,
                        collected_at = excluded.collected_at
                    """,
                    (
                        r["review_id"],
                        r["app_id"],
                        r["country"],
                        r["rating"],
                        r["title"],
                        r["content"],
                        r["author"],
                        r["version"],
                        r["updated_at"],
                        r["sentiment_hint"],
                        collected_at,
                    ),
                )
                total_saved += 1
            neg_count = sum(1 for r in reviews if r["rating"] <= 2)
            print(f"[{args.country.upper()}] {app_name} ({app_id}): {len(reviews)} reviews ({neg_count} negative)")
            conn.commit()
    finally:
        conn.close()

    print(f"[DONE] Saved/updated {total_saved} reviews.")


if __name__ == "__main__":
    main()
