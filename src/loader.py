"""Step 3 of the pipeline: load clean_products.csv into SQLite (data/output.db)."""

import logging
import sqlite3
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

PROJECT_DIR = Path(__file__).resolve().parent.parent
CLEAN_CSV_PATH = PROJECT_DIR / "data" / "clean_products.csv"
DB_PATH = PROJECT_DIR / "data" / "output.db"
SCHEMA_PATH = PROJECT_DIR / "sql" / "create_table.sql"

UPSERT_PRODUCT = """
INSERT INTO products (product_code, name, brand, category, cpu, cpu_brand, ram_gb, ram_type,
                      storage_type, storage_gb, gpu, has_discrete_gpu, os_family, fingerprint,
                      url, first_seen, last_seen)
VALUES (:product_code, :name, :brand, :category, :cpu, :cpu_brand, :ram_gb, :ram_type,
        :storage_type, :storage_gb, :gpu, :has_discrete_gpu, :os_family, :fingerprint,
        :url, :scrape_date, :scrape_date)
ON CONFLICT(product_code) DO UPDATE SET
    name = excluded.name, brand = excluded.brand, category = excluded.category,
    cpu = excluded.cpu, cpu_brand = excluded.cpu_brand, ram_gb = excluded.ram_gb,
    ram_type = excluded.ram_type, storage_type = excluded.storage_type,
    storage_gb = excluded.storage_gb, gpu = excluded.gpu,
    has_discrete_gpu = excluded.has_discrete_gpu, os_family = excluded.os_family,
    fingerprint = excluded.fingerprint, url = excluded.url,
    last_seen = excluded.last_seen          -- first_seen is kept from the first load
"""

INSERT_PRICE = """
INSERT OR REPLACE INTO price_history (product_code, scrape_date, price, shown_price, old_price,
    discount_pct, price_segment, in_stock, is_markdown, availability, reviews_count, labels)
VALUES (:product_code, :scrape_date, :price, :shown_price, :old_price, :discount_pct,
        :price_segment, :in_stock, :is_markdown, :availability, :reviews_count, :labels)
"""


def create_tables(conn):
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def to_records(df):
    """DataFrame -> list of dicts; NaN/<NA> -> None (stored as NULL in SQLite)."""
    df = df.astype(object).where(df.notna(), None)
    return df.to_dict(orient="records")


def run():
    df = pd.read_csv(CLEAN_CSV_PATH, dtype={"labels": str})
    records = to_records(df)
    scrape_date = df["scrape_date"].iloc[0]
    log.info("Loading %d records for %s into %s", len(records), scrape_date,
             DB_PATH.relative_to(PROJECT_DIR))

    with sqlite3.connect(DB_PATH) as conn:   
        create_tables(conn)
        conn.executemany(UPSERT_PRODUCT, records)
        conn.execute("DELETE FROM price_history WHERE scrape_date = ?", (scrape_date,))
        conn.executemany(INSERT_PRICE, records)
        total_products = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        today_rows = conn.execute("SELECT COUNT(*) FROM price_history WHERE scrape_date = ?",
                                  (scrape_date,)).fetchone()[0]
        days = conn.execute("SELECT COUNT(DISTINCT scrape_date) FROM price_history").fetchone()[0]

    log.info("products: %d rows | price_history for %s: %d rows | days of history: %d",
             total_products, scrape_date, today_rows, days)
    if today_rows != len(records):
        raise RuntimeError(f"Loaded {today_rows} rows, expected {len(records)}")
    return scrape_date


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()
