#!/usr/bin/env python3
"""Export CSV datasets and generate a concise Markdown cross-market overview report."""

from __future__ import annotations

import csv
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from init_db import DB_PATH

ROOT = Path(__file__).resolve().parent.parent
EXPORTS_DIR = ROOT / "data" / "exports"
REPORTS_DIR = ROOT / "reports"


def export_csv(conn: sqlite3.Connection, query: str, out_path: Path) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cur = conn.execute(query)
    headers = [d[0] for d in cur.description]
    rows = cur.fetchall()
    with out_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)
    return len(rows)


def generate_overview(conn: sqlite3.Connection) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = REPORTS_DIR / "latest_overview.md"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    latest_date_row = conn.execute("SELECT MAX(snapshot_date) FROM rank_snapshots").fetchone()
    latest_date = latest_date_row[0] if latest_date_row and latest_date_row[0] else "N/A"
    total_apps = conn.execute("SELECT COUNT(*) FROM apps").fetchone()[0]
    non_game_apps = conn.execute("SELECT COUNT(*) FROM apps WHERE is_game = 0").fetchone()[0]
    total_snapshots = conn.execute("SELECT COUNT(*) FROM rank_snapshots").fetchone()[0]
    total_reviews = conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]

    cross_market = conn.execute(
        """
        SELECT app_name, primary_genre, market_count, markets, best_rank, avg_rank, avg_rating, max_rating_count
        FROM v_opportunity_candidates
        ORDER BY market_count DESC, avg_rank ASC
        LIMIT 20
        """
    ).fetchall()

    pain_candidates = conn.execute(
        """
        SELECT app_name, primary_genre, market_count, markets, best_rank, avg_rating, max_rating_count
        FROM v_opportunity_candidates
        WHERE avg_rating IS NOT NULL AND avg_rating <= 4.3 AND market_count >= 2
        ORDER BY avg_rating ASC, best_rank ASC
        LIMIT 15
        """
    ).fetchall()

    market_counts = conn.execute(
        """
        SELECT m.country, m.name_zh, m.wtp_tier,
               COUNT(DISTINCT lr.app_id) AS tracked_apps,
               SUM(CASE WHEN lr.is_game = 0 THEN 1 ELSE 0 END) AS non_game_slots
        FROM markets m
        LEFT JOIN v_latest_rankings lr ON lr.country = m.country
        GROUP BY m.country
        ORDER BY m.wtp_tier ASC, m.country ASC
        """
    ).fetchall()

    lines: list[str] = [
        "# iOS App 营收榜单与全球机会调研概览",
        "",
        f"- **最新快照日期**：`{latest_date}`",
        f"- **报告生成时间**：`{now}`",
        f"- **累计收录 App**：`{total_apps}` 个（其中非游戏 `{non_game_apps}` 个）",
        f"- **累计榜单快照行**：`{total_snapshots}` 条",
        f"- **已采集公开评论**：`{total_reviews}` 条",
        "",
        "## 1. 目标市场覆盖情况",
        "",
        "| 市场代码 | 国家/地区 | 付费意愿梯队 | 最新收录 App 数 | 非游戏上榜席位 |",
        "| :--- | :--- | :---: | ---: | ---: |",
    ]
    for code, name_zh, tier, app_cnt, ng_cnt in market_counts:
        lines.append(f"| `{code}` | {name_zh} | {tier} | {app_cnt} | {ng_cnt or 0} |")

    lines.extend(
        [
            "",
            "## 2. 跨市场高频上榜（非游戏 Top 20）",
            "",
            "这些 App 在多个高付费市场同时进入畅销榜前列，验证了**跨文化强刚需 + 高付费意愿**：",
            "",
            "| App 名称 | 主品类 | 覆盖市场数 | 涉及市场 | 最佳排名 | 平均排名 | 平均评分 |",
            "| :--- | :--- | ---: | :--- | ---: | ---: | ---: |",
        ]
    )
    for name, genre, m_cnt, mkts, best_r, avg_r, avg_rt, _ in cross_market:
        rating_str = f"{avg_rt:.2f}" if avg_rt is not None else "-"
        lines.append(f"| {name} | {genre or '-'} | {m_cnt} | `{mkts}` | #{best_r} | #{avg_r} | {rating_str} |")

    lines.extend(
        [
            "",
            "## 3. 「高付费 + 评分偏低」潜在痛点机会（评分 ≤ 4.3）",
            "",
            "这类产品已经在多个市场证明了用户愿意付钱，但体验/定价/稳定性仍有明显短板，适合优先抓取差评做切入点分析：",
            "",
            "| App 名称 | 主品类 | 覆盖市场数 | 涉及市场 | 最佳排名 | 平均评分 | 最高评论数 |",
            "| :--- | :--- | ---: | :--- | ---: | ---: | ---: |",
        ]
    )
    if pain_candidates:
        for name, genre, m_cnt, mkts, best_r, avg_rt, max_rc in pain_candidates:
            lines.append(
                f"| {name} | {genre or '-'} | {m_cnt} | `{mkts}` | #{best_r} | {avg_rt:.2f} | {max_rc or '-'} |"
            )
    else:
        lines.append("| （暂无满足筛选条件的 App，可适当放宽评分阈值或扩充抓取榜单数量） | - | - | - | - | - | - |")

    lines.extend(
        [
            "",
            "---",
            "",
            "> 说明：Apple 官方不公开精确营收数字，当前排名基于 Apple iTunes RSS `topgrossingapplications`（畅销榜）。后续可将 Sensor Tower / AppMagic / 公开财报的营收估算写入数据库 `revenue_estimates` 表进行联合分析。",
            "",
        ]
    )

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    try:
        n1 = export_csv(
            conn,
            "SELECT * FROM v_latest_rankings ORDER BY country, genre_id, rank",
            EXPORTS_DIR / "latest_rankings.csv",
        )
        n2 = export_csv(
            conn,
            "SELECT * FROM v_opportunity_candidates",
            EXPORTS_DIR / "opportunity_candidates.csv",
        )
        report_path = generate_overview(conn)
    finally:
        conn.close()

    print(f"[OK] Exported {n1} rows -> {EXPORTS_DIR / 'latest_rankings.csv'}")
    print(f"[OK] Exported {n2} rows -> {EXPORTS_DIR / 'opportunity_candidates.csv'}")
    print(f"[OK] Generated report -> {report_path}")


if __name__ == "__main__":
    main()
