# web-data-pipeline-airflow

Final project, Data Collection and Preparation.
Team: **Alzhan Fariza** (Data Collection, Data Cleaning & Preprocessing) and **Kabykenova Arailym** (Storage, Automation with Apache Airflow).

A mini data pipeline "from website to database": Selenium scrapes all laptops from Sulpak, the data is cleaned with pandas, loaded into SQLite and compared with the previous day to track price changes. Apache Airflow runs the whole pipeline once a day.

```
sulpak.kz  ->  scraper.py  ->  cleaner.py  ->  loader.py  ->  price_report.py
              (Selenium)      (pandas)        (SQLite)       (SQL, LAG)
              \_______________ Airflow DAG, every day at 14:00 _______________/
```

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
├── data/                     # raw_products.csv, clean_products.csv, output.db, reports/, screenshots/
└── report/                   # Final_Project_Report_Sulpak_Airflow.pdf
```

Requirements: Python 3.11-3.13 (Airflow 3.4 needs 3.11 or newer; tested on Python 3.13) and Google Chrome.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## Part 1. Data Collection, Cleaning & Preprocessing (Fariza)

### Website

[sulpak.kz/f/noutbuki](https://www.sulpak.kz/f/noutbuki) is the laptop catalog of Sulpak, a Kazakhstan electronics retailer (about 560 laptops). For every laptop the catalog shows the name, brand, price, old price and discount, availability, number of reviews and a short specification (category, RAM, storage, GPU, OS, CPU). The city is fixed to Almaty with the cookie `city_id=1`, because prices depend on the city.

### Why the website is dynamic

- With JavaScript disabled in the browser, no product cards are shown: only the empty page template is left.
- The page shows 22 laptops and a "Показать еще 22 товара" tile. Each click sends an XHR request `/Filter/LoadProducts` (DevTools -> Network -> Fetch/XHR) and appends 22 more cards without reloading the page. The URL changes to `?page=2`, `?page=3` through JavaScript.

![JavaScript disabled](data/screenshots/01_js_disabled.png)
![XHR request LoadProducts](data/screenshots/02_network_loadproducts.png)

### How to run scraping

```bash
python3 src/scraper.py     
python3 src/cleaner.py    
```

`scraper.py` opens the catalog with Selenium, clicks the "show more" tile until it disappears (25 clicks) and after every click waits with `WebDriverWait` until new cards appear in the DOM. Then it reads every card: `data-code`, `data-name`, `data-brand`, `data-price`, price texts, availability, reviews, specification and labels. Cards from the "recommended" carousel are excluded by the selector `.products__items-js .product__item-js[data-code]`.

![Scraper log](data/screenshots/03_scraper_log.png)

### Cleaning and preprocessing

| Step | What `cleaner.py` does |
|---|---|
| Normalizing text | strips and collapses spaces; empty brand is taken from the name; `ASUS` / `HUAWEI` -> `Asus` / `Huawei` |
| Missing values | rows without code or name are dropped; laptops without a price (out of stock) are dropped; no reviews -> 0; no category -> `Не указано` |
| Duplicates | removed by `product_code` |
| Type conversions | `"183 990 ₸"` -> `183990`, `"от 492 792 ₸"` -> `492792`, `"13 отзывов"` -> `13`, `1TB` -> `1024` GB |
| New columns | from the specification: category, CPU and CPU brand, RAM, RAM type, storage type and size, GPU, discrete GPU flag, OS family; from prices: discount %, price segment; from availability: in stock, markdown |

Result of the run on 2026-12-13 (the data committed to this repository): 563 raw records -> 13 duplicates removed -> 121 laptops without a price removed -> **429 clean records** (359 in stock, 16 brands, 26 columns).

The catalog changes during the day, so the numbers differ a little between runs. The cleaner log below is from another manual run on the same day (562 -> 8 -> 125 -> 429).

![Cleaner log](data/screenshots/04_cleaner_log.png)

---

## Part 2. Storage and Automation with Apache Airflow (Arailym)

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

---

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
airflow db migrate

airflow dags test sulpak_laptops_pipeline   # test the whole DAG in the terminal
airflow standalone                          # UI: http://localhost:8080
```

Password for the UI: `cat ~/airflow/simple_auth_manager_passwords.json.generated` (user `admin`). In the UI turn on `sulpak_laptops_pipeline` and press "Trigger".

## Expected output

- `data/raw_products.csv`: about 560 raw records (563 in the committed run).
- `data/clean_products.csv`: about 430 clean laptops, 26 columns (429 in the committed run).
- `data/output.db`: tables `products`, `price_history` (+1 snapshot per day), `price_changes`.
- `data/reports/`: `price_changes_<date>.csv`, `summary_<date>.csv` (by category), `brand_price_trend.csv`.
- Airflow: 4 green tasks; the log of `price_report` ends with `PIPELINE FINISHED SUCCESSFULLY`. On the first day every laptop has status `new`; price changes appear from the second run.
