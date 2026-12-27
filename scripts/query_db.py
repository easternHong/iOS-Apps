#!/usr/bin/env python3
"""Quick CLI queries against db/ios_apps.db."""

from __future__ import annotations

import argparse
import sqlite3

from export_reports import is_big_company, load_big_company_filter
from init_db import DB_PATH


def cmd_summary(conn: sqlite3.Connection) -> None:
    tables = [
        "markets",
        "categories",
        "apps",
        "app_market_metrics",
        "rank_snapshots",
        "revenue_estimates",
        "reviews",
        "user_needs",
        "market_notes",
        "investment_directions",
    ]
    print("=== Database Summary ===")
    for t in tables:
        cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  {t:<24} {cnt:>6}")


def cmd_top(conn: sqlite3.Connection, country: str, genre: str, limit: int) -> None:
    rows = conn.execute(
        """
        SELECT rank, app_name, primary_genre, is_game, average_rating, rating_count, price_display
        FROM v_latest_rankings
        WHERE country = ? AND genre_id = ?
        ORDER BY rank ASC
        LIMIT ?
        """,
        (country.lower(), genre, limit),
    ).fetchall()
    print(f"=== Top Grossing: {country.upper()} | genre={genre} ===")
    for rank, name, cat, is_game, rating, rcnt, price in rows:
        tag = "[Game]" if is_game else "[App]"
        r_str = f"{rating:.2f}" if rating is not None else "-"
        print(f"  #{rank:<2} {tag:<6} {name} | {cat} | rating={r_str} ({rcnt or 0}) | {price or '-'}")


def cmd_pain(
    conn: sqlite3.Connection,
    max_rating: float,
    min_markets: int,
    limit: int,
    include_big: bool = False,
) -> None:
    patterns, blocklist = load_big_company_filter()
    rows = conn.execute(
        """
        SELECT app_id, app_name, developer, primary_genre, market_count, markets, best_rank, avg_rating, max_rating_count
        FROM v_opportunity_candidates
        WHERE avg_rating IS NOT NULL AND avg_rating <= ? AND market_count >= ?
        ORDER BY avg_rating ASC, best_rank ASC
        """,
        (max_rating, min_markets),
    ).fetchall()
    if not include_big:
        rows = [r for r in rows if not is_big_company(str(r[0]), r[2], patterns, blocklist)]
    rows = rows[:limit]
    label = "ALL non-game" if include_big else "SME only"
    print(f"=== Pain Candidates ({label}, avg_rating <= {max_rating}, markets >= {min_markets}) ===")
    for _, name, dev, cat, mcnt, mkts, best_r, avg_rt, max_rc in rows:
        print(f"  #{best_r:<2} {name} ({dev or '-'}) | {cat} | {mkts} ({mcnt}) | rating={avg_rt:.2f} | reviews={max_rc or 0}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Query the iOS Apps research database.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("summary")

    p_top = sub.add_parser("top")
    p_top.add_argument("--country", default="us")
    p_top.add_argument("--genre", default="all")
    p_top.add_argument("--limit", type=int, default=15)

    p_pain = sub.add_parser("pain")
    p_pain.add_argument("--max-rating", type=float, default=4.3)
    p_pain.add_argument("--min-markets", type=int, default=2)
    p_pain.add_argument("--limit", type=int, default=15)
    p_pain.add_argument("--include-big", action="store_true", help="Include big-company apps")

    args = parser.parse_args()
    conn = sqlite3.connect(DB_PATH)
    try:
        if args.cmd == "summary":
            cmd_summary(conn)
        elif args.cmd == "top":
            cmd_top(conn, args.country, args.genre, args.limit)
        elif args.cmd == "pain":
            cmd_pain(conn, args.max_rating, args.min_markets, args.limit, args.include_big)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
