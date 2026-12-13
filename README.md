# web-data-pipeline-airflow

Final project, Data Collection and Preparation. Team: Kabykenova Arailym, Alzhan Fariza.

A mini data pipeline "from website to database": Selenium scrapes all laptops from Sulpak,
the data is cleaned, loaded into SQLite and compared with the previous day to track price
changes. Apache Airflow runs the whole pipeline once a day.

## Website

[sulpak.kz/f/noutbuki](https://www.sulpak.kz/f/noutbuki) is the laptop catalog of Sulpak,
a Kazakhstan electronics retailer (about 560 laptops). The catalog is rendered with JavaScript:
with JavaScript disabled no product cards are shown. The page shows 22 laptops and a
"Показать еще 22 товара" tile; each click sends an XHR request `/Filter/LoadProducts` and
appends 22 more cards without reloading the page. The scraper clicks this tile until all
products are loaded (about 25 clicks). City is fixed to Almaty (cookie `city_id=1`) because
prices depend on it.

## Project structure

```
web-data-pipeline-airflow/
├── README.md
├── requirements.txt
├── airflow_dag.py            # DAG: scrape -> clean -> load -> price_report (Arailym)
├── sql/create_table.sql      # schema of the SQLite database             (Arailym)
├── src/
│   ├── scraper.py            # Selenium scraping                         (Fariza)
│   ├── cleaner.py            # cleaning, preprocessing                   (Fariza)
│   ├── loader.py             # loading into SQLite                       (Arailym)
│   └── price_report.py       # daily price changes                       (Arailym)
└── data/
    ├── raw_products.csv
    ├── clean_products.csv
    ├── output.db
    └── reports/
```

## How to run scraping

Requirements: Python 3.11-3.13 and Google Chrome.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python3 src/scraper.py       # opens Chrome, clicks "show more" -> data/raw_products.csv
python3 src/cleaner.py       # -> data/clean_products.csv
python3 src/loader.py        # -> data/output.db
python3 src/price_report.py  # -> data/reports/
```

## How to run Airflow

```bash
source .venv/bin/activate
AIRFLOW_VERSION=3.4.1
PYTHON_VERSION="$(python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
pip install "apache-airflow==${AIRFLOW_VERSION}" \
  --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt"

export AIRFLOW_HOME=~/airflow
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES   # macOS only
mkdir -p ~/airflow/dags
ln -sf "$PWD/airflow_dag.py" ~/airflow/dags/sulpak_laptops_dag.py

airflow standalone
# UI: http://localhost:8080, password: cat ~/airflow/simple_auth_manager_passwords.json.generated
```

In the UI: turn on `sulpak_laptops_pipeline` and press Trigger for the first run.
After that it runs every day at 14:00 (Asia/Almaty). Quick check in the terminal:
`airflow dags test sulpak_laptops_pipeline`.

## Database schema

| Table | One row = | Key |
|---|---|---|
| `products` | one laptop (brand, category, CPU, RAM, storage, GPU, OS, url) | `product_code` |
| `price_history` | price and availability of one laptop on one day | `(product_code, scrape_date)` |
| `price_changes` | today's price vs the previous scrape (`new` / `down` / `up` / `same`) | `(report_date, product_code)` |

## Expected output

- `data/clean_products.csv`: about 430-560 cleaned laptops, 26 columns (laptops without a price are dropped).
- `data/output.db`: tables `products`, `price_history` (+1 snapshot per day), `price_changes`.
- `data/reports/price_changes_<date>.csv`, `summary_<date>.csv` (by category), `brand_price_trend.csv`.
- Airflow: 4 green tasks; the log of `price_report` ends with `PIPELINE FINISHED SUCCESSFULLY`.
  On the first day every laptop has status `new`; price changes appear from the second run.


## Storage and Automation with Apache Airflow (Arailym)

### Storage: SQLite

`sql/create_table.sql` creates three tables in `data/output.db`:

- `products`: one row per laptop (brand, category, CPU, RAM, storage, GPU, OS, url, first and last date seen). Key: `product_code`.
- `price_history`: one row per laptop per day (price, old price, discount, availability). Key: `(product_code, scrape_date)`, so one laptop has only one price per day.
- `price_changes`: the daily report, today's price vs the previous scrape with status `new` / `down` / `up` / `same`.

`src/loader.py` reads `data/clean_products.csv`, creates the tables, updates `products` with an upsert (`INSERT ... ON CONFLICT DO UPDATE`) and writes the daily price snapshot into `price_history`. A re-run on the same day replaces that day's snapshot, so the data is never duplicated. At the end it checks that the number of loaded rows equals the number of clean records and stops the pipeline if not.

`src/price_report.py` compares every laptop with its previous scrape using the window function `LAG(price) OVER (PARTITION BY product_code ORDER BY scrape_date)`, saves the result to `price_changes` and builds a summary by laptop category and the average price of each brand per day (`data/reports/`). On the first day every laptop has status `new`; price changes appear from the second run.

Result of the run on 2026-12-13: 429 laptops in `products` and 429 rows in `price_history`.

![SQLite tables](data/screenshots/05_sqlite_tables.png)

### Airflow DAG

`airflow_dag.py` defines the DAG `sulpak_laptops_pipeline` with 4 tasks: `scrape -> clean -> load -> price_report`. Each task calls the `run()` function of its module and passes only a file path or a date to the next task through XCom.

- `schedule="0 14 * * *"`: every day at 14:00 Asia/Almaty, so no more than once every 24 hours.
- `catchup=False`: missed past days are not run; `max_active_runs=1`: two runs never go at the same time.
- `retries=2`, `retry_delay=5 min`: a failed task is retried twice.
- Logging: every task writes `=== STEP N/4 ===` and the numbers of its step (records scraped, cleaned, loaded, price changes); the last task ends with `PIPELINE FINISHED SUCCESSFULLY`.

![DAG graph](data/screenshots/06_dag_graph.png)

The list of runs shows a scheduled run and manual runs, all successful. In the first test run the `load` task failed on the row-count check and was set to `up_for_retry`, and `price_report` did not start. After the fix the retry finished successfully: this shows that the retries and the check work.

![DAG runs](data/screenshots/07_dag_runs.png)
![Task logs](data/screenshots/08_task_logs.png)
![DAG details](data/screenshots/09_dag_details.png)
