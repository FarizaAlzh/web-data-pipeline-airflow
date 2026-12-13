"""Step 4 of the pipeline: compare today's prices with the previous scrape."""

import logging
import sqlite3
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

PROJECT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_DIR / "data" / "output.db"
REPORTS_DIR = PROJECT_DIR / "data" / "reports"

# LAG() takes the price from the previous scrape of the same laptop
CHANGES_SQL = """
WITH ordered AS (
    SELECT ph.product_code, p.name, p.brand, p.category, ph.price_segment,
           ph.scrape_date, ph.price,
           LAG(ph.scrape_date) OVER w AS prev_date,
           LAG(ph.price)       OVER w AS prev_price
    FROM price_history ph
    JOIN products p USING (product_code)
    WINDOW w AS (PARTITION BY ph.product_code ORDER BY ph.scrape_date)
)
SELECT scrape_date AS report_date, product_code, name, brand, category, price_segment,
       prev_date, prev_price, price,
       price - prev_price AS change_kzt,
       ROUND(100.0 * (price - prev_price) / prev_price, 2) AS change_pct,
       CASE WHEN prev_price IS NULL THEN 'new'
            WHEN price < prev_price THEN 'down'
            WHEN price > prev_price THEN 'up'
            ELSE 'same' END AS status
FROM ordered
WHERE scrape_date = :report_date
"""

# summary by laptop category (gaming, work, ultrabooks, MacBook)
SUMMARY_SQL = """
SELECT category,
       COUNT(*)                   AS products,
       ROUND(AVG(price))          AS avg_price,
       MIN(price)                 AS min_price,
       SUM(status = 'down')       AS got_cheaper,
       SUM(status = 'up')         AS got_pricier,
       SUM(status = 'new')        AS new_products,
       ROUND(AVG(change_pct), 2)  AS avg_change_pct
FROM price_changes
WHERE report_date = :report_date
GROUP BY category
ORDER BY products DESC
"""

# brand trend: average price of each brand on every day
BRAND_TREND_SQL = """
SELECT p.brand, ph.scrape_date, ROUND(AVG(ph.price)) AS avg_price
FROM price_history ph JOIN products p USING (product_code)
GROUP BY p.brand, ph.scrape_date
"""


def run(report_date=None):
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        if report_date is None:
            report_date = conn.execute("SELECT MAX(scrape_date) FROM price_history").fetchone()[0]
        changes = pd.read_sql(CHANGES_SQL, conn, params={"report_date": report_date})

        # idempotent: a re-run replaces the report of the same day
        conn.execute("DELETE FROM price_changes WHERE report_date = ?", (report_date,))
        changes.to_sql("price_changes", conn, if_exists="append", index=False)

        summary = pd.read_sql(SUMMARY_SQL, conn, params={"report_date": report_date})
        trend = pd.read_sql(BRAND_TREND_SQL, conn)

    brand_trend = trend.pivot(index="brand", columns="scrape_date", values="avg_price")

    changes.to_csv(REPORTS_DIR / f"price_changes_{report_date}.csv", index=False)
    summary.to_csv(REPORTS_DIR / f"summary_{report_date}.csv", index=False)
    brand_trend.to_csv(REPORTS_DIR / "brand_price_trend.csv")

    counts = changes["status"].value_counts().to_dict()
    log.info("Report %s: %d laptops | down=%d up=%d same=%d new=%d", report_date, len(changes),
             counts.get("down", 0), counts.get("up", 0), counts.get("same", 0), counts.get("new", 0))
    log.info("Summary by category:\n%s", summary.to_string(index=False))

    drops = changes[changes["status"] == "down"].sort_values("change_pct").head(5)
    if not drops.empty:
        log.info("Top price drops:\n%s",
                 drops[["name", "prev_price", "price", "change_pct"]].to_string(index=False))
    log.info("Reports saved to %s", REPORTS_DIR.relative_to(PROJECT_DIR))
    return counts


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()
