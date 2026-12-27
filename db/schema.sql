PRAGMA foreign_keys = ON;

-- 目标调研国家/地区配置表
CREATE TABLE IF NOT EXISTS markets (
    country         TEXT PRIMARY KEY,          -- ISO 2-letter lowercase code (us, jp, kr, ...)
    name            TEXT NOT NULL,
    name_zh         TEXT NOT NULL,
    region_group    TEXT NOT NULL,
    currency        TEXT NOT NULL,
    wtp_tier        TEXT NOT NULL,             -- S+, S, A+, A
    rationale       TEXT
);

-- 跟踪赛道/品类表
CREATE TABLE IF NOT EXISTS categories (
    genre_id        TEXT PRIMARY KEY,          -- 'all' or Apple genreId (e.g. '6007')
    name            TEXT NOT NULL,
    name_zh         TEXT NOT NULL,
    track_group     TEXT NOT NULL,             -- A, B, F
    notes           TEXT
);

-- App 主表（全局唯一）
CREATE TABLE IF NOT EXISTS apps (
    app_id                       TEXT PRIMARY KEY,
    bundle_id                    TEXT,
    name                         TEXT NOT NULL,
    developer                    TEXT,
    primary_genre                TEXT,
    primary_genre_id             TEXT,
    is_game                      INTEGER NOT NULL DEFAULT 0,
    price                        REAL,
    currency                     TEXT,
    formatted_price              TEXT,
    average_rating               REAL,
    rating_count                 INTEGER,
    release_date                 TEXT,
    current_version_release_date TEXT,
    app_store_url                TEXT,
    description                  TEXT,
    first_seen_at                TEXT NOT NULL,
    last_updated_at              TEXT NOT NULL
);

-- App 在不同国家/地区的市场指标（评分、评论数、本地价格会因地区而异）
CREATE TABLE IF NOT EXISTS app_market_metrics (
    app_id          TEXT NOT NULL,
    country         TEXT NOT NULL,
    price           REAL,
    currency        TEXT,
    formatted_price TEXT,
    average_rating  REAL,
    rating_count    INTEGER,
    updated_at      TEXT NOT NULL,
    PRIMARY KEY (app_id, country),
    FOREIGN KEY (app_id) REFERENCES apps(app_id) ON DELETE CASCADE,
    FOREIGN KEY (country) REFERENCES markets(country) ON DELETE CASCADE
);

-- 榜单快照表（按日期、国家、品类、榜单类型记录排名，便于长期跟踪变化）
CREATE TABLE IF NOT EXISTS rank_snapshots (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_date     TEXT NOT NULL,           -- YYYY-MM-DD (UTC)
    collected_at      TEXT NOT NULL,           -- ISO-8601 UTC timestamp
    country           TEXT NOT NULL,
    genre_id          TEXT NOT NULL,           -- 'all' or Apple genreId
    chart_type        TEXT NOT NULL DEFAULT 'topgrossingapplications',
    rank              INTEGER NOT NULL,
    app_id            TEXT NOT NULL,
    title_snapshot    TEXT,
    category_snapshot TEXT,
    UNIQUE (snapshot_date, country, genre_id, chart_type, rank),
    FOREIGN KEY (app_id) REFERENCES apps(app_id) ON DELETE CASCADE,
    FOREIGN KEY (country) REFERENCES markets(country) ON DELETE CASCADE,
    FOREIGN KEY (genre_id) REFERENCES categories(genre_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_snapshots_date_country ON rank_snapshots(snapshot_date, country, genre_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_app ON rank_snapshots(app_id, snapshot_date);

-- 营收估算表（预留：用于记录 Sensor Tower / AppMagic / 公开财报 / 媒体报道等估算区间）
CREATE TABLE IF NOT EXISTS revenue_estimates (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id               TEXT NOT NULL,
    country              TEXT,                 -- NULL 表示全球合计
    period               TEXT NOT NULL,        -- 例如 '2026-12' 或 '2026-Q4'
    est_revenue_usd_low  REAL,
    est_revenue_usd_high REAL,
    est_downloads        INTEGER,
    monetization_model   TEXT,                 -- subscription / iap / paid / hybrid / ads
    source               TEXT NOT NULL,
    source_url           TEXT,
    notes                TEXT,
    recorded_at          TEXT NOT NULL,
    FOREIGN KEY (app_id) REFERENCES apps(app_id) ON DELETE CASCADE
);

-- 公开评论表（用于提炼用户痛点与需求）
CREATE TABLE IF NOT EXISTS reviews (
    review_id       TEXT PRIMARY KEY,
    app_id          TEXT NOT NULL,
    country         TEXT NOT NULL,
    rating          INTEGER NOT NULL,
    title           TEXT,
    content         TEXT NOT NULL,
    author          TEXT,
    version         TEXT,
    updated_at      TEXT,
    sentiment_hint  TEXT,                      -- negative / neutral / positive
    collected_at    TEXT NOT NULL,
    FOREIGN KEY (app_id) REFERENCES apps(app_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_reviews_app_rating ON reviews(app_id, rating);

-- App 细分业务标签表（每个 App 最多 5 个标签，区分具体业务）
CREATE TABLE IF NOT EXISTS app_business_tags (
    app_id      TEXT NOT NULL,
    tag         TEXT NOT NULL,
    confidence  REAL NOT NULL DEFAULT 1.0,
    source      TEXT NOT NULL DEFAULT 'auto',   -- auto / manual
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (app_id, tag),
    FOREIGN KEY (app_id) REFERENCES apps(app_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_app_business_tags_tag ON app_business_tags(tag);

-- 用户需求与痛点归档表（人工或脚本提炼后的结构化需求）
CREATE TABLE IF NOT EXISTS user_needs (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id             TEXT,
    country            TEXT,
    need_category      TEXT NOT NULL,          -- pricing / missing_feature / ux / localization / reliability
    pain_point         TEXT NOT NULL,
    evidence           TEXT,
    frequency_note     TEXT,
    willingness_to_pay TEXT,                   -- high / medium / low / unknown
    created_at         TEXT NOT NULL,
    FOREIGN KEY (app_id) REFERENCES apps(app_id) ON DELETE SET NULL
);

-- 地区市场观察笔记表
CREATE TABLE IF NOT EXISTS market_notes (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    country            TEXT NOT NULL,
    topic              TEXT NOT NULL,
    observation        TEXT NOT NULL,
    opportunity_signal TEXT,
    source_url         TEXT,
    created_at         TEXT NOT NULL,
    FOREIGN KEY (country) REFERENCES markets(country) ON DELETE CASCADE
);

-- 投资/切入方向评估表（最终产出）
CREATE TABLE IF NOT EXISTS investment_directions (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    direction_name          TEXT NOT NULL,
    target_markets          TEXT NOT NULL,     -- 例如 'us,jp,ch'
    category                TEXT,
    reference_app_ids       TEXT,              -- 逗号分隔 app_id
    problem_statement       TEXT NOT NULL,
    monetization_model      TEXT,
    market_size_score       INTEGER,           -- 1-5
    pain_intensity_score    INTEGER,           -- 1-5
    competition_gap_score   INTEGER,           -- 1-5
    localization_ease_score INTEGER,           -- 1-5
    total_score             REAL,
    status                  TEXT DEFAULT 'researching', -- researching / validated / shortlisted / dropped
    notes                   TEXT,
    updated_at              TEXT NOT NULL
);

-- 视图：最新一次快照的榜单详情
CREATE VIEW IF NOT EXISTS v_latest_rankings AS
SELECT
    s.snapshot_date,
    s.country,
    m.name_zh AS country_zh,
    s.genre_id,
    c.name_zh AS genre_zh,
    s.rank,
    s.app_id,
    a.name AS app_name,
    a.developer,
    a.primary_genre,
    a.is_game,
    COALESCE(mm.formatted_price, a.formatted_price) AS price_display,
    COALESCE(mm.average_rating, a.average_rating) AS average_rating,
    COALESCE(mm.rating_count, a.rating_count) AS rating_count,
    a.app_store_url
FROM rank_snapshots s
JOIN apps a ON a.app_id = s.app_id
JOIN markets m ON m.country = s.country
JOIN categories c ON c.genre_id = s.genre_id
LEFT JOIN app_market_metrics mm ON mm.app_id = s.app_id AND mm.country = s.country
WHERE s.snapshot_date = (
    SELECT MAX(s2.snapshot_date)
    FROM rank_snapshots s2
    WHERE s2.country = s.country AND s2.genre_id = s.genre_id AND s2.chart_type = s.chart_type
);

-- 视图：非游戏高营收但评分偏低/痛点明显或跨市场霸榜的候选机会
CREATE VIEW IF NOT EXISTS v_opportunity_candidates AS
SELECT
    a.app_id,
    a.name AS app_name,
    a.developer,
    a.primary_genre,
    COUNT(DISTINCT lr.country) AS market_count,
    GROUP_CONCAT(DISTINCT lr.country) AS markets,
    MIN(lr.rank) AS best_rank,
    ROUND(AVG(lr.rank), 1) AS avg_rank,
    ROUND(AVG(lr.average_rating), 2) AS avg_rating,
    MAX(lr.rating_count) AS max_rating_count,
    a.app_store_url
FROM v_latest_rankings lr
JOIN apps a ON a.app_id = lr.app_id
WHERE a.is_game = 0
GROUP BY a.app_id
ORDER BY market_count DESC, avg_rank ASC;
