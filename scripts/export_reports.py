#!/usr/bin/env python3
"""Export CSV datasets and generate a concise Markdown cross-market overview report."""

from __future__ import annotations

import csv
import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from classify_apps import ensure_table as ensure_tags_table
from init_db import DB_PATH

ROOT = Path(__file__).resolve().parent.parent
EXPORTS_DIR = ROOT / "data" / "exports"
REPORTS_DIR = ROOT / "reports"
BIG_COMPANIES_PATH = ROOT / "config" / "big_companies.json"


def load_big_company_filter() -> tuple[list[str], set[str]]:
    if not BIG_COMPANIES_PATH.exists():
        return [], set()
    cfg = json.loads(BIG_COMPANIES_PATH.read_text(encoding="utf-8"))
    patterns = [p.strip().lower() for p in cfg.get("developer_patterns", []) if p.strip()]
    blocklist = {str(x).strip() for x in cfg.get("app_id_blocklist", []) if str(x).strip()}
    return patterns, blocklist


def is_big_company(app_id: str, developer: str | None, patterns: list[str], blocklist: set[str]) -> bool:
    if str(app_id) in blocklist:
        return True
    dev_lower = (developer or "").lower()
    if not dev_lower:
        return False
    return any(p in dev_lower for p in patterns)


def load_business_tags(conn: sqlite3.Connection, max_tags: int = 5) -> dict[str, list[str]]:
    ensure_tags_table(conn)
    rows = conn.execute(
        """
        SELECT app_id, tag
        FROM app_business_tags
        ORDER BY app_id ASC, CASE WHEN source = 'manual' THEN 0 ELSE 1 END, confidence DESC, tag ASC
        """
    ).fetchall()
    mapping: dict[str, list[str]] = {}
    for app_id, tag in rows:
        bucket = mapping.setdefault(str(app_id), [])
        if len(bucket) < max_tags:
            bucket.append(tag)
    return mapping


def fmt_tags(tags_map: dict[str, list[str]], app_id: str) -> str:
    tags = tags_map.get(str(app_id), [])
    return " · ".join(tags) if tags else "-"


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


def export_opportunity_candidates_csv(
    conn: sqlite3.Connection,
    out_path: Path,
    patterns: list[str],
    blocklist: set[str],
    tags_map: dict[str, list[str]],
) -> tuple[int, list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cur = conn.execute(
        """
        SELECT app_id, app_name, developer, primary_genre, market_count, markets,
               best_rank, avg_rank, avg_rating, max_rating_count, app_store_url
        FROM v_opportunity_candidates
        ORDER BY market_count DESC, avg_rank ASC
        """
    )
    headers = [d[0] for d in cur.description] + ["business_tags", "is_big_company"]
    all_rows = cur.fetchall()

    sme_rows: list[tuple[Any, ...]] = []
    big_rows: list[tuple[Any, ...]] = []
    with out_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for row in all_rows:
            app_id, _, developer = row[0], row[1], row[2]
            big = is_big_company(str(app_id), developer, patterns, blocklist)
            tags_str = " | ".join(tags_map.get(str(app_id), []))
            writer.writerow(list(row) + [tags_str, 1 if big else 0])
            if big:
                big_rows.append(row)
            else:
                sme_rows.append(row)

    return len(all_rows), sme_rows, big_rows


def generate_overview(
    conn: sqlite3.Connection,
    sme_rows: list[tuple[Any, ...]],
    big_rows: list[tuple[Any, ...]],
    tags_map: dict[str, list[str]],
) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = REPORTS_DIR / "latest_overview.md"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    latest_date_row = conn.execute("SELECT MAX(snapshot_date) FROM rank_snapshots").fetchone()
    latest_date = latest_date_row[0] if latest_date_row and latest_date_row[0] else "N/A"
    total_apps = conn.execute("SELECT COUNT(*) FROM apps").fetchone()[0]
    non_game_apps = conn.execute("SELECT COUNT(*) FROM apps WHERE is_game = 0").fetchone()[0]
    total_snapshots = conn.execute("SELECT COUNT(*) FROM rank_snapshots").fetchone()[0]
    total_reviews = conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]

    sme_top20 = sme_rows[:20]

    tag_counter: Counter[str] = Counter()
    for r in sme_rows:
        for t in tags_map.get(str(r[0]), []):
            tag_counter[t] += 1
    top_business_tags = tag_counter.most_common(15)

    pain_candidates = [
        r for r in sme_rows
        if r[8] is not None and r[8] <= 4.3 and r[4] >= 2
    ]
    pain_candidates.sort(key=lambda r: (r[8], r[6]))
    pain_candidates = pain_candidates[:15]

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
        f"- **中小开发者过滤**：已过滤大公司 App `{len(big_rows)}` 个（结果中全部保留，未删除），中小开发者候选 `{len(sme_rows)}` 个（规则见 `config/big_companies.json`）",
        f"- **细分业务标签**：每个 App 自动标注 ≤ 5 个具体业务（规则见 `config/business_tags.json`）",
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
            "## 2. 跨市场高频上榜（非游戏 · 中小开发者 Top 20）",
            "",
            "已剔除大公司/巨头产品，并由**中小型开发者产品自动补足 20 条**；每条列出 **≤ 5 个细分业务标签**：",
            "",
            "| # | App 名称 | 细分业务（≤5） | 开发者 | 覆盖市场数 | 最佳排名 | 平均排名 | 平均评分 |",
            "| ---: | :--- | :--- | :--- | ---: | ---: | ---: | ---: |",
        ]
    )
    for idx, row in enumerate(sme_top20, start=1):
        app_id, name, dev, _, m_cnt, _, best_r, avg_r, avg_rt, _, _ = row
        rating_str = f"{avg_rt:.2f}" if avg_rt is not None else "-"
        dev_str = (dev or "-")[:28]
        lines.append(
            f"| {idx} | {name} | {fmt_tags(tags_map, str(app_id))} | {dev_str} | {m_cnt} | #{best_r} | #{avg_r} | {rating_str} |"
        )

    lines.extend(
        [
            "",
            "<details>",
            f"<summary>查看被过滤掉的大公司 App（全部保留，共 {len(big_rows)} 个，展示前 25 个）</summary>",
            "",
            "| App 名称 | 细分业务（≤5） | 开发者 | 覆盖市场数 | 最佳排名 |",
            "| :--- | :--- | :--- | ---: | ---: |",
        ]
    )
    for row in big_rows[:25]:
        app_id, name, dev, _, m_cnt, _, best_r, _, _, _, _ = row
        lines.append(f"| {name} | {fmt_tags(tags_map, str(app_id))} | {dev or '-'} | {m_cnt} | #{best_r} |")
    lines.extend(["", "</details>"])

    lines.extend(
        [
            "",
            "## 3. 中小开发者细分业务分布（Top 15）",
            "",
            "按上榜中小开发者 App 涉及的具体业务频次统计（同一 App 可对应多个标签）：",
            "",
            "| 细分业务 | 涉及 App 数 |",
            "| :--- | ---: |",
        ]
    )
    for tag, cnt in top_business_tags:
        lines.append(f"| {tag} | {cnt} |")

    lines.extend(
        [
            "",
            "## 4. 「高付费 + 评分偏低」潜在痛点机会（中小开发者，评分 ≤ 4.3）",
            "",
            "这类产品已在多个市场证明了用户愿意付钱，但体验/定价/稳定性仍有明显短板，适合优先抓取差评做切入点分析：",
            "",
            "| App 名称 | 细分业务（≤5） | 开发者 | 覆盖市场数 | 涉及市场 | 最佳排名 | 平均评分 | 最高评论数 |",
            "| :--- | :--- | :--- | ---: | :--- | ---: | ---: | ---: |",
        ]
    )
    if pain_candidates:
        for row in pain_candidates:
            app_id, name, dev, _, m_cnt, mkts, best_r, _, avg_rt, max_rc, _ = row
            dev_str = (dev or "-")[:24]
            lines.append(
                f"| {name} | {fmt_tags(tags_map, str(app_id))} | {dev_str} | {m_cnt} | `{mkts}` | #{best_r} | {avg_rt:.2f} | {max_rc or '-'} |"
            )
    else:
        lines.append("| （暂无满足筛选条件的 App，可适当放宽评分阈值或扩充抓取榜单数量） | - | - | - | - | - | - | - |")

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
    patterns, blocklist = load_big_company_filter()
    conn = sqlite3.connect(DB_PATH)
    try:
        tags_map = load_business_tags(conn, max_tags=5)
        n1 = export_csv(
            conn,
            "SELECT * FROM v_latest_rankings ORDER BY country, genre_id, rank",
            EXPORTS_DIR / "latest_rankings.csv",
        )
        n2, sme_rows, big_rows = export_opportunity_candidates_csv(
            conn,
            EXPORTS_DIR / "opportunity_candidates.csv",
            patterns,
            blocklist,
            tags_map,
        )
        report_path = generate_overview(conn, sme_rows, big_rows, tags_map)
    finally:
        conn.close()

    print(f"[OK] Exported {n1} rows -> {EXPORTS_DIR / 'latest_rankings.csv'}")
    print(
        f"[OK] Exported {n2} rows (SME={len(sme_rows)}, filtered_big={len(big_rows)}) "
        f"-> {EXPORTS_DIR / 'opportunity_candidates.csv'}"
    )
    print(f"[OK] Generated report -> {report_path}")


if __name__ == "__main__":
    main()
