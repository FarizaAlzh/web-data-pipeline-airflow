-- Schema of data/output.db

CREATE TABLE IF NOT EXISTS products (
    product_code      INTEGER PRIMARY KEY,      
    name              TEXT    NOT NULL,
    brand             TEXT,
    category          TEXT,                     
    cpu               TEXT,
    cpu_brand         TEXT,                     
    ram_gb            INTEGER,
    ram_type          TEXT,
    storage_type      TEXT,                     
    storage_gb        INTEGER,
    gpu               TEXT,
    has_discrete_gpu  INTEGER NOT NULL DEFAULT 0,
    os_family         TEXT,                     
    fingerprint       INTEGER,
    url               TEXT,
    first_seen        TEXT    NOT NULL,         --date of the first scrape
    last_seen         TEXT    NOT NULL          --date of the latest scrape
);

-- One row per laptop per day: the daily price snapshot
CREATE TABLE IF NOT EXISTS price_history (
    product_code   INTEGER NOT NULL REFERENCES products(product_code),
    scrape_date    TEXT    NOT NULL,            
    price          INTEGER NOT NULL CHECK (price > 0),
    shown_price    INTEGER,                    
    old_price      INTEGER,
    discount_pct   INTEGER NOT NULL DEFAULT 0,
    price_segment  TEXT,
    in_stock       INTEGER NOT NULL DEFAULT 0,
    is_markdown    INTEGER NOT NULL DEFAULT 0,
    availability   TEXT,
    reviews_count  INTEGER NOT NULL DEFAULT 0,
    labels         TEXT,
    PRIMARY KEY (product_code, scrape_date)     --re run on the same day does not duplicate
);

-- Daily report built by src/price_report.py
CREATE TABLE IF NOT EXISTS price_changes (
    report_date    TEXT    NOT NULL,
    product_code   INTEGER NOT NULL,
    name           TEXT,
    brand          TEXT,
    category       TEXT,
    price_segment  TEXT,
    prev_date      TEXT,
    prev_price     INTEGER,
    price          INTEGER,
    change_kzt     INTEGER,
    change_pct     REAL,
    status         TEXT,                        --new / down / up / same
    PRIMARY KEY (report_date, product_code)
);

CREATE INDEX IF NOT EXISTS idx_history_date ON price_history(scrape_date);
