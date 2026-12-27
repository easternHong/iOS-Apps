#!/usr/bin/env python3
"""Collect iOS App Store Top Grossing charts and metadata into SQLite."""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from init_db import DB_PATH, CONFIG_PATH, init_db

USER_AGENT = "iOS-Apps-Research/1.0 (+https://github.com/easternHong/iOS-Apps)"


def fetch_json(url: str, timeout: int = 20, retries: int = 3) -> dict[str, Any]:
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(1.5 * attempt)
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def fetch_top_grossing(country: str, genre_id: str, limit: int) -> list[dict[str, Any]]:
    if genre_id == "all":
        url = f"https://itunes.apple.com/{country}/rss/topgrossingapplications/limit={limit}/json"
    else:
        url = f"https://itunes.apple.com/{country}/rss/topgrossingapplications/limit={limit}/genre={genre_id}/json"
    payload = fetch_json(url)
    entries = payload.get("feed", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    results: list[dict[str, Any]] = []
    for idx, entry in enumerate(entries, start=1):
        app_id = entry.get("id", {}).get("attributes", {}).get("im:id")
        if not app_id:
            continue
        title = entry.get("im:name", {}).get("label") or entry.get("title", {}).get("label", "")
        category = entry.get("category", {}).get("attributes", {}).get("label", "")
        artist = entry.get("im:artist", {}).get("label", "")
        link = ""
        raw_link = entry.get("link")
        if isinstance(raw_link, dict):
            link = raw_link.get("attributes", {}).get("href", "")
        elif isinstance(raw_link, list) and raw_link:
            link = raw_link[0].get("attributes", {}).get("href", "")
        results.append(
            {
                "rank": idx,
                "app_id": str(app_id),
                "title": title,
                "category": category,
                "artist": artist,
                "link": link,
            }
        )
    return results


def lookup_apps(country: str, app_ids: list[str]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    unique_ids = sorted(set(app_ids))
    chunk_size = 100
    for i in range(0, len(unique_ids), chunk_size):
        chunk = unique_ids[i : i + chunk_size]
        url = f"https://itunes.apple.com/lookup?id={','.join(chunk)}&country={country}"
        try:
            payload = fetch_json(url)
        except Exception as exc:
            print(f"  [WARN] Lookup failed for {country} chunk {i}: {exc}")
            continue
        for item in payload.get("results", []):
            track_id = item.get("trackId")
            if track_id:
                found[str(track_id)] = item
        time.sleep(0.25)
    return found


def is_game_genre(genre_name: str | None, genre_id: str | None) -> int:
    if str(genre_id or "") == "6014":
        return 1
    if genre_name and "game" in genre_name.lower():
        return 1
    return 0


def collect(
    countries: list[str] | None = None,
    genre_ids: list[str] | None = None,
    limit: int | None = None,
    sleep_sec: float = 0.35,
) -> None:
    if not DB_PATH.exists():
        init_db(DB_PATH)

    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    target_countries = countries or [m["country"] for m in config["markets"]]
    target_genres = genre_ids or [str(c["genre_id"]) for c in config["categories"]]
    chart_limit = limit or int(config.get("default_limit", 25))

    now = datetime.now(timezone.utc)
    snapshot_date = now.strftime("%Y-%m-%d")
    collected_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")

    total_rows = 0
    errors = 0

    try:
        for country in target_countries:
            country_entries: dict[str, list[dict[str, Any]]] = {}
            country_app_ids: set[str] = set()
            fallback_meta: dict[str, dict[str, Any]] = {}

            for genre_id in target_genres:
                try:
                    entries = fetch_top_grossing(country, genre_id, chart_limit)
                    country_entries[genre_id] = entries
                    for e in entries:
                        country_app_ids.add(e["app_id"])
                        fallback_meta.setdefault(e["app_id"], e)
                    print(f"[{country.upper()} | genre={genre_id}] fetched {len(entries)} apps")
                except Exception as exc:
                    errors += 1
                    print(f"  [ERROR] {country.upper()} genre={genre_id}: {exc}")
                time.sleep(sleep_sec)

            if not country_app_ids:
                continue

            metadata = lookup_apps(country, list(country_app_ids))

            for app_id in country_app_ids:
                item = metadata.get(app_id)
                fb = fallback_meta[app_id]

                if item:
                    name = item.get("trackName") or fb["title"]
                    bundle_id = item.get("bundleId")
                    developer = item.get("sellerName") or item.get("artistName") or fb["artist"]
                    primary_genre = item.get("primaryGenreName") or fb["category"]
                    primary_genre_id = str(item.get("primaryGenreId") or "")
                    game_flag = is_game_genre(primary_genre, primary_genre_id)
                    price = item.get("price")
                    currency = item.get("currency")
                    formatted_price = item.get("formattedPrice")
                    avg_rating = item.get("averageUserRating")
                    rating_count = item.get("userRatingCount")
                    release_date = item.get("releaseDate")
                    curr_ver_date = item.get("currentVersionReleaseDate")
                    app_url = item.get("trackViewUrl") or fb["link"]
                    description = item.get("description")
                else:
                    name = fb["title"]
                    bundle_id = None
                    developer = fb["artist"]
                    primary_genre = fb["category"]
                    primary_genre_id = ""
                    game_flag = is_game_genre(primary_genre, primary_genre_id)
                    price = None
                    currency = None
                    formatted_price = None
                    avg_rating = None
                    rating_count = None
                    release_date = None
                    curr_ver_date = None
                    app_url = fb["link"]
                    description = None

                conn.execute(
                    """
                    INSERT INTO apps (
                        app_id, bundle_id, name, developer, primary_genre, primary_genre_id,
                        is_game, price, currency, formatted_price, average_rating, rating_count,
                        release_date, current_version_release_date, app_store_url, description,
                        first_seen_at, last_updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(app_id) DO UPDATE SET
                        bundle_id = COALESCE(excluded.bundle_id, apps.bundle_id),
                        name = COALESCE(excluded.name, apps.name),
                        developer = COALESCE(excluded.developer, apps.developer),
                        primary_genre = COALESCE(excluded.primary_genre, apps.primary_genre),
                        primary_genre_id = COALESCE(NULLIF(excluded.primary_genre_id, ''), apps.primary_genre_id),
                        is_game = CASE WHEN excluded.is_game = 1 THEN 1 ELSE apps.is_game END,
                        price = COALESCE(excluded.price, apps.price),
                        currency = COALESCE(excluded.currency, apps.currency),
                        formatted_price = COALESCE(excluded.formatted_price, apps.formatted_price),
                        average_rating = COALESCE(excluded.average_rating, apps.average_rating),
                        rating_count = COALESCE(excluded.rating_count, apps.rating_count),
                        release_date = COALESCE(excluded.release_date, apps.release_date),
                        current_version_release_date = COALESCE(excluded.current_version_release_date, apps.current_version_release_date),
                        app_store_url = COALESCE(NULLIF(excluded.app_store_url, ''), apps.app_store_url),
                        description = COALESCE(excluded.description, apps.description),
                        last_updated_at = excluded.last_updated_at
                    """,
                    (
                        app_id,
                        bundle_id,
                        name,
                        developer,
                        primary_genre,
                        primary_genre_id,
                        game_flag,
                        price,
                        currency,
                        formatted_price,
                        avg_rating,
                        rating_count,
                        release_date,
                        curr_ver_date,
                        app_url,
                        description,
                        collected_at,
                        collected_at,
                    ),
                )

                if item:
                    conn.execute(
                        """
                        INSERT INTO app_market_metrics (
                            app_id, country, price, currency, formatted_price,
                            average_rating, rating_count, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(app_id, country) DO UPDATE SET
                            price = excluded.price,
                            currency = excluded.currency,
                            formatted_price = excluded.formatted_price,
                            average_rating = excluded.average_rating,
                            rating_count = excluded.rating_count,
                            updated_at = excluded.updated_at
                        """,
                        (
                            app_id,
                            country,
                            price,
                            currency,
                            formatted_price,
                            avg_rating,
                            rating_count,
                            collected_at,
                        ),
                    )

            for genre_id, entries in country_entries.items():
                for e in entries:
                    conn.execute(
                        """
                        INSERT INTO rank_snapshots (
                            snapshot_date, collected_at, country, genre_id,
                            chart_type, rank, app_id, title_snapshot, category_snapshot
                        )
                        VALUES (?, ?, ?, ?, 'topgrossingapplications', ?, ?, ?, ?)
                        ON CONFLICT(snapshot_date, country, genre_id, chart_type, rank) DO UPDATE SET
                            collected_at = excluded.collected_at,
                            app_id = excluded.app_id,
                            title_snapshot = excluded.title_snapshot,
                            category_snapshot = excluded.category_snapshot
                        """,
                        (
                            snapshot_date,
                            collected_at,
                            country,
                            genre_id,
                            e["rank"],
                            e["app_id"],
                            e["title"],
                            e["category"],
                        ),
                    )
                    total_rows += 1

            conn.commit()
    finally:
        conn.close()

    print(
        f"[DONE] Snapshot {snapshot_date}: stored {total_rows} ranking rows "
        f"across {len(target_countries)} markets and {len(target_genres)} categories (errors={errors})."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect iOS Top Grossing charts into SQLite.")
    parser.add_argument("--countries", nargs="+", help="Override target countries, e.g. us jp kr")
    parser.add_argument("--genres", nargs="+", help="Override target genres, e.g. all 6007 6002")
    parser.add_argument("--limit", type=int, help="Number of entries per chart (default from config)")
    parser.add_argument("--sleep", type=float, default=0.35, help="Delay between requests in seconds")
    args = parser.parse_args()
    collect(countries=args.countries, genre_ids=args.genres, limit=args.limit, sleep_sec=args.sleep)


if __name__ == "__main__":
    main()
