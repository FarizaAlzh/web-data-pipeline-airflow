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
