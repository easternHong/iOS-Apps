# iOS-Apps 营收榜单与全球机会调研系统

面向「**先找谁在赚钱 → 再挖用户痛点 → 对比全球市场 → 收敛值得投资的方向**」的长期跟踪数据库与自动化脚本（零第三方依赖，纯 Python 标准库 + SQLite）。

## 目标市场（9 个国家/地区）

| 代码 | 国家/地区 | 梯队 | 选择理由 |
| :--- | :--- | :---: | :--- |
| `us` | 美国 | S | 全球最大 iOS 营收市场，订阅制标杆 |
| `jp` | 日本 | S | 人均 iOS 付费意愿极高，本土化门槛带来差异化机会 |
| `kr` | 韩国 | A+ | 效率/教育/内容付费意愿强，对趋势反应极快 |
| `gb` | 英国 | A+ | 欧洲最大英语市场，复用美国产品成本低 |
| `de` | 德国 | A+ | 欧洲核心高付费市场，重视隐私与专业工具 |
| `fr` | 法国 | A | 西欧重要市场，对本地化语言体验敏感 |
| `ch` | **瑞士**（补充） | **S+** | 全球人均 App Store 消费与 ARPU 长期居最顶端，高价订阅接受度极高 |
| `au` | **澳大利亚**（补充） | **S** | 全球前列人均付费意愿，英语市场低门槛，常用作新订阅 App 测试区 |
| `sg` | **新加坡**（补充） | **S** | 亚太人均付费能力顶尖，中英双语环境，连接欧美与亚洲需求 |

## 跟踪赛道（A / B / F）

- **A — 全品类畅销榜（`all`）**：不设限看总榜畅销，捕捉最大营收池
- **B — 效率 / 工具（`6007` Productivity、`6002` Utilities）**：AI 助手、笔记、PDF、录音转写等强订阅赛道
- **F — 小众高毛利 / 垂直专业工具（`6000` Business、`6015` Finance）**：自由职业者、记账、预算、垂直办公等高客单价高留存工具

## 目录结构

```text
iOS-Apps/
├── config/markets.json                 # 市场与赛道配置
├── db/
│   ├── schema.sql                      # SQLite 表结构与分析视图
│   └── ios_apps.db                     # 主数据库
├── scripts/
│   ├── init_db.py                      # 初始化数据库并导入配置
│   ├── collect_charts.py               # 抓取 Apple 畅销榜 + 应用元数据
│   ├── collect_reviews.py              # 抓取公开评论（用于提炼用户痛点）
│   ├── export_reports.py               # 导出 CSV 与 Markdown 概览报告
│   └── query_db.py                     # 常用 CLI 查询
├── data/exports/                       # 导出 CSV
├── reports/latest_overview.md          # 最新跨市场概览报告
└── .github/workflows/track_charts.yml  # 每周一自动更新快照
```

## 快速使用

```bash
# 1. 初始化数据库
python3 scripts/init_db.py

# 2. 抓取全量畅销榜快照（默认 9 市场 × 5 赛道 × Top 25）
python3 scripts/collect_charts.py

# 3. 只抓取指定市场/赛道示例
python3 scripts/collect_charts.py --countries us jp ch --genres all 6007 --limit 25

# 4. 抓取高机会非游戏 App 的公开评论（用于痛点分析）
python3 scripts/collect_reviews.py --country us --top-n 10 --pages 1

# 5. 导出 CSV 与 Markdown 报告
python3 scripts/export_reports.py

# 6. CLI 快速查询
python3 scripts/query_db.py summary
python3 scripts/query_db.py top --country us --genre 6007 --limit 15
python3 scripts/query_db.py pain --max-rating 4.3 --min-markets 2
```

## 核心数据库表

- `markets` / `categories`：目标市场与赛道配置
- `apps` / `app_market_metrics`：App 基础信息及分国家评分/评论数/定价
- `rank_snapshots`：时间序列榜单快照（支持后续对比飙升榜与新上榜）
- `revenue_estimates`：预留营收估算表（用于录入 Sensor Tower / AppMagic / 公开财报估算区间）
- `reviews`：公开 App Store 评论
- `user_needs`：结构化用户需求与痛点归档
- `market_notes`：全球各地区市场观察笔记
- `investment_directions`：最终投资/切入方向评估打分表

## 自动化

已内置 `.github/workflows/track_charts.yml` + `scripts/check_schedule.py`，采用**自适应频率**：

- **启动期（前 5 次快照）**：每隔 **2 天** 自动抓取一次（当前已完成第 1 次：`2026-12-27`）
- **稳定期（满 5 次后）**：自动切换为每 **7 天（每周）** 抓取一次
- 工作流每天 02:00 UTC（新加坡/北京时间 10:00）做一次轻量检查，到达间隔才真正拉取数据并提交回仓库；也支持在 GitHub Actions 页面手动触发 `workflow_dispatch`。

> 说明：Apple 官方不公开精确营收数字，当前采集来源为 Apple iTunes RSS 公开畅销榜（`topgrossingapplications`）与 Lookup API，用于锁定高变现能力产品与跨市场机会。
