-- Market-data tables, laid out the way a Bloomberg / FactSet feed would be. Source today: Yahoo Finance (yfinance).
-- Every table carries `source` and `fetched_at`. Snapshot tables are keyed by (ticker, as_of) so history builds up
-- one day at a time: Yahoo only serves today's consensus, ratings and ratios.
-- Re-running a day replaces that day's rows (INSERT OR REPLACE). Primary-key columns are never NULL.

CREATE TABLE IF NOT EXISTS security_master (
    ticker       VARCHAR PRIMARY KEY,
    cik          BIGINT,                 -- from filings, so market data joins to EDGAR data
    name         VARCHAR,
    exchange     VARCHAR,
    currency     VARCHAR,
    country      VARCHAR,
    sector       VARCHAR,                -- Yahoo's sector
    industry     VARCHAR,
    gics_sector  VARCHAR,                -- our watchlist grouping (constants.py)
    kind         VARCHAR NOT NULL,       -- equity | benchmark
    source       VARCHAR NOT NULL,
    fetched_at   TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS prices_daily (
    ticker     VARCHAR NOT NULL,
    date       DATE    NOT NULL,
    open       DOUBLE,
    high       DOUBLE,
    low        DOUBLE,
    close      DOUBLE,
    adj_close  DOUBLE,                   -- adjusted for splits and dividends
    volume     BIGINT,
    source     VARCHAR NOT NULL,
    fetched_at TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, date)
);

CREATE TABLE IF NOT EXISTS corporate_actions (
    ticker      VARCHAR NOT NULL,
    date        DATE    NOT NULL,
    action_type VARCHAR NOT NULL,        -- dividend | split
    value       DOUBLE,                  -- dividend per share, or split ratio (2.0 = 2-for-1)
    source      VARCHAR NOT NULL,
    fetched_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, date, action_type)
);

CREATE TABLE IF NOT EXISTS market_snapshot (
    ticker         VARCHAR NOT NULL,
    as_of          DATE    NOT NULL,
    price          DOUBLE,
    prev_close     DOUBLE,
    market_cap     DOUBLE,
    shares_out     DOUBLE,               -- Yahoo counts ONE share class: price x shares_out understates market_cap for
                                         -- multi-class companies (GOOGL, BRK-B, META, NKE, UPS, V). Prefer market_cap.
    float_shares   DOUBLE,
    beta           DOUBLE,
    high_52w       DOUBLE,
    low_52w        DOUBLE,
    avg_volume     DOUBLE,
    dividend_yield DOUBLE,               -- fraction (0.005 = 0.5%)
    source         VARCHAR NOT NULL,
    fetched_at     TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, as_of)
);

CREATE TABLE IF NOT EXISTS valuation_snapshot (
    ticker      VARCHAR NOT NULL,
    as_of       DATE    NOT NULL,
    pe_trailing DOUBLE,
    pe_forward  DOUBLE,
    ps          DOUBLE,
    pb          DOUBLE,
    ev          DOUBLE,
    ev_ebitda   DOUBLE,
    ev_revenue  DOUBLE,
    peg         DOUBLE,
    source      VARCHAR NOT NULL,
    fetched_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, as_of)
);

CREATE TABLE IF NOT EXISTS short_interest (
    ticker          VARCHAR NOT NULL,
    as_of           DATE    NOT NULL,
    shares_short    DOUBLE,
    short_ratio     DOUBLE,              -- days to cover
    short_pct_float DOUBLE,
    reported_date   DATE,                -- date of the exchange's short-interest report
    source          VARCHAR NOT NULL,
    fetched_at      TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, as_of)
);

CREATE TABLE IF NOT EXISTS consensus_estimates (
    ticker     VARCHAR NOT NULL,
    as_of      DATE    NOT NULL,
    period     VARCHAR NOT NULL,         -- 0q current quarter | +1q | 0y current year | +1y
    metric     VARCHAR NOT NULL,         -- eps | revenue
    mean       DOUBLE,
    low        DOUBLE,
    high       DOUBLE,
    analysts   INTEGER,
    year_ago   DOUBLE,
    growth     DOUBLE,
    source     VARCHAR NOT NULL,
    fetched_at TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, as_of, period, metric)
);

CREATE TABLE IF NOT EXISTS estimate_revisions (
    ticker     VARCHAR NOT NULL,
    as_of      DATE    NOT NULL,
    period     VARCHAR NOT NULL,
    eps_now    DOUBLE,
    eps_7d     DOUBLE,                   -- the same estimate as it stood 7, 30, 60 and 90 days ago
    eps_30d    DOUBLE,
    eps_60d    DOUBLE,
    eps_90d    DOUBLE,
    up_7d      INTEGER,                  -- analysts revising up / down
    up_30d     INTEGER,
    down_7d    INTEGER,
    down_30d   INTEGER,
    source     VARCHAR NOT NULL,
    fetched_at TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, as_of, period)
);

CREATE TABLE IF NOT EXISTS earnings_history (
    ticker       VARCHAR NOT NULL,
    quarter_end  DATE    NOT NULL,
    eps_actual   DOUBLE,
    eps_estimate DOUBLE,
    eps_diff     DOUBLE,
    surprise_pct DOUBLE,                 -- fraction (0.06 = 6% beat)
    source       VARCHAR NOT NULL,
    fetched_at   TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, quarter_end)
);

CREATE TABLE IF NOT EXISTS earnings_calendar (
    ticker             VARCHAR NOT NULL,
    as_of              DATE    NOT NULL,
    next_earnings_date DATE,
    is_estimate        BOOLEAN,
    eps_avg            DOUBLE,
    eps_low            DOUBLE,
    eps_high           DOUBLE,
    revenue_avg        DOUBLE,
    revenue_low        DOUBLE,
    revenue_high       DOUBLE,
    ex_dividend_date   DATE,
    dividend_date      DATE,
    source             VARCHAR NOT NULL,
    fetched_at         TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, as_of)
);

CREATE TABLE IF NOT EXISTS analyst_ratings (
    ticker      VARCHAR NOT NULL,
    as_of       DATE    NOT NULL,
    period      VARCHAR NOT NULL,        -- 0m this month, -1m last month, ...
    strong_buy  INTEGER,
    buy         INTEGER,
    hold        INTEGER,
    sell        INTEGER,
    strong_sell INTEGER,
    source      VARCHAR NOT NULL,
    fetched_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, as_of, period)
);

CREATE TABLE IF NOT EXISTS analyst_actions (
    ticker              VARCHAR   NOT NULL,
    grade_date          TIMESTAMP NOT NULL,
    firm                VARCHAR   NOT NULL,
    action              VARCHAR,         -- up | down | main | init | reit
    from_grade          VARCHAR,
    to_grade            VARCHAR,
    price_target_action VARCHAR,
    price_target        DOUBLE,
    prior_price_target  DOUBLE,
    source              VARCHAR NOT NULL,
    fetched_at          TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, grade_date, firm)
);

CREATE TABLE IF NOT EXISTS price_targets (
    ticker        VARCHAR NOT NULL,
    as_of         DATE    NOT NULL,
    current_price DOUBLE,
    mean          DOUBLE,
    median        DOUBLE,
    high          DOUBLE,
    low           DOUBLE,
    source        VARCHAR NOT NULL,
    fetched_at    TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, as_of)
);

CREATE TABLE IF NOT EXISTS holders_institutional (
    ticker        VARCHAR NOT NULL,
    as_of         DATE    NOT NULL,
    holder        VARCHAR NOT NULL,
    date_reported DATE,
    shares        DOUBLE,
    pct_held      DOUBLE,
    value         DOUBLE,
    pct_change    DOUBLE,                -- change in the holding since the previous report
    source        VARCHAR NOT NULL,
    fetched_at    TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, as_of, holder)
);

CREATE TABLE IF NOT EXISTS insider_transactions (
    ticker      VARCHAR NOT NULL,
    start_date  DATE    NOT NULL,
    insider     VARCHAR NOT NULL,
    position    VARCHAR,
    transaction VARCHAR NOT NULL,        -- '' when Yahoo gives no type; the text says what happened
    shares      DOUBLE  NOT NULL,
    value       DOUBLE,
    ownership   VARCHAR,                 -- D direct | I indirect
    text        VARCHAR NOT NULL,
    source      VARCHAR NOT NULL,
    fetched_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, start_date, insider, transaction, shares, text)
);

CREATE TABLE IF NOT EXISTS news (
    ticker     VARCHAR   NOT NULL,
    url        VARCHAR   NOT NULL,
    published  TIMESTAMP,
    title      VARCHAR,
    publisher  VARCHAR,
    source     VARCHAR NOT NULL,
    fetched_at TIMESTAMP NOT NULL,
    PRIMARY KEY (ticker, url)
);

-- Audit trail: one row per endpoint call, so a gap in the data can be traced to a failed call.
CREATE SEQUENCE IF NOT EXISTS seq_fetch_id;
CREATE TABLE IF NOT EXISTS fetch_log (
    fetch_id   BIGINT DEFAULT nextval('seq_fetch_id') PRIMARY KEY,
    ticker     VARCHAR,
    endpoint   VARCHAR NOT NULL,
    fetched_at TIMESTAMP NOT NULL,
    status     VARCHAR NOT NULL,         -- ok | empty | failed
    rows       INTEGER,
    error      VARCHAR
);

-- Desk vocabulary: Bloomberg and FactSet field names mapped to our tables and columns.
CREATE TABLE IF NOT EXISTS field_map (
    vendor      VARCHAR NOT NULL,        -- bloomberg | factset
    field       VARCHAR NOT NULL,
    table_name  VARCHAR NOT NULL,
    column_name VARCHAR NOT NULL,
    description VARCHAR,
    PRIMARY KEY (vendor, field)
);
